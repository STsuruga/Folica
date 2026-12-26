"""model/numbering.py の番号付け計算(行判定・入力順不変・27個以上・付け直し・履歴不増)を検証する(Qt 非依存)。"""

from __future__ import annotations

import itertools

import pytest

from folica.model.document import Box, Document, Graph, ImageFile, Page, Picture, Project, RichText, Run, Text, validate_document
from folica.model.numbering import number_label, number_page_graphs, order_graphs_for_numbering
from folica.model.richtext import plain_text


def _graph(gid: str, x: float, y: float, *, hidden: bool = False, locked: bool = False, group: str | None = None) -> Graph:
    return Graph(
        id=gid,
        name=f"グラフ {gid}",
        x=x,
        y=y,
        w=40.0,
        h=30.0,
        project="j1",
        font_pt=8.0,
        hidden=hidden,
        locked=locked,
        group=group,
    )


def _doc(items: tuple, *, kind: str = "paper", extra_pages: tuple[Page, ...] = ()) -> Document:
    name = "論文用" if kind == "paper" else "スライド用"
    p1 = Page(id="p1", name=name, width=180.0, height=100.0, kind=kind, items=items)  # type: ignore[arg-type]
    return Document(
        pages=(p1, *extra_pages),
        projects={"j1": Project(id="j1", file_name="s.gra", data=b"sample")},
    )


def test_number_label_handles_a_to_z_and_beyond_26() -> None:
    assert number_label(0) == "(a)"
    assert number_label(25) == "(z)"
    assert number_label(26) == "(aa)"
    assert number_label(27) == "(ab)"
    assert number_label(51) == "(az)"
    assert number_label(52) == "(ba)"
    assert number_label(701) == "(zz)"
    assert number_label(702) == "(aaa)"
    with pytest.raises(ValueError):
        number_label(-1)


def test_row_grouping_compares_against_row_anchor_not_adjacent_and_is_order_independent() -> None:
    # 階段状に y=0, 8, 16, 24: 隣同士の差は 8 mm だが、行頭との差で [0,8] と [16,24] に分かれる
    g0 = _graph("g0", 80.0, 0.0)
    g1 = _graph("g1", 10.0, 8.0)
    g2 = _graph("g2", 90.0, 16.0)
    g3 = _graph("g3", 20.0, 24.0)
    base_order = [g.id for g in order_graphs_for_numbering(Page(id="p1", name="P", width=180.0, height=100.0, items=(g0, g1, g2, g3)))]
    assert base_order == ["g1", "g0", "g3", "g2"]

    # 入力の並び順を全順列(24 通り)変えても、結果がまったく同じ
    for perm in itertools.permutations((g0, g1, g2, g3)):
        page = Page(id="p1", name="P", width=180.0, height=100.0, items=perm)
        assert [g.id for g in order_graphs_for_numbering(page)] == base_order

    # ちょうど 10.0 mm 差は同じ行、10.1 mm 差は次の行
    same_row = Page(id="p1", name="P", width=180.0, height=100.0, items=(_graph("r", 100.0, 10.0), _graph("l", 10.0, 20.0)))
    assert [g.id for g in order_graphs_for_numbering(same_row)] == ["l", "r"]

    next_row = Page(id="p1", name="P", width=180.0, height=100.0, items=(_graph("r", 100.0, 10.0), _graph("l", 10.0, 20.1)))
    assert [g.id for g in order_graphs_for_numbering(next_row)] == ["r", "l"]


def test_numbering_27_plus_graphs_positions_and_slide_font_size() -> None:
    # 55 個のグラフ(11 行 × 5 列)
    graphs = tuple(
        _graph(f"g{r}_{c}", x=10.0 + c * 35.0, y=5.0 + r * 20.0)
        for r in range(11)
        for c in range(5)
    )
    doc = _doc(graphs, kind="slide")
    numbered = number_page_graphs(doc, "p1")
    assert numbered is not None
    validate_document(numbered)

    items = numbered.pages[0].items
    nums = [i for i in items if isinstance(i, Text) and i.number]
    assert len(nums) == 55
    # 番号はすべて最前面にまとまりなしで置かれ、ID は重複しない
    assert items[-55:] == tuple(nums)
    assert all(n.group is None and not n.locked and not n.hidden for n in nums)
    assert plain_text(nums[0].text) == "(a)"
    assert plain_text(nums[25].text) == "(z)"
    assert plain_text(nums[26].text) == "(aa)"
    assert plain_text(nums[27].text) == "(ab)"
    assert plain_text(nums[51].text) == "(az)"
    assert plain_text(nums[52].text) == "(ba)"
    assert plain_text(nums[54].text) == "(bc)"
    assert all(n.text.size_pt == 20.0 and n.text.paragraphs[0][0].bold for n in nums)

    # y < 4.5 mm のグラフでも 0 より上には出さない
    top_doc = _doc((_graph("gt", 5.0, 2.0), _graph("gn", 60.0, -3.0)), kind="paper")
    top_res = number_page_graphs(top_doc, "p1")
    assert top_res is not None
    top_nums = [i for i in top_res.pages[0].items if isinstance(i, Text) and i.number]
    assert [(n.x, n.y, n.text.size_pt) for n in top_nums] == [(6.0, 0.0, 10.0), (61.0, 0.0, 10.0)]


