"""Folica のメインウィンドウ。"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6 import QtWidgets as _W
from PySide6.QtCore import QEvent, QObject, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QCloseEvent, QKeyEvent, QKeySequence, QResizeEvent

from folica.model.document import NO_MARGINS, Document, Margins, Page, PageKind, default_document, new_id
from folica.model.edit import (
    add_page,
    group_items,
    move_items,
    ungroup_items,
)
from folica.model.history import History
from folica.model.layers import delete_unlocked_visible_items, duplicate_visible_items, expand_move_ids
from folica.model.renders import KeptRender
from folica.model.snap_points import SnapKinds
from folica.receive import start_folica
from folica.render.base import GraphRenderer
from folica.render.fake import FakeRenderer

from . import file_ops
from .align_bar import AlignBar
from .arrange_controller import ArrangeController
from .backup_controller import BackupController
from .canvas import PageCanvasView
from .clipboard_controller import ClipboardController
from .export_controller import ExportController
from .graph_controller import GraphController
from .graph_drop import GraphDropHandler
from .graph_edit_controller import GraphEditController
from .header import HeaderBar
from .inspector import InspectorPanel
from .inspector_controller import InspectorController
from .layers_controller import LayersController
from .page_tabs import PageTabBar
from .parts_controller import PartsController
from .parts_panel import PartsPanel
from .picture_controller import PictureController
from .powerpoint_controller import PowerPointController
from .receive_controller import ReceiveController
from .rulers import RulerFrame
from .settings import checks_updates, keep_snap_kinds, snap_kinds
from .share_controller import ShareController
from .sheet_controller import SheetController
from .sheet_list import SheetList
from .shortcuts import handle_key
from .text_bar_controller import TextBarController
from .theme import ThemeName, ThemePalette, apply_theme, build_stylesheet, get_palette
from .tool_rail import ToolRail
from .update_controller import UpdateController
from .zoom_bar import ZoomBar

_NO_FRAME = _W.QFrame.Shape.NoFrame


def _lay(cls, parent=None, m=(0, 0, 0, 0), sp=0):
    lay = cls(parent)
    lay.setContentsMargins(*m)
    lay.setSpacing(sp)
    return lay


def _lbl(text: str, *, name: str = "", role: str = "") -> _W.QLabel:
    w = _W.QLabel(text, objectName=name)
    if role:
        w.setProperty("role", role)
    return w


class MainWindow(_W.QMainWindow):
    """Folica の基本 5 領域とファイル・履歴・ページ・選択操作を備えたメインウィンドウ。"""

    theme_changed = Signal(str)
    document_changed = Signal(object)

    def __init__(self, theme: ThemeName = "light", renderer: GraphRenderer | None = None) -> None:
        super().__init__()
        self._theme_name, self._palette = theme, get_palette(theme)
        self._graph_renderer: GraphRenderer = renderer if renderer is not None else FakeRenderer(parent=self)
        self.history, self.current_file = History(default_document()), None
        self._current_page_id: str = self.history.current.pages[0].id
        self.resize(1280, 720)
        self.setMinimumSize(1120, 640)

        root, body = _W.QWidget(), _W.QWidget()
        root_lay, body_lay = _lay(_W.QVBoxLayout, root), _lay(_W.QHBoxLayout, body)
        self._menu = self._build_menu()
        self.tool_rail, self.inspector = ToolRail(), InspectorPanel()
        self.tool_rail.tool_clicked.connect(self._on_tool_clicked)
        self._inspector_stack = self.inspector.stack
        self.parts_panel, self.sheet_list = PartsPanel(), SheetList()
        self.start_window: Callable[[], None] = start_folica
        center = self._build_center_area()
        self.canvas_view.snap_kinds = snap_kinds()
        for w, st in ((self.tool_rail, 0), (self.parts_panel, 0), (self.sheet_list, 0), (center, 1), (self.inspector, 0)):
            body_lay.addWidget(w, stretch=st)
        self.parts = PartsController(self, self.parts_panel)
        self.export_controller = ExportController(self)
        self.powerpoint = PowerPointController(self)
        self.share = ShareController(self)
        self.header = self._build_header()
        for w, st in ((self.header, 0), (body, 1), (self._build_status_bar(), 0)):
            root_lay.addWidget(w, stretch=st)
        self.setCentralWidget(root)

        self.toast_label = _W.QLabel("", self, objectName="toastLabel", alignment=Qt.AlignmentFlag.AlignCenter)
        self.toast_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.toast_label.hide()
        self._toast_timer = QTimer(self, singleShot=True, interval=3500)
        self._toast_timer.timeout.connect(self.toast_label.hide)
        self.set_theme(theme)
        self._sync_document_ui(fit=True)
        self.set_active_tool("select")
        # マウスで押したボタンにキーの行き先が移ると、矢印キーや Space が図に効かなくなる。
        for button in self.findChildren(_W.QAbstractButton):
            button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.canvas_view.setFocus()
        self.backup = BackupController(self)
        self.receive = ReceiveController(self)
        self.updates = UpdateController(self)

    @property
    def theme_name(self) -> ThemeName: return self._theme_name

    @property
    def palette_colors(self) -> ThemePalette: return self._palette

    @property
    def document(self) -> Document: return self.history.current

    @property
    def current_page_id(self) -> str: return self._current_page_id

    @property
    def selected_ids(self) -> tuple[str, ...]: return self.canvas_view.selected_ids

    @property
    def current_page(self) -> Page:
        return next((p for p in self.document.pages if p.id == self._current_page_id), self.document.pages[0])

    @property
    def shown_page(self) -> Page:
        """打ちかけの文字も入った、今見えているページ。"""
        page = self.canvas_view.page if self.canvas_view.is_editing_text else None
        return page if page is not None else self.current_page

    def _build_menu(self) -> _W.QMenu:
        menu, acts = _W.QMenu(self), {}
        for label, keys, fn in (
            ("新しいウィンドウ", ["Ctrl+N"], self.open_new_window), ("開く...", ["Ctrl+O"], self.open_file),
            ("保存", ["Ctrl+S"], self.save_file), ("名前を付けて保存...", ["Ctrl+Shift+S"], self.save_file_as),
            ("データを抜いて保存...", [], lambda: self.share.save_copy()),
            ("保存していない図を戻す...", [], lambda: self.backup.offer(tell_if_none=True)),
            ("Graphica で直したグラフを取り戻す...", [], lambda: self.graph_edit.offer_restore_dialog()),
            ("", [], None), ("元に戻す", ["Ctrl+Z"], self.undo), ("やり直す", ["Ctrl+Y", "Ctrl+Shift+Z"], self.redo),
            ("", [], None), ("全体を表示", ["Ctrl+0"], self.fit_page),
        ):
            if fn is None:
                menu.addSeparator()
                continue
            a = menu.addAction(label)
            a.setShortcuts([QKeySequence(k) for k in keys])
            a.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
            a.triggered.connect(lambda _c=False, cb=fn: cb())
            self.addAction(a)  # メニューが閉じていてもショートカットを有効にする
            acts[label] = a
        self._undo_action, self._redo_action = acts["元に戻す"], acts["やり直す"]
        menu.addSeparator()
        self.snap_actions = self._build_snap_menu(menu.addMenu("吸い付き"))
        self._dark_theme_action = menu.addAction("ダークモード")
        self._dark_theme_action.setCheckable(True)
        self._dark_theme_action.triggered.connect(lambda _c=False: self.toggle_theme())
        menu.addSeparator()
        update_menu = menu.addMenu("更新")
        update_menu.addAction("新しい版を確かめる...").triggered.connect(lambda _c=False: self.updates.check_now())
        self.update_check_action = update_menu.addAction("起動したときに確かめる")
        self.update_check_action.setCheckable(True)
        self.update_check_action.setChecked(checks_updates())
        self.update_check_action.triggered.connect(lambda on: self.updates.set_checking(on))
        menu.addAction("閉じる").triggered.connect(self.close)
        return menu

    def _build_snap_menu(self, menu: _W.QMenu) -> dict[str, QAction]:
        kinds, made = snap_kinds(), {}
        labels = {"lines": "端と中心の線", "points": "端・中点・角・中心の点", "paths": "線の上と交点", "spacing": "同じ間隔"}
        for name, label in labels.items():
            made[name] = action = menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(getattr(kinds, name))
            action.toggled.connect(lambda _on: self._apply_snap_kinds())
        return made

    def _apply_snap_kinds(self) -> None:
        self.canvas_view.snap_kinds = kinds = SnapKinds(**{name: a.isChecked() for name, a in self.snap_actions.items()})
        keep_snap_kinds(kinds)

    def _build_header(self) -> HeaderBar:
        header = HeaderBar()
        self.undo_button, self.redo_button, self.file_tab_label = header.undo_button, header.redo_button, header.file_tab_label
        header.menu_clicked.connect(self._open_menu)
        header.undo_clicked.connect(self.undo)
        header.redo_clicked.connect(self.redo)
        header.save_clicked.connect(self.save_file)
        header.export_clicked.connect(self.export_controller.export_current_page)
        header.copy_clicked.connect(self.powerpoint.copy)
        header.copy_way_clicked.connect(self.powerpoint.copy_choosing_way)
        header.swap_clicked.connect(self.powerpoint.swap)
        return header

    def _build_center_area(self) -> _W.QFrame:
        center, card = _W.QFrame(objectName="centerArea", frameShape=_NO_FRAME), _W.QFrame(objectName="canvasCard", frameShape=_NO_FRAME)
        card_lay, stage = _lay(_W.QVBoxLayout, card), _W.QFrame(objectName="stageArea", frameShape=_NO_FRAME)
        self.page_tabs, self.align_bar, self.canvas_view = PageTabBar(), AlignBar(), PageCanvasView()
        self.sheets = SheetController(self)
        self.page_tabs.add_page_requested.connect(self.sheets.add_tab)
        self.arrange = ArrangeController(self)
        self.inspector_link = InspectorController(self)
        self.layers_link = LayersController(self)
        self.clipboard_link = ClipboardController(self)
        self.page_tabs.number_clicked.connect(self.layers_link.number_graphs)
        self.page_tabs.template_chosen.connect(self.arrange.use_template)
        self.text_bar_link = TextBarController(self.canvas_view)
        self.graph_controller = GraphController(self._graph_renderer, self.canvas_view, parent=self)
        self.graph_controller.visuals_updated.connect(self.arrange.refresh_basis)
        self.graph_controller.visuals_updated.connect(self.sheets.refresh_soon)
        self.graph_drop = GraphDropHandler(self)
        self.pictures = PictureController(self)
        self.graph_edit = GraphEditController(self)
        self.canvas_view.zoom_changed.connect(self._on_zoom_changed)
        self.canvas_view.document_committed.connect(lambda d: self.apply_document(d, fit=False))
        self.canvas_view.selection_changed.connect(self._on_selection_changed)
        self.canvas_view.tool_finished.connect(lambda: self.set_active_tool("select"))
        self.canvas_view.shape_freed.connect(lambda had_text: self.show_toast(
            "自由な形に変わりました。中の文字は、別の文字にしました" if had_text else "自由な形に変わりました"))
        self.canvas_view.graph_open_requested.connect(self.graph_edit.open_graph)
        self.canvas_view.installEventFilter(self)  # 矢印キー等を QGraphicsView より先に捕捉
        self.rulers = RulerFrame(self.canvas_view)
        _lay(_W.QVBoxLayout, stage).addWidget(self.rulers)
        for w, st in ((self.page_tabs, 0), (self.align_bar, 0), (stage, 1)):
            card_lay.addWidget(w, stretch=st)
        _lay(_W.QVBoxLayout, center).addWidget(card)
        return center

    def _build_status_bar(self) -> _W.QFrame:
        bar = _W.QFrame(objectName="statusBarRow", frameShape=_NO_FRAME, minimumHeight=32, maximumHeight=32)
        lay = _lay(_W.QHBoxLayout, bar, (12, 0, 12, 0), 16)
        self.status_message_label, self.selection_count_label = _lbl("準備完了", role="status"), _lbl("0 個を選択", role="status")
        self.zoom_bar = ZoomBar()
        self.zoom_label = self.zoom_bar.percent_button
        self.zoom_bar.zoom_requested.connect(self.canvas_view.set_zoom)
        self.zoom_bar.fit_requested.connect(self.fit_page)
        self.canvas_view.status_hint_changed.connect(self.status_message_label.setText)
        self.theme_toggle_button = _W.QPushButton("ダークモード", minimumHeight=24, maximumHeight=24)
        self.theme_toggle_button.setProperty("role", "themeToggle")
        self.theme_toggle_button.setObjectName("themeToggleButton")
        self.theme_toggle_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.theme_toggle_button.clicked.connect(lambda _c=False: self.toggle_theme())
        for w, st in ((self.status_message_label, 1), (self.selection_count_label, 0), (self.theme_toggle_button, 0), (self.zoom_bar, 0)):
            lay.addWidget(w, stretch=st)
        return bar

    def _open_menu(self) -> None: self._menu.exec(self.header.menu_button.mapToGlobal(QPoint(0, self.header.menu_button.height() + 2)))

    def _on_zoom_changed(self, z: float) -> None: self.zoom_bar.set_zoom(z, self.canvas_view.is_fitted)

    def _ask_unsaved_choice(self) -> file_ops.UnsavedChoice: return file_ops.ask_unsaved_choice(self)

    def _show_error(self, title: str, message: str) -> None: file_ops.show_storage_error(self, title, message)

    def fit_page(self) -> float: return self.canvas_view.fit_page()

    def save_file(self) -> bool: return self.save_file_as(self.current_file)

    def undo(self) -> bool: return self._step_history(self.history.undo)

    def redo(self) -> bool: return self._step_history(self.history.redo)

    def toggle_theme(self) -> None: self.set_theme("light" if self._theme_name == "dark" else "dark")

    def show_not_implemented(self, feature_name: str | None = None) -> None:
        self.show_toast(f"「{feature_name}」はまだ作っていません" if feature_name else "まだ作っていません")

    def _on_tool_clicked(self, tid: str, lbl: str) -> None:
        if tid == "parts":
            self.parts.toggle()
        else:
            self.set_active_tool(tid) if self.canvas_view.has_tool(tid) else self.show_not_implemented(lbl)

    def set_active_tool(self, tool_id: str) -> None:
        self.tool_rail.set_active_tool(tool_id)
        self.canvas_view.set_active_tool(tool_id)
        self.canvas_view.setFocus()

    def _on_selection_changed(self, ids: tuple[str, ...]) -> None:
        self.selection_count_label.setText(f"{len(ids)} 個を選択")
        self.inspector_link.sync()
        self.arrange.sync()
        self.layers_link.sync_selection()

    def _position_toast(self) -> None:
        if self.toast_label.text():
            self.toast_label.setMaximumWidth(max(160, self.width() - 48))
            self.toast_label.adjustSize()
            self.toast_label.move((self.width() - self.toast_label.width()) // 2, max(8, self.height() - self.toast_label.height() - 44))

    def show_toast(self, message: str) -> None:
        self.status_message_label.setText(message)
        self.toast_label.setText(message)
        self._position_toast()
        self.toast_label.show()
        self.toast_label.raise_()
        self._toast_timer.start()

    def _sync_document_ui(self, *, fit: bool = False) -> None:
        if all(p.id != self._current_page_id for p in self.document.pages):
            before = self._size_shown
            self._current_page_id = self.sheets.fallback(self.document)
            fit = fit or (self.current_page.width, self.current_page.height) != before
        base = self.current_file.name if self.current_file is not None else "無題"
        display = f"{base} ●" if self.history.is_dirty else base
        self.file_tab_label.setText(display)
        self.file_tab_label.setToolTip(str(self.current_file) if self.current_file is not None else base)
        self.setWindowTitle(f"Folica - {display}")
        for w, ok in ((self.undo_button, self.history.can_undo), (self._undo_action, self.history.can_undo),
                      (self.redo_button, self.history.can_redo), (self._redo_action, self.history.can_redo)):
            w.setEnabled(ok)
        page = self.current_page
        self._size_shown = page.width, page.height
        self.sheets.sync()
        self.graph_controller.sync_page(self.document, page.id)
        self.canvas_view.set_document_page(self.document, page.id, fit=fit)
        self._on_zoom_changed(self.canvas_view.zoom_factor)
        self._on_selection_changed(self.canvas_view.selected_ids)

    def _replace_document(
        self,
        doc: Document,
        path: Path | None,
        renders: tuple[KeptRender, ...] = (),
        *,
        is_new: bool = False,
    ) -> None:
        self.export_controller.cancel()
        self.powerpoint.cancel()
        self.canvas_view.clear_selection()
        self.history.reset(doc, mark_saved=True)
        self.current_file, self._current_page_id = path, doc.pages[0].id
        self.graph_controller.reset(renders)
        self.sheets.forget()
        self._sync_document_ui(fit=True)
        self.graph_edit.document_replaced(is_new=is_new)
        self.backup.file_changed()
        self.document_changed.emit(self.history.current)

    def apply_document(self, new_doc: Document, *, fit: bool = False) -> bool:
        changed = self.history.push(new_doc)
        if changed:
            self._sync_document_ui(fit=fit)
            self.document_changed.emit(self.history.current)
        return changed

    def select_page(self, page_id: str, *, fit: bool = True) -> bool:
        if all(p.id != page_id for p in self.document.pages):
            return False
        if not self.ready_to_leave():
            return False
        self.canvas_view.setFocus()
        if page_id != self._current_page_id:
            self.canvas_view.clear_selection()
            self._current_page_id = page_id
            self._sync_document_ui(fit=fit)
        elif fit:
            self._sync_document_ui(fit=True)
        return True

    def add_page_from_preset(self, name: str, width: float, height: float, kind: PageKind, margins: Margins = NO_MARGINS) -> Page:
        page = Page(id=new_id(), name=name, width=width, height=height, kind=kind, margins=margins)
        self.show_after(add_page(self.document, page), page.id, fit=True)
        return page

    def show_after(self, doc: Document, page_id: str, *, fit: bool) -> bool:
        """中身を変え、変えた後のシートを見せる。"""
        if page_id != self._current_page_id:
            self.canvas_view.clear_selection()
            self._current_page_id = page_id
        return self.apply_document(doc, fit=fit)

    def ready_to_leave(self) -> bool:
        """別のシートに移ってよいか。使えない値が打ってあれば、1度とどまって知らせる(欄は元の数に戻り、理由が出ている)。"""
        if self.finish_editing():
            return True
        self.show_toast("入れた数は使えないので、元の数に戻しました")
        return False

    def delete_selected(self) -> bool:
        self.finish_editing()
        if not (ids := self.selected_ids):
            return False
        ungrouped = self.canvas_view.active_tool_name == "direct"
        new_doc, deleted, skipped_locked = delete_unlocked_visible_items(
            self.document, self._current_page_id, ids, ungrouped=ungrouped,
        )
        changed = self.apply_document(new_doc, fit=False) if deleted else False
        if skipped_locked:
            self.show_toast("ロック中のものは消していません")
        return changed

    def duplicate_selected(self) -> bool:
        self.finish_editing()
        if not (ids := self.selected_ids):
            return False
        new_doc, new_ids = duplicate_visible_items(self.document, self._current_page_id, ids, dx=4.0, dy=4.0)
        changed = self.apply_document(new_doc, fit=False)
        if changed and new_ids:
            self.canvas_view.set_selected_ids(new_ids)
        return changed

    def nudge_selected(self, dx: float, dy: float) -> bool:
        self.finish_editing()
        if not self.selected_ids or (dx == 0 and dy == 0):
            return False
        move_ids = expand_move_ids(
            self.current_page, self.selected_ids, ungrouped=self.canvas_view.active_tool_name == "direct",
        )
        return False if not move_ids else self.apply_document(
            move_items(self.document, self._current_page_id, move_ids, dx, dy), fit=False,
        )

    def group_selected(self) -> bool:
        if not self.finish_editing() or not (ids := self.selected_ids):
            return False
        return self.apply_document(group_items(self.document, self._current_page_id, ids), fit=False)

    def ungroup_selected(self) -> bool:
        if not self.finish_editing() or not (ids := self.selected_ids):
            return False
        return self.apply_document(ungroup_items(self.document, self._current_page_id, ids), fit=False)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.canvas_view and event.type() == QEvent.Type.KeyPress and isinstance(event, QKeyEvent):
            if handle_key(self, event):
                return True
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if not handle_key(self, event):
            super().keyPressEvent(event)

    def confirm_discard_or_save(self) -> bool:
        self.finish_editing()
        self.graph_edit.flush_pending()
        while self.history.is_dirty:
            before = self.history.current
            self.graph_edit.pause()
            try:
                choice = self._ask_unsaved_choice()
            finally:
                self.graph_edit.resume()
            if choice == "cancel":
                return False
            self.graph_edit.flush_pending()
            if self.history.current != before:
                continue
            if choice == "save":
                return self.save_file()
            return True
        return True

    def open_new_window(self) -> None:
        self.finish_editing()
        try:
            self.start_window()
        except OSError:
            self.show_toast("新しいウィンドウを開けませんでした。Folica をもう一度起動してください")
            return
        self.show_toast("新しいウィンドウを開いています")

    def new_document(self, *, prompt_if_dirty: bool = True) -> bool:
        if prompt_if_dirty and not self.confirm_discard_or_save():
            return False
        self._replace_document(default_document(), None, is_new=True)
        self.status_message_label.setText("新しい図を作りました")
        return True

    def open_file(self, path: Path | str | None = None, *, prompt_if_dirty: bool = True) -> bool:
        target = Path(path) if path is not None else file_ops.choose_open_path(self)
        if target is None:
            return False
        if prompt_if_dirty and not self.confirm_discard_or_save():
            return False
        if (loaded := file_ops.load_with_feedback(self, target, self._show_error)) is None:
            return False
        self._replace_document(*loaded)
        self.show_toast("開きました")
        return True

    def save_file_as(self, path: Path | str | None = None) -> bool:
        if not self.finish_editing():
            self.show_toast("まだ保存していません。入れた数を直してから、もう一度保存してください")
            return False
        target = Path(path) if path is not None else file_ops.choose_save_path(self, self.current_file)
        if target is None:
            return False
        self.graph_edit.flush_pending()
        doc = self.history.current
        kept = self.graph_controller.kept_for(doc)
        if (saved := file_ops.save_with_feedback(self, doc, target, self.current_file, self._show_error, kept)) is None:
            return False
        self.current_file = saved
        self.history.mark_saved(doc)
        self._sync_document_ui(fit=False)
        self.backup.file_changed()
        self.show_toast("保存しました")
        return True

    def finish_editing(self) -> bool:
        """打ちかけのものを確定する。中身を変える・保存する・閉じる前に必ず呼ぶ。使えない値なら False。"""
        numbers_ok = self.inspector.commit_pending()
        self.page_tabs.finish_editing()
        self.inspector.layers_panel.finish_editing()
        self.canvas_view.text_editor.finish()
        self.canvas_view.finish_active_tool()
        return numbers_ok

    def _step_history(self, step: Callable[[], Document | None]) -> bool:
        self.finish_editing()
        if step() is None:
            return False
        self._sync_document_ui(fit=False)
        self.document_changed.emit(self.history.current)
        return True

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self.toast_label.isVisible():
            self._position_toast()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.confirm_discard_or_save():
            self.export_controller.close()
            self.powerpoint.close()
            self.graph_controller.shutdown()
            self._graph_renderer.close()
            self.graph_edit.close()
            self.backup.close()
            event.accept()
        else:
            event.ignore()

    def set_theme(self, name: ThemeName) -> None:
        palette = get_palette(name)
        self._theme_name, self._palette = name, palette
        app = _W.QApplication.instance()
        apply_theme(app, name) if isinstance(app, _W.QApplication) else self.setStyleSheet(build_stylesheet(palette))
        for w in (self.header, self.tool_rail, self.parts_panel, self.align_bar, self.page_tabs, self.inspector,
                  self.sheet_list, self.rulers, self.zoom_bar):
            w.update_icons(palette)
        self.canvas_view.apply_palette(palette)
        self._dark_theme_action.setChecked(name == "dark")
        self.theme_toggle_button.setText("ライトモード" if name == "dark" else "ダークモード")
        self.theme_changed.emit(name)
