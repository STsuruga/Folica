"""矢印を引いて描く道具と、選んだ矢印の端を引いてつなぎ直す処理。"""

from __future__ import annotations

import math
from dataclasses import replace
from typing import TYPE_CHECKING, Literal

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QMouseEvent

from folica.model.align import SnapMark, compute_arrow_end_snap, compute_point_snap, snap_threshold_mm
from folica.model.document import Arrow, Box, Document, Id, Page, Stroke, new_id
from folica.model.edit import add_item, replace_item
from folica.model.geometry import arrow_endpoints, constrain_angle_45, hit_test_box, item_bounds
from folica.ui.canvas.arrow_overlay import ArrowHandleName
from folica.ui.tools.base import CanvasTool, is_free

if TYPE_CHECKING:
    from folica.ui.canvas.view import PageCanvasView

DRAG_THRESHOLD_PX = 3.0
MIN_ARROW_LENGTH_MM = 0.1
DEFAULT_ARROW_STROKE = Stroke(color="#333333", width_pt=1.2, dash="solid")

_Mode = Literal["idle", "pending", "drawing"]


def _find_page(doc: Document, page_id: Id) -> Page | None:
    return next((page for page in doc.pages if page.id == page_id), None)


def _unused_item_id(doc: Document) -> Id:
    used = {item.id for page in doc.pages for item in page.items}
    while (candidate := new_id()) in used:
        pass
    return candidate


def _box_center(box: Box) -> tuple[float, float]:
    return (box.x + box.w / 2.0, box.y + box.h / 2.0)


def _visible_length(page: Page, other_box_id: Id | None, origin: tuple[float, float], end: tuple[float, float]) -> float:
    """もう片方がつながった相手の縁から、end までの見える長さ(mm)。"""
    probe = Arrow(id="", name="", x1=origin[0], y1=origin[1], x2=end[0], y2=end[1], from_id=other_box_id)
    return math.dist(*arrow_endpoints(probe, {item.id: item for item in page.items}))


def _resolve_end(
    view: PageCanvasView,
    page: Page,
    origin_mm: tuple[float, float],
    raw_pt_mm: tuple[float, float],
    px_per_mm: float,
    modifiers: Qt.KeyboardModifier,
    *,
    other_box_id: Id | None,
    exclude_snap_ids: tuple[Id, ...] = (),
) -> tuple[tuple[float, float], Box | None, tuple[SnapMark, ...]] | None:
    """矢印の移動先の座標・接続先 Box・吸い付き補助線を決める。長さが無くなるなら None。"""
    constrain_45 = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
    candidate = constrain_angle_45(origin_mm, raw_pt_mm) if constrain_45 else raw_pt_mm
    target_box = hit_test_box(page, candidate, exclude_id=other_box_id)
    if target_box is not None:
        return _box_center(target_box), target_box, ()
    free_end = (candidate, None, ()) if _visible_length(page, other_box_id, origin_mm, candidate) >= MIN_ARROW_LENGTH_MM else None
    if is_free(modifiers):
        return free_end
    snapped, guides = compute_arrow_end_snap(
        page,
        origin_mm,
        raw_pt_mm,
        snap_threshold_mm(px_per_mm),
        constrain_45=constrain_45,
        exclude_ids=exclude_snap_ids,
        graph_frames=view.graph_frames(page),
        text_sizes=view.measure_page_text_sizes(page),
        kinds=view.snap_kinds,
    )
    # 吸い付いた先がもう片方の端と重なると、見えない矢印ができてしまう
    if _visible_length(page, other_box_id, origin_mm, snapped) < max(MIN_ARROW_LENGTH_MM, DRAG_THRESHOLD_PX / px_per_mm):
        return free_end
    return snapped, None, guides


def _freeze_arrow(arrow: Arrow, page: Page) -> Arrow:
    by_id = {item.id: item for item in page.items}
    (x1, y1), (x2, y2) = arrow_endpoints(arrow, by_id)
    return replace(arrow, x1=x1, y1=y1, x2=x2, y2=y2)


