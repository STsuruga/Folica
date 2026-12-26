"""選択枠・リサイズハンドル・囲み矩形・ガイド線・寸法表示を管理するオーバーレイ層。"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from typing import Literal

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import (
    QGraphicsEllipseItem,
    QGraphicsItem,
    QGraphicsScene,
    QStyleOptionGraphicsItem,
    QWidget,
)

from folica.model.align import SnapGuide, SnapMark
from folica.model.anchors import Handle
from folica.model.document import Box, Graph, Id, Item, Page, Picture
from folica.model.geometry import HandleName, Point, Rect, graph_frame, item_bounds, selection_bounds
from folica.model.layers import is_item_locked_for_edit
from folica.model.scale import group_rect, resizable_group
from folica.model.snap_points import GapMark, PointMark
from folica.ui.canvas import many_selected
from folica.ui.canvas.arrow_overlay import ArrowHandleName, ArrowOverlayPart
from folica.ui.canvas.corner_overlay import CornerOverlayPart
from folica.ui.canvas.curve_overlay import CurveOverlayPart, HandleKey
from folica.ui.canvas.marks import (
    BASIS_BADGE_COLOR,
    BASIS_COLOR,
    BASIS_LINE_PX,
    GUIDE_BADGE_COLOR,
    GUIDE_COLOR,
    ROUND_PX,
    SELECTION_COLOR,
    SQUARE_PX,
    CrispLineItem,
    CrispRectItem,
    mark_pen,
)

DimensionMode = Literal["", "xy", "wh", "x", "y", "w", "h"]

MARQUEE_FILL_COLOR = QColor(0x6C, 0x9B, 0xEA, 0x26)
HANDLE_HIT_RADIUS_PX = 7.0
HANDLE_HIT_RADIUS_MIN_PX = 3.0
OVERLAY_Z_BASE = 1000.0

_HANDLE_FRACTIONS: tuple[tuple[HandleName, float, float], ...] = (
    ("nw", 0.0, 0.0),
    ("n", 0.5, 0.0),
    ("ne", 1.0, 0.0),
    ("e", 1.0, 0.5),
    ("se", 1.0, 1.0),
    ("s", 0.5, 1.0),
    ("sw", 0.0, 1.0),
    ("w", 0.0, 0.5),
)


class _DimensionBadgeItem(QGraphicsItem):
    """拡大率にかかわらず画面上で一定の px サイズで描かれる寸法・基準ラベル。"""

    def __init__(
        self,
        text: str,
        bg_color: str = GUIDE_BADGE_COLOR,
        *,
        anchor: Literal["center", "bottom_left"] = "center",
    ) -> None:
        super().__init__()
        self._text = text
        self._bg_color = QColor(bg_color)
        self._font = QFont("Yu Gothic UI")
        self._font.setPixelSize(11)
        self._font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
        fm = QFontMetricsF(self._font)
        tw, th = fm.horizontalAdvance(text), fm.height()
        box_w, box_h = tw + 10.0, th + 4.0
        if anchor == "bottom_left":
            self._rect = QRectF(0.0, -box_h, box_w, box_h)
            self._text_pos = QPointF(5.0, -box_h / 2.0 + fm.ascent() - (fm.ascent() + fm.descent()) / 2.0)
        else:
            self._rect = QRectF(-box_w / 2.0, -box_h / 2.0, box_w, box_h)
            self._text_pos = QPointF(-box_w / 2.0 + 5.0, fm.ascent() - (fm.ascent() + fm.descent()) / 2.0)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations, True)
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)

    def boundingRect(self) -> QRectF:
        return self._rect.adjusted(-1.0, -1.0, 1.0, 1.0)

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget | None = None) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._bg_color)
        painter.drawRoundedRect(self._rect, 3.0, 3.0)
        painter.setFont(self._font)
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(self._text_pos, self._text)
        painter.restore()


class CanvasOverlay:
    """選択枠・8点ハンドル・囲み枠・吸い付き線・寸法線を表示する管理クラス。"""

    def __init__(self, scene: QGraphicsScene) -> None:
        self._scene = scene
        self._page: Page | None = None
        self._selected_items: tuple[Item, ...] = ()
        self._items_by_id: dict[Id, Item] = {}
        self._text_sizes: dict[Id, tuple[float, float]] = {}
        self._graph_frames: dict[Id, tuple[Rect, ...]] | None = None
        self._px_per_mm = 96.0 / 25.4
        self._basis_rect: Rect | None = None
        self._preview_targets: tuple[Rect, ...] = ()
        self._preview_line: SnapGuide | None = None
        self._marquee_rect: Rect | None = None
        self._guides: tuple[SnapMark, ...] = ()
        self._hover_mark: PointMark | None = None
        self._dimension_mode: DimensionMode = ""
        self._dimension_rect: Rect | None = None
        self._dimension_labels: dict[str, str] = {}
        self._corner_radius_mm: float | None = None
        self._corner_badge_pos: Point | None = None
        self._handle_positions: dict[HandleName, tuple[float, float]] = {}
        self._direct_mode = False
        self._arrow_part = ArrowOverlayPart()
        self._corner_part = CornerOverlayPart()
        self._curve_part = CurveOverlayPart()
        self._gfx_items: list[QGraphicsItem] = []

    @property
    def marquee_rect(self) -> Rect | None: return self._marquee_rect

    @property
    def guides(self) -> tuple[SnapMark, ...]: return self._guides

    @property
    def hover_mark(self) -> PointMark | None: return self._hover_mark

    @property
    def dimension_mode(self) -> DimensionMode: return self._dimension_mode

    @property
    def dimension_rect(self) -> Rect | None: return self._dimension_rect

    @property
    def dimension_labels(self) -> dict[str, str]: return dict(self._dimension_labels)

    @property
    def handle_positions(self) -> dict[HandleName, tuple[float, float]]: return dict(self._handle_positions)

    @property
    def corner_handle_positions(self) -> tuple[Point, ...]: return self._corner_part.handle_positions

    @property
    def selected_corner(self) -> int | None: return self._corner_part.selected_corner

    @property
    def arrow_handle_positions(self) -> dict[ArrowHandleName, tuple[float, float]]: return dict(self._arrow_part.handle_positions)

    @property
    def arrow_handle_connected(self) -> dict[ArrowHandleName, bool]: return dict(self._arrow_part.handle_connected)

    @property
    def connect_target_ids(self) -> tuple[Id, ...]: return tuple(b.id for b in self._arrow_part.connect_targets)

    @property
    def direct_mode(self) -> bool: return self._direct_mode

    @property
    def curve_point_positions(self) -> tuple[Point, ...]: return self._curve_part.point_positions

    @property
    def curve_handle_positions(self) -> dict[HandleKey, Point]: return dict(self._curve_part.handle_positions)

    @property
    def curve_draft_handles(self) -> tuple[Handle, ...]: return self._curve_part.draft_handles

    @property
    def selected_curve_point(self) -> int | None: return self._curve_part.selected_point

    @property
    def curve_draft_points(self) -> tuple[Point, ...]: return self._curve_part.draft_points

    @property
    def curve_draft_cursor(self) -> Point | None: return self._curve_part.draft_cursor

    @property
    def curve_draft_close_hint(self) -> bool: return self._curve_part.draft_close_hint

    @property
    def basis_rect(self) -> Rect | None: return self._basis_rect

    @property
    def preview_targets(self) -> tuple[Rect, ...]: return self._preview_targets

    @property
    def preview_line(self) -> SnapGuide | None: return self._preview_line

    def clear(self) -> None:
        """全オーバーレイ表示と状態を消去する。"""
        self._selected_items = ()
        self._graph_frames = None
        self._basis_rect = None
        self._preview_targets = ()
        self._preview_line = None
        self._marquee_rect = self._dimension_rect = None
        self._guides = ()
        self._dimension_mode = ""
        self._dimension_labels = {}
        self._corner_radius_mm = None
        self._corner_badge_pos = None
        self._handle_positions = {}
        self._arrow_part.clear()
        self._corner_part.clear()
        self._curve_part.clear()
        self._remove_gfx()

    def clear_feedback(self) -> None:
        """選択枠・ハンドルを残したまま、ガイド線・寸法線・囲み矩形を消す。"""
        self._marquee_rect = self._dimension_rect = None
        self._guides = ()
        self._hover_mark = None
        self._dimension_mode = ""
        self._corner_radius_mm = None
        self._corner_badge_pos = None
        self._arrow_part.clear_feedback()
        self._curve_part.clear_draft()
        self._rebuild()

    def set_selection(
        self,
        page: Page | None,
        selected_items: Iterable[Item],
        *,
        text_sizes: Mapping[Id, tuple[float, float]] | None = None,
        graph_frames: Mapping[Id, tuple[Rect, ...]] | None = None,
        px_per_mm: float | None = None,
    ) -> None:
        """選択中の要素群を更新してオーバーレイを再構築する。"""
        self._page = page
        self._hover_mark = None
        self._items_by_id = {item.id: item for item in page.items} if page is not None else {}
        self._selected_items = tuple(item for item in selected_items if not item.hidden)
        self._text_sizes = dict(text_sizes) if text_sizes is not None else {}
        self._graph_frames = {k: tuple(v) for k, v in graph_frames.items()} if graph_frames is not None else None
        if px_per_mm is not None and math.isfinite(px_per_mm) and px_per_mm > 0.0:
            self._px_per_mm = px_per_mm
        self._corner_part.sync_selection(self._selected_items, self._px_per_mm, direct_mode=self._direct_mode)
        self._curve_part.sync_selection(self._selected_items, direct_mode=self._direct_mode)
        self._rebuild()

    def set_direct_mode(self, enabled: bool) -> None:
        """ダイレクト選択の表示(まとまり枠を広げず 1 つずつ・曲線の点印)を切り替える。"""
        if self._direct_mode == enabled:
            return
        self._direct_mode = enabled
        self._corner_part.selected_corner = None
        self._corner_part.sync_selection(self._selected_items, self._px_per_mm, direct_mode=enabled)
        self._curve_part.sync_selection(self._selected_items, direct_mode=enabled)
        self._rebuild()

    def set_selected_corner(self, index: int | None) -> None:
        """選んでいる角の丸み印の番号(0..3 または None)を更新する。"""
        if index is not None and not (0 <= index < 4):
            raise ValueError(f"角の番号が範囲外です: {index}")
        if index == self._corner_part.selected_corner:
            return
        self._corner_part.selected_corner = index
        self._rebuild()

    def set_selected_curve_point(self, index: int | None) -> None:
        """ダイレクト選択で選んでいる曲線の点番号を更新する。"""
        if index == self._curve_part.selected_point:
            return
        self._curve_part.selected_point = index
        self._rebuild()

    def set_curve_draft(
        self,
        points: Iterable[Point],
        cursor: Point | None,
        *,
        handles: Iterable[Handle] = (),
        close_hint: bool = False,
        guides: Iterable[SnapMark] = (),
    ) -> None:
        """描きかけの曲線と吸い付き線を更新する。"""
        self._curve_part.draft_points = tuple(points)
        self._curve_part.draft_handles = tuple(handles)
        self._curve_part.draft_cursor = cursor
        self._curve_part.draft_close_hint = close_hint
        self._guides = tuple(guides)
        self._rebuild()

    def set_basis_rect(self, rect: Rect | None) -> None:
        """そろえる基準の太枠と「基準」札を表示する。None で消去する。"""
        if rect == self._basis_rect:
            return
        self._basis_rect = rect
        self._rebuild()

    def set_arrange_preview(self, targets: Iterable[Rect], line: SnapGuide | None) -> None:
        """そろえる操作の予告枠(点線)と基準線(実線)を更新する。"""
        self._preview_targets = tuple(targets)
        self._preview_line = line
        self._rebuild()

    def clear_arrange_preview(self) -> None:
        """そろえる操作の予告表示を消去する。"""
        if not self._preview_targets and self._preview_line is None:
            return
        self._preview_targets = ()
        self._preview_line = None
        self._rebuild()

    def set_marquee(self, rect: Rect | None) -> None:
        """囲み選択矩形を更新する。"""
        self._marquee_rect = rect
        self._rebuild()

    def set_guides(self, guides: Iterable[SnapMark]) -> None:
        """吸い付きガイド線を更新する。"""
        self._guides = tuple(guides)
        self._rebuild()

    def set_dimensions(self, mode: DimensionMode, rect: Rect | None) -> None:
        """操作中の寸法線と数値表示を更新する。"""
        self._dimension_mode = mode
        self._dimension_rect = rect
        self._rebuild()

    def set_connect_targets(self, boxes: Iterable[Box]) -> None:
        """矢印の接続先候補(四角・丸)の青い強調枠を更新する。"""
        new_targets = tuple(boxes)
        if new_targets == self._arrow_part.connect_targets:
            return
        self._arrow_part.connect_targets = new_targets
        self._rebuild()

    def set_interaction_feedback(
        self,
        *,
        guides: Iterable[SnapMark] = (),
        dimension_mode: DimensionMode = "",
        dimension_rect: Rect | None = None,
        marquee_rect: Rect | None = None,
        connect_targets: Iterable[Box] = (),
        corner_radius: float | None = None,
        corner_badge_pos: Point | None = None,
    ) -> None:
        """ドラッグ中のフィードバック要素を一括更新して再描画回数を抑える。"""
        self._guides = tuple(guides)
        self._hover_mark = None
        self._dimension_mode = dimension_mode
        self._dimension_rect = dimension_rect
        self._marquee_rect = marquee_rect
        self._arrow_part.connect_targets = tuple(connect_targets)
        self._corner_radius_mm = corner_radius
        self._corner_badge_pos = corner_badge_pos
        self._rebuild()

    def show_hover_mark(self, mark: PointMark | None) -> None:
        """今引くと、つかむことになる点。"""
        if mark != self._hover_mark:
            self._hover_mark = mark
            self._rebuild()

    def refresh_scale(self, px_per_mm: float) -> None:
        """ズーム倍率変更時にハンドル・バッジ・突き抜け長を px 一定に保って再構築する。"""
        if not math.isfinite(px_per_mm) or px_per_mm <= 0.0:
            return
        if abs(self._px_per_mm - px_per_mm) <= 1e-9:
            return
        self._px_per_mm = px_per_mm
        self._corner_part.sync_selection(self._selected_items, self._px_per_mm, direct_mode=self._direct_mode)
        self._rebuild()

    def hit_test_handle(self, point_mm: tuple[float, float], px_per_mm: float) -> HandleName | None:
        """ハンドル中心から画面距離 7 px 以内の最寄りハンドル名を返す。

        小さい図形では範囲を狭め、真ん中を引いて動かせる所を残す。
        """
        if not math.isfinite(px_per_mm) or px_per_mm <= 0.0 or not self._handle_positions:
            return None
        best_handle: HandleName | None = None
        (left, top), (right, bottom) = self._handle_positions["nw"], self._handle_positions["se"]
        short_side_px = min(right - left, bottom - top) * px_per_mm
        best_dist = max(HANDLE_HIT_RADIUS_MIN_PX, min(HANDLE_HIT_RADIUS_PX, short_side_px / 3.0))
        px, py = point_mm
        for handle, (hx, hy) in self._handle_positions.items():
            dist_px = math.hypot((px - hx) * px_per_mm, (py - hy) * px_per_mm)
            if dist_px <= best_dist:
                best_dist = dist_px
                best_handle = handle
        return best_handle

    def handle_position(self, handle: HandleName) -> Point | None:
        return self._handle_positions.get(handle)

    def hit_test_arrow_handle(self, point_mm: tuple[float, float], px_per_mm: float) -> ArrowHandleName | None:
        """矢印端点ハンドルから画面距離内の最寄りハンドル名を返す。"""
        return self._arrow_part.hit_test_handle(point_mm, px_per_mm)

    def hit_test_corner_handle(self, point_mm: Point, px_per_mm: float) -> int | None:
        """角の丸み印から画面距離内の最寄り角番号(0..3)を返す。"""
        return self._corner_part.hit_test_handle(point_mm, px_per_mm)

    def hit_test_curve_point(self, point_mm: Point, px_per_mm: float) -> int | None:
        """曲線の点ハンドルから画面距離内の最寄り点番号を返す。"""
        return self._curve_part.hit_test_point(point_mm, px_per_mm)

    def hit_test_curve_handle(self, point_mm: Point, px_per_mm: float) -> HandleKey | None:
        """方向線の先に当たっていれば (点の番号, "in" か "out")。"""
        return self._curve_part.hit_test_handle(point_mm, px_per_mm)

    def _remove_gfx(self) -> None:
        for gfx in self._gfx_items:
            if gfx.scene() is self._scene:
                self._scene.removeItem(gfx)
        self._gfx_items.clear()

    def _add(self, item: QGraphicsItem, z_value: float) -> None:
        item.setZValue(z_value)
        item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self._scene.addItem(item)
        self._gfx_items.append(item)

    def _add_rect(self, rect: Rect, pen: QPen, brush: QBrush, z_value: float) -> None:
        box = CrispRectItem(QRectF(rect.x, rect.y, rect.w, rect.h))
        box.setPen(pen)
        box.setBrush(brush)
        self._add(box, z_value)

    def _add_line(self, x1: float, y1: float, x2: float, y2: float, pen: QPen, z_value: float) -> None:
        line = CrispLineItem(x1, y1, x2, y2)
        line.setPen(pen)
        self._add(line, z_value)

    def _build_selection_and_handles(self) -> None:
        self._corner_part.handle_positions = ()
        if not self._selected_items or self._page is None:
            self._arrow_part.handle_positions = {}
            self._arrow_part.handle_connected = {}
            self._curve_part.clear_marks()
            return
        if self._direct_mode and self._curve_part.build_points(
            self._px_per_mm, self._add, SELECTION_COLOR, OVERLAY_Z_BASE + 12.0
        ):
            self._arrow_part.handle_positions = {}
            self._arrow_part.handle_connected = {}
            return
        self._curve_part.clear_marks()
        arrow_locked_group = (
            len(self._selected_items) == 1
            and is_item_locked_for_edit(self._page, self._selected_items[0].id, ungrouped=self._direct_mode)
        )
        if not arrow_locked_group and self._arrow_part.build_handles(
            self._selected_items, self._items_by_id, self._px_per_mm, self._add, SELECTION_COLOR, OVERLAY_Z_BASE + 12.0
        ):
            return
        if arrow_locked_group:
            self._arrow_part.handle_positions = {}
            self._arrow_part.handle_connected = {}
        sel_pen = mark_pen(SELECTION_COLOR)
        frame_pen = mark_pen(GUIDE_COLOR, dash=True)
        no_brush = QBrush(Qt.BrushStyle.NoBrush)

        units = {i.group if i.group is not None and not self._direct_mode else i.id for i in self._selected_items}
        many = len(units) > 1
        shapes: list[Item] = []
        points: list[Point] = []
        grouped: dict[Id, list[Item]] = {}
        for item in self._selected_items:
            if item.group is not None and not self._direct_mode:
                grouped.setdefault(item.group, []).append(item)
            elif many and many_selected.follows_shape(item):
                shapes.append(item)
                points += many_selected.points_on(item, self._items_by_id)
            else:
                bounds = item_bounds(item, items_by_id=self._items_by_id, text_sizes=self._text_sizes)
                self._add_rect(bounds, sel_pen, no_brush, OVERLAY_Z_BASE)
                points += many_selected.corners(bounds)
            if isinstance(item, Graph) and self._graph_frames:
                frame = graph_frame(item, self._graph_frames.get(item.id))
                if frame is not None:
                    self._add_rect(frame, frame_pen, no_brush, OVERLAY_Z_BASE + 1.0)

        for members in grouped.values():
            u_bounds = selection_bounds(members, items_by_id=self._items_by_id, text_sizes=self._text_sizes)
            self._add_rect(u_bounds, sel_pen, no_brush, OVERLAY_Z_BASE)
            points += many_selected.corners(u_bounds)
        if many:
            many_selected.build(shapes, points, self._items_by_id, self._px_per_mm, self._add, OVERLAY_Z_BASE + 16.0)

        whole = resizable_group(self._page, self._selected_ids()) if self._page is not None and not self._direct_mode else ()
        group = group_rect(self._page, whole, self._text_sizes) if whole and self._page is not None else None
        if group is not None:
            self._add_handles(group)
        if len(self._selected_items) == 1:
            target = self._selected_items[0]
            if isinstance(target, (Graph, Box, Picture)) and not target.locked and (self._direct_mode or target.group is None):
                self._add_handles(item_bounds(target, items_by_id=self._items_by_id, text_sizes=self._text_sizes))
        self._corner_part.build_handles(
            self._selected_items,
            self._px_per_mm,
            self._add,
            SELECTION_COLOR,
            OVERLAY_Z_BASE + 11.0,
            direct_mode=self._direct_mode,
        )

    def _selected_ids(self) -> tuple[Id, ...]:
        return tuple(i.id for i in self._selected_items)

    def _add_handles(self, rect: Rect) -> None:
        size_mm = SQUARE_PX / self._px_per_mm
        half = size_mm / 2.0
        h_pen = mark_pen(SELECTION_COLOR)
        h_brush = QBrush(QColor("#FFFFFF"))
        for handle, fx, fy in _HANDLE_FRACTIONS:
            hx = rect.x + rect.w * fx
            hy = rect.y + rect.h * fy
            self._handle_positions[handle] = (hx, hy)
            self._add_rect(Rect(hx - half, hy - half, size_mm, size_mm), h_pen, h_brush, OVERLAY_Z_BASE + 10.0)

    def _add_guide_line(self, guide: SnapGuide, pen: QPen, z_value: float) -> None:
        if self._page is None:
            return
        overshoot = 12.0 / self._px_per_mm
        if guide.axis == "x":
            self._add_line(guide.value, -overshoot, guide.value, self._page.height + overshoot, pen, z_value)
        else:
            self._add_line(-overshoot, guide.value, self._page.width + overshoot, guide.value, pen, z_value)

    def _build_basis(self) -> None:
        if self._basis_rect is None:
            return
        pen = mark_pen(BASIS_COLOR, BASIS_LINE_PX)
        self._add_rect(self._basis_rect, pen, QBrush(Qt.BrushStyle.NoBrush), OVERLAY_Z_BASE + 15.0)
        badge = _DimensionBadgeItem("基準", bg_color=BASIS_BADGE_COLOR, anchor="bottom_left")
        badge.setPos(self._basis_rect.left, self._basis_rect.top)
        self._add(badge, OVERLAY_Z_BASE + 16.0)

    def _build_arrange_preview(self) -> None:
        if self._preview_targets:
            t_pen = mark_pen(GUIDE_COLOR, dash=True)
            no_brush = QBrush(Qt.BrushStyle.NoBrush)
            for rect in self._preview_targets:
                self._add_rect(rect, t_pen, no_brush, OVERLAY_Z_BASE + 25.0)
        if self._preview_line is not None and self._page is not None:
            self._add_guide_line(self._preview_line, mark_pen(GUIDE_COLOR), OVERLAY_Z_BASE + 26.0)

    def _build_guides(self) -> None:
        if self._page is None:
            return
        pen = mark_pen(GUIDE_COLOR)
        if self._hover_mark is not None:
            self._add_point_mark(self._hover_mark, pen, GUIDE_COLOR)
        for guide in self._guides:
            if isinstance(guide, PointMark):
                self._add_point_mark(guide, pen)
            elif isinstance(guide, GapMark):
                self._add_gap_mark(guide, pen)
            else:
                self._add_guide_line(guide, pen, OVERLAY_Z_BASE + 30.0)

    def _add_point_mark(self, mark: PointMark, pen: QPen, fill: QColor = QColor("#FFFFFF")) -> None:  # noqa: B008
        """吸い付いた点の丸と、呼び名。これからつかむ点は、大きさを変える印と重なっても見えるように、中を塗る。"""
        size = ROUND_PX / self._px_per_mm
        ring = QGraphicsEllipseItem(mark.x - size / 2, mark.y - size / 2, size, size)
        ring.setPen(pen)
        ring.setBrush(QBrush(fill))
        self._add(ring, OVERLAY_Z_BASE + 42.0)
        if not mark.name:
            return
        badge = _DimensionBadgeItem(mark.name, anchor="bottom_left")
        badge.setPos(mark.x + 8.0 / self._px_per_mm, mark.y - 8.0 / self._px_per_mm)
        self._add(badge, OVERLAY_Z_BASE + 42.0)

    def _add_gap_mark(self, gap: GapMark, pen: QPen) -> None:
        """そろった間隔の線と、長さ。"""
        tick, z = 4.0 / self._px_per_mm, OVERLAY_Z_BASE + 30.0
        for a, b, c, d in ((gap.start, gap.at, gap.end, gap.at), *((v, gap.at - tick, v, gap.at + tick) for v in (gap.start, gap.end))):
            self._add_line(*((a, b, c, d) if gap.axis == "x" else (b, a, d, c)), pen, z)
        badge = _DimensionBadgeItem(f"{gap.end - gap.start:.1f} mm")
        middle = (gap.start + gap.end) / 2
        badge.setPos(*((middle, gap.at) if gap.axis == "x" else (gap.at, middle)))
        self._add(badge, OVERLAY_Z_BASE + 43.0)

    def _add_dim_pair(self, key: str, x1: float, y1: float, x2: float, y2: float, value: float, pen: QPen) -> None:
        label = f"{value:.1f} mm"
        self._dimension_labels[key] = label
        self._add_line(x1, y1, x2, y2, pen, OVERLAY_Z_BASE + 40.0)
        badge = _DimensionBadgeItem(label)
        badge.setPos((x1 + x2) / 2.0, (y1 + y2) / 2.0)
        self._add(badge, OVERLAY_Z_BASE + 41.0)

    def _build_dimensions(self) -> None:
        if self._dimension_mode and self._dimension_rect is not None:
            rect, mode = self._dimension_rect, self._dimension_mode
            pen = mark_pen(GUIDE_COLOR)
            gaps = {g.axis for g in self._guides if isinstance(g, GapMark)}  # 間隔の札と重なる向きは、位置を出さない
            if "x" in mode and "x" not in gaps:
                self._add_dim_pair("x", 0.0, rect.cy, rect.left, rect.cy, rect.x, pen)
            if "y" in mode and "y" not in gaps:
                self._add_dim_pair("y", rect.cx, 0.0, rect.cx, rect.top, rect.y, pen)
            offset = 14.0 / self._px_per_mm
            if "w" in mode:
                self._add_dim_pair("w", rect.left, rect.top - offset, rect.right, rect.top - offset, rect.w, pen)
            if "h" in mode:
                self._add_dim_pair("h", rect.left - offset, rect.top, rect.left - offset, rect.bottom, rect.h, pen)
        if self._corner_radius_mm is not None and self._corner_badge_pos is not None:
            label = f"{self._corner_radius_mm:.1f} mm"
            self._dimension_labels["r"] = label
            badge = _DimensionBadgeItem(label)
            bx, by = self._corner_badge_pos
            badge.setPos(bx, by - 16.0 / self._px_per_mm)
            self._add(badge, OVERLAY_Z_BASE + 41.0)

    def _rebuild(self) -> None:
        self._remove_gfx()
        self._handle_positions = {}
        self._dimension_labels = {}
        self._build_selection_and_handles()
        self._build_basis()
        self._arrow_part.build_connect_targets(self._add, SELECTION_COLOR, OVERLAY_Z_BASE + 18.0)
        if self._marquee_rect is not None:
            self._add_rect(self._marquee_rect, mark_pen(SELECTION_COLOR), QBrush(MARQUEE_FILL_COLOR), OVERLAY_Z_BASE + 20.0)
        self._build_arrange_preview()
        self._curve_part.build_draft(self._px_per_mm, self._add, SELECTION_COLOR, OVERLAY_Z_BASE + 22.0)
        self._build_guides()
        self._build_dimensions()
