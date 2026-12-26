"""今のページを PDF に書き出す流れ(集める・待つ・知らせる・書く)を担うコントローラ。"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from PySide6.QtCore import QObject, Signal

from folica.model.document import Document, Graph, Id, Page
from folica.model.renders import RenderKey, render_key
from folica.render.base import RenderRequest
from folica.ui.graph_cache import make_cache_key

from .export_dialog import (
    ExportWaitDialog,
    ask_export_notices,
    choose_export_format,
    choose_pdf_save_path,
    show_export_error,
)

if TYPE_CHECKING:
    from .main_window import MainWindow

LOCKED_FILE_MESSAGE = "ほかのソフトで開いているかもしれません。閉じてから、もう一度書き出してください"
INVALID_EDIT_TOAST = "まだ書き出していません。入れた数を直してから、もう一度書き出してください"
EXPORTED_TOAST = "書き出しました"

_INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_WINDOWS_RESERVED = frozenset({
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
})


class ExportProgress(Protocol):
    """進み具合の画面が備える口(テストから差し替えられるようにする)。"""

    def update_progress(self, done: int, total: int) -> None: ...
    def finish(self) -> None: ...


FormatChooser = Callable[[], str | None]
SavePathChooser = Callable[[Path], Path | None]
ProgressOpener = Callable[[int, int, Callable[[], None]], ExportProgress]
NoticeAsker = Callable[[Sequence[tuple[str, str]]], bool]
ErrorShower = Callable[[str, str], None]
PagePdfWriter = Callable[[Page, Mapping[Id, bytes], Path], None]


def default_pdf_name(current_file: Path | None, page_name: str) -> str:
    """初めのファイル名「<図の名前>_<ページの名前>.pdf」(使えない文字は _)。"""
    doc_name = current_file.stem if current_file is not None and current_file.stem else "無題"
    raw = f"{doc_name}_{page_name}" if page_name else doc_name
    cleaned = _INVALID_FILENAME_CHARS.sub("_", raw).strip().rstrip(".")
    if not cleaned:
        cleaned = "無題"
    if cleaned.split(".", 1)[0].strip().upper() in _WINDOWS_RESERVED:
        cleaned = f"_{cleaned}"
    return f"{cleaned}.pdf"


def default_pdf_path(current_file: Path | None, page_name: str) -> Path:
    """保存先を選ぶ画面に最初に出すパスを返す。"""
    name = default_pdf_name(current_file, page_name)
    return current_file.parent / name if current_file is not None else Path(name)


def write_page_pdf(page: Page, graph_pdfs: Mapping[Id, bytes], target: Path) -> None:
    """1 ページの PDF を書く既定の入口。本体は folica.export.pdf にある。"""
    from folica.export.pdf import write_page_pdf as _write_page_pdf

    _write_page_pdf(page, graph_pdfs, target)


def _is_export_error(exc: Exception) -> bool:
    try:
        from folica.export.pdf import ExportError
    except ImportError:
        return type(exc).__name__ == "ExportError"
    return isinstance(exc, ExportError) or type(exc).__name__ == "ExportError"


def _format_graph_failure(graph_name: str, reason: str) -> str:
    name = graph_name or "グラフ"
    detail = reason.strip()
    head = f"「{name}」を描けなかったので、書き出しませんでした。"
    return f"{head}\n{detail}" if detail else head


@dataclass
class _ExportSession:
    doc: Document
    page: Page
    target: Path
    visible_graphs: tuple[Graph, ...]
    graph_pdfs: dict[Id, bytes]
    waiting_by_key: dict[RenderKey, tuple[RenderRequest, list[Graph]]] = field(default_factory=dict)
    notices: dict[RenderKey, str] = field(default_factory=dict)
    progress: ExportProgress | None = None


class ExportController(QObject):
    """今のページを PDF に書き出す。画面や書き出し関数はテストから差し替えられる。"""

    finished = Signal(bool)  # 書き出せたら True、やめた・失敗したら False

    def __init__(
        self,
        window: MainWindow,
        *,
        choose_format: FormatChooser | None = None,
        choose_save_path: SavePathChooser | None = None,
        open_progress: ProgressOpener | None = None,
        ask_notices: NoticeAsker | None = None,
        show_error: ErrorShower | None = None,
        write_pdf: PagePdfWriter | None = None,
    ) -> None:
        super().__init__(window)
        self._window = window
        self.choose_format: FormatChooser = choose_format or (lambda: choose_export_format(self._window))
        self.choose_save_path: SavePathChooser = choose_save_path or (lambda p: choose_pdf_save_path(self._window, p))
        self.open_progress: ProgressOpener = open_progress or self._open_wait_dialog
        self.ask_notices: NoticeAsker = ask_notices or (lambda notices: ask_export_notices(self._window, notices))
        self.show_error: ErrorShower = show_error or (lambda title, msg: show_export_error(self._window, title, msg))
        self.write_pdf: PagePdfWriter | None = write_pdf
        self._active: _ExportSession | None = None
        self._busy = False
        self._last_ok = False
        self._connected = False
        self._closed = False

    @property
    def is_waiting(self) -> bool:
        return self._active is not None

    def cancel(self) -> None:
        """待っている書き出しをやめる。別の図に替えた後に、前の図の書き出しを続けないため。"""
        if self._active is not None:
            self._cancel_session(self._active, notify=not self._closed)

    def close(self) -> None:
        """窓を閉じるときに待ちを止めて、以後の返事を無視する。"""
        self._closed = True
        self.cancel()
        self._disconnect_renderer()

    def export_current_page(self) -> bool:
        """今のページを書き出す。待ちに入るときと書き出せたときは True、やめた・失敗したときは False。"""
        if self._closed or self._busy:
            return False
        self._busy = True
        self._last_ok = False
        handoff_to_session = False
        try:
            if not self._window.finish_editing():
                self._window.show_toast(INVALID_EDIT_TOAST)
                self.finished.emit(False)
                return False
            self._window.graph_edit.flush_pending()
            page = self._window.current_page
            current_file = self._window.current_file

            chosen = self.choose_format()
            if self._closed or chosen != "pdf":
                if not self._closed:
                    self.finished.emit(False)
                return False

            target = self.choose_save_path(default_pdf_path(current_file, page.name))
            if self._closed or target is None:
                if not self._closed:
                    self.finished.emit(False)
                return False

            # 選んでいる間に Graphica で保存されたものも入れる。
            # ここから最後まで、この瞬間の Document とページだけを使う。途中で図が変わっても混ぜない
            if not self._window.finish_editing():
                self._window.show_toast(INVALID_EDIT_TOAST)
                self.finished.emit(False)
                return False
            self._window.graph_edit.flush_pending()
            doc = self._window.document
            page = next((p for p in doc.pages if p.id == page.id), None)
            if page is None:
                self.finished.emit(False)
                return False

            visible_graphs = tuple(item for item in page.items if isinstance(item, Graph) and not item.hidden)
            graph_pdfs: dict[Id, bytes] = {}
            waiting_by_key: dict[RenderKey, tuple[RenderRequest, list[Graph]]] = {}
            for graph in visible_graphs:
                project = doc.projects.get(graph.project)
                if project is None:
                    self.show_error("書き出せませんでした", _format_graph_failure(graph.name, "グラフのデータが見つかりません。"))
                    self.finished.emit(False)
                    return False
                kept = self._window.graph_controller.exact_kept(doc, graph)
                if kept is not None and kept.pdf:
                    graph_pdfs[graph.id] = kept.pdf
                    continue
                key = render_key(project, graph.w, graph.h, graph.font_pt, graph.font)
                if key in waiting_by_key:
                    waiting_by_key[key][1].append(graph)
                else:
                    req = RenderRequest(
                        item_id=graph.id,
                        project=project,
                        width=graph.w,
                        height=graph.h,
                        font_pt=graph.font_pt,
                        font=graph.font,
                    )
                    waiting_by_key[key] = (req, [graph])

            session = _ExportSession(
                doc=doc,
                page=page,
                target=target,
                visible_graphs=visible_graphs,
                graph_pdfs=graph_pdfs,
                waiting_by_key=waiting_by_key,
            )
            if not waiting_by_key:
                handoff_to_session = True
                return self._complete_session(session)

            handoff_to_session = True
            self._active = session
            self._connect_renderer()
            progress = self.open_progress(
                len(graph_pdfs),
                len(visible_graphs),
                lambda s=session: self._cancel_session(s),
            )
            if self._active is session:
                session.progress = progress
            else:
                progress.finish()
            requests_to_send = [entry[0] for entry in waiting_by_key.values()]
            renderer = self._window.graph_controller.renderer
            for req in requests_to_send:
                if self._active is not session or self._closed:
                    break
                renderer.request_pdf(req)
            return self._active is session or self._last_ok
        finally:
            if not handoff_to_session:
                self._busy = False

    def _open_wait_dialog(self, done: int, total: int, on_cancel: Callable[[], None]) -> ExportWaitDialog:
        dialog = ExportWaitDialog(done, total, on_cancel, self._window)
        dialog.open()
        return dialog

    def _connect_renderer(self) -> None:
        if self._connected:
            return
        renderer = self._window.graph_controller.renderer
        renderer.pdf_ready.connect(self._on_pdf_ready)
        renderer.pdf_failed.connect(self._on_pdf_failed)
        renderer.pdf_notice.connect(self._on_pdf_notice)
        self._connected = True

    def _disconnect_renderer(self) -> None:
        if not self._connected:
            return
        renderer = self._window.graph_controller.renderer
        for signal, slot in ((renderer.pdf_ready, self._on_pdf_ready), (renderer.pdf_failed, self._on_pdf_failed),
                             (renderer.pdf_notice, self._on_pdf_notice)):
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        self._connected = False

    def _end_waiting(self, session: _ExportSession) -> None:
        if self._active is session:
            self._active = None
        self._disconnect_renderer()
        progress, session.progress = session.progress, None
        if progress is not None:
            progress.finish()

    def _cancel_session(self, session: _ExportSession, *, notify: bool = True) -> None:
        if self._active is not session:
            return
        self._end_waiting(session)
        self._busy = False
        self._last_ok = False
        if notify:
            self.finished.emit(False)

    def _fail_session(self, session: _ExportSession, graph_name: str, reason: str) -> None:
        if self._active is not session:
            return
        self._end_waiting(session)
        self._busy = False
        self._last_ok = False
        self.show_error("書き出せませんでした", _format_graph_failure(graph_name, reason))
        self.finished.emit(False)

    def _on_pdf_ready(self, request: object, pdf: object) -> None:
        session = self._active
        if self._closed or session is None or not isinstance(request, RenderRequest):
            return
        key = make_cache_key(request)
        entry = session.waiting_by_key.get(key)
        if entry is None:
            return
        expected_req, graphs = entry
        if not isinstance(pdf, (bytes, bytearray)) or not pdf:
            if request.item_id == expected_req.item_id:
                self._fail_session(session, graphs[0].name, "グラフの PDF を読めませんでした。")
            return
        session.waiting_by_key.pop(key, None)
        pdf_bytes = bytes(pdf)
        for graph in graphs:
            session.graph_pdfs[graph.id] = pdf_bytes
        if session.progress is not None:
            session.progress.update_progress(len(session.graph_pdfs), len(session.visible_graphs))
        if not session.waiting_by_key:
            self._complete_session(session)

    def _on_pdf_notice(self, request: object, notice: str) -> None:
        if self._active is not None and isinstance(request, RenderRequest):
            self._active.notices[make_cache_key(request)] = notice

    def _on_pdf_failed(self, request: object, reason: str) -> None:
        session = self._active
        if self._closed or session is None or not isinstance(request, RenderRequest):
            return
        key = make_cache_key(request)
        entry = session.waiting_by_key.get(key)
        if entry is None:
            return
        expected_req, graphs = entry
        # 同じ要素でも、この書き出しより前の古い頼みが捨てられただけなら無視する
        if request.item_id != expected_req.item_id:
            return
        self._fail_session(session, graphs[0].name, reason)

    def _collect_notices(self, session: _ExportSession) -> tuple[tuple[str, str], ...]:
        notices: list[tuple[str, str]] = []
        controller = self._window.graph_controller
        for graph in session.visible_graphs:
            kept = controller.exact_kept(session.doc, graph)
            key = render_key(session.doc.projects[graph.project], graph.w, graph.h, graph.font_pt, graph.font)
            if notice := session.notices.get(key) or (kept.notice if kept is not None else None):
                notices.append((graph.name or "グラフ", notice))
        return tuple(notices)

    def _complete_session(self, session: _ExportSession) -> bool:
        self._end_waiting(session)
        ok = False
        try:
            notices = self._collect_notices(session)
            if notices and not self.ask_notices(notices):
                return False
            if self._closed:
                return False
            writer = self.write_pdf if self.write_pdf is not None else write_page_pdf
            try:
                writer(session.page, dict(session.graph_pdfs), session.target)
            except Exception as exc:
                if _is_export_error(exc):
                    self.show_error("書き出せませんでした", str(exc))
                    return False
                if isinstance(exc, PermissionError):
                    self.show_error("書き出せませんでした", LOCKED_FILE_MESSAGE)
                    return False
                if isinstance(exc, OSError):
                    self.show_error(
                        "書き出せませんでした",
                        f"ファイルを書けませんでした（{exc}）。保存先の空き容量や権限を確かめてください。",
                    )
                    return False
                raise
            self._window.show_toast(EXPORTED_TOAST)
            ok = True
            return True
        finally:
            self._busy = False
            self._last_ok = ok
            self.finished.emit(ok)
