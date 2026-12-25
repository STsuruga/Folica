"""Folica のメインウィンドウ（T4 選択・移動・拡大縮小接続）。"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6 import QtWidgets as _W
from PySide6.QtCore import QEvent, QObject, QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QKeyEvent, QKeySequence, QResizeEvent

from folica.model.document import Document, Page, PageKind, default_document, new_id
from folica.model.edit import add_page, delete_items, duplicate_items, move_items, update_page
from folica.model.history import History

from . import file_ops
from .align_bar import AlignBar
from .canvas import PageCanvasView
from .icons import load_icon
from .inspector import InspectorPanel
from .page_tabs import AddPageDialog, PageTabBar
from .theme import ThemeName, ThemePalette, apply_theme, build_stylesheet, get_palette
from .tool_rail import ToolRail

_NO_FRAME = _W.QFrame.Shape.NoFrame
_SELECT_HINT = "クリックで選ぶ。Shift で足す。何もない所から引いて囲む"
_TEXT_INPUT_TYPES = (_W.QLineEdit, _W.QTextEdit, _W.QPlainTextEdit, _W.QAbstractSpinBox)
_ARROW_DELTAS = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0), Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}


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
        self._icon_entries: list[tuple[_W.QAbstractButton, str, int, bool]] = []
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
        for w, st in ((self._build_header(), 0), (body, 1), (self._build_status_bar(), 0)):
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

    def _wire(self, btn: _W.QAbstractButton, role: str, *, name: str = "", tip: str = "", icon: str | None = None,
              isz: int = 20, primary: bool = False, feat: str | None = None, fn: Callable | None = None):
        btn.setProperty("role", role)
        btn.setObjectName(name)
        btn.setToolTip(tip)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cb = fn if fn is not None else (lambda lbl=feat: self.show_not_implemented(lbl))
        btn.clicked.connect(lambda _c=False, f=cb: f())
        if icon is not None:
            self._icon_entries.append((btn, icon, isz, primary))
        return btn

    def _ib(self, icon: str, tip: str, *, feat: str | None = None, sz: tuple[int, int] = (32, 32),
            isz: int = 20, name: str = "", fn: Callable | None = None) -> _W.QToolButton:
        b = _W.QToolButton()
        b.setFixedSize(*sz)
        return self._wire(b, "icon", name=name, tip=tip, icon=icon, isz=isz, feat=feat, fn=fn)

    def _ab(self, text: str, name: str, *, icon: str | None = None, primary: bool = False) -> _W.QPushButton:
        b = _W.QPushButton(text)
        b.setFixedHeight(32)
        return self._wire(b, "primary" if primary else "action", name=name, icon=icon, isz=18, primary=primary, feat=text)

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

    def _build_header(self) -> _W.QFrame:
        header = _W.QFrame(objectName="headerBar", frameShape=_NO_FRAME, minimumHeight=48, maximumHeight=48)
        lay = _lay(_W.QHBoxLayout, header, (12, 0, 12, 0), 6)
        self._menu_button = self._ib("menu-2", "メニュー", name="menuButton", fn=self._open_menu)
        logo = _W.QLabel("F", objectName="logoBadge", alignment=Qt.AlignmentFlag.AlignCenter)
        logo.setFixedSize(26, 26)
        file_tab = _W.QFrame(objectName="fileTab", frameShape=_NO_FRAME, minimumHeight=38, maximumHeight=38)
        self.file_tab_label = _lbl("無題", name="fileTabLabel")
        self.file_tab_label.setMaximumWidth(260)
        _lay(_W.QHBoxLayout, file_tab, (14, 0, 14, 0)).addWidget(self.file_tab_label)
        for w in (self._menu_button, logo, _lbl("Folica", name="appTitle")):
            lay.addWidget(w)
        lay.addSpacing(4)
        lay.addWidget(file_tab, alignment=Qt.AlignmentFlag.AlignBottom)
        lay.addWidget(self._ib("plus", "新しい図 (Ctrl+N)", fn=self.new_document))
        lay.addStretch(1)
        self.undo_button, self.redo_button, self.save_button = (
            self._ib("arrow-back-up", "元に戻す (Ctrl+Z)", fn=self.undo),
            self._ib("arrow-forward-up", "やり直す (Ctrl+Y)", fn=self.redo),
            self._ib("device-floppy", "保存 (Ctrl+S)", fn=self.save_file),
        )
        div = _W.QFrame(frameShape=_NO_FRAME)
        div.setProperty("orientation", "verticalDivider")
        div.setFixedSize(1, 20)
        for w in (self.undo_button, self.redo_button, self.save_button, div):
            lay.addWidget(w)
        lay.addWidget(self._ab("スライドのグラフを入れ替える", "swapButton", icon="refresh"))
        pair = _lay(_W.QHBoxLayout, sp=2)
        pair.addWidget(self._ab("PowerPoint 用にコピー", "copyPptButton", icon="copy"))
        pair.addWidget(self._ib("chevron-down", "コピーのしかたを選ぶ", feat="コピーのしかたを選ぶ",
                                sz=(24, 32), isz=16, name="copyMenuButton"))
        lay.addLayout(pair)
        lay.addWidget(self._ab("書き出す", "exportButton", icon="file-export", primary=True))
        return header

    def _build_center_area(self) -> _W.QFrame:
        center, card = _W.QFrame(objectName="centerArea", frameShape=_NO_FRAME), _W.QFrame(objectName="canvasCard", frameShape=_NO_FRAME)
        card_lay, stage = _lay(_W.QVBoxLayout, card), _W.QFrame(objectName="stageArea", frameShape=_NO_FRAME)
        self.page_tabs, self.align_bar, self.canvas_view = PageTabBar(), AlignBar(), PageCanvasView()
        self.page_tabs.page_selected.connect(lambda pid: self.select_page(pid, fit=True))
        self.page_tabs.add_page_requested.connect(self.open_add_page_dialog)
        self.page_tabs.number_clicked.connect(lambda: self.show_not_implemented("(a)(b) を付ける"))
        self.align_bar.align_clicked.connect(lambda _aid, lbl: self.show_not_implemented(lbl))
        self.canvas_view.zoom_changed.connect(self._on_zoom_changed)
        self.canvas_view.document_committed.connect(lambda d: self.apply_document(d, fit=False))
        self.canvas_view.selection_changed.connect(self._on_selection_changed)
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
        self._wire(self.theme_toggle_button, "themeToggle", name="themeToggleButton", fn=self.toggle_theme)
        for w, st in ((self.status_message_label, 1), (self.selection_count_label, 0), (self.zoom_label, 0), (self.theme_toggle_button, 0)):
            lay.addWidget(w, stretch=st)
        return bar

    def _open_menu(self) -> None: self._menu.exec(self._menu_button.mapToGlobal(QPoint(0, self._menu_button.height() + 2)))
    def _on_zoom_changed(self, z: float) -> None: self.zoom_label.setText(f"{round(z * 100)}%")
    def _on_selection_changed(self, ids: tuple[str, ...]) -> None: self.selection_count_label.setText(f"{len(ids)} 個を選択")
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
        self.set_active_tool("select") if tid == "select" else self.show_not_implemented(lbl)
    def set_active_tool(self, tool_id: str) -> None:
        self.tool_rail.set_active_tool(tool_id)
        self.canvas_view.set_active_tool(tool_id)
        if tool_id == "select":
            self.status_message_label.setText(_SELECT_HINT)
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

    def _handle_shortcut_key(self, event: QKeyEvent) -> bool:
        if isinstance(_W.QApplication.focusWidget(), _TEXT_INPUT_TYPES):
            return False
        key, mods = event.key(), event.modifiers()
        if mods & (Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.MetaModifier):
            return False
        ctrl, shift = bool(mods & Qt.KeyboardModifier.ControlModifier), bool(mods & Qt.KeyboardModifier.ShiftModifier)
        if ctrl and not shift and key in (Qt.Key.Key_A, Qt.Key.Key_D):
            if key == Qt.Key.Key_A:
                self.canvas_view.select_all()
                return True
            return self.duplicate_selected()
        if ctrl:
            return False
        if key == Qt.Key.Key_V and not shift:
            self.set_active_tool("select")
            return True
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and self.selected_ids:
            return self.delete_selected()
        if key in _ARROW_DELTAS and self.selected_ids:
            ux, uy = _ARROW_DELTAS[key]
            return self.nudge_selected(ux * (5.0 if shift else 0.5), uy * (5.0 if shift else 0.5))
        if key == Qt.Key.Key_Escape:
            if not self.canvas_view.cancel_active_interaction():
                self.canvas_view.clear_selection()
            return True
        return False

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.canvas_view and event.type() == QEvent.Type.KeyPress and isinstance(event, QKeyEvent):
            if self._handle_shortcut_key(event):
                return True
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if not self._handle_shortcut_key(event):
            super().keyPressEvent(event)

    def confirm_discard_or_save(self) -> bool:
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
        if (saved := file_ops.save_with_feedback(self, self.history.current, path, self.current_file, self._show_error)) is None:
            return False
        self.current_file = saved
        self.history.mark_saved()
        self._sync_document_ui(fit=False)
        self._show_toast("保存しました")
        return True
    def _step_history(self, step: Callable[[], Document | None]) -> bool:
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
        for btn, icon_name, size, is_primary in self._icon_entries:
            btn.setIcon(load_icon(icon_name, size=size, color=palette.on_accent if is_primary else palette.sub))
            btn.setIconSize(QSize(size, size))
        for w in (self.tool_rail, self.align_bar, self.page_tabs):
            w.update_icons(palette)
        self.canvas_view.apply_palette(palette)
        self._dark_theme_action.setChecked(name == "dark")
        self.theme_toggle_button.setText("明るい配色" if name == "dark" else "暗い配色")
        self.theme_changed.emit(name)
