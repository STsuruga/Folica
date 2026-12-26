"""四角の角の内側に出す丸みの印(直径 8 px)の描画と当たり判定を管理する。"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import replace

from PySide6.QtCore import QRectF
from PySide6.QtGui import QBrush, QColor, QPen
from PySide6.QtWidgets import QGraphicsEllipseItem, QGraphicsItem

from folica.model.document import Box, Item
from folica.model.geometry import Point
from folica.model.outline import corner_radii

CORNER_HANDLE_DIAMETER_PX = 8.0
CORNER_HANDLE_HIT_RADIUS_PX = 7.0
CORNER_MIN_INSET_PX = 12.0
CORNER_MIN_SHORT_SIDE_PX = 40.0
CORNER_SIGNS: tuple[tuple[float, float], ...] = (
    (1.0, 1.0),
    (-1.0, 1.0),
    (-1.0, -1.0),
    (1.0, -1.0),
)


def _cosmetic_pen(color: str, width_px: float) -> QPen:
    pen = QPen(QColor(color))
    pen.setWidthF(width_px)
    pen.setCosmetic(True)
    return pen


def corner_vertices(box: Box) -> tuple[Point, Point, Point, Point]:
    """左上・右上・右下・左下の角の座標(mm)を返す。"""
    left, top, right, bottom = box.x, box.y, box.x + box.w, box.y + box.h
    return ((left, top), (right, top), (right, bottom), (left, bottom))


def corner_handle_positions(box: Box, px_per_mm: float) -> tuple[Point, Point, Point, Point]:
    """左上・右上・右下・左下の丸み印の中心座標(mm)を返す。"""
    radii = corner_radii(box)
    min_inset = CORNER_MIN_INSET_PX / px_per_mm
    verts = corner_vertices(box)
    pts = tuple(
        (vx + sx * max(r, min_inset), vy + sy * max(r, min_inset))
        for (vx, vy), (sx, sy), r in zip(verts, CORNER_SIGNS, radii, strict=True)
    )
    return (pts[0], pts[1], pts[2], pts[3])


def apply_corner_drag(box: Box, drag_idx: int, single_only: bool, dx: float, dy: float) -> tuple[Box, float]:
    """角の対角線に沿った動きから新しい丸みを求め、(更新後 Box, 操作中の丸み mm) を返す。"""
    sx, sy = CORNER_SIGNS[drag_idx]
    delta = (dx * sx + dy * sy) / 2.0
    most = min(box.w, box.h) / 2.0
    orig = corner_radii(box)
    val = max(0.0, min(most, orig[drag_idx] + delta))
    if not single_only:
        return replace(box, radius=val, corners=None), val
    c0, c1, c2, c3 = (val if i == drag_idx else orig[i] for i in range(4))
    corners = (c0, c1, c2, c3)
    if max(corners) - min(corners) <= 1e-9:
        other = orig[(drag_idx + 1) % 4]
        unified = other if abs(val - other) <= 1e-9 else val
        return replace(box, radius=unified, corners=None), unified
    return replace(box, radius=max(corners), corners=corners), val


def corner_toward(positions: Sequence[Point], index: int, dx: float, dy: float, near_mm: float) -> int:
    """index の印に重なった印のうち、引いた向きがいちばん自分の角へ向くもの。

    丸みが最大だと、となりの印と同じ所に重なる。決めておかないと、角へ引いても丸みが小さくならない。
    """
    here = positions[index]
    stacked = [i for i, p in enumerate(positions) if math.dist(p, here) <= near_mm]
    return min(stacked, key=lambda i: (round(dx * CORNER_SIGNS[i][0] + dy * CORNER_SIGNS[i][1], 9), i != index))


def can_show_corner_handles(
    selected_items: tuple[Item, ...],
    px_per_mm: float,
    *,
    direct_mode: bool,
) -> Box | None:
    """角の丸みの印を出す条件を満たす四角ならその Box を、満たさなければ None を返す。"""
    if not math.isfinite(px_per_mm) or px_per_mm <= 0.0 or len(selected_items) != 1:
        return None
    target = selected_items[0]
    if (
        not isinstance(target, Box)
        or target.kind != "rect"
        or target.locked
        or target.hidden
        or direct_mode  # ダイレクト選択は点を直す道具。印が重なると、どちらを引くか分からない
        or target.group is not None
    ):
        return None
    if min(target.w, target.h) * px_per_mm + 1e-9 < CORNER_MIN_SHORT_SIDE_PX:
        return None
    return target


class CornerOverlayPart:
    """CanvasOverlay から委譲される四角の角丸ハンドル描画・単一角の選択状態担当。"""

    def __init__(self) -> None:
        self.handle_positions: tuple[Point, ...] = ()
        self.selected_corner: int | None = None
        self._box_key: Box | None = None
        self._vertices: tuple[Point, ...] = ()

    def clear(self) -> None:
        self.handle_positions = ()
        self.selected_corner = None
        self._box_key = None
        self._vertices = ()

    def sync_selection(
        self,
        selected_items: tuple[Item, ...],
        px_per_mm: float,
        *,
        direct_mode: bool,
    ) -> None:
        """図形の選択や形が変わったら角の選びを外す(同じ図形で丸みだけが変わったときは残す)。"""
        target = can_show_corner_handles(selected_items, px_per_mm, direct_mode=direct_mode)
        if target is None:
            self.selected_corner = None
            self._box_key = None
            return
        key = replace(target, radius=0.0, corners=None)
        if key != self._box_key:
            self.selected_corner = None
            self._box_key = key

    def hit_test_handle(self, point_mm: Point, px_per_mm: float) -> int | None:
        """丸み印の中心から当たり半径内の最寄り角番号(0..3)を返す。"""
        if not math.isfinite(px_per_mm) or px_per_mm <= 0.0 or not self.handle_positions:
            return None
        px, py = point_mm
        best_idx: int | None = None
        best_dist = CORNER_HANDLE_HIT_RADIUS_PX
        best_tie: tuple[bool, float] = (True, math.inf)
        for idx, (hx, hy) in enumerate(self.handle_positions):
            dist_px = math.hypot((px - hx) * px_per_mm, (py - hy) * px_per_mm)
            if dist_px > CORNER_HANDLE_HIT_RADIUS_PX:
                continue
            vx, vy = self._vertices[idx] if idx < len(self._vertices) else (hx, hy)
            tie = (idx != self.selected_corner, math.hypot(px - vx, py - vy))
            # 最大丸みで複数の印が重なったときは、選ばれている角または近い頂点側を優先する
            if best_idx is None or dist_px < best_dist - 1e-6 or (abs(dist_px - best_dist) <= 1e-6 and tie < best_tie):
                best_idx = idx
                best_dist = dist_px
                best_tie = tie
        return best_idx

    def build_handles(
        self,
        selected_items: tuple[Item, ...],
        px_per_mm: float,
        add_item: Callable[[QGraphicsItem, float], None],
        selection_color: str,
        z_value: float,
        *,
        direct_mode: bool,
    ) -> bool:
        """条件を満たす四角 1 つだけの選択時に角の内側へ丸い印を 4 つ描き、描いたら True を返す。"""
        self.handle_positions = ()
        self._vertices = ()
        target = can_show_corner_handles(selected_items, px_per_mm, direct_mode=direct_mode)
        if target is None:
            return False

        positions = corner_handle_positions(target, px_per_mm)
        self.handle_positions = positions
        self._vertices = corner_vertices(target)

        diameter_mm = CORNER_HANDLE_DIAMETER_PX / px_per_mm
        radius_mm = diameter_mm / 2.0
        pen = _cosmetic_pen(selection_color, 1.5)
        filled_brush = QBrush(QColor(selection_color))
        hollow_brush = QBrush(QColor("#FFFFFF"))

        for idx, (hx, hy) in enumerate(positions):
            circle = QGraphicsEllipseItem(QRectF(hx - radius_mm, hy - radius_mm, diameter_mm, diameter_mm))
            circle.setPen(pen)
            circle.setBrush(filled_brush if idx == self.selected_corner else hollow_brush)
            add_item(circle, z_value)
        return True
