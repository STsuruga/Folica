"""T8 の四角・丸・矢印の幾何・吸い付き・複製・保存の計算を検証する(Qt 非依存)。"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from folica.model.align import (
    compute_arrow_end_snap,
    compute_box_draw_snap,
    compute_move_snap,
    compute_point_snap,
)
from folica.model.document import Arrow, Box, Document, Graph, Page, RichText, Run, Stroke, Text
from folica.model.edit import duplicate_items, move_items
from folica.model.geometry import (
    Rect,
    arrow_endpoints,
    constrain_angle_45,
    drag_box_rect,
    hit_test_box,
)
from folica.model.snap_points import PointMark, SnapKinds
from folica.model.storage import load_document, save_document

TOL = 1e-9


def test_arrow_endpoints_dev_plan_rectangles() -> None:
    b1 = Box(id="b1", name="四角1", kind="rect", x=0.0, y=0.0, w=20.0, h=10.0)
    b2 = Box(id="b2", name="四角2", kind="rect", x=40.0, y=0.0, w=20.0, h=10.0)
    arrow = Arrow(id="a1", name="矢印", x1=0.0, y1=0.0, x2=1.0, y2=1.0, from_id="b1", to_id="b2")

    p1, p2 = arrow_endpoints(arrow, {"b1": b1, "b2": b2, "a1": arrow})
    assert p1 == pytest.approx((20.0, 5.0), abs=TOL)
    assert p2 == pytest.approx((40.0, 5.0), abs=TOL)

    b2_moved = Box(id="b2", name="四角2", kind="rect", x=40.0, y=40.0, w=20.0, h=10.0)
    p1_m, p2_m = arrow_endpoints(arrow, {"b1": b1, "b2": b2_moved, "a1": arrow})
    assert p1_m == pytest.approx((15.0, 10.0), abs=TOL)
    assert p2_m == pytest.approx((45.0, 40.0), abs=TOL)


def test_arrow_endpoints_ellipse_circumference() -> None:
    # 中心 (10, 10) 半径 10 の丸から、中心が (50, 10) の相手へは (20, 10)
    circle = Box(id="c1", name="丸", kind="ellipse", x=0.0, y=0.0, w=20.0, h=20.0)
    target = Box(id="b2", name="相手", kind="rect", x=40.0, y=0.0, w=20.0, h=20.0)
    arrow = Arrow(id="a1", name="矢印", x1=0.0, y1=0.0, x2=0.0, y2=0.0, from_id="c1", to_id="b2")

    p1, p2 = arrow_endpoints(arrow, {"c1": circle, "b2": target, "a1": arrow})
    assert p1 == pytest.approx((20.0, 10.0), abs=TOL)
    assert p2 == pytest.approx((40.0, 10.0), abs=TOL)

    # 斜め方向でも楕円の周上で交わる
    diag_target = Box(id="b3", name="斜め", kind="rect", x=40.0, y=40.0, w=20.0, h=20.0)
    arrow_diag = Arrow(id="a2", name="矢印2", x1=0.0, y1=0.0, x2=0.0, y2=0.0, from_id="c1", to_id="b3")
    pd1, _pd2 = arrow_endpoints(arrow_diag, {"c1": circle, "b3": diag_target, "a2": arrow_diag})
    expected = 10.0 + 10.0 / math.sqrt(2.0)
    assert pd1 == pytest.approx((expected, expected), abs=TOL)
    assert math.hypot(pd1[0] - 10.0, pd1[1] - 10.0) == pytest.approx(10.0, abs=TOL)


def test_hit_test_box_rules_only_visible_boxes_frontmost_and_groups() -> None:
    back = Box(id="back", name="奥", kind="rect", x=10.0, y=10.0, w=30.0, h=20.0)
    front = Box(id="front", name="手前", kind="rect", x=20.0, y=15.0, w=30.0, h=20.0, group="grp")
    hidden = Box(id="hid", name="隠", kind="rect", x=22.0, y=17.0, w=10.0, h=10.0, hidden=True)
    ellipse = Box(id="ell", name="丸", kind="ellipse", x=70.0, y=10.0, w=20.0, h=20.0)
    graph = Graph(id="g1", name="G", x=100.0, y=10.0, w=40.0, h=30.0, project="j1")
    text = Text(id="t1", name="T", x=100.0, y=50.0, text=RichText(((Run("ABC"),),), "Arial", 8.0, "#111111"))
    page = Page(id="p1", name="論文用", width=180.0, height=100.0, items=(back, front, hidden, ellipse, graph, text))

    # 重なった所は手前、隠したものは無視、まとまりの中の四角も対象
    assert hit_test_box(page, (25.0, 20.0)) == front
    # 最前面が exclude_id のときは同じ相手につながらないよう None
    assert hit_test_box(page, (25.0, 20.0), exclude_id="front") is None
    assert hit_test_box(page, (15.0, 15.0), exclude_id="front") == back
    # 楕円の角の外側は当たらず、内側は当たる
    assert hit_test_box(page, (71.0, 11.0)) is None
    assert hit_test_box(page, (80.0, 20.0)) == ellipse
    # グラフ・文字にはつながらない
    assert hit_test_box(page, (115.0, 25.0)) is None
    assert hit_test_box(page, (103.0, 52.0)) is None


def test_drag_box_rect_and_constrain_angle_45() -> None:
    assert drag_box_rect((10.0, 20.0), (11.0, 22.0)) == Rect(10.0, 20.0, 4.0, 4.0)
    assert drag_box_rect((10.0, 20.0), (9.0, 18.0)) == Rect(6.0, 16.0, 4.0, 4.0)
    assert drag_box_rect((10.0, 20.0), (30.0, 25.0), square=True) == Rect(10.0, 20.0, 20.0, 20.0)
    assert drag_box_rect((30.0, 40.0), (20.0, 15.0), square=True) == Rect(5.0, 15.0, 25.0, 25.0)

    # 45 度刻み: 0° / 45° / 90° / 180°
    p0 = constrain_angle_45((10.0, 10.0), (30.0, 12.0))
    assert p0[1] == pytest.approx(10.0, abs=TOL) and p0[0] > 29.0
    p45 = constrain_angle_45((10.0, 10.0), (30.0, 27.0))
    assert (p45[0] - 10.0) == pytest.approx(p45[1] - 10.0, abs=TOL)
    p90 = constrain_angle_45((10.0, 10.0), (11.0, 35.0))
    assert p90[0] == pytest.approx(10.0, abs=TOL) and p90[1] > 34.0
    p180 = constrain_angle_45((30.0, 10.0), (5.0, 11.0))
    assert p180[1] == pytest.approx(10.0, abs=TOL) and p180[0] < 6.0


def test_draw_snapping_and_no_mismatched_guides() -> None:
    anchor = Box(id="a1", name="基準", kind="rect", x=100.0, y=50.0, w=20.0, h=20.0)
    page = Page(id="p1", name="論文用", width=180.0, height=100.0, items=(anchor,))

    pt, guides = compute_point_snap(page, (99.2, 50.6), threshold_mm=1.5)
    assert pt == pytest.approx((100.0, 50.0), abs=TOL)
    assert guides == (PointMark(100.0, 50.0, "角"),)
    pt, guides = compute_point_snap(page, (99.2, 50.6), threshold_mm=1.5, kinds=SnapKinds(points=False, paths=False))
    assert pt == pytest.approx((100.0, 50.0), abs=TOL)
    assert {(g.axis, g.value) for g in guides} == {("x", 100.0), ("y", 50.0)}

    # 最小サイズ 4 mm で止まるときは合っていないガイド線を出さない
    rect_min, g_min = compute_box_draw_snap(page, (98.0, 48.0), (99.8, 49.8), threshold_mm=1.5)
    assert rect_min.w == pytest.approx(4.0) and rect_min.h == pytest.approx(4.0)
    assert g_min == ()

    # 正方形描画の吸い付きは実際に一致する辺の線だけ出す
    rect_sq, g_sq = compute_box_draw_snap(page, (60.0, 10.0), (99.5, 40.0), threshold_mm=1.5, square=True)
    assert rect_sq.w == pytest.approx(40.0) and rect_sq.h == pytest.approx(40.0)
    assert (rect_sq.right, rect_sq.bottom) == pytest.approx((100.0, 50.0), abs=TOL)
    assert [(g.axis, g.value) for g in g_sq] == [("x", 100.0)]

    # 45 度矢印の終点吸い付き: 水平なら x のみ、斜めなら角度を崩さず一致する線だけ
    ah, gh = compute_arrow_end_snap(page, (20.0, 30.0), (99.3, 31.0), threshold_mm=1.5, constrain_45=True)
    assert ah == pytest.approx((100.0, 30.0), abs=TOL)
    assert [(g.axis, g.value) for g in gh] == [("x", 100.0)]

    ad, gd = compute_arrow_end_snap(page, (60.0, 10.0), (99.4, 48.0), threshold_mm=1.5, constrain_45=True)
    assert (ad[0] - 60.0) == pytest.approx(ad[1] - 10.0, abs=TOL)
    for g in gd:
        assert (ad[0] if g.axis == "x" else ad[1]) == pytest.approx(g.value, abs=1e-6)

    # 両方つながった矢印は移動スナップも 0 で線を出さない
    b2 = Box(id="a2", name="箱2", kind="rect", x=20.0, y=50.0, w=20.0, h=20.0)
    ar_both = Arrow(id="ar", name="矢印", x1=40.0, y1=60.0, x2=100.0, y2=60.0, from_id="a2", to_id="a1")
    page_both = Page(id="p1", name="論文用", width=180.0, height=100.0, items=(anchor, b2, ar_both))
    res = compute_move_snap(page_both, ("ar",), 10.0, 5.0, threshold_mm=2.0)
    assert (res.dx, res.dy, res.guides) == (0.0, 0.0, ())


def test_duplicate_connected_boxes_and_save_reload_roundtrip(tmp_path: Path) -> None:
    b1 = Box(
        id="b1", name="四角", kind="rect", x=0.0, y=0.0, w=20.0, h=10.0,
        radius=1.5, fill="#E6EEF0", stroke=Stroke("#0F4C5C", 1.0),
    )
    b2 = Box(id="b2", name="丸", kind="ellipse", x=40.0, y=0.0, w=20.0, h=10.0, fill="#E6EEF0", stroke=Stroke("#0F4C5C", 1.0))
    arrow = Arrow(id="a1", name="矢印", x1=20.0, y1=5.0, x2=40.0, y2=5.0, from_id="b1", to_id="b2")
    doc = Document(pages=(Page(id="p1", name="論文用", width=180.0, height=100.0, items=(b1, b2, arrow)),))

    # 2 つ + 矢印を一緒に複製 → 複製同士がつながる
    dup_all, new_ids = duplicate_items(doc, "p1", ("b1", "b2", "a1"))
    by_id = {i.id: i for i in dup_all.pages[0].items}
    c_b1, c_b2, c_a1 = by_id[new_ids[0]], by_id[new_ids[1]], by_id[new_ids[2]]
    assert isinstance(c_a1, Arrow)
    assert (c_a1.from_id, c_a1.to_id) == (c_b1.id, c_b2.id)

    # 片方だけ複製 → 元のものにはつながらない
    dup_one, one_ids = duplicate_items(doc, "p1", ("b1", "a1"))
    by_id_one = {i.id: i for i in dup_one.pages[0].items}
    o_b1, o_a1 = by_id_one[one_ids[0]], by_id_one[one_ids[1]]
    assert isinstance(o_a1, Arrow)
    assert o_a1.from_id == o_b1.id and o_a1.to_id is None

    # つながりごと保存して開き直すと、同じ接続と端点になる
    moved = move_items(doc, "p1", ("b2",), 0.0, 40.0)
    path = tmp_path / "connected_arrows.folica"
    save_document(moved, path)
    loaded = load_document(path)
    assert loaded == moved
    loaded_by_id = {i.id: i for i in loaded.pages[0].items}
    loaded_arrow = loaded_by_id["a1"]
    assert isinstance(loaded_arrow, Arrow)
    assert (loaded_arrow.from_id, loaded_arrow.to_id) == ("b1", "b2")
    p1, p2 = arrow_endpoints(loaded_arrow, loaded_by_id)
    assert p1 == pytest.approx((15.0, 10.0), abs=TOL)
    # 丸(中心 (50,45)、半径 10 と 5)の周上で、中心から (-1,-1) の向きにある点
    reach = 1.0 / math.hypot(1.0 / 10.0, 1.0 / 5.0)
    assert p2 == pytest.approx((50.0 - reach, 45.0 - reach), abs=TOL)


def test_move_snap_guides_match_what_really_moves_with_half_connected_arrow() -> None:
    peer = Box(id="peer", name="相手", kind="rect", x=100.0, y=20.0, w=20.0, h=40.0)
    moving = Box(id="m", name="動かす", kind="rect", x=10.0, y=70.0, w=10.0, h=10.0)
    arrow = Arrow(id="a", name="矢印", x1=0.0, y1=0.0, x2=60.0, y2=75.0, from_id="peer")
    other = Box(id="t", name="目標", kind="rect", x=150.0, y=5.0, w=20.0, h=8.0)
    page = Page(id="p1", name="論文用", width=180.0, height=100.0, items=(peer, moving, arrow, other))

    # 動くのは四角と、つながっていない端 (60,75) だけ。左端を 0 mm の近くへ
    res = compute_move_snap(page, ("m", "a"), -9.5, 0.0, threshold_mm=1.0)
    assert res.dx == pytest.approx(-10.0)
    # 範囲は x が 10〜60、y が 70〜80。右端を相手の左 100 mm の近くへ
    res = compute_move_snap(page, ("m", "a"), 39.6, -12.0, threshold_mm=1.0)
    assert res.dx == pytest.approx(40.0)
    assert ("x", 100.0) in {(g.axis, g.value) for g in res.guides}
    # つながった端(動かない)が合うだけの所では、吸い付かず線も出ない
    for raw_dx in (12.0, 23.0, 27.0):
        res = compute_move_snap(page, ("m", "a"), raw_dx, 3.0, threshold_mm=0.8)
        for guide in res.guides:
            lo, hi, d = (10.0, 60.0, res.dx) if guide.axis == "x" else (70.0, 80.0, res.dy)
            assert any(v + d == pytest.approx(guide.value) for v in (lo, (lo + hi) / 2.0, hi))
