"""Graphica にグラフを描いてもらう人。頼みを1つずつ渡し、落ちたら起動し直す。"""

from __future__ import annotations

import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from PySide6.QtCore import QObject, QTemporaryDir, QTimerEvent, Signal

from folica.model.document import Id
from folica.render.base import GraphRenderer, RenderRequest, RenderResult, SvgResult
from folica.render.locate import GraphicaUnavailable
from folica.render.protocol import (
    FEATURE_FONT,
    SIZE_TOLERANCE_MM,
    Hello,
    Rendered,
    WorkerError,
    notice_for,
    reason_for,
    render_line,
)
from folica.render.worker_process import WorkerProcess

RENDER_DPI = 300
MAX_SIDE_PX = 8000  # Qt が読める絵は 256 MB まで。長い辺が 677 mm を超えるグラフだけ、粗くする
START_TIMEOUT_MS = 180_000  # ふだんは数秒。PC を起動した直後は、試しで 37 秒かかった
JOB_TIMEOUT_MS = 120_000  # 20万点の図でも数秒。これを過ぎたら止まっているとみなす
MAX_TRIES = 2

NO_WORK_FILE = "グラフを渡すファイルを作れませんでした。ディスクの空きを確かめてください。"
NO_FONT = "今の Graphica では、文字の大きさと書体を Folica から変えられません。Graphica を新しくしてください。"
TOO_SMALL = "この大きさには、グラフの文字が入りきりません。もう少し大きくしてください。"
NO_IMAGE = "Graphica が描いた絵を読めませんでした。"
NO_SVG = "Graphica が描いた SVG を読めませんでした。"
NO_PDF = "Graphica が描いた PDF を読めませんでした。"
TOO_SLOW = "時間がかかりすぎるので、描くのをやめました。"
PDF_REPLACED = "別の描き直しに切り替わりました。もう一度書き出してください。"


@dataclass
class _Job:
    id: int
    request: RenderRequest
    project_path: str
    output: str
    output_path: str
    as_shapes: bool = False  # SVG の文字を輪郭の形にする
    dropped: bool = False  # 新しい頼みが来た。返事は捨てる


def render_dpi(width_mm: float, height_mm: float) -> int:
    return max(1, min(RENDER_DPI, int(MAX_SIDE_PX * 25.4 / max(width_mm, height_mm))))


