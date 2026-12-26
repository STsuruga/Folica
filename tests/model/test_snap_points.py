"""点・線の上・交点・同じ間隔への吸い付き。"""

from __future__ import annotations

import math

import pytest

from folica.model.align import (
    SnapGuide,
    compute_box_draw_snap,
    compute_move_snap,
    compute_point_snap,
    compute_resize_snap,
    grab_point,
)
from folica.model.document import Arrow, Box, Curve, Graph, Page, RichText, Run, Text
from folica.model.geometry import Rect
from folica.model.snap_points import GapMark, PointMark, SnapKinds, marks_of, near_snap, outline

SLANTED = Arrow("a", "線", x1=20.0, y1=20.0, x2=60.0, y2=40.0)
CROSSING = Arrow("c", "線", x1=20.0, y1=45.0, x2=60.0, y2=15.0)
BEND = Curve("v", "曲線", ((20.0, 60.0), (60.0, 60.0)), handles=((0.0, 0.0, 0.0, -30.0), (0.0, -30.0, 0.0, 0.0)))


def _page(*items, **size) -> Page:
    return Page("p", "図", size.get("width", 180.0), size.get("height", 100.0), items=items)


def _box(name: str, x: float, y: float, w: float = 20.0, h: float = 10.0, **more) -> Box:
    return Box(name, name, **({"kind": "rect"} | more), x=x, y=y, w=w, h=h)


def _names(item) -> dict[str, int]:
    found: dict[str, int] = {}
    for mark in marks_of(item, {item.id: item}):
        found[mark.name] = found.get(mark.name, 0) + 1
    return found


# --- 点 -----------------------------------------------------------------------------------------


def test_what_points_each_thing_has() -> None:
    assert _names(SLANTED) == {"端": 2, "中点": 1}
    assert _names(BEND) == {"端": 2, "中点": 1}
    assert _names(Curve("t", "曲線", ((0.0, 0.0), (9.0, 0.0), (9.0, 9.0)), closed=True))["点"] == 3
    assert _names(_box("b", 0, 0)) == {"中心": 1, "角": 4, "中点": 4}
    assert _names(_box("b", 0, 0, radius=2.0)) == {"中心": 1, "中点": 4}, "丸めた角に点は無い"
    assert _names(_box("b", 0, 0, kind="ellipse")) == {"中心": 1, "端": 4}
    assert _names(_box("b", 0, 0, kind="polygon", sides=6)) == {"中心": 1, "角": 6, "中点": 6}
    text = Text("t", "文字", 0.0, 0.0, RichText(((Run("あ"),),), "Arial", 9.0, "#111111"))
    assert _names(text) == {"中心": 1, "角": 4, "中点": 4}


def test_middle_of_a_curve_is_halfway_along_it() -> None:
    middle = next(m for m in marks_of(BEND, {}) if m.name == "中点")
    assert (middle.x, middle.y) == pytest.approx((40.0, 37.5), abs=1e-6)
    lopsided = Curve("v", "曲線", ((0.0, 0.0), (40.0, 0.0)), handles=((0.0, 0.0, 0.0, -40.0), (-1.0, 0.0, 0.0, 0.0)))
    from folica.model.geometry import eval_cubic

    (segment,) = outline(lopsided, {})
    at = [eval_cubic(*segment, k / 4000) for k in range(4001)]
    long = [0.0]
    for p, q in zip(at, at[1:], strict=False):
        long.append(long[-1] + math.dist(p, q))
    half = at[min(range(4001), key=lambda k: abs(long[k] - long[-1] / 2))]
    middle = next(m for m in marks_of(lopsided, {}) if m.name == "中点")
    assert (middle.x, middle.y) == pytest.approx(half, abs=0.05)


@pytest.mark.parametrize(("at", "want"), [
    ((40.6, 30.5), PointMark(40.0, 30.0, "中点")), ((20.5, 19.5), PointMark(20.0, 20.0, "端"))])
def test_a_point_joins_the_end_and_the_middle_of_a_line(at, want) -> None:
    assert compute_point_snap(_page(SLANTED), at, 1.5) == ((want.x, want.y), (want,))


def test_hidden_and_excluded_things_are_not_targets() -> None:
    from dataclasses import replace

    assert near_snap(_page(replace(SLANTED, hidden=True)), (40.0, 30.0), 1.0) is None
    assert near_snap(_page(SLANTED), (40.0, 30.0), 1.0, exclude_ids=("a",)) is None


