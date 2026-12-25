"""arrange.py と align.py のそろえる・間隔・幅高さ・単位・基準・枠の仕様を検証する(Qt 非依存)。"""

from __future__ import annotations

import pytest

from folica.model.align import collect_snap_targets
from folica.model.arrange import (
    apply_arrange,
    has_graph_unit,
    plan_arrange,
    promote_unit_to_front,
    selection_units,
    unit_label,
)
from folica.model.document import Arrow, Box, Curve, Document, Graph, Page, Project, RichText, Run, Text
from folica.model.edit import duplicate_items
from folica.model.geometry import Rect, arrow_endpoints

TOL = 1e-9


def _page(items: tuple, *, width: float = 180.0, height: float = 100.0) -> Page:
    return Page(id="p1", name="論文用", width=width, height=height, kind="paper", items=items)


def _doc(items: tuple, *, width: float = 180.0, height: float = 100.0) -> Document:
    has_graph = any(isinstance(i, Graph) for i in items)
    projects = {"j1": Project(id="j1", file_name="sample.gra", data=b"g")} if has_graph else {}
    return Document(pages=(_page(items, width=width, height=height),), projects=projects)


def _box(item_id: str, x: float, y: float, w: float, h: float, **kw) -> Box:
    return Box(id=item_id, name=item_id, kind="rect", x=x, y=y, w=w, h=h, **kw)


def _rich(text: str) -> RichText:
    return RichText(((Run(text),),), "Arial", 8.0, "#111111")


def _run(doc: Document, ids: tuple[str, ...], op: str, *, to_page: bool = False, use_frames: bool = True,
         graph_frames: dict | None = None, ungrouped: bool = False) -> tuple[Document, object]:
    page = doc.pages[0]
    plan = plan_arrange(
        page, ids, op, to_page=to_page, use_frames=use_frames,  # type: ignore[arg-type]
        graph_frames=graph_frames or {}, text_sizes={}, ungrouped=ungrouped,
    )
    assert plan is not None
    return apply_arrange(doc, page.id, plan), plan


@pytest.mark.parametrize(
    ("op", "bx", "by", "cx", "cy"),
    [
        ("l", 10.0, 25.0, 10.0, 5.0),
        ("c", 20.0, 25.0, 15.0, 5.0),
        ("r", 30.0, 25.0, 20.0, 5.0),
        ("t", 60.0, 10.0, 100.0, 10.0),
        ("m", 60.0, 20.0, 100.0, 0.0),
        ("b", 60.0, 30.0, 100.0, -10.0),
    ],
)
def test_dev_plan_align_table(op: str, bx: float, by: float, cx: float, cy: float) -> None:
    doc = _doc((_box("A", 10.0, 10.0, 40.0, 30.0), _box("B", 60.0, 25.0, 20.0, 10.0), _box("C", 100.0, 5.0, 30.0, 50.0)))
    after, _plan = _run(doc, ("A", "B", "C"), op)
    items = {i.id: i for i in after.pages[0].items}
    assert (items["A"].x, items["A"].y) == (pytest.approx(10.0, abs=TOL), pytest.approx(10.0, abs=TOL))  # type: ignore[attr-defined]
    assert (items["B"].x, items["B"].y) == (pytest.approx(bx, abs=TOL), pytest.approx(by, abs=TOL))  # type: ignore[attr-defined]
    assert (items["C"].x, items["C"].y) == (pytest.approx(cx, abs=TOL), pytest.approx(cy, abs=TOL))  # type: ignore[attr-defined]


def test_dev_plan_distribute_horizontal_and_vertical() -> None:
    doc_h = _doc((_box("A", 10.0, 10.0, 40.0, 30.0), _box("B", 60.0, 25.0, 20.0, 10.0), _box("C", 100.0, 5.0, 30.0, 50.0)))
    after_h, plan_h = _run(doc_h, ("A", "B", "C"), "dh")
    items_h = {i.id: i for i in after_h.pages[0].items}
    assert items_h["A"].x == pytest.approx(10.0, abs=TOL)  # type: ignore[attr-defined]
    assert items_h["B"].x == pytest.approx(65.0, abs=TOL)  # type: ignore[attr-defined]
    assert items_h["C"].x == pytest.approx(100.0, abs=TOL)  # type: ignore[attr-defined]
    assert plan_h.line is None  # type: ignore[attr-defined]

    doc_v = _doc((_box("p1", 0.0, 0.0, 10.0, 10.0), _box("p2", 0.0, 12.0, 10.0, 10.0), _box("p3", 0.0, 40.0, 10.0, 10.0)))
    after_v, plan_v = _run(doc_v, ("p1", "p2", "p3"), "dv", to_page=True)
    items_v = {i.id: i for i in after_v.pages[0].items}
    assert items_v["p2"].y == pytest.approx(20.0, abs=TOL)  # type: ignore[attr-defined]
    assert plan_v.line is None  # type: ignore[attr-defined]


