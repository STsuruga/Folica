"""model/layers.py・align.py・arrange.py の鍵・隠す・まとまり・重ね順の決まりを検証する(Qt 非依存)。"""

from __future__ import annotations

import pytest

from folica.model.align import compute_move_snap
from folica.model.arrange import apply_arrange, plan_arrange, unit_bounds
from folica.model.document import Arrow, Box, Curve, Document, Graph, Page, Project, RichText, Run, Text, validate_document
from folica.model.layers import (
    can_step_z_order,
    cleanup_singleton_groups,
    delete_unlocked_visible_items,
    drop_reorder_items,
    duplicate_visible_items,
    expand_move_ids,
    rename_item,
    resolve_drop_slot,
    select_layer_range,
    set_item_hidden,
    set_items_locked,
    step_z_order,
)


def _box(item_id: str, x: float, y: float, w: float = 20.0, h: float = 10.0, **kw) -> Box:
    return Box(id=item_id, name=item_id, kind="rect", x=x, y=y, w=w, h=h, **kw)


def _doc(items: tuple) -> Document:
    has_g = any(isinstance(i, Graph) for i in items)
    projects = {"j1": Project(id="j1", file_name="s.gra", data=b"g")} if has_g else {}
    return Document(pages=(Page(id="p1", name="論文用", width=180.0, height=100.0, items=items),), projects=projects)


def test_lock_applies_to_whole_group_and_hidden_applies_individually() -> None:
    b1 = _box("b1", 10.0, 10.0, group="g1")
    b2 = _box("b2", 40.0, 10.0, group="g1", hidden=True)
    b3 = _box("b3", 80.0, 10.0)
    doc = _doc((b1, b2, b3))

    # まとまりの 1 つに鍵を掛けると、隠したものを含めまとまり全体に掛かる
    locked_doc = set_items_locked(doc, "p1", ("b1",), True)
    by_id = {i.id: i for i in locked_doc.pages[0].items}
    assert by_id["b1"].locked is True and by_id["b2"].locked is True and by_id["b3"].locked is False
    # 同じ状態なら元の Document を返す
    assert set_items_locked(locked_doc, "p1", ("b2",), True) is locked_doc

    # 外すときもまとまり全体から外れる
    unlocked_doc = set_items_locked(locked_doc, "p1", ("b2",), False)
    assert all(not i.locked for i in unlocked_doc.pages[0].items)

    # 隠すは 1 つずつ(まとまりのほかには広がらない)
    hid_doc = set_item_hidden(doc, "p1", "b1", True)
    by_id2 = {i.id: i for i in hid_doc.pages[0].items}
    assert by_id2["b1"].hidden is True and by_id2["b2"].hidden is True and by_id2["b3"].hidden is False
    shown_doc = set_item_hidden(hid_doc, "p1", "b1", False)
    by_id3 = {i.id: i for i in shown_doc.pages[0].items}
    assert by_id3["b1"].hidden is False and by_id3["b2"].hidden is True


def test_delete_and_duplicate_respect_lock_hidden_and_dissolve_singleton_groups() -> None:
    b1 = _box("b1", 10.0, 10.0, group="g1")
    b2 = _box("b2", 40.0, 10.0, group="g1", hidden=True)
    b3 = _box("b3", 70.0, 10.0, group="g2")
    b4 = _box("b4", 100.0, 10.0, group="g2")
    b5 = _box("b5", 130.0, 10.0, group="g2", hidden=True)
    b_lock = _box("bl", 10.0, 50.0, locked=True)
    doc = _doc((b1, b2, b3, b4, b5, b_lock))

    # Delete: 見えている鍵なしだけ消す。b1 を消すと隠れた b2 が 1 つだけ残る → まとまりなしになる
    # b3 だけ消すと b4 と隠れた b5 の 2 つが残る(隠したものも数える) → g2 は維持
    after_del, deleted, skipped = delete_unlocked_visible_items(doc, "p1", ("b1", "b2", "b3", "bl"), ungrouped=True)
    assert deleted == ("b1", "b3")
    assert skipped is True
    by_id = {i.id: i for i in after_del.pages[0].items}
    assert "b1" not in by_id and "b3" not in by_id
    assert "bl" in by_id and "b2" in by_id
    assert by_id["b2"].group is None
    assert by_id["b4"].group == "g2" and by_id["b5"].group == "g2"
    validate_document(after_del)

    # 鍵付きだけ消そうとすると変わらず skipped=True
    same_doc, deleted_none, skipped2 = delete_unlocked_visible_items(doc, "p1", ("bl",))
    assert same_doc is doc and deleted_none == () and skipped2 is True

    # 複製: 見えているものだけ複製。鍵付きも複製でき、複製は鍵なし。1 つだけのまとまりは解消される
    duped, new_ids = duplicate_visible_items(doc, "p1", ("b1", "b2", "bl"))
    assert len(new_ids) == 2  # b2 は隠れているので複製されない
    by_id_d = {i.id: i for i in duped.pages[0].items}
    copy_b1, copy_bl = by_id_d[new_ids[0]], by_id_d[new_ids[1]]
    assert copy_b1.group is None
    assert copy_bl.locked is False
    # 2 つ見えているまとまりを複製すると、新しいまとまり ID を持つ
    duped2, new_ids2 = duplicate_visible_items(doc, "p1", ("b3", "b4", "b5"))
    assert len(new_ids2) == 2
    by_id_d2 = {i.id: i for i in duped2.pages[0].items}
    assert by_id_d2[new_ids2[0]].group is not None
    assert by_id_d2[new_ids2[0]].group == by_id_d2[new_ids2[1]].group
    assert by_id_d2[new_ids2[0]].group != "g2"
    validate_document(duped2)


