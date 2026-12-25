"""Folica のメインウィンドウ（T2 データ・保存接続）。"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Literal

from PySide6.QtCore import QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QKeySequence, QResizeEvent
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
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

from folica.model.document import Document, default_document
from folica.model.history import History
from folica.model.storage import StorageError, load_document, save_document

from .align_bar import AlignBar
from .icons import load_icon
from .inspector import InspectorPanel
from .theme import ThemeName, ThemePalette, apply_theme, build_stylesheet, get_palette
from .tool_rail import ToolRail

_FILE_FILTER = "Folica ファイル (*.folica);;すべてのファイル (*.*)"
_PAGE_WIDTH_MM = 180.0
_PAGE_HEIGHT_MM = 100.0
_NO_FRAME = QFrame.Shape.NoFrame


def _lay(cls: type[QHBoxLayout] | type[QVBoxLayout], parent: QWidget | None = None,
         margins: tuple[int, int, int, int] = (0, 0, 0, 0), spacing: int = 0):
    lay = cls(parent)
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    return lay


def _lbl(text: str, *, parent: QWidget | None = None, name: str = "", role: str = "") -> QLabel:
    w = QLabel(text, parent, objectName=name)
    if role:
        w.setProperty("role", role)
    return w


class _PageStage(QFrame):
    """白いページプレースホルダーを縦横比を保って中央に置く領域。"""

    def __init__(self, page: QFrame, parent: QWidget | None = None) -> None:
        super().__init__(parent, objectName="stageArea", frameShape=_NO_FRAME)
        self._page = page
        _lay(QVBoxLayout, self, (24, 20, 24, 20)).addWidget(page, alignment=Qt.AlignmentFlag.AlignCenter)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        scale = min(max(180, self.width() - 64) / _PAGE_WIDTH_MM, max(100, self.height() - 48) / _PAGE_HEIGHT_MM)
        self._page.setFixedSize(round(_PAGE_WIDTH_MM * scale), round(_PAGE_HEIGHT_MM * scale))


class MainWindow(QMainWindow):
    """Folica の基本 5 領域とファイル入出力・履歴操作を備えたメインウィンドウ。"""

    theme_changed = Signal(str)
    document_changed = Signal(object)

    def __init__(self, theme: ThemeName = "light") -> None:
        super().__init__()
        self._theme_name: ThemeName = theme
        self._palette: ThemePalette = get_palette(theme)
        self._icon_entries: list[tuple[QAbstractButton, str, int, bool]] = []
        self.history: History = History(default_document())
        self.current_file: Path | None = None
        self.resize(1280, 720)
        self.setMinimumSize(1024, 600)

        root = QWidget()
        root_lay = _lay(QVBoxLayout, root)
        self._menu = self._build_menu()
        root_lay.addWidget(self._build_header())
        body = QWidget()
        body_lay = _lay(QHBoxLayout, body)
        self.tool_rail = ToolRail()
        self.tool_rail.tool_clicked.connect(lambda _tid, label: self.show_not_implemented(label))
        self.inspector = InspectorPanel()
        self._inspector_stack = self.inspector.stack
        for w, st in ((self.tool_rail, 0), (self._build_center_area(), 1), (self.inspector, 0)):
            body_lay.addWidget(w, stretch=st)
        root_lay.addWidget(body, stretch=1)
        root_lay.addWidget(self._build_status_bar())
        self.setCentralWidget(root)

        self.toast_label = _lbl("", parent=self, name="toastLabel")
        self.toast_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.toast_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.toast_label.hide()
        self._toast_timer = QTimer(self, singleShot=True, interval=3500)
        self._toast_timer.timeout.connect(self.toast_label.hide)
        self.set_theme(theme)
        self._sync_document_ui()

    @property
    def theme_name(self) -> ThemeName:
        return self._theme_name

    @property
    def palette_colors(self) -> ThemePalette:
        return self._palette

    @property
    def document(self) -> Document:
        return self.history.current

    def _wire(self, btn: QAbstractButton, role: str, *, name: str = "", tip: str = "", icon: str | None = None,
              icon_size: int = 20, primary: bool = False, feature: str | None = None, on_click: Callable[[], object] | None = None):
        btn.setProperty("role", role)
        btn.setObjectName(name)
        btn.setToolTip(tip)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        handler = on_click if on_click is not None else (lambda lbl=feature: self.show_not_implemented(lbl))
        btn.clicked.connect(lambda _checked=False, fn=handler: fn())
        if icon is not None:
            self._icon_entries.append((btn, icon, icon_size, primary))
        return btn

    def _icon_btn(self, icon: str, tip: str, *, feature: str | None = None, size: tuple[int, int] = (32, 32),
                  icon_size: int = 20, name: str = "", on_click: Callable[[], object] | None = None) -> QToolButton:
        btn = QToolButton()
        btn.setFixedSize(*size)
        return self._wire(btn, "icon", name=name, tip=tip, icon=icon, icon_size=icon_size, feature=feature, on_click=on_click)

    def _action_btn(self, text: str, name: str, *, icon: str | None = None, primary: bool = False) -> QPushButton:
        btn = QPushButton(text)
        btn.setFixedHeight(32)
        return self._wire(btn, "primary" if primary else "action", name=name, icon=icon, icon_size=18, primary=primary, feature=text)

    def _build_menu(self) -> QMenu:
        menu, actions = QMenu(self), []
        for label, keys, fn in (
            ("新しい図", ["Ctrl+N"], self.new_document), ("開く...", ["Ctrl+O"], self.open_file),
            ("保存", ["Ctrl+S"], self.save_file), ("名前を付けて保存...", ["Ctrl+Shift+S"], self.save_file_as),
            ("", [], None), ("元に戻す", ["Ctrl+Z"], self.undo), ("やり直す", ["Ctrl+Y", "Ctrl+Shift+Z"], self.redo),
        ):
            if fn is None:
                menu.addSeparator()
                continue
            act = menu.addAction(label)
            act.setShortcuts([QKeySequence(k) for k in keys])
            act.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
            act.triggered.connect(lambda _checked=False, cb=fn: cb())
            # メニューが閉じていてもショートカットが効くようウィンドウにも登録する
            self.addAction(act)
            actions.append(act)
        self._undo_action, self._redo_action = actions[-2], actions[-1]
        menu.addSeparator()
        self._dark_theme_action = menu.addAction("暗い配色にする")
        self._dark_theme_action.setCheckable(True)
        self._dark_theme_action.triggered.connect(lambda _checked=False: self.toggle_theme())
        menu.addSeparator()
        menu.addAction("閉じる").triggered.connect(self.close)
        return menu

    def _build_header(self) -> QFrame:
        header = QFrame(objectName="headerBar", frameShape=_NO_FRAME, minimumHeight=48, maximumHeight=48)
        lay = _lay(QHBoxLayout, header, (12, 0, 12, 0), 6)
        self._menu_button = self._icon_btn("menu-2", "メニュー", name="menuButton", on_click=self._open_menu)
        logo = QLabel("F", objectName="logoBadge", alignment=Qt.AlignmentFlag.AlignCenter)
        logo.setFixedSize(26, 26)
        for w in (self._menu_button, logo, _lbl("Folica", name="appTitle")):
            lay.addWidget(w)
        file_tab = QFrame(objectName="fileTab", frameShape=_NO_FRAME, minimumHeight=38, maximumHeight=38)
        self.file_tab_label = _lbl("無題", name="fileTabLabel")
        self.file_tab_label.setMaximumWidth(260)
        _lay(QHBoxLayout, file_tab, (14, 0, 14, 0)).addWidget(self.file_tab_label)
        lay.addSpacing(4)
        lay.addWidget(file_tab, alignment=Qt.AlignmentFlag.AlignBottom)
        lay.addWidget(self._icon_btn("plus", "新しい図 (Ctrl+N)", on_click=self.new_document))
        lay.addStretch(1)
        self.undo_button, self.redo_button, self.save_button = (
            self._icon_btn("arrow-back-up", "元に戻す (Ctrl+Z)", on_click=self.undo),
            self._icon_btn("arrow-forward-up", "やり直す (Ctrl+Y)", on_click=self.redo),
            self._icon_btn("device-floppy", "保存 (Ctrl+S)", on_click=self.save_file),
        )
        div = QFrame(frameShape=_NO_FRAME)
        div.setProperty("orientation", "verticalDivider")
        div.setFixedSize(1, 20)
        copy_pair = _lay(QHBoxLayout, spacing=2)
        copy_pair.addWidget(self._action_btn("PowerPoint 用にコピー", "copyPptButton", icon="copy"))
        copy_pair.addWidget(self._icon_btn("chevron-down", "コピーのしかたを選ぶ", feature="コピーのしかたを選ぶ",
                                           size=(24, 32), icon_size=16, name="copyMenuButton"))
        for w in (self.undo_button, self.redo_button, self.save_button, div,
                  self._action_btn("スライドのグラフを入れ替える", "swapButton", icon="refresh")):
            lay.addWidget(w)
        lay.addLayout(copy_pair)
        lay.addWidget(self._action_btn("書き出す", "exportButton", icon="file-export", primary=True))
        return header

    def _build_center_area(self) -> QFrame:
        center, card = QFrame(objectName="centerArea", frameShape=_NO_FRAME), QFrame(objectName="canvasCard", frameShape=_NO_FRAME)
        card_lay = _lay(QVBoxLayout, card)
        page_row, badge = QFrame(objectName="pageTabRow", frameShape=_NO_FRAME), QFrame(objectName="pageTabBadge", frameShape=_NO_FRAME)
        page_lay, badge_lay = _lay(QHBoxLayout, page_row, (10, 6, 10, 6), 6), _lay(QHBoxLayout, badge, (12, 4, 12, 4), 6)
        badge_lay.addWidget(_lbl("論文用", name="pageTabTitle"))
        badge_lay.addWidget(_lbl("180 × 100 mm", name="pageSizeHint"))
        page_lay.addWidget(badge)
        page_lay.addWidget(self._icon_btn("plus", "ページを足す", feature="ページを足す", size=(28, 28), icon_size=18))
        page_lay.addStretch(1)
        page_lay.addWidget(self._action_btn("(a)(b) を付ける", "numberButton"))
        self.align_bar = AlignBar()
        self.align_bar.align_clicked.connect(lambda _aid, label: self.show_not_implemented(label))
        self.page_placeholder = QFrame(objectName="pagePlaceholder", frameShape=_NO_FRAME)
        self.page_placeholder.setFixedSize(540, 300)
        for w, st in ((page_row, 0), (self.align_bar, 0), (_PageStage(self.page_placeholder), 1)):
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

    def _open_menu(self) -> None:
        self._menu.exec(self._menu_button.mapToGlobal(QPoint(0, self._menu_button.height() + 2)))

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

    def _sync_document_ui(self) -> None:
        base = self.current_file.name if self.current_file is not None else "無題"
        display = f"{base} ●" if self.history.is_dirty else base
        self.file_tab_label.setText(display)
        self.file_tab_label.setToolTip(str(self.current_file) if self.current_file is not None else base)
        self.setWindowTitle(f"Folica - {display}")
        for w in (self.undo_button, self._undo_action):
            w.setEnabled(self.history.can_undo)
        for w in (self.redo_button, self._redo_action):
            w.setEnabled(self.history.can_redo)

    def _replace_document(self, doc: Document, path: Path | None) -> None:
        self.history.reset(doc, mark_saved=True)
        self.current_file = path
        self._sync_document_ui()
        self.document_changed.emit(self.history.current)

    def apply_document(self, new_doc: Document) -> bool:
        changed = self.history.push(new_doc)
        if changed:
            self._sync_document_ui()
            self.document_changed.emit(self.history.current)
        return changed

    def _ask_unsaved_choice(self) -> Literal["save", "discard", "cancel"]:
        box = QMessageBox(QMessageBox.Icon.Question, "Folica", "保存していない変更があります。保存しますか？", parent=self)
        save_btn = box.addButton("保存する", QMessageBox.ButtonRole.AcceptRole)
        discard_btn = box.addButton("保存しない", QMessageBox.ButtonRole.DestructiveRole)
        cancel_btn = box.addButton("やめる", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(save_btn)
        box.setEscapeButton(cancel_btn)
        box.exec()
        clicked = box.clickedButton()
        return "save" if clicked is save_btn else ("discard" if clicked is discard_btn else "cancel")

    def _show_error(self, title: str, message: str) -> None:
        QMessageBox.warning(self, title, message)

    def confirm_discard_or_save(self) -> bool:
        if not self.history.is_dirty:
            return True
        choice = self._ask_unsaved_choice()
        return self.save_file() if choice == "save" else (choice == "discard")

    def new_document(self, *, prompt_if_dirty: bool = True) -> bool:
        if prompt_if_dirty and self.history.is_dirty and not self.confirm_discard_or_save():
            return False
        self._replace_document(default_document(), None)
        self.status_message_label.setText("新しい図を作りました")
        return True

    def open_file(self, path: Path | str | None = None, *, prompt_if_dirty: bool = True) -> bool:
        if prompt_if_dirty and self.history.is_dirty and not self.confirm_discard_or_save():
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

    def save_file(self) -> bool:
        return self.save_file_as() if self.current_file is None else self._save_to_path(self.current_file)

    def save_file_as(self, path: Path | str | None = None) -> bool:
        if path is None:
            default_path = str(self.current_file) if self.current_file is not None else "図1.folica"
            selected, _ = QFileDialog.getSaveFileName(self, "名前を付けて保存", default_path, _FILE_FILTER)
            if not selected:
                return False
            target = Path(selected)
            target = target.with_suffix(".folica") if not target.suffix else target
        else:
            target = Path(path)
        return self._save_to_path(target)

    def _save_to_path(self, target: Path) -> bool:
        try:
            save_document(self.history.current, target)
        except StorageError as exc:
            self._show_error("保存できませんでした", str(exc))
            return False
        self.current_file = target
        self.history.mark_saved()
        self._sync_document_ui()
        self._show_toast("保存しました")
        return True

    def _step_history(self, step: Callable[[], Document | None]) -> bool:
        if step() is None:
            return False
        self._sync_document_ui()
        self.document_changed.emit(self.history.current)
        return True

    def undo(self) -> bool:
        return self._step_history(self.history.undo)

    def redo(self) -> bool:
        return self._step_history(self.history.redo)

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
        self._dark_theme_action.setChecked(name == "dark")
        self.theme_toggle_button.setText("明るい配色" if name == "dark" else "暗い配色")
        self.theme_changed.emit(name)

    def toggle_theme(self) -> None:
        self.set_theme("light" if self._theme_name == "dark" else "dark")

    def show_not_implemented(self, feature_name: str | None = None) -> None:
        self._show_toast(f"「{feature_name}」はまだ作っていません" if feature_name else "まだ作っていません")
