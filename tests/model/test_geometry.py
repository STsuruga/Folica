"""geometry.py の矩形・軸枠・外接範囲・まとまり展開・8点リサイズを検証する(Qt 非依存)。"""

from __future__ import annotations

import math

import pytest

from folica.model.document import Arrow, Box, Curve, Graph, Page, RichText, Run, Text
from folica.model.geometry import (
    PT_TO_MM,
    Rect,
    expand_group_selection,
    graph_frame,
    item_bounds,
    resize_rect,
    union_rects,
)


def _rich(text: str, size_pt: float = 10.0) -> RichText:
    return RichText(((Run(text),),), "Arial", size_pt, "#111111")


def test_rect_properties_and_methods() -> None:
    r = Rect(10.0, 20.0, 40.0, 30.0)
    assert (r.left, r.top, r.right, r.bottom, r.cx, r.cy) == (10.0, 20.0, 50.0, 50.0, 30.0, 35.0)
    assert r.contains_rect(Rect(10.0, 20.0, 40.0, 30.0))
    assert r.contains_rect(Rect(15.0, 25.0, 10.0, 10.0))
    assert not r.contains_rect(Rect(9.9, 20.0, 10.0, 10.0))
    assert r.contains_point(10.0, 20.0)
    assert r.contains_point(51.0, 50.0, margin=1.0)
    assert not r.contains_point(51.1, 50.0, margin=1.0)
    assert r.translated(5.0, -4.0) == Rect(15.0, 16.0, 40.0, 30.0)


def test_union_rects_and_empty_error() -> None:
    assert union_rects((Rect(10.0, 20.0, 10.0, 5.0), Rect(5.0, 22.0, 30.0, 18.0))) == Rect(5.0, 20.0, 30.0, 20.0)
    with pytest.raises(ValueError, match="空"):
        union_rects(())


def test_graph_frame_estimated_and_rendered() -> None:
    g_default = Graph(id="g1", name="G1", x=10.0, y=20.0, w=80.0, h=60.0, project="j1", font_pt=None)
    u8 = 8.0 * PT_TO_MM
    f_def = graph_frame(g_default)
    assert f_def.x == pytest.approx(10.0 + 4.3 * u8)
    assert f_def.y == pytest.approx(20.0 + 0.8 * u8)
    assert f_def.w == pytest.approx(80.0 - 5.1 * u8)
    assert f_def.h == pytest.approx(60.0 - 4.2 * u8)

    g_12 = Graph(id="g2", name="G2", x=0.0, y=0.0, w=100.0, h=80.0, project="j1", font_pt=12.0)
    u12 = 12.0 * PT_TO_MM
    f_12 = graph_frame(g_12)
    assert f_12.x == pytest.approx(4.3 * u12)
    assert f_12.y == pytest.approx(0.8 * u12)
    assert f_12.w == pytest.approx(100.0 - 5.1 * u12)
    assert f_12.h == pytest.approx(80.0 - 4.2 * u12)

    # rendered_frames 指定時はグラフ左上からの mm 座標をページ座標へ変換する
    f_ren = graph_frame(g_default, rendered_frames=(Rect(14.0, 3.0, 60.0, 45.0),))
    assert f_ren == Rect(24.0, 23.0, 60.0, 45.0)


def test_item_bounds_all_five_types() -> None:
    g = Graph(id="g1", name="G", x=2.0, y=7.0, w=86.0, h=68.0, project="j1")
    t = Text(id="t1", name="T", x=5.0, y=6.0, text=_rich("ABC"))
    b1 = Box(id="b1", name="B1", kind="rect", x=0.0, y=0.0, w=20.0, h=10.0)
    b2 = Box(id="b2", name="B2", kind="rect", x=40.0, y=0.0, w=20.0, h=10.0)
    a_free = Arrow(id="a1", name="A1", x1=10.0, y1=20.0, x2=30.0, y2=5.0)
    a_conn = Arrow(id="a2", name="A2", x1=0.0, y1=0.0, x2=100.0, y2=100.0, from_id="b1", to_id="b2")
    c = Curve(id="c1", name="C", points=((5.0, 10.0), (25.0, 30.0), (15.0, 2.0)))
    by_id = {i.id: i for i in (g, t, b1, b2, a_free, a_conn, c)}

    assert item_bounds(g) == Rect(2.0, 7.0, 86.0, 68.0)
    assert item_bounds(b1) == Rect(0.0, 0.0, 20.0, 10.0)
    assert item_bounds(a_free) == Rect(10.0, 5.0, 20.0, 15.0)
    assert item_bounds(a_conn, items_by_id=by_id) == Rect(20.0, 5.0, 20.0, 0.0)
    # T9: 曲線は 3 次ベジェのふくらみ(極値)を含む外接矩形になる
    # 区間 0 y: P0=10, C1=40/3, C2=94/3, P3=30 → 51 t^2 - 44 t - 5 = 0 の解 t_y=(44+sqrt(2956))/102
    # 区間 1 x: P0=25, C1=80/3, C2=50/3, P3=15 → 12 t^2 - 14 t + 1 = 0 の解 t_x=(7-sqrt(37))/12
    t_y = (44.0 + math.sqrt(2956.0)) / 102.0
    m_y = 1.0 - t_y
    exp_max_y = 10.0 * m_y**3 + 40.0 * m_y**2 * t_y + 94.0 * m_y * t_y**2 + 30.0 * t_y**3
    t_x = (7.0 - math.sqrt(37.0)) / 12.0
    m_x = 1.0 - t_x
    exp_max_x = 25.0 * m_x**3 + 80.0 * m_x**2 * t_x + 50.0 * m_x * t_x**2 + 15.0 * t_x**3
    cb = item_bounds(c)
    assert (cb.left, cb.top, cb.right, cb.bottom) == pytest.approx((5.0, 2.0, exp_max_x, exp_max_y), abs=1e-9)

    t_est = item_bounds(t)
    assert t_est.x == 5.0 and t_est.y == 6.0 and t_est.w > 1.0 and t_est.h > 1.0
    t_exact = item_bounds(t, text_sizes={"t1": (18.5, 4.2)})
    assert t_exact == Rect(5.0, 6.0, 18.5, 4.2)


