"""部品集の一覧。道具の列のとなりに出す。"""

from __future__ import annotations

import time

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QKeyEvent, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QStyleOptionGraphicsItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from folica.model.document import Page, Text
from folica.model.image_data import ImageError
from folica.model.part_library import PartSet, area_of

from .canvas.items import create_item_graphics
from .canvas.text_layout import measure_text_size_mm
from .icons import load_icon
from .theme import ThemePalette

THUMB_PX = 72
_PAD_PX = 5
_PART_ROLE = int(Qt.ItemDataRole.UserRole)
EMPTY_OWN = "まだ部品がありません。図の上で選んで「選んだものを登録」を押すと、ここに入ります。"
HINT = "押すとシートに置きます"


def draw_part(part: Page, size: int, ratio: float = 1.0) -> QPixmap:
    """部品の見本。ページと同じ白い地に描く。"""
    pixmap = QPixmap(round(size * ratio), round(size * ratio))
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(QColor("#FFFFFF"))
    wide, high = area_of(part)
    scale = (size - _PAD_PX * 2) / max(wide, high)
    painter = QPainter(pixmap)
    try:
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        painter.translate((size - wide * scale) / 2, (size - high * scale) / 2)
        painter.scale(scale, scale)
        painter.setClipRect(QRectF(0, 0, wide, high))
        for item in part.items:
            painter.save()
            text_size = measure_text_size_mm(item.text) if isinstance(item, Text) else None
            try:
                create_item_graphics(item, part, text_size=text_size).paint(painter, QStyleOptionGraphicsItem(), None)
            except ImageError:
                pass  # 読めない画像は、見本では空けておく。置いたときに理由が出る
            painter.restore()
    finally:
        painter.end()
    return pixmap


class PartList(QListWidget):
    chosen = Signal(str)

    def __init__(self) -> None:
        super().__init__(objectName="partList")
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setMovement(QListView.Movement.Static)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setIconSize(QSize(THUMB_PX, THUMB_PX))
        self.setGridSize(QSize(THUMB_PX + 22, THUMB_PX + 40))
        self.setWordWrap(True)
        self.setUniformItemSizes(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._last: tuple[str, float] = ("", 0.0)
        self.itemClicked.connect(self._click)

    def _click(self, item: QListWidgetItem) -> None:
        """ダブルクリックの2回目では置かない。"""
        part_id, now = item.data(_PART_ROLE), time.monotonic()
        last_id, last_time = self._last
        self._last = (part_id, now)
        if part_id != last_id or (now - last_time) * 1000 > QApplication.doubleClickInterval():
            self.chosen.emit(part_id)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        item = self.currentItem()
        if item is not None and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.chosen.emit(item.data(_PART_ROLE))
            return
        super().keyPressEvent(event)


class PartsPanel(QFrame):
    part_chosen = Signal(str)
    set_changed = Signal(int)
    register_clicked = Signal()
    import_clicked = Signal()
    export_clicked = Signal()
    remove_set_clicked = Signal()
    rename_clicked = Signal(str)
    remove_clicked = Signal(str)
    close_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, objectName="partsPanel", frameShape=QFrame.Shape.NoFrame)
        self.setFixedWidth(232)
        self._pictures: dict[str, tuple[Page, QIcon]] = {}
        self._set: PartSet | None = None

        heading = QLabel("部品集", objectName="inspectorHeading")
        self.menu_button = QToolButton(toolTip="読み込む・書き出す")
        self.close_button = QToolButton(toolTip="閉じる")
        top = QHBoxLayout()
        top.addWidget(heading, stretch=1)
        for button in (self.menu_button, self.close_button):
            button.setProperty("role", "icon")
            button.setFixedSize(28, 28)
            top.addWidget(button)
        self.set_box = QComboBox()
        self.list = PartList()
        self.hint = QLabel(HINT, objectName="inspectorHint", wordWrap=True)
        self.register_button = QPushButton("選んだものを登録")
        self.register_button.setProperty("role", "action")
        self.register_button.setFixedHeight(32)

        self.menu = QMenu(self)
        self.import_action = self.menu.addAction("部品集を読み込む...", self.import_clicked.emit)
        self.export_action = self.menu.addAction("この部品集を書き出す...", self.export_clicked.emit)
        self.remove_set_action = self.menu.addAction("この部品集を消す...", self.remove_set_clicked.emit)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 0, 10)
        layout.setSpacing(8)
        layout.addLayout(top)
        layout.addWidget(self.set_box)
        layout.addWidget(self.list, stretch=1)
        layout.addWidget(self.hint)
        layout.addWidget(self.register_button)

        self.menu_button.clicked.connect(lambda: self.menu.exec(self.menu_button.mapToGlobal(self.menu_button.rect().bottomLeft())))
        self.close_button.clicked.connect(self.close_clicked.emit)
        self.register_button.clicked.connect(self.register_clicked.emit)
        self.set_box.activated.connect(self.set_changed.emit)
        self.list.chosen.connect(self.part_chosen.emit)
        self.list.customContextMenuRequested.connect(self._open_part_menu)

    def show_sets(self, names: list[str], index: int) -> None:
        self.set_box.clear()
        self.set_box.addItems(names)
        self.set_box.setCurrentIndex(index)

    def show_parts(self, shown: PartSet) -> None:
        self._set = shown
        self.export_action.setEnabled(bool(shown.parts) and shown.path is not None)
        self.remove_set_action.setEnabled(shown.path is not None and not shown.is_own)
        self.hint.setText(HINT if shown.parts else EMPTY_OWN)
        self.list.clear()
        for part in shown.parts:
            item = QListWidgetItem(self._picture(part), part.name)
            item.setData(_PART_ROLE, part.id)
            item.setToolTip(part.name)
            item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            self.list.addItem(item)

    def _picture(self, part: Page) -> QIcon:
        kept = self._pictures.get(part.id)
        if kept is None or kept[0] != part:
            picture = draw_part(part, THUMB_PX, self.devicePixelRatioF())
            icon = QIcon(picture)
            icon.addPixmap(picture, QIcon.Mode.Selected)  # 選んだときに、絵の色を変えない
            kept = self._pictures[part.id] = (part, icon)
        return kept[1]

    def part_menu(self, part_id: str) -> QMenu | None:
        """名前を変える・消すのは、自分の部品だけ。"""
        if self._set is None or not self._set.is_own:
            return None
        menu = QMenu(self)
        menu.addAction("名前を変える...", lambda: self.rename_clicked.emit(part_id))
        menu.addAction("消す...", lambda: self.remove_clicked.emit(part_id))
        return menu

    def _open_part_menu(self, at) -> None:
        item = self.list.itemAt(at)
        menu = self.part_menu(item.data(_PART_ROLE)) if item is not None else None
        if menu is not None:
            menu.exec(self.list.viewport().mapToGlobal(at))

    def update_icons(self, palette: ThemePalette) -> None:
        for button, name in ((self.menu_button, "menu-2"), (self.close_button, "x")):
            button.setIcon(load_icon(name, size=18, color=palette.sub))
