"""Graphica にグラフを描いてもらう人。頼みを1つずつ渡し、落ちたら起動し直す。"""

from __future__ import annotations

import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from PySide6.QtCore import QObject, QTemporaryDir, QTimerEvent, Signal

from folica.model.document import Id
from folica.render.base import GraphRenderer, RenderRequest, RenderResult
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
TOO_SLOW = "時間がかかりすぎるので、描くのをやめました。"


@dataclass
class _Job:
    id: int
    request: RenderRequest
    project_path: str
    png_path: str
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
        self._tries.pop(request.item_id, None)
        if self._job is not None and self._job.request.item_id == request.item_id:
            self._job.dropped = True
        self._pump_later()

    def close(self) -> None:
        self._closed = True
        self._waiting.clear()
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
                self.failed.emit(job.request, TOO_SLOW)

    def _kill(self, timer_id: int) -> int:
        if timer_id:
            self.killTimer(timer_id)
        return 0

    def _pump_later(self) -> None:
        if not self._pump_timer and not self._closed:
            self._pump_timer = self.startTimer(0)

    def _pump(self) -> None:
        if self._closed or self._job is not None or not self._waiting:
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
        item_id = next(iter(self._waiting))
        request = self._waiting.pop(item_id)
        if (request.font_pt is not None or request.font is not None) and FEATURE_FONT not in self._hello.features:
            self._fail(request, NO_FONT)  # 黙って違う大きさの文字で描かない
            return
        job = self._write_job(request)
        if job is None:
            self._fail(request, NO_WORK_FILE)
            return
        self._job = job
        self._job_timer = self.startTimer(self._job_timeout_ms)
        self._worker.send(render_line(
            job.id, job.project_path, (request.width, request.height), {"png": job.png_path},
            dpi=render_dpi(request.width, request.height), font_pt=request.font_pt, font=request.font,
        ))

    def _write_job(self, request: RenderRequest) -> _Job | None:
        if self._folder is None:
            self._folder = QTemporaryDir()
        if not self._folder.isValid():
            self._folder = None
            return None
        job_id, self._next_id = self._next_id, self._next_id + 1
        project, png = (os.path.join(self._folder.path(), f"{job_id}{suffix}") for suffix in (".gra", ".png"))
        try:
            with open(project, "wb") as f:
                f.write(request.project.data)
        except OSError:
            _remove(project)
            return None
        return _Job(job_id, request, project, png)

    def _fail(self, request: RenderRequest, reason: str) -> None:
        self._tries.pop(request.item_id, None)
        self._pump_later()
        self.failed.emit(request, reason)

    def _finish_job(self) -> _Job | None:
        job, self._job = self._job, None
        self._job_timer = self._kill(self._job_timer)
        if job is not None:
            _remove(job.project_path)
            _remove(job.png_path)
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
        if job is None or message.id != job.id or (isinstance(message, Rendered) and message.output != "png"):
            return
        request, image = job.request, b""
        if isinstance(message, Rendered) and not job.dropped:
            try:
                with open(job.png_path, "rb") as f:
                    image = f.read()
            except OSError:
                pass
        self._finish_job()
        self._pump_later()
        if job.dropped:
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
            self.rendered.emit(RenderResult(request=request, image=image, pdf=None, frames=message.frames_mm, notice=notice))

    def _on_gone(self, reason: str) -> None:
        connected = self._hello is not None
        job = self._finish_job()
        self._stop_worker()
        if connected:
            if job is not None and not job.dropped:
                request = job.request
                tries = self._tries.get(request.item_id, 1)
                if tries >= MAX_TRIES:  # 同じグラフで続けて落ちる
                    self._fail(request, reason)
                else:
                    self._tries[request.item_id] = tries + 1
                    self._waiting = {request.item_id: request, **self._waiting}
            self._pump_later()
            return
        self._give_up(reason)

    def _give_up(self, reason: str) -> None:
        """つながらない相手を起動し続けない。次に頼まれたら、もう一度試す。"""
        waiting, self._waiting = list(self._waiting.values()), {}
        for request in waiting:
            self._fail(request, reason)
        if reason != self._told:
            self._told = reason
            self.unavailable.emit(reason)


def _remove(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass
