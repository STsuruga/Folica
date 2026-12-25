"""mm 座標系でページを表示する QGraphicsView。"""

from __future__ import annotations

import math

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFocusEvent,
    QFont,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPen,
    QShowEvent,
    QTransform,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsItemGroup,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
    QWidget,
)

from folica.model.document import Page
from folica.ui.theme import ThemePalette

MM_TO_PX_BASE = 96.0 / 25.4
PT_TO_MM = 25.4 / 72.0
MIN_ZOOM = 0.1
MAX_ZOOM = 16.0

_PAGE_FILL_COLOR = "#FFFFFF"
_PAGE_BORDER_COLOR = "#9AA3AB"
_SLIDE_GUIDE_BORDER_COLOR = "#B5BCC3"
_SLIDE_GUIDE_TEXT_COLOR = "#8A939B"
_SLIDE_GUIDE_LABEL = "題名の場所(目安。貼るときは出ない)"
_SLIDE_GUIDE_FONT_PX = 100
_SLIDE_GUIDE_TEXT_MM = 8.0
_SLIDE_GUIDE_TEXT_SCALE = _SLIDE_GUIDE_TEXT_MM / _SLIDE_GUIDE_FONT_PX


def _make_cosmetic_pen(color: str, *, dash: bool = False) -> QPen:
    pen = QPen(QColor(color))
    pen.setWidthF(1.0)
    pen.setCosmetic(True)
    if dash:
        pen.setStyle(Qt.PenStyle.DashLine)
    return pen


def _make_guide_font() -> QFont:
    # mm 座標系で小さな pt をそのまま指定すると字間が崩れるため、100 px で作って縮小描画する。
    font = QFont("Yu Gothic UI")
    font.setPixelSize(_SLIDE_GUIDE_FONT_PX)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return font


