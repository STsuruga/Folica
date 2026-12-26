"""edit.py の全編集操作が不変性を保ち正しく動作することを検証する。"""

from __future__ import annotations

import pytest

from folica.model.document import (
    Arrow,
    Box,
    Curve,
    Document,
    Graph,
    Page,
    Project,
    RichText,
    Run,
    Text,
    validate_document,
)
from folica.model.edit import (
    add_item,
    add_items,
    add_page,
    add_project,
    bring_forward,
    bring_to_front,
    delete_items,
    duplicate_items,
    get_page,
    group_items,
    move_items,
    remove_page,
    reorder_items,
    replace_item,
    replace_page,
    replace_project_data,
    send_backward,
    send_to_back,
    ungroup_items,
    update_item,
    update_items,
    update_page,
)


def _base_doc() -> Document:
    p1 = Page(
        id="p1",
        name="論文用",
        width=180.0,
        height=100.0,
        items=(
            Box(id="b1", name="箱1", kind="rect", x=0.0, y=0.0, w=20.0, h=10.0),
            Box(id="b2", name="箱2", kind="rect", x=40.0, y=0.0, w=20.0, h=10.0),
            Arrow(id="a1", name="矢印1", x1=20.0, y1=5.0, x2=40.0, y2=5.0, from_id="b1", to_id="b2"),
            Curve(id="c1", name="曲線1", points=((0.0, 20.0), (10.0, 30.0))),
        ),
    )
    return Document(pages=(p1,))


def test_page_operations_and_immutability() -> None:
    doc = _base_doc()
    orig = doc

    with pytest.raises(ValueError, match="最後のページ"):
        remove_page(doc, "p1")

    slide = Page(id="p2", name="スライド用", width=338.7, height=190.5, kind="slide")
    doc2 = add_page(doc, slide, index=0)
    assert [p.id for p in doc2.pages] == ["p2", "p1"]
    assert [p.id for p in orig.pages] == ["p1"]

    with pytest.raises(ValueError, match="すでに使われて"):
        add_page(doc2, slide)

    doc3 = update_page(doc2, "p2", name="発表用", width=254.0, height=190.5, kind="slide")
    assert get_page(doc3, "p2").name == "発表用"
    assert get_page(doc3, "p2").width == 254.0
    assert get_page(doc2, "p2").name == "スライド用"

    replaced = Page(id="p2", name="差替", width=200.0, height=120.0, kind="paper")
    doc4 = replace_page(doc3, replaced)
    assert get_page(doc4, "p2") == replaced

    doc5 = remove_page(doc4, "p2")
    assert [p.id for p in doc5.pages] == ["p1"]
    validate_document(doc5)


def test_add_project_and_item_operations() -> None:
    doc = _base_doc()
    proj = Project(id="j1", file_name="data.gra", data=b"abc")
    doc2 = add_project(doc, proj)
    assert "j1" not in doc.projects
    assert doc2.projects["j1"] == proj

    with pytest.raises(ValueError, match="すでに存在"):
        add_project(doc2, proj)
    with pytest.raises(ValueError, match="使えない文字"):
        add_project(doc2, Project(id="../x", file_name="x.gra", data=b""))

    graph = Graph(id="g1", name="グラフ1", x=1.0, y=2.0, w=50.0, h=40.0, project="j1")
    text = Text(id="t1", name="文字1", x=5.0, y=6.0, text=RichText(((Run("A"),),), "Arial", 8.0, "#111111"))
    doc3 = add_item(doc2, "p1", graph)
    doc4 = add_items(doc3, "p1", (text,))
    assert len(get_page(doc, "p1").items) == 4
    assert len(get_page(doc4, "p1").items) == 6

    doc5 = update_item(doc4, "p1", "t1", name="見出し", x=15.0)
    assert get_page(doc5, "p1").items[-1].name == "見出し"
    assert get_page(doc4, "p1").items[-1].name == "文字1"

    with pytest.raises(ValueError, match="ID は変更できません"):
        update_item(doc5, "p1", "t1", id="t2")

    new_graph = Graph(id="g1", name="新グラフ", x=10.0, y=20.0, w=60.0, h=50.0, project="j1")
    doc6 = replace_item(doc5, "p1", new_graph)
    assert [i for i in get_page(doc6, "p1").items if i.id == "g1"][0] == new_graph
    validate_document(doc6)


