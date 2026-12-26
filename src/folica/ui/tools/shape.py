"""四角・丸を引いて描く道具。"""

from __future__ import annotations

import math
from dataclasses import replace
from typing import TYPE_CHECKING, Literal

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QMouseEvent

from folica.model.align import SnapGuide, SnapMark, compute_box_draw_snap, compute_point_snap, snap_threshold_mm
from folica.model.document import Box, BoxKind, Document, Id, Page, Stroke, new_id
from folica.model.edit import add_item
from folica.model.geometry import MIN_ITEM_SIZE_MM, Rect, drag_box_rect
from folica.model.outline import regular_size
from folica.ui.tools.base import CanvasTool, is_free

if TYPE_CHECKING:
    from folica.ui.canvas.view import PageCanvasView

DRAG_THRESHOLD_PX = 3.0
DEFAULT_BOX_FILL = "#E6EEF0"
DEFAULT_BOX_STROKE = Stroke(color="#0F4C5C", width_pt=1.0, dash="solid")
DEFAULT_RECT_RADIUS_MM = 1.5

_Mode = Literal["idle", "pending", "drawing"]


def _find_page(doc: Document, page_id: Id) -> Page | None:
    return next((page for page in doc.pages if page.id == page_id), None)


def _unused_item_id(doc: Document) -> Id:
    used = {item.id for page in doc.pages for item in page.items}
    while (candidate := new_id()) in used:
        pass
    return candidate


class _BoxDrawTool(CanvasTool):
    """四角と丸の描画で共通のドラッグ・吸い付き・寸法表示・確定処理。"""

    cursor = Qt.CursorShape.CrossCursor
    kind: BoxKind = "rect"
    item_name: str = "四角"
    default_radius: float = 0.0
    shift_is_square = True

    def _sides(self) -> int:
        return Box.sides

    def _regular(self, rect: Rect) -> Rect:
        """Shift のとき、正しい形にした大きさ。描き始めた所は動かさない。"""
        return rect

    def __init__(self, view: PageCanvasView) -> None:
        super().__init__(view)
        self._mode: _Mode = "idle"
        self._orig_doc: Document | None = None
        self._orig_page: Page | None = None
        self._preview_doc: Document | None = None
        self._new_id: Id | None = None
        self._start_vp = QPointF()
        self._start_mm = (0.0, 0.0)

    def _reset_state(self) -> None:
        self._mode = "idle"
        self._orig_doc = None
        self._orig_page = None
        self._preview_doc = None
        self._new_id = None

    def mouse_press(self, event: QMouseEvent) -> bool:
        if event.button() != Qt.MouseButton.LeftButton:
            return False
        self._view.notify_before_selection_change()
        doc, page = self._view.document, self._view.page
        if doc is None or page is None or _find_page(doc, page.id) is None:
            return False

        vp_pos = event.position()
        scene_pt = self._view.scene_pos_from_viewport(vp_pos)
        pt_mm = (scene_pt.x(), scene_pt.y())
        if is_free(event.modifiers()):
            start_mm = pt_mm
        else:
            start_mm, _ = compute_point_snap(
                page,
                pt_mm,
                snap_threshold_mm(self._view.px_per_mm),
                graph_frames=self._view.graph_frames(page),
                text_sizes=self._view.measure_page_text_sizes(page),
                kinds=self._view.snap_kinds,
            )

        self._mode = "pending"
        self._orig_doc = doc
        self._orig_page = page
        self._preview_doc = None
        self._new_id = _unused_item_id(doc)
        self._start_vp = QPointF(vp_pos)
        self._start_mm = start_mm
        return True

    def mouse_move(self, event: QMouseEvent) -> bool:
        if self._mode == "idle":
            return False
        vp_pos = event.position()
        if self._mode == "pending":
            if math.hypot(vp_pos.x() - self._start_vp.x(), vp_pos.y() - self._start_vp.y()) < DRAG_THRESHOLD_PX:
                return True
            self._mode = "drawing"

        if self._orig_doc is None or self._orig_page is None or self._new_id is None:
            return True
        scene_pt = self._view.scene_pos_from_viewport(vp_pos)
        pt_mm = (scene_pt.x(), scene_pt.y())
        mods = event.modifiers()
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        square = shift and self.shift_is_square
        if is_free(mods):
            rect = drag_box_rect(self._start_mm, pt_mm, square=square, min_size=MIN_ITEM_SIZE_MM)
            guides: tuple[SnapMark, ...] = ()
        else:
            rect, guides = compute_box_draw_snap(
                self._orig_page,
                self._start_mm,
                pt_mm,
                snap_threshold_mm(self._view.px_per_mm),
                square=square,
                min_size=MIN_ITEM_SIZE_MM,
                graph_frames=self._view.graph_frames(self._orig_page),
                text_sizes=self._view.measure_page_text_sizes(self._orig_page),
                kinds=self._view.snap_kinds,
            )

        if shift and not square:
            even = self._regular(rect)
            # 伸ばした方の端は、もう吸い付いた所に無い
            guides = tuple(
                g for g in guides if isinstance(g, SnapGuide)
                and (even.w if g.axis == "x" else even.h) == (rect.w if g.axis == "x" else rect.h))
            rect = even

        box = Box(
            id=self._new_id,
            name=self.item_name,
            kind=self.kind,
            x=rect.x,
            y=rect.y,
            w=rect.w,
            h=rect.h,
            radius=self.default_radius,
            fill=DEFAULT_BOX_FILL,
            stroke=DEFAULT_BOX_STROKE,
            sides=self._sides(),
        )
        new_doc = add_item(self._orig_doc, self._orig_page.id, box)
        new_page = _find_page(new_doc, self._orig_page.id)
        if new_page is None:
            return True
        self._preview_doc = new_doc
        self._view.render_preview_page(new_page)
        self._view.overlay_layer.set_interaction_feedback(
            guides=guides,
            dimension_mode="wh",
            dimension_rect=rect,
            marquee_rect=None,
        )
        return True

    def mouse_release(self, event: QMouseEvent) -> bool:
        if event.button() != Qt.MouseButton.LeftButton or self._mode == "idle":
            return False
        prev_mode = self._mode
        preview_doc = self._preview_doc
        new_id = self._new_id
        self._reset_state()
        self._view.overlay_layer.clear_feedback()
        if prev_mode == "drawing" and preview_doc is not None and new_id is not None:
            self._view.commit_document(preview_doc)
            self._view.set_selected_ids((new_id,))
            self._view.tool_finished.emit()
        return True

    def cancel(self) -> bool:
        was_drawing = self._mode == "drawing"
        orig_page = self._orig_page
        self._reset_state()
        self._view.overlay_layer.clear_feedback()
        if was_drawing and orig_page is not None:
            self._view.render_preview_page(orig_page)
            return True
        return False