def test_ends_of_a_joined_arrow_are_where_they_are_seen() -> None:
    left, right = _box("l", 10, 10), _box("r", 60, 10)
    arrow = Arrow("a", "矢印", x1=0.0, y1=0.0, x2=0.0, y2=0.0, from_id="l", to_id="r")
    marks = marks_of(arrow, {"l": left, "r": right})
    assert [(m.x, m.y) for m in marks] == [(30.0, 15.0), (60.0, 15.0), (45.0, 15.0)]


def test_graph_gives_its_frame_but_not_its_data() -> None:
    graph = Graph("g", "グラフ", x=10.0, y=10.0, w=60.0, h=40.0, project="j")
    frames = {"g": (Rect(12.0, 5.0, 45.0, 28.0),)}
    from folica.model.geometry import graph_frame

    frame = graph_frame(graph, frames["g"])
    mark = near_snap(_page(graph), (frame.left + 0.3, frame.top + 0.3), 1.0, graph_frames=frames)
    assert mark is not None and mark.name == "角" and (mark.x, mark.y) == pytest.approx((frame.left, frame.top))
    assert len(outline(graph, {}, frames)) == 8


# --- 線の上と交点 -------------------------------------------------------------------------------


def test_crossing_comes_before_the_line_itself() -> None:
    page = _page(SLANTED, CROSSING)
    mark = near_snap(page, (40.0, 30.0), 0.5)
    assert mark is not None and mark.name == "中点", "点が先"
    mark = near_snap(page, (40.3, 30.3), 1.0, kinds=SnapKinds(points=False))
    assert mark is not None and mark.name == "交点" and (mark.x, mark.y) == pytest.approx((40.0, 30.0))
    mark = near_snap(page, (30.2, 24.7), 1.0)
    assert mark is not None and mark.name == "線の上"
    assert (mark.y - 20.0) == pytest.approx((mark.x - 20.0) / 2)


def test_crossing_of_a_curve_is_on_both_lines() -> None:
    line = Arrow("a", "線", x1=20.0, y1=30.0, x2=40.0, y2=52.0)
    page = _page(BEND, line)
    (segment,) = outline(BEND, {})
    from folica.model.snap_points import nearest_on

    found = [m for k in range(41) if (m := near_snap(
        page, (20.0 + k * 0.5, 30.0 + k * 0.55), 0.6, kinds=SnapKinds(points=False))) is not None and m.name == "交点"]
    assert found and len({(round(m.x, 6), round(m.y, 6)) for m in found}) == 1
    x, y = found[0].x, found[0].y
    assert (y - 30.0) == pytest.approx((x - 20.0) * 1.1, abs=1e-6)
    assert math.dist(nearest_on(segment, (x, y)), (x, y)) < 1e-6


def test_level_edges_stay_with_the_straight_guides() -> None:
    """四角の辺の途中では、辺に乗ったまま、ほかの物の縦横にも合わせられる。"""
    page = _page(_box("b", 50, 40, 40, 30), _box("o", 60, 5, 4, 4))
    at, marks = compute_point_snap(page, (60.4, 40.5), 1.0)
    assert at == (60.0, 40.0) and all(isinstance(m, SnapGuide) for m in marks) and len(marks) == 2


def test_each_kind_can_be_switched_off() -> None:
    page = _page(SLANTED)
    off = SnapKinds(False, False, False, False)
    assert compute_point_snap(page, (40.3, 30.3), 1.0, kinds=off) == ((40.3, 30.3), ())
    assert near_snap(page, (30.0, 25.2), 1.0, kinds=SnapKinds(paths=False)) is None


# --- 動かす・大きさを変える・描く ---------------------------------------------------------------


def test_the_grabbed_middle_meets_the_middle_of_another_line() -> None:
    moving = Arrow("m", "線", x1=100.0, y1=60.0, x2=130.0, y2=71.0)
    page = _page(SLANTED, moving)
    grabbed = grab_point(page, ("m",), (115.4, 65.2), 1.0)
    assert grabbed == PointMark(115.0, 65.5, "中点")
    snap = compute_move_snap(page, ("m",), -74.6, -35.9, 1.0, grabbed=grabbed)
    assert (snap.dx, snap.dy) == pytest.approx((-75.0, -35.5)) and snap.guides == (PointMark(40.0, 30.0, "中点"),)
    assert grab_point(page, ("m",), (107.0, 62.6), 1.0) is None, "点の近くでなければ、今までと同じ動き"


