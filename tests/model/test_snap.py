"""align.py の吸い付き計算(距離 6px 固定・近い候補優先・軸枠・除外)を検証する(Qt 非依存)。"""

from __future__ import annotations

import pytest

from folica.model.align import (
    SNAP_THRESHOLD_PX,
    collect_snap_targets,
    compute_move_snap,
    compute_resize_snap,
    snap_axis,
    snap_threshold_mm,
)
from folica.model.document import Arrow, Box, Graph, Page
from folica.model.geometry import Rect, graph_frame


def test_snap_axis_hit_miss_and_nearest_candidate() -> None:
    assert snap_axis((10.0,), (12.0,), threshold_mm=2.5) == pytest.approx((2.0, 12.0))
    assert snap_axis((10.0,), (13.0,), threshold_mm=2.5) is None
    # 2 つの候補があるときは近い方を選ぶ
    assert snap_axis((10.0,), (12.4, 11.2), threshold_mm=3.0) == pytest.approx((1.2, 11.2))
    assert snap_axis((10.0,), (7.9, 10.6), threshold_mm=3.0) == pytest.approx((0.6, 10.6))


@pytest.mark.parametrize("px_per_mm", [0.5, 1.0, 2.0, 4.0, 3.78])
def test_snap_threshold_is_always_6px_across_zooms(px_per_mm: float) -> None:
    threshold = snap_threshold_mm(px_per_mm)
    assert threshold == pytest.approx(SNAP_THRESHOLD_PX / px_per_mm)

    near_mm = 5.9 / px_per_mm
    far_mm = 6.1 / px_per_mm
    assert snap_axis((0.0,), (near_mm,), threshold) is not None
    assert snap_axis((0.0,), (far_mm,), threshold) is None


def test_snap_threshold_rejects_invalid_values() -> None:
    for bad in (0.0, -1.0, float("nan"), float("inf"), True):
        with pytest.raises(ValueError):
            snap_threshold_mm(bad)  # type: ignore[arg-type]


def test_collect_targets_page_items_hidden_excluded_and_graph_frame() -> None:
    moving = Box(id="m1", name="移動", kind="rect", x=10.0, y=10.0, w=20.0, h=20.0)
    hidden = Box(id="h1", name="非表示", kind="rect", x=33.0, y=44.0, w=10.0, h=10.0, hidden=True)
    graph = Graph(id="g1", name="G", x=50.0, y=20.0, w=80.0, h=60.0, project="j1")
    rendered = (Rect(14.0, 3.0, 60.0, 45.0),)
    page = Page(id="p1", name="論文", width=180.0, height=100.0, items=(moving, hidden, graph))

    targets = collect_snap_targets(page, exclude_ids=("m1",), graph_frames={"g1": rendered})
    # ページの端と中心
    assert {0.0, 90.0, 180.0} <= set(targets.xs)
    assert {0.0, 50.0, 100.0} <= set(targets.ys)
    # グラフの外側と軸枠の両方
    frame = graph_frame(graph, rendered)
    assert frame is not None
    assert {50.0, 90.0, 130.0, frame.left, frame.cx, frame.right} <= set(targets.xs)
    assert {20.0, 50.0, 80.0, frame.top, frame.cy, frame.bottom} <= set(targets.ys)
    # 除外対象と非表示アイテムは含まれない
    assert 10.0 not in targets.xs and 30.0 not in targets.xs
    assert 33.0 not in targets.xs and 44.0 not in targets.ys