def test_move_items_respects_lock_and_shifts_all_types() -> None:
    doc = _base_doc()
    doc = update_item(doc, "p1", "b1", locked=True)
    doc = add_items(
        doc,
        "p1",
        (
            Arrow(id="a_free", name="自由矢印", x1=20.0, y1=5.0, x2=40.0, y2=5.0),
            Arrow(id="a_from", name="始点接続", x1=20.0, y1=5.0, x2=60.0, y2=20.0, from_id="b1"),
            Arrow(id="a_to", name="終点接続", x1=5.0, y1=25.0, x2=40.0, y2=5.0, to_id="b2"),
        ),
    )

    # 両方つながった矢印だけを動かしても変わらず、同じ Document を返す
    assert move_items(doc, "p1", ("a1",), 5.0, -3.0) == doc

    moved = move_items(doc, "p1", ("b1", "a1", "a_free", "a_from", "a_to", "c1"), 5.0, -3.0, respect_lock=True)
    items = {i.id: i for i in get_page(moved, "p1").items}
    a1, a_free, a_from, a_to = items["a1"], items["a_free"], items["a_from"], items["a_to"]
    assert isinstance(a1, Arrow) and isinstance(a_free, Arrow) and isinstance(a_from, Arrow) and isinstance(a_to, Arrow)
    assert items["b1"].x == 0.0 and items["b1"].y == 0.0  # type: ignore[attr-defined]
    assert (a1.x1, a1.y1, a1.x2, a1.y2) == (20.0, 5.0, 40.0, 5.0)
    assert (a_free.x1, a_free.y1, a_free.x2, a_free.y2) == (25.0, 2.0, 45.0, 2.0)
    assert (a_from.x1, a_from.y1, a_from.x2, a_from.y2) == (20.0, 5.0, 65.0, 17.0)
    assert (a_to.x1, a_to.y1, a_to.x2, a_to.y2) == (10.0, 22.0, 40.0, 5.0)
    assert items["c1"].points == ((5.0, 17.0), (15.0, 27.0))  # type: ignore[attr-defined]

    forced = move_items(doc, "p1", ("b1",), 5.0, -3.0, respect_lock=False)
    items_forced = {i.id: i for i in get_page(forced, "p1").items}
    assert items_forced["b1"].x == 5.0 and items_forced["b1"].y == -3.0  # type: ignore[attr-defined]
    assert get_page(doc, "p1").items[0].x == 0.0  # type: ignore[attr-defined]


def test_delete_items_detaches_connected_arrows_with_frozen_ends() -> None:
    # 矢印自身の座標は古いまま(0, 0)でも、見えている端 (20, 5)-(40, 5) に残る
    doc = update_item(_base_doc(), "p1", "a1", x1=0.0, y1=0.0, x2=0.0, y2=0.0)
    deleted = delete_items(doc, "p1", ("b1",))
    items = {i.id: i for i in get_page(deleted, "p1").items}
    assert "b1" not in items
    arrow = items["a1"]
    assert isinstance(arrow, Arrow)
    assert arrow.from_id is None
    assert arrow.to_id == "b2"
    assert (arrow.x1, arrow.y1, arrow.x2, arrow.y2) == (20.0, 5.0, 40.0, 5.0)
    validate_document(deleted)

    deleted_both = delete_items(doc, "p1", ("b1", "b2"))
    arrow2 = [i for i in get_page(deleted_both, "p1").items if i.id == "a1"][0]
    assert isinstance(arrow2, Arrow)
    assert arrow2.from_id is None and arrow2.to_id is None
    assert (arrow2.x1, arrow2.y1, arrow2.x2, arrow2.y2) == (20.0, 5.0, 40.0, 5.0)
    validate_document(deleted_both)


def test_group_merges_without_nesting_and_ungroup_releases_all() -> None:
    doc = _base_doc()
    g1_doc = group_items(doc, "p1", ("b1", "b2"), group_id="grpA")
    items1 = {i.id: i for i in get_page(g1_doc, "p1").items}
    assert items1["b1"].group == "grpA"
    assert items1["b2"].group == "grpA"
    assert items1["c1"].group is None

    # 既存まとまりの一部を含めてまとめ直すと、ネストせず 1 つのまとまりへ統合される
    g2_doc = group_items(g1_doc, "p1", ("b1", "c1"))
    items2 = {i.id: i for i in get_page(g2_doc, "p1").items}
    merged_group = items2["b1"].group
    assert merged_group is not None and merged_group != "grpA"
    assert items2["b2"].group == merged_group
    assert items2["c1"].group == merged_group
    assert items2["a1"].group is None

    ungrouped = ungroup_items(g2_doc, "p1", ("b2",))
    items3 = {i.id: i for i in get_page(ungrouped, "p1").items}
    assert all(items3[k].group is None for k in ("b1", "b2", "c1"))
    assert items1["b1"].group == "grpA"