def test_renumber_replaces_only_current_page_numbers_ignores_hidden_graphs_and_idempotent() -> None:
    manual = Text(
        id="t_manual", name="文字", x=5.0, y=5.0,
        text=RichText(((Run("(a)"),),), "Arial", 8.0, "#111111"), number=False,
    )
    old_locked = Text(
        id="n_lock", name="番号", x=1.0, y=1.0,
        text=RichText(((Run("(x)"),),), "Arial", 10.0, "#111111"), number=True, locked=True,
    )
    old_hidden = Text(
        id="n_hid", name="番号", x=2.0, y=2.0,
        text=RichText(((Run("(y)"),),), "Arial", 10.0, "#111111"), number=True, hidden=True, group="grp_n",
    )
    peer_box = Box(id="b_peer", name="箱", kind="rect", x=20.0, y=70.0, w=20.0, h=10.0, group="grp_n")
    g_vis = _graph("g1", 10.0, 10.0)
    g_hid = _graph("g2", 80.0, 10.0, hidden=True)
    other_num = Text(id="n_p2", name="番号", x=3.0, y=3.0, text=RichText(((Run("(a)"),),), "Arial", 10.0, "#111111"), number=True)
    p2 = Page(id="p2", name="2枚目", width=180.0, height=100.0, items=(other_num,))

    doc = _doc((old_locked, old_hidden, peer_box, manual, g_vis, g_hid), extra_pages=(p2,))
    res = number_page_graphs(doc, "p1")
    assert res is not None
    validate_document(res)

    p1_items = res.pages[0].items
    ids = [i.id for i in p1_items]
    # 既存の number=True(鍵付き・非表示とも)は消え、手打ちの "(a)" と別ページ番号は残る
    assert "n_lock" not in ids and "n_hid" not in ids
    assert manual in p1_items
    assert res.pages[1].items == (other_num,)
    # n_hid が消えて 1 つだけ残った b_peer はまとまりなしになる
    peer_after = next(i for i in p1_items if i.id == "b_peer")
    assert peer_after.group is None
    # 隠したグラフには番号を付けず、見えている g1 のみ (a) が最前面に付く
    nums = [i for i in p1_items if isinstance(i, Text) and i.number]
    assert len(nums) == 1
    assert p1_items[-1] == nums[0]
    assert (nums[0].x, nums[0].y) == (11.0, 5.5)
    assert plain_text(nums[0].text) == "(a)"

    # まったく同じ状態でもう一度呼ぶと元の doc をそのまま返す(履歴を増やさない)
    assert number_page_graphs(res, "p1") is res

    # グラフが無い・全部隠れている場合は None を返し、既存の番号も消さない
    no_graph_doc = _doc((old_locked, g_hid))
    assert number_page_graphs(no_graph_doc, "p1") is None


def test_pictures_are_numbered_together_with_graphs() -> None:
    image = ImageFile("x.png", b"data", 10, 10)
    shown, hidden = Picture("i1", "写真", 5.0, 12.0, 30.0, 30.0, image), Picture("i2", "写真", 5.0, 60.0, 30.0, 30.0, image, hidden=True)
    res = number_page_graphs(_doc((_graph("g1", 80.0, 10.0), shown, hidden)), "p1")
    assert res is not None
    nums = [i for i in res.pages[0].items if isinstance(i, Text) and i.number]
    assert [(plain_text(n.text), n.x, n.y) for n in nums] == [("(a)", 6.0, 7.5), ("(b)", 81.0, 5.5)]
    assert number_page_graphs(_doc((shown,)), "p1") is not None and number_page_graphs(_doc((hidden,)), "p1") is None