class GraphicaRenderer(GraphRenderer):
    """find は、起動するたびに呼ぶ。Folica を開いたまま Graphica を入れても、次から描ける。"""

    unavailable = Signal(str)  # Graphica とつながらない理由。同じ理由は、つながるまで1回だけ

    def __init__(
        self, find: Callable[[], Sequence[str]], *, start_timeout_ms: int = START_TIMEOUT_MS, job_timeout_ms: int = JOB_TIMEOUT_MS,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._find = find
        self._told = ""
        self._start_timeout_ms, self._job_timeout_ms = start_timeout_ms, job_timeout_ms
        self._folder: QTemporaryDir | None = None
        self._worker: WorkerProcess | None = None
        self._hello: Hello | None = None
        self._waiting: dict[Id, RenderRequest] = {}
        self._svg_waiting: list[tuple[RenderRequest, bool]] = []  # 使う人が待っている。見せる絵の次に作る
        self._pdf_waiting: dict[Id, RenderRequest] = {}  # 見せる絵が全部できてから作る
        self._tries: dict[Id, int] = {}
        self._job: _Job | None = None
        self._next_id = 1
        self._pump_timer = self._job_timer = 0
        self._closed = False

    @property
    def worker_process_id(self) -> int:
        return self._worker.process_id() if self._worker is not None else 0

    def request(self, request: RenderRequest) -> None:
        if self._closed:
            return
        self._waiting.pop(request.item_id, None)
        self._waiting[request.item_id] = request
        # 同じ絵の頼み直しなら、待っている PDF はそのまま使える
        same_pdf = self._pdf_waiting.get(request.item_id) == request
        dropped_pdf = None if same_pdf else self._pdf_waiting.pop(request.item_id, None)
        self._tries.pop(request.item_id, None)
        running_pdf: RenderRequest | None = None
        job = self._job
        if job is not None and job.request.item_id == request.item_id and job.output != "svg" and not (
            job.output == "pdf" and job.request == request
        ):
            if self._job.output == "pdf" and not self._job.dropped:
                running_pdf = self._job.request
            self._job.dropped = True
        self._pump_later()
        if dropped_pdf is not None:
            self.pdf_failed.emit(dropped_pdf, PDF_REPLACED)
        if running_pdf is not None:
            self.pdf_failed.emit(running_pdf, PDF_REPLACED)

    def request_pdf(self, request: RenderRequest) -> None:
        if self._closed:
            return
        running_pdf: RenderRequest | None = None
        if (
            self._job is not None
            and self._job.output == "pdf"
            and not self._job.dropped
            and self._job.request.item_id == request.item_id
        ):
            if self._job.request == request:
                dropped_pdf = self._pdf_waiting.pop(request.item_id, None)
                if dropped_pdf is not None and dropped_pdf != request:
                    self.pdf_failed.emit(dropped_pdf, PDF_REPLACED)
                return
            running_pdf = self._job.request
            self._job.dropped = True
        previous = self._pdf_waiting.get(request.item_id)
        if previous == request:
            dropped_pdf = None
        else:
            self._pdf_waiting.pop(request.item_id, None)
            self._pdf_waiting[request.item_id] = request
            dropped_pdf = previous
        self._pump_later()
        if running_pdf is not None:
            self.pdf_failed.emit(running_pdf, PDF_REPLACED)
        if dropped_pdf is not None:
            self.pdf_failed.emit(dropped_pdf, PDF_REPLACED)

    def request_svg(self, request: RenderRequest, as_shapes: bool) -> None:
        if not self._closed:
            self._svg_waiting.append((request, as_shapes))
            self._pump_later()

    def cancel_svgs(self) -> None:
        self._svg_waiting.clear()
        if self._job is not None and self._job.output == "svg":
            self._job.dropped = True

    def close(self) -> None:
        self._closed = True
        self._waiting.clear()
        self._pdf_waiting.clear()
        self._svg_waiting.clear()
        self._pump_timer = self._kill(self._pump_timer)
        self._finish_job()
        self._stop_worker()
        if self._folder is not None:  # 未発表のデータを残さない
            self._folder.remove()
            self._folder = None

    def timerEvent(self, event: QTimerEvent) -> None:
        if event.timerId() == self._pump_timer:
            self._pump_timer = self._kill(self._pump_timer)
            self._pump()
        elif event.timerId() == self._job_timer:
            job = self._finish_job()
            self._stop_worker()
            self._pump_later()
            if job is not None and not job.dropped:
                self._tell_failed(job, TOO_SLOW)

    def _kill(self, timer_id: int) -> int:
        if timer_id:
            self.killTimer(timer_id)
        return 0

    def _pump_later(self) -> None:
        if not self._pump_timer and not self._closed:
            self._pump_timer = self.startTimer(0)

    def _pump(self) -> None:
        if self._closed or self._job is not None or not (self._waiting or self._svg_waiting or self._pdf_waiting):
            return
        if self._worker is None:
            try:
                command = self._find()
            except GraphicaUnavailable as exc:
                self._give_up(str(exc))
                return
            self._worker = WorkerProcess(command, start_timeout_ms=self._start_timeout_ms, parent=self)
            self._worker.ready.connect(self._on_ready)
            self._worker.message.connect(self._on_message)
            self._worker.gone.connect(self._on_gone)
            self._worker.start()
            return
        if self._hello is None:
            return
        as_shapes = False
        if self._waiting:
            output, request = "png", self._waiting.pop(next(iter(self._waiting)))
        elif self._svg_waiting:
            output, (request, as_shapes) = "svg", self._svg_waiting.pop(0)
        else:
            output, request = "pdf", self._pdf_waiting.pop(next(iter(self._pdf_waiting)))
        if (request.font_pt is not None or request.font is not None) and FEATURE_FONT not in self._hello.features:
            self._fail_output(output, request, NO_FONT, as_shapes)  # 黙って違う大きさの文字で描かない
            return
        job = self._write_job(request, output)
        if job is None:
            self._fail_output(output, request, NO_WORK_FILE, as_shapes)
            return
        job.as_shapes = as_shapes
        self._job = job
        self._job_timer = self.startTimer(self._job_timeout_ms)
        self._worker.send(render_line(
            job.id, job.project_path, (request.width, request.height), {output: job.output_path},
            dpi=render_dpi(request.width, request.height), font_pt=request.font_pt, font=request.font, svg_as_shapes=as_shapes,
        ))

    def _write_job(self, request: RenderRequest, output: str) -> _Job | None:
        if self._folder is None:
            self._folder = QTemporaryDir()
        if not self._folder.isValid():
            self._folder = None
            return None
        job_id, self._next_id = self._next_id, self._next_id + 1
        project, target = (os.path.join(self._folder.path(), f"{job_id}.{suffix}") for suffix in ("gra", output))
        try:
            with open(project, "wb") as f:
                f.write(request.project.data)
        except OSError:
            _remove(project)
            return None
        return _Job(job_id, request, project, output, target)

    def _fail(self, request: RenderRequest, reason: str) -> None:
        self._tries.pop(request.item_id, None)
        self._pump_later()
        self.failed.emit(request, reason)

    def _tell_failed(self, job: _Job, reason: str) -> None:
        if job.output == "png":
            self.failed.emit(job.request, reason)
        elif job.output == "svg":
            self.svg_done.emit(SvgResult(job.request, job.as_shapes, b"", reason))
        else:
            self.pdf_failed.emit(job.request, reason)

    def _fail_output(self, output: str, request: RenderRequest, reason: str, as_shapes: bool = False) -> None:
        if output == "png":
            self._fail(request, reason)
        elif output == "svg":
            self._pump_later()
            self.svg_done.emit(SvgResult(request, as_shapes, b"", reason))
        else:
            self._pump_later()
            self.pdf_failed.emit(request, reason)

    def _finish_job(self) -> _Job | None:
        job, self._job = self._job, None
        self._job_timer = self._kill(self._job_timer)
        if job is not None:
            _remove(job.project_path)
            _remove(job.output_path)
        return job

    def _stop_worker(self) -> None:
        worker, self._worker, self._hello = self._worker, None, None
        if worker is not None:
            worker.stop()
            worker.deleteLater()

    def _on_ready(self, hello: Hello) -> None:
        self._hello, self._told = hello, ""
        self._pump_later()

    def _on_message(self, message: Rendered | WorkerError) -> None:
        job = self._job
        if job is None or message.id != job.id or (isinstance(message, Rendered) and message.output != job.output):
            return
        request, image = job.request, b""
        if isinstance(message, Rendered) and not job.dropped:
            try:
                with open(job.output_path, "rb") as f:
                    image = f.read()
            except OSError:
                pass
        self._finish_job()
        self._pump_later()
        if job.dropped:
            return
        if job.output == "svg":
            if isinstance(message, WorkerError):
                self._tell_failed(job, reason_for(message.code))
            elif any(abs(a - b) > SIZE_TOLERANCE_MM for a, b in zip(message.size_mm, (request.width, request.height), strict=True)):
                self._tell_failed(job, TOO_SMALL)
            elif not image:
                self._tell_failed(job, NO_SVG)
            else:
                self.svg_done.emit(SvgResult(request, job.as_shapes, image, "", notice_for(message.warnings)))
            return
        if job.output == "pdf":
            if isinstance(message, WorkerError):
                self.pdf_failed.emit(request, reason_for(message.code))
            elif any(abs(a - b) > SIZE_TOLERANCE_MM for a, b in zip(message.size_mm, (request.width, request.height), strict=True)):
                self.pdf_failed.emit(request, TOO_SMALL)
            elif not image:
                self.pdf_failed.emit(request, NO_PDF)
            else:
                if (notice := notice_for(message.warnings)) is not None:
                    self.pdf_notice.emit(request, notice)
                self.pdf_ready.emit(request, image)
            return
        if isinstance(message, WorkerError):
            self._fail(request, reason_for(message.code))
        elif any(abs(a - b) > SIZE_TOLERANCE_MM for a, b in zip(message.size_mm, (request.width, request.height), strict=True)):
            self._fail(request, TOO_SMALL)  # そのまま置くと、縮んで文字の大きさが変わる
        elif not image:
            self._fail(request, NO_IMAGE)
        else:
            self._tries.pop(request.item_id, None)
            notice = notice_for(message.warnings)
            graphica = self._hello.graphica if self._hello is not None else ""
            self.rendered.emit(RenderResult(request, image, None, message.frames_mm, notice, graphica))

    def _on_gone(self, reason: str) -> None:
        connected = self._hello is not None
        job = self._finish_job()
        self._stop_worker()
        if connected:
            failed_job: _Job | None = None
            if job is not None and not job.dropped:
                if job.output == "png":
                    request = job.request
                    tries = self._tries.get(request.item_id, 1)
                    if tries >= MAX_TRIES:  # 同じグラフで続けて落ちる
                        self._fail(request, reason)
                    else:
                        self._tries[request.item_id] = tries + 1
                        self._waiting = {request.item_id: request, **self._waiting}
                else:
                    failed_job = job
            self._pump_later()
            if failed_job is not None:
                self._tell_failed(failed_job, reason)
            return
        self._give_up(reason)

    def _give_up(self, reason: str) -> None:
        """つながらない相手を起動し続けない。次に頼まれたら、もう一度試す。"""
        waiting, self._waiting = list(self._waiting.values()), {}
        pdf_waiting, self._pdf_waiting = list(self._pdf_waiting.values()), {}
        svg_waiting, self._svg_waiting = self._svg_waiting, []
        for request in waiting:
            self._fail(request, reason)
        for request, as_shapes in svg_waiting:
            self.svg_done.emit(SvgResult(request, as_shapes, b"", reason))
        for request in pdf_waiting:
            self.pdf_failed.emit(request, reason)
        if waiting and reason != self._told:
            self._told = reason
            self.unavailable.emit(reason)


def _remove(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass
