"""左側のシート一覧パネル(縮小絵の表示・選択・並べ替え・追加・複製・削除)。"""

from __future__ import annotations

import math

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFocusEvent, QHideEvent, QImage, QKeyEvent, QMouseEvent, QPainter, QPixmap, QShowEvent
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from folica.model.document import Page

from .icons import load_icon
from .settings import user_settings
from .theme import LIGHT_PALETTE, ThemePalette

SHEET_LIST_WIDTH = 136
FOLDED_WIDTH = 40
NUMBER_WIDTH = 20
THUMB_WIDTH = 92
THUMB_MIN_HEIGHT = 24
THUMB_MAX_HEIGHT = 160
_CARD_MIN_HEIGHT = 32
_FOLDED_CARD_HEIGHT = 28
_FOLDED_KEY = "window/sheetListFolded"
_AUTO_SCROLL_MARGIN = 24
_AUTO_SCROLL_STEP = 12
_AUTO_SCROLL_INTERVAL_MS = 30
_ICON_SIZE = 20


def thumbnail_height(width_mm: float, height_mm: float) -> int:
    """紙の縦横比から縮小絵の高さを計算し、24〜160 px に収める。"""
    if not (math.isfinite(width_mm) and math.isfinite(height_mm)) or width_mm <= 0 or height_mm <= 0:
        return 51
    return max(THUMB_MIN_HEIGHT, min(THUMB_MAX_HEIGHT, round(THUMB_WIDTH * height_mm / width_mm)))


def _repolish(widget: QWidget) -> None:
    """動的プロパティの変更を QSS へ反映する。"""
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


