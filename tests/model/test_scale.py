"""まとまりの大きさを変える計算。"""

from __future__ import annotations

from dataclasses import replace

import pytest

from folica.model.document import Arrow, Box, Curve, Graph, Page, RichText, Run, Stroke, Text
from folica.model.geometry import Rect, curve_bounds, curve_segments, move_curve_point
from folica.model.scale import group_rect, resizable_group, resize_group, scaled

RICH = RichText(((Run("abc"),),), "Arial", 10.0, "#000000", "left")
BOX = Box("b", "四角", "rect", 10.0, 10.0, 20.0, 10.0, radius=2.0, stroke=Stroke("#000000", 1.0), text=RICH, group="g")
ARROW = Arrow("a", "矢印", 10.0, 10.0, 50.0, 30.0, group="g")
CURVE = Curve("c", "曲線", ((10.0, 10.0), (20.0, 30.0), (30.0, 10.0)), group="g")
TEXT = Text("t", "文字", 12.0, 24.0, RICH, group="g")


def _page(*items) -> Page:
    return Page("p", "シート", 200.0, 100.0, items=items)


def test_everything_moves_together_and_line_width_and_text_size_stay() -> None:
    page = _page(BOX, ARROW, CURVE, TEXT)
    made = resize_group(page, ("b", "a", "c", "t"), Rect(10, 10, 40, 20), Rect(0, 0, 80, 40), {"t": (6.0, 4.0)})
    box, arrow, curve, text = made.items
    assert (box.x, box.y, box.w, box.h, box.radius) == (0, 0, 40, 20, 4)
    assert (arrow.x1, arrow.y1, arrow.x2, arrow.y2) == (0, 0, 80, 40)
    assert curve.points == ((0, 0), (20, 40), (40, 0))
    assert box.stroke == BOX.stroke and arrow.stroke == ARROW.stroke and box.text == RICH and text.text == RICH
    assert (text.x + 3.0, text.y + 2.0) == ((12 + 3 - 10) * 2, (24 + 2 - 10) * 2)  # 文字の真ん中がそろう


def test_with_looks_line_width_and_text_size_follow() -> None:
    box = scaled(BOX, 2.0, (0, 0), (0, 0), looks=True)
    assert box.stroke.width_pt == 2.0 and box.text.size_pt == 20.0
    text = scaled(TEXT, 2.0, (0, 0), (0, 0), looks=True)
    assert (text.x, text.y, text.text.size_pt) == (24.0, 48.0, 20.0)


def test_hidden_members_follow_and_others_do_not_move() -> None:
    outsider = replace(BOX, id="o", group=None)
    page = _page(BOX, ARROW, replace(CURVE, hidden=True), outsider)
    assert resizable_group(page, ("b", "a")) == ("b", "a")
    made = resize_group(page, ("b", "a"), Rect(10, 10, 40, 20), Rect(10, 10, 80, 40))
    assert made.items[2].points[0] == (10, 10) and made.items[2].points[1] == (30, 50)
    assert made.items[3] == outsider


@pytest.mark.parametrize("page, ids", [
    (_page(BOX, ARROW), ("b",)),  # 一部だけ
    (_page(BOX, replace(ARROW, locked=True)), ("b", "a")),
    (_page(BOX, replace(ARROW, locked=True, hidden=True), CURVE), ("b", "c")),
    (_page(replace(BOX, group=None), replace(ARROW, group=None)), ("b", "a")),
    (_page(BOX, ARROW, replace(CURVE, group="h"), replace(TEXT, group="h")), ("b", "a", "c", "t")),
])
def test_only_a_whole_movable_group_can_be_resized(page: Page, ids: tuple[str, ...]) -> None:
    assert resizable_group(page, ids) == ()


def test_a_flat_group_has_no_frame_to_pull() -> None:
    flat = (replace(ARROW, y2=10.0), replace(ARROW, id="a2", y2=10.0, x2=70.0))
    assert group_rect(_page(*flat), ("a", "a2")) is None
    assert group_rect(_page(BOX, ARROW), ("b", "a")) == Rect(10, 10, 40, 20)


def test_a_graph_keeps_its_text_size() -> None:
    graph = Graph("g1", "グラフ", 0.0, 0.0, 80.0, 60.0, "pr", font_pt=8.0, group="g")
    made = scaled(graph, 0.5, (0, 0), (0, 0))
    assert (made.w, made.h, made.font_pt) == (40.0, 30.0, 8.0)


def test_doubled_points_make_a_sharp_corner_without_overshoot() -> None:
    square = tuple(p for q in ((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)) for p in (q, q))
    assert curve_bounds(square, True) == Rect(0, 0, 10, 10)
    for start, c1, c2, end in curve_segments(square, True):  # どの区間も、まっすぐ
        assert (c1[0] - start[0]) * (end[1] - start[1]) == (c1[1] - start[1]) * (end[0] - start[0])
        assert (c2[0] - start[0]) * (end[1] - start[1]) == (c2[1] - start[1]) * (end[0] - start[0])


def test_a_corner_moves_as_a_corner() -> None:
    points = ((0.0, 0.0), (5.0, 5.0), (5.0, 5.0), (9.0, 0.0), (0.0, 0.0))
    assert move_curve_point(points, 2, (6.0, 6.0)) == ((0, 0), (6, 6), (6, 6), (9, 0), (0, 0))
    assert move_curve_point(points, 3, (1.0, 1.0)) == ((0, 0), (5, 5), (5, 5), (1, 1), (0, 0))
    assert move_curve_point(points, 0, (1.0, 1.0)) == ((1, 1), (5, 5), (5, 5), (9, 0), (0, 0))  # 開いた線の両端は、別の点
    assert move_curve_point(points, 0, (1.0, 1.0), True) == ((1, 1), (5, 5), (5, 5), (9, 0), (1, 1))
