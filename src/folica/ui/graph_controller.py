"""グラフ描画の依頼・受け取り・キャッシュ・軸枠管理を担うコントローラ。"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QImage

from folica.model.document import Document, Graph, Id, Page
from folica.model.geometry import Rect
from folica.model.renders import KeptRender, RenderKey, project_digest
from folica.render.base import NO_DATA, GraphRenderer, RenderRequest, RenderResult
from folica.ui.canvas.graph_item import GraphVisual
from folica.ui.graph_cache import (
    DEFAULT_CACHE_MAX_BYTES,
    CachedGraphRender,
    GraphRenderCache,
    make_cache_key,
)

if TYPE_CHECKING:
    from folica.ui.canvas.view import PageCanvasView

_STILL_PX = 400


def adjust_frames_for_size(
    frames: tuple[Rect, ...],
    source_size: tuple[float, float],
    target_size: tuple[float, float],
) -> tuple[Rect, ...]:
    """大きさを変えている途中の軸枠を、余白(外側と枠の差)が一定として計算する。"""
    if not frames:
        return ()
    sw, sh = source_size
    tw, th = target_size
    if sw == tw and sh == th:
        return frames
    adjusted: list[Rect] = []
    for frame in frames:
        right_margin = sw - (frame.x + frame.w)
        bottom_margin = sh - (frame.y + frame.h)
        new_w = tw - frame.x - right_margin
        new_h = th - frame.y - bottom_margin
        if new_w > 0.0 and new_h > 0.0:
            adjusted.append(Rect(frame.x, frame.y, new_w, new_h))
    return tuple(adjusted)


def _parse_frames(raw_frames: tuple[tuple[float, float, float, float], ...]) -> tuple[Rect, ...]:
    parsed: list[Rect] = []
    for entry in raw_frames:
        if len(entry) != 4:
            continue
        fx, fy, fw, fh = entry
        if all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in (fx, fy, fw, fh)):
            if fw > 0.0 and fh > 0.0:
                parsed.append(Rect(float(fx), float(fy), float(fw), float(fh)))
    return tuple(parsed)


def _build_request(doc: Document, graph: Graph) -> RenderRequest | None:
    project = doc.projects.get(graph.project)
    if project is None:
        return None
    return RenderRequest(
        item_id=graph.id,
        project=project,
        width=graph.w,
        height=graph.h,
        font_pt=graph.font_pt,
        font=graph.font,
    )


@dataclass(frozen=True)
class _ItemRenderState:
    visual: GraphVisual
    source_size: tuple[float, float] | None
    frames: tuple[Rect, ...]
    last_request: RenderRequest | None
    project_id: Id
    cache_key: RenderKey | None


class GraphController(QObject):
    """GraphRenderer と PageCanvasView の間に立ち、非同期描画と 256 MB キャッシュを管理する。"""

    visuals_updated = Signal()
    versions_mixed = Signal(str, str)  # 今描いた Graphica の版、ほかのグラフを描いた版

    def __init__(
        self,
        renderer: GraphRenderer,
        view: PageCanvasView,
        *,
        cache_max_bytes: int = DEFAULT_CACHE_MAX_BYTES,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._renderer = renderer
        self._view = view
        self._cache = GraphRenderCache(max_bytes=cache_max_bytes)
        self._document: Document | None = None
        self._page_id: Id | None = None
        self._generation = 0
        self._next_token = 1
        self._in_sync = False
        self._closed = False
        self._pending: dict[Id, tuple[int, RenderRequest]] = {}
        self._item_states: dict[Id, _ItemRenderState] = {}
        self._kept: dict[RenderKey, KeptRender] = {}  # ファイルに入れる絵。画面用のキャッシュと違い、使っている間は捨てない
        self._last: dict[Id, RenderKey] = {}  # 要素ごとの、最後に描けた絵
        self._still: dict[RenderKey, GraphVisual] = {}  # 一覧用の小さな絵
        self._told_version = ""

        self._renderer.rendered.connect(self._on_rendered)
        self._renderer.failed.connect(self._on_failed)
        self._renderer.pdf_ready.connect(self._on_pdf)
        self._view.set_graph_providers(self.visual_for, self.frames_for_page)

    @property
    def renderer(self) -> GraphRenderer:
        return self._renderer

    @property
    def cache(self) -> GraphRenderCache:
        return self._cache

    @property
    def pending_item_ids(self) -> frozenset[Id]:
        return frozenset(self._pending)

    def visual_for(self, item_id: Id) -> GraphVisual | None:
        """要素 ID に対応する現在の表示状態(絵・待機・エラー)を返す。"""
        state = self._item_states.get(item_id)
        return state.visual if state is not None else None

    def still_visual(self, doc: Document, graph: Graph) -> GraphVisual | None:
        """一覧の小さな絵に使う、もうある絵。見えていないシートのグラフでも、新しく描くことは頼まない。"""
        page = self._current_page()
        if page is not None and any(i.id == graph.id for i in page.items):
            return self.visual_for(graph.id)
        if (render := self._kept_of(doc, graph)) is None:
            return None
        if (visual := self._still.get(render.key)) is None:
            image = QImage()
            if not image.loadFromData(render.image, "PNG") or image.isNull():
                return None
            token, self._next_token = self._next_token, self._next_token + 1
            small = image.scaledToWidth(min(image.width(), _STILL_PX), Qt.TransformationMode.SmoothTransformation)
            visual = self._still[render.key] = GraphVisual(image=small, token=token)
            self._still = {key: v for key, v in self._still.items() if key in self._kept}
        return visual

    def error_for(self, item_id: Id) -> str | None:
        """要素 ID の直近エラー理由を返す。正常時は None。"""
        state = self._item_states.get(item_id)
        return state.visual.error if state is not None else None

    def frames_for_page(self, page: Page) -> dict[Id, tuple[Rect, ...]]:
        """ページ内の各グラフの軸の枠(グラフ左上からの相対 Rect)を返す。未描画のグラフは含めない。"""
        result: dict[Id, tuple[Rect, ...]] = {}
        for item in page.items:
            if not isinstance(item, Graph) or item.hidden:
                continue
            state = self._item_states.get(item.id)
            if state is None or not state.frames or state.source_size is None:
                continue
            adjusted = adjust_frames_for_size(state.frames, state.source_size, (item.w, item.h))
            if adjusted:
                result[item.id] = adjusted
        return result

    def reset(self, kept: Iterable[KeptRender] = ()) -> None:
        """別の図を開いた・新規作成したときに進行中の頼みと表示状態をリセットする。kept は、ファイルに入っていた絵。"""
        self._generation += 1
        self._kept, self._last, self._still, self._told_version = {}, {}, {}, ""
        for render in kept:
            self._kept[render.key] = render
            self._last[render.item] = render.key
        self._pending.clear()
        self._item_states.clear()

    def shutdown(self) -> None:
        """窓を閉じるときに以後の非同期返事をすべて無視するよう停止する。"""
        if self._closed:
            return
        self._closed = True
        self._pending.clear()
        for signal, slot in ((self._renderer.rendered, self._on_rendered), (self._renderer.failed, self._on_failed),
                             (self._renderer.pdf_ready, self._on_pdf)):
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass

    def kept_for(self, doc: Document) -> tuple[KeptRender, ...]:
        """doc と一緒に保存する絵。今の大きさの絵がまだ無ければ、同じグラフの最後の絵。"""
        found: list[KeptRender] = []
        for page in doc.pages:
            for item in page.items:
                if isinstance(item, Graph) and (render := self._kept_of(doc, item)) is not None:
                    found.append(replace(render, item=item.id))
        return tuple(found)

    def exact_kept(self, doc: Document, graph: Graph) -> KeptRender | None:
        """graph の今の中身・大きさ・文字の大きさ・書体とぴったり同じ鍵の絵だけを返す。"""
        request = _build_request(doc, graph)
        if request is None:
            return None
        return self._kept.get(make_cache_key(request))

    def _kept_of(self, doc: Document, graph: Graph) -> KeptRender | None:
        request = _build_request(doc, graph)
        if request is None:
            return None
        if (render := self._kept.get(make_cache_key(request))) is not None:
            return render
        last = self._kept.get(self._last[graph.id]) if graph.id in self._last else None
        return last if last is not None and last.key[0] == project_digest(request.project) else None

    def _forget_unused(self, doc: Document) -> None:
        """大きさを何度も変えても、古い絵がたまり続けないようにする。"""
        graphs = [item for page in doc.pages for item in page.items if isinstance(item, Graph)]
        if len(self._kept) > 2 * len(graphs) + 20:
            self._kept = {render.key: render for g in graphs if (render := self._kept_of(doc, g)) is not None}

    def _show_kept(self, req: RenderRequest, render: KeptRender) -> CachedGraphRender | None:
        """ファイルに入っていた絵を、画面用にする。読めない絵は忘れて、描き直す。"""
        image = QImage()
        if not image.loadFromData(render.image, "PNG") or image.isNull():
            self._kept.pop(render.key, None)
            return None
        result = RenderResult(req, render.image, render.pdf, render.frames, render.notice, render.graphica)
        token, self._next_token = self._next_token, self._next_token + 1
        size = len(render.image) + int(image.sizeInBytes())
        return CachedGraphRender(result=result, image=image, token=token, frames=_parse_frames(render.frames), size_bytes=size)

    def _on_pdf(self, request: object, pdf: bytes) -> None:
        if self._closed or not isinstance(request, RenderRequest):
            return
        key = make_cache_key(request)
        if (render := self._kept.get(key)) is not None:
            self._kept[key] = replace(render, pdf=bytes(pdf))

    def _current_page(self) -> Page | None:
        if self._document is None or self._page_id is None:
            return None
        return next((p for p in self._document.pages if p.id == self._page_id), None)

    def _visible_protected_keys(self) -> set[RenderKey]:
        page = self._current_page()
        if page is None or self._document is None:
            return set()
        keys: set[RenderKey] = set()
        for item in page.items:
            if not isinstance(item, Graph) or item.hidden:
                continue
            req = _build_request(self._document, item)
            if req is not None:
                keys.add(make_cache_key(req))
            state = self._item_states.get(item.id)
            if state is not None and state.cache_key is not None:
                keys.add(state.cache_key)
        return keys

    def sync_page(self, doc: Document, page_id: Id) -> None:
        """確定した Document と表示ページに合わせて、キャッシュ反映と必要な描画依頼だけを行う。"""
        if self._closed:
            return
        self._document = doc
        self._page_id = page_id
        page = self._current_page()
        if page is None:
            self._pending.clear()
            self._item_states.clear()
            return

        visible_graphs = [item for item in page.items if isinstance(item, Graph) and not item.hidden]
        visible_ids = {item.id for item in visible_graphs}
        for stale_id in [iid for iid in self._pending if iid not in visible_ids]:
            self._pending.pop(stale_id, None)
        for stale_id in [iid for iid in self._item_states if iid not in visible_ids]:
            self._item_states.pop(stale_id, None)

        to_request: list[RenderRequest] = []
        for graph in visible_graphs:
            req = _build_request(doc, graph)
            if req is None:
                continue
            key = make_cache_key(req)
            cached = self._cache.get(key)
            if cached is None and key in self._kept and (cached := self._show_kept(req, self._kept[key])) is not None:
                self._cache.put(key, cached, protected_keys=self._visible_protected_keys() | {key})
            if cached is not None:
                if key in self._kept:
                    self._last[graph.id] = key
                self._pending.pop(graph.id, None)
                self._item_states[graph.id] = _ItemRenderState(
                    visual=GraphVisual(image=cached.image, token=cached.token, notice=cached.result.notice),
                    source_size=(req.width, req.height),
                    frames=cached.frames,
                    last_request=req,
                    project_id=graph.project,
                    cache_key=key,
                )
                continue

            pending_entry = self._pending.get(graph.id)
            if pending_entry is not None and pending_entry == (self._generation, req):
                continue

            prev = self._item_states.get(graph.id)
            if prev is not None and prev.visual.error is not None and prev.last_request == req:
                # 同じ頼みで失敗した直後に位置だけ動かしても、無駄に頼み直さない。
                continue

            if prev is not None and prev.project_id == graph.project and prev.visual.image is not None:
                visual = GraphVisual(image=prev.visual.image, token=prev.visual.token, pending=True, error=None)
                source_size, frames, keep_key = prev.source_size, prev.frames, prev.cache_key
            elif prev is None and (old := self._kept_of(doc, graph)) is not None and (shown := self._show_kept(req, old)) is not None:
                visual = GraphVisual(image=shown.image, token=shown.token, pending=True)
                source_size, frames, keep_key = (old.key[1], old.key[2]), shown.frames, None
            else:
                visual = GraphVisual(image=None, token=0, pending=True, error=None)
                source_size, frames, keep_key = None, (), None

            if req.project.removed:
                visual = replace(visual, pending=False, error=NO_DATA)
            self._item_states[graph.id] = _ItemRenderState(
                visual=visual,
                source_size=source_size,
                frames=frames,
                last_request=req,
                project_id=graph.project,
                cache_key=keep_key,
            )
            if req.project.removed:
                self._pending.pop(graph.id, None)
                continue
            self._pending[graph.id] = (self._generation, req)
            to_request.append(req)

        self._cache.evict_unused(self._visible_protected_keys())
        self._forget_unused(doc)

        if to_request:
            self._in_sync = True
            try:
                for req in to_request:
                    if self._closed:
                        break
                    self._renderer.request(req)
            finally:
                self._in_sync = False

    def _accept_pending(self, req: RenderRequest) -> bool:
        if self._closed or self._document is None:
            return False
        pending_entry = self._pending.get(req.item_id)
        if pending_entry is None or pending_entry != (self._generation, req):
            return False
        page = self._current_page()
        if page is None:
            self._pending.pop(req.item_id, None)
            return False
        graph = next((i for i in page.items if i.id == req.item_id and isinstance(i, Graph) and not i.hidden), None)
        if graph is None or _build_request(self._document, graph) != req:
            self._pending.pop(req.item_id, None)
            return False
        self._pending.pop(req.item_id, None)
        return True

    def _on_rendered(self, result: object) -> None:
        if not isinstance(result, RenderResult) or not isinstance(result.request, RenderRequest):
            return
        req = result.request
        if not self._accept_pending(req):
            return

        image = QImage()
        if not result.image or not image.loadFromData(result.image, "PNG") or image.isNull():
            self._apply_failure(req, "グラフの絵を読み込めませんでした。")
            return

        frames = _parse_frames(result.frames)
        token = self._next_token
        self._next_token += 1
        raw_bytes = len(result.image) + (len(result.pdf) if result.pdf is not None else 0)
        size_bytes = raw_bytes + int(image.sizeInBytes())
        key = make_cache_key(req)
        entry = CachedGraphRender(result=result, image=image, token=token, frames=frames, size_bytes=size_bytes)
        self._item_states[req.item_id] = _ItemRenderState(
            visual=GraphVisual(image=image, token=token, notice=result.notice),
            source_size=(req.width, req.height),
            frames=frames,
            last_request=req,
            project_id=req.project.id,
            cache_key=key,
        )
        self._cache.put(key, entry, protected_keys=self._visible_protected_keys() | {key})
        self._kept[key] = KeptRender(req.item_id, key, result.graphica, result.frames, result.notice, result.image, result.pdf)
        self._last[req.item_id] = key
        if result.pdf is None:
            self._renderer.request_pdf(req)
        self._tell_mixed_versions(result.graphica)
        if not self._in_sync:
            self._view.refresh_graph_visuals()
            self.visuals_updated.emit()

    def _tell_mixed_versions(self, version: str) -> None:
        """開いただけでは描き直さないので、1つだけ新しい版の絵になることがある。"""
        if not version or version == self._told_version or self._document is None:
            return
        for render in self.kept_for(self._document):
            if render.graphica and render.graphica != version:
                self._told_version = version
                self.versions_mixed.emit(version, render.graphica)
                return

    def _on_failed(self, request: object, reason: str) -> None:
        if not isinstance(request, RenderRequest):
            return
        if not self._accept_pending(request):
            return
        self._apply_failure(request, reason)

    def _apply_failure(self, request: RenderRequest, reason: str) -> None:
        message = reason.strip() if isinstance(reason, str) and reason.strip() else "グラフを描けませんでした。"
        prev = self._item_states.get(request.item_id)
        if prev is not None and prev.project_id == request.project.id and prev.visual.image is not None:
            visual = GraphVisual(image=prev.visual.image, token=prev.visual.token, pending=False, error=message)
            source_size, frames, keep_key = prev.source_size, prev.frames, prev.cache_key
        else:
            visual = GraphVisual(image=None, token=0, pending=False, error=message)
            source_size, frames, keep_key = None, (), None
        self._item_states[request.item_id] = _ItemRenderState(
            visual=visual,
            source_size=source_size,
            frames=frames,
            last_request=request,
            project_id=request.project.id,
            cache_key=keep_key,
        )
        if not self._in_sync:
            self._view.refresh_graph_visuals()
            self.visuals_updated.emit()