def test_layer_order_operations() -> None:
    doc = _base_doc()
    # 初期順: b1, b2, a1, c1
    assert [i.id for i in get_page(bring_to_front(doc, "p1", ("b1",)), "p1").items] == ["b2", "a1", "c1", "b1"]
    assert [i.id for i in get_page(send_to_back(doc, "p1", ("c1",)), "p1").items] == ["c1", "b1", "b2", "a1"]
    assert [i.id for i in get_page(bring_forward(doc, "p1", ("b1",)), "p1").items] == ["b2", "b1", "a1", "c1"]
    assert [i.id for i in get_page(send_backward(doc, "p1", ("a1",)), "p1").items] == ["b1", "a1", "b2", "c1"]
    assert [i.id for i in get_page(reorder_items(doc, "p1", ("c1", "a1", "b2", "b1")), "p1").items] == ["c1", "a1", "b2", "b1"]

    with pytest.raises(ValueError, match="一致していません"):
        reorder_items(doc, "p1", ("b1", "b2"))


def test_duplicate_items_reconnects_or_detaches_and_regroups() -> None:
    doc = group_items(_base_doc(), "p1", ("b1", "b2"), group_id="grp1")

    # 両端と矢印を同時複製 → 複製同士がつながり、4mm ずれて、新グループ ID になる
    dup_all, new_ids = duplicate_items(doc, "p1", ("b1", "b2", "a1"))
    assert len(new_ids) == 3
    by_id = {i.id: i for i in get_page(dup_all, "p1").items}
    copied = [by_id[i] for i in new_ids]
    c_b1, c_b2, c_a1 = copied
    assert isinstance(c_b1, Box) and isinstance(c_b2, Box) and isinstance(c_a1, Arrow)
    assert (c_b1.x, c_b1.y) == (4.0, 4.0)
    assert (c_b2.x, c_b2.y) == (44.0, 4.0)
    assert (c_a1.from_id, c_a1.to_id) == (c_b1.id, c_b2.id)
    assert c_b1.group is not None and c_b1.group == c_b2.group and c_b1.group != "grp1"
    validate_document(dup_all)

    # 矢印だけ（片方だけ）複製 → 元の箱にはつながらない
    dup_one, one_ids = duplicate_items(doc, "p1", ("a1",))
    copied_arrow = {i.id: i for i in get_page(dup_one, "p1").items}[one_ids[0]]
    assert isinstance(copied_arrow, Arrow)
    assert copied_arrow.from_id is None and copied_arrow.to_id is None
    assert (copied_arrow.x1, copied_arrow.y1, copied_arrow.x2, copied_arrow.y2) == (24.0, 9.0, 44.0, 9.0)

    # 箱1つと矢印だけ複製 → 複製された箱側だけつながり、もう片方は外れる
    dup_part, part_ids = duplicate_items(doc, "p1", ("b1", "a1"))
    by_id_part = {i.id: i for i in get_page(dup_part, "p1").items}
    part_b1, part_a1 = by_id_part[part_ids[0]], by_id_part[part_ids[1]]
    assert isinstance(part_a1, Arrow)
    assert part_a1.from_id == part_b1.id
    assert part_a1.to_id is None
    assert part_b1.group is not None and part_b1.group != "grp1"
    assert len(get_page(doc, "p1").items) == 4


def test_duplicate_arrow_without_its_boxes_keeps_visible_position() -> None:
    doc = update_item(_base_doc(), "p1", "a1", x1=0.0, y1=0.0, x2=0.0, y2=0.0)
    dup, (new_id,) = duplicate_items(doc, "p1", ("a1",), dx=4.0, dy=4.0)
    copy = next(i for i in get_page(dup, "p1").items if i.id == new_id)
    assert isinstance(copy, Arrow)
    assert (copy.from_id, copy.to_id) == (None, None)
    assert (copy.x1, copy.y1, copy.x2, copy.y2) == (24.0, 9.0, 44.0, 9.0)


def test_page_size_has_an_upper_limit() -> None:
    with pytest.raises(ValueError, match="5000"):
        update_page(_base_doc(), "p1", width=5000.1)


