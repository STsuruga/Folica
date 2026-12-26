"""まとまりの中の1つや、形の点・方向線・矢印の端を1つずつ直すダイレクト選択。"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent

from folica.model import anchors
from folica.model.align import SnapMark, compute_point_snap, snap_threshold_mm
from folica.model.document import Box, Curve, Document, Id, Page, Text, new_id
from folica.model.edit import free_shape, replace_item
from folica.model.geometry import MIN_CURVE_SPAN_MM, PT_TO_MM, Point, curve_has_nonzero_span, curve_nearest_point
from folica.model.richtext import plain_text
from folica.ui.canvas.items import hit_test_item
from folica.ui.canvas.text_layout import layout_for_item
from folica.ui.tools.base import is_free
from folica.ui.tools.select import DRAG_THRESHOLD_PX, SelectTool, _find_page

if TYPE_CHECKING:
    from folica.ui.canvas.view import PageCanvasView

_MIN_INSERT_DIST_MM = 0.1


def _loose_text(doc: Document, box: Box) -> Text | None:
    """図形の中の文字を、同じ所に置いた別の文字にする。文字が無ければ None。"""
    layout = layout_for_item(box)
    if box.text is None or layout is None or not plain_text(box.text).strip():
        return None
    used = {item.id for page in doc.pages for item in page.items}
    while (fresh := new_id()) in used:
        pass
    at = layout.rect()
    return Text(fresh, "文字", at.x(), at.y(), replace(box.text, align="center"), group=box.group)


@dataclass
class _Edit:
    """点か方向線を引いている間のこと。"""

    doc: Document
    page: Page
    item: Box | Curve
    path: Curve
    text: Text | None  # 図形を自由な形に替えるときに置く、中の文字
    index: int
    side: anchors.Side | None  # None なら点、そうでなければ方向線の先
    start: QPointF
    alt: bool
    dragging: bool = False
    preview: Document | None = None


class DirectTool(SelectTool):
    """まとまりを広げずに1つずつ選び、形の点と方向線も直す道具。"""

    status_hint = "ドラッグで移動 / Alt+クリックで角と曲線を切り替え / ダブルクリックで点を追加"
    _ungrouped = True

    def __init__(self, view: PageCanvasView) -> None:
        super().__init__(view)
        self._edit: _Edit | None = None
        self._inherited_ids: frozenset[str] = frozenset()

    @property
    def is_dragging(self) -> bool:
        return super().is_dragging or (self._edit is not None and self._edit.dragging)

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

    # --- 点を直せるもの -------------------------------------------------------------------------

    def _target(self) -> tuple[Document, Page, Box | Curve] | None:
        """今、点の印が出ているもの。"""
        doc, page, ids = self._view.document, self._view.page, self._view.selected_ids
        if doc is None or page is None or len(ids) != 1 or _find_page(doc, page.id) is None:
            return None
        item = next((i for i in page.items if i.id == ids[0]), None)
        if not isinstance(item, (Box, Curve)) or item.locked or item.hidden:
            return None
        return doc, page, item

    @staticmethod
    def _with_path(doc: Document, page_id: Id, item: Box | Curve, path: Curve, text: Text | None) -> Document:
        return replace_item(doc, page_id, path) if isinstance(item, Curve) else free_shape(doc, page_id, path, text)

    def _commit(self, doc: Document, item: Box | Curve, text: Text | None, selected: int | None) -> None:
        self._view.commit_document(doc)
        self._view.overlay_layer.set_selected_curve_point(selected)
        if isinstance(item, Box):
            self._view.shape_freed.emit(text is not None)

    def _apply(self, doc: Document, page: Page, item: Box | Curve, path: Curve, selected: int | None) -> None:
        text = _loose_text(doc, item) if isinstance(item, Box) else None
        self._commit(self._with_path(doc, page.id, item, path, text), item, text, selected)

    def _update_hover_cursor(
        self, pt_mm: tuple[float, float], px_per_mm: float, modifiers: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier,
    ) -> None:
        overlay = self._view.overlay_layer
        if overlay.hit_test_curve_handle(pt_mm, px_per_mm) is not None or overlay.hit_test_curve_point(pt_mm, px_per_mm) is not None:
            overlay.show_hover_mark(None)
            self._view.viewport().setCursor(Qt.CursorShape.CrossCursor)
            return
        super()._update_hover_cursor(pt_mm, px_per_mm, modifiers)

    def hover(self, point_mm: Point, modifiers: Qt.KeyboardModifier) -> None:
        if self._edit is None:
            super().hover(point_mm, modifiers)

    # --- マウス ---------------------------------------------------------------------------------

    def _at(self, event: QMouseEvent) -> Point:
        scene = self._view.scene_pos_from_viewport(event.position())
        return (scene.x(), scene.y())

    def mouse_press(self, event: QMouseEvent) -> bool:
        if event.button() != Qt.MouseButton.LeftButton:
            return False
        self._view.notify_before_selection_change()
        doc, page = self._view.document, self._view.page
        if doc is None or page is None or _find_page(doc, page.id) is None:
            return False

        pt_mm, px_per_mm, overlay = self._at(event), self._view.px_per_mm, self._view.overlay_layer
        target = self._target()
        handle = overlay.hit_test_curve_handle(pt_mm, px_per_mm)
        index = handle[0] if handle is not None else overlay.hit_test_curve_point(pt_mm, px_per_mm)
        if target is not None and index is not None:
            _doc, _page, item = target
            path = anchors.as_path(item)
            if 0 <= index < len(path.points):
                self._reset_state()
                self._edit = _Edit(
                    doc, page, item, path, _loose_text(doc, item) if isinstance(item, Box) else None, index,
                    handle[1] if handle is not None else None, QPointF(event.position()),
                    bool(event.modifiers() & Qt.KeyboardModifier.AltModifier))
                if handle is None:
                    overlay.set_selected_curve_point(index)
                self._view.viewport().setCursor(Qt.CursorShape.CrossCursor)
                return True

        overlay.set_selected_curve_point(None)
        if not event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self._narrow_inherited_selection(page, pt_mm, px_per_mm)
        return super().mouse_press(event)

    def _dragged(self, edit: _Edit, event: QMouseEvent) -> tuple[Curve, tuple[SnapMark, ...]] | None:
        """今のマウスの所まで引いた形と、吸い付いた線。形にならないときは None。"""
        pt_mm, free = self._at(event), bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)
        if edit.side is not None:
            return anchors.move_handle(edit.path, edit.index, edit.side, pt_mm, alone=free), ()
        if not is_free(event.modifiers()):
            px_per_mm = self._view.px_per_mm
            to, guides = compute_point_snap(
                edit.page, pt_mm, snap_threshold_mm(px_per_mm), exclude_ids=(edit.item.id,),
                graph_frames=self._view.graph_frames(edit.page), text_sizes=self._view.measure_page_text_sizes(edit.page),
                kinds=self._view.snap_kinds)
            snapped = anchors.move_anchor(edit.path, edit.index, to)
            if curve_has_nonzero_span(snapped.points, MIN_CURVE_SPAN_MM):
                return snapped, guides
        # 吸い付きで全部の点が1か所に重なるときは、吸い付きを使わない
        moved = anchors.move_anchor(edit.path, edit.index, pt_mm)
        return (moved, ()) if curve_has_nonzero_span(moved.points, MIN_CURVE_SPAN_MM) else None

    def mouse_move(self, event: QMouseEvent) -> bool:
        edit = self._edit
        if edit is None:
            return super().mouse_move(event)
        if not edit.dragging:
            moved = event.position() - edit.start
            if math.hypot(moved.x(), moved.y()) < DRAG_THRESHOLD_PX:
                return True
            edit.dragging = True
        found = self._dragged(edit, event)
        if found is None:
            return True
        path, guides = found
        edit.preview = self._with_path(edit.doc, edit.page.id, edit.item, path, edit.text)
        page = _find_page(edit.preview, edit.page.id)
        if page is not None:
            self._view.render_preview_page(page)
            self._view.overlay_layer.set_interaction_feedback(guides=guides)
        return True

    def mouse_release(self, event: QMouseEvent) -> bool:
        edit = self._edit
        if event.button() != Qt.MouseButton.LeftButton or edit is None:
            return super().mouse_release(event)
        self._edit = None
        self._view.overlay_layer.clear_feedback()
        if edit.dragging:
            selected = self._view.overlay_layer.selected_curve_point
            if edit.preview is not None and edit.preview != edit.doc:
                self._commit(edit.preview, edit.item, edit.text, selected)
            else:
                self._view.show_document_page()
        elif edit.alt and edit.side is None:
            path = anchors.toggle_anchor(edit.path, edit.index)
            if path != edit.path:
                self._commit(self._with_path(edit.doc, edit.page.id, edit.item, path, edit.text), edit.item, edit.text, edit.index)
        self._update_hover_cursor(self._at(event), self._view.px_per_mm, event.modifiers())
        return True

    def mouse_double_click(self, event: QMouseEvent) -> bool:
        if event.button() != Qt.MouseButton.LeftButton:
            return False
        target = self._target()
        if target is not None:
            doc, page, item = target
            pt_mm, px_per_mm = self._at(event), self._view.px_per_mm
            # 既存の点の真上をダブルクリックしたときは、同じ点を重ねて足さない
            if self._view.overlay_layer.hit_test_curve_point(pt_mm, px_per_mm) is not None:
                return True
            path = anchors.as_path(item)
            wide = item.stroke.width_pt * PT_TO_MM * 0.5 if item.stroke is not None else 0.0
            hit = curve_nearest_point(path.points, path.closed, pt_mm, path.handles)
            if hit is not None and hit[3] <= max(4.0 / px_per_mm, wide):
                segment, t, at, _dist = hit
                ends = (path.points[segment], path.points[(segment + 1) % len(path.points)])
                if all(math.dist(at, end) >= _MIN_INSERT_DIST_MM for end in ends):
                    self._apply(doc, page, item, anchors.insert_anchor(path, segment, t), segment + 1)
                return True
        return self._view.text_editor.start_at(event.position()) or self._view.try_open_graph_at(event.position())

    # --- キー -----------------------------------------------------------------------------------

    def key_press(self, event: QKeyEvent) -> bool:
        key = event.key()
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            if self._edit is not None:
                self.cancel()
            index, target = self._view.overlay_layer.selected_curve_point, self._target()
            if index is None or target is None:
                return False
            doc, page, item = target
            path = anchors.as_path(item)
            if not 0 <= index < len(path.points):
                return False
            left = anchors.remove_anchor(path, index)
            if left is not None and curve_has_nonzero_span(left.points, MIN_CURVE_SPAN_MM):
                self._apply(doc, page, item, left, None)
            return True
        if key == Qt.Key.Key_Escape:
            if self.cancel():
                return True
            if self._view.overlay_layer.selected_curve_point is not None:
                self._view.overlay_layer.set_selected_curve_point(None)
                return True
        return False

    def cancel(self) -> bool:
        edit, self._edit = self._edit, None
        if edit is None:
            return super().cancel()
        self._view.overlay_layer.clear_feedback()
        if edit.dragging:
            self._view.render_preview_page(edit.page)
            self._view.viewport().unsetCursor()
        return edit.dragging
