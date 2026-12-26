"""窓の上端の帯(メニュー、ファイル名、元に戻す・やり直す・保存、書き出し)。"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPainter
from PySide6.QtWidgets import QAbstractButton, QFrame, QHBoxLayout, QLabel, QPushButton, QToolButton, QWidget

from .icons import APP_ICON, load_icon
from .theme import ThemePalette


class LogoBadge(QWidget):
    """アプリのアイコンと同じ印。描くたびに、画面の倍率に合う大きさの絵を選ぶ。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(26, 26)
        self._icon = QIcon(str(APP_ICON))

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self._icon.paint(painter, self.rect().adjusted(1, 1, -1, -1))  # 24 は、マス目に合わせた絵がある大きさ


class HeaderBar(QFrame):
    """高さ 48 px の帯。押されたことだけを知らせ、何をするかは窓が決める。"""

    menu_clicked = Signal()
    undo_clicked = Signal()
    redo_clicked = Signal()
    save_clicked = Signal()
    export_clicked = Signal()
    swap_clicked = Signal()
    copy_clicked = Signal()
    copy_way_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("headerBar")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFixedHeight(48)
        self._icon_entries: list[tuple[QAbstractButton, str, int, bool]] = []

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 0, 12, 0)
        layout.setSpacing(4)

        self.menu_button = self._icon_button("menu-2", "メニュー", self.menu_clicked.emit, name="menuButton")
        layout.addWidget(self.menu_button)
        layout.addWidget(LogoBadge())
        layout.addWidget(QLabel("Folica", objectName="appTitle"))
        layout.addSpacing(12)

        self.file_tab_label = QLabel("無題", objectName="fileNameLabel", textFormat=Qt.TextFormat.PlainText)
        self.file_tab_label.setMaximumWidth(320)
        layout.addWidget(self.file_tab_label)
        layout.addStretch(1)

        self.undo_button = self._icon_button("arrow-back-up", "元に戻す (Ctrl+Z)", self.undo_clicked.emit)
        self.redo_button = self._icon_button("arrow-forward-up", "やり直す (Ctrl+Y)", self.redo_clicked.emit)
        self.save_button = self._icon_button("device-floppy", "保存 (Ctrl+S)", self.save_clicked.emit)
        for button in (self.undo_button, self.redo_button, self.save_button):
            layout.addWidget(button)
        divider = QFrame(frameShape=QFrame.Shape.NoFrame)
        divider.setProperty("orientation", "verticalDivider")
        divider.setFixedSize(1, 16)
        layout.addSpacing(4)
        layout.addWidget(divider)
        layout.addSpacing(4)

        layout.addWidget(self._feature_button("スライドのグラフを入れ替える", "swapButton", "refresh", on_click=self.swap_clicked.emit))
        copy_pair = QHBoxLayout()
        copy_pair.setSpacing(2)
        copy_pair.addWidget(self._feature_button("PowerPoint 用にコピー", "copyPptButton", "copy", on_click=self.copy_clicked.emit))
        copy_menu = self._icon_button(
            "chevron-down", "コピーのしかたを選ぶ", self.copy_way_clicked.emit, name="copyMenuButton", icon_size=16,
        )
        copy_menu.setFixedSize(32, 32)
        copy_pair.addWidget(copy_menu)
        layout.addSpacing(4)
        layout.addLayout(copy_pair)
        layout.addSpacing(4)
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

    def _feature_button(self, text: str, name: str, icon: str, *, on_click, primary: bool = False) -> QPushButton:
        button = QPushButton(text)
        button.setFixedHeight(32)
        role = "primary" if primary else "action"
        self._register(button, role, name, icon, 18, on_click, primary)
        return button

    def update_icons(self, palette: ThemePalette) -> None:
        """現在の配色に合わせてアイコンを作り直す。"""
        for button, icon, size, primary in self._icon_entries:
            color = palette.on_accent if primary else palette.sub
            button.setIcon(load_icon(icon, size=size, color=color, disabled_color=palette.strong))
            button.setIconSize(QSize(size, size))
