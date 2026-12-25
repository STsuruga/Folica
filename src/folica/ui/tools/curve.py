"""点を順にクリックしてなめらかな曲線を描く道具。"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent

from folica.model.align import SnapGuide, compute_point_snap, snap_threshold_mm
from folica.model.document import Curve, Document, Id, Page, new_id
from folica.model.edit import add_item
from folica.model.geometry import MIN_CURVE_SPAN_MM, Point, curve_has_nonzero_span
from folica.ui.canvas.curve_overlay import DEFAULT_CURVE_STROKE
from folica.ui.tools.base import CanvasTool

if TYPE_CHECKING:
    from folica.ui.canvas.view import PageCanvasView

CLOSE_RADIUS_PX = 8.0
MIN_POINT_STEP_MM = 0.1


def _find_page(doc: Document, page_id: Id) -> Page | None:
    return next((page for page in doc.pages if page.id == page_id), None)


def _unused_item_id(doc: Document) -> Id:
    used = {item.id for page in doc.pages for item in page.items}
    while (candidate := new_id()) in used:
        pass
    return candidate


class CurveTool(CanvasTool):
    """点を順にクリックして曲線を描く。Enter かダブルクリックで終わり、最初の点を押すと閉じる。"""

    status_hint = "点を順にクリック。Enter かダブルクリックで終わり、最初の点を押すと閉じる"
    cursor = Qt.CursorShape.CrossCursor

    def __init__(self, view: PageCanvasView) -> None:
        super().__init__(view)
        self._points: list[Point] = []
        self._cursor_mm: Point | None = None
        self._close_hint = False

    @property
    def is_drawing(self) -> bool:
        return bool(self._points)

    @property
    def draft_points(self) -> tuple[Point, ...]:
        return tuple(self._points)

    def _is_near_start(self, pt_mm: Point, px_per_mm: float) -> bool:
        if len(self._points) < 3:
            return False
        fx, fy = self._points[0]
        return math.hypot((pt_mm[0] - fx) * px_per_mm, (pt_mm[1] - fy) * px_per_mm) <= CLOSE_RADIUS_PX

    def _resolve_point(
        self,
        page: Page,
        pt_mm: Point,
        px_per_mm: float,
        modifiers: Qt.KeyboardModifier,
    ) -> tuple[Point, bool, tuple[SnapGuide, ...]]:
        """次の点の座標・閉じる判定・吸い付き線を返す。前の点と重なる吸い付きは使わない。"""
        if self._is_near_start(pt_mm, px_per_mm):
            return self._points[0], True, ()
        if modifiers & Qt.KeyboardModifier.AltModifier:
            return pt_mm, False, ()
        snapped, guides = compute_point_snap(
            page,
            pt_mm,
            snap_threshold_mm(px_per_mm),
            graph_frames=self._view.graph_frames(page),
            text_sizes=self._view.measure_page_text_sizes(page),
        )
        if self._points:
            px, py = self._points[-1]
            if math.hypot(snapped[0] - px, snapped[1] - py) < MIN_POINT_STEP_MM:
                return pt_mm, False, ()
        return snapped, False, guides

    def _clear_draft(self) -> None:
        self._points.clear()
        self._cursor_mm = None
        self._close_hint = False
        self._view.overlay_layer.clear_feedback()

    def _commit(self, *, closed: bool, emit_finished: bool) -> bool:
        pts = tuple(self._points)
        self._clear_draft()
        use_closed = closed and len(pts) >= 3
        if len(pts) < 2 or not curve_has_nonzero_span(pts, MIN_CURVE_SPAN_MM):
            return False
        doc, page = self._view.document, self._view.page
        if doc is None or page is None or _find_page(doc, page.id) is None:
            return False
        curve = Curve(
            id=_unused_item_id(doc),
            name="曲線",
            points=pts,
            closed=use_closed,
            fill=None,
            stroke=DEFAULT_CURVE_STROKE,
        )
        new_doc = add_item(doc, page.id, curve)
        self._view.commit_document(new_doc)
        self._view.set_selected_ids((curve.id,))
        if emit_finished:
            self._view.tool_finished.emit()
        return True

    def mouse_press(self, event: QMouseEvent) -> bool:
        if event.button() != Qt.MouseButton.LeftButton:
            return False
        if not self._points:
            self._view.notify_before_selection_change()
        doc, page = self._view.document, self._view.page
        if doc is None or page is None or _find_page(doc, page.id) is None:
            return False

        scene_pt = self._view.scene_pos_from_viewport(event.position())
        pt_mm = (scene_pt.x(), scene_pt.y())
        px_per_mm = self._view.px_per_mm
        resolved, should_close, guides = self._resolve_point(page, pt_mm, px_per_mm, event.modifiers())
        if should_close:
            self._commit(closed=True, emit_finished=True)
            return True
        if self._points:
            px, py = self._points[-1]
            if math.hypot(resolved[0] - px, resolved[1] - py) < MIN_POINT_STEP_MM:
                return True
        self._points.append(resolved)
        self._cursor_mm = resolved
        self._close_hint = False
        self._view.overlay_layer.set_curve_draft(self._points, resolved, close_hint=False, guides=guides)
        return True

    def mouse_move(self, event: QMouseEvent) -> bool:
        if not self._points:
            return False
        page = self._view.page
        if page is None:
            return False
        scene_pt = self._view.scene_pos_from_viewport(event.position())
        pt_mm = (scene_pt.x(), scene_pt.y())
        resolved, close_hint, guides = self._resolve_point(page, pt_mm, self._view.px_per_mm, event.modifiers())
        self._cursor_mm = resolved
        self._close_hint = close_hint
        self._view.overlay_layer.set_curve_draft(self._points, resolved, close_hint=close_hint, guides=guides)
        return True

    def mouse_double_click(self, event: QMouseEvent) -> bool:
        if event.button() != Qt.MouseButton.LeftButton or not self._points:
            return False
        # 2 回目の押しでは点を足さず、それまでの点で確定する
        self._commit(closed=False, emit_finished=True)
        return True

    def key_press(self, event: QKeyEvent) -> bool:
        if not self._points:
            return False
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._commit(closed=False, emit_finished=True)
            return True
        if key == Qt.Key.Key_Escape:
            self.cancel()
            return True
        if key == Qt.Key.Key_Backspace:
            self._points.pop()
            if not self._points:
                self._clear_draft()
            else:
                close_hint = (
                    self._cursor_mm is not None and self._is_near_start(self._cursor_mm, self._view.px_per_mm)
                )
                self._close_hint = close_hint
                cursor = self._points[0] if close_hint else self._cursor_mm
                self._view.overlay_layer.set_curve_draft(self._points, cursor, close_hint=close_hint, guides=())
            return True
        if key == Qt.Key.Key_Delete:
            # 描いている途中は、背景で選ばれている要素を消さない
            return True
        return False

    def finish(self) -> bool:
        """描きかけの曲線が 2 点以上あれば確定する(保存・閉じる・ページ切替・道具切替用)。"""
        if not self._points:
            return False
        return self._commit(closed=False, emit_finished=False)

    def document_replaced(self, *, same_page: bool) -> None:
        # 描きかけは点だけで、確定するときに今の中身へ足す。同じページなら、設定を変えても続けられる
        if not same_page:
            self.cancel()

    def cancel(self) -> bool:
        """描きかけの曲線をすべてやめて破棄する。"""
        had_draft = bool(self._points)
        self._clear_draft()
        return had_draft
