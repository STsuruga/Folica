import io
import sys
from types import SimpleNamespace

import pytest
from fake_office import GRAPHIC, GROUP, ComError, Deck, Effect, Joints, List, Shape, Shapes, Slide, connector, effect, snapshot
from helpers import svg
from PIL import Image
from replace_cases import LINE, MARK, SVGS, nested, old_graph, page

from folica.model.geometry import PT_TO_MM
from folica.powerpoint import clipboard
from folica.powerpoint.output import PowerPointError
from folica.powerpoint.replace import find_graphs, replace_graphs


def names(slide):
    return [s.Name for s in slide.Shapes]


def leaf_names(shape):
    return [leaf.Name for leaf in shape.GroupItems]


# 替える


def test_only_the_graph_changes(office):
    graph = old_graph(left=30, top=40, width=200, height=100)
    graph.AlternativeText, graph.Name, graph.Rotation = "説明", f"結果の図 [{MARK}]", 0
    front, back = Shape("手前", 5, 5), Shape("奥", 1, 1)
    slide = Slide(back, graph, front, old_graph("g2"))
    main = slide.TimeLine.MainSequence
    for shape, kind in ((front, 1), (graph, 2), (back, 3), (graph, 4)):
        main.append(effect(shape, kind=kind))
    app = office(Deck("a", slide))
    others = [snapshot(slide)[0][i] for i in (0, 2, 3)]
    result = replace_graphs(page("g1", "g2"), SVGS, find_graphs(page("g1", "g2"), {"g1"}).found)
    assert len(result.done) == 1 and not result.failed and not result.notices
    new = slide.Shapes[1]
    assert new is not graph and leaf_names(new)[-1] == "line_new"
    assert new.children[0].frame == pytest.approx([30, 40, 200, 100])
    assert (new.Name, new.AlternativeText) == (f"結果の図 [{MARK}]", "説明")
    assert [snapshot(slide)[0][i] for i in (0, 2, 3)] == others
    assert [(e.Shape, e.EffectType) for e in main] == [(front, 1), (new, 2), (back, 3), (new, 4)]
    assert app.undo_entries == 1 and app.board.back == [(app.board.kept, 1)]


def test_other_ratio_keeps_the_left_top_and_width(office):
    slide = Slide(old_graph(left=30, top=40, width=200, height=100))
    office(Deck("a", slide), size=(100, 80), spill=60)
    wide = page(h=80 * PT_TO_MM)
    drawn = {"g1": svg(LINE, 'width="100pt" height="80pt" viewBox="0 0 100 80"')}
    found = find_graphs(wide).found
    result = replace_graphs(wide, drawn, found)
    assert slide.Shapes[0].children[0].frame == pytest.approx([30, 40, 200, 160])
    assert [n.message for n in result.notices] == [found[0].warnings[1]]


def shape_tree(shape):
    return shape.Name, shape.AlternativeText, [shape_tree(c) for c in shape.children]


def test_graph_in_a_group(office):
    slide = nested()
    office(Deck("a", slide))
    outer = slide.Shapes[1]
    before = [(leaf.Name, list(leaf.frame)) for leaf in outer.leaves()]
    order = names(slide)
    result = replace_graphs(page(), SVGS, find_graphs(page()).found)
    assert not result.failed and len(result.done) == 1 and not result.notices
    new = slide.Shapes[1]
    assert new is not outer and names(slide) == order
    patch, text = (f"patch_1 [{MARK}]", "", []), ("text_1", "", [])
    graph = (f"グラフ [{MARK}]", "", [patch, text, ("line_new", "", [])])
    inner = ("内", "内の説明", [("ラベル", "", []), graph, ("中の矢印", "", [])])
    assert shape_tree(new) == ("外", "外の説明", [("札", "", []), inner, ("丸", "", [])])
    after = [(leaf.Name, pytest.approx(leaf.frame)) for leaf in new.leaves() if leaf.Name != "line_new"]
    assert before == after
    tag, inside, dot = new.children
    assert inside.children[2].ConnectorFormat.EndConnectedShape is dot
    assert slide.Shapes[3].ConnectorFormat.EndConnectedShape is tag and slide.Shapes[3].ConnectorFormat.EndConnectionSite == 3
    assert [(e.Shape, e.EffectType) for e in slide.TimeLine.MainSequence] == [(new, 5)]


