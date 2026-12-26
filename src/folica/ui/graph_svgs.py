"""PowerPoint に渡すグラフの SVG を、描く役に頼んで集める。"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable, Sequence

from PySide6.QtCore import QObject, Signal

from folica.model.document import Document, Graph, Id
from folica.model.renders import RenderKey, render_key
from folica.render.base import NO_DATA, GraphRenderer, RenderRequest, SvgResult

SvgKey = tuple[Id, bool]  # グラフの id と、文字を形にしたか
CACHE_BYTES = 64 * 1024 * 1024


class GraphSvgs(QObject):
    """一度に1回分だけ集める。1つでも描けなければ、全部やめて failed を送る。"""

    progress = Signal(int, int)  # できた数、全部の数
    finished = Signal(object, object)  # {SvgKey: bytes}、((グラフの名前, 知らせ), ...)
    failed = Signal(str)  # そのまま画面に出せる文

    def __init__(self, renderer: Callable[[], GraphRenderer], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._find_renderer = renderer
        self._renderer: GraphRenderer | None = None
        self._wanted: dict[tuple[RenderKey, bool], list[Graph]] = {}
        self._got: dict[SvgKey, bytes] = {}
        self._notices: dict[Id, tuple[str, str]] = {}
        self._total = 0
        self._cache: OrderedDict[tuple[RenderKey, bool], tuple[bytes, str | None]] = OrderedDict()

    @property
    def is_waiting(self) -> bool:
        return self._renderer is not None

    def collect(self, doc: Document, graphs: Sequence[tuple[Graph, bool]]) -> None:
        """doc の中のグラフを集める。全部覚えていれば、戻る前に finished を送る。"""
        self.cancel()
        self._got, self._notices, self._wanted = {}, {}, {}
        requests: dict[tuple[RenderKey, bool], RenderRequest] = {}
        for graph, as_shapes in dict.fromkeys(graphs):
            project = doc.projects.get(graph.project)
            if project is None:
                self.failed.emit(f"「{graph.name}」のデータが見つかりません。グラフを置き直してください。")
                return
            if project.removed:
                self.failed.emit(f"「{graph.name}」を描けませんでした。{NO_DATA}")
                return
            key = (render_key(project, graph.w, graph.h, graph.font_pt, graph.font), as_shapes)
            self._wanted.setdefault(key, []).append(graph)
            requests[key] = RenderRequest(graph.id, project, graph.w, graph.h, graph.font_pt, graph.font)
        self._total = sum(len(same) for same in self._wanted.values())
        for key in [k for k in self._wanted if k in self._cache]:
            self._cache.move_to_end(key)
            self._take(key, *self._cache[key])
        if not self._wanted:
            self._finish()
            return
        renderer = self._renderer = self._find_renderer()
        renderer.svg_done.connect(self._on_done)
        self.progress.emit(len(self._got), self._total)
        for key in list(self._wanted):
            if self._renderer is not renderer:
                return
            renderer.request_svg(requests[key], key[1])

    def cancel(self) -> None:
        """集めるのをやめる。何も送らない。"""
        renderer, self._renderer = self._renderer, None
        if renderer is not None:
            renderer.svg_done.disconnect(self._on_done)
            renderer.cancel_svgs()

    def _take(self, key: tuple[RenderKey, bool], data: bytes, notice: str | None) -> None:
        for graph in self._wanted.pop(key):
            self._got[graph.id, key[1]] = data
            if notice is not None:
                self._notices[graph.id] = (graph.name, notice)

    def _finish(self) -> None:
        self.finished.emit(dict(self._got), tuple(self._notices.values()))

    def _on_done(self, result: SvgResult) -> None:
        request = result.request
        key = (render_key(request.project, request.width, request.height, request.font_pt, request.font), result.as_shapes)
        if key not in self._wanted:
            return
        if not result.data:
            name = self._wanted[key][0].name
            self.cancel()
            self.failed.emit(f"「{name}」を描けませんでした。{result.reason}")
            return
        self._remember(key, result.data, result.notice)
        self._take(key, result.data, result.notice)
        self.progress.emit(len(self._got), self._total)
        if not self._wanted and self._renderer is not None:
            self.cancel()
            self._finish()

    def _remember(self, key: tuple[RenderKey, bool], data: bytes, notice: str | None) -> None:
        self._cache[key] = (data, notice)
        while len(self._cache) > 1 and sum(len(d) for d, _ in self._cache.values()) > CACHE_BYTES:
            self._cache.popitem(last=False)
