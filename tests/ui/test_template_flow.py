"""「並べ方」から、グラフと画像を置き直す。"""

from __future__ import annotations

import pytest

from folica.model.document import Document, Graph, Page, Project, RichText, Run, Text
from folica.model.templates import SLIDE_TITLE_END_MM, TEMPLATES
from folica.render.fake import FakeRenderer
from folica.ui.main_window import MainWindow


@pytest.fixture
def window(qapp):
    made = MainWindow(theme="light", renderer=FakeRenderer())
    made.resize(1300, 900)
    made.show()
    yield made
    made.confirm_discard_or_save = lambda: True
    made.close()


def _load(window, *items) -> None:
    page = Page("p", "シート", 180.0, 100.0, items=items)
    window._replace_document(Document(pages=(page,), projects={"pr": Project("pr", "x.gra", b"data")}), None)


def _graphs(count: int) -> list[Graph]:
    return [Graph(f"g{i}", f"グラフ{i}", 5.0 + i * 25, 5.0, 60.0, 45.0, "pr") for i in range(count)]


def test_the_menu_has_every_template_with_a_picture(window) -> None:
    actions = window.page_tabs.template_menu.actions()
    assert [a.text() for a in actions] == [t.name for t in TEMPLATES]
    assert not any(a.icon().isNull() for a in actions)


def test_choosing_moves_the_graphs_and_one_undo_returns_them(window) -> None:
    _load(window, *_graphs(3))
    before = window.document
    window.page_tabs.template_actions["left"].trigger()
    first, second, third = window.current_page.items
    assert first.w > second.w and second.x == third.x and second.y < third.y
    assert window.toast_label.text() == "「左に大きく1つ、右に縦2つ」に並べました"
    window.undo()
    assert window.document == before


def test_the_message_tells_what_was_not_moved(window) -> None:
    note = Text("n", "文字", 5.0, 90.0, RichText(((Run("説明"),),), "Arial", 10.0, "#000000", "left"))
    _load(window, *_graphs(3), note)
    window.page_tabs.template_actions["h2"].trigger()
    text = window.toast_label.text()
    assert "残りの1個は動かしていません" in text and "ほかの文字や図形は動かしていません" in text


def test_without_graphs_nothing_changes_and_it_says_why(window) -> None:
    _load(window)
    window.page_tabs.template_actions["h2"].trigger()
    assert window.toast_label.text() == "グラフか画像を置いてから選んでください。" and not window.history.can_undo


def test_slide_title_place_matches_the_guide_on_the_page(window) -> None:
    window._replace_document(Document(pages=(Page("s", "スライド用", 338.7, 190.5, "slide"),)), None)
    assert window.canvas_view._slide_guide_rect.rect().bottom() == SLIDE_TITLE_END_MM
