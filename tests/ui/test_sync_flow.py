"""設定の「同期」と、Graphica で直したときに替わるグラフ。"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from folica.model.document import Document, Graph, Page, Project
from folica.model.edit import replace_project_data
from folica.model.graph_edit import read_edit_info
from folica.render.fake import FakeRenderer
from folica.ui.graph_edit_controller import REPLACED_TOAST
from folica.ui.inspector.sync_card import ALONE, OFF, OTHERS_OFF
from folica.ui.main_window import MainWindow
from folica.ui.sync_controller import KeepDialog

PAPER = Graph(id="a", name="A", x=1.0, y=2.0, w=80.0, h=60.0, project="p", font_pt=8.0)
SLIDE = Graph(id="b", name="A", x=9.0, y=9.0, w=150.0, h=100.0, project="p", font_pt=18.0)


def _gra(name: str) -> bytes:
    return json.dumps({"format_version": 1, "datasets": [], "all_plot_settings": [], "name": name}).encode()


@pytest.fixture
def case(qapp, tmp_path: Path):
    window = MainWindow(theme="light", renderer=FakeRenderer())
    window.resize(1300, 900)
    window.show()
    pages = (Page("p1", "論文用", 180.0, 100.0, items=(PAPER,)), Page("p2", "スライド用", 338.7, 190.5, "slide", items=(SLIDE,)))
    window._replace_document(Document(pages, {"p": Project("p", "a.gra", _gra("v1"))}), None)
    opened: list[Path] = []
    window.graph_edit.start(tmp_path / "editing", launcher=lambda path: opened.append(path) is None)
    window.canvas_view.set_selected_ids(("a",))
    yield window, opened
    window.confirm_discard_or_save = lambda: True
    window.close()


def _card(window: MainWindow):
    return window.inspector._get_section("graph").sync_card


def _on_slide(window: MainWindow) -> None:
    window.select_page("p2")
    window.canvas_view.set_selected_ids(("b",))


def _data(window: MainWindow, graph_id: str) -> bytes:
    doc = window.document
    return next(doc.projects[i.project].data for p in doc.pages for i in p.items if i.id == graph_id)


def _save_in_graphica(window: MainWindow, path: Path, name: str) -> None:
    fresh = path.with_name("new.tmp")
    fresh.write_bytes(_gra(name))
    os.replace(fresh, path)
    window.graph_edit.flush_pending()


def test_card_tells_what_moves_together(case) -> None:
    window, _opened = case
    card = _card(window)
    assert card.isVisible() and card.check.isChecked() and card.check.isEnabled() and "「スライド用」" in card.note.text()
    card.check.click()
    assert not card.check.isChecked() and card.note.text() == OFF
    _on_slide(window)
    assert card.check.isChecked() and card.note.text() == OTHERS_OFF
    window.select_page("p1")
    window.undo()
    window.canvas_view.set_selected_ids(("a",))
    assert card.check.isChecked() and "「スライド用」" in card.note.text(), "1回で元に戻る"


def test_lonely_graph_explains_how_to_use_it(case) -> None:
    window, _opened = case
    _on_slide(window)
    window.delete_selected()
    window.select_page("p1")
    window.canvas_view.set_selected_ids(("a",))
    card = _card(window)
    assert not card.check.isEnabled() and card.note.text() == ALONE
    window.clipboard_link.copy()
    window.select_page("p2")
    window.clipboard_link.paste()
    assert card.check.isEnabled() and card.check.isChecked() and "「論文用」" in card.note.text()
    window.clipboard_link.paste()
    assert "このシートと「論文用」" in card.note.text()
    window.canvas_view.set_selected_ids(tuple(i.id for i in window.current_page.items))
    assert not card.isVisible(), "いくつも選んだときは出さない"


def test_saving_in_graphica_changes_both_or_only_one(case) -> None:
    window, opened = case
    window.graph_edit.open_graph("a")
    _save_in_graphica(window, opened[0], "v2")
    assert _data(window, "a") == _data(window, "b") == _gra("v2")
    assert window.toast_label.text() == f"{REPLACED_TOAST}。「スライド用」の同じグラフも替わりました"
    _card(window).check.click()
    window.graph_edit.open_graph("a")
    _save_in_graphica(window, opened[-1], "v3")
    assert (_data(window, "a"), _data(window, "b")) == (_gra("v3"), _gra("v2"))
    assert window.toast_label.text() == REPLACED_TOAST


def test_copies_open_one_file_while_synced_and_differently_named_files_when_apart(case) -> None:
    window, opened = case
    window.graph_edit.open_graph("a")
    window.graph_edit.open_graph("b")
    assert opened[0] == opened[1], "同じ中身を2つのタブで直すと、後の保存が先の直しを消す"
    window.canvas_view.set_selected_ids(("a",))
    _card(window).check.click()
    window.graph_edit.open_graph("a")
    window.graph_edit.open_graph("b")
    assert opened[2].name != opened[3].name and all(p.name.startswith("[Folica") for p in opened)


def test_switching_while_graphica_is_open_follows_the_opened_graph(case) -> None:
    window, opened = case
    window.graph_edit.open_graph("a")
    _card(window).check.click()
    _save_in_graphica(window, opened[0], "v2")
    assert (_data(window, "a"), _data(window, "b")) == (_gra("v2"), _gra("v1")), "開いていない方を替えない"
    own = next(i.project for i in window.document.pages[0].items)
    assert read_edit_info(opened[0].parent).project_id == own, "落ちた後に取り戻すときも、同じグラフに戻る"
    window.undo()
    window.undo()
    _save_in_graphica(window, opened[0], "v3")
    assert _data(window, "a") == _data(window, "b") == _gra("v3"), "切り替えを元に戻したら、いっしょに替わる"


def test_graph_deleted_right_after_switching_off_does_not_overwrite_the_others(case) -> None:
    window, opened = case
    window.graph_edit.open_graph("a")
    _card(window).check.click()
    window.delete_selected()
    _save_in_graphica(window, opened[0], "v2")
    assert _data(window, "b") == _gra("v1")


def test_question_tells_sheets_of_one_tab_apart(case) -> None:
    window, _opened = case
    asked: list[str] = []
    window.inspector_link.graph_sync.ask_keep = lambda others: asked.append(others)
    window.sheets.duplicate()
    assert window.document.pages[1].tab
    copy = window.current_page.items[0].id
    window.canvas_view.set_selected_ids((copy,))
    card = _card(window)
    card.check.click()
    doc = window.document
    own = next(i.project for i in window.current_page.items)
    window.apply_document(replace_project_data(doc, own, _gra("mine")))
    card.check.click()
    assert asked and "論文用 1" in asked[0]


def test_file_saved_before_switching_off_reaches_both(case) -> None:
    window, opened = case
    window.graph_edit.open_graph("a")
    opened[0].write_bytes(_gra("v2 と同じ長さではない"))
    _card(window).check.click()
    assert _data(window, "a") == _data(window, "b") == _gra("v2 と同じ長さではない")
    assert not _card(window).check.isChecked()


@pytest.mark.parametrize(("keep", "result"), [("mine", "paper"), ("others", "v1"), (None, None)])
def test_switching_on_asks_when_contents_differ(case, keep, result) -> None:
    window, opened = case
    asked: list[str] = []
    window.inspector_link.graph_sync.ask_keep = lambda others: (asked.append(others), keep)[1]
    card = _card(window)
    card.check.click()
    window.graph_edit.open_graph("a")
    _save_in_graphica(window, opened[0], "paper")
    before = window.document
    card.check.click()
    assert asked == ["「スライド用」"]
    if keep is None:
        assert window.document is before and not card.check.isChecked(), "やめたら、印も中身もそのまま"
        return
    assert _data(window, "a") == _data(window, "b") == _gra(result) and card.check.isChecked()
    window.undo()
    assert window.document == before


def test_switching_on_does_not_ask_for_the_same_contents(case) -> None:
    window, _opened = case
    window.inspector_link.graph_sync.ask_keep = lambda _others: pytest.fail("聞かなくてよい")
    before = window.document
    _card(window).check.click()
    _card(window).check.click()
    assert window.document == before


def test_dialog_starts_with_the_smaller_change(qapp) -> None:
    dialog = KeepDialog("「スライド用」")
    assert dialog.keep() == "others"
    dialog.mine_radio.click()
    assert dialog.keep() == "mine"
