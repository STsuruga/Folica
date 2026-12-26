"""グラフと画像を、決まった並びに置き直す。"""

from __future__ import annotations

from dataclasses import replace

import pytest

from folica.model.document import Arrow, Box, Document, Graph, ImageFile, Page, Picture, Project, RichText, Run, Text, validate_document
from folica.model.geometry import item_bounds
from folica.model.numbering import number_page_graphs, order_graphs_for_numbering
from folica.model.templates import TEMPLATES, TemplateError, apply_template, cell_rects

BY_ID = {t.id: t for t in TEMPLATES}
RICH = RichText(((Run("説明"),),), "Arial", 10.0, "#000000", "left")


def _graph(name: str, x: float, y: float, w: float = 60.0, h: float = 45.0, **more) -> Graph:
    return Graph(name, name, x, y, w, h, "pr", font_pt=8.0, **more)


def _doc(*items, kind: str = "paper", size: tuple[float, float] = (180.0, 100.0)) -> Document:
    return Document(pages=(Page("p", "ページ", *size, kind, items),), projects={"pr": Project("pr", "x.gra", b"data")})


def _items(doc: Document) -> dict:
    return {i.id: i for i in doc.pages[0].items}


@pytest.mark.parametrize("template", TEMPLATES, ids=lambda t: t.id)
@pytest.mark.parametrize("kind, size", [("paper", (180.0, 100.0)), ("slide", (338.7, 190.5)), ("slide", (254.0, 190.5))])
def test_every_template_keeps_ratio_order_and_stays_apart(template, kind: str, size: tuple[float, float]) -> None:
    shapes = ((60.0, 45.0), (30.0, 60.0), (90.0, 20.0), (50.0, 50.0), (60.0, 45.0), (40.0, 60.0))
    graphs = [_graph(f"g{i}", 5.0 + i * 20, 5.0, w, h) for i, (w, h) in enumerate(shapes[: len(template.cells)])]
    made = apply_template(_doc(*graphs, kind=kind, size=size), "p", template)
    validate_document(made.document)
    items = _items(made.document)
    assert (made.placed, made.left_over) == (len(template.cells), 0)
    places = []
    for graph, cell in zip(graphs, cell_rects(template, made.document.pages[0]), strict=True):
        place = item_bounds(items[graph.id])
        assert place.w / place.h == pytest.approx(graph.w / graph.h)
        assert place.w == pytest.approx(cell.w) or place.h == pytest.approx(cell.h)
        assert cell.left - 1e-6 <= place.left and place.right <= cell.right + 1e-6
        assert place.top == pytest.approx(cell.top) and place.bottom <= cell.bottom + 1e-6
        assert place.right <= size[0] and place.bottom <= size[1]
        places.append(place)
    for i, a in enumerate(places):
        for b in places[i + 1:]:
            assert a.right <= b.left or b.right <= a.left or a.bottom <= b.top or b.bottom <= a.top
    assert [g.id for g in order_graphs_for_numbering(made.document.pages[0])] == [g.id for g in graphs]
    again = apply_template(made.document, "p", template).document
    assert again is made.document


def test_text_size_of_a_graph_stays() -> None:
    made = apply_template(_doc(_graph("a", 0, 0)), "p", BY_ID["h2"])
    assert _items(made.document)["a"].font_pt == 8.0


def test_missing_places_stay_empty_and_extra_ones_do_not_move() -> None:
    one = apply_template(_doc(_graph("a", 100, 50)), "p", BY_ID["g22"])
    assert (one.placed, one.left_over) == (1, 0) and _items(one.document)["a"].y == 6.0
    three = _doc(_graph("a", 0, 0), _graph("b", 70, 0), _graph("c", 100, 50))
    made = apply_template(three, "p", BY_ID["h2"])
    assert (made.placed, made.left_over) == (2, 1) and _items(made.document)["c"] == three.pages[0].items[2]


def test_pictures_join_and_hidden_or_locked_ones_stay() -> None:
    photo = Picture("i", "写真", 100.0, 5.0, 30.0, 30.0, ImageFile("x.png", b"data", 10, 10))
    hidden, locked = _graph("h", 1, 1, hidden=True), _graph("k", 2, 60, locked=True)
    doc = _doc(_graph("a", 5, 5), photo, hidden, locked)
    made = apply_template(doc, "p", BY_ID["h2"])
    items = _items(made.document)
    assert (made.placed, made.locked) == (2, 1) and items["h"] == hidden and items["k"] == locked
    assert items["i"].x > items["a"].x + items["a"].w and items["i"].w == pytest.approx(items["i"].h)


def test_a_group_moves_as_one() -> None:
    graph = _graph("a", 10, 10, group="g")
    mark = Box("m", "印", "rect", 20.0, 20.0, 6.0, 4.5, group="g")
    made = apply_template(_doc(graph, mark), "p", BY_ID["v2"])
    items = _items(made.document)
    factor = items["a"].w / 60.0
    assert made.placed == 1 and not made.others
    assert (items["m"].x - items["a"].x, items["m"].w) == pytest.approx((10 * factor, 6 * factor))
    locked = _doc(graph, replace(mark, locked=True))
    with pytest.raises(TemplateError, match="動かないように"):
        apply_template(locked, "p", BY_ID["v2"])


def test_numbers_follow_their_graph_and_other_text_stays() -> None:
    note = Text("n", "文字", 5.0, 90.0, RICH)
    arrow = Arrow("r", "矢印", 1.0, 1.0, 9.0, 9.0)
    doc = number_page_graphs(_doc(_graph("a", 5, 20), _graph("b", 80, 20), note, arrow), "p")
    assert doc is not None
    made = apply_template(doc, "p", BY_ID["v2"])
    items = _items(made.document)
    numbers = [i for i in made.document.pages[0].items if isinstance(i, Text) and i.number]
    assert [(n.x, n.y) for n in numbers] == [pytest.approx((items[g].x + 1.0, items[g].y - 4.5)) for g in "ab"]
    assert items["n"] == note and items["r"] == arrow and made.others
    again = number_page_graphs(made.document, "p")
    assert again is not None
    fresh = [i for i in again.pages[0].items if isinstance(i, Text) and i.number]
    assert [(n.x, n.y, n.text) for n in fresh] == [(pytest.approx(n.x), pytest.approx(n.y), n.text) for n in numbers]


def test_reasons_when_nothing_can_be_arranged() -> None:
    with pytest.raises(TemplateError, match="グラフか画像を置いて"):
        apply_template(_doc(Text("n", "文字", 5.0, 90.0, RICH)), "p", BY_ID["h2"])
    with pytest.raises(TemplateError, match="ページが小さくて"):
        apply_template(_doc(_graph("a", 0, 0), size=(20.0, 12.0)), "p", BY_ID["g32"])
