"""点と方向線の印(ダイレクト選択時)と、描きかけの曲線プレビューを管理する。"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from typing import TypeVar

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPen
from PySide6.QtWidgets import QGraphicsEllipseItem, QGraphicsItem, QGraphicsLineItem, QGraphicsPathItem, QGraphicsRectItem

from folica.model.anchors import CORNER, Handle, Side, as_path
from folica.model.document import Box, Curve, Id, Item, Stroke
from folica.model.geometry import PT_TO_MM, Point
from folica.ui.canvas.items import make_curve_path

CURVE_POINT_SIZE_PX = 7.0
CURVE_POINT_HIT_RADIUS_PX = 8.0
CURVE_CLOSE_RING_PX = 12.0
HANDLE_TIP_SIZE_PX = 6.0
DEFAULT_CURVE_STROKE = Stroke(color="#1F77B4", width_pt=1.5, dash="solid")
HandleKey = tuple[int, Side]
_Key = TypeVar("_Key")


def editable_path(selected_items: tuple[Item, ...]) -> Curve | None:
    """点を直せるもの(四角・丸・多角形・曲線)を1つだけ選んでいるとき、その方向線のある形。"""
    if len(selected_items) != 1:
        return None
    target = selected_items[0]
    if not isinstance(target, (Box, Curve)) or target.locked or target.hidden:
        return None
    return as_path(target)


def handle_tip(point: Point, handle: Handle, side: Side) -> Point | None:
    """方向線の先。長さが無ければ None。"""
    dx, dy = handle[:2] if side == "in" else handle[2:]
    return (point[0] + dx, point[1] + dy) if dx or dy else None


def _cosmetic_pen(color: str, width_px: float) -> QPen:
    pen = QPen(QColor(color))
    pen.setWidthF(width_px)
    pen.setCosmetic(True)
    return pen


def _stroke_pen(stroke: Stroke, *, alpha: int = 255) -> QPen:
    color = QColor(stroke.color)
    color.setAlpha(alpha)
    pen = QPen(color)
    pen.setWidthF(stroke.width_pt * PT_TO_MM)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def _add_handle(
    point: Point, tip: Point, px_per_mm: float, add_item: Callable[[QGraphicsItem, float], None], color: str, z_value: float,
) -> None:
    line = QGraphicsLineItem(*point, *tip)
    line.setPen(_cosmetic_pen(color, 1.0))
    add_item(line, z_value)
    size = HANDLE_TIP_SIZE_PX / px_per_mm
    dot = QGraphicsEllipseItem(QRectF(tip[0] - size / 2.0, tip[1] - size / 2.0, size, size))
    dot.setPen(_cosmetic_pen(color, 1.0))
    dot.setBrush(QBrush(QColor(color)))
    add_item(dot, z_value + 0.1)


class CurveOverlayPart:
    """CanvasOverlay から委譲される曲線の点ハンドル・描きかけプレビュー担当。"""

    def __init__(self) -> None:
        self.curve_id: Id | None = None
        self.path: Curve | None = None
        self.handle_positions: dict[HandleKey, Point] = {}
        self.point_positions: tuple[Point, ...] = ()
        self.selected_point: int | None = None
        self._point_count = 0
        self.draft_points: tuple[Point, ...] = ()
        self.draft_handles: tuple[Handle, ...] = ()
        self.draft_cursor: Point | None = None
        self.draft_close_hint: bool = False
        self.draft_stroke: Stroke = DEFAULT_CURVE_STROKE

    def clear(self) -> None:
        self.curve_id = None
        self.path = None
        self.point_positions = ()
        self.handle_positions = {}
        self.selected_point = None
        self.clear_draft()

    def clear_marks(self) -> None:
        self.point_positions = ()
        self.handle_positions = {}

    def clear_draft(self) -> None:
        self.draft_points = ()
        self.draft_handles = ()
        self.draft_cursor = None
        self.draft_close_hint = False

    def sync_selection(self, selected_items: tuple[Item, ...], *, direct_mode: bool) -> None:
        """選択や道具の変化に合わせて、選んだ点番号の整合性を保つ。"""
        self.path = editable_path(selected_items) if direct_mode else None
        if self.path is None:
            self.selected_point = None
            self.curve_id = None
            return
        # 点の数が変わると、同じ番号が別の点を指す(元に戻したときなど)
        if self.path.id != self.curve_id or len(self.path.points) != self._point_count:
            self.selected_point = None
        self.curve_id = self.path.id
        self._point_count = len(self.path.points)

    @staticmethod
    def _nearest(positions: Iterable[tuple[_Key, Point]], point_mm: Point, px_per_mm: float) -> tuple[_Key, float] | None:
        """当たり半径の中で、いちばん近いものと、その距離(px)。"""
        if not math.isfinite(px_per_mm) or px_per_mm <= 0.0:
            return None
        near = [(key, math.dist(point_mm, at) * px_per_mm) for key, at in positions]
        near = [pair for pair in near if pair[1] <= CURVE_POINT_HIT_RADIUS_PX]
        return min(near, key=lambda pair: pair[1]) if near else None

    def hit_test_point(self, point_mm: Point, px_per_mm: float) -> int | None:
        """曲線の点ハンドル中心から当たり半径内の最寄り点番号を返す。"""
        hit = self._nearest(enumerate(self.point_positions), point_mm, px_per_mm)
        return hit[0] if hit is not None else None

    def hit_test_handle(self, point_mm: Point, px_per_mm: float) -> HandleKey | None:
        """方向線の先に当たっていれば (点の番号, 側)。点の方が近ければ、点を選べるように None。"""
        hit = self._nearest(self.handle_positions.items(), point_mm, px_per_mm)
        point = self._nearest(enumerate(self.point_positions), point_mm, px_per_mm)
        return hit[0] if hit is not None and (point is None or hit[1] < point[1]) else None

    def _shown_handles(self, path: Curve) -> tuple[HandleKey, ...]:
        """選んだ点の2本と、両どなりの、この点へ向く側。"""
        index, count = self.selected_point, len(path.points)
        if index is None or not 0 <= index < count:
            return ()
        shown: list[HandleKey] = [(index, "in"), (index, "out")]
        if path.closed or index > 0:
            shown.append(((index - 1) % count, "out"))
        if path.closed or index < count - 1:
            shown.append(((index + 1) % count, "in"))
        return tuple(shown)

    def build_points(
        self,
        px_per_mm: float,
        add_item: Callable[[QGraphicsItem, float], None],
        selection_color: str,
        z_value: float,
    ) -> bool:
        """点を直せるもの1つだけを選んだときに、形の細い線・全部の点・方向線を描く。"""
        self.point_positions, self.handle_positions = (), {}
        path = self.path
        if path is None:
            return False
        assert path.handles is not None
        self.point_positions = path.points

        outline = QGraphicsPathItem(make_curve_path(path.points, path.closed, path.handles))
        outline.setPen(_cosmetic_pen(selection_color, 1.0))
        add_item(outline, z_value - 0.5)
        for index, side in self._shown_handles(path):
            tip = handle_tip(path.points[index], path.handles[index], side)
            if tip is None:
                continue
            self.handle_positions[(index, side)] = tip
            _add_handle(path.points[index], tip, px_per_mm, add_item, selection_color, z_value)

        size_mm = CURVE_POINT_SIZE_PX / px_per_mm
        half = size_mm / 2.0
        pen = _cosmetic_pen(selection_color, 1.4)
        selected_brush = QBrush(QColor(selection_color))
        normal_brush = QBrush(QColor("#FFFFFF"))
        for idx, (px, py) in enumerate(path.points):
            box = QGraphicsRectItem(QRectF(px - half, py - half, size_mm, size_mm))
            box.setPen(pen)
            box.setBrush(selected_brush if idx == self.selected_point else normal_brush)
            add_item(box, z_value + 0.2)
        return True

    def build_draft(
        self,
        px_per_mm: float,
        add_item: Callable[[QGraphicsItem, float], None],
        selection_color: str,
        z_value: float,
    ) -> None:
        """描きかけの曲線と、次の線の薄い予告、置いた点の印を描く。"""
        if not self.draft_points:
            return
        no_brush = QBrush(Qt.BrushStyle.NoBrush)
        handles = self.draft_handles or (CORNER,) * len(self.draft_points)

        # 次の線の薄い予告(閉じるときは閉じた形、それ以外は次の点までつないだ形)
        if self.draft_close_hint and len(self.draft_points) >= 3:
            preview_path = make_curve_path(self.draft_points, True, handles)
            preview_item = QGraphicsPathItem(preview_path)
            preview_item.setPen(_stroke_pen(self.draft_stroke, alpha=110))
            preview_item.setBrush(no_brush)
            add_item(preview_item, z_value)
        elif self.draft_cursor is not None:
            preview_pts = (*self.draft_points, self.draft_cursor)
            preview_path = make_curve_path(preview_pts, False, (*handles, CORNER))
            preview_item = QGraphicsPathItem(preview_path)
            preview_item.setPen(_stroke_pen(self.draft_stroke, alpha=110))
            preview_item.setBrush(no_brush)
            add_item(preview_item, z_value)

        # すでに置いた点同士を結ぶ確定済みの線
        if len(self.draft_points) >= 2:
            solid_item = QGraphicsPathItem(make_curve_path(self.draft_points, False, handles))
            solid_item.setPen(_stroke_pen(self.draft_stroke, alpha=255))
            solid_item.setBrush(no_brush)
            add_item(solid_item, z_value + 0.5)

        # 最後に置いた点の方向線。引いている間、曲がり方が分かる
        for side in ("in", "out"):
            tip = handle_tip(self.draft_points[-1], handles[-1], side)
            if tip is not None:
                _add_handle(self.draft_points[-1], tip, px_per_mm, add_item, selection_color, z_value + 0.7)

        # 置いた点の印。最初の点に近づいて閉じられるときは丸い輪を足して示す
        size_mm = CURVE_POINT_SIZE_PX / px_per_mm
        half = size_mm / 2.0
        pt_pen = _cosmetic_pen(selection_color, 1.3)
        pt_brush = QBrush(QColor("#FFFFFF"))
        for idx, (px, py) in enumerate(self.draft_points):
            marker = QGraphicsRectItem(QRectF(px - half, py - half, size_mm, size_mm))
            marker.setPen(pt_pen)
            marker.setBrush(QBrush(QColor(selection_color)) if idx == 0 and self.draft_close_hint else pt_brush)
            add_item(marker, z_value + 1.0)
        if self.draft_close_hint:
            fx, fy = self.draft_points[0]
            ring_mm = CURVE_CLOSE_RING_PX / px_per_mm
            ring = QGraphicsEllipseItem(QRectF(fx - ring_mm / 2.0, fy - ring_mm / 2.0, ring_mm, ring_mm))
            ring.setPen(_cosmetic_pen(selection_color, 1.5))
            ring.setBrush(no_brush)
            add_item(ring, z_value + 1.1)