class RectTool(_BoxDrawTool):
    """引いて角丸四角を描く道具。Shift で正方形。"""

    kind: BoxKind = "rect"
    item_name = "四角"
    default_radius = DEFAULT_RECT_RADIUS_MM
    status_hint = "Shift で正方形 / Alt で吸着オフ"


class EllipseTool(_BoxDrawTool):
    """引いて丸を描く道具。Shift で正円。"""

    kind: BoxKind = "ellipse"
    item_name = "丸"
    default_radius = 0.0
    status_hint = "Shift で正円 / Alt で吸着オフ"


class PolygonTool(_BoxDrawTool):
    """引いて多角形を描く道具。Shift で正多角形。角の数は、最後に使った数で始まる。"""

    kind: BoxKind = "polygon"
    item_name = "多角形"
    shift_is_square = False
    status_hint = "Shift で正多角形 / Alt で吸着オフ"

    def _sides(self) -> int:
        return self._view.next_sides

    def _regular(self, rect: Rect) -> Rect:
        w, h = regular_size(self._sides(), rect.w, rect.h)
        if abs(w - rect.w) < 1e-9:
            w = rect.w
        if abs(h - rect.h) < 1e-9:
            h = rect.h
        start_x, start_y = self._start_mm
        left = rect.x if rect.x >= start_x - 1e-9 else rect.right - w
        top = rect.y if rect.y >= start_y - 1e-9 else rect.bottom - h
        return replace(rect, x=left, y=top, w=w, h=h)
