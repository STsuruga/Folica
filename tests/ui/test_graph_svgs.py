"""PowerPoint に渡す SVG を集める。"""

from __future__ import annotations

import pytest

from folica.model.document import Document, Graph, Page, Project
from folica.render.base import GraphRenderer, RenderRequest, SvgResult
from folica.ui.graph_svgs import GraphSvgs


class _Renderer(GraphRenderer):
    def __init__(self) -> None:
        super().__init__()
        self.asked: list[tuple[RenderRequest, bool]] = []
        self.cancelled = 0

    def request_svg(self, request: RenderRequest, as_shapes: bool) -> None:
        self.asked.append((request, as_shapes))

    def cancel_svgs(self) -> None:
        self.cancelled += 1

    def answer(self, index: int = 0, data: bytes | None = None, reason: str = "", notice: str | None = None) -> None:
        request, as_shapes = self.asked.pop(index)
        body = f"{request.width:g} {as_shapes}".encode() if data is None else data
        self.svg_done.emit(SvgResult(request, as_shapes, body, reason, notice))


def _graph(item: str, w: float = 50.0) -> Graph:
    return Graph(id=item, name=f"図{item}", x=0.0, y=0.0, w=w, h=40.0, project="j")


@pytest.fixture
def case(qapp):
    renderer = _Renderer()
    svgs = GraphSvgs(lambda: renderer)
    said: list[tuple] = []
    svgs.finished.connect(lambda got, notices: said.append(("ok", got, notices)))
    svgs.failed.connect(lambda text: said.append(("no", text)))
    svgs.progress.connect(lambda done, total: said.append((done, total)))
    return renderer, svgs, said


def _doc(*graphs: Graph, data: bytes = b"one") -> Document:
    return Document(pages=(Page(id="p", name="1", width=200.0, height=100.0, items=graphs),), projects={"j": Project("j", "a.gra", data)})


def test_same_drawing_is_asked_once_and_remembered(case) -> None:
    renderer, svgs, said = case
    a, b, c = _graph("a"), _graph("b"), _graph("c", 60.0)
    svgs.collect(_doc(a, b, c), [(a, False), (b, False), (c, False), (a, True)])
    assert len(renderer.asked) == 3
    renderer.answer(1)
    renderer.answer(0, notice="□")
    renderer.answer(0)
    got = {("a", False): b"50 False", ("b", False): b"50 False", ("c", False): b"60 False", ("a", True): b"50 True"}
    assert said == [(0, 4), (1, 4), (3, 4), (4, 4), ("ok", got, (("図a", "□"), ("図b", "□")))]
    said.clear()
    svgs.collect(_doc(a), [(a, False)])
    assert not renderer.asked and said == [("ok", {("a", False): b"50 False"}, (("図a", "□"),))]
    svgs.collect(_doc(a, data=b"two"), [(a, False)])
    assert len(renderer.asked) == 1, "中身が変われば、描き直す"


def test_one_failure_stops_everything_and_late_answers_are_ignored(case) -> None:
    renderer, svgs, said = case
    a, c = _graph("a"), _graph("c", 60.0)
    svgs.collect(_doc(a, c), [(a, False), (c, False)])
    renderer.answer(0, b"", "小さすぎます。")
    renderer.answer(0)
    assert said == [(0, 2), ("no", "「図a」を描けませんでした。小さすぎます。")]
    assert renderer.cancelled == 1 and not svgs.is_waiting


def test_cancel_is_quiet_and_a_plain_renderer_fails_at_once(case) -> None:
    renderer, svgs, said = case
    a = _graph("a")
    svgs.collect(_doc(a), [(a, False)])
    svgs.cancel()
    renderer.answer()
    assert said == [(0, 1)]
    plain = GraphSvgs(GraphRenderer)
    plain.failed.connect(said.append)
    plain.collect(_doc(a), [(a, False)])
    assert "図a" in said[-1] and not plain.is_waiting