def test_expand_group_selection_filters_hidden_and_deduplicates() -> None:
    items = (
        Box(id="b1", name="1", kind="rect", x=0.0, y=0.0, w=10.0, h=10.0, group="g1"),
        Box(id="b2", name="2", kind="rect", x=20.0, y=0.0, w=10.0, h=10.0, group="g1"),
        Box(id="b3", name="3", kind="rect", x=40.0, y=0.0, w=10.0, h=10.0, group="g1", hidden=True),
        Box(id="b4", name="4", kind="rect", x=60.0, y=0.0, w=10.0, h=10.0, hidden=True),
        Box(id="b5", name="5", kind="rect", x=80.0, y=0.0, w=10.0, h=10.0),
    )
    page = Page(id="p1", name="論文用", width=180.0, height=100.0, items=items)
    assert expand_group_selection(page, ("b1", "b1", "b4", "b5", "missing")) == ("b1", "b5", "b2")


@pytest.mark.parametrize(
    ("handle", "tx", "ty", "expected"),
    [
        ("nw", 5.0, 10.0, Rect(5.0, 10.0, 45.0, 30.0)),
        ("n", 99.0, 10.0, Rect(10.0, 10.0, 40.0, 30.0)),
        ("ne", 60.0, 10.0, Rect(10.0, 10.0, 50.0, 30.0)),
        ("e", 65.0, 99.0, Rect(10.0, 20.0, 55.0, 20.0)),
        ("se", 70.0, 50.0, Rect(10.0, 20.0, 60.0, 30.0)),
        ("s", 99.0, 55.0, Rect(10.0, 20.0, 40.0, 35.0)),
        ("sw", 0.0, 55.0, Rect(0.0, 20.0, 50.0, 35.0)),
        ("w", 0.0, 99.0, Rect(0.0, 20.0, 50.0, 20.0)),
    ],
)
def test_resize_rect_all_eight_handles(handle, tx: float, ty: float, expected: Rect) -> None:
    orig = Rect(10.0, 20.0, 40.0, 20.0)
    assert resize_rect(orig, handle, tx, ty, keep_ratio=False, min_size=4.0) == expected


def test_resize_rect_min_size_clamp_and_keep_ratio() -> None:
    orig = Rect(10.0, 20.0, 40.0, 20.0)

    # 最小サイズクランプ
    clamped = resize_rect(orig, "se", 0.0, 0.0, keep_ratio=False, min_size=5.0)
    assert clamped == Rect(10.0, 20.0, 5.0, 5.0)

    # 角ハンドルで縦横比維持・対角(nw=10,20)固定
    r_se = resize_rect(orig, "se", 90.0, 45.0, keep_ratio=True, min_size=4.0)
    assert (r_se.left, r_se.top) == (pytest.approx(10.0), pytest.approx(20.0))
    assert r_se.w / r_se.h == pytest.approx(2.0)

    # nw ハンドルで対角(se=50,40)固定
    r_nw = resize_rect(orig, "nw", -10.0, 10.0, keep_ratio=True, min_size=4.0)
    assert (r_nw.right, r_nw.bottom) == (pytest.approx(50.0), pytest.approx(40.0))
    assert r_nw.w / r_nw.h == pytest.approx(2.0)

    # 辺ハンドル(e)で対辺(left=10)と縦中心(cy=30)固定
    r_e = resize_rect(orig, "e", 70.0, 20.0, keep_ratio=True, min_size=4.0)
    assert r_e.left == pytest.approx(10.0)
    assert r_e.cy == pytest.approx(30.0)
    assert r_e.w / r_e.h == pytest.approx(2.0)