def test_move_snap_page_edge_center_and_graph_axis_frame() -> None:
    b_move = Box(id="b1", name="B", kind="rect", x=10.0, y=10.0, w=20.0, h=20.0)
    page_only = Page(id="p1", name="論文", width=180.0, height=100.0, items=(b_move,))

    # 左端をページ左端(0)へ吸着
    res_left = compute_move_snap(page_only, ("b1",), -8.8, 0.0, threshold_mm=2.0)
    assert res_left.dx == pytest.approx(-10.0)
    assert any(g.axis == "x" and g.value == pytest.approx(0.0) for g in res_left.guides)

    # 中心をページ中心(cx=90, cy=50)へ吸着
    res_center = compute_move_snap(page_only, ("b1",), 71.2, 28.9, threshold_mm=2.0)
    assert res_center.dx == pytest.approx(70.0)
    assert res_center.dy == pytest.approx(30.0)

    # グラフの軸枠を他要素の右端(x=40)へ吸着(移動側も軸枠で吸着)
    anchor = Box(id="a1", name="A", kind="rect", x=20.0, y=10.0, w=20.0, h=20.0)
    g_move = Graph(id="g1", name="G", x=50.0, y=10.0, w=80.0, h=60.0, project="j1")
    rendered = {"g1": (Rect(10.0, 5.0, 60.0, 45.0),)}  # 軸枠左端=60.0
    page_g = Page(id="p1", name="論文", width=180.0, height=100.0, items=(anchor, g_move))

    res_g = compute_move_snap(page_g, ("g1",), -19.2, 0.0, threshold_mm=2.0, graph_frames=rendered)
    assert res_g.dx == pytest.approx(-20.0)
    assert any(g.axis == "x" and g.value == pytest.approx(40.0) for g in res_g.guides)


def test_resize_snap_edge_and_graph_frame_offset() -> None:
    anchor = Box(id="a1", name="A", kind="rect", x=100.0, y=10.0, w=20.0, h=40.0)
    target_box = Box(id="b1", name="B", kind="rect", x=20.0, y=10.0, w=40.0, h=20.0)
    page = Page(id="p1", name="論文", width=180.0, height=100.0, items=(anchor, target_box))

    new_rect, guides = compute_resize_snap(page, target_box, "e", 98.8, 20.0, threshold_mm=2.0)
    assert new_rect.right == pytest.approx(100.0)
    assert any(g.axis == "x" and g.value == pytest.approx(100.0) for g in guides)

    # グラフの軸枠右端が他要素左端(100)に最も近いとき、軸枠オフセット込みで吸着する
    # anchor(100, 10, 30, 40) は cx=115 のため、外側右端(109)より軸枠右端(99→100)の方が一意に近い
    anchor_wide = Box(id="a1", name="A", kind="rect", x=100.0, y=10.0, w=30.0, h=40.0)
    g = Graph(id="g1", name="G", x=10.0, y=10.0, w=60.0, h=50.0, project="j1")
    rendered = {"g1": (Rect(10.0, 4.0, 40.0, 36.0),)}  # 外側右端=70, 軸枠右端=60 (差 -10)
    page_g = Page(id="p1", name="論文", width=180.0, height=100.0, items=(anchor_wide, g))
    g_rect, g_guides = compute_resize_snap(
        page_g, g, "e", 109.0, 30.0, threshold_mm=2.0, graph_frames=rendered,
    )
    # 109 + (-10) = 99 が anchor 左端 100 に吸い付く → 外側右端は 110
    assert g_rect.right == pytest.approx(110.0)
    assert any(gd.axis == "x" and gd.value == pytest.approx(100.0) for gd in g_guides)


def test_resize_snap_with_ratio_shows_only_the_line_it_really_meets() -> None:
    box = Box(id="b1", name="B", kind="rect", x=10.0, y=10.0, w=40.0, h=30.0)
    other = Box(id="a1", name="A", kind="rect", x=100.0, y=70.0, w=20.0, h=10.0)
    page = Page(id="p1", name="論文", width=180.0, height=100.0, items=(box, other))

    # マウスは y=70 の近くにあるが、比から決まる下辺は 77.5。合っていない y=70 の線は出さない
    rect, guides = compute_resize_snap(page, box, "se", 99.6, 69.8, threshold_mm=1.0, keep_ratio=True)
    assert (rect.right, rect.bottom) == pytest.approx((100.0, 77.5))
    assert [(g.axis, g.value) for g in guides] == [("x", 100.0)]

    # 下辺が 70 に近いとき。右辺は比から決まり 90(ページの中心)に合う
    rect, guides = compute_resize_snap(page, box, "se", 89.0, 69.8, threshold_mm=0.5, keep_ratio=True)
    assert rect.w / rect.h == pytest.approx(40.0 / 30.0)
    for guide in guides:
        assert (rect.right if guide.axis == "x" else rect.bottom) == pytest.approx(guide.value)


