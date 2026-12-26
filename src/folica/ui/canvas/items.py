"""ページ上の各要素(Graph/Text/Box/Arrow/Curve/Picture)を mm 座標の QGraphicsItem として描画する。"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QGraphicsItem, QStyleOptionGraphicsItem, QWidget

from folica.model.document import Arrow, Box, Curve, Graph, Id, Item, Page, Picture, Stroke, Text
from folica.model.geometry import (
    PT_TO_MM,
    Rect,
    arrow_endpoints,
    curve_bounds,
    curve_nearest_point,
    curve_segments,
    item_bounds,
)
from folica.model.picture import scale_bar_shapes, visible_rect
from folica.ui.canvas.graph_item import GraphVisual, draw_graph
from folica.ui.canvas.picture_item import draw_picture
from folica.ui.canvas.text_layout import layout_for_item, measure_text_size_mm

ITEM_ID_ROLE = int(Qt.ItemDataRole.UserRole)

DASHES = {"dash": [3.0, 2.0], "dot": [1.0, 1.5]}  # 線の太さの何倍か


def _make_stroke_pen(stroke: Stroke | None) -> QPen:
    if stroke is None:
        return QPen(Qt.PenStyle.NoPen)
    pen = QPen(QColor(stroke.color))
    pen.setWidthF(stroke.width_pt * PT_TO_MM)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    if stroke.dash in DASHES:
        pen.setDashPattern(DASHES[stroke.dash])
    return pen


def make_catmull_rom_path(points: Sequence[tuple[float, float]], closed: bool) -> QPainterPath:
    """点列から Catmull-Rom 相当の 3次ベジェ曲線の QPainterPath を構築する。"""
    path = QPainterPath()
    if not points:
        return path
    path.moveTo(points[0][0], points[0][1])
    for _p1, c1, c2, p2 in curve_segments(points, closed):
        path.cubicTo(c1[0], c1[1], c2[0], c2[1], p2[0], p2[1])
    if closed and len(points) >= 2:
        path.closeSubpath()
    return path


def _draw_box(painter: QPainter, item: Box) -> None:
    rect = QRectF(item.x, item.y, item.w, item.h)
    path = QPainterPath()
    if item.kind == "ellipse":
        path.addEllipse(rect)
    else:
        radius = min(item.radius, item.w / 2.0, item.h / 2.0)
        path.addRoundedRect(rect, radius, radius) if radius > 0.0 else path.addRect(rect)
    painter.setBrush(QBrush(QColor(item.fill)) if item.fill is not None else QBrush(Qt.BrushStyle.NoBrush))
    painter.setPen(_make_stroke_pen(item.stroke))
    painter.drawPath(path)
    if (layout := layout_for_item(item)) is not None:
        layout.draw(painter)


def _draw_arrow_head(painter: QPainter, tip: tuple[float, float], ux: float, uy: float, head_len: float, color: str) -> None:
    bx, by, hw = tip[0] - ux * head_len, tip[1] - uy * head_len, head_len * 0.42
    poly = QPolygonF([QPointF(tip[0], tip[1]), QPointF(bx - uy * hw, by + ux * hw), QPointF(bx + uy * hw, by - ux * hw)])
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(QColor(color)))
    painter.drawPolygon(poly)


def _draw_arrow(painter: QPainter, item: Arrow, items_by_id: Mapping[Id, Item]) -> None:
    start, end = arrow_endpoints(item, items_by_id)
    dx, dy = end[0] - start[0], end[1] - start[1]
    dist = math.hypot(dx, dy)
    if dist < 1e-6:
        return
    ux, uy = dx / dist, dy / dist
    stroke_w = item.stroke.width_pt * PT_TO_MM
    head_len = min(dist * 0.48 if (item.head_start and item.head_end) else dist, max(1.5, stroke_w * 4.5 + 0.6))
    p1 = (start[0] + ux * head_len, start[1] + uy * head_len) if item.head_start else start
    p2 = (end[0] - ux * head_len, end[1] - uy * head_len) if item.head_end else end

    painter.setPen(_make_stroke_pen(item.stroke))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawLine(QPointF(p1[0], p1[1]), QPointF(p2[0], p2[1]))
    if item.head_start:
        _draw_arrow_head(painter, start, -ux, -uy, head_len, item.stroke.color)
    if item.head_end:
        _draw_arrow_head(painter, end, ux, uy, head_len, item.stroke.color)


def _draw_curve(painter: QPainter, item: Curve) -> None:
    path = make_catmull_rom_path(item.points, item.closed)
    brush = QBrush(QColor(item.fill)) if item.closed and item.fill is not None else QBrush(Qt.BrushStyle.NoBrush)
    painter.setBrush(brush)
    painter.setPen(_make_stroke_pen(item.stroke))
    painter.drawPath(path)


class _FolicaShapeItem(QGraphicsItem):
    """モデル要素 1 つを表示専用で描く QGraphicsItem。"""

    def __init__(
        self,
        item: Item,
        items_by_id: Mapping[Id, Item],
        text_size: tuple[float, float] | None,
        graph_visual: GraphVisual | None = None,
    ) -> None:
        super().__init__()
        self._item = item
        self._items_by_id = items_by_id
        self._text_size = text_size
        self._graph_visual = graph_visual
        self.setData(ITEM_ID_ROLE, item.id)
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        if isinstance(item, Graph) and graph_visual is not None:
            self.setToolTip(graph_visual.error or graph_visual.notice or "")
        self._bounds = self._compute_bounding_rect()

    def shows(self, item: Item, graph_visual: GraphVisual | None = None) -> bool:
        """この絵が item と表示状態をそのまま表しているか。つながった矢印は相手しだいで変わるので使い回さない。"""
        connected = isinstance(item, Arrow) and (item.from_id is not None or item.to_id is not None)
        if self._item is not item or connected:
            return False
        if isinstance(item, Graph):
            if self._graph_visual is None:
                return graph_visual is None or graph_visual.same_appearance(None)
            return self._graph_visual.same_appearance(graph_visual)
        return True

    def _compute_bounding_rect(self) -> QRectF:
        item = self._item
        if isinstance(item, Arrow):
            (x1, y1), (x2, y2) = arrow_endpoints(item, self._items_by_id)
            pad = max(2.0, item.stroke.width_pt * PT_TO_MM * 4.5 + 1.0)
            return QRectF(min(x1, x2) - pad, min(y1, y2) - pad, abs(x2 - x1) + 2.0 * pad, abs(y2 - y1) + 2.0 * pad)
        if isinstance(item, Curve):
            pad = max(1.0, item.stroke.width_pt * PT_TO_MM)
            rect = curve_bounds(item.points, item.closed)
            return QRectF(rect.x, rect.y, rect.w, rect.h).adjusted(-pad, -pad, pad, pad)
        rect = visible_rect(item) if isinstance(item, Picture) else item_bounds(
            item,
            items_by_id=self._items_by_id,
            text_sizes={item.id: self._text_size} if self._text_size is not None else None,
        )
        pad = 2.0
        if isinstance(item, Box) and item.stroke is not None:
            pad = max(pad, item.stroke.width_pt * PT_TO_MM)
        elif isinstance(item, Graph):
            pad = max(pad, (item.font_pt or 8.0) * PT_TO_MM + 1.5)
        elif isinstance(item, Text):
            pad = max(pad, item.text.size_pt * PT_TO_MM * 0.3)
        bounds = QRectF(rect.x, rect.y, rect.w, rect.h)
        if isinstance(item, Box) and (layout := layout_for_item(item)) is not None:
            # 枠より長い文字も描く。範囲に入れないと、打っている途中に切れたり、跡が残ったりする
            bounds = bounds.united(layout.rect())
            pad = max(pad, item.text.size_pt * PT_TO_MM * 0.3)
        return bounds.adjusted(-pad, -pad, pad, pad)

    def boundingRect(self) -> QRectF:
        return self._bounds

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget | None = None) -> None:
        item = self._item
        if isinstance(item, Graph):
            draw_graph(painter, item, self._graph_visual)
        elif isinstance(item, Picture):
            draw_picture(painter, item)
            for part in scale_bar_shapes(item):
                _draw_box(painter, part)
        elif isinstance(item, Box):
            _draw_box(painter, item)
        elif isinstance(item, Text):
            layout_for_item(item, text_size=self._text_size).draw(painter)
        elif isinstance(item, Arrow):
            _draw_arrow(painter, item, self._items_by_id)
        elif isinstance(item, Curve):
            _draw_curve(painter, item)


def create_item_graphics(
    item: Item,
    page: Page,
    *,
    text_size: tuple[float, float] | None = None,
    graph_visual: GraphVisual | None = None,
) -> QGraphicsItem:
    """単一要素に対応する QGraphicsItem を生成する。"""
    return _FolicaShapeItem(item, {existing.id: existing for existing in page.items}, text_size, graph_visual)


def build_page_item_graphics(
    page: Page,
    *,
    text_sizes: Mapping[Id, tuple[float, float]] | None = None,
    previous: Mapping[Id, QGraphicsItem] | None = None,
    graph_visual_for: Callable[[Id], GraphVisual | None] | None = None,
) -> dict[Id, QGraphicsItem]:
    """ページ内の表示対象(hidden=False)要素を QGraphicsItem の辞書に変換する。

    previous に、中身の変わらない要素の絵があれば、作り直さずに使う。
    """
    items_by_id = {existing.id: existing for existing in page.items}
    result: dict[Id, QGraphicsItem] = {}
    for z_idx, item in enumerate(page.items):
        if item.hidden:
            continue
        size = text_sizes.get(item.id) if text_sizes is not None else None
        if size is None and isinstance(item, Text):
            size = measure_text_size_mm(item.text)
        g_visual = graph_visual_for(item.id) if graph_visual_for is not None and isinstance(item, Graph) else None
        old = previous.get(item.id) if previous is not None else None
        if isinstance(old, _FolicaShapeItem) and old.shows(item, g_visual):
            gfx = old
        else:
            gfx = _FolicaShapeItem(item, items_by_id, size, g_visual)
        gfx.setZValue(float(z_idx))
        result[item.id] = gfx
    return result


def _point_to_segment_distance(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    vx, vy = x2 - x1, y2 - y1
    len_sq = vx * vx + vy * vy
    if len_sq <= 1e-12:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * vx + (py - y1) * vy) / len_sq))
    return math.hypot(px - (x1 + t * vx), py - (y1 + t * vy))


def _hit_curve(item: Curve, px: float, py: float, tolerance_mm: float) -> bool:
    if item.closed and item.fill is not None and make_catmull_rom_path(item.points, item.closed).contains(QPointF(px, py)):
        return True
    hit = curve_nearest_point(item.points, item.closed, (px, py))
    return hit is not None and hit[3] <= tolerance_mm


def _hit_box(item: Box, px: float, py: float) -> bool:
    if item.kind == "ellipse":
        rx, ry = item.w / 2.0, item.h / 2.0
        if rx <= 1e-9 or ry <= 1e-9:
            return False
        return ((px - (item.x + rx)) / rx) ** 2 + ((py - (item.y + ry)) / ry) ** 2 <= 1.0
    return item.x <= px <= item.x + item.w and item.y <= py <= item.y + item.h


def hit_test_item(
    page: Page,
    point_mm: tuple[float, float],
    tolerance_mm: float,
    *,
    text_sizes: Mapping[Id, tuple[float, float]] | None = None,
) -> Item | None:
    """手前(末尾)から奥(先頭)へ走査し、最初に当たった表示要素を返す。"""
    px, py = point_mm
    items_by_id = {existing.id: existing for existing in page.items}
    for item in reversed(page.items):
        if item.hidden:
            continue
        if isinstance(item, Box) and _hit_box(item, px, py):
            return item
        if isinstance(item, Graph) and item.x <= px <= item.x + item.w and item.y <= py <= item.y + item.h:
            return item
        if isinstance(item, Text):
            size = (text_sizes.get(item.id) if text_sizes is not None else None) or measure_text_size_mm(item.text)
            rect: Rect = item_bounds(item, items_by_id=items_by_id, text_sizes={item.id: size})
            if rect.x <= px <= rect.x + rect.w and rect.y <= py <= rect.y + rect.h:
                return item
        elif isinstance(item, Arrow):
            (x1, y1), (x2, y2) = arrow_endpoints(item, items_by_id)
            if _point_to_segment_distance(px, py, x1, y1, x2, y2) <= max(tolerance_mm, item.stroke.width_pt * PT_TO_MM * 0.5):
                return item
        elif isinstance(item, Curve) and _hit_curve(item, px, py, max(tolerance_mm, item.stroke.width_pt * PT_TO_MM * 0.5)):
            return item
    return None
