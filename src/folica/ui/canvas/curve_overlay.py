"""曲線の点ハンドル(ダイレクト選択時)と、描きかけの曲線プレビューを管理する。"""

from __future__ import annotations

import math
from collections.abc import Callable

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPen
from PySide6.QtWidgets import QGraphicsEllipseItem, QGraphicsItem, QGraphicsPathItem, QGraphicsRectItem

from folica.model.document import Curve, Id, Item, Stroke
from folica.model.geometry import PT_TO_MM, Point
from folica.ui.canvas.items import make_catmull_rom_path

CURVE_POINT_SIZE_PX = 7.0
CURVE_POINT_HIT_RADIUS_PX = 8.0
CURVE_CLOSE_RING_PX = 12.0
DEFAULT_CURVE_STROKE = Stroke(color="#1F77B4", width_pt=1.5, dash="solid")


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


class CurveOverlayPart:
    """CanvasOverlay から委譲される曲線の点ハンドル・描きかけプレビュー担当。"""

    def __init__(self) -> None:
        self.curve_id: Id | None = None
        self.point_positions: tuple[Point, ...] = ()
        self.selected_point: int | None = None
        self._point_count = 0
        self.draft_points: tuple[Point, ...] = ()
        self.draft_cursor: Point | None = None
        self.draft_close_hint: bool = False
        self.draft_stroke: Stroke = DEFAULT_CURVE_STROKE

    def clear(self) -> None:
        self.curve_id = None
        self.point_positions = ()
        self.selected_point = None
        self.clear_draft()

    def clear_draft(self) -> None:
        self.draft_points = ()
        self.draft_cursor = None
        self.draft_close_hint = False

    def sync_selection(self, selected_items: tuple[Item, ...], *, direct_mode: bool) -> None:
        """選択や道具の変化に合わせて、選んだ点番号の整合性を保つ。"""
        if not direct_mode or len(selected_items) != 1:
            self.selected_point = None
            self.curve_id = None
            return
        target = selected_items[0]
        if not isinstance(target, Curve) or target.locked:
            self.selected_point = None
            self.curve_id = None
            return
        # 点の数が変わると、同じ番号が別の点を指す(元に戻したときなど)
        if target.id != self.curve_id or len(target.points) != self._point_count:
            self.selected_point = None
        self.curve_id = target.id
        self._point_count = len(target.points)

    def hit_test_point(self, point_mm: Point, px_per_mm: float) -> int | None:
        """曲線の点ハンドル中心から当たり半径内の最寄り点番号を返す。"""
        if not math.isfinite(px_per_mm) or px_per_mm <= 0.0 or not self.point_positions:
            return None
        best_idx: int | None = None
        best_dist = CURVE_POINT_HIT_RADIUS_PX
        px, py = point_mm
        for idx, (hx, hy) in enumerate(self.point_positions):
            dist_px = math.hypot((px - hx) * px_per_mm, (py - hy) * px_per_mm)
            if dist_px <= best_dist:
                best_dist = dist_px
                best_idx = idx
        return best_idx

    def build_points(
        self,
        selected_items: tuple[Item, ...],
        px_per_mm: float,
        add_item: Callable[[QGraphicsItem, float], None],
        selection_color: str,
        z_value: float,
    ) -> bool:
        """ダイレクト選択で曲線 1 つだけを選んだとき(非ロック)に全部の点へ四角い印を描く。"""
        self.point_positions = ()
        if len(selected_items) != 1:
            return False
        target = selected_items[0]
        if not isinstance(target, Curve) or target.locked:
            return False
        self.curve_id = target.id
        self.point_positions = target.points

        size_mm = CURVE_POINT_SIZE_PX / px_per_mm
        half = size_mm / 2.0
        pen = _cosmetic_pen(selection_color, 1.4)
        selected_brush = QBrush(QColor(selection_color))
        normal_brush = QBrush(QColor("#FFFFFF"))
        for idx, (px, py) in enumerate(target.points):
            box = QGraphicsRectItem(QRectF(px - half, py - half, size_mm, size_mm))
            box.setPen(pen)
            box.setBrush(selected_brush if idx == self.selected_point else normal_brush)
            add_item(box, z_value)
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

        # 次の線の薄い予告(閉じるときは閉じた形、それ以外は次の点までつないだ形)
        if self.draft_close_hint and len(self.draft_points) >= 3:
            preview_path = make_catmull_rom_path(self.draft_points, closed=True)
            preview_item = QGraphicsPathItem(preview_path)
            preview_item.setPen(_stroke_pen(self.draft_stroke, alpha=110))
            preview_item.setBrush(no_brush)
            add_item(preview_item, z_value)
        elif self.draft_cursor is not None:
            preview_pts = (*self.draft_points, self.draft_cursor)
            preview_path = make_catmull_rom_path(preview_pts, closed=False)
            preview_item = QGraphicsPathItem(preview_path)
            preview_item.setPen(_stroke_pen(self.draft_stroke, alpha=110))
            preview_item.setBrush(no_brush)
            add_item(preview_item, z_value)

        # すでに置いた点同士を結ぶ確定済みの線
        if len(self.draft_points) >= 2:
            solid_item = QGraphicsPathItem(make_catmull_rom_path(self.draft_points, closed=False))
            solid_item.setPen(_stroke_pen(self.draft_stroke, alpha=255))
            solid_item.setBrush(no_brush)
            add_item(solid_item, z_value + 0.5)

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
