"""まとまりの中の 1 つや、曲線の点・矢印の端を 1 つずつ選んで直すダイレクト選択ツール。"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import replace
from typing import TYPE_CHECKING, Literal

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent

from folica.model.align import SnapGuide, compute_point_snap, snap_threshold_mm
from folica.model.document import Curve, Document, Page
from folica.model.edit import replace_item
from folica.model.geometry import (
    MIN_CURVE_SPAN_MM,
    PT_TO_MM,
    curve_has_nonzero_span,
    curve_nearest_point,
    move_curve_point,
)
from folica.ui.canvas.items import hit_test_item
from folica.ui.tools.select import DRAG_THRESHOLD_PX, SelectTool, _find_page

if TYPE_CHECKING:
    from folica.ui.canvas.view import PageCanvasView

_PointMode = Literal["idle", "pending", "dragging"]
_MIN_INSERT_DIST_MM = 0.1


class DirectTool(SelectTool):
    """まとまりを広げずに 1 つずつ選び、曲線の点の移動・追加・削除も行う道具。"""

    status_hint = "まとまりの中の1つを選べる。曲線や矢印は点を1つずつ動かせる"
    _ungrouped = True

    def __init__(self, view: PageCanvasView) -> None:
        super().__init__(view)
        self._pt_mode: _PointMode = "idle"
        self._pt_orig_doc: Document | None = None
        self._pt_orig_page: Page | None = None
        self._pt_preview_doc: Document | None = None
        self._pt_curve: Curve | None = None
        self._pt_index: int | None = None
        self._pt_start_vp = QPointF()
        self._pt_changed = False
        self._inherited_ids: frozenset[str] = frozenset()

    @property
    def is_dragging(self) -> bool:
        return super().is_dragging or self._pt_mode == "dragging"

    def activate(self) -> None:
        """まとまりは広げない。選択の道具で選んでいたまとまりは、次に押した1つに絞れるよう覚えておく。"""
        page = self._view.page
        ids = frozenset(self._view.selected_ids)
        has_group = page is not None and any(item.id in ids and item.group is not None for item in page.items)
        self._inherited_ids = ids if has_group and len(ids) > 1 else frozenset()

    def _narrow_inherited_selection(self, page: Page, pt_mm: tuple[float, float], px_per_mm: float) -> None:
        """選択の道具から持ってきたまとまりの1つを押したら、それだけを選ぶ。"""
        inherited, self._inherited_ids = self._inherited_ids, frozenset()
        if not inherited or frozenset(self._view.selected_ids) != inherited:
            return
        hit = hit_test_item(page, pt_mm, 4.0 / px_per_mm, text_sizes=self._view.measure_page_text_sizes(page))
        if hit is not None and hit.id in inherited:
            self._view.set_selected_ids((hit.id,))

    def _expand_selection(self, page: Page, item_ids: Iterable[str]) -> tuple[str, ...]:
        by_id = {item.id: item for item in page.items}
        return tuple(dict.fromkeys(i for i in item_ids if i in by_id and not by_id[i].hidden))

    def _reset_point_state(self) -> None:
        self._pt_mode = "idle"
        self._pt_orig_doc = None
        self._pt_orig_page = None
        self._pt_preview_doc = None
        self._pt_curve = None
        self._pt_index = None
        self._pt_changed = False

    def _single_editable_curve(self, page: Page) -> Curve | None:
        sel = self._view.selected_ids
        if len(sel) != 1:
            return None
        return next(
            (i for i in page.items if i.id == sel[0] and isinstance(i, Curve) and not i.locked and not i.hidden),
            None,
        )

    def _update_hover_cursor(self, pt_mm: tuple[float, float], px_per_mm: float) -> None:
        if self._view.overlay_layer.hit_test_curve_point(pt_mm, px_per_mm) is not None:
            self._view.viewport().setCursor(Qt.CursorShape.CrossCursor)
            return
        super()._update_hover_cursor(pt_mm, px_per_mm)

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
        px_per_mm = self._view.px_per_mm

        pt_idx = self._view.overlay_layer.hit_test_curve_point(pt_mm, px_per_mm)
        editable_curve = self._single_editable_curve(page) if pt_idx is not None else None
        if pt_idx is not None and editable_curve is not None and 0 <= pt_idx < len(editable_curve.points):
            self._reset_state()
            self._pt_mode = "pending"
            self._pt_orig_doc = doc
            self._pt_orig_page = page
            self._pt_preview_doc = None
            self._pt_curve = editable_curve
            self._pt_index = pt_idx
            self._pt_start_vp = QPointF(vp_pos)
            self._pt_changed = False
            self._view.overlay_layer.set_selected_curve_point(pt_idx)
            self._view.viewport().setCursor(Qt.CursorShape.CrossCursor)
            return True

        self._view.overlay_layer.set_selected_curve_point(None)
        if not event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self._narrow_inherited_selection(page, pt_mm, px_per_mm)
        return super().mouse_press(event)

    def mouse_move(self, event: QMouseEvent) -> bool:
        if self._pt_mode == "idle":
            return super().mouse_move(event)

        vp_pos = event.position()
        if self._pt_mode == "pending":
            if math.hypot(vp_pos.x() - self._pt_start_vp.x(), vp_pos.y() - self._pt_start_vp.y()) < DRAG_THRESHOLD_PX:
                return True
            self._pt_mode = "dragging"

        if (
            self._pt_orig_doc is None
            or self._pt_orig_page is None
            or self._pt_curve is None
            or self._pt_index is None
        ):
            return True

        scene_pt = self._view.scene_pos_from_viewport(vp_pos)
        pt_mm = (scene_pt.x(), scene_pt.y())
        px_per_mm = self._view.px_per_mm
        if event.modifiers() & Qt.KeyboardModifier.AltModifier:
            target_pt = pt_mm
            guides: tuple[SnapGuide, ...] = ()
        else:
            target_pt, guides = compute_point_snap(
                self._pt_orig_page,
                pt_mm,
                snap_threshold_mm(px_per_mm),
                exclude_ids=(self._pt_curve.id,),
                graph_frames=self._view.graph_frames(self._pt_orig_page),
                text_sizes=self._view.measure_page_text_sizes(self._pt_orig_page),
            )

        idx = self._pt_index
        pts = self._pt_curve.points
        new_points = move_curve_point(pts, idx, target_pt, self._pt_curve.closed)
        if not curve_has_nonzero_span(new_points, MIN_CURVE_SPAN_MM):
            # 吸い付きで全部の点が 1 か所に重なるときは、吸い付きを使わない
            new_points = move_curve_point(pts, idx, pt_mm, self._pt_curve.closed)
            guides = ()
            if not curve_has_nonzero_span(new_points, MIN_CURVE_SPAN_MM):
                return True

        updated = replace(self._pt_curve, points=new_points)
        new_doc = replace_item(self._pt_orig_doc, self._pt_orig_page.id, updated)
        new_page = _find_page(new_doc, self._pt_orig_page.id)
        if new_page is None:
            return True
        self._pt_preview_doc = new_doc
        self._pt_changed = new_doc != self._pt_orig_doc
        self._view.render_preview_page(new_page)
        self._view.overlay_layer.set_interaction_feedback(
            guides=guides,
            dimension_mode="",
            dimension_rect=None,
            marquee_rect=None,
        )
        return True

    def mouse_release(self, event: QMouseEvent) -> bool:
        if event.button() == Qt.MouseButton.LeftButton and self._pt_mode != "idle":
            prev_mode = self._pt_mode
            preview_doc = self._pt_preview_doc
            changed = self._pt_changed
            keep_idx = self._pt_index
            self._reset_point_state()
            self._view.overlay_layer.clear_feedback()
            if prev_mode == "dragging" and changed and preview_doc is not None:
                self._view.commit_document(preview_doc)
                self._view.overlay_layer.set_selected_curve_point(keep_idx)
            scene_pt = self._view.scene_pos_from_viewport(event.position())
            self._update_hover_cursor((scene_pt.x(), scene_pt.y()), self._view.px_per_mm)
            return True
        return super().mouse_release(event)

    def mouse_double_click(self, event: QMouseEvent) -> bool:
        if event.button() != Qt.MouseButton.LeftButton:
            return False
        doc, page = self._view.document, self._view.page
        if doc is not None and page is not None and _find_page(doc, page.id) is not None:
            curve = self._single_editable_curve(page)
            if curve is not None:
                scene_pt = self._view.scene_pos_from_viewport(event.position())
                pt_mm = (scene_pt.x(), scene_pt.y())
                px_per_mm = self._view.px_per_mm
                # 既存の点の真上をダブルクリックしたときは、同じ点を重ねて足さない
                if self._view.overlay_layer.hit_test_curve_point(pt_mm, px_per_mm) is not None:
                    return True
                tol = max(4.0 / px_per_mm, curve.stroke.width_pt * PT_TO_MM * 0.5)
                hit = curve_nearest_point(curve.points, curve.closed, pt_mm)
                if hit is not None and hit[3] <= tol:
                    seg_idx, _t, new_pt, _dist = hit
                    n_pts = len(curve.points)
                    p_start = curve.points[seg_idx]
                    p_end = curve.points[(seg_idx + 1) % n_pts]
                    if (
                        math.hypot(new_pt[0] - p_start[0], new_pt[1] - p_start[1]) >= _MIN_INSERT_DIST_MM
                        and math.hypot(new_pt[0] - p_end[0], new_pt[1] - p_end[1]) >= _MIN_INSERT_DIST_MM
                    ):
                        insert_idx = seg_idx + 1
                        new_points = curve.points[:insert_idx] + (new_pt,) + curve.points[insert_idx:]
                        new_doc = replace_item(doc, page.id, replace(curve, points=new_points))
                        self._view.commit_document(new_doc)
                        self._view.overlay_layer.set_selected_curve_point(insert_idx)
                    return True
        return self._view.text_editor.start_at(event.position()) or self._view.try_open_graph_at(event.position())

    def key_press(self, event: QKeyEvent) -> bool:
        key = event.key()
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            if self._pt_mode != "idle":
                self.cancel()
            pt_idx = self._view.overlay_layer.selected_curve_point
            doc, page = self._view.document, self._view.page
            if pt_idx is None or doc is None or page is None or _find_page(doc, page.id) is None:
                return False
            curve = self._single_editable_curve(page)
            if curve is None or not (0 <= pt_idx < len(curve.points)):
                return False
            min_points = 3 if curve.closed else 2
            if len(curve.points) <= min_points:
                return True
            new_points = curve.points[:pt_idx] + curve.points[pt_idx + 1 :]
            if not curve_has_nonzero_span(new_points, MIN_CURVE_SPAN_MM):
                return True
            self._view.overlay_layer.set_selected_curve_point(None)
            new_doc = replace_item(doc, page.id, replace(curve, points=new_points))
            self._view.commit_document(new_doc)
            return True
        if key == Qt.Key.Key_Escape:
            if self.cancel():
                return True
            if self._view.overlay_layer.selected_curve_point is not None:
                self._view.overlay_layer.set_selected_curve_point(None)
                return True
        return False

    def cancel(self) -> bool:
        if self._pt_mode != "idle":
            was_dragging = self._pt_mode == "dragging"
            orig_page = self._pt_orig_page
            self._reset_point_state()
            self._view.overlay_layer.clear_feedback()
            if was_dragging and orig_page is not None:
                self._view.render_preview_page(orig_page)
                self._view.viewport().unsetCursor()
                return True
            return False
        return super().cancel()