def test_hidden_group_member_moves_with_group_but_excluded_from_bounds_snap_and_locked_blocks_group() -> None:
    ref = _box("ref", 10.0, 10.0, 20.0, 10.0)
    vis = _box("vis", 50.0, 30.0, 10.0, 10.0, group="g1")
    hid = _box("hid", 120.0, 80.0, 10.0, 10.0, group="g1", hidden=True)
    target_snap = _box("snap", 90.0, 30.0, 10.0, 10.0)
    doc = _doc((ref, vis, hid, target_snap))
    page = doc.pages[0]

    # expand_move_ids: 通常選択は隠れた仲間を含める、ダイレクト選択は含めない
    assert expand_move_ids(page, ("vis",), ungrouped=False) == ("vis", "hid")
    assert expand_move_ids(page, ("vis",), ungrouped=True) == ("vis",)

    # 吸い付き計算には hid を入れない(vis の右端 60 -> 90 へ +30 でスナップ。hid の位置は無関係)
    snap = compute_move_snap(page, ("vis", "hid"), 29.0, 0.0, threshold_mm=2.0)
    assert snap.dx == pytest.approx(30.0)
    assert any(g.axis == "x" and g.value == pytest.approx(90.0) for g in snap.guides)

    # そろえる: 単位の枠は vis のみで計算し、hid も同じ移動量で一緒に動く
    assert unit_bounds(page, ("vis",), use_frames=True, graph_frames={}).x == pytest.approx(50.0)
    plan = plan_arrange(page, ("ref", "vis"), "t", to_page=False, use_frames=True, graph_frames={})
    assert plan is not None
    assert plan.moves["vis"] == (0.0, -20.0)
    assert plan.moves["hid"] == (0.0, -20.0)
    assert len(plan.targets) == 1 and plan.targets[0].y == pytest.approx(10.0)
    aligned = apply_arrange(doc, "p1", plan)
    by_id = {i.id: i for i in aligned.pages[0].items}
    assert by_id["vis"].y == pytest.approx(10.0) and by_id["hid"].y == pytest.approx(60.0)  # type: ignore[attr-defined]

    # まとまりの隠れた仲間だけ鍵が掛かっていても、通常選択ではまとまり全体が動かない
    doc_hl = _doc((ref, vis, _box("hid", 120.0, 80.0, 10.0, 10.0, group="g1", hidden=True, locked=True)))
    assert expand_move_ids(doc_hl.pages[0], ("vis",), ungrouped=False) == ()
    plan_hl = plan_arrange(doc_hl.pages[0], ("ref", "vis"), "t", to_page=False, use_frames=True, graph_frames={})
    assert plan_hl is not None and dict(plan_hl.moves) == {}


