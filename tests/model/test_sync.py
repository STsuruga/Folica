"""同期を切る・入れる。オンのグラフはいっしょに、オフのグラフは1つだけ替わる。"""

from __future__ import annotations

import json
import zipfile
from dataclasses import replace
from pathlib import Path

import pytest

from folica.model.clip import copy_items, paste_items
from folica.model.document import Document, Graph, Page, Project, validate_document
from folica.model.edit import delete_items, duplicate_items, replace_project_data
from folica.model.renders import KeptRender, render_key
from folica.model.share import without_data
from folica.model.storage import load_document, save_document
from folica.model.sync import differs_from_others, project_to_update, rejoin, set_apart, sync_state

PAPER = Graph(id="a", name="A", x=1.0, y=2.0, w=80.0, h=60.0, project="p", font_pt=8.0)
SLIDE = Graph(id="b", name="A", x=9.0, y=9.0, w=150.0, h=100.0, project="p", font_pt=18.0)


def _doc(*, first=(PAPER,), second=(SLIDE,)) -> Document:
    pages = (Page("p1", "論文用", 180.0, 100.0, items=first), Page("p2", "スライド用", 338.7, 190.5, "slide", items=second))
    return Document(pages, {"p": Project("p", "a.gra", b"v1")})


def _graph(doc: Document, graph_id: str) -> Graph:
    return next(i for p in doc.pages for i in p.items if i.id == graph_id)


def _data(doc: Document, graph_id: str) -> bytes:
    return doc.projects[_graph(doc, graph_id).project].data


def _fix(doc: Document, graph_id: str, data: bytes) -> Document:
    """Graphica で直したのと同じこと。"""
    return replace_project_data(doc, _graph(doc, graph_id).project, data)


def test_synced_graphs_change_together_but_keep_their_own_size() -> None:
    doc = _fix(_doc(), "a", b"v2")
    assert (_data(doc, "a"), _data(doc, "b")) == (b"v2", b"v2")
    assert (_graph(doc, "a"), _graph(doc, "b")) == (PAPER, SLIDE)
    assert [p.name for p in sync_state(doc, "a").moving] == ["スライド用"]


def test_apart_graph_changes_alone_in_both_directions() -> None:
    doc = set_apart(_doc(), "b")
    validate_document(doc)
    assert replace(_graph(doc, "b"), project="p", apart_from=None) == SLIDE and _graph(doc, "a") == PAPER
    assert (_data(_fix(doc, "a", b"v2"), "b"), _data(_fix(doc, "b", b"v2"), "a")) == (b"v1", b"v1")
    state = sync_state(doc, "a")
    assert state.on and not state.moving and [p.id for p in state.apart] == ["p2"]
    assert not sync_state(doc, "b").on and set_apart(doc, "b") is doc


@pytest.mark.parametrize(("keep", "expected"), [("mine", b"slide"), ("others", b"paper")])
def test_joining_again_follows_the_chosen_side(keep, expected) -> None:
    doc = _fix(_fix(set_apart(_doc(), "b"), "a", b"paper"), "b", b"slide")
    assert differs_from_others(doc, "b")
    joined = rejoin(doc, "b", keep)
    validate_document(joined)
    assert (_data(joined, "a"), _data(joined, "b")) == (expected, expected)
    assert _graph(joined, "b") == SLIDE and list(joined.projects) == ["p"], "使わなくなった中身を残さない"
    assert _data(_fix(joined, "a", b"next"), "b") == b"next"


def test_same_content_needs_no_question() -> None:
    doc = set_apart(_doc(), "b")
    assert not differs_from_others(doc, "b") and rejoin(doc, "b", "others") == _doc()


def test_every_graph_apart_and_back() -> None:
    doc = _fix(set_apart(set_apart(_doc(), "b"), "a"), "a", b"paper")
    assert "p" not in doc.projects and len(doc.projects) == 2
    assert not differs_from_others(doc, "a"), "同期の入ったグラフがほかに無ければ、合わせる相手はいない"
    doc = rejoin(doc, "a", "others")
    validate_document(doc)
    assert _data(doc, "a") == b"paper" and differs_from_others(doc, "b")
    assert _data(rejoin(doc, "b", "others"), "b") == b"paper"


