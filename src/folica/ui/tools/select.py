"""選択・移動・リサイズ・囲み選択を行う選択ツール。"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import replace
from typing import TYPE_CHECKING, Literal

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QMouseEvent

from folica.model.align import SnapMark, compute_move_snap, compute_resize_snap, grab_point, snap_threshold_mm
from folica.model.arrange import promote_unit_to_front
from folica.model.document import Arrow, Box, Document, Graph, Page, Picture
from folica.model.edit import move_items, replace_item, replace_page
from folica.model.geometry import (
    MIN_ITEM_SIZE_MM,
    HandleName,
    Rect,
    expand_group_selection,
    item_bounds,
    resize_item,
    resize_rect,
    selection_bounds,
)
from folica.model.layers import expand_move_ids, is_item_locked_for_edit
from folica.model.scale import group_rect, resizable_group, resize_group
from folica.model.snap_points import PointMark
from folica.ui.canvas.corner_overlay import apply_corner_drag, corner_toward
from folica.ui.canvas.items import hit_test_item
from folica.ui.tools.arrow import ArrowEndpointSession
from folica.ui.tools.base import CanvasTool, is_free

if TYPE_CHECKING:
    from folica.ui.canvas.view import PageCanvasView

DRAG_THRESHOLD_PX = 3.0
_GROUP_ID = "group-frame"

_Mode = Literal[
    "idle",
    "pending_move",
    "moving",
    "pending_resize",
    "resizing",
    "pending_corner",
    "corner",
    "pending_marquee",
    "marquee",
]

_HANDLE_CURSORS: dict[HandleName, Qt.CursorShape] = {
    "nw": Qt.CursorShape.SizeFDiagCursor,
    "se": Qt.CursorShape.SizeFDiagCursor,
    "ne": Qt.CursorShape.SizeBDiagCursor,
    "sw": Qt.CursorShape.SizeBDiagCursor,
    "n": Qt.CursorShape.SizeVerCursor,
    "s": Qt.CursorShape.SizeVerCursor,
    "e": Qt.CursorShape.SizeHorCursor,
    "w": Qt.CursorShape.SizeHorCursor,
}


def _find_page(doc: Document, page_id: str) -> Page | None:
    for page in doc.pages:
        if page.id == page_id:
            return page
    return None


def _merge_unique(first: tuple[str, ...], second: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(dict.fromkeys((*first, *second)))


class SelectTool(CanvasTool):
    """要素の選択・移動・8点ハンドルによる大きさ変更・囲み選択を担当する道具。"""

    status_hint = "クリックで選択 / Shift で追加 / ドラッグで範囲選択 / Ctrl を押しながら角を引くと移動"
    _ungrouped = False

    def activate(self) -> None:
        if not self._ungrouped and self._view.page is not None and self._view.selected_ids:
            expanded = expand_group_selection(self._view.page, self._view.selected_ids)
            if expanded != self._view.selected_ids:
                self._view.set_selected_ids(expanded)

    def _expand_selection(self, page: Page, item_ids: Iterable[str]) -> tuple[str, ...]:
        return expand_group_selection(page, item_ids)

    def __init__(self, view: PageCanvasView) -> None:
        super().__init__(view)
        self._mode: _Mode = "idle"
        self._orig_doc: Document | None = None
        self._orig_page: Page | None = None
        self._preview_doc: Document | None = None
        self._start_vp = QPointF()
        self._start_mm = (0.0, 0.0)
        self._moving_ids: tuple[str, ...] = ()
        self._resize_item: Graph | Box | Picture | None = None  # まとまりのときは、同じ範囲の四角で代える
        self._resize_ids: tuple[str, ...] = ()
        self._resize_handle: HandleName | None = None
        self._resize_orig_rect: Rect | None = None
        self._corner_box: Box | None = None
        self._corner_index: int | None = None
        self._corner_before_selected: int | None = None
        self._corner_single = False  # 選んだ印を引いている。その角だけを変える
        self._marquee_base_ids: tuple[str, ...] = ()
        self._marquee_shift = False
        self._selection_before: tuple[str, ...] = ()
        self._clicked_selected_id: str | None = None
        self._changed = False
        self._grabbed: PointMark | None = None  # 押した所にあった、動かすものの点
        self._arrow_drag = ArrowEndpointSession(view)
        self._last_tool_name = view.active_tool_name
        if not self._ungrouped:
            view.active_tool_changed.connect(self._on_active_tool_changed)

    def _on_active_tool_changed(self, name: str) -> None:
        if name != self._last_tool_name:
            self._last_tool_name = name
            self._view.overlay_layer.set_selected_corner(None)

    @property
    def is_dragging(self) -> bool:
        return self._mode in ("moving", "resizing", "corner", "marquee") or self._arrow_drag.is_dragging

    def _reset_state(self) -> None:
        self._mode = "idle"
        self._orig_doc = None
        self._orig_page = None
        self._preview_doc = None
        self._moving_ids = ()
        self._resize_item = None
        self._resize_ids = ()
        self._resize_handle = None
        self._resize_orig_rect = None
        self._corner_box = None
        self._corner_index = None
        self._corner_before_selected = None
        self._marquee_base_ids = ()
        self._marquee_shift = False
        self._clicked_selected_id = None
        self._changed = False

    def _mark_to_grab(self, pt_mm: tuple[float, float], px_per_mm: float) -> PointMark | None:
        """Ctrl で、大きさや形を変える代わりにつかむ点。選んだものの印の上でなければ None。"""
        overlay, page = self._view.overlay_layer, self._view.page
        if page is None:
            return None
        handle, end = overlay.hit_test_handle(pt_mm, px_per_mm), overlay.hit_test_arrow_handle(pt_mm, px_per_mm)
        at = overlay.handle_position(handle) if handle is not None else pt_mm if end is not None else None
        if at is None:
            return None
        found = grab_point(
            page, self._view.selected_ids, at, snap_threshold_mm(px_per_mm),
            graph_frames=self._view.graph_frames(page), text_sizes=self._view.measure_page_text_sizes(page))
        if handle is None or (found is not None and math.dist((found.x, found.y), at) < 0.01):
            return found
        # 楕円やまとまりの枠の角には、形の点が無い。引いた印の所を合わせる
        return PointMark(*at, "角" if len(handle) == 2 else "中点")

    def _under_mouse(
        self, pt_mm: tuple[float, float], px_per_mm: float, modifiers: Qt.KeyboardModifier,
    ) -> tuple[Qt.CursorShape | None, PointMark | None]:
        """今の所を引くと起きることを表すカーソルと、つかむ点。

        点をつかむときは、十字の矢印では点が隠れて見えないので、先の細い矢印にする。
        """
        overlay, page = self._view.overlay_layer, self._view.page
        if modifiers & Qt.KeyboardModifier.ControlModifier:
            mark = self._mark_to_grab(pt_mm, px_per_mm)
            if mark is not None:
                return Qt.CursorShape.ArrowCursor, mark
        handle = overlay.hit_test_handle(pt_mm, px_per_mm)
        if handle is not None:
            return _HANDLE_CURSORS[handle], None
        if overlay.hit_test_corner_handle(pt_mm, px_per_mm) is not None:
            return Qt.CursorShape.PointingHandCursor, None
        if overlay.hit_test_arrow_handle(pt_mm, px_per_mm) is not None:
            return Qt.CursorShape.CrossCursor, None
        if page is None:
            return None, None
        text_sizes = self._view.measure_page_text_sizes(page)
        hit = hit_test_item(page, pt_mm, 4.0 / px_per_mm, text_sizes=text_sizes)
        if hit is None:
            return None, None
        kinds = self._view.snap_kinds
        if (kinds.points or kinds.paths) and not is_free(modifiers):
            ids = self._view.selected_ids
            ids = ids if hit.id in ids else self._expand_selection(page, (hit.id,))
            mark = grab_point(
                page, expand_move_ids(page, ids, ungrouped=self._ungrouped), pt_mm, snap_threshold_mm(px_per_mm),
                graph_frames=self._view.graph_frames(page), text_sizes=text_sizes)
            if mark is not None:
                return Qt.CursorShape.ArrowCursor, replace(mark, name="")
        return Qt.CursorShape.SizeAllCursor, None

    def _update_hover_cursor(
        self, pt_mm: tuple[float, float], px_per_mm: float, modifiers: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier,
    ) -> None:
        cursor, mark = self._under_mouse(pt_mm, px_per_mm, modifiers)
        self._view.overlay_layer.show_hover_mark(mark)
        if cursor is None:
            self._view.viewport().unsetCursor()
        else:
            self._view.viewport().setCursor(cursor)

    def hover(self, point_mm: tuple[float, float], modifiers: Qt.KeyboardModifier) -> None:
        if self._mode == "idle" and not self._arrow_drag.is_active:
            self._update_hover_cursor(point_mm, self._view.px_per_mm, modifiers)

    def _single_resizable_item(self, page: Page) -> Graph | Box | Picture | None:
        sel = self._view.selected_ids
        if len(sel) != 1:
            return None
        for item in page.items:
            if (
                item.id == sel[0]
                and isinstance(item, (Graph, Box, Picture))
                and not item.locked
                and not item.hidden
                and (self._ungrouped or item.group is None)
            ):
                return item
        return None

    def _single_corner_box(self, page: Page) -> Box | None:
        item = self._single_resizable_item(page)
        return item if isinstance(item, Box) and item.kind == "rect" else None

    def _whole_group(self, page: Page) -> Box | None:
        """1つのまとまりの全部を選んでいるときの、まとまりの範囲。"""
        ids = () if self._ungrouped else resizable_group(page, self._view.selected_ids)
        rect = group_rect(page, ids, self._view.measure_page_text_sizes(page)) if ids else None
        return None if rect is None else Box(_GROUP_ID, "まとまり", "rect", rect.x, rect.y, rect.w, rect.h, keep_ratio=True)

    def _single_editable_arrow(self, page: Page) -> Arrow | None:
        sel = self._view.selected_ids
        if len(sel) != 1:
            return None
        return next(
            (
                i for i in page.items
                if i.id == sel[0]
                and isinstance(i, Arrow)
                and not i.hidden
                and not is_item_locked_for_edit(page, i.id, ungrouped=self._ungrouped)
            ),
            None,
        )

    def mouse_press(self, event: QMouseEvent) -> bool:
        if event.button() != Qt.MouseButton.LeftButton:
            return False
        self._view.notify_before_selection_change()
        doc = self._view.document
        page = self._view.page
        if doc is None or page is None:
            return False
        # ページIDが Document と一致しない場合(set_page 単独呼び出し等)は安全にスキップする。
        if _find_page(doc, page.id) is None:
            return False

        vp_pos = event.position()
        scene_pt = self._view.scene_pos_from_viewport(vp_pos)
        pt_mm = (scene_pt.x(), scene_pt.y())
        px_per_mm = self._view.px_per_mm
        shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)

        self._orig_doc = doc
        self._orig_page = page
        self._preview_doc = None
        self._start_vp = QPointF(vp_pos)
        self._start_mm = pt_mm
        self._changed = False

        ctrl = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        grabbed = self._mark_to_grab(pt_mm, px_per_mm) if ctrl else None
        movable = expand_move_ids(page, self._view.selected_ids, ungrouped=self._ungrouped) if grabbed is not None else ()
        if movable:
            self._moving_ids, self._grabbed = movable, grabbed
            self._mode = "pending_move"
            self._view.viewport().setCursor(Qt.CursorShape.ArrowCursor)
            return True

        handle = self._view.overlay_layer.hit_test_handle(pt_mm, px_per_mm)
        resizable = (self._single_resizable_item(page) or self._whole_group(page)) if handle is not None else None
        if handle is not None and resizable is not None:
            self._mode = "pending_resize"
            self._resize_item = resizable
            self._resize_handle = handle
            self._resize_orig_rect = item_bounds(resizable)
            self._resize_ids = self._view.selected_ids if resizable.id == _GROUP_ID else ()
            self._view.viewport().setCursor(_HANDLE_CURSORS[handle])
            return True

        corner_idx = self._view.overlay_layer.hit_test_corner_handle(pt_mm, px_per_mm)
        corner_box = self._single_corner_box(page) if corner_idx is not None else None
        if corner_idx is not None and corner_box is not None:
            self._mode = "pending_corner"
            self._corner_box = corner_box
            self._corner_index = corner_idx
            self._corner_before_selected = self._view.overlay_layer.selected_corner
            self._corner_single = self._corner_before_selected == corner_idx
            self._view.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
            return True

        arrow_handle = self._view.overlay_layer.hit_test_arrow_handle(pt_mm, px_per_mm)
        editable_arrow = self._single_editable_arrow(page) if arrow_handle is not None else None
        if arrow_handle is not None and editable_arrow is not None:
            self._reset_state()
            self._arrow_drag.begin(doc, page, editable_arrow, arrow_handle, vp_pos)
            return True

        text_sizes = self._view.measure_page_text_sizes(page)
        hit = hit_test_item(page, pt_mm, 4.0 / px_per_mm, text_sizes=text_sizes)
        if hit is not None:
            expanded = self._expand_selection(page, (hit.id,))
            current = self._view.selected_ids
            if shift:
                if hit.id in current:
                    drop = set(expanded)
                    self._view.set_selected_ids(tuple(i for i in current if i not in drop))
                else:
                    self._view.set_selected_ids(_merge_unique(current, expanded))
                self._reset_state()
                return True
            if hit.id not in current:
                self._clicked_selected_id = None
                self._view.set_selected_ids(expanded)
                current = self._view.selected_ids
            else:
                self._clicked_selected_id = hit.id
            movable = expand_move_ids(page, current, ungrouped=self._ungrouped)
            if movable or self._clicked_selected_id is not None:
                self._moving_ids = movable
                self._mode = "pending_move"
                self._grabbed = grab_point(
                    page, movable, pt_mm, snap_threshold_mm(px_per_mm),
                    graph_frames=self._view.graph_frames(page), text_sizes=text_sizes)
            else:
                self._reset_state()
            return True

        self._marquee_shift = shift
        self._selection_before = self._view.selected_ids
        if shift:
            self._marquee_base_ids = self._view.selected_ids
        else:
            self._view.clear_selection()
            self._marquee_base_ids = ()
        self._mode = "pending_marquee"
        return True

    def mouse_double_click(self, event: QMouseEvent) -> bool:
        if event.button() != Qt.MouseButton.LeftButton:
            return False
        scene_pt = self._view.scene_pos_from_viewport(event.position())
        pt_mm = (scene_pt.x(), scene_pt.y())
        px_per_mm = self._view.px_per_mm
        if (
            self._view.overlay_layer.hit_test_handle(pt_mm, px_per_mm) is not None
            or self._view.overlay_layer.hit_test_corner_handle(pt_mm, px_per_mm) is not None
        ):
            return False
        return self._view.text_editor.start_at(event.position()) or self._view.try_open_graph_at(event.position())

    def mouse_move(self, event: QMouseEvent) -> bool:
        vp_pos = event.position()
        scene_pt = self._view.scene_pos_from_viewport(vp_pos)
        pt_mm = (scene_pt.x(), scene_pt.y())
        px_per_mm = self._view.px_per_mm

        if self._arrow_drag.is_active:
            self._arrow_drag.move(vp_pos, pt_mm, px_per_mm, event.modifiers())
            return True

        if self._mode == "idle":
            self._update_hover_cursor(pt_mm, px_per_mm, event.modifiers())
            return False

        if self._mode in ("pending_move", "pending_resize", "pending_corner", "pending_marquee"):
            if math.hypot(vp_pos.x() - self._start_vp.x(), vp_pos.y() - self._start_vp.y()) < DRAG_THRESHOLD_PX:
                return True
            if self._mode == "pending_move":
                if not self._moving_ids:
                    self._clicked_selected_id = None
                    return True
                self._mode = "moving"
                self._view.viewport().setCursor(
                    Qt.CursorShape.SizeAllCursor if self._grabbed is None else Qt.CursorShape.ArrowCursor)
            elif self._mode == "pending_resize":
                self._mode = "resizing"
            elif self._mode == "pending_corner":
                self._mode = "corner"
                if self._corner_index is not None and not self._corner_single:
                    self._corner_index = corner_toward(
                        self._view.overlay_layer.corner_handle_positions, self._corner_index,
                        pt_mm[0] - self._start_mm[0], pt_mm[1] - self._start_mm[1], 1.0 / px_per_mm)
                    self._view.overlay_layer.set_selected_corner(None)
            else:
                self._mode = "marquee"

        if self._mode == "moving":
            self._update_move(pt_mm, px_per_mm, event.modifiers())
            return True
        if self._mode == "resizing":
            self._update_resize(pt_mm, px_per_mm, event.modifiers())
            return True
        if self._mode == "corner":
            self._update_corner(pt_mm)
            return True
        if self._mode == "marquee":
            self._update_marquee(pt_mm)
            return True
        return False

    def _update_move(self, pt_mm: tuple[float, float], px_per_mm: float, modifiers: Qt.KeyboardModifier) -> None:
        if self._orig_doc is None or self._orig_page is None:
            return
        raw_dx = pt_mm[0] - self._start_mm[0]
        raw_dy = pt_mm[1] - self._start_mm[1]
        text_sizes = self._view.measure_page_text_sizes(self._orig_page)
        if is_free(modifiers):
            dx, dy = raw_dx, raw_dy
            guides: tuple[SnapMark, ...] = ()
        else:
            snap = compute_move_snap(
                self._orig_page,
                self._moving_ids,
                raw_dx,
                raw_dy,
                snap_threshold_mm(px_per_mm),
                grabbed=self._grabbed,
                graph_frames=self._view.graph_frames(self._orig_page),
                text_sizes=text_sizes,
                kinds=self._view.snap_kinds,
            )
            dx, dy, guides = snap.dx, snap.dy, snap.guides

        new_doc = move_items(self._orig_doc, self._orig_page.id, self._moving_ids, dx, dy, respect_lock=True)
        new_page = _find_page(new_doc, self._orig_page.id)
        if new_page is None:
            return
        self._preview_doc = new_doc
        self._changed = new_doc != self._orig_doc
        self._view.render_preview_page(new_page)

        by_id = {item.id: item for item in new_page.items}
        moving = [by_id[i] for i in self._moving_ids if i in by_id and not by_id[i].hidden]
        dim_rect = selection_bounds(moving, items_by_id=by_id, text_sizes=text_sizes) if moving else None
        self._view.overlay_layer.set_interaction_feedback(
            guides=guides,
            dimension_mode="xy" if dim_rect is not None else "",
            dimension_rect=dim_rect,
            marquee_rect=None,
        )

    def _update_resize(self, pt_mm: tuple[float, float], px_per_mm: float, modifiers: Qt.KeyboardModifier) -> None:
        if (
            self._orig_doc is None
            or self._orig_page is None
            or self._resize_item is None
            or self._resize_handle is None
            or self._resize_orig_rect is None
        ):
            return
        keep_ratio = bool(modifiers & Qt.KeyboardModifier.ShiftModifier) or self._resize_item.keep_ratio
        text_sizes = self._view.measure_page_text_sizes(self._orig_page)
        if is_free(modifiers):
            new_rect = resize_rect(
                self._resize_orig_rect,
                self._resize_handle,
                pt_mm[0],
                pt_mm[1],
                keep_ratio=keep_ratio,
                min_size=MIN_ITEM_SIZE_MM,
            )
            guides: tuple[SnapMark, ...] = ()
        else:
            new_rect, guides = compute_resize_snap(
                replace(self._orig_page, items=tuple(i for i in self._orig_page.items if i.id not in self._resize_ids)),
                self._resize_item,
                self._resize_handle,
                pt_mm[0],
                pt_mm[1],
                snap_threshold_mm(px_per_mm),
                keep_ratio=keep_ratio,
                min_size=MIN_ITEM_SIZE_MM,
                graph_frames=self._view.graph_frames(self._orig_page),
                text_sizes=text_sizes,
                kinds=self._view.snap_kinds,
            )

        if self._resize_ids:
            changed = resize_group(self._orig_page, self._resize_ids, self._resize_orig_rect, new_rect, text_sizes)
            new_doc = replace_page(self._orig_doc, changed)
        else:
            new_doc = replace_item(self._orig_doc, self._orig_page.id, resize_item(self._resize_item, new_rect))
        new_page = _find_page(new_doc, self._orig_page.id)
        if new_page is None:
            return
        self._preview_doc = new_doc
        self._changed = new_doc != self._orig_doc
        self._view.render_preview_page(new_page)
        self._view.overlay_layer.set_interaction_feedback(
            guides=guides,
            dimension_mode="wh",
            dimension_rect=new_rect,
            marquee_rect=None,
        )

    def _update_corner(self, pt_mm: tuple[float, float]) -> None:
        if (
            self._orig_doc is None
            or self._orig_page is None
            or self._corner_box is None
            or self._corner_index is None
        ):
            return
        dx = pt_mm[0] - self._start_mm[0]
        dy = pt_mm[1] - self._start_mm[1]
        updated, val = apply_corner_drag(self._corner_box, self._corner_index, self._corner_single, dx, dy)
        new_doc = replace_item(self._orig_doc, self._orig_page.id, updated)
        new_page = _find_page(new_doc, self._orig_page.id)
        if new_page is None:
            return
        self._preview_doc = new_doc
        self._changed = new_doc != self._orig_doc
        self._view.render_preview_page(new_page)
        positions = self._view.overlay_layer.corner_handle_positions
        badge_pos = positions[self._corner_index] if self._corner_index < len(positions) else pt_mm
        self._view.overlay_layer.set_interaction_feedback(
            corner_radius=val,
            corner_badge_pos=badge_pos,
        )

    def _update_marquee(self, pt_mm: tuple[float, float]) -> None:
        if self._orig_page is None:
            return
        x0, y0 = self._start_mm
        x1, y1 = pt_mm
        marquee = Rect(min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0))
        by_id = {item.id: item for item in self._orig_page.items}
        text_sizes = self._view.measure_page_text_sizes(self._orig_page)
        hits: list[tuple[float, float, str]] = []
        for item in self._orig_page.items:
            if item.hidden:
                continue
            bounds = item_bounds(item, items_by_id=by_id, text_sizes=text_sizes)
            if marquee.contains_rect(bounds):
                hits.append((bounds.left, bounds.top, item.id))
        hits.sort(key=lambda entry: (entry[0], entry[1]))
        expanded = self._expand_selection(self._orig_page, (entry[2] for entry in hits))
        final_ids = _merge_unique(self._marquee_base_ids, expanded) if self._marquee_shift else expanded
        self._view.set_selected_ids(final_ids)
        self._view.overlay_layer.set_interaction_feedback(
            guides=(),
            dimension_mode="",
            dimension_rect=None,
            marquee_rect=marquee,
        )

    def mouse_release(self, event: QMouseEvent) -> bool:
        if event.button() == Qt.MouseButton.LeftButton and self._arrow_drag.is_active:
            self._arrow_drag.release()
            scene_pt = self._view.scene_pos_from_viewport(event.position())
            self._update_hover_cursor((scene_pt.x(), scene_pt.y()), self._view.px_per_mm, event.modifiers())
            return True
        if event.button() != Qt.MouseButton.LeftButton or self._mode == "idle":
            return False
        prev_mode = self._mode
        preview_doc = self._preview_doc
        changed = self._changed
        clicked_id = self._clicked_selected_id
        orig_page = self._orig_page
        corner_idx = self._corner_index
        self._reset_state()
        self._view.overlay_layer.clear_feedback()

        if prev_mode == "pending_corner" and corner_idx is not None:
            current_sel = self._view.overlay_layer.selected_corner
            self._view.overlay_layer.set_selected_corner(None if current_sel == corner_idx else corner_idx)
        elif prev_mode == "pending_move" and clicked_id is not None and orig_page is not None:
            promoted = promote_unit_to_front(orig_page, self._view.selected_ids, clicked_id, ungrouped=self._ungrouped)
            if promoted != self._view.selected_ids:
                self._view.set_selected_ids(promoted)
        elif prev_mode in ("moving", "resizing", "corner"):
            if changed and preview_doc is not None:
                self._view.commit_document(preview_doc)
            elif preview_doc is not None:
                self._view.show_document_page()

        scene_pt = self._view.scene_pos_from_viewport(event.position())
        self._update_hover_cursor((scene_pt.x(), scene_pt.y()), self._view.px_per_mm, event.modifiers())
        return True

    def cancel(self) -> bool:
        """ドラッグ中ならプレビューを破棄して元に戻す。ドラッグ中でなければ False。"""
        if self._arrow_drag.is_active:
            return self._arrow_drag.cancel()
        was_dragging = self.is_dragging
        was_marquee = self._mode == "marquee"
        was_corner = self._mode == "corner"
        before = self._selection_before
        corner_before = self._corner_before_selected
        orig_page = self._orig_page
        self._reset_state()
        self._view.overlay_layer.clear_feedback()
        if was_dragging and orig_page is not None:
            self._view.render_preview_page(orig_page)
            if was_marquee:
                self._view.set_selected_ids(before)
            elif was_corner:
                self._view.overlay_layer.set_selected_corner(corner_before)
            self._view.viewport().unsetCursor()
            return True
        return False
