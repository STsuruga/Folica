"""Folica のメインウィンドウ（T3 ページ画面接続）。"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Literal

from PySide6.QtCore import QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QKeySequence, QResizeEvent
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from folica.model.document import Document, Page, PageKind, default_document, new_id
from folica.model.edit import add_page, update_page
from folica.model.history import History
from folica.model.storage import StorageError, load_document, save_document

from .align_bar import AlignBar
from .canvas import PageCanvasView
from .icons import load_icon
from .inspector import InspectorPanel
from .page_tabs import AddPageDialog, PageTabBar
from .theme import ThemeName, ThemePalette, apply_theme, build_stylesheet, get_palette
from .tool_rail import ToolRail

_FILE_FILTER = "Folica ファイル (*.folica);;すべてのファイル (*.*)"
_NO_FRAME = QFrame.Shape.NoFrame


def _lay(cls, parent: QWidget | None = None, margins: tuple[int, int, int, int] = (0, 0, 0, 0), spacing: int = 0):
    lay = cls(parent)
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    return lay


def _lbl(text: str, *, parent: QWidget | None = None, name: str = "", role: str = "") -> QLabel:
    w = QLabel(text, parent, objectName=name)
    if role:
        w.setProperty("role", role)
    return w


class MainWindow(QMainWindow):
    """Folica の基本 5 領域とファイル入出力・履歴・ページ操作を備えたメインウィンドウ。"""

    theme_changed = Signal(str)
    document_changed = Signal(object)

    def __init__(self, theme: ThemeName = "light") -> None:
        super().__init__()
        self._theme_name: ThemeName = theme
        self._palette: ThemePalette = get_palette(theme)
        self._icon_entries: list[tuple[QAbstractButton, str, int, bool]] = []
        self.history = History(default_document())
        self.current_file: Path | None = None
        self._current_page_id: str = self.history.current.pages[0].id
        self.resize(1280, 720)
        self.setMinimumSize(1024, 600)

        root = QWidget()
        root_lay = _lay(QVBoxLayout, root)
        self._menu = self._build_menu()
        root_lay.addWidget(self._build_header())
        body = QWidget()
        body_lay = _lay(QHBoxLayout, body)
        self.tool_rail, self.inspector = ToolRail(), InspectorPanel()
        self.tool_rail.tool_clicked.connect(lambda _tid, label: self.show_not_implemented(label))
        self.inspector.page_size_committed.connect(self.update_current_page_size)
        self._inspector_stack = self.inspector.stack
        for w, st in ((self.tool_rail, 0), (self._build_center_area(), 1), (self.inspector, 0)):
            body_lay.addWidget(w, stretch=st)
        root_lay.addWidget(body, stretch=1)
        root_lay.addWidget(self._build_status_bar())
        self.setCentralWidget(root)
        self.toast_label = QLabel("", self, objectName="toastLabel", alignment=Qt.AlignmentFlag.AlignCenter)
        self.toast_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.toast_label.hide()
        self._toast_timer = QTimer(self, singleShot=True, interval=3500)
        self._toast_timer.timeout.connect(self.toast_label.hide)
        self.set_theme(theme)
        self._sync_document_ui(fit=True)

    @property
    def theme_name(self) -> ThemeName: return self._theme_name
    @property
    def palette_colors(self) -> ThemePalette: return self._palette
    @property
    def document(self) -> Document: return self.history.current
    @property
    def current_page_id(self) -> str: return self._current_page_id
    @property
    def current_page(self) -> Page:
        return next((p for p in self.document.pages if p.id == self._current_page_id), self.document.pages[0])
    def _wire(self, btn: QAbstractButton, role: str, *, name: str = "", tip: str = "", icon: str | None = None,
              icon_size: int = 20, primary: bool = False, feature: str | None = None, on_click: Callable | None = None):
        btn.setProperty("role", role)
        btn.setObjectName(name)
        btn.setToolTip(tip)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        handler = on_click if on_click is not None else (lambda lbl=feature: self.show_not_implemented(lbl))
        btn.clicked.connect(lambda _c=False, fn=handler: fn())
        if icon is not None:
            self._icon_entries.append((btn, icon, icon_size, primary))
        return btn

    def _icon_btn(self, icon: str, tip: str, *, feature: str | None = None, size: tuple[int, int] = (32, 32),
                  icon_size: int = 20, name: str = "", on_click: Callable | None = None) -> QToolButton:
        btn = QToolButton()
        btn.setFixedSize(*size)
        return self._wire(btn, "icon", name=name, tip=tip, icon=icon, icon_size=icon_size, feature=feature, on_click=on_click)

    def _action_btn(self, text: str, name: str, *, icon: str | None = None, primary: bool = False) -> QPushButton:
        btn = QPushButton(text)
        btn.setFixedHeight(32)
        return self._wire(btn, "primary" if primary else "action", name=name, icon=icon, icon_size=18, primary=primary, feature=text)

    def _build_menu(self) -> QMenu:
        menu, actions = QMenu(self), {}
        for label, keys, fn in (
            ("新しい図", ["Ctrl+N"], self.new_document), ("開く...", ["Ctrl+O"], self.open_file),
            ("保存", ["Ctrl+S"], self.save_file), ("名前を付けて保存...", ["Ctrl+Shift+S"], self.save_file_as),
            ("", [], None), ("元に戻す", ["Ctrl+Z"], self.undo), ("やり直す", ["Ctrl+Y", "Ctrl+Shift+Z"], self.redo),
            ("", [], None), ("ページ全体を表示", ["Ctrl+0"], self.fit_page),
        ):
            if fn is None:
                menu.addSeparator()
                continue
            act = menu.addAction(label)
            act.setShortcuts([QKeySequence(k) for k in keys])
            act.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
            act.triggered.connect(lambda _c=False, cb=fn: cb())
            self.addAction(act)  # メニューが閉じていてもショートカットを有効にする
            actions[label] = act
        self._undo_action, self._redo_action = actions["元に戻す"], actions["やり直す"]
        menu.addSeparator()
        self._dark_theme_action = menu.addAction("暗い配色にする")
        self._dark_theme_action.setCheckable(True)
        self._dark_theme_action.triggered.connect(lambda _c=False: self.toggle_theme())
        menu.addSeparator()
        menu.addAction("閉じる").triggered.connect(self.close)
        return menu

    def _build_header(self) -> QFrame:
        header = QFrame(objectName="headerBar", frameShape=_NO_FRAME, minimumHeight=48, maximumHeight=48)
        lay = _lay(QHBoxLayout, header, (12, 0, 12, 0), 6)
        self._menu_button = self._icon_btn("menu-2", "メニュー", name="menuButton", on_click=self._open_menu)
        logo = QLabel("F", objectName="logoBadge", alignment=Qt.AlignmentFlag.AlignCenter)
        logo.setFixedSize(26, 26)
        file_tab = QFrame(objectName="fileTab", frameShape=_NO_FRAME, minimumHeight=38, maximumHeight=38)
        self.file_tab_label = _lbl("無題", name="fileTabLabel")
        self.file_tab_label.setMaximumWidth(260)
        _lay(QHBoxLayout, file_tab, (14, 0, 14, 0)).addWidget(self.file_tab_label)
        for w in (self._menu_button, logo, _lbl("Folica", name="appTitle")):
            lay.addWidget(w)
        lay.addSpacing(4)
        lay.addWidget(file_tab, alignment=Qt.AlignmentFlag.AlignBottom)
        lay.addWidget(self._icon_btn("plus", "新しい図 (Ctrl+N)", on_click=self.new_document))
        lay.addStretch(1)
        self.undo_button = self._icon_btn("arrow-back-up", "元に戻す (Ctrl+Z)", on_click=self.undo)
        self.redo_button = self._icon_btn("arrow-forward-up", "やり直す (Ctrl+Y)", on_click=self.redo)
        self.save_button = self._icon_btn("device-floppy", "保存 (Ctrl+S)", on_click=self.save_file)
        div = QFrame(frameShape=_NO_FRAME)
        div.setProperty("orientation", "verticalDivider")
        div.setFixedSize(1, 20)
        for w in (self.undo_button, self.redo_button, self.save_button, div,
                  self._action_btn("スライドのグラフを入れ替える", "swapButton", icon="refresh")):
            lay.addWidget(w)
        copy_pair = _lay(QHBoxLayout, spacing=2)
        copy_pair.addWidget(self._action_btn("PowerPoint 用にコピー", "copyPptButton", icon="copy"))
        copy_pair.addWidget(self._icon_btn("chevron-down", "コピーのしかたを選ぶ", feature="コピーのしかたを選ぶ",
                                           size=(24, 32), icon_size=16, name="copyMenuButton"))
        lay.addLayout(copy_pair)
        lay.addWidget(self._action_btn("書き出す", "exportButton", icon="file-export", primary=True))
        return header

    def _build_center_area(self) -> QFrame:
        center, card = QFrame(objectName="centerArea", frameShape=_NO_FRAME), QFrame(objectName="canvasCard", frameShape=_NO_FRAME)
        card_lay = _lay(QVBoxLayout, card)
        self.page_tabs = PageTabBar()
        self.page_tabs.page_selected.connect(lambda pid: self.select_page(pid, fit=True))
        self.page_tabs.add_page_requested.connect(self.open_add_page_dialog)
        self.page_tabs.number_clicked.connect(lambda: self.show_not_implemented("(a)(b) を付ける"))
        self.align_bar = AlignBar()
        self.align_bar.align_clicked.connect(lambda _aid, label: self.show_not_implemented(label))
        stage = QFrame(objectName="stageArea", frameShape=_NO_FRAME)
        self.canvas_view = PageCanvasView()
        self.canvas_view.zoom_changed.connect(self._on_zoom_changed)
        _lay(QVBoxLayout, stage).addWidget(self.canvas_view)
        for w, st in ((self.page_tabs, 0), (self.align_bar, 0), (stage, 1)):
            card_lay.addWidget(w, stretch=st)
        _lay(QVBoxLayout, center, (10, 10, 10, 10)).addWidget(card)
        return center

    def _build_status_bar(self) -> QFrame:
        bar = QFrame(objectName="statusBarRow", frameShape=_NO_FRAME, minimumHeight=26, maximumHeight=26)
        lay = _lay(QHBoxLayout, bar, (12, 0, 12, 0), 16)
        self.status_message_label = _lbl("準備完了", role="status")
        self.selection_count_label = _lbl("0 個を選択", role="status")
        self.zoom_label = _lbl("100%", role="status")
        self.theme_toggle_button = QPushButton("暗い配色", minimumHeight=20, maximumHeight=20)
        self._wire(self.theme_toggle_button, "themeToggle", name="themeToggleButton", on_click=self.toggle_theme)
        for w, st in ((self.status_message_label, 1), (self.selection_count_label, 0),
                      (self.zoom_label, 0), (self.theme_toggle_button, 0)):
            lay.addWidget(w, stretch=st)
        return bar

    def _open_menu(self) -> None: self._menu.exec(self._menu_button.mapToGlobal(QPoint(0, self._menu_button.height() + 2)))
    def _on_zoom_changed(self, zoom: float) -> None: self.zoom_label.setText(f"{round(zoom * 100)}%")
    def _show_error(self, title: str, message: str) -> None: QMessageBox.warning(self, title, message)
    def fit_page(self) -> float: return self.canvas_view.fit_page()
    def save_file(self) -> bool: return self.save_file_as() if self.current_file is None else self._save_to_path(self.current_file)
    def undo(self) -> bool: return self._step_history(self.history.undo)
    def redo(self) -> bool: return self._step_history(self.history.redo)
    def toggle_theme(self) -> None: self.set_theme("light" if self._theme_name == "dark" else "dark")
    def show_not_implemented(self, feature_name: str | None = None) -> None:
        self._show_toast(f"「{feature_name}」はまだ作っていません" if feature_name else "まだ作っていません")
    def _ask_unsaved_choice(self) -> Literal["save", "discard", "cancel"]:
        box = QMessageBox(QMessageBox.Icon.Question, "Folica", "保存していない変更があります。保存しますか？", parent=self)
        s_btn = box.addButton("保存する", QMessageBox.ButtonRole.AcceptRole)
        d_btn = box.addButton("保存しない", QMessageBox.ButtonRole.DestructiveRole)
        c_btn = box.addButton("やめる", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(s_btn)
        box.setEscapeButton(c_btn)
        box.exec()
        return "save" if box.clickedButton() is s_btn else ("discard" if box.clickedButton() is d_btn else "cancel")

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
        self.canvas_view.set_page(page, fit=fit)
        self.inspector.set_page(page)
        self._on_zoom_changed(self.canvas_view.zoom_factor)

    def _replace_document(self, doc: Document, path: Path | None) -> None:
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
        if page_id != self._current_page_id or fit:
            self._current_page_id = page_id
            self._sync_document_ui(fit=fit)
        return True

    def add_page_from_preset(self, name: str, width: float, height: float, kind: PageKind) -> Page:
        page = Page(id=new_id(), name=name, width=width, height=height, kind=kind)
        new_doc = add_page(self.document, page)
        self._current_page_id = page.id
        self.apply_document(new_doc, fit=True)
        return page

    def open_add_page_dialog(self) -> Page | None:
        dialog = AddPageDialog(self)
        return None if dialog.exec() != QDialog.DialogCode.Accepted else self.add_page_from_preset(*dialog.selected_preset())

    def update_current_page_size(self, width: float, height: float) -> bool:
        return self.apply_document(update_page(self.document, self._current_page_id, width=width, height=height), fit=False)

    def confirm_discard_or_save(self) -> bool:
        if not self.history.is_dirty:
            return True
        choice = self._ask_unsaved_choice()
        return self.save_file() if choice == "save" else (choice == "discard")

    def _can_replace(self, prompt_if_dirty: bool) -> bool:
        return not (prompt_if_dirty and self.history.is_dirty and not self.confirm_discard_or_save())

    def new_document(self, *, prompt_if_dirty: bool = True) -> bool:
        if not self._can_replace(prompt_if_dirty):
            return False
        self._replace_document(default_document(), None)
        self.status_message_label.setText("新しい図を作りました")
        return True

    def open_file(self, path: Path | str | None = None, *, prompt_if_dirty: bool = True) -> bool:
        if not self._can_replace(prompt_if_dirty):
            return False
        selected = str(path) if path is not None else QFileDialog.getOpenFileName(self, "ファイルを開く", "", _FILE_FILTER)[0]
        if not selected:
            return False
        target = Path(selected)
        try:
            doc = load_document(target)
        except StorageError as exc:
            self._show_error("ファイルを開けません", str(exc))
            return False
        self._replace_document(doc, target)
        self._show_toast("開きました")
        return True

    def save_file_as(self, path: Path | str | None = None) -> bool:
        if path is not None:
            return self._save_to_path(Path(path))
        default_path = str(self.current_file) if self.current_file is not None else "図1.folica"
        selected, _ = QFileDialog.getSaveFileName(self, "名前を付けて保存", default_path, _FILE_FILTER)
        if not selected:
            return False
        target = Path(selected)
        return self._save_to_path(target if target.suffix else target.with_suffix(".folica"))

    def _save_to_path(self, target: Path) -> bool:
        try:
            save_document(self.history.current, target)
        except StorageError as exc:
            self._show_error("保存できませんでした", str(exc))
            return False
        self.current_file = target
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
        if self.confirm_discard_or_save():
            event.accept()
        else:
            event.ignore()

    def set_theme(self, name: ThemeName) -> None:
        palette = get_palette(name)
        self._theme_name, self._palette = name, palette
        app = QApplication.instance()
        if isinstance(app, QApplication):
            apply_theme(app, name)
        else:
            self.setStyleSheet(build_stylesheet(palette))
        for btn, icon_name, size, is_primary in self._icon_entries:
            btn.setIcon(load_icon(icon_name, size=size, color=palette.on_accent if is_primary else palette.sub))
            btn.setIconSize(QSize(size, size))
        self.tool_rail.update_icons(palette)
        self.align_bar.update_icons(palette)
        self.page_tabs.update_icons(palette)
        self.canvas_view.apply_palette(palette)
        self._dark_theme_action.setChecked(name == "dark")
        self.theme_toggle_button.setText("明るい配色" if name == "dark" else "暗い配色")
        self.theme_changed.emit(name)
