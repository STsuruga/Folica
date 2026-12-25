from types import SimpleNamespace

import pytest
from fake_office import GROUP, Deck, List, Shape, Slide, connector, effect, snapshot
from replace_cases import MARK, SVGS, H, W, nested, old_graph, page

from folica.model import document as dm
from folica.model.geometry import PT_TO_MM
from folica.powerpoint.fit import Frame, fit, near
from folica.powerpoint.output import PowerPointError
from folica.powerpoint.replace import find_graphs, replace_graphs
from folica.powerpoint.slide_graphs import mark_in

# 置く所


def test_fit_keeps_the_frame_when_the_ratio_is_the_same():
    old = Frame(10, 20, 200, 100, 30)
    assert fit(old, 100, 50) == (old, False)
    assert fit(old, 100, 50.1) == (old, False)


@pytest.mark.parametrize("rotation", [0, 30, 90, 200])
def test_fit_keeps_the_visible_corner_and_the_width(rotation):
    from math import cos, radians, sin

    def corner(f):
        a, x, y = radians(f.rotation), -f.width / 2, -f.height / 2
        return f.left - x + x * cos(a) - y * sin(a), f.top - y + x * sin(a) + y * cos(a)

    old = Frame(10, 20, 200, 100, rotation)
    new, changed = fit(old, 100, 100)
    assert changed and (new.width, new.height, new.rotation) == (200, 200, rotation)
    assert corner(new) == pytest.approx(corner(old))
    if not rotation:
        assert (new.left, new.top) == (10, 20)


def test_near_knows_that_angles_go_around():
    assert near(Frame(0, 0, 1, 1, 359.99), Frame(0, 0, 1, 1, 0.01))
    assert not near(Frame(0, 0, 1, 1), Frame(0, 0.2, 1, 1))


def test_mark_is_read_only_at_the_end_of_the_name():
    marks = {"ABC": 0}
    assert mark_in("グラフ [ABC]", marks) == mark_in("結果 [1] [ABC]", marks) == mark_in("[ABC]", marks) == "ABC"
    assert [mark_in(n, marks) for n in ("グラフ [ABC] 2", "グラフ [ABD]", "ABC", "ABC]", "")] == [None] * 5


# 探す


def test_find_lists_every_place(office):
    copied = Shape("まとまり", kind=GROUP, children=[Shape("札"), old_graph("g1", 5, 5)])
    office(
        Deck("a.pptx", Slide(Shape("題名")), Slide(old_graph("g1"), old_graph("g2", picture=True))),
        Deck("b.pptx", Slide(copied, old_graph("別のファイルのグラフ"))),
    )
    found = find_graphs(page("g1", "g2")).found
    seen = [(f.deck_name, f.slide_number, f.graph_id, f.as_picture, f.in_group, f.blocked) for f in found]
    assert seen == [("a.pptx", 2, "g1", False, False, None), ("a.pptx", 2, "g2", True, False, None), ("b.pptx", 1, "g1", False, True, None)]
    assert (found[0].x, found[0].y, found[0].w, found[0].h) == pytest.approx((100 * PT_TO_MM, 60 * PT_TO_MM, W, H))
    assert all("直しは消えます" in f.warnings[0] for f in found)
    assert [f.graph_id for f in find_graphs(page("g1", "g2"), {"g2"}).found] == ["g2"]


def test_size_does_not_include_text_outside_the_graph(office):
    office(Deck("a", Slide(old_graph(spill=80))))
    found = find_graphs(page()).found[0]
    assert found.w == pytest.approx(W) and len(found.warnings) == 1


def test_find_explains_when_there_is_nothing(office):
    office(Deck("a", Slide(Shape("題名"))))
    with pytest.raises(PowerPointError, match="見つかりません") as e:
        find_graphs(page())
    assert "保護" not in str(e.value)
    office(ProtectedViewWindows=List([object()]))
    with pytest.raises(PowerPointError, match="編集を有効にする"):
        find_graphs(page())
    with pytest.raises(PowerPointError, match="グラフがありません"):
        find_graphs(dm.Page("p", "p", 1.0, 1.0))


@pytest.mark.parametrize("more, reason", [({"ReadOnly": -1}, "読み取り専用"), ({"Final": True}, "最終版"), ({}, "スライドショー")])
def test_deck_that_cannot_be_changed(office, more, reason):
    slide = Slide(old_graph())
    deck = Deck("a", slide, **more)
    app = office(deck, Deck("b", Slide(old_graph())))
    if not more:
        app.SlideShowWindows.append(SimpleNamespace(Presentation=deck))
    found = find_graphs(page()).found
    assert reason in found[0].blocked and found[1].blocked is None
    before = snapshot(slide)
    result = replace_graphs(page(), SVGS, found)
    assert [f.target for f in result.failed] == [found[0]] and result.done == (found[1],) and snapshot(slide) == before


def test_show_that_started_after_searching(office):
    slide = Slide(old_graph())
    app = office(Deck("a", slide))
    found = find_graphs(page()).found
    app.SlideShowWindows.append(SimpleNamespace(Presentation=slide.deck))
    before = snapshot(slide)
    assert "スライドショー" in replace_graphs(page(), SVGS, found).failed[0].reason and snapshot(slide) == before


def test_warnings_before_replacing(office):
    graph, picture = old_graph(), old_graph("g2", picture=True)
    box = Shape("箱")
    picture.presses[0].Action = 8
    slide = Slide(graph, picture, box, connector("矢印", box, graph.children[1]))
    line = List([effect(graph, press=box)])
    slide.TimeLine.InteractiveSequences.append(line)
    line[0].Timing.TriggerShape = box
    app = office(Deck("a", slide))
    app.board.whole = False
    result = find_graphs(page("g1", "g2", h=H * 2))
    first, second = (" ".join(f.warnings) for f in result.found)
    assert "17.6 mm から 35.3 mm" in first and "矢印が 1 か所" in first and "押したら始まる動き" in first
    assert "マクロ" in second and "矢印" not in second and "押したら" not in second
    assert "貼り付けられなくなります" in result.notices[0]


def test_loose_graph_is_not_replaced(office):
    office(Deck("a", Slide(Shape(f"patch_1 [{MARK}]", 0, 0, 100, 50))))
    assert "ばらばら" in find_graphs(page()).found[0].blocked


@pytest.mark.parametrize("change", [{"Rotation": 5.0}, {"HorizontalFlip": -1}, {"VerticalFlip": -1}])
def test_turned_group_is_known_before_replacing(office, change):
    slide = nested()
    vars(slide.Shapes[1]).update(change)
    office(Deck("a", slide))
    assert "まとまりを解除してから" in find_graphs(page()).found[0].blocked