class ArrowTool(CanvasTool):
    """引いて矢印を描く道具。Shift で 45 度ごと。四角・丸の上で離すとつながる。"""

    status_hint = "Shift で 45° ごと / 図形の上で離すと接続"
    cursor = Qt.CursorShape.CrossCursor

    def __init__(self, view: PageCanvasView) -> None:
        super().__init__(view)
        self._mode: _Mode = "idle"
        self._orig_doc: Document | None = None
        self._orig_page: Page | None = None
        self._preview_doc: Document | None = None
        self._new_id: Id | None = None
        self._from_box: Box | None = None
        self._start_vp = QPointF()
        self._start_mm = (0.0, 0.0)

    def _reset_state(self) -> None:
        self._mode = "idle"
        self._orig_doc = None
        self._orig_page = None
        self._preview_doc = None
        self._new_id = None
        self._from_box = None

    def _update_hover_target(self, pt_mm: tuple[float, float]) -> None:
        page = self._view.page
        box = hit_test_box(page, pt_mm) if page is not None else None
        self._view.overlay_layer.set_connect_targets((box,) if box is not None else ())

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
        start_box = hit_test_box(page, pt_mm)
        if start_box is not None:
            start_mm = _box_center(start_box)
        elif is_free(event.modifiers()):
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
        self._from_box = start_box
        self._start_vp = QPointF(vp_pos)
        self._start_mm = start_mm
        self._view.overlay_layer.set_connect_targets((start_box,) if start_box is not None else ())
        return True

    def mouse_move(self, event: QMouseEvent) -> bool:
        vp_pos = event.position()
        scene_pt = self._view.scene_pos_from_viewport(vp_pos)
        pt_mm = (scene_pt.x(), scene_pt.y())

        if self._mode == "idle":
            self._update_hover_target(pt_mm)
            return False

        if self._mode == "pending":
            if math.hypot(vp_pos.x() - self._start_vp.x(), vp_pos.y() - self._start_vp.y()) < DRAG_THRESHOLD_PX:
                return True
            self._mode = "drawing"

        if self._orig_doc is None or self._orig_page is None or self._new_id is None:
            return True
        from_id = self._from_box.id if self._from_box is not None else None
        resolved = _resolve_end(
            self._view,
            self._orig_page,
            self._start_mm,
            pt_mm,
            self._view.px_per_mm,
            event.modifiers(),
            other_box_id=from_id,
        )
        if resolved is None:
            return True
        end_mm, end_box, guides = resolved
        raw_arrow = Arrow(
            id=self._new_id,
            name="矢印",
            x1=self._start_mm[0],
            y1=self._start_mm[1],
            x2=end_mm[0],
            y2=end_mm[1],
            from_id=from_id,
            to_id=end_box.id if end_box is not None else None,
            stroke=DEFAULT_ARROW_STROKE,
            head_start=False,
            head_end=True,
        )
        arrow = _freeze_arrow(raw_arrow, self._orig_page)
        new_doc = add_item(self._orig_doc, self._orig_page.id, arrow)
        new_page = _find_page(new_doc, self._orig_page.id)
        if new_page is None:
            return True
        self._preview_doc = new_doc
        self._view.render_preview_page(new_page)
        by_id = {item.id: item for item in new_page.items}
        targets = tuple(box for box in (self._from_box, end_box) if box is not None)
        self._view.overlay_layer.set_interaction_feedback(
            guides=guides,
            dimension_mode="wh",
            dimension_rect=item_bounds(arrow, items_by_id=by_id),
            marquee_rect=None,
            connect_targets=targets,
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
        else:
            scene_pt = self._view.scene_pos_from_viewport(event.position())
            self._update_hover_target((scene_pt.x(), scene_pt.y()))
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


class ArrowEndpointSession:
    """選択・ダイレクト道具で、1 つだけ選んだ矢印の端点丸ハンドルを引いて動かす担当。"""

    def __init__(self, view: PageCanvasView) -> None:
        self._view = view
        self._mode: _Mode = "idle"
        self._orig_doc: Document | None = None
        self._orig_page: Page | None = None
        self._preview_doc: Document | None = None
        self._arrow: Arrow | None = None
        self._handle: ArrowHandleName | None = None
        self._start_vp = QPointF()
        self._changed = False

    @property
    def is_active(self) -> bool:
        return self._mode != "idle"

    @property
    def is_dragging(self) -> bool:
        return self._mode == "drawing"

    def _reset(self) -> None:
        self._mode = "idle"
        self._orig_doc = None
        self._orig_page = None
        self._preview_doc = None
        self._arrow = None
        self._handle = None
        self._changed = False

    def begin(
        self,
        doc: Document,
        page: Page,
        arrow: Arrow,
        handle: ArrowHandleName,
        vp_pos: QPointF,
    ) -> None:
        self._mode = "pending"
        self._orig_doc = doc
        self._orig_page = page
        self._preview_doc = None
        self._arrow = arrow
        self._handle = handle
        self._start_vp = QPointF(vp_pos)
        self._changed = False
        self._view.viewport().setCursor(Qt.CursorShape.CrossCursor)

    def move(self, vp_pos: QPointF, pt_mm: tuple[float, float], px_per_mm: float, modifiers: Qt.KeyboardModifier) -> None:
        if self._mode == "pending":
            if math.hypot(vp_pos.x() - self._start_vp.x(), vp_pos.y() - self._start_vp.y()) < DRAG_THRESHOLD_PX:
                return
            self._mode = "drawing"

        if self._orig_doc is None or self._orig_page is None or self._arrow is None or self._handle is None:
            return
        by_id = {item.id: item for item in self._orig_page.items}
        is_start = self._handle == "start"
        other_id = self._arrow.to_id if is_start else self._arrow.from_id
        other_item = by_id.get(other_id) if other_id is not None else None
        if other_item is not None:
            other_bounds = item_bounds(other_item, items_by_id=by_id)
            origin_mm = (other_bounds.cx, other_bounds.cy)
        else:
            origin_mm = (self._arrow.x2, self._arrow.y2) if is_start else (self._arrow.x1, self._arrow.y1)

        resolved = _resolve_end(
            self._view,
            self._orig_page,
            origin_mm,
            pt_mm,
            px_per_mm,
            modifiers,
            other_box_id=other_id,
            exclude_snap_ids=(self._arrow.id,),
        )
        if resolved is None:
            return
        new_pt, target_box, guides = resolved
        ref_id = target_box.id if target_box is not None else None
        prev_ref_id = self._arrow.from_id if is_start else self._arrow.to_id
        if ref_id is not None and ref_id == prev_ref_id:
            updated = self._arrow
        else:
            if is_start:
                raw = replace(self._arrow, x1=new_pt[0], y1=new_pt[1], from_id=ref_id)
            else:
                raw = replace(self._arrow, x2=new_pt[0], y2=new_pt[1], to_id=ref_id)
            updated = _freeze_arrow(raw, self._orig_page)
        new_doc = replace_item(self._orig_doc, self._orig_page.id, updated)
        new_page = _find_page(new_doc, self._orig_page.id)
        if new_page is None:
            return
        self._preview_doc = new_doc
        self._changed = new_doc != self._orig_doc
        self._view.render_preview_page(new_page)
        new_by_id = {item.id: item for item in new_page.items}
        self._view.overlay_layer.set_interaction_feedback(
            guides=guides,
            dimension_mode="wh",
            dimension_rect=item_bounds(updated, items_by_id=new_by_id),
            marquee_rect=None,
            connect_targets=(target_box,) if target_box is not None else (),
        )

    def release(self) -> None:
        was_dragging = self._mode == "drawing"
        preview_doc = self._preview_doc
        changed = self._changed
        self._reset()
        self._view.overlay_layer.clear_feedback()
        if was_dragging and changed and preview_doc is not None:
            self._view.commit_document(preview_doc)

    def cancel(self) -> bool:
        was_dragging = self._mode == "drawing"
        orig_page = self._orig_page
        self._reset()
        self._view.overlay_layer.clear_feedback()
        if was_dragging and orig_page is not None:
            self._view.render_preview_page(orig_page)
            self._view.viewport().unsetCursor()
            return True
        return False