def test_automatic_names_do_not_change(office):
    slide = Slide(Shape("Group 1", kind=GROUP, children=[Shape("Group 2"), old_graph()]))
    office(Deck("a", slide))
    assert replace_graphs(page(), SVGS, find_graphs(page()).found).done
    assert slide.Shapes[0].Name == "Group 1" and slide.Shapes[0].children[0].Name == "Group 2"


def test_picture_in_a_group_and_alone(office):
    box = Shape("箱")
    alone, inside = old_graph(picture=True), old_graph("g2", picture=True)
    alone.presses[0].Hyperlink.Address = "https://example.com/a"
    slide = Slide(alone, box, connector("矢印", box, alone), Shape("まとまり", kind=GROUP, children=[Shape("札"), inside]))
    office(Deck("a", slide))
    preview = {"g1": png(), "g2": png()}
    result = replace_graphs(page("g1", "g2"), SVGS, find_graphs(page("g1", "g2")).found, previews=preview)
    assert len(result.done) == 2 and not result.failed
    new = slide.Shapes[0]
    assert new is not alone and new.Type == GRAPHIC and new.ActionSettings(1).Hyperlink.Address == "https://example.com/a"
    assert slide.Shapes[2].ConnectorFormat.EndConnectedShape is new
    twin = slide.Shapes[3].children[1]
    assert twin is not inside and twin.Type == GRAPHIC and twin.frame == pytest.approx(inside.frame)


def png():
    out = io.BytesIO()
    Image.new("RGB", (4, 2)).save(out, "PNG")
    return out.getvalue()


def turned(slide):
    slide.Shapes[1].children[1].Rotation = 10


def shadowed(slide):
    slide.Shapes[1].leaves()[2].Shadow.Visible = -1


def tied_outside(slide):
    slide.Shapes[1].children[1].children[2].ConnectorFormat.EndConnect(slide.Shapes[2], 1)


def tied_to_the_graph(slide):
    inner = slide.Shapes[1].children[1]
    inner.children[2].ConnectorFormat.EndConnect(inner.children[1].children[1], 1)


def without_its_own_group(slide):
    inner = slide.Shapes[1].children[1]
    parts = inner.children.pop(1).children
    for part in parts:
        part.parent = inner
    inner.children[1:1] = parts


@pytest.mark.parametrize("spoil", [turned, shadowed, tied_outside, tied_to_the_graph, without_its_own_group])
def test_group_that_cannot_be_rebuilt_is_not_touched(office, spoil):
    slide = nested()
    spoil(slide)
    office(Deck("a", slide))
    before = snapshot(slide)
    result = replace_graphs(page(), SVGS, find_graphs(page()).found)
    assert not result.done and "まとまりを解除してから" in result.failed[0].reason
    assert snapshot(slide) == before


def alone():
    graph = old_graph(left=30, top=40, width=200, height=100)
    slide = Slide(Shape("奥"), graph, Shape("手前"), Shape("もっと手前"))
    slide.TimeLine.MainSequence.append(effect(graph))
    return slide


def picture_alone():
    slide, picture = alone(), old_graph(picture=True)
    slide.add(picture)
    slide.Shapes[1].Delete()
    slide.add(connector("矢印", slide.Shapes[0], picture))
    slide.add(Shape("いちばん手前"))
    return slide


@pytest.mark.parametrize("make", [alone, picture_alone, nested])
@pytest.mark.parametrize("busy", [False, True])
def test_failure_at_any_step_leaves_the_slide_as_it_was(office, monkeypatch, make, busy):
    """PowerPoint への頼みごとを、1つ目、2つ目、…と順に失敗させる。"""
    steps = SimpleNamespace(count=0, fail_at=0, log=[])

    def watched(owner, name):
        real = getattr(owner, name)

        def call(self, *args):
            steps.count += 1
            if steps.count == steps.fail_at:
                steps.log.append(name)
                raise ComError(-2147418111 if busy else -2147467259)
            return real(self, *args)

        monkeypatch.setattr(owner, name, call)

    for name in ("Delete", "Duplicate", "Ungroup", "ZOrder", "PickupAnimation", "ApplyAnimation", "_change"):
        watched(Shape, name)
    watched(Shapes, "Paste")
    watched(Shapes, "Range")
    watched(Effect, "MoveTo")
    watched(Joints, "BeginConnect")
    watched(Joints, "EndConnect")
    for fail_at in range(1, 200):
        steps.fail_at = 0
        slide = make()
        app = office(Deck("a", slide))
        found = find_graphs(page()).found
        before = snapshot(slide)
        steps.count, steps.fail_at = 0, fail_at
        result = replace_graphs(page(), SVGS, found, previews={"g1": png()})
        assert len(app.board.back) <= 1
        if result.done:
            break
        assert snapshot(slide) == before, steps.log
        assert ("返事をしません" if busy else "元のまま") in result.failed[0].reason
    assert fail_at > 8 and "Delete" in steps.log and "Paste" in steps.log