def test_copy_of_an_apart_graph_is_apart_too() -> None:
    doc = set_apart(_doc(), "b")
    doubled, (copy,) = duplicate_items(doc, "p2", ["b"])
    pasted, (other,) = paste_items(doc, "p1", copy_items(doc, "p2", ["b"]))
    for made, new in ((doubled, copy), (pasted, other)):
        validate_document(made)
        assert _graph(made, new).apart_from == "p" and _data(made, new) == b"v1"
        changed = _fix(made, new, b"v2")
        assert (_data(changed, "a"), _data(changed, "b"), _data(changed, new)) == (b"v1", b"v1", b"v2")


def test_copy_of_a_synced_graph_stays_together() -> None:
    doc, (copy,) = duplicate_items(_doc(), "p1", ["a"])
    pasted, (other,) = paste_items(doc, "p2", copy_items(doc, "p1", ["a"]))
    assert list(pasted.projects) == ["p"] and {_data(_fix(pasted, "a", b"v2"), g) for g in ("b", copy, other)} == {b"v2"}


def test_cut_and_paste_keeps_one_copy_of_the_data() -> None:
    doc = set_apart(_doc(), "b")
    pasted, (new,) = paste_items(delete_items(doc, "p2", ["b"]), "p1", copy_items(doc, "p2", ["b"]))
    assert _graph(pasted, new).project == _graph(doc, "b").project and len(pasted.projects) == 2


def test_pasting_into_another_file_keeps_the_contents() -> None:
    doc = _fix(set_apart(_doc(), "b"), "b", b"slide")
    doc = replace(doc, pages=(replace(doc.pages[0], items=doc.pages[0].items + (replace(_graph(doc, "b"), id="c"),)), doc.pages[1]))
    clip = copy_items(doc, "p1", ["a", "c"])
    elsewhere = _fix(_doc(), "a", "ほかの図".encode())
    pasted, (synced, apart) = paste_items(elsewhere, "p1", clip)
    validate_document(pasted)
    assert (_data(pasted, synced), _data(pasted, apart), _data(pasted, "a")) == (b"v1", b"slide", "ほかの図".encode())
    assert _data(rejoin(pasted, apart, "mine"), "a") == "ほかの図".encode(), "別の図の、同じ番号のグラフは替えない"


def test_saved_and_opened_again(tmp_path: Path) -> None:
    doc = _fix(set_apart(_doc(), "b"), "b", b"slide")
    for number, saved in ((4, doc), (1, _doc())):
        save_document(saved, tmp_path / "a.folica")
        root = json.loads(zipfile.ZipFile(tmp_path / "a.folica").read("folica.json"))
        assert root["format"] == number and load_document(tmp_path / "a.folica") == saved
        assert ("apart_from" in json.dumps(root)) == (number == 4)


def test_bad_partner_is_refused() -> None:
    for bad in ("p", "../x", ""):
        with pytest.raises(ValueError):
            validate_document(_doc(second=(replace(SLIDE, apart_from=bad),)))


def test_shared_copy_leaves_no_trace_of_the_partner() -> None:
    doc = set_apart(_doc(), "b")
    pictures = {
        g.id: KeptRender(g.id, render_key(doc.projects[g.project], g.w, g.h, g.font_pt, g.font), "1", (), None, b"PNG")
        for g in (_graph(doc, "a"), _graph(doc, "b"))
    }
    shared = without_data(doc, pictures, keep_lines=False).document
    assert all(i.apart_from is None for p in shared.pages for i in p.items)
    assert set_apart(shared, "a") is shared, "データの無いグラフは切り替えない"


def test_open_file_follows_the_graph_it_was_opened_from() -> None:
    doc = _doc()
    apart = set_apart(doc, "b")
    own = _graph(apart, "b").project
    assert project_to_update(apart, "b", "p", "p") == own and project_to_update(apart, "a", "p", "p") == "p"
    assert project_to_update(doc, "b", "p", own) == "p", "同期を元に戻したとき"
    assert project_to_update(delete_items(apart, "p2", ["b"]), "b", "p", own) == own
    assert project_to_update(doc, None, None, "p") == "p"
