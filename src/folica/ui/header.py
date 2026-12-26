"""窓の上端の帯(メニュー、ファイル名、元に戻す・やり直す・保存、書き出し)。"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QAbstractButton, QFrame, QHBoxLayout, QLabel, QPushButton, QToolButton, QWidget

from .icons import load_icon
from .theme import ThemePalette


class HeaderBar(QFrame):
    """高さ 48 px の帯。押されたことだけを知らせ、何をするかは窓が決める。"""

    menu_clicked = Signal()
    new_clicked = Signal()
    undo_clicked = Signal()
    redo_clicked = Signal()
    save_clicked = Signal()
    export_clicked = Signal()
    feature_clicked = Signal(str)  # まだ作っていない機能の名前

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("headerBar")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFixedHeight(48)
        self._icon_entries: list[tuple[QAbstractButton, str, int, bool]] = []

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 12, 0)
        layout.setSpacing(6)

        self.menu_button = self._icon_button("menu-2", "メニュー", self.menu_clicked.emit, name="menuButton")
        layout.addWidget(self.menu_button)
        logo = QLabel("F", objectName="logoBadge", alignment=Qt.AlignmentFlag.AlignCenter)
        logo.setFixedSize(26, 26)
        layout.addWidget(logo)
        layout.addWidget(QLabel("Folica", objectName="appTitle"))
        layout.addSpacing(4)

        file_tab = QFrame(objectName="fileTab", frameShape=QFrame.Shape.NoFrame)
        file_tab.setFixedHeight(38)
        tab_layout = QHBoxLayout(file_tab)
        tab_layout.setContentsMargins(14, 0, 14, 0)
        self.file_tab_label = QLabel("無題", objectName="fileTabLabel")
        self.file_tab_label.setMaximumWidth(260)
        tab_layout.addWidget(self.file_tab_label)
        layout.addWidget(file_tab, alignment=Qt.AlignmentFlag.AlignBottom)
        layout.addWidget(self._icon_button("plus", "新しい図 (Ctrl+N)", self.new_clicked.emit))
        layout.addStretch(1)

        self.undo_button = self._icon_button("arrow-back-up", "元に戻す (Ctrl+Z)", self.undo_clicked.emit)
        self.redo_button = self._icon_button("arrow-forward-up", "やり直す (Ctrl+Y)", self.redo_clicked.emit)
        self.save_button = self._icon_button("device-floppy", "保存 (Ctrl+S)", self.save_clicked.emit)
        for button in (self.undo_button, self.redo_button, self.save_button):
            layout.addWidget(button)
        divider = QFrame(frameShape=QFrame.Shape.NoFrame)
        divider.setProperty("orientation", "verticalDivider")
        divider.setFixedSize(1, 20)
        layout.addWidget(divider)

        layout.addWidget(self._feature_button("スライドのグラフを入れ替える", "swapButton", "refresh"))
        copy_pair = QHBoxLayout()
        copy_pair.setSpacing(2)
        copy_pair.addWidget(self._feature_button("PowerPoint 用にコピー", "copyPptButton", "copy"))
        copy_label = "コピーのしかたを選ぶ"
        copy_menu = self._icon_button(
            "chevron-down", copy_label, lambda: self.feature_clicked.emit(copy_label), name="copyMenuButton", icon_size=16,
        )
        copy_menu.setFixedSize(24, 32)
        copy_pair.addWidget(copy_menu)
        layout.addLayout(copy_pair)
        self.export_button = self._feature_button(
            "書き出す", "exportButton", "file-export", primary=True, on_click=self.export_clicked.emit,
        )
        layout.addWidget(self.export_button)

    def _register(self, button: QAbstractButton, role: str, name: str, icon: str, icon_size: int, on_click, primary: bool) -> None:
        button.setProperty("role", role)
        button.setObjectName(name)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda _checked=False: on_click())
        self._icon_entries.append((button, icon, icon_size, primary))

    def _icon_button(self, icon: str, tip: str, on_click, *, name: str = "", icon_size: int = 20) -> QToolButton:
        button = QToolButton()
        button.setFixedSize(32, 32)
        button.setToolTip(tip)
        self._register(button, "icon", name, icon, icon_size, on_click, False)
        return button

    def _feature_button(self, text: str, name: str, icon: str, *, primary: bool = False, on_click=None) -> QPushButton:
        button = QPushButton(text)
        button.setFixedHeight(32)
        role = "primary" if primary else "action"
        handler = on_click if on_click is not None else (lambda: self.feature_clicked.emit(text))
        self._register(button, role, name, icon, 18, handler, primary)
        return button

    def update_icons(self, palette: ThemePalette) -> None:
        """現在の配色に合わせてアイコンを作り直す。"""
        for button, icon, size, primary in self._icon_entries:
            color = palette.on_accent if primary else palette.sub
            button.setIcon(load_icon(icon, size=size, color=color, disabled_color=palette.strong))
            button.setIconSize(QSize(size, size))
