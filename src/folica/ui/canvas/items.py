"""ページ上の各要素(Graph/Text/Box/Arrow/Curve)を mm 座標の QGraphicsItem として描画する。"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping, Sequence

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QGraphicsItem, QStyleOptionGraphicsItem, QWidget

from folica.model.document import Arrow, Box, Curve, Graph, Id, Item, Page, RichText, Stroke, Text
from folica.model.geometry import PT_TO_MM, Rect, arrow_endpoints, graph_frame, item_bounds

ITEM_ID_ROLE = int(Qt.ItemDataRole.UserRole)

_FONT_PX_BASE = 100
_SCRIPT_SCALE = 0.68
_SUPER_OFFSET_RATIO = -0.38
_SUB_OFFSET_RATIO = 0.18
_LINE_HEIGHT_RATIO = 1.25
_FAKE_GRAPH_COLORS = (
    ("#1F77B4", "#D62728"),
    ("#0F4C5C", "#E07A5F"),
    ("#2A9D8F", "#264653"),
    ("#1F77B4", "#FF7F0E"),
)


def make_rich_text_font(font_family: str, *, bold: bool = False, italic: bool = False) -> QFont:
    """7章の決まりに従い、100 px・ヒンティング無しで書体を作る。"""
    font = QFont(font_family or "Arial")
    font.setPixelSize(_FONT_PX_BASE)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    font.setBold(bold)
    font.setItalic(italic)
    return font


def _paragraph_width_mm(runs: Sequence, rich: RichText, base_scale: float) -> float:
    total = 0.0
    for run in runs:
        if not run.text:
            continue
        script_scale = _SCRIPT_SCALE if run.script in ("super", "sub") else 1.0
        font = make_rich_text_font(rich.font, bold=run.bold, italic=run.italic)
        total += QFontMetricsF(font).horizontalAdvance(run.text) * base_scale * script_scale
    return total


def measure_text_size_mm(rich: RichText) -> tuple[float, float]:
    """RichText の描画サイズ (width_mm, height_mm) を QFontMetricsF で計算する。"""
    font_mm = rich.size_pt * PT_TO_MM
    base_scale = font_mm / _FONT_PX_BASE
    paragraphs = rich.paragraphs or ((),)
    max_w = max((_paragraph_width_mm(p, rich, base_scale) for p in paragraphs), default=0.0)
    return (max(1.0, max_w), font_mm * _LINE_HEIGHT_RATIO * max(1, len(paragraphs)))


def _draw_rich_text(
    painter: QPainter,
    rich: RichText,
    x: float,
    y: float,
    box_w: float,
    box_h: float,
    *,
    align_override: str | None = None,
    center_v: bool = False,
) -> None:
    font_mm = rich.size_pt * PT_TO_MM
    base_scale = font_mm / _FONT_PX_BASE
    line_h = font_mm * _LINE_HEIGHT_RATIO
    paragraphs = rich.paragraphs or ((),)
    top_y = y + (box_h - line_h * len(paragraphs)) / 2.0 if center_v else y

    base_fm = QFontMetricsF(make_rich_text_font(rich.font))
    ascent_mm = base_fm.ascent() * base_scale
    baseline_pad = (line_h - (base_fm.ascent() + base_fm.descent()) * base_scale) / 2.0
    align = align_override if align_override is not None else rich.align

    painter.save()
    painter.setPen(QColor(rich.color))
    for row_idx, runs in enumerate(paragraphs):
        line_w = _paragraph_width_mm(runs, rich, base_scale)
        cursor_x = x + (box_w - line_w) / 2.0 if align == "center" else (x + box_w - line_w if align == "right" else x)
        baseline_y = top_y + row_idx * line_h + baseline_pad + ascent_mm
        for run in runs:
            if not run.text:
                continue
            script_scale = _SCRIPT_SCALE if run.script in ("super", "sub") else 1.0
            dy = (_SUPER_OFFSET_RATIO if run.script == "super" else (_SUB_OFFSET_RATIO if run.script == "sub" else 0.0)) * font_mm
            font = make_rich_text_font(rich.font, bold=run.bold, italic=run.italic)
            run_scale = base_scale * script_scale
            painter.save()
            painter.setFont(font)
            painter.translate(cursor_x, baseline_y + dy)
            painter.scale(run_scale, run_scale)
            painter.drawText(QPointF(0.0, 0.0), run.text)
            painter.restore()
            cursor_x += QFontMetricsF(font).horizontalAdvance(run.text) * run_scale
    painter.restore()


def _make_stroke_pen(stroke: Stroke | None) -> QPen:
    if stroke is None:
        return QPen(Qt.PenStyle.NoPen)
    pen = QPen(QColor(stroke.color))
    pen.setWidthF(stroke.width_pt * PT_TO_MM)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    if stroke.dash == "dash":
        pen.setDashPattern([3.0, 2.0])
    elif stroke.dash == "dot":
        pen.setDashPattern([1.0, 1.5])
    return pen


def _make_cosmetic_pen(color: str, width_px: float = 1.0) -> QPen:
    pen = QPen(QColor(color))
    pen.setWidthF(width_px)
    pen.setCosmetic(True)
    return pen


def make_catmull_rom_path(points: Sequence[tuple[float, float]], closed: bool) -> QPainterPath:
    """点列から Catmull-Rom 相当の 3次ベジェ曲線の QPainterPath を構築する。"""
    path = QPainterPath()
    count = len(points)
    if count == 0:
        return path
    path.moveTo(points[0][0], points[0][1])
    if count < 2:
        return path

    def _at(index: int) -> tuple[float, float]:
        return points[index % count] if closed else points[max(0, min(count - 1, index))]

    for i in range(count if closed else count - 1):
        p0, p1, p2, p3 = _at(i - 1), _at(i), _at(i + 1), _at(i + 2)
        c1 = (p1[0] + (p2[0] - p0[0]) / 6.0, p1[1] + (p2[1] - p0[1]) / 6.0)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6.0, p2[1] - (p3[1] - p1[1]) / 6.0)
        path.cubicTo(c1[0], c1[1], c2[0], c2[1], p2[0], p2[1])
    if closed:
        path.closeSubpath()
    return path


def _draw_fake_graph(painter: QPainter, item: Graph) -> None:
    outer = QRectF(item.x, item.y, item.w, item.h)
    painter.fillRect(outer, QColor("#FFFFFF"))
    painter.setPen(_make_cosmetic_pen("#D0D7DE", 1.0))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRect(outer)

    frame = graph_frame(item)
    f_rect = QRectF(frame.x, frame.y, frame.w, frame.h)
    digest = hashlib.sha256(item.project.encode("utf-8")).digest()
    c1, c2 = _FAKE_GRAPH_COLORS[digest[0] % len(_FAKE_GRAPH_COLORS)]
    spec_mode = (digest[1] % 2) == 0

    painter.save()
    painter.setClipRect(f_rect)
    for color, second in ((c1, False), (c2, True)):
        path = QPainterPath()
        for idx in range(81):
            t = idx / 80.0
            if spec_mode:
                mu, sigma, amp = (0.62, 0.14, 0.66) if second else (0.38, 0.11, 0.84)
                val = 0.08 + amp * math.exp(-(((t - mu) / sigma) ** 2)) + 0.01 * math.sin(t * 28.0)
            else:
                val = 0.5 + (0.30 if second else 0.42) * math.tanh((t - 0.5) * (3.2 if second else 5.2))
            pt = QPointF(frame.x + t * frame.w, frame.y + (1.0 - max(0.02, min(0.98, val))) * frame.h)
            path.moveTo(pt) if idx == 0 else path.lineTo(pt)
        pen = QPen(QColor(color))
        pen.setWidthF(1.3 * PT_TO_MM)
        painter.setPen(pen)
        painter.drawPath(path)
    painter.restore()

    axis_pen = QPen(QColor("#111111"))
    axis_pen.setWidthF(0.8 * PT_TO_MM)
    painter.setPen(axis_pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRect(f_rect)

    label_mm = (item.font_pt if item.font_pt is not None else 8.0) * PT_TO_MM
    tick_len = min(max(0.8, label_mm * 0.35), max(0.8, min(frame.w, frame.h) * 0.08))
    for i in range(4):
        tx = frame.x + frame.w * (i / 3.0)
        painter.drawLine(QPointF(tx, f_rect.bottom()), QPointF(tx, f_rect.bottom() + tick_len))
    for i in range(3):
        ty = f_rect.bottom() - frame.h * (0.08 + 0.84 * (i / 2.0))
        painter.drawLine(QPointF(frame.x, ty), QPointF(frame.x - tick_len, ty))

    label_scale = label_mm / _FONT_PX_BASE
    painter.save()
    painter.setFont(make_rich_text_font(item.font or "Arial"))
    painter.setPen(QColor("#56606A"))
    painter.translate(frame.x + 1.5, frame.y + label_mm * 1.2)
    painter.scale(label_scale, label_scale)
    painter.drawText(QPointF(0.0, 0.0), item.name)
    painter.restore()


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
    if item.text is not None:
        _draw_rich_text(painter, item.text, item.x, item.y, item.w, item.h, align_override="center", center_v=True)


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

    def __init__(self, item: Item, items_by_id: Mapping[Id, Item], text_size: tuple[float, float] | None) -> None:
        super().__init__()
        self._item = item
        self._items_by_id = items_by_id
        self._text_size = text_size
        self.setData(ITEM_ID_ROLE, item.id)
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self._bounds = self._compute_bounding_rect()

    def shows(self, item: Item) -> bool:
        """この絵が item をそのまま表しているか。つながった矢印は相手しだいで変わるので使い回さない。"""
        connected = isinstance(item, Arrow) and (item.from_id is not None or item.to_id is not None)
        return self._item is item and not connected

    def _compute_bounding_rect(self) -> QRectF:
        item = self._item
        if isinstance(item, Arrow):
            (x1, y1), (x2, y2) = arrow_endpoints(item, self._items_by_id)
            pad = max(2.0, item.stroke.width_pt * PT_TO_MM * 4.5 + 1.0)
            return QRectF(min(x1, x2) - pad, min(y1, y2) - pad, abs(x2 - x1) + 2.0 * pad, abs(y2 - y1) + 2.0 * pad)
        if isinstance(item, Curve):
            pad = max(1.0, item.stroke.width_pt * PT_TO_MM)
            return make_catmull_rom_path(item.points, item.closed).boundingRect().adjusted(-pad, -pad, pad, pad)
        rect = item_bounds(
            item,
            items_by_id=self._items_by_id,
            text_sizes={item.id: self._text_size} if self._text_size is not None else None,
        )
        pad = 2.0
        if isinstance(item, Box) and item.stroke is not None:
            pad = max(pad, item.stroke.width_pt * PT_TO_MM)
        elif isinstance(item, Graph):
            pad = max(pad, (item.font_pt or 8.0) * PT_TO_MM + 1.5)
        return QRectF(rect.x - pad, rect.y - pad, rect.w + 2.0 * pad, rect.h + 2.0 * pad)

    def boundingRect(self) -> QRectF:
        return self._bounds

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget | None = None) -> None:
        item = self._item
        if isinstance(item, Graph):
            _draw_fake_graph(painter, item)
        elif isinstance(item, Box):
            _draw_box(painter, item)
        elif isinstance(item, Text):
            w, h = self._text_size if self._text_size is not None else measure_text_size_mm(item.text)
            _draw_rich_text(painter, item.text, item.x, item.y, w, h)
        elif isinstance(item, Arrow):
            _draw_arrow(painter, item, self._items_by_id)
        elif isinstance(item, Curve):
            _draw_curve(painter, item)


def create_item_graphics(item: Item, page: Page, *, text_size: tuple[float, float] | None = None) -> QGraphicsItem:
    """単一要素に対応する QGraphicsItem を生成する。"""
    return _FolicaShapeItem(item, {existing.id: existing for existing in page.items}, text_size)


def build_page_item_graphics(
    page: Page,
    *,
    text_sizes: Mapping[Id, tuple[float, float]] | None = None,
    previous: Mapping[Id, QGraphicsItem] | None = None,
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
        old = previous.get(item.id) if previous is not None else None
        gfx = old if isinstance(old, _FolicaShapeItem) and old.shows(item) else _FolicaShapeItem(item, items_by_id, size)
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
    path = make_catmull_rom_path(item.points, item.closed)
    if item.closed and item.fill is not None and path.contains(QPointF(px, py)):
        return True
    poly_count = max(16, len(item.points) * 16)
    prev = path.pointAtPercent(0.0)
    for step in range(1, poly_count + 1):
        curr = path.pointAtPercent(step / poly_count)
        if _point_to_segment_distance(px, py, prev.x(), prev.y(), curr.x(), curr.y()) <= tolerance_mm:
            return True
        prev = curr
    return False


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
