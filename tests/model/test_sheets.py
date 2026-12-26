"""タブとシート。シートは、同じタブの中でいつも同じ大きさで、元に戻しても・保存しても崩れない。"""

from __future__ import annotations

import json
import zipfile
from dataclasses import replace
from pathlib import Path

import pytest

from folica.model.document import Arrow, Box, Document, Graph, Page, Project, Stroke, validate_document
from folica.model.edit import update_page
from folica.model.sheets import add_sheet, duplicate_sheet, move_sheet, remove_sheet, remove_tab, sheet_label, sheets_with, tabs
from folica.model.storage import StorageError, load_document, save_document

GRAPH = Graph(id="g", name="A", x=1.0, y=2.0, w=80.0, h=60.0, project="p", group="k")
APART = Graph(id="h", name="B", x=1.0, y=2.0, w=80.0, h=60.0, project="q", apart_from="p", group="k")
BOX = Box(id="b", name="箱", kind="rect", x=100.0, y=10.0, w=20.0, h=20.0)
ARROW = Arrow(id="r", name="矢印", x1=81.0, y1=20.0, x2=100.0, y2=20.0, from_id="g", to_id="b", stroke=Stroke("#000000", 1.0))


def _doc() -> Document:
    pages = (Page("p1", "論文用", 180.0, 100.0, items=(GRAPH, APART, BOX, ARROW)), Page("p2", "スライド用", 338.7, 190.5, "slide"))
    return Document(pages, {"p": Project("p", "a.gra", b"v1"), "q": Project("q", "a.gra", b"v2")})


def _ids(doc: Document) -> list[str]:
    return [p.id for p in doc.pages]


def test_old_documents_have_one_sheet_in_each_tab() -> None:
    doc = _doc()
    assert [[p.id for p in sheets] for sheets in tabs(doc)] == [["p1"], ["p2"]]
    assert [sheet_label(doc, p) for p in doc.pages] == ["論文用", "スライド用"]


def test_a_new_sheet_is_empty_and_the_same_size_and_comes_next() -> None:
    doc, second = add_sheet(_doc(), "p1")
    doc, third = add_sheet(doc, second)
    validate_document(doc)
    assert _ids(doc) == ["p1", second, third, "p2"]
    assert all((p.name, p.width, p.height, p.kind) == ("論文用", 180.0, 100.0, "paper") for p in sheets_with(doc, "p1"))
    assert doc.pages[1].items == () and doc.pages[0] == _doc().pages[0]
    assert [sheet_label(doc, p) for p in doc.pages] == ["論文用 1", "論文用 2", "論文用 3", "スライド用"]


def test_size_and_name_change_for_every_sheet_of_the_tab_only() -> None:
    doc, second = add_sheet(_doc(), "p1")
    doc = update_page(doc, second, width=120.0, height=90.0, name="図2")
    validate_document(doc)
    assert [(p.name, p.width, p.height) for p in doc.pages] == [("図2", 120.0, 90.0)] * 2 + [("スライド用", 338.7, 190.5)]
    assert doc.pages[0].items == _doc().pages[0].items


def test_a_copied_sheet_keeps_groups_arrows_and_sync() -> None:
    doc, copy = duplicate_sheet(_doc(), "p1")
    validate_document(doc)
    graph, apart, box, arrow = doc.pages[1].items
    assert doc.pages[1].id == copy and _ids(doc) == ["p1", copy, "p2"]
    assert not {i.id for i in doc.pages[1].items} & {"g", "h", "b", "r"}
    assert graph.group == apart.group not in (None, "k") and box.group is None
    assert (arrow.from_id, arrow.to_id) == (graph.id, box.id)
    assert graph.project == "p"  # 同期がオンなら、いっしょに替わる
    assert apart.project not in ("p", "q") and doc.projects[apart.project].data == b"v2"  # オフなら、自分だけの中身
    assert replace(graph, id="g", group="k") == GRAPH


def test_moving_stays_inside_the_tab() -> None:
    doc, second = add_sheet(_doc(), "p2")
    doc, third = add_sheet(doc, second)
    assert _ids(move_sheet(doc, third, 0)) == ["p1", third, "p2", second]
    assert _ids(move_sheet(doc, "p2", 99)) == ["p1", second, third, "p2"]
    assert move_sheet(doc, "p2", 0) is doc
    validate_document(move_sheet(doc, third, 0))


def test_removing_the_first_sheet_keeps_the_rest_together() -> None:
    doc, second = add_sheet(_doc(), "p1")
    doc, third = add_sheet(doc, second)
    doc, shown = remove_sheet(doc, "p1")
    assert shown == second and [p.id for p in sheets_with(doc, third)] == [second, third]
    doc, shown = remove_sheet(doc, third)
    assert shown == second
    validate_document(doc)
    with pytest.raises(ValueError):
        remove_sheet(doc, second)


def test_removing_a_tab_takes_all_its_sheets() -> None:
    doc, second = add_sheet(_doc(), "p1")
    left, shown = remove_tab(doc, second)
    assert _ids(left) == ["p2"] and shown == "p2"
    with pytest.raises(ValueError):
        remove_tab(left, "p2")


def test_saved_with_a_new_number_only_when_needed(tmp_path: Path) -> None:
    target = tmp_path / "a.folica"
    save_document(_doc(), target)
    with zipfile.ZipFile(target) as zf:
        root = json.loads(zf.read("folica.json"))
    assert root["format"] == 4 and all("tab" not in p for p in root["pages"])
    doc, _new = duplicate_sheet(_doc(), "p1")
    save_document(doc, target)
    with zipfile.ZipFile(target) as zf:
        assert json.loads(zf.read("folica.json"))["format"] == 6
    assert load_document(target) == doc


@pytest.mark.parametrize("bad", [
    lambda a, b, c: (a, c, b),  # 離れている
    lambda a, b, c: (a, replace(b, width=50.0), c),
    lambda a, b, c: (a, replace(b, tab=""), c),
])
def test_broken_tabs_are_refused(bad, tmp_path: Path) -> None:
    doc, _new = add_sheet(_doc(), "p1")
    broken = Document(bad(*doc.pages), doc.projects)
    with pytest.raises(ValueError):
        validate_document(broken)
    with pytest.raises(StorageError):
        save_document(broken, tmp_path / "a.folica")