def test_no_guide_when_minimum_size_stops_before_the_target() -> None:
    box = Box(id="b1", name="B", kind="rect", x=10.0, y=10.0, w=20.0, h=20.0)
    other = Box(id="a1", name="A", kind="rect", x=11.0, y=60.0, w=20.0, h=10.0)
    page = Page(id="p1", name="論文", width=180.0, height=100.0, items=(box, other))
    rect, guides = compute_resize_snap(page, box, "e", 11.2, 20.0, threshold_mm=1.0)
    assert rect.w == pytest.approx(4.0)
    assert guides == ()


def test_arrow_connected_to_moving_item_is_not_a_target() -> None:
    b1 = Box(id="b1", name="1", kind="rect", x=10.0, y=10.0, w=20.0, h=10.0)
    b2 = Box(id="b2", name="2", kind="rect", x=67.0, y=43.0, w=20.0, h=10.0)
    arrow = Arrow(id="r1", name="矢印", x1=0.0, y1=0.0, x2=1.0, y2=1.0, from_id="b1", to_id="b2")
    page = Page(id="p1", name="論文", width=180.0, height=100.0, items=(b1, b2, arrow))
    without_arrow = Page(id="p1", name="論文", width=180.0, height=100.0, items=(b1, b2))
    assert collect_snap_targets(page, exclude_ids=("b1",)) == collect_snap_targets(without_arrow, exclude_ids=("b1",))


def test_graph_without_rendered_frames_snaps_only_to_outer_box() -> None:
    graph = Graph(id="g1", name="G", x=50.0, y=20.0, w=80.0, h=60.0, project="j1")
    anchor = Box(id="a1", name="A", kind="rect", x=20.0, y=10.0, w=20.0, h=20.0)
    page = Page(id="p1", name="論文", width=180.0, height=100.0, items=(anchor, graph))

    for frames_arg in (None, {}):
        targets = collect_snap_targets(page, exclude_ids=("a1",), graph_frames=frames_arg)
        # ページ端/中心とグラフ外側(50, 90, 130 / 20, 50, 80)だけで、推定の軸枠は入らない
        assert set(targets.xs) == {0.0, 50.0, 90.0, 130.0, 180.0}
        assert set(targets.ys) == {0.0, 20.0, 50.0, 80.0, 100.0}

    # 枠が無いグラフを動かしても、外側だけで吸い付く
    res_outer = compute_move_snap(page, ("g1",), -9.5, 0.0, threshold_mm=2.0, graph_frames={})
    assert res_outer.dx == pytest.approx(-10.0)
    assert any(g.axis == "x" and g.value == pytest.approx(40.0) for g in res_outer.guides)

    # 余白より小さく縮んで枠が消えるときは、存在しない枠の辺に吸い付かず線も出さない
    tiny_target = Box(id="t1", name="T", kind="rect", x=18.0, y=10.0, w=1.0, h=10.0)
    g_small = Graph(id="g2", name="G2", x=10.0, y=10.0, w=60.0, h=50.0, project="j1")
    page_collapse = Page(id="p1", name="論文", width=180.0, height=100.0, items=(tiny_target, g_small))
    # 左余白 14 + 右余白 6 = 20 mm。幅 14 mm(右端 24)では枠が消えるため、24-6=18 の枠線へは吸い付かない
    rect_c, guides_c = compute_resize_snap(
        page_collapse, g_small, "e", 24.5, 30.0, threshold_mm=1.5, graph_frames={"g2": (Rect(14.0, 3.0, 40.0, 35.0),)},
    )
    assert not any(gd.axis == "x" and gd.value == pytest.approx(18.0) for gd in guides_c)
    assert rect_c.right == pytest.approx(24.5)
