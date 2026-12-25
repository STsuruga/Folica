"""Folica のメインウィンドウ。"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6 import QtWidgets as _W
from PySide6.QtCore import QEvent, QObject, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QKeyEvent, QKeySequence, QResizeEvent

from folica.model.arrange import AlignOp, apply_arrange, has_graph_unit, plan_arrange, selection_units, unit_bounds, unit_label
from folica.model.document import Document, Page, PageKind, default_document, new_id
from folica.model.edit import add_page, delete_items, duplicate_items, move_items, update_page
from folica.model.history import History

from . import file_ops
from .align_bar import AlignBar
from .canvas import PageCanvasView
from .header import HeaderBar
from .inspector import InspectorPanel
from .page_tabs import AddPageDialog, PageTabBar
from .shortcuts import handle_key
from .theme import ThemeName, ThemePalette, apply_theme, build_stylesheet, get_palette
from .tool_rail import ToolRail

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

    def __init__(self, theme: ThemeName = "light") -> None:
        super().__init__()
        self._theme_name, self._palette = theme, get_palette(theme)
        self.history, self.current_file = History(default_document()), None
        self._current_page_id: str = self.history.current.pages[0].id
        self.resize(1280, 720)
        self.setMinimumSize(1024, 600)

        root, body = _W.QWidget(), _W.QWidget()
        root_lay, body_lay = _lay(_W.QVBoxLayout, root), _lay(_W.QHBoxLayout, body)
        self._menu = self._build_menu()
        self.tool_rail, self.inspector = ToolRail(), InspectorPanel()
        self.tool_rail.tool_clicked.connect(self._on_tool_clicked)
        self.inspector.page_size_committed.connect(self.update_current_page_size)
        self._inspector_stack = self.inspector.stack
        for w, st in ((self.tool_rail, 0), (self._build_center_area(), 1), (self.inspector, 0)):
            body_lay.addWidget(w, stretch=st)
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

    def _build_menu(self) -> _W.QMenu:
        menu, acts = _W.QMenu(self), {}
        for label, keys, fn in (
            ("新しい図", ["Ctrl+N"], self.new_document), ("開く...", ["Ctrl+O"], self.open_file),
            ("保存", ["Ctrl+S"], self.save_file), ("名前を付けて保存...", ["Ctrl+Shift+S"], self.save_file_as),
            ("", [], None), ("元に戻す", ["Ctrl+Z"], self.undo), ("やり直す", ["Ctrl+Y", "Ctrl+Shift+Z"], self.redo),
            ("", [], None), ("ページ全体を表示", ["Ctrl+0"], self.fit_page),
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
        self._dark_theme_action = menu.addAction("暗い配色にする")
        self._dark_theme_action.setCheckable(True)
        self._dark_theme_action.triggered.connect(lambda _c=False: self.toggle_theme())
        menu.addSeparator()
        menu.addAction("閉じる").triggered.connect(self.close)
        return menu

    def _build_header(self) -> HeaderBar:
        header = HeaderBar()
        self.undo_button, self.redo_button, self.file_tab_label = header.undo_button, header.redo_button, header.file_tab_label
        header.menu_clicked.connect(self._open_menu)
        header.new_clicked.connect(self.new_document)
        header.undo_clicked.connect(self.undo)
        header.redo_clicked.connect(self.redo)
        header.save_clicked.connect(self.save_file)
        header.feature_clicked.connect(self.show_not_implemented)
        return header

    def _build_center_area(self) -> _W.QFrame:
        center, card = _W.QFrame(objectName="centerArea", frameShape=_NO_FRAME), _W.QFrame(objectName="canvasCard", frameShape=_NO_FRAME)
        card_lay, stage = _lay(_W.QVBoxLayout, card), _W.QFrame(objectName="stageArea", frameShape=_NO_FRAME)
        self.page_tabs, self.align_bar, self.canvas_view = PageTabBar(), AlignBar(), PageCanvasView()
        self.page_tabs.page_selected.connect(lambda pid: self.select_page(pid, fit=True))
        self.page_tabs.add_page_requested.connect(self.open_add_page_dialog)
        self.page_tabs.number_clicked.connect(lambda: self.show_not_implemented("(a)(b) を付ける"))
        for sig, slot in (
            (self.align_bar.align_clicked, lambda op, _lbl: self.arrange_selected(op)),
            (self.align_bar.align_hovered, self._preview_arrange),
            (self.align_bar.align_hover_ended, self._clear_arrange_preview),
            (self.align_bar.to_page_changed, lambda _c: self._sync_align_ui()),
            (self.align_bar.use_frames_changed, lambda _c: self._sync_align_ui()),
        ):
            sig.connect(slot)
        self.canvas_view.zoom_changed.connect(self._on_zoom_changed)
        self.canvas_view.document_committed.connect(lambda d: self.apply_document(d, fit=False))
        self.canvas_view.selection_changed.connect(self._on_selection_changed)
        self.canvas_view.tool_finished.connect(lambda: self.set_active_tool("select"))
        self.canvas_view.installEventFilter(self)  # 矢印キー等を QGraphicsView より先に捕捉
        _lay(_W.QVBoxLayout, stage).addWidget(self.canvas_view)
        for w, st in ((self.page_tabs, 0), (self.align_bar, 0), (stage, 1)):
            card_lay.addWidget(w, stretch=st)
        _lay(_W.QVBoxLayout, center, (10, 10, 10, 10)).addWidget(card)
        return center

    def _build_status_bar(self) -> _W.QFrame:
        bar = _W.QFrame(objectName="statusBarRow", frameShape=_NO_FRAME, minimumHeight=26, maximumHeight=26)
        lay = _lay(_W.QHBoxLayout, bar, (12, 0, 12, 0), 16)
        self.status_message_label, self.selection_count_label, self.zoom_label = (
            _lbl("準備完了", role="status"), _lbl("0 個を選択", role="status"), _lbl("100%", role="status"),
        )
        self.canvas_view.status_hint_changed.connect(self.status_message_label.setText)
        self.theme_toggle_button = _W.QPushButton("暗い配色", minimumHeight=20, maximumHeight=20)
        self.theme_toggle_button.setProperty("role", "themeToggle")
        self.theme_toggle_button.setObjectName("themeToggleButton")
        self.theme_toggle_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.theme_toggle_button.clicked.connect(lambda _c=False: self.toggle_theme())
        for w, st in ((self.status_message_label, 1), (self.selection_count_label, 0), (self.zoom_label, 0), (self.theme_toggle_button, 0)):
            lay.addWidget(w, stretch=st)
        return bar

    def _open_menu(self) -> None: self._menu.exec(self.header.menu_button.mapToGlobal(QPoint(0, self.header.menu_button.height() + 2)))
    def _on_zoom_changed(self, z: float) -> None: self.zoom_label.setText(f"{round(z * 100)}%")
    def _ask_unsaved_choice(self) -> file_ops.UnsavedChoice: return file_ops.ask_unsaved_choice(self)
    def _show_error(self, title: str, message: str) -> None: file_ops.show_storage_error(self, title, message)
    def fit_page(self) -> float: return self.canvas_view.fit_page()
    def save_file(self) -> bool: return self.save_file_as(self.current_file)
    def undo(self) -> bool: return self._step_history(self.history.undo)
    def redo(self) -> bool: return self._step_history(self.history.redo)
    def toggle_theme(self) -> None: self.set_theme("light" if self._theme_name == "dark" else "dark")
    def update_current_page_size(self, w: float, h: float) -> bool:
        return self.apply_document(update_page(self.document, self._current_page_id, width=w, height=h), fit=False)
    def show_not_implemented(self, feature_name: str | None = None) -> None:
        self._show_toast(f"「{feature_name}」はまだ作っていません" if feature_name else "まだ作っていません")
    def _on_tool_clicked(self, tid: str, lbl: str) -> None:
        self.set_active_tool(tid) if self.canvas_view.has_tool(tid) else self.show_not_implemented(lbl)
    def set_active_tool(self, tool_id: str) -> None:
        self.tool_rail.set_active_tool(tool_id)
        self.canvas_view.set_active_tool(tool_id)
        self.canvas_view.setFocus()
    def _on_selection_changed(self, ids: tuple[str, ...]) -> None:
        self.selection_count_label.setText(f"{len(ids)} 個を選択")
        self._sync_align_ui()
    def _clear_arrange_preview(self) -> None: self.canvas_view.overlay_layer.clear_arrange_preview()
    def _arrange_plan(self, op: AlignOp):
        page = self.current_page
        return plan_arrange(
            page, self.selected_ids, op, to_page=self.align_bar.to_page, use_frames=self.align_bar.use_frames,
            graph_frames=self.canvas_view.graph_frames(page), text_sizes=self.canvas_view.measure_page_text_sizes(page),
        )
    def _preview_arrange(self, op: AlignOp) -> None:
        plan, ov = self._arrange_plan(op), self.canvas_view.overlay_layer
        ov.set_arrange_preview(plan.targets, plan.line) if plan is not None else ov.clear_arrange_preview()
    def _sync_align_ui(self) -> None:
        self._clear_arrange_preview()
        page = self.current_page
        units = selection_units(page, self.selected_ids)
        self.align_bar.update_state(
            unit_count=len(units), basis_name=unit_label(page, units[0]) if units else None, has_graph=has_graph_unit(page, units),
        )
        rect = unit_bounds(
            page, units[0], use_frames=self.align_bar.use_frames,
            graph_frames=self.canvas_view.graph_frames(page), text_sizes=self.canvas_view.measure_page_text_sizes(page),
        ) if len(units) >= 2 and not self.align_bar.to_page else None
        self.canvas_view.overlay_layer.set_basis_rect(rect)
    def arrange_selected(self, op: AlignOp) -> bool:
        if not self.finish_editing():
            return False
        self._clear_arrange_preview()
        plan, page = self._arrange_plan(op), self.current_page
        if plan is None:
            if op in ("sw", "sh") and len(selection_units(page, self.selected_ids)) >= 2:
                self._show_toast(f"{'幅' if op == 'sw' else '高さ'}を変えられるのは、グラフと四角と丸だけです")
            return False
        return self.apply_document(apply_arrange(self.document, page.id, plan), fit=False)

    def _position_toast(self) -> None:
        if self.toast_label.text():
            self.toast_label.setMaximumWidth(max(160, self.width() - 48))
            self.toast_label.adjustSize()
            self.toast_label.move((self.width() - self.toast_label.width()) // 2, max(8, self.height() - self.toast_label.height() - 44))

    def _show_toast(self, message: str) -> None:
        self.status_message_label.setText(message)
        self.toast_label.setText(message)
        self._position_toast()
        self.toast_label.show()
        self.toast_label.raise_()
        self._toast_timer.start()

    def _sync_document_ui(self, *, fit: bool = False) -> None:
        if all(p.id != self._current_page_id for p in self.document.pages):
            self._current_page_id, fit = self.document.pages[0].id, True
        base = self.current_file.name if self.current_file is not None else "無題"
        display = f"{base} ●" if self.history.is_dirty else base
        self.file_tab_label.setText(display)
        self.file_tab_label.setToolTip(str(self.current_file) if self.current_file is not None else base)
        self.setWindowTitle(f"Folica - {display}")
        for w, ok in ((self.undo_button, self.history.can_undo), (self._undo_action, self.history.can_undo),
                      (self.redo_button, self.history.can_redo), (self._redo_action, self.history.can_redo)):
            w.setEnabled(ok)
        page = self.current_page
        self.page_tabs.set_pages(self.document.pages, page.id)
        self.canvas_view.set_document_page(self.document, page.id, fit=fit)
        self.inspector.set_page(page)
        self._on_zoom_changed(self.canvas_view.zoom_factor)
        self._on_selection_changed(self.canvas_view.selected_ids)

    def _replace_document(self, doc: Document, path: Path | None) -> None:
        self.canvas_view.clear_selection()
        self.history.reset(doc, mark_saved=True)
        self.current_file, self._current_page_id = path, doc.pages[0].id
        self._sync_document_ui(fit=True)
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
        self.finish_editing()
        self.canvas_view.setFocus()
        if page_id != self._current_page_id:
            self.canvas_view.clear_selection()
            self._current_page_id = page_id
            self._sync_document_ui(fit=fit)
        elif fit:
            self._sync_document_ui(fit=True)
        return True

    def add_page_from_preset(self, name: str, width: float, height: float, kind: PageKind) -> Page:
        page = Page(id=new_id(), name=name, width=width, height=height, kind=kind)
        new_doc = add_page(self.document, page)
        self.canvas_view.clear_selection()
        self._current_page_id = page.id
        self.apply_document(new_doc, fit=True)
        return page

    def open_add_page_dialog(self) -> Page | None:
        self.finish_editing()
        dlg = AddPageDialog(self)
        return None if dlg.exec() != _W.QDialog.DialogCode.Accepted else self.add_page_from_preset(*dlg.selected_preset())

    def delete_selected(self) -> bool:
        if not (ids := self.selected_ids):
            return False
        changed = self.apply_document(delete_items(self.document, self._current_page_id, ids), fit=False)
        self.canvas_view.clear_selection()
        return changed

    def duplicate_selected(self) -> bool:
        if not (ids := self.selected_ids):
            return False
        new_doc, new_ids = duplicate_items(self.document, self._current_page_id, ids, dx=4.0, dy=4.0)
        changed = self.apply_document(new_doc, fit=False)
        if changed and new_ids:
            self.canvas_view.set_selected_ids(new_ids)
        return changed

    def nudge_selected(self, dx: float, dy: float) -> bool:
        return False if not self.selected_ids or (dx == 0 and dy == 0) else self.apply_document(
            move_items(self.document, self._current_page_id, self.selected_ids, dx, dy), fit=False,
        )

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
        return file_ops.confirm_discard_or_save(self.history.is_dirty, self._ask_unsaved_choice, self.save_file)

    def new_document(self, *, prompt_if_dirty: bool = True) -> bool:
        if prompt_if_dirty and not self.confirm_discard_or_save():
            return False
        self._replace_document(default_document(), None)
        self.status_message_label.setText("新しい図を作りました")
        return True

    def open_file(self, path: Path | str | None = None, *, prompt_if_dirty: bool = True) -> bool:
        if prompt_if_dirty and not self.confirm_discard_or_save():
            return False
        if (loaded := file_ops.load_with_feedback(self, path, self._show_error)) is None:
            return False
        self._replace_document(*loaded)
        self._show_toast("開きました")
        return True

    def save_file_as(self, path: Path | str | None = None) -> bool:
        if not self.finish_editing():
            self._show_toast("まだ保存していません。入れた数を直してから、もう一度保存してください")
            return False
        if (saved := file_ops.save_with_feedback(self, self.history.current, path, self.current_file, self._show_error)) is None:
            return False
        self.current_file = saved
        self.history.mark_saved()
        self._sync_document_ui(fit=False)
        self._show_toast("保存しました")
        return True

    def finish_editing(self) -> bool:
        """打ちかけのものを確定する。中身を変える・保存する・閉じる前に必ず呼ぶ。使えない値なら False。"""
        return self.inspector.commit_pending()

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
        event.accept() if self.confirm_discard_or_save() else event.ignore()

    def set_theme(self, name: ThemeName) -> None:
        palette = get_palette(name)
        self._theme_name, self._palette = name, palette
        app = _W.QApplication.instance()
        apply_theme(app, name) if isinstance(app, _W.QApplication) else self.setStyleSheet(build_stylesheet(palette))
        for w in (self.header, self.tool_rail, self.align_bar, self.page_tabs):
            w.update_icons(palette)
        self.canvas_view.apply_palette(palette)
        self._dark_theme_action.setChecked(name == "dark")
        self.theme_toggle_button.setText("明るい配色" if name == "dark" else "暗い配色")
        self.theme_changed.emit(name)