def test_drop_reorder_and_step_z_order_respect_groups_and_hidden_items() -> None:
    # 奥→手前: a, g1(G), g2(G, hidden), b, c
    # UI 上→下(手前→奥): [c, b, g2, g1, a]
    a = _box("a", 0.0, 0.0)
    g1 = _box("g1", 10.0, 0.0, group="G")
    g2 = _box("g2", 20.0, 0.0, group="G", hidden=True)
    b = _box("b", 30.0, 0.0)
    c = _box("c", 40.0, 0.0)
    doc = _doc((a, g1, g2, b, c))

    # 1) まとまりの 1 つ(g1)を最前面(UI slot 0)へドロップ → g1, g2 が中の順(奥 g1 → 手前 g2)のまま一緒に動く
    d1 = drop_reorder_items(doc, "p1", ("g1",), 0)
    assert [i.id for i in d1.pages[0].items] == ["a", "b", "c", "g1", "g2"]

    # 2) c を G の間(UI slot 3: g2 と g1 の間)へドロップしても割り込まず、G の外へ収まる
    snapped = resolve_drop_slot(doc.pages[0], ("c",), 3)
    assert snapped in (2, 4)
    d2 = drop_reorder_items(doc, "p1", ("c",), 3)
    order2 = [i.id for i in d2.pages[0].items]
    assert abs(order2.index("g1") - order2.index("g2")) == 1

    # 3) 元と同じ場所へドロップすると doc をそのまま返す(履歴を増やさない)
    assert drop_reorder_items(doc, "p1", ("c",), 0) is doc
    assert drop_reorder_items(doc, "p1", ("g1",), 2) is doc

    # 4) Ctrl+] / Ctrl+[ 相当: まとまりごとに 1 つ手前・奥へ。端では何もしない
    f1 = step_z_order(doc, "p1", ("g1",), forward=True)
    assert [i.id for i in f1.pages[0].items] == ["a", "b", "g1", "g2", "c"]
    f2 = step_z_order(f1, "p1", ("g1",), forward=True)
    assert [i.id for i in f2.pages[0].items] == ["a", "b", "c", "g1", "g2"]
    assert not can_step_z_order(f2.pages[0], ("g1",), forward=True)
    assert step_z_order(f2, "p1", ("g1",), forward=True) is f2

    # a を手前へ 1 歩 → まとまり G を丸ごと飛び越えて割り込まない
    jump = step_z_order(doc, "p1", ("a",), forward=True)
    assert [i.id for i in jump.pages[0].items] == ["g1", "g2", "a", "b", "c"]
    assert not can_step_z_order(doc.pages[0], ("a",), forward=False)
    assert step_z_order(doc, "p1", ("a",), forward=False) is doc

    # 隠した要素も並びの 1 つとして正しく動く
    hid_solo = _doc((_box("a", 0.0, 0.0), _box("h", 10.0, 0.0, hidden=True), _box("b", 20.0, 0.0)))
    assert [i.id for i in step_z_order(hid_solo, "p1", ("h",), forward=True).pages[0].items] == ["a", "b", "h"]

    # 離れて並んだ無関係なまとまりがあっても、最前面要素への forward は no-op
    non_contig = _doc((_box("x1", 0.0, 0.0, group="X"), _box("m", 10.0, 0.0), _box("x2", 20.0, 0.0, group="X"), _box("top", 30.0, 0.0)))
    assert not can_step_z_order(non_contig.pages[0], ("top",), forward=True)
    assert step_z_order(non_contig, "p1", ("top",), forward=True) is non_contig


def test_rename_cleanup_and_range_selection() -> None:
    t = Text(id="t1", name="文字", x=0.0, y=0.0, text=RichText(((Run("abc"),),), "Arial", 8.0, "#111111"))
    b = _box("b1", 10.0, 0.0, group="solo")
    c = Curve(id="c1", name="曲線", points=((0.0, 0.0), (10.0, 10.0)))
    a = Arrow(id="a1", name="矢印", x1=0.0, y1=0.0, x2=10.0, y2=0.0)
    doc = _doc((t, b, c, a))

    assert rename_item(doc, "p1", "b1", "   ") is doc
    assert rename_item(doc, "p1", "t1", "新名前") is doc
    renamed = rename_item(doc, "p1", "b1", "  新しい箱  ")
    assert next(i for i in renamed.pages[0].items if i.id == "b1").name == "新しい箱"

    cleaned = cleanup_singleton_groups(doc, "p1")
    assert next(i for i in cleaned.pages[0].items if i.id == "b1").group is None

    # 範囲選択(UI 順: a1, c1, b1, t1)
    assert select_layer_range(doc.pages[0], "a1", "b1") == ("a1", "c1", "b1")
    assert select_layer_range(doc.pages[0], "b1", "a1") == ("b1", "c1", "a1")