def test_a_corner_handle_meets_a_point_and_never_shows_a_false_one() -> None:
    page = _page(SLANTED, _box("b", 5, 5, 10, 10))
    rect, marks = compute_resize_snap(page, page.items[1], "se", 40.4, 30.3, 1.0)
    assert (rect.right, rect.bottom) == (40.0, 30.0) and marks == (PointMark(40.0, 30.0, "中点"),)
    near = _page(Arrow("a", "線", x1=6.0, y1=6.0, x2=30.0, y2=33.0), _box("b", 5, 5, 10, 10))
    rect, marks = compute_resize_snap(near, near.items[1], "se", 6.2, 6.2, 1.0)
    assert not any(isinstance(m, PointMark) for m in marks) and rect.w >= 4.0


def test_a_new_box_ends_on_a_point() -> None:
    rect, marks = compute_box_draw_snap(_page(SLANTED), (10.0, 10.0), (40.3, 30.4), 1.0)
    assert (rect.right, rect.bottom) == (40.0, 30.0) and marks == (PointMark(40.0, 30.0, "中点"),)


# --- 同じ間隔 -----------------------------------------------------------------------------------


@pytest.mark.parametrize("axis", ["x", "y"])
@pytest.mark.parametrize(("others", "start", "want", "gaps"), [
    (((0, 20), (90, 20)), 45.6, 45.0, [(20, 45), (65, 90)]),  # 間に置く
    (((0, 20), (33, 20)), 65.5, 66.0, [(20, 33), (53, 66)]),  # 右へ続ける
    (((70, 20), (103, 20)), 36.6, 37.0, [(57, 70), (90, 103)]),  # 左へ続ける
])
def test_equal_gaps(axis, others, start, want, gaps) -> None:
    def put(name: str, at: float, long: float) -> Box:
        return _box(name, at, 40, long, 13) if axis == "x" else _box(name, 40, at, 13, long)

    moving = put("m", start, 20)
    page = _page(*(put(f"o{n}", *o) for n, o in enumerate(others)), moving, width=297.0, height=297.0)
    snap = compute_move_snap(page, ("m",), 0.0, 0.0, 1.0, kinds=SnapKinds(lines=False))
    assert (snap.dx if axis == "x" else snap.dy) == pytest.approx(want - start)
    marks = [m for m in snap.guides if isinstance(m, GapMark)]
    assert sorted((m.start, m.end) for m in marks) == [pytest.approx(g) for g in gaps] and {m.axis for m in marks} == {axis}


def test_only_things_side_by_side_count_and_the_nearer_line_wins() -> None:
    kinds = SnapKinds(lines=False)
    aside = _page(_box("a", 0, 0), _box("b", 90, 0), _box("m", 45.6, 60))
    assert compute_move_snap(aside, ("m",), 0.0, 0.0, 1.0, kinds=kinds).dx == 0.0
    # 中に入っている物と、間を通る線は数えない
    inside = _page(_box("a", 0, 0, 20, 30), _box("in", 2, 2, 4, 4), _box("b", 90, 0, 20, 30), _box("m", 45.6, 3, 20, 20),
                   Arrow("l", "線", x1=20.0, y1=9.0, x2=44.0, y2=9.0))
    assert compute_move_snap(inside, ("m",), 0.0, 0.0, 1.0, kinds=kinds).dx == pytest.approx(-0.6)
    # 縦横の線の方が近ければ、そちらに合わせ、そろっていない間隔は見せない
    page = _page(_box("a", 0, 0), _box("b", 90, 0), _box("e", 45.8, 60, 5, 5), _box("m", 45.7, 3))
    snap = compute_move_snap(page, ("m",), 0.0, 0.0, 1.0)
    assert snap.dx == pytest.approx(0.1) and not any(isinstance(m, GapMark) and m.axis == "x" for m in snap.guides)


def test_things_touching_have_no_gap_to_repeat() -> None:
    page = _page(_box("a", 0, 0), _box("b", 20, 0), _box("m", 40.4, 0))
    snap = compute_move_snap(page, ("m",), 0.0, 0.0, 1.0, kinds=SnapKinds(lines=False))
    assert not snap.guides
