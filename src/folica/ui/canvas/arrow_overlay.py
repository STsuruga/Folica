"""矢印の両端丸ハンドル(直径 9 px)と接続先の青い枠オーバーレイを管理する。"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from typing import Literal

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainterPath, QPen
from PySide6.QtWidgets import QGraphicsEllipseItem, QGraphicsItem, QGraphicsPathItem, QGraphicsRectItem

from folica.model.document import Arrow, Box, Id, Item
from folica.model.geometry import arrow_endpoints

ArrowHandleName = Literal["start", "end"]
ARROW_HANDLE_DIAMETER_PX = 9.0
ARROW_HANDLE_HIT_RADIUS_PX = 8.0
ARROW_HANDLE_HIT_RADIUS_MIN_PX = 3.5
CONNECT_BORDER_WIDTH_PX = 2.2


def _cosmetic_pen(color: str, width_px: float) -> QPen:
    pen = QPen(QColor(color))
    pen.setWidthF(width_px)
    pen.setCosmetic(True)
    return pen


class ArrowOverlayPart:
    """CanvasOverlay から委譲される矢印ハンドル・接続先ハイライト描画担当。"""

    def __init__(self) -> None:
        self.handle_positions: dict[ArrowHandleName, tuple[float, float]] = {}
        self.handle_connected: dict[ArrowHandleName, bool] = {}
        self.connect_targets: tuple[Box, ...] = ()

    def clear(self) -> None:
        self.handle_positions = {}
        self.handle_connected = {}
        self.connect_targets = ()

    def clear_feedback(self) -> None:
        self.connect_targets = ()

    def hit_test_handle(self, point_mm: tuple[float, float], px_per_mm: float) -> ArrowHandleName | None:
        """矢印の端点丸ハンドル中心から当たり半径内の最寄りハンドル名を返す。"""
        if not math.isfinite(px_per_mm) or px_per_mm <= 0.0 or not self.handle_positions:
            return None
        p1 = self.handle_positions.get("start")
        p2 = self.handle_positions.get("end")
        if p1 is None or p2 is None:
            return None
        arrow_len_px = math.hypot((p2[0] - p1[0]) * px_per_mm, (p2[1] - p1[1]) * px_per_mm)
        best_dist = max(ARROW_HANDLE_HIT_RADIUS_MIN_PX, min(ARROW_HANDLE_HIT_RADIUS_PX, arrow_len_px / 3.0))
        best_name: ArrowHandleName | None = None
        px, py = point_mm
        for name, (hx, hy) in self.handle_positions.items():
            dist_px = math.hypot((px - hx) * px_per_mm, (py - hy) * px_per_mm)
            if dist_px <= best_dist:
                best_dist = dist_px
                best_name = name
        return best_name

    def build_handles(
        self,
        selected_items: tuple[Item, ...],
        items_by_id: Mapping[Id, Item],
        px_per_mm: float,
        add_item: Callable[[QGraphicsItem, float], None],
        selection_color: str,
        z_value: float,
    ) -> bool:
        """矢印 1 つだけの選択時(非ロック)に両端の丸い印を描き、描画したら True を返す。"""
        self.handle_positions = {}
        self.handle_connected = {}
        if len(selected_items) != 1:
            return False
        target = selected_items[0]
        if not isinstance(target, Arrow) or target.locked:
            return False

        p1, p2 = arrow_endpoints(target, items_by_id)
        self.handle_positions = {"start": p1, "end": p2}
        self.handle_connected = {"start": target.from_id is not None, "end": target.to_id is not None}

        diameter_mm = ARROW_HANDLE_DIAMETER_PX / px_per_mm
        radius_mm = diameter_mm / 2.0
        pen = _cosmetic_pen(selection_color, 1.5)
        filled_brush = QBrush(QColor(selection_color))
        hollow_brush = QBrush(QColor("#FFFFFF"))

        for name in ("start", "end"):
            hx, hy = self.handle_positions[name]
            circle = QGraphicsEllipseItem(QRectF(hx - radius_mm, hy - radius_mm, diameter_mm, diameter_mm))
            circle.setPen(pen)
            circle.setBrush(filled_brush if self.handle_connected[name] else hollow_brush)
            add_item(circle, z_value)
        return True

    def build_connect_targets(
        self,
        add_item: Callable[[QGraphicsItem, float], None],
        selection_color: str,
        z_value: float,
    ) -> None:
        """矢印の接続先候補(四角・丸)を青い枠で強調表示する。"""
        if not self.connect_targets:
            return
        pen = _cosmetic_pen(selection_color, CONNECT_BORDER_WIDTH_PX)
        no_brush = QBrush(Qt.BrushStyle.NoBrush)
        for box in self.connect_targets:
            rect = QRectF(box.x, box.y, box.w, box.h)
            gfx: QGraphicsItem
            if box.kind == "ellipse":
                ellipse = QGraphicsEllipseItem(rect)
                ellipse.setPen(pen)
                ellipse.setBrush(no_brush)
                gfx = ellipse
            elif box.radius > 0.0:
                radius = min(box.radius, box.w / 2.0, box.h / 2.0)
                path = QPainterPath()
                path.addRoundedRect(rect, radius, radius)
                p_item = QGraphicsPathItem(path)
                p_item.setPen(pen)
                p_item.setBrush(no_brush)
                gfx = p_item
            else:
                r_item = QGraphicsRectItem(rect)
                r_item.setPen(pen)
                r_item.setBrush(no_brush)
                gfx = r_item
            add_item(gfx, z_value)