def test_graph_align_frame_vs_outer() -> None:
    a = _box("A", 10.0, 10.0, 40.0, 30.0)
    g = Graph(id="G", name="グラフ G", x=10.0, y=10.0, w=80.0, h=60.0, project="j1")
    frames = {"G": (Rect(14.0, 3.0, 60.0, 45.0),)}
    doc = _doc((a, g))

    after_frame, _ = _run(doc, ("A", "G"), "l", use_frames=True, graph_frames=frames)
    assert after_frame.pages[0].items[1].x == pytest.approx(-4.0, abs=TOL)  # type: ignore[attr-defined]

    after_outer, _ = _run(doc, ("A", "G"), "l", use_frames=False, graph_frames=frames)
    assert after_outer.pages[0].items[1].x == pytest.approx(10.0, abs=TOL)  # type: ignore[attr-defined]

    # 枠辞書に無いグラフは use_frames=True でも外側を使う
    after_missing, _ = _run(doc, ("A", "G"), "l", use_frames=True, graph_frames={})
    assert after_missing.pages[0].items[1].x == pytest.approx(10.0, abs=TOL)  # type: ignore[attr-defined]

    # align.py の吸い付きでも graph_frames={} は軸枠を含めない
    targets = collect_snap_targets(doc.pages[0], exclude_ids=("A",), graph_frames={})
    assert (10.0 + 14.0) not in targets.xs
    assert 10.0 in targets.xs and 90.0 in targets.xs


def test_single_item_and_to_page_and_match_graph_width() -> None:
    b = _box("B", 60.0, 25.0, 20.0, 10.0)
    after_c, _ = _run(_doc((b,)), ("B",), "c")
    assert after_c.pages[0].items[0].x == pytest.approx(80.0, abs=TOL)  # type: ignore[attr-defined]
    after_b, _ = _run(_doc((b,)), ("B",), "b")
    assert after_b.pages[0].items[0].y == pytest.approx(90.0, abs=TOL)  # type: ignore[attr-defined]

    doc_ab = _doc((_box("A", 10.0, 10.0, 40.0, 30.0), b))
    after_r, _ = _run(doc_ab, ("A", "B"), "r", to_page=True)
    for item in after_r.pages[0].items:
        assert item.x + item.w == pytest.approx(180.0, abs=TOL)  # type: ignore[attr-defined]

    g1 = Graph(id="G1", name="G1", x=10.0, y=10.0, w=80.0, h=60.0, project="j1")
    g2 = Graph(id="G2", name="G2", x=100.0, y=10.0, w=50.0, h=40.0, project="j1")
    frames = {"G1": (Rect(14.0, 3.0, 60.0, 45.0),), "G2": (Rect(10.0, 3.0, 35.0, 25.0),)}
    doc_g = _doc((g1, g2))

    after_wf, _ = _run(doc_g, ("G1", "G2"), "sw", use_frames=True, graph_frames=frames)
    ng2_f = after_wf.pages[0].items[1]
    assert isinstance(ng2_f, Graph)
    assert (ng2_f.x, ng2_f.y, ng2_f.w) == (pytest.approx(100.0, abs=TOL), pytest.approx(10.0, abs=TOL), pytest.approx(75.0, abs=TOL))

    after_wo, _ = _run(doc_g, ("G1", "G2"), "sw", use_frames=False, graph_frames=frames)
    ng2_o = after_wo.pages[0].items[1]
    assert isinstance(ng2_o, Graph)
    assert (ng2_o.x, ng2_o.y, ng2_o.w) == (pytest.approx(100.0, abs=TOL), pytest.approx(10.0, abs=TOL), pytest.approx(80.0, abs=TOL))