class PageCanvasView(QGraphicsView):
    """QGraphicsScene の座標系を mm(左上原点)に保ったページ表示ビュー。"""

    zoom_changed = Signal(float)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("canvasView")

        self._page: Page | None = None
        self._fitted_once = False
        self._pan_key_active = False
        self._panning = False
        self._pan_last_pos: QPoint | None = None

        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)

        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
            | QPainter.RenderHint.TextAntialiasing
        )
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.NoAnchor)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setTransform(QTransform.fromScale(MM_TO_PX_BASE, MM_TO_PX_BASE))

        self._page_rect_item = QGraphicsRectItem()
        self._page_rect_item.setZValue(-100.0)
        self._page_rect_item.setBrush(QBrush(QColor(_PAGE_FILL_COLOR)))
        self._page_rect_item.setPen(_make_cosmetic_pen(_PAGE_BORDER_COLOR))
        self._scene.addItem(self._page_rect_item)

        # スライド題名目安は表示専用とし、Page や Document には保存しない。
        self._slide_guide_group = QGraphicsItemGroup()
        self._slide_guide_group.setZValue(-90.0)
        self._slide_guide_group.setVisible(False)
        self._slide_guide_rect = QGraphicsRectItem()
        self._slide_guide_rect.setBrush(QBrush(Qt.BrushStyle.NoBrush))
        self._slide_guide_rect.setPen(_make_cosmetic_pen(_SLIDE_GUIDE_BORDER_COLOR, dash=True))
        self._slide_guide_text = QGraphicsSimpleTextItem(_SLIDE_GUIDE_LABEL)
        self._slide_guide_text.setBrush(QBrush(QColor(_SLIDE_GUIDE_TEXT_COLOR)))
        self._slide_guide_text.setPen(QPen(Qt.PenStyle.NoPen))
        self._slide_guide_text.setFont(_make_guide_font())
        self._slide_guide_text.setScale(_SLIDE_GUIDE_TEXT_SCALE)
        self._slide_guide_group.addToGroup(self._slide_guide_rect)
        self._slide_guide_group.addToGroup(self._slide_guide_text)
        self._scene.addItem(self._slide_guide_group)

    @property
    def page(self) -> Page | None:
        return self._page

    @property
    def zoom_factor(self) -> float:
        return self.transform().m11() / MM_TO_PX_BASE

    @property
    def px_per_mm(self) -> float:
        return self.transform().m11()

    @property
    def page_rect_item(self) -> QGraphicsRectItem:
        return self._page_rect_item

    @property
    def slide_guide_group(self) -> QGraphicsItemGroup | None:
        return self._slide_guide_group

    def scene_pos_from_viewport(self, pos: QPointF) -> QPointF:
        """ビューポート上の浮動小数点座標(px)を高精度にシーン座標(mm)へ変換する。"""
        inv, ok = self.viewportTransform().inverted()
        if ok:
            return inv.map(pos)
        return QPointF(self.mapToScene(pos.toPoint()))

    def set_page(self, page: Page, *, fit: bool = False) -> None:
        """表示対象のページを設定し、ページ本体・スライド目安・シーン範囲を更新する。"""
        self._page = page
        self._page_rect_item.setRect(QRectF(0.0, 0.0, page.width, page.height))
        self._update_slide_guide(page)

        # どの拡大率でも端でスクロールが詰まらずアンカーズームが効くよう周囲に広い余白を取る。
        margin = max(page.width, page.height) * 4.0 + 400.0
        self._scene.setSceneRect(
            QRectF(-margin, -margin, page.width + 2.0 * margin, page.height + 2.0 * margin)
        )
        if fit:
            self.fit_page()

    def _update_slide_guide(self, page: Page) -> None:
        if page.kind != "slide":
            self._slide_guide_group.setVisible(False)
            return

        guide_rect = QRectF(14.0, 10.0, max(10.0, page.width - 28.0), 30.0)
        # グループの境界矩形を正しく再計算させるため、一度外して更新後に戻す。
        self._slide_guide_group.removeFromGroup(self._slide_guide_rect)
        self._slide_guide_group.removeFromGroup(self._slide_guide_text)
        self._slide_guide_rect.setRect(guide_rect)
        text_h = self._slide_guide_text.boundingRect().height() * _SLIDE_GUIDE_TEXT_SCALE
        text_y = guide_rect.top() + (guide_rect.height() - text_h) / 2.0
        self._slide_guide_text.setPos(guide_rect.left() + 4.0, text_y)
        self._slide_guide_group.addToGroup(self._slide_guide_rect)
        self._slide_guide_group.addToGroup(self._slide_guide_text)
        self._slide_guide_group.setVisible(True)

    def apply_palette(self, palette: ThemePalette) -> None:
        """ステージ背景にテーマ色を適用する。ページ本体は暗い配色でも常に白に保つ。"""
        self.setBackgroundBrush(QBrush(QColor(palette.surface2)))
        self._page_rect_item.setBrush(QBrush(QColor(_PAGE_FILL_COLOR)))
        self._page_rect_item.setPen(_make_cosmetic_pen(_PAGE_BORDER_COLOR))

    def set_zoom(self, zoom: float, anchor_viewport_pos: QPointF | None = None) -> float:
        """指定倍率(1.0 = 100%)へ拡大縮小し、アンカー位置を固定する。"""
        if not math.isfinite(zoom):
            return self.zoom_factor

        clamped = max(MIN_ZOOM, min(MAX_ZOOM, float(zoom)))
        vp = self.viewport().size()
        anchor = anchor_viewport_pos if anchor_viewport_pos is not None else QPointF(vp.width() / 2.0, vp.height() / 2.0)
        scene_pt = self.scene_pos_from_viewport(anchor)

        new_scale = clamped * MM_TO_PX_BASE
        self.setTransform(QTransform.fromScale(new_scale, new_scale))

        vp_after = self.viewport().size()
        new_center = QPointF(
            scene_pt.x() - (anchor.x() - vp_after.width() / 2.0) / new_scale,
            scene_pt.y() - (anchor.y() - vp_after.height() / 2.0) / new_scale,
        )
        self.centerOn(new_center)
        self.zoom_changed.emit(self.zoom_factor)
        return self.zoom_factor

    def zoom_at(self, factor: float, viewport_pos: QPointF) -> float:
        """指定ビューポート座標を中心として相対倍率で拡大縮小する。"""
        return self.set_zoom(self.zoom_factor * factor, anchor_viewport_pos=viewport_pos)

    def fit_page(self, margin_px: float = 28.0) -> float:
        """ページ全体がビューポート内に収まる倍率にして中央に表示する。"""
        if self._page is None:
            return self.zoom_factor

        vp = self.viewport().size()
        avail_w = vp.width() - 2.0 * margin_px
        avail_h = vp.height() - 2.0 * margin_px
        if avail_w > 10.0 and avail_h > 10.0:
            scale = min(avail_w / self._page.width, avail_h / self._page.height)
            clamped = max(MIN_ZOOM, min(MAX_ZOOM, scale / MM_TO_PX_BASE))
            final_scale = clamped * MM_TO_PX_BASE
            self.setTransform(QTransform.fromScale(final_scale, final_scale))
            self.centerOn(self._page.width / 2.0, self._page.height / 2.0)
            self._fitted_once = True

        self.zoom_changed.emit(self.zoom_factor)
        return self.zoom_factor

    def _clear_pan_state(self) -> None:
        self._pan_key_active = False
        self._panning = False
        self._pan_last_pos = None
        self.viewport().unsetCursor()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if self._page is not None and not self._fitted_once:
            self.fit_page()

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if (event.modifiers() & Qt.KeyboardModifier.ControlModifier) and delta != 0:
            factor = 1.15 ** (delta / 120.0)
            self.zoom_at(factor, event.position())
            event.accept()
            return
        super().wheelEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._pan_key_active = True
            if not self._panning:
                self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._clear_pan_state()
            event.accept()
            return
        super().keyReleaseEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        if self._pan_key_active or self._panning:
            self._clear_pan_state()
        super().focusOutEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self._pan_key_active and event.button() == Qt.MouseButton.LeftButton:
            self._panning = True
            self._pan_last_pos = event.position().toPoint()
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._panning and self._pan_last_pos is not None:
            current = event.position().toPoint()
            delta = current - self._pan_last_pos
            self._pan_last_pos = current
            hbar = self.horizontalScrollBar()
            vbar = self.verticalScrollBar()
            hbar.setValue(hbar.value() - delta.x())
            vbar.setValue(vbar.value() - delta.y())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._panning and event.button() == Qt.MouseButton.LeftButton:
            self._panning = False
            self._pan_last_pos = None
            if self._pan_key_active:
                self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
            else:
                self.viewport().unsetCursor()
            event.accept()
            return
        super().mouseReleaseEvent(event)
