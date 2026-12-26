"""グラフの名前が重ならない(model/graph_names.py)。"""

from __future__ import annotations

from dataclasses import replace

import pytest

from folica.model.clip import copy_items, paste_items
from folica.model.document import Box, Document, Graph, Page, Project
from folica.model.edit import duplicate_items, reorder_items
from folica.model.graph_edit import edit_file_names, edit_gra_filename, without_edit_mark
from folica.model.graph_names import name_copies, numbered, split_ordinal
from folica.model.sheets import duplicate_sheet
from folica.model.sync import set_apart


def _graph(graph_id: str, name: str, project: str) -> Graph:
    return Graph(id=graph_id, name=name, x=0.0, y=0.0, w=40.0, h=30.0, project=project)


def _doc(*pages: tuple[Graph, ...]) -> Document:
    projects = {g.project: Project(g.project, "元.gra", g.project.encode()) for items in pages for g in items}
    return Document(tuple(Page(f"s{n}", f"s{n}", 180.0, 100.0, "paper", items) for n, items in enumerate(pages)), projects)


def _opened(doc: Document, **opened: str) -> dict[str, str]:
    return {k: without_edit_mark(v)[:-4] for k, v in edit_file_names(doc, opened).items()}


def _names(doc: Document, page: int = 0) -> list[str]:
    return [item.name for item in doc.pages[page].items]


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("a", ("a", 1)), ("a (2つ目)", ("a", 2)), ("a (12つ目)", ("a", 12)), ("a (2つ目) (3つ目)", ("a (2つ目)", 3)),
        ("XRD (111)", ("XRD (111)", 1)), ("sample 2", ("sample 2", 1)), ("a (1つ目)", ("a (1つ目)", 1)), ("(2つ目)", ("(2つ目)", 1)),
    ],
)
def test_split_ordinal(name: str, expected: tuple[str, int]) -> None:
    assert split_ordinal(name) == expected
    assert numbered(*expected) == name


def test_each_copy_gets_the_next_free_number() -> None:
    doc = _doc((_graph("g", "XRD (111)", "p"),))
    doc, (second,) = duplicate_items(doc, "s0", ["g"])
    doc, _ = duplicate_items(doc, "s0", [second])  # 増やしたものを、また増やす
    assert _names(doc) == ["XRD (111)", "XRD (111) (2つ目)", "XRD (111) (3つ目)"]
    assert len(doc.projects) == 1  # 名前が違っても、同期しているので中身は1つ


def test_paste_renames_only_when_the_name_is_taken_on_that_sheet() -> None:
    doc = _doc((_graph("g", "a", "p"), _graph("h", "b", "q")), (_graph("k", "A", "r"),))
    clip = copy_items(doc, "s0", ["g", "h"])
    assert _names(paste_items(doc, "s0", clip)[0]) == ["a", "b", "a (2つ目)", "b (2つ目)"]
    assert _names(paste_items(doc, "s1", clip)[0], 1) == ["A", "a (2つ目)", "b"]
    assert _names(duplicate_sheet(doc, "s0")[0], 1) == ["a", "b"]


def test_only_graphs_are_renamed() -> None:
    box = Box("b", "a", "rect", 0.0, 0.0, 1.0, 1.0)
    assert name_copies([box], [box, _graph("g", "a", "p")]) == (box, _graph("g", "a", "p"))


def test_graphs_with_their_own_data_open_under_different_names() -> None:
    doc = _doc((_graph("g", "a", "p"),))
    doc, (copy,) = duplicate_items(doc, "s0", ["g"])
    assert _opened(doc) == {"p": "a"}  # 同じ中身を2つのファイルで直すと、後の保存が先の直しを消す
    apart = set_apart(doc, copy)
    assert sorted(_opened(apart).values()) == ["a", "a (2つ目)"]
    first_apart = set_apart(doc, "g")  # 先にあった方を切っても、一覧の名前と食い違わない
    own = next(i.project for i in first_apart.pages[0].items if i.id == "g")
    assert _opened(first_apart) == {own: "a", "p": "a (2つ目)"}


def test_same_names_in_an_old_file_are_told_apart_and_stay_the_same() -> None:
    """0.1.0 で作った図には、名前の重なったグラフがある。シートが違えば、今も重なる。"""
    doc = _doc((_graph("g", "a", "p"), _graph("h", "a", "q"), _graph("i", "a (2つ目)", "r")), (_graph("k", "A", "s"),))
    expected = {"p": "a", "q": "a (3つ目)", "r": "a (2つ目)", "s": "A (4つ目)"}
    assert _opened(doc) == _opened(doc) == expected
    renamed = replace(doc, projects={k: replace(v, data=b"new") for k, v in doc.projects.items()})
    assert _opened(renamed) == expected


def test_restacking_synced_copies_does_not_change_the_number() -> None:
    doc = _doc((_graph("g", "a", "p"),))
    doc, (copy,) = duplicate_items(doc, "s0", ["g"])
    assert _opened(reorder_items(doc, "s0", [copy, "g"])) == {"p": "a"}


def test_the_number_comes_first_in_the_work_file_name() -> None:
    """Graphica のタブは、長い名前の後ろを省く。"""
    assert edit_gra_filename("a (2つ目).gra") == "[Folica 2] a.gra"
    assert edit_gra_filename("[Folica 2] a.gra") == "[Folica 2] a.gra"
    assert without_edit_mark("[Folica 2] a.gra") == "a (2つ目).gra"
    long = "吸光度測定結果" * 30
    first, second = edit_gra_filename(f"{long}.gra"), edit_gra_filename(f"{long} (2つ目).gra")
    assert first != second and max(len(first), len(second)) <= 80


def test_a_name_already_open_in_graphica_is_not_given_to_another_graph() -> None:
    doc = _doc((_graph("g", "a", "p"), _graph("h", "a", "q")))
    assert _opened(doc, q="[Folica] a.gra") == {"p": "a (2つ目)", "q": "a"}
    assert _opened(doc, 消したグラフ="[Folica] a.gra") == {"p": "a (2つ目)", "q": "a (3つ目)"}


def test_long_names_that_differ_only_at_the_end_are_told_apart() -> None:
    names = edit_file_names(_doc((_graph("g", "x" * 90 + "1", "p"), _graph("h", "x" * 90 + "2", "q"))))
    assert names["p"].startswith("[Folica] x") and names["q"].startswith("[Folica 2] x")