def test_cleaning_up_can_fail_too(office, monkeypatch):
    slide = alone()
    office(Deck("a", slide))
    found = find_graphs(page()).found

    def fail(*_args):
        raise ComError

    monkeypatch.setattr(Shape, "ZOrder", fail)
    monkeypatch.setattr(Shape, "Delete", fail)
    assert "元に戻す" in replace_graphs(page(), SVGS, found).failed[0].reason


def test_only_the_chosen_copy_changes(office):
    first, second = Slide(old_graph()), Slide(old_graph())
    app = office(Deck("a", first, second), Deck("b", Slide(old_graph())))
    found = find_graphs(page()).found
    assert len(found) == 3
    before = snapshot(first)
    assert replace_graphs(page(), SVGS, found[1:]).done == found[1:]
    assert snapshot(first) == before and app.undo_entries == 2 and app.board.count == 1


def test_one_failure_does_not_stop_the_others(office):
    slide = Slide(old_graph(), old_graph("g2"))
    office(Deck("a", slide))
    found = find_graphs(page("g1", "g2")).found
    slide.Shapes[0].Delete()
    result = replace_graphs(page("g1", "g2"), SVGS, found)
    assert result.done == (found[1],) and "もう一度探して" in result.failed[0].reason
    result = replace_graphs(page("g1", "g2"), {"g1": SVGS["g1"]}, find_graphs(page("g1", "g2")).found)
    assert not result.done and "絵がまだありません" in result.failed[0].reason
    result = replace_graphs(page("g2", hidden=True), SVGS, find_graphs(page("g2")).found)
    assert "隠れている" in result.failed[0].reason


def test_something_copied_in_the_middle_is_not_pasted(office, monkeypatch):
    first, second = Slide(old_graph()), Slide(old_graph())
    app = office(Deck("a", first, second))
    real = Shape.Delete

    def copy_then_delete(self):
        app.board.count += 1  # ユーザーが、ほかのものをコピーした
        real(self)

    found = find_graphs(page()).found
    before = snapshot(second)
    monkeypatch.setattr(Shape, "Delete", copy_then_delete)
    result = replace_graphs(page(), SVGS, found)
    assert result.done == found[:1] and "コピーされた" in result.failed[0].reason and snapshot(second) == before


def test_wrong_thing_from_the_clipboard_is_removed(office):
    slide = alone()
    app = office(Deck("a", slide))
    before, found = snapshot(slide), find_graphs(page()).found
    app.paste = lambda: Shape("ほかのもの")
    assert "元のまま" in replace_graphs(page(), SVGS, found).failed[0].reason and snapshot(slide) == before


def test_tells_when_the_clipboard_could_not_be_put_back(office):
    app = office(Deck("a", Slide(old_graph())))
    app.board.kept = clipboard.Kept({}, False)
    result = replace_graphs(page(), SVGS, find_graphs(page()).found)
    assert result.done and "コピーし直して" in result.notices[0].message


def test_effect_started_by_a_press_does_not_become_an_ordinary_one(office):
    graph, box = old_graph(), Shape("箱")
    slide = Slide(graph, box)
    slide.TimeLine.MainSequence.append(effect(graph, kind=3))
    slide.TimeLine.InteractiveSequences.append(List([effect(graph, kind=9, press=box)]))
    office(Deck("a", slide))
    assert replace_graphs(page(), SVGS, find_graphs(page()).found).done
    assert [(e.Shape, e.EffectType) for e in slide.TimeLine.MainSequence] == [(slide.Shapes[0], 3)]


def test_powerpoint_is_not_started(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    with pytest.raises(PowerPointError, match="Windows"):
        find_graphs(page())