def test_locked_target_connected_arrow_and_group_relative_pos() -> None:
    doc_lock = _doc((_box("A", 10.0, 10.0, 40.0, 30.0), _box("B", 60.0, 25.0, 20.0, 10.0, locked=True)))
    after_lock, plan_lock = _run(doc_lock, ("A", "B"), "l")
    assert after_lock == doc_lock
    assert dict(plan_lock.moves) == {}  # type: ignore[attr-defined]
    assert plan_lock.targets == ()  # type: ignore[attr-defined]
    assert plan_lock.line is None  # type: ignore[attr-defined]

    b1, b2 = _box("B1", 10.0, 10.0, 20.0, 10.0), _box("B2", 60.0, 10.0, 20.0, 10.0)
    arrow = Arrow(id="AR", name="矢印", x1=9.0, y1=8.0, x2=7.0, y2=6.0, from_id="B1", to_id="B2")
    doc_ar = _doc((b1, b2, arrow))
    assert len(selection_units(doc_ar.pages[0], ("B1", "B2", "AR"))) == 2
    after_ar, _ = _run(doc_ar, ("B1", "B2", "AR"), "l")
    by_id = {i.id: i for i in after_ar.pages[0].items}
    ar_after = by_id["AR"]
    assert isinstance(ar_after, Arrow)
    assert (ar_after.x1, ar_after.y1, ar_after.x2, ar_after.y2) == (9.0, 8.0, 7.0, 6.0)
    assert arrow_endpoints(ar_after, by_id) == ((20.0, 15.0), (20.0, 15.0))

    m1 = _box("M1", 50.0, 30.0, 10.0, 10.0, group="grp")
    m2 = _box("M2", 65.0, 42.0, 10.0, 10.0, group="grp")
    ref = _box("R", 10.0, 10.0, 20.0, 10.0)
    after_grp, _ = _run(_doc((ref, m1, m2)), ("R", "M1", "M2"), "t")
    gm = {i.id: i for i in after_grp.pages[0].items}
    assert (gm["M2"].x - gm["M1"].x) == pytest.approx(15.0, abs=TOL)  # type: ignore[attr-defined]
    assert (gm["M2"].y - gm["M1"].y) == pytest.approx(12.0, abs=TOL)  # type: ignore[attr-defined]
    assert gm["M1"].y == pytest.approx(10.0, abs=TOL)  # type: ignore[attr-defined]