def test_update_items_batch_immutability_and_lock_protection() -> None:
    g = Graph(id="g1", name="グラフ", x=5.0, y=5.0, w=40.0, h=30.0, project="j1", font_pt=8.0, locked=True)
    b = Box(id="b1", name="箱", kind="rect", x=10.0, y=10.0, w=20.0, h=10.0, radius=1.0, locked=True)
    b_free = Box(id="b2", name="自由", kind="rect", x=50.0, y=10.0, w=20.0, h=10.0)
    a = Arrow(id="a1", name="矢印", x1=1.0, y1=2.0, x2=30.0, y2=4.0, locked=True)
    c = Curve(id="c1", name="曲線", points=((0.0, 0.0), (10.0, 10.0)), locked=True)
    page = Page(id="p1", name="論文用", width=180.0, height=100.0, items=(g, b, b_free, a, c))
    doc = Document(pages=(page,), projects={"j1": Project(id="j1", file_name="s.gra", data=b"g")})

    assert update_items(doc, "p1", {}) is doc
    assert update_items(doc, "p1", {"b2": {"x": 50.0}}) == doc
    with pytest.raises(KeyError):
        update_items(doc, "p1", {"missing": {"name": "x"}})
    with pytest.raises(ValueError, match="ID は変更できません"):
        update_items(doc, "p1", {"b2": {"id": "other"}})

    # 複数要素を 1 回で更新でき、元 Document は不変。locked の位置・大きさ変更は無視され非ジオメトリは反映される
    updated = update_items(doc, "p1", {
        "g1": {"x": 99.0, "y": 99.0, "w": 80.0, "h": 60.0, "keep_ratio": True, "font_pt": 12.0, "font": "Meiryo"},
        "b1": {"x": 99.0, "w": 99.0, "fill": "#123456", "radius": 3.0},
        "b2": {"x": 60.0, "fill": "#ABCDEF"},
        "a1": {"x1": 99.0, "y1": 99.0, "x2": 99.0, "y2": 99.0, "head_start": True, "head_end": False},
        "c1": {"points": ((5.0, 5.0), (20.0, 20.0)), "closed": True, "locked": False},
    })
    assert doc.pages[0].items[2].x == 50.0  # type: ignore[attr-defined]
    by_id = {i.id: i for i in updated.pages[0].items}
    ng, nb, nbf, na, nc = by_id["g1"], by_id["b1"], by_id["b2"], by_id["a1"], by_id["c1"]
    assert isinstance(ng, Graph) and (ng.x, ng.y, ng.w, ng.h, ng.keep_ratio) == (5.0, 5.0, 40.0, 30.0, False)
    assert (ng.font_pt, ng.font) == (12.0, "Meiryo")
    assert isinstance(nb, Box) and (nb.x, nb.w, nb.fill, nb.radius) == (10.0, 20.0, "#123456", 3.0)
    assert isinstance(nbf, Box) and (nbf.x, nbf.fill) == (60.0, "#ABCDEF")
    assert isinstance(na, Arrow) and (na.x1, na.y1, na.x2, na.y2, na.head_start, na.head_end) == (1.0, 2.0, 30.0, 4.0, True, False)
    assert isinstance(nc, Curve) and nc.points == ((0.0, 0.0), (10.0, 10.0)) and nc.closed is True and nc.locked is False

    # respect_lock=False なら位置・大きさも変更できる
    forced = update_items(doc, "p1", {"b1": {"x": 33.0, "w": 44.0}}, respect_lock=False)
    fb = next(i for i in forced.pages[0].items if i.id == "b1")
    assert isinstance(fb, Box) and (fb.x, fb.w) == (33.0, 44.0)


def test_replace_project_data_updates_only_bytes_immutably() -> None:
    proj = Project(id="j1", file_name="a.gra", data=b'{"v": 1}')
    g1 = Graph(id="g1", name="グラフ1", x=10.0, y=15.0, w=80.0, h=58.0, project="j1", font_pt=8.0, font="Arial")
    g2 = Graph(id="g2", name="複製", x=95.0, y=15.0, w=60.0, h=45.0, project="j1", font_pt=10.0, locked=True)
    doc = Document(pages=(Page(id="p1", name="論文用", width=180.0, height=100.0, items=(g1, g2)),), projects={"j1": proj})

    # 同じバイト列ならそのまま返す
    assert replace_project_data(doc, "j1", b'{"v": 1}') is doc

    updated = replace_project_data(doc, "j1", b'{"v": 2}')
    assert updated is not doc
    assert doc.projects["j1"].data == b'{"v": 1}'
    assert updated.projects["j1"].data == b'{"v": 2}'
    assert updated.projects["j1"].file_name == "a.gra"
    assert updated.pages == doc.pages
    validate_document(updated)

    with pytest.raises(KeyError):
        replace_project_data(doc, "missing", b"{}")
    with pytest.raises(ValueError):
        replace_project_data(doc, "j1", "not-bytes")  # type: ignore[arg-type]
