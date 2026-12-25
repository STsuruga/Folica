"""T9 の曲線計算(制御点・極値付き外接範囲・最近傍点)とまとまり操作を検証する(Qt 非依存)。"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from folica.model.document import Box, Curve, Document, Page, Stroke
from folica.model.edit import duplicate_items, group_items, ungroup_items
from folica.model.geometry import (
    Rect,
    curve_bounds,
    curve_has_nonzero_span,
    curve_nearest_point,
    curve_segments,
    eval_cubic,
    item_bounds,
)
from folica.model.storage import load_document, save_document

TOL = 1e-9


def test_curve_segments_dev_plan_control_points() -> None:
    # dev-plan.md T9: (0,0),(30,30),(60,0) の開いた曲線
    # 区間0: p0=p1=(0,0), p2=(30,30), p3=(60,0)
    #   c1 = (0,0) + (30,30)/6 = (5,5)
    #   c2 = (30,30) - (60,0)/6 = (20,30)
    # 区間1: p0=(0,0), p1=(30,30), p2=p3=(60,0)
    #   c1 = (30,30) + (60,0)/6 = (40,30)
    #   c2 = (60,0) - (30,-30)/6 = (55,5)
    pts = ((0.0, 0.0), (30.0, 30.0), (60.0, 0.0))
    segs = curve_segments(pts, closed=False)
    assert len(segs) == 2
    p1_0, c1_0, c2_0, p2_0 = segs[0]
    p1_1, c1_1, c2_1, p2_1 = segs[1]
    assert p1_0 == (0.0, 0.0) and p2_0 == (30.0, 30.0)
    assert p1_1 == (30.0, 30.0) and p2_1 == (60.0, 0.0)
    assert c1_0 == pytest.approx((5.0, 5.0), abs=TOL)
    assert c2_0 == pytest.approx((20.0, 30.0), abs=TOL)
    assert c1_1 == pytest.approx((40.0, 30.0), abs=TOL)
    assert c2_1 == pytest.approx((55.0, 5.0), abs=TOL)

    # 2 点未満は区間なし
    assert curve_segments((), closed=False) == ()
    assert curve_segments(((10.0, 10.0),), closed=False) == ()


def test_curve_bounds_includes_cubic_bulge_open_and_closed() -> None:
    # 1) (0,0)(30,30)(60,0) の閉じた曲線: 3 辺すべてに外向きのふくらみが生じる
    #   区間0 x: P0=0, C1=-5, C2=20, P3=30 → v0=-5, v1=25, v2=10 → -45 t^2 + 60 t - 5 = 0
    #            t_min = (2 - sqrt(3)) / 3 で x が最小(< 0)。対称性より最大 x = 60 - x_min (> 60)
    #   区間2 y: P0=0, C1=-5, C2=-5, P3=0 → 対称性より t=0.5 で y = 0.75 * (-5) = -3.75
    tri = ((0.0, 0.0), (30.0, 30.0), (60.0, 0.0))
    t_x = (2.0 - math.sqrt(3.0)) / 3.0
    exp_min_x = eval_cubic((0.0, 0.0), (-5.0, 5.0), (20.0, 30.0), (30.0, 30.0), t_x)[0]
    assert exp_min_x < 0.0
    closed_rect = curve_bounds(tri, closed=True)
    assert closed_rect.left == pytest.approx(exp_min_x, abs=TOL)
    assert closed_rect.right == pytest.approx(60.0 - exp_min_x, abs=TOL)
    assert closed_rect.top == pytest.approx(-3.75, abs=TOL)
    assert closed_rect.bottom == pytest.approx(30.0, abs=TOL)
    assert item_bounds(Curve(id="c_cl", name="閉", points=tri, closed=True)) == closed_rect

    # 2) (0,0)(30,30)(60,0) の開いた曲線: 対称で単調なため [0,60] × [0,30] に一致
    open_tri = curve_bounds(tri, closed=False)
    assert open_tri == Rect(0.0, 0.0, 60.0, 30.0)
    assert item_bounds(Curve(id="c_op", name="開", points=tri, closed=False)) == open_tri

    # 3) 開いた 4 点曲線 (0,0)(20,30)(40,30)(60,0):
    #   中央区間 y: P0=30, C1=30+(30-0)/6=35, C2=30-(0-30)/6=35, P3=30
    #   対称性より t=0.5 で y = 0.25*30 + 0.75*35 = 33.75 (> 点の最大 y=30)
    arch = ((0.0, 0.0), (20.0, 30.0), (40.0, 30.0), (60.0, 0.0))
    arch_rect = item_bounds(Curve(id="c_arch", name="山", points=arch, closed=False))
    assert arch_rect.left == pytest.approx(0.0, abs=TOL)
    assert arch_rect.right == pytest.approx(60.0, abs=TOL)
    assert arch_rect.top == pytest.approx(0.0, abs=TOL)
    assert arch_rect.bottom == pytest.approx(33.75, abs=TOL)

    # 4) 開いた非対称 3 点曲線 (0,0)(30,30)(60,30):
    #   区間1 y: P0=30, C1=35, C2=30, P3=30 → 3 t^2 - 4 t + 1 = 0 → t=1/3 で y = 30 + 20/9
    asym = ((0.0, 0.0), (30.0, 30.0), (60.0, 30.0))
    asym_rect = item_bounds(Curve(id="c_asym", name="非対称", points=asym, closed=False))
    assert asym_rect.bottom == pytest.approx(30.0 + 20.0 / 9.0, abs=TOL)

    # 線の太さは範囲に含めない
    thick = Curve(id="c_thick", name="太線", points=arch, closed=False, stroke=Stroke("#1F77B4", 12.0))
    assert item_bounds(thick) == arch_rect


def test_curve_nearest_point_and_nonzero_span() -> None:
    pts = ((0.0, 0.0), (30.0, 30.0), (60.0, 0.0))
    # 区間0 t=0.5 の厳密な点: 0.125*(0,0) + 0.375*(5,5) + 0.375*(20,30) + 0.125*(30,30) = (13.125, 16.875)
    hit = curve_nearest_point(pts, closed=False, target=(13.125, 16.875))
    assert hit is not None
    seg_idx, t, nearest, dist = hit
    assert seg_idx == 0
    assert t == pytest.approx(0.5, abs=1e-4)
    assert nearest == pytest.approx((13.125, 16.875), abs=1e-4)
    assert dist < 1e-4

    # 閉じた曲線の閉じる区間(区間2)の頂点 (30.0, -3.75) にも当たる
    hit_closed = curve_nearest_point(pts, closed=True, target=(30.0, -3.75))
    assert hit_closed is not None
    assert hit_closed[0] == 2
    assert hit_closed[1] == pytest.approx(0.5, abs=1e-4)
    assert hit_closed[3] < 1e-4

    # 全部同じ場所の点は広がり 0 として弾ける
    assert not curve_has_nonzero_span(((10.0, 10.0),))
    assert not curve_has_nonzero_span(((10.0, 10.0), (10.0, 10.0), (10.0, 10.0)))
    assert not curve_has_nonzero_span(((10.0, 10.0), (10.05, 10.0)))
    assert curve_has_nonzero_span(((10.0, 10.0), (10.2, 10.0)))


def test_group_noop_for_single_group_preserves_z_order_duplicate_and_roundtrip(tmp_path: Path) -> None:
    b1 = Box(id="b1", name="箱1", kind="rect", x=10.0, y=10.0, w=20.0, h=15.0)
    c1 = Curve(id="c1", name="曲線1", points=((0.0, 0.0), (30.0, 30.0), (60.0, 0.0)), closed=True)
    b2 = Box(id="b2", name="箱2", kind="rect", x=80.0, y=10.0, w=20.0, h=15.0)
    doc = Document(pages=(Page(id="p1", name="論文用", width=180.0, height=100.0, items=(b1, c1, b2)),))

    # b1 と b2(間に c1 がある)をまとめても重ね順は変わらない
    grouped = group_items(doc, "p1", ("b1", "b2"))
    assert [i.id for i in grouped.pages[0].items] == ["b1", "c1", "b2"]
    gid = grouped.pages[0].items[0].group
    assert gid is not None and grouped.pages[0].items[2].group == gid and grouped.pages[0].items[1].group is None

    # 1 つのまとまりだけを選んで再度 group_items しても何も変わらない(同じ Document)
    assert group_items(grouped, "p1", ("b1", "b2")) is grouped
    assert group_items(grouped, "p1", ("b1",)) is grouped

    # まとまりを複製すると新しいまとまり ID になる
    duped, new_ids = duplicate_items(grouped, "p1", ("b1", "b2"))
    by_id = {i.id: i for i in duped.pages[0].items}
    assert by_id[new_ids[0]].group is not None
    assert by_id[new_ids[0]].group == by_id[new_ids[1]].group
    assert by_id[new_ids[0]].group != gid

    # 保存して読み直しても閉じた曲線とまとまりが一致する
    path = tmp_path / "t9_curve_group.folica"
    save_document(duped, path)
    assert load_document(path) == duped

    # ばらすと元のまとまりが外れ、重ね順もそのまま
    ungrouped = ungroup_items(grouped, "p1", ("b1", "b2"))
    assert [i.id for i in ungrouped.pages[0].items] == ["b1", "c1", "b2"]
    assert all(i.group is None for i in ungrouped.pages[0].items)
