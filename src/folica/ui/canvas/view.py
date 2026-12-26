"""mm 座標系でページと要素を表示・操作する QGraphicsView。"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFocusEvent, QFont, QKeyEvent, QMouseEvent, QPainter, QPen, QResizeEvent, QTransform, QWheelEvent
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsItem,
    QGraphicsItemGroup,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
    QWidget,
)

from folica.model.document import NO_MARGINS, Box, Document, Graph, Id, Page, Text
from folica.model.geometry import PT_TO_MM as PT_TO_MM
from folica.model.geometry import Rect, item_bounds, page_area
from folica.model.snap_points import SnapKinds
from folica.ui.canvas.graph_item import GraphVisual
from folica.ui.canvas.items import build_page_item_graphics, hit_test_item, measure_text_size_mm
from folica.ui.canvas.marks import MARGIN_COLOR, CrispRectItem, mark_pen
from folica.ui.canvas.overlay import CanvasOverlay
from folica.ui.canvas.text_edit import TextEditor
from folica.ui.theme import ThemePalette
from folica.ui.tools import TOOL_CLASSES, CanvasTool

MM_TO_PX_BASE = 96.0 / 25.4
MIN_ZOOM = 0.1
MAX_ZOOM = 16.0

_PAGE_FILL_COLOR = "#FFFFFF"
_PAGE_BORDER_COLOR = "#9AA3AB"
_SLIDE_GUIDE_BORDER_COLOR = "#B5BCC3"
_SLIDE_GUIDE_TEXT_COLOR = "#8A939B"
_SLIDE_GUIDE_LABEL = "題名の場所(目安。貼るときは出ない)"
_SLIDE_GUIDE_FONT_PX = 100
_SLIDE_GUIDE_TEXT_SCALE = 8.0 / _SLIDE_GUIDE_FONT_PX


def _make_cosmetic_pen(color: str, *, dash: bool = False) -> QPen:
    pen = QPen(QColor(color))
    pen.setWidthF(1.0)
    pen.setCosmetic(True)
    if dash:
        pen.setStyle(Qt.PenStyle.DashLine)
    return pen


def _make_guide_font() -> QFont:
    # mm 座標系で小さな pt をそのまま指定すると字間が崩れるため、100 px で作って縮小描画する。
    font = QFont("Yu Gothic UI")
    font.setPixelSize(_SLIDE_GUIDE_FONT_PX)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return font


class PageCanvasView(QGraphicsView):
    """QGraphicsScene の座標系を mm(左上原点)に保ったページ表示・選択ビュー。"""

    zoom_changed = Signal(float)
    selection_changed = Signal(tuple)
    document_committed = Signal(object)
    page_previewed = Signal(object)  # 引いている途中の仮の Page
    status_hint_changed = Signal(str)
    active_tool_changed = Signal(str)
    tool_finished = Signal()  # 1つ描き終えた。窓が選択の道具に戻す
    shape_freed = Signal(bool)  # 図形が自由な形に変わった。中に文字があったか
    graph_pick_requested = Signal()
    graph_open_requested = Signal(str)
    image_pick_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("canvasView")
        self._document: Document | None = None
        self._page: Page | None = None
        self._page_id: str | None = None
        self._selected_ids: tuple[str, ...] = ()
        self._active_tool_name = "select"
        self._item_graphics: dict[str, QGraphicsItem] = {}
        self._graph_visual_provider: Callable[[Id], GraphVisual | None] | None = None
        self._graph_frames_provider: Callable[[Page], dict[Id, tuple[Rect, ...]]] | None = None
        self._auto_fit = True  # 自分で拡大・移動するまでは、窓の大きさに合わせ続ける
        self._pan_key_active = False
        self._panning = False
        self._pan_last_pos: QPoint | None = None
        self._mouse_at: QPointF | None = None  # ボタンを押さずに、図の上にあるときの所
        self.snap_kinds = SnapKinds()
        self._before_selection_change: Callable[[], None] | None = None
        self._notifying_before_selection = False

        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self._overlay = CanvasOverlay(self._scene)
        self.next_sides = Box.sides  # 多角形の道具が、次に使う角の数
        self._tools: dict[str, CanvasTool] = {name: cls(self) for name, cls in TOOL_CLASSES.items()}

        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform | QPainter.RenderHint.TextAntialiasing
        )
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.NoAnchor)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setTransform(QTransform.fromScale(MM_TO_PX_BASE, MM_TO_PX_BASE))

        self._text_editor = TextEditor(self)

        self._page_rect_item = QGraphicsRectItem()
        self._page_rect_item.setZValue(-100.0)
        self._page_rect_item.setBrush(QBrush(QColor(_PAGE_FILL_COLOR)))
        self._page_rect_item.setPen(_make_cosmetic_pen(_PAGE_BORDER_COLOR))
        self._scene.addItem(self._page_rect_item)

        self._margin_item = CrispRectItem()  # 表示だけ。書き出しには出ない
        self._margin_item.setZValue(-95.0)
        self._margin_item.setBrush(QBrush(Qt.BrushStyle.NoBrush))
        self._margin_item.setPen(mark_pen(MARGIN_COLOR, dash=True))
        self._scene.addItem(self._margin_item)

        # スライド題名目安は表示専用とし、Page や Document には保存しない。
        self._slide_guide_group = QGraphicsItemGroup()
        self._slide_guide_group.setZValue(-90.0)
        self._slide_guide_group.setVisible(False)
        self._slide_guide_rect = QGraphicsRectItem()
        self._slide_guide_rect.setBrush(QBrush(Qt.BrushStyle.NoBrush))
        self._slide_guide_rect.setPen(_make_cosmetic_pen(_SLIDE_GUIDE_BORDER_COLOR, dash=True))
        self._slide_guide_text = QGraphicsSimpleTextItem(_SLIDE_GUIDE_LABEL)
        self._slide_guide_text.setBrush(QBrush(QColor(_SLIDE_GUIDE_TEXT_COLOR)))
        self._slide_guide_text.setPen(QPen(Qt.PenStyle.NoPen))
        self._slide_guide_text.setFont(_make_guide_font())
        self._slide_guide_text.setScale(_SLIDE_GUIDE_TEXT_SCALE)
        self._slide_guide_group.addToGroup(self._slide_guide_rect)
        self._slide_guide_group.addToGroup(self._slide_guide_text)
        self._scene.addItem(self._slide_guide_group)

    @property
    def document(self) -> Document | None: return self._document
    @property
    def page(self) -> Page | None: return self._page
    @property
    def page_id(self) -> str | None: return self._page_id
    @property
    def selected_ids(self) -> tuple[str, ...]: return self._selected_ids
    @property
    def active_tool_name(self) -> str: return self._active_tool_name
    @property
    def overlay_layer(self) -> CanvasOverlay: return self._overlay
    @property
    def text_editor(self) -> TextEditor: return self._text_editor
    @property
    def is_editing_text(self) -> bool: return self._text_editor.is_active
    @property
    def item_graphics(self) -> dict[str, QGraphicsItem]: return dict(self._item_graphics)
    @property
    def zoom_factor(self) -> float: return self.transform().m11() / MM_TO_PX_BASE
    @property
    def is_fitted(self) -> bool: return self._auto_fit
    @property
    def px_per_mm(self) -> float: return self.transform().m11()
    @property
    def page_rect_item(self) -> QGraphicsRectItem: return self._page_rect_item
    @property
    def slide_guide_group(self) -> QGraphicsItemGroup | None: return self._slide_guide_group

    def scene_pos_from_viewport(self, pos: QPointF) -> QPointF:
        """ビューポート上の浮動小数点座標(px)を高精度にシーン座標(mm)へ変換する。"""
        inv, ok = self.viewportTransform().inverted()
        return inv.map(pos) if ok else QPointF(self.mapToScene(pos.toPoint()))

    def measure_page_text_sizes(self, page: Page) -> dict[str, tuple[float, float]]:
        """ページ内の Text 要素の描画サイズ(mm)を Qt の書体計測で求める。"""
        return {item.id: measure_text_size_mm(item.text) for item in page.items if isinstance(item, Text)}

    def set_graph_providers(
        self,
        visual_provider: Callable[[Id], GraphVisual | None] | None,
        frames_provider: Callable[[Page], dict[Id, tuple[Rect, ...]]] | None,
    ) -> None:
        """グラフの表示絵と軸の枠を提供する関数を登録する。"""
        self._graph_visual_provider = visual_provider
        self._graph_frames_provider = frames_provider

    def graph_frames(self, page: Page) -> dict[Id, tuple[Rect, ...]]:
        """各グラフの軸の枠をグラフ左上からの相対 Rect で返す。枠が無いグラフは含めない。"""
        if self._graph_frames_provider is None:
            return {}
        return self._graph_frames_provider(page)

    def refresh_graph_visuals(self) -> None:
        """グラフの絵や軸の枠が届いたとき、Document や途中操作を触らず絵だけを描き直す。"""
        if self._page is None:
            return
        text_sizes = self._rebuild_items(self._page)
        self._sync_overlay_selection(text_sizes)

    def try_open_graph_at(self, viewport_pos: QPointF) -> bool:
        """指定位置にグラフがあれば Graphica で開く要求を送り True を返す。"""
        if self._page is None:
            return False
        scene_pt = self.scene_pos_from_viewport(viewport_pos)
        hit = hit_test_item(
            self._page, (scene_pt.x(), scene_pt.y()), 4.0 / self.px_per_mm, text_sizes=self.measure_page_text_sizes(self._page)
        )
        if isinstance(hit, Graph):
            self.graph_open_requested.emit(hit.id)
            return True
        return False

    def set_document_page(self, doc: Document, page_id: str, *, fit: bool = False) -> None:
        """Document と表示ページ ID を設定し、描画と選択状態を同期する。"""
        target = next((p for p in doc.pages if p.id == page_id), None)
        if target is None:
            raise KeyError(f"シート ID「{page_id}」が見つかりません。")
        self.active_tool.document_replaced(same_page=page_id == self._page_id)
        self._document = doc
        self._page_id = page_id
        self._apply_page(target, fit=fit)
        self._text_editor.on_document_replaced()

    def show_document_page(self) -> None:
        """仮のページをやめて、Document のページを見せる。"""
        target = next((p for p in self._document.pages if p.id == self._page_id), None) if self._document is not None else None
        if target is not None:
            self._apply_page(target, fit=False)

    def set_page(self, page: Page, *, fit: bool = False) -> None:
        """表示対象のページを設定する(Document を渡さない T3 互換呼び出しも維持)。"""
        self._page_id = page.id
        self._apply_page(page, fit=fit)

    def render_preview_page(self, preview_page: Page) -> None:
        """ドラッグ中の仮ページを描画する。Document や履歴は変更しない。"""
        self._page = preview_page
        self._update_page_frame(preview_page)
        text_sizes = self._rebuild_items(preview_page)
        self._sync_overlay_selection(text_sizes)
        self.page_previewed.emit(preview_page)

    def commit_document(self, new_doc: Document) -> None:
        """確定した新 Document を反映し、呼び出し元へ通知する(履歴は 1 回だけ積まれる)。"""
        self._document = new_doc
        if self._page_id is not None:
            target = next((p for p in new_doc.pages if p.id == self._page_id), None)
            if target is not None:
                self._apply_page(target, fit=False)
        self.document_committed.emit(new_doc)

    def set_before_selection_change(self, callback: Callable[[], None] | None) -> None:
        """選択変更やクリック操作の前に打ちかけ入力を確定するコールバックを登録する。"""
        self._before_selection_change = callback

    def notify_before_selection_change(self) -> None:
        """登録済みの打ちかけ確定コールバックを再入防止付きで 1 回呼ぶ。"""
        if self._before_selection_change is None or self._notifying_before_selection:
            return
        self._notifying_before_selection = True
        try:
            self._before_selection_change()
        finally:
            self._notifying_before_selection = False

    def _filter_visible_ids(self, item_ids: Iterable[str]) -> tuple[str, ...]:
        if self._page is None:
            return ()
        visible_ids = {item.id for item in self._page.items if not item.hidden}
        return tuple(dict.fromkeys(i for i in item_ids if i in visible_ids))

    def set_selected_ids(self, item_ids: Iterable[str]) -> None:
        """現在ページ内に存在し非表示でない要素 ID のみに絞って選択を更新する。"""
        ids = tuple(item_ids)
        if self._filter_visible_ids(ids) != self._selected_ids:
            self.notify_before_selection_change()
        filtered = self._filter_visible_ids(ids)
        changed = filtered != self._selected_ids
        self._selected_ids = filtered
        self._sync_overlay_selection()
        if changed:
            self.selection_changed.emit(filtered)

    def select_all(self) -> None:
        """現在ページの非表示でない全要素を、囲み選択と同じ左→上順で選択する。"""
        if self._page is None:
            return
        by_id, sizes = {item.id: item for item in self._page.items}, self.measure_page_text_sizes(self._page)
        entries = [(b.left, b.top, item.id) for item in self._page.items if not item.hidden
                   for b in (item_bounds(item, items_by_id=by_id, text_sizes=sizes),)]
        entries.sort(key=lambda e: (e[0], e[1]))
        self.set_selected_ids(e[2] for e in entries)

    def clear_selection(self) -> None:
        """選択をすべて解除する。"""
        self.set_selected_ids(())

    def set_active_tool(self, name: str) -> None:
        """使用するツールを切り替える。"""
        if name not in self._tools:
            raise ValueError(f"未定義の道具です: {name}")
        self._text_editor.finish()
        self.active_tool.finish()
        self.cancel_active_interaction()
        self._active_tool_name = name
        self._overlay.set_direct_mode(name == "direct")
        self.reset_cursor()
        self._sync_overlay_selection()
        self.active_tool_changed.emit(name)
        self.status_hint_changed.emit(self.active_tool.status_hint)
        self.active_tool.activate()

    def finish_active_tool(self) -> bool:
        """描きかけの曲線などを確定する。確定したら True。"""
        return self.active_tool.finish()

    def has_tool(self, name: str) -> bool:
        """その道具がもう作られているか返す。"""
        return name in self._tools

    @property
    def active_tool(self) -> CanvasTool:
        return self._tools[self._active_tool_name]

    def reset_cursor(self) -> None:
        """マウスの形を、使っている道具の形に戻す。"""
        cursor = self.active_tool.cursor
        self.viewport().unsetCursor() if cursor is None else self.viewport().setCursor(cursor)

    def cancel_active_interaction(self) -> bool:
        """ドラッグ等の途中操作を取り消す。取り消した場合 True を返す。"""
        return self.active_tool.cancel()

    def _apply_page(self, page: Page, *, fit: bool) -> None:
        self._page = page
        self._update_page_frame(page)
        # どの拡大率でも端でスクロールが詰まらずアンカーズームが効くよう周囲に広い余白を取る。
        margin = max(page.width, page.height) * 4.0 + 400.0
        self._scene.setSceneRect(QRectF(-margin, -margin, page.width + 2.0 * margin, page.height + 2.0 * margin))
        text_sizes = self._rebuild_items(page)
        visible_ids = {item.id for item in page.items if not item.hidden}
        filtered = tuple(i for i in self._selected_ids if i in visible_ids)
        sel_changed = filtered != self._selected_ids
        self._selected_ids = filtered
        self._sync_overlay_selection(text_sizes)
        if sel_changed:
            self.selection_changed.emit(filtered)
        if fit:
            self.fit_page()

    def _update_page_frame(self, page: Page) -> None:
        self._page_rect_item.setRect(QRectF(0.0, 0.0, page.width, page.height))
        area = page_area(page)
        self._margin_item.setRect(QRectF(area.x, area.y, area.w, area.h))
        self._margin_item.setVisible(page.margins != NO_MARGINS)
        if page.kind != "slide":
            self._slide_guide_group.setVisible(False)
            return
        guide_rect = QRectF(14.0, 10.0, max(10.0, page.width - 28.0), 30.0)
        # グループの境界矩形を正しく再計算させるため、一度外して更新後に戻す。
        self._slide_guide_group.removeFromGroup(self._slide_guide_rect)
        self._slide_guide_group.removeFromGroup(self._slide_guide_text)
        self._slide_guide_rect.setRect(guide_rect)
        text_h = self._slide_guide_text.boundingRect().height() * _SLIDE_GUIDE_TEXT_SCALE
        self._slide_guide_text.setPos(guide_rect.left() + 4.0, guide_rect.top() + (guide_rect.height() - text_h) / 2.0)
        self._slide_guide_group.addToGroup(self._slide_guide_rect)
        self._slide_guide_group.addToGroup(self._slide_guide_text)
        self._slide_guide_group.setVisible(True)

    def _rebuild_items(self, page: Page) -> dict[str, tuple[float, float]]:
        previous = self._item_graphics
        text_sizes = self.measure_page_text_sizes(page)
        self._item_graphics = build_page_item_graphics(
            page, text_sizes=text_sizes, previous=previous, graph_visual_for=self._graph_visual_provider
        )
        for item_id, gfx in previous.items():
            if self._item_graphics.get(item_id) is not gfx:
                self._scene.removeItem(gfx)
        for gfx in self._item_graphics.values():
            if gfx.scene() is not self._scene:
                self._scene.addItem(gfx)
        return text_sizes

    def _sync_overlay_selection(self, text_sizes: dict[str, tuple[float, float]] | None = None) -> None:
        if self._page is None:
            self._overlay.clear()
            return
        sizes = text_sizes if text_sizes is not None else self.measure_page_text_sizes(self._page)
        by_id = {item.id: item for item in self._page.items}
        selected = [by_id[i] for i in self._selected_ids if i in by_id and not by_id[i].hidden]
        self._overlay.set_selection(
            self._page, selected, text_sizes=sizes, graph_frames=self.graph_frames(self._page), px_per_mm=self.px_per_mm
        )

    def apply_palette(self, palette: ThemePalette) -> None:
        """ステージ背景にテーマ色を適用する。ページ本体は暗い配色でも常に白に保つ。"""
        self.setBackgroundBrush(QBrush(QColor(palette.surface2)))
        self._page_rect_item.setBrush(QBrush(QColor(_PAGE_FILL_COLOR)))
        self._page_rect_item.setPen(_make_cosmetic_pen(_PAGE_BORDER_COLOR))

    def set_zoom(self, zoom: float, anchor_viewport_pos: QPointF | None = None) -> float:
        """指定倍率(1.0 = 100%)へ拡大縮小し、アンカー位置を固定する。"""
        if not math.isfinite(zoom):
            return self.zoom_factor
        self._auto_fit = False
        clamped = max(MIN_ZOOM, min(MAX_ZOOM, float(zoom)))
        vp = self.viewport().size()
        anchor = anchor_viewport_pos if anchor_viewport_pos is not None else QPointF(vp.width() / 2.0, vp.height() / 2.0)
        scene_pt = self.scene_pos_from_viewport(anchor)
        new_scale = clamped * MM_TO_PX_BASE
        self.setTransform(QTransform.fromScale(new_scale, new_scale))
        vp_after = self.viewport().size()
        new_center = QPointF(
            scene_pt.x() - (anchor.x() - vp_after.width() / 2.0) / new_scale,
            scene_pt.y() - (anchor.y() - vp_after.height() / 2.0) / new_scale,
        )
        self.centerOn(new_center)
        self._overlay.refresh_scale(self.px_per_mm)
        self.zoom_changed.emit(self.zoom_factor)
        return self.zoom_factor

    def zoom_at(self, factor: float, viewport_pos: QPointF) -> float:
        """指定ビューポート座標を中心として相対倍率で拡大縮小する。"""
        return self.set_zoom(self.zoom_factor * factor, anchor_viewport_pos=viewport_pos)

    def fit_page(self, margin_px: float = 28.0) -> float:
        """ページ全体がビューポート内に収まる倍率にして中央に表示する。"""
        if self._page is None:
            return self.zoom_factor
        vp = self.viewport().size()
        avail_w, avail_h = vp.width() - 2.0 * margin_px, vp.height() - 2.0 * margin_px
        if avail_w > 10.0 and avail_h > 10.0:
            scale = min(avail_w / self._page.width, avail_h / self._page.height)
            final_scale = max(MIN_ZOOM, min(MAX_ZOOM, scale / MM_TO_PX_BASE)) * MM_TO_PX_BASE
            self.setTransform(QTransform.fromScale(final_scale, final_scale))
            self.centerOn(self._page.width / 2.0, self._page.height / 2.0)
            self._auto_fit = True
            self._overlay.refresh_scale(self.px_per_mm)
        self.zoom_changed.emit(self.zoom_factor)
        return self.zoom_factor

    def _clear_pan_state(self) -> None:
        self._pan_key_active = False
        self._panning = False
        self._pan_last_pos = None
        self.reset_cursor()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self._auto_fit and self._page is not None:
            self.fit_page()

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if (event.modifiers() & Qt.KeyboardModifier.ControlModifier) and delta != 0:
            self.zoom_at(1.15 ** (delta / 120.0), event.position())
            event.accept()
            return
        self._auto_fit = False
        super().wheelEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._pan_key_active = True
            if not self._panning:
                self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        if event.key() == Qt.Key.Key_Control:
            self._hover_again(event.modifiers() | Qt.KeyboardModifier.ControlModifier)
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._clear_pan_state()
            event.accept()
            return
        if event.key() == Qt.Key.Key_Control:
            self._hover_again(event.modifiers() & ~Qt.KeyboardModifier.ControlModifier)
        super().keyReleaseEvent(event)

    def _hover_again(self, modifiers: Qt.KeyboardModifier) -> None:
        """マウスを動かさなくても、キーに合わせてカーソルと印を替える。"""
        if self._mouse_at is not None and not self._pan_key_active and not self._panning:
            at = self.scene_pos_from_viewport(self._mouse_at)
            self.active_tool.hover((at.x(), at.y()), modifiers)

    def leaveEvent(self, event: QEvent) -> None:
        self._mouse_at = None
        self._overlay.show_hover_mark(None)
        super().leaveEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        if self._pan_key_active or self._panning:
            self._clear_pan_state()
        super().focusOutEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self._pan_key_active and event.button() == Qt.MouseButton.LeftButton:
            self._panning = True
            self._auto_fit = False
            self._pan_last_pos = event.position().toPoint()
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        if self.active_tool.mouse_press(event):
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        self._mouse_at = QPointF(event.position()) if event.buttons() == Qt.MouseButton.NoButton else None
        if self._panning and self._pan_last_pos is not None:
            current = event.position().toPoint()
            delta = current - self._pan_last_pos
            self._pan_last_pos = current
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - delta.y())
            event.accept()
            return
        if self.active_tool.mouse_move(event):
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._panning and event.button() == Qt.MouseButton.LeftButton:
            self._panning = False
            self._pan_last_pos = None
            self.viewport().setCursor(Qt.CursorShape.OpenHandCursor) if self._pan_key_active else self.reset_cursor()
            event.accept()
            return
        if self.active_tool.mouse_release(event):
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        # 2回目の押し下げは press として来ない。道具が使わなければ、ふつうの押し下げとして扱う。
        if not self._pan_key_active and self.active_tool.mouse_double_click(event):
            event.accept()
            return
        self.mousePressEvent(event)
