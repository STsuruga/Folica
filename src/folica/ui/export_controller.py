"""シートをファイルに書き出す流れ(集める・待つ・知らせる・書く)。

PDF と PNG・TIFF はグラフの PDF から、SVG と PowerPoint のファイルはグラフの SVG から作る。
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QApplication

from folica.model.document import Document, Graph, Id, Page, Picture, Text
from folica.model.picture import CHANGED_NOTE
from folica.model.renders import RenderKey, render_key
from folica.model.sheets import sheet_label, sheets_with
from folica.render.base import NO_DATA, RenderRequest, SvgResult
from folica.ui.canvas.text_layout import measure_text_size_mm
from folica.ui.graph_cache import make_cache_key

from .export_dialog import (
    FILE_KINDS,
    ExportChoice,
    ExportWaitDialog,
    ask_export_notices,
    ask_overwrite_files,
    choose_export_format,
    choose_export_path,
    show_export_error,
)
from .graph_svgs import GraphSvgs, SvgKey
from .powerpoint_dialog import show_report

if TYPE_CHECKING:
    from .main_window import MainWindow

LOCKED_FILE_MESSAGE = "ほかのソフトで開いているかもしれません。閉じてから、もう一度書き出してください"
INVALID_EDIT_TOAST = "まだ書き出していません。入れた数を直してから、もう一度書き出してください"
EXPORTED_TOAST = "書き出しました"
PIXELS_ONLY = "データを抜いて保存したファイルなので、線や文字ではなく、画素の絵(300 dpi)で入ります。"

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


FormatChooser = Callable[[], ExportChoice | None]
SavePathChooser = Callable[[Path, str], Path | None]
OverwriteAsker = Callable[[Sequence[Path]], bool]
ProgressOpener = Callable[[int, int, Callable[[], None]], ExportProgress]
NoticeAsker = Callable[[Sequence[tuple[str, str]]], bool]
ErrorShower = Callable[[str, str], None]
PagePdfWriter = Callable[[Page, Mapping[Id, bytes], Path], None]
PageWriter = Callable[[Page, Mapping[Id, bytes], Path, ExportChoice], Sequence[str]]  # 返すのは、書いた後に見せる文


def default_export_name(current_file: Path | None, page_name: str, suffix: str) -> str:
    """初めのファイル名「<図の名前>_<ページの名前>」と拡張子(使えない文字は _)。"""
    doc_name = current_file.stem if current_file is not None and current_file.stem else "無題"
    raw = f"{doc_name}_{page_name}" if page_name else doc_name
    cleaned = _INVALID_FILENAME_CHARS.sub("_", raw).strip().rstrip(".")
    if not cleaned:
        cleaned = "無題"
    if cleaned.split(".", 1)[0].strip().upper() in _WINDOWS_RESERVED:
        cleaned = f"_{cleaned}"
    return f"{cleaned}{suffix}"


def default_export_path(current_file: Path | None, page_name: str, suffix: str) -> Path:
    """保存先を選ぶ画面に最初に出すパスを返す。"""
    name = default_export_name(current_file, page_name, suffix)
    return current_file.parent / name if current_file is not None else Path(name)


def resolve_export_pages(doc: Document, current_page_id: Id, chosen_sheets: Sequence[Id]) -> tuple[Page, ...]:
    """ExportChoice.sheets(空なら今のシート)から、タブ内のシートの順で書き出すシートを返す。"""
    if not chosen_sheets:
        page = next((p for p in doc.pages if p.id == current_page_id), None)
        return (page,) if page is not None else ()
    existing_ids = {p.id for p in doc.pages}
    anchor_id = current_page_id if current_page_id in existing_ids else next(
        (sid for sid in chosen_sheets if sid in existing_ids), "",
    )
    if not anchor_id:
        return ()
    wanted = set(chosen_sheets)
    return tuple(p for p in sheets_with(doc, anchor_id) if p.id in wanted)


def numbered_export_paths(
    doc: Document,
    pages: Sequence[Page],
    target: Path,
    export_format: str,
) -> tuple[Path, ...]:
    """書き出すファイル名の並び。1枚か PDF・PowerPoint はそのまま、複数の画像・SVG はタブ内の番号(1〜)を付ける。"""
    if export_format in ("pdf", "pptx") or len(pages) <= 1:
        return (target,)
    tab_ids = [s.id for s in sheets_with(doc, pages[0].id)]
    return tuple(
        target.with_name(f"{target.stem}_{tab_ids.index(page.id) + 1}{target.suffix}")
        for page in pages
    )


def write_page_pdf(page: Page, graph_pdfs: Mapping[Id, bytes], target: Path) -> None:
    """1 ページの PDF を書く既定の入口。本体は folica.export.pdf にある。"""
    from folica.export.pdf import write_page_pdf as _write_page_pdf

    _write_page_pdf(page, graph_pdfs, target)


def write_pages_pdf(
    pages: Sequence[Page],
    graph_pdfs: Mapping[Id, bytes],
    target: Path,
    *,
    doc: Document | None = None,
) -> None:
    """複数シートを 1 つの PDF に書く入口。"""
    from folica.export.pdf import write_pages_pdf as _write_pages_pdf

    _write_pages_pdf(pages, graph_pdfs, target, doc=doc)


def write_page_file(page: Page, graphs: Mapping[Id, bytes], target: Path, choice: ExportChoice) -> Sequence[str]:
    """PDF のほかの形で 1 シートを書く。graphs は、raster なら PDF、ほかは SVG。"""
    from folica.export.files import ExportError

    if choice.format == "raster":
        from folica.export.raster import write_page_image

        write_page_image(page, graphs, target, choice.dpi)
        return ()
    if choice.format == "svg":
        from folica.export.svg import write_page_svg

        write_page_svg(page, graphs, target, as_shapes=choice.text_as_shapes)
        return ()
    from folica.powerpoint.output import PowerPointError, save_page

    sizes = {item.id: measure_text_size_mm(item.text) for item in page.items if isinstance(item, Text)}
    try:
        outcome = save_page(page, graphs, target, text_sizes=sizes)
    except PowerPointError as exc:
        raise ExportError(str(exc)) from exc
    lines = [f"「{s.name}」は入れられませんでした。{s.reason}" for s in outcome.skipped]
    return (*lines, *(n.message + (f"({n.count} か所)" if n.count > 1 else "") for n in outcome.notices))


def write_pages_file(
    doc: Document,
    pages: Sequence[Page],
    graphs: Mapping[Id, bytes],
    targets: Sequence[Path],
    choice: ExportChoice,
) -> Sequence[str]:
    """PDF のほかの形で複数シートをまとめて書く。"""
    from folica.export.files import ExportError

    if choice.format == "raster":
        from folica.export.raster import write_pages_image

        write_pages_image(pages, graphs, targets, choice.dpi, doc=doc)
        return ()
    if choice.format == "svg":
        from folica.export.svg import write_pages_svg

        write_pages_svg(pages, graphs, targets, as_shapes=choice.text_as_shapes, doc=doc)
        return ()
    from folica.powerpoint.output import PowerPointError, save_pages

    sizes = {
        item.id: measure_text_size_mm(item.text)
        for page in pages
        for item in page.items
        if isinstance(item, Text)
    }
    try:
        outcome = save_pages(pages, graphs, targets[0], text_sizes=sizes, doc=doc)
    except PowerPointError as exc:
        raise ExportError(str(exc)) from exc
    lines = [f"「{s.name}」は入れられませんでした。{s.reason}" for s in outcome.skipped]
    return (*lines, *(n.message + (f"({n.count} か所)" if n.count > 1 else "") for n in outcome.notices))


def _is_export_error(exc: Exception) -> bool:
    try:
        from folica.export.pdf import ExportError
    except ImportError:
        return type(exc).__name__ == "ExportError"
    return isinstance(exc, ExportError) or type(exc).__name__ == "ExportError"


def _format_graph_failure(graph_name: str, reason: str, *, sheet: str = "") -> str:
    name = graph_name or "グラフ"
    detail = reason.strip()
    where = f"シート「{sheet}」の" if sheet else ""
    head = f"{where}「{name}」を描けなかったので、書き出しませんでした。"
    return f"{head}\n{detail}" if detail else head


@dataclass
class _ExportSession:
    doc: Document
    pages: tuple[Page, ...]
    targets: tuple[Path, ...]
    choice: ExportChoice
    page_graphs: tuple[tuple[Page, Graph], ...]
    graph_pdfs: dict[Id, bytes]  # SVG から作る形のときは、SVG
    waiting_by_key: dict[RenderKey, tuple[RenderRequest, list[tuple[Page, Graph]]]] = field(default_factory=dict)
    svg_by_key: dict[RenderKey, tuple[Page, Graph]] = field(default_factory=dict)
    notices: dict[RenderKey, str] = field(default_factory=dict)
    progress: ExportProgress | None = None


class ExportController(QObject):
    """シートを書き出す。画面や書き出し関数はテストから差し替えられる。"""

    finished = Signal(bool)  # 書き出せたら True、やめた・失敗したら False

    def __init__(
        self,
        window: MainWindow,
        *,
        choose_format: FormatChooser | None = None,
        choose_save_path: SavePathChooser | None = None,
        ask_overwrite: OverwriteAsker | None = None,
        open_progress: ProgressOpener | None = None,
        ask_notices: NoticeAsker | None = None,
        show_error: ErrorShower | None = None,
        write_pdf: PagePdfWriter | None = None,
        write_file: PageWriter | None = None,
        show_notes: Callable[[str, Sequence[str]], None] | None = None,
    ) -> None:
        super().__init__(window)
        self._window = window
        self._builtin_save_chooser: SavePathChooser = (
            lambda path, export_format: choose_export_path(self._window, path, export_format)
        )
        self.choose_format: FormatChooser = choose_format or (lambda: choose_export_format(self._window))
        self.choose_save_path: SavePathChooser = choose_save_path or self._builtin_save_chooser
        self.ask_overwrite: OverwriteAsker = ask_overwrite or (
            lambda paths: ask_overwrite_files(self._window, paths)
        )
        self.open_progress: ProgressOpener = open_progress or self._open_wait_dialog
        self.ask_notices: NoticeAsker = ask_notices or (lambda notices: ask_export_notices(self._window, notices))
        self.show_error: ErrorShower = show_error or (lambda title, msg: show_export_error(self._window, title, msg))
        self.write_pdf: PagePdfWriter | None = write_pdf
        self.write_file: PageWriter = write_file or write_page_file
        self.show_notes: Callable[[str, Sequence[str]], None] = show_notes or (
            lambda summary, lines: show_report(self._window, "書き出す", summary, lines)
        )
        self._svgs = GraphSvgs(lambda: window.graph_controller.renderer, self)
        self._svgs.progress.connect(self._on_svg_progress)
        self._svgs.finished.connect(self._on_svgs)
        self._svgs.failed.connect(self._on_svgs_failed)
        self._svg_notices: tuple[tuple[str, str], ...] = ()
        self._failed_svg_sheet = ""
        self._svg_watching = False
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
        self._disconnect_svg_watcher()

    def export_current_page(self) -> bool:
        """選んだシートを書き出す。待ちに入るときと書き出せたときは True、やめた・失敗したときは False。"""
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
            initial_doc = self._window.document
            initial_page = self._window.current_page
            current_file = self._window.current_file

            chosen = self.choose_format()
            if self._closed or chosen is None:
                if not self._closed:
                    self.finished.emit(False)
                return False

            preview_pages = resolve_export_pages(initial_doc, initial_page.id, chosen.sheets)
            if not preview_pages:
                self.finished.emit(False)
                return False
            default_name = (
                sheet_label(initial_doc, preview_pages[0]) if len(preview_pages) == 1 else preview_pages[0].name
            )
            default_path = default_export_path(current_file, default_name, FILE_KINDS[chosen.format][0][1][0])
            numbered_many = chosen.format in ("raster", "svg") and len(preview_pages) > 1
            if numbered_many and self.choose_save_path is self._builtin_save_chooser:
                target = choose_export_path(self._window, default_path, chosen.format, confirm_overwrite=False)
            else:
                target = self.choose_save_path(default_path, chosen.format)
            if self._closed or target is None:
                if not self._closed:
                    self.finished.emit(False)
                return False

            # 選んでいる間に Graphica で保存されたものも入れる。
            # ここから最後まで、この瞬間の Document だけから全部のシートを作る。途中で図が変わっても混ぜない
            if not self._window.finish_editing():
                self._window.show_toast(INVALID_EDIT_TOAST)
                self.finished.emit(False)
                return False
            self._window.graph_edit.flush_pending()
            doc = self._window.document
            pages = resolve_export_pages(doc, initial_page.id, chosen.sheets)
            if not pages:
                self.finished.emit(False)
                return False

            targets = numbered_export_paths(doc, pages, target, chosen.format)
            if numbered_many or len(targets) > 1:
                existing = tuple(p for p in targets if p.exists())
                if existing and not self.ask_overwrite(existing):
                    self.finished.emit(False)
                    return False
                if self._closed:
                    return False

            page_graphs = tuple(
                (page_item, item)
                for page_item in pages
                for item in page_item.items
                if isinstance(item, Graph) and not item.hidden
            )
            if chosen.format in ("svg", "pptx"):
                handoff_to_session = True
                return self._start_svgs(_ExportSession(doc, pages, targets, chosen, page_graphs, {}))
            graph_pdfs: dict[Id, bytes] = {}
            waiting_by_key: dict[RenderKey, tuple[RenderRequest, list[tuple[Page, Graph]]]] = {}
            for page_item, graph in page_graphs:
                project = doc.projects.get(graph.project)
                label = sheet_label(doc, page_item)
                if project is None:
                    self.show_error(
                        "書き出せませんでした",
                        _format_graph_failure(graph.name, "グラフのデータが見つかりません。", sheet=label),
                    )
                    self.finished.emit(False)
                    return False
                kept = self._window.graph_controller.exact_kept(doc, graph)
                if kept is not None and kept.pdf:
                    graph_pdfs[graph.id] = kept.pdf
                    continue
                if project.removed:
                    if kept is None:
                        self.show_error(
                            "書き出せませんでした",
                            _format_graph_failure(graph.name, NO_DATA, sheet=label),
                        )
                        self.finished.emit(False)
                        return False
                    graph_pdfs[graph.id] = kept.image
                    continue
                key = render_key(project, graph.w, graph.h, graph.font_pt, graph.font)
                if key in waiting_by_key:
                    waiting_by_key[key][1].append((page_item, graph))
                else:
                    req = RenderRequest(
                        item_id=graph.id,
                        project=project,
                        width=graph.w,
                        height=graph.h,
                        font_pt=graph.font_pt,
                        font=graph.font,
                    )
                    waiting_by_key[key] = (req, [(page_item, graph)])

            session = _ExportSession(
                doc=doc,
                pages=pages,
                targets=targets,
                choice=chosen,
                page_graphs=page_graphs,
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
                len(page_graphs),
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

    def _start_svgs(self, session: _ExportSession) -> bool:
        for page_item, graph in session.page_graphs:
            project = session.doc.projects.get(graph.project)
            label = sheet_label(session.doc, page_item)
            if project is None:
                self.show_error(
                    "書き出せませんでした",
                    _format_graph_failure(graph.name, "グラフのデータが見つかりません。", sheet=label),
                )
                self._busy = False
                self.finished.emit(False)
                return False
            if project.removed:
                self.show_error("書き出せませんでした", _format_graph_failure(graph.name, NO_DATA, sheet=label))
                self._busy = False
                self.finished.emit(False)
                return False
            key = render_key(project, graph.w, graph.h, graph.font_pt, graph.font)
            session.svg_by_key.setdefault(key, (page_item, graph))
        self._active, self._svg_notices, self._failed_svg_sheet = session, (), ""
        shapes = session.choice.format == "svg" and session.choice.text_as_shapes
        self._connect_svg_watcher()
        self._svgs.collect(session.doc, [(graph, shapes) for _page, graph in session.page_graphs])
        return self._active is session or self._last_ok

    def _connect_svg_watcher(self) -> None:
        if self._svg_watching:
            return
        self._window.graph_controller.renderer.svg_done.connect(self._on_svg_result)
        self._svg_watching = True

    def _disconnect_svg_watcher(self) -> None:
        if not self._svg_watching:
            return
        try:
            self._window.graph_controller.renderer.svg_done.disconnect(self._on_svg_result)
        except (RuntimeError, TypeError):
            pass
        self._svg_watching = False

    def _on_svg_result(self, result: object) -> None:
        session = self._active
        if session is None or not isinstance(result, SvgResult) or result.data:
            return
        pair = session.svg_by_key.get(make_cache_key(result.request))
        if pair is not None:
            self._failed_svg_sheet = sheet_label(session.doc, pair[0])

    def _on_svg_progress(self, done: int, total: int) -> None:
        session = self._active
        if session is None:
            return
        if session.progress is None:
            session.progress = self.open_progress(done, total, lambda: self._cancel_session(session))
        else:
            session.progress.update_progress(done, total)

    def _on_svgs(self, got: Mapping[SvgKey, bytes], notices: tuple[tuple[str, str], ...]) -> None:
        if self._active is not None:
            self._active.graph_pdfs = {item: data for (item, _shapes), data in got.items()}
            self._svg_notices = notices
            self._complete_session(self._active)

    def _on_svgs_failed(self, text: str) -> None:
        session = self._active
        if session is not None:
            sheet = self._failed_svg_sheet
            if not sheet:
                for page_item, graph in session.page_graphs:
                    if text.startswith(f"「{graph.name}」"):
                        sheet = sheet_label(session.doc, page_item)
                        break
            self._end_waiting(session)
            self._busy = self._last_ok = False
            msg = f"シート「{sheet}」の{text}" if sheet and not text.startswith("シート「") else text
            self.show_error("書き出せませんでした", msg)
            self.finished.emit(False)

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
        self._disconnect_svg_watcher()
        progress, session.progress = session.progress, None
        if progress is not None:
            progress.finish()

    def _cancel_session(self, session: _ExportSession, *, notify: bool = True) -> None:
        if self._active is not session:
            return
        self._svgs.cancel()
        self._end_waiting(session)
        self._busy = False
        self._last_ok = False
        if notify:
            self.finished.emit(False)

    def _fail_session(self, session: _ExportSession, graph_name: str, reason: str, *, sheet: str = "") -> None:
        if self._active is not session:
            return
        self._end_waiting(session)
        self._busy = False
        self._last_ok = False
        self.show_error("書き出せませんでした", _format_graph_failure(graph_name, reason, sheet=sheet))
        self.finished.emit(False)

    def _on_pdf_ready(self, request: object, pdf: object) -> None:
        session = self._active
        if self._closed or session is None or not isinstance(request, RenderRequest):
            return
        key = make_cache_key(request)
        entry = session.waiting_by_key.get(key)
        if entry is None:
            return
        expected_req, pairs = entry
        if not isinstance(pdf, (bytes, bytearray)) or not pdf:
            if request.item_id == expected_req.item_id:
                first_page, first_graph = pairs[0]
                self._fail_session(
                    session,
                    first_graph.name,
                    "グラフの PDF を読めませんでした。",
                    sheet=sheet_label(session.doc, first_page),
                )
            return
        session.waiting_by_key.pop(key, None)
        pdf_bytes = bytes(pdf)
        for _page_item, graph in pairs:
            session.graph_pdfs[graph.id] = pdf_bytes
        if session.progress is not None:
            session.progress.update_progress(len(session.graph_pdfs), len(session.page_graphs))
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
        expected_req, pairs = entry
        # 同じ要素でも、この書き出しより前の古い頼みが捨てられただけなら無視する
        if request.item_id != expected_req.item_id:
            return
        first_page, first_graph = pairs[0]
        self._fail_session(session, first_graph.name, reason, sheet=sheet_label(session.doc, first_page))

    def _collect_notices(self, session: _ExportSession) -> tuple[tuple[str, str], ...]:
        many = len(session.pages) > 1
        notices: list[tuple[str, str]] = []
        if session.choice.format != "pptx":  # PowerPoint の分は、作った後の知らせに入る
            for page_item in session.pages:
                prefix = f"{sheet_label(session.doc, page_item)} / " if many else ""
                for item in page_item.items:
                    if isinstance(item, Picture) and not item.hidden and item.clear_color is not None:
                        notices.append((f"{prefix}{item.name or '画像'}", CHANGED_NOTE))
        if session.choice.format in ("svg", "pptx"):
            return (*self._svg_notices, *notices)
        controller = self._window.graph_controller
        for page_item, graph in session.page_graphs:
            prefix = f"{sheet_label(session.doc, page_item)} / " if many else ""
            title = f"{prefix}{graph.name or 'グラフ'}"
            kept = controller.exact_kept(session.doc, graph)
            project = session.doc.projects[graph.project]
            key = render_key(project, graph.w, graph.h, graph.font_pt, graph.font)
            if project.removed and (kept is None or not kept.pdf):
                notices.append((title, PIXELS_ONLY))
            if notice := session.notices.get(key) or (kept.notice if kept is not None else None):
                notices.append((title, notice))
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
            lines: Sequence[str] = ()
            try:
                QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
                try:
                    if session.choice.format == "pdf":
                        if len(session.pages) == 1:
                            writer = self.write_pdf if self.write_pdf is not None else write_page_pdf
                            writer(session.pages[0], dict(session.graph_pdfs), session.targets[0])
                        else:
                            write_pages_pdf(
                                session.pages, dict(session.graph_pdfs), session.targets[0], doc=session.doc,
                            )
                    elif len(session.pages) == 1:
                        lines = self.write_file(
                            session.pages[0], dict(session.graph_pdfs), session.targets[0], session.choice,
                        )
                    else:
                        lines = write_pages_file(
                            session.doc, session.pages, dict(session.graph_pdfs), session.targets, session.choice,
                        )
                finally:
                    QApplication.restoreOverrideCursor()
            except Exception as exc:
                if _is_export_error(exc):
                    msg = str(exc)
                    if len(session.pages) == 1 and msg.startswith("「"):
                        msg = f"シート「{sheet_label(session.doc, session.pages[0])}」の{msg}"
                    self.show_error("書き出せませんでした", msg)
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
            if lines:
                self.show_notes("書き出しました。次のことを確かめてください。", lines)
            else:
                self._window.show_toast(EXPORTED_TOAST)
            ok = True
            return True
        finally:
            self._busy = False
            self._last_ok = ok
            self.finished.emit(ok)