def test_labels_graph_unit_keep_ratio_unresizable_promote_and_duplicate_order() -> None:
    g_in = Graph(id="g_in", name="組G", x=0.0, y=0.0, w=20.0, h=20.0, project="j1", group="grp")
    b_in = _box("b_in", 30.0, 0.0, 10.0, 10.0, group="grp")
    t_empty = Text(id="t0", name="空文字", x=0.0, y=0.0, text=_rich("   \n  "))
    t_12 = Text(id="t12", name="12字", x=0.0, y=0.0, text=_rich("123456\n 789012"))
    t_13 = Text(id="t13", name="13字", x=0.0, y=0.0, text=_rich("あいうえおかきくけこさしす"))
    page = _page((g_in, b_in, t_empty, t_12, t_13))

    grp_units = selection_units(page, ("g_in", "b_in"))
    assert not has_graph_unit(page, grp_units, ungrouped=False)
    solo_units = selection_units(page, ("g_in",), ungrouped=True)
    assert has_graph_unit(page, solo_units, ungrouped=True)
    assert unit_label(page, grp_units[0]) == "まとまり"
    assert unit_label(page, ("t0",)) == "空文字"
    assert unit_label(page, ("t12",)) == "123456 78901…"
    t_exact12 = Text(id="tx", name="x", x=0.0, y=0.0, text=_rich("123456  \n78901"))
    page_x = _page((t_exact12, t_13, t_empty, g_in, b_in))
    assert unit_label(page_x, ("tx",)) == "123456 78901"
    assert unit_label(page, ("t13",)) == "あいうえおかきくけこさし…"
    assert t_13.text.paragraphs[0][0].text == "あいうえおかきくけこさしす"

    # keep_ratio=True の sw / sh と 4 mm 下限クランプ
    ref_big = _box("ref", 0.0, 0.0, 60.0, 40.0)
    ratio_b = _box("rb", 80.0, 0.0, 20.0, 10.0, keep_ratio=True)
    after_sw, _ = _run(_doc((ref_big, ratio_b)), ("ref", "rb"), "sw")
    sw_item = after_sw.pages[0].items[1]
    assert isinstance(sw_item, Box)
    assert (sw_item.w, sw_item.h) == (pytest.approx(60.0, abs=TOL), pytest.approx(30.0, abs=TOL))
    after_sh, _ = _run(_doc((ref_big, ratio_b)), ("ref", "rb"), "sh")
    sh_item = after_sh.pages[0].items[1]
    assert isinstance(sh_item, Box)
    assert (sh_item.w, sh_item.h) == (pytest.approx(80.0, abs=TOL), pytest.approx(40.0, abs=TOL))

    tiny_ref = _box("tr", 0.0, 0.0, 2.0, 2.0)
    after_min, _ = _run(_doc((tiny_ref, ratio_b)), ("tr", "rb"), "sw")
    min_item = after_min.pages[0].items[1]
    assert (min_item.w, min_item.h) == (pytest.approx(8.0, abs=TOL), pytest.approx(4.0, abs=TOL))  # type: ignore[attr-defined]

    # 文字・矢印・曲線・まとまりしか相手が無いときの sw/sh は None
    p_non = _page((
        _box("r", 0.0, 0.0, 20.0, 10.0),
        Text(id="t", name="文字", x=0.0, y=0.0, text=_rich("abc")),
        Arrow(id="a", name="矢", x1=0.0, y1=0.0, x2=10.0, y2=0.0),
        Curve(id="c", name="曲", points=((0.0, 0.0), (10.0, 10.0))),
        _box("g1", 0.0, 0.0, 10.0, 10.0, group="g"),
        _box("g2", 10.0, 0.0, 10.0, 10.0, group="g"),
    ))
    assert plan_arrange(p_non, ("r", "t", "a", "c", "g1", "g2"), "sw", to_page=False, use_frames=True, graph_frames={}) is None
    assert plan_arrange(p_non, ("r", "t", "a", "c", "g1", "g2"), "sh", to_page=False, use_frames=True, graph_frames={}) is None

    # promote_unit_to_front
    assert promote_unit_to_front(p_non, ("r", "t", "a"), "a") == ("a", "r", "t")
    assert promote_unit_to_front(p_non, ("r",), "r") == ("r",)

    # duplicate_items が選んだ順(重ね順と逆)で new_ids を返す
    doc_dup = _doc((_box("first", 0.0, 0.0, 10.0, 10.0), _box("second", 20.0, 0.0, 10.0, 10.0)))
    dup_doc, new_ids = duplicate_items(doc_dup, "p1", ("second", "first"))
    by_id = {i.id: i for i in dup_doc.pages[0].items}
    assert by_id[new_ids[0]].x == pytest.approx(24.0, abs=TOL)  # type: ignore[attr-defined]
    assert by_id[new_ids[1]].x == pytest.approx(4.0, abs=TOL)  # type: ignore[attr-defined]


def test_group_moves_with_arrow_connected_inside_the_group() -> None:
    ref = _box("R", 10.0, 5.0, 20.0, 10.0)
    member = _box("M", 60.0, 40.0, 20.0, 10.0, group="g")
    inner = Arrow(id="AR", name="矢印", x1=0.0, y1=0.0, x2=120.0, y2=80.0, from_id="M", group="g")
    doc = _doc((ref, member, inner))
    assert selection_units(doc.pages[0], ("R", "M", "AR")) == (("R",), ("M", "AR"))
    before = arrow_endpoints(inner, {i.id: i for i in doc.pages[0].items})
    after, _ = _run(doc, ("R", "M", "AR"), "t")
    items = {i.id: i for i in after.pages[0].items}
    dy = items["M"].y - member.y  # type: ignore[attr-defined]
    assert dy != 0.0
    moved = arrow_endpoints(items["AR"], items)  # type: ignore[arg-type]
    for (x0, y0), (x1, y1) in zip(before, moved, strict=True):
        assert (x1, y1) == (pytest.approx(x0, abs=TOL), pytest.approx(y0 + dy, abs=TOL))

    # 相手がまとまりの外なら、これまでどおり単位に入れない
    outer = Arrow(id="AR", name="矢印", x1=0.0, y1=0.0, x2=120.0, y2=80.0, from_id="R", group="g")
    assert selection_units(_page((ref, member, outer)), ("R", "M", "AR")) == (("R",), ("M",))