def _render_paper_pixmap(
    width: int,
    height: int,
    dpr: float,
    paper_color: str,
    image: QImage | None = None,
) -> QPixmap:
    """白い紙の下地に、縮小絵があれば縦横比を保って中央へ描いた QPixmap を返す。"""
    scale = max(1.0, dpr)
    target_w = max(1, round(width * scale))
    target_h = max(1, round(height * scale))
    pixmap = QPixmap(target_w, target_h)
    pixmap.fill(QColor(paper_color))
    if image is not None and not image.isNull():
        scaled = image.scaled(
            target_w,
            target_h,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        painter = QPainter(pixmap)
        painter.drawImage((target_w - scaled.width()) // 2, (target_h - scaled.height()) // 2, scaled)
        painter.end()
    pixmap.setDevicePixelRatio(scale)
    return pixmap


class SheetCard(QFrame):
    """シート 1 枚分のカード(左に番号、右に縮小絵)。"""

    def __init__(
        self,
        page: Page,
        index: int,
        *,
        active: bool,
        paper_color: str,
        owner: SheetList,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._owner = owner
        self._page_id = page.id
        self._page_size = (page.width, page.height)
        self._thumb_height = thumbnail_height(page.width, page.height)
        self._paper_color = paper_color
        self._active = active
        self._dragging = False
        self._image: QImage | None = None

        self.setObjectName(f"sheetCard_{page.id}")
        self.setProperty("role", "sheetCard")
        self.setProperty("active", active)
        self.setProperty("dragging", False)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(max(_CARD_MIN_HEIGHT, self._thumb_height))

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        self.number_label = QLabel(str(index + 1), self)
        self.number_label.setProperty("role", "sheetNumber")
        self.number_label.setFixedWidth(NUMBER_WIDTH)
        self.number_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        layout.addWidget(self.number_label, 0, Qt.AlignmentFlag.AlignTop)

        self.thumb_label = QLabel(self)
        self.thumb_label.setProperty("role", "sheetThumb")
        self.thumb_label.setFixedSize(THUMB_WIDTH, self._thumb_height)
        self.thumb_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.thumb_label, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addStretch(1)

        self._refresh_pixmap()

    def set_folded(self, folded: bool) -> None:
        """たたんだ一覧では、番号だけにする。"""
        self.thumb_label.setVisible(not folded)
        self.number_label.setFixedWidth(FOLDED_WIDTH - 12 if folded else NUMBER_WIDTH)
        self.number_label.setMinimumHeight(_FOLDED_CARD_HEIGHT if folded else 0)
        self.number_label.setAlignment(
            Qt.AlignmentFlag.AlignCenter if folded else Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        self.number_label.setProperty("folded", folded)
        _repolish(self.number_label)
        self.setMinimumHeight(_FOLDED_CARD_HEIGHT if folded else max(_CARD_MIN_HEIGHT, self._thumb_height))

    @property
    def page_id(self) -> str:
        return self._page_id

    @property
    def page_size(self) -> tuple[float, float]:
        return self._page_size

    @property
    def thumb_height(self) -> int:
        return self._thumb_height

    @property
    def is_active(self) -> bool:
        return self._active

    @property
    def has_thumbnail(self) -> bool:
        return self._image is not None

    def set_active(self, active: bool) -> None:
        if self._active == active:
            return
        self._active = active
        self.setProperty("active", active)
        _repolish(self)
        _repolish(self.number_label)
        _repolish(self.thumb_label)

    def set_dragging(self, dragging: bool) -> None:
        if self._dragging == dragging:
            return
        self._dragging = dragging
        self.setProperty("dragging", dragging)
        _repolish(self)

    def set_thumbnail(self, image: QImage | None) -> None:
        self._image = None if image is None or image.isNull() else image.copy()
        self._refresh_pixmap()

    def set_paper_color(self, color: str) -> None:
        if self._paper_color == color:
            return
        self._paper_color = color
        self._refresh_pixmap()

    def _refresh_pixmap(self) -> None:
        pixmap = _render_paper_pixmap(
            THUMB_WIDTH,
            self._thumb_height,
            self.devicePixelRatioF(),
            self._paper_color,
            self._image,
        )
        self.thumb_label.setPixmap(pixmap)

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        self._show_focus(True)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        self._show_focus(False)

    def _show_focus(self, on: bool) -> None:
        # 親の :focus は、中の絵の QSS に効かない
        self.setProperty("focused", on)
        _repolish(self.thumb_label)
        self.number_label.setProperty("focused", on)
        _repolish(self.number_label)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._owner._handle_card_press(self, event)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._owner._handle_card_move(self, event):
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._owner._handle_card_release(self, event):
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if self._owner._handle_card_key(self, event):
            event.accept()
            return
        super().keyPressEvent(event)


class SheetList(QFrame):
    """タブ内のシートを縦に並べ、選択・並べ替え・追加・複製・削除を知らせるパネル。"""

    sheet_selected = Signal(str)
    add_requested = Signal()
    duplicate_requested = Signal()
    delete_requested = Signal()
    moved = Signal(str, int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("sheetList")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFixedWidth(SHEET_LIST_WIDTH)

        self._palette: ThemePalette = LIGHT_PALETTE
        self._cards: dict[str, SheetCard] = {}
        self._order: tuple[str, ...] = ()
        self._signature: tuple[tuple[str, float, float], ...] = ()
        self._current_id: str | None = None
        self._pending_scroll_id: str | None = None
        self._thumbnails: dict[str, tuple[tuple[float, float], QImage]] = {}

        # マウスでの並べ替え状態(QDrag を使わない)
        self._press_page_id: str | None = None
        self._press_vp_pos: QPointF | None = None
        self._last_vp_pos: QPointF | None = None
        self._dragging = False
        self._drag_cancelled = False
        self._drop_slot: int | None = None
        self._drop_target_index: int | None = None
        self._auto_scroll_dir = 0
        self._app_filter_installed = False

        self._auto_scroll_timer = QTimer(self)
        self._auto_scroll_timer.setInterval(_AUTO_SCROLL_INTERVAL_MS)
        self._auto_scroll_timer.timeout.connect(self._perform_auto_scroll_step)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._icon_entries: list[tuple[QToolButton, str]] = []
        self._folded = user_settings().value(_FOLDED_KEY, False, type=bool)
        top = QHBoxLayout()
        top.setContentsMargins(12, 4, 4, 0)
        self.title_label = QLabel("シート", self)
        self.title_label.setProperty("role", "fieldLabel")
        self.fold_button = self._icon_button("sidebar", "", self.toggle_folded, name="foldSheetsButton")
        top.addWidget(self.title_label)
        top.addStretch(1)
        top.addWidget(self.fold_button)
        self._top_layout = top
        outer.addLayout(top)

        self.scroll_area = QScrollArea(self)
        self.scroll_area.setObjectName("sheetScroll")
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self._list_widget = QWidget(self.scroll_area)
        self._list_widget.setObjectName("sheetListContent")
        self._list_layout = QVBoxLayout(self._list_widget)
        self._list_layout.setContentsMargins(4, 4, 8, 12)
        self._list_layout.setSpacing(12)
        self._list_layout.addStretch(1)

        self.drop_line = QFrame(self._list_widget)
        self.drop_line.setObjectName("sheetDropLine")
        self.drop_line.setFrameShape(QFrame.Shape.NoFrame)
        self.drop_line.setFixedHeight(2)
        self.drop_line.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.drop_line.hide()

        self.scroll_area.setWidget(self._list_widget)
        outer.addWidget(self.scroll_area, stretch=1)

        actions_bar = QFrame(self)
        actions_bar.setObjectName("sheetActions")
        actions_bar.setFrameShape(QFrame.Shape.NoFrame)
        actions_layout = QHBoxLayout(actions_bar)
        self._actions_layout = actions_layout
        actions_layout.setSpacing(4)

        self.add_button = self._icon_button("plus", "シートを足す", self.add_requested.emit, name="addSheetButton")
        self.duplicate_button = self._icon_button(
            "copy", "シートを複製", self.duplicate_requested.emit, name="duplicateSheetButton",
        )
        self.delete_button = self._icon_button(
            "trash", "シートを消す", self.delete_requested.emit, name="deleteSheetButton",
        )
        self.duplicate_button.setEnabled(False)
        self.delete_button.setEnabled(False)

        actions_layout.addWidget(self.add_button)
        actions_layout.addStretch(1)
        actions_layout.addWidget(self.duplicate_button)
        actions_layout.addStretch(1)
        actions_layout.addWidget(self.delete_button)
        outer.addWidget(actions_bar)

        self.update_icons(self._palette)
        self._show_folded()

    @property
    def is_folded(self) -> bool:
        return self._folded

    def toggle_folded(self) -> None:
        self._folded = not self._folded
        user_settings().setValue(_FOLDED_KEY, self._folded)
        self._show_folded()
        if self._current_id is not None:
            self._scroll_to_sheet(self._current_id)

    def _show_folded(self) -> None:
        folded = self._folded
        self.setFixedWidth(FOLDED_WIDTH if folded else SHEET_LIST_WIDTH)
        for widget in (self.title_label, self.duplicate_button, self.delete_button):
            widget.setVisible(not folded)
        self._top_layout.setContentsMargins(*((3, 4, 4, 0) if folded else (12, 4, 4, 0)))
        self._actions_layout.setContentsMargins(*((3, 8, 4, 8) if folded else (12, 8, 12, 8)))
        self._list_layout.setSpacing(4 if folded else 12)
        self.fold_button.setToolTip("シートの一覧を開く" if folded else "シートの一覧をたたむ")
        for card in self._cards.values():
            card.set_folded(folded)

    def _icon_button(self, icon: str, tip: str, on_click, *, name: str) -> QToolButton:
        button = QToolButton(self)
        button.setObjectName(name)
        button.setProperty("role", "icon")
        button.setFixedSize(32, 32)
        button.setToolTip(tip)
        button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda _checked=False: on_click())
        self._icon_entries.append((button, icon))
        return button

    def card_for(self, page_id: str) -> SheetCard | None:
        """指定したシート ID のカードを返す。無ければ None。"""
        return self._cards.get(page_id)

    def ordered_ids(self) -> tuple[str, ...]:
        """現在一覧に並んでいるシート ID の順を返す。"""
        return self._order

    def set_sheets(self, pages: tuple[Page, ...], current_id: str) -> None:
        """シート一覧を更新する。id の並びと大きさが同じなら作り直さず active だけ替える。"""
        new_signature = tuple((page.id, page.width, page.height) for page in pages)
        current_changed = current_id != self._current_id

        if new_signature == self._signature:
            for pid, card in self._cards.items():
                card.set_active(pid == current_id)
        else:
            if self._dragging or self._press_page_id is not None:
                self._reset_drag_state()
            self._rebuild_cards(pages, current_id)
            self._signature = new_signature

        self._current_id = current_id
        self.duplicate_button.setEnabled(len(pages) >= 1)
        self.delete_button.setEnabled(len(pages) > 1)

        if current_changed and not self._dragging:
            self._scroll_to_sheet(current_id)

    def _rebuild_cards(self, pages: tuple[Page, ...], current_id: str) -> None:
        page_sizes = {page.id: (page.width, page.height) for page in pages}
        self._thumbnails = {
            pid: (size, img)
            for pid, (size, img) in self._thumbnails.items()
            if page_sizes.get(pid) == size
        }

        for card in self._cards.values():
            self._list_layout.removeWidget(card)
            card.hide()
            card.setParent(None)
            card.deleteLater()
        self._cards.clear()

        order: list[str] = []
        for idx, page in enumerate(pages):
            card = SheetCard(
                page,
                idx,
                active=page.id == current_id,
                paper_color=self._palette.page_bg,
                owner=self,
                parent=self._list_widget,
            )
            card.set_folded(self._folded)
            cached = self._thumbnails.get(page.id)
            if cached is not None:
                card.set_thumbnail(cached[1])
            self._cards[page.id] = card
            self._list_layout.insertWidget(idx, card)
            order.append(page.id)

        self._order = tuple(order)
        self._list_layout.activate()
        self._list_widget.adjustSize()
        self.drop_line.raise_()

    def _scroll_to_sheet(self, page_id: str) -> None:
        card = self._cards.get(page_id)
        if card is None:
            self._pending_scroll_id = None
            return
        if self.scroll_area.viewport().height() <= 0 or not self.isVisible():
            self._pending_scroll_id = page_id
            return
        self._pending_scroll_id = None
        self._list_layout.activate()
        self._list_widget.adjustSize()
        self.scroll_area.ensureWidgetVisible(card, 0, 12)

    def set_thumbnail(self, page_id: str, image: QImage) -> None:
        """指定シートの縮小絵を差し替える。一覧に無い id は無視する。"""
        card = self._cards.get(page_id)
        if card is None:
            return
        if image.isNull():
            self._thumbnails.pop(page_id, None)
            card.set_thumbnail(None)
            return
        copied = image.copy()
        self._thumbnails[page_id] = (card.page_size, copied)
        card.set_thumbnail(copied)

    def update_icons(self, palette: ThemePalette) -> None:
        """現在の配色に合わせてアイコンを作り直す。"""
        self._palette = palette
        for button, icon in self._icon_entries:
            button.setIcon(load_icon(icon, size=_ICON_SIZE, color=palette.sub, disabled_color=palette.strong))
            button.setIconSize(QSize(_ICON_SIZE, _ICON_SIZE))
        for card in self._cards.values():
            card.set_paper_color(palette.page_bg)

    def _vp_pos_from_card(self, card: SheetCard, local_pos: QPointF) -> QPointF:
        pt = card.mapTo(self.scroll_area.viewport(), local_pos.toPoint())
        return QPointF(float(pt.x()), float(pt.y()))

    def _list_y_from_vp(self, vp_pos: QPointF) -> float:
        pt = self._list_widget.mapFrom(self.scroll_area.viewport(), QPoint(round(vp_pos.x()), round(vp_pos.y())))
        return float(pt.y())

    def _handle_card_press(self, card: SheetCard, event: QMouseEvent) -> None:
        if card.page_id not in self._cards:
            return
        self._reset_drag_state()
        self._press_page_id = card.page_id
        self._press_vp_pos = self._vp_pos_from_card(card, event.position())
        self._last_vp_pos = self._press_vp_pos

    def _handle_card_move(self, card: SheetCard, event: QMouseEvent) -> bool:
        if self._press_page_id != card.page_id:
            return False
        if self._drag_cancelled:
            return True
        if not (event.buttons() & Qt.MouseButton.LeftButton):
            self._reset_drag_state()
            return False

        vp_pos = self._vp_pos_from_card(card, event.position())
        if not self._dragging:
            if self._press_vp_pos is None:
                return False
            dist = math.hypot(vp_pos.x() - self._press_vp_pos.x(), vp_pos.y() - self._press_vp_pos.y())
            if dist <= QApplication.startDragDistance():
                return True
            self._start_drag(card)

        self._last_vp_pos = vp_pos
        self._update_auto_scroll(vp_pos.y())
        self._update_drop_target(self._list_y_from_vp(vp_pos))
        return True

    def _handle_card_release(self, card: SheetCard, _event: QMouseEvent) -> bool:
        if self._press_page_id != card.page_id:
            return False
        page_id = self._press_page_id
        was_dragging = self._dragging
        was_cancelled = self._drag_cancelled
        target_index = self._drop_target_index
        self._reset_drag_state()

        if was_cancelled:
            return True
        if was_dragging:
            if target_index is not None:
                self.moved.emit(page_id, target_index)
            return True
        self.sheet_selected.emit(page_id)
        return True

    def _start_drag(self, card: SheetCard) -> None:
        self._dragging = True
        card.set_dragging(True)
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        app = QApplication.instance()
        if app is not None and not self._app_filter_installed:
            app.installEventFilter(self)
            self._app_filter_installed = True

    def _slot_at(self, list_y: float) -> int:
        for idx, pid in enumerate(self._order):
            if list_y < self._cards[pid].geometry().center().y():
                return idx
        return len(self._order)

    def _update_drop_target(self, list_y: float) -> None:
        if self._press_page_id is None or self._press_page_id not in self._cards or not self._order:
            self._drop_slot = None
            self._drop_target_index = None
            self.drop_line.hide()
            return
        src_idx = self._order.index(self._press_page_id)
        slot = self._slot_at(list_y)
        if slot == src_idx or slot == src_idx + 1:
            self._drop_slot = None
            self._drop_target_index = None
            self.drop_line.hide()
            return
        self._drop_slot = slot
        self._drop_target_index = slot if slot < src_idx else slot - 1
        self._position_drop_line(slot)
        self.drop_line.show()
        self.drop_line.raise_()

    def _position_drop_line(self, slot: int) -> None:
        if not self._order:
            return
        first_geo = self._cards[self._order[0]].geometry()
        line_x = first_geo.left()
        line_w = first_geo.width()
        if slot <= 0:
            line_y = max(0, first_geo.top() - 6)
        elif slot >= len(self._order):
            last_geo = self._cards[self._order[-1]].geometry()
            line_y = min(max(0, self._list_widget.height() - 2), last_geo.bottom() + 5)
        else:
            prev_bottom = self._cards[self._order[slot - 1]].geometry().bottom()
            next_top = self._cards[self._order[slot]].geometry().top()
            line_y = (prev_bottom + next_top) // 2 - 1
        self.drop_line.setGeometry(line_x, line_y, line_w, 2)

    def _update_auto_scroll(self, vp_y: float) -> None:
        vp_h = self.scroll_area.viewport().height()
        vbar = self.scroll_area.verticalScrollBar()
        direction = 0
        if vp_h > 0:
            if vp_y < _AUTO_SCROLL_MARGIN and vbar.value() > vbar.minimum():
                direction = -1
            elif vp_y > vp_h - _AUTO_SCROLL_MARGIN and vbar.value() < vbar.maximum():
                direction = 1
        self._auto_scroll_dir = direction
        if direction != 0:
            self._perform_auto_scroll_step()
            if self._auto_scroll_dir != 0 and not self._auto_scroll_timer.isActive():
                self._auto_scroll_timer.start()
        elif self._auto_scroll_timer.isActive():
            self._auto_scroll_timer.stop()

    def _perform_auto_scroll_step(self) -> None:
        if not self._dragging or self._auto_scroll_dir == 0:
            self._auto_scroll_timer.stop()
            return
        vbar = self.scroll_area.verticalScrollBar()
        before = vbar.value()
        vbar.setValue(before + self._auto_scroll_dir * _AUTO_SCROLL_STEP)
        if vbar.value() == before:
            self._auto_scroll_dir = 0
            self._auto_scroll_timer.stop()
            return
        if self._last_vp_pos is not None:
            self._update_drop_target(self._list_y_from_vp(self._last_vp_pos))

    def _cancel_drag(self) -> None:
        if not self._dragging:
            return
        dragged_id = self._press_page_id
        self._dragging = False
        self._drag_cancelled = True
        self._drop_slot = None
        self._drop_target_index = None
        self._auto_scroll_dir = 0
        self._auto_scroll_timer.stop()
        self.drop_line.hide()
        self.unsetCursor()
        self._remove_app_filter()
        if dragged_id is not None and (card := self._cards.get(dragged_id)) is not None:
            card.set_dragging(False)

    def _reset_drag_state(self) -> None:
        dragged_id = self._press_page_id
        self._press_page_id = None
        self._press_vp_pos = None
        self._last_vp_pos = None
        self._dragging = False
        self._drag_cancelled = False
        self._drop_slot = None
        self._drop_target_index = None
        self._auto_scroll_dir = 0
        self._auto_scroll_timer.stop()
        self.drop_line.hide()
        self.unsetCursor()
        self._remove_app_filter()
        if dragged_id is not None and (card := self._cards.get(dragged_id)) is not None:
            card.set_dragging(False)

    def _remove_app_filter(self) -> None:
        if not self._app_filter_installed:
            return
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
        self._app_filter_installed = False

    def _handle_card_key(self, card: SheetCard, event: QKeyEvent) -> bool:
        key = event.key()
        if key == Qt.Key.Key_Escape and self._dragging:
            self._cancel_drag()
            return True
        if card.page_id not in self._cards or event.modifiers() != Qt.KeyboardModifier.NoModifier:
            return False
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            idx = self._order.index(card.page_id)
            next_idx = idx - 1 if key == Qt.Key.Key_Up else idx + 1
            if 0 <= next_idx < len(self._order):
                target_id = self._order[next_idx]
                target_card = self._cards[target_id]
                target_card.setFocus()
                self.scroll_area.ensureWidgetVisible(target_card, 0, 12)
                self.sheet_selected.emit(target_id)
            return True
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            if not event.isAutoRepeat():
                self.sheet_selected.emit(card.page_id)
            return True
        return False

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if not self._dragging:
            self._remove_app_filter()
            return False
        if event.type() == QEvent.Type.KeyPress and isinstance(event, QKeyEvent) and event.key() == Qt.Key.Key_Escape:
            self._cancel_drag()
            return True
        return False

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape and self._dragging:
            self._cancel_drag()
            event.accept()
            return
        super().keyPressEvent(event)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if self._pending_scroll_id is not None:
            self._scroll_to_sheet(self._pending_scroll_id)

    def hideEvent(self, event: QHideEvent) -> None:
        if self._dragging or self._press_page_id is not None:
            self._reset_drag_state()
        super().hideEvent(event)
