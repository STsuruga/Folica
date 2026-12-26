"""Ctrl+C・X・V: Folica の中のコピー・切り取り・貼り付け。"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from folica.model.document import Arrow, Box, Document, Graph, Page, Project, RichText, Run, Text
from folica.model.geometry import arrow_endpoints
from folica.model.storage import load_document, save_document
from folica.render.base import GraphRenderer
from folica.ui.main_window import MainWindow

K, CTRL = Qt.Key, Qt.KeyboardModifier.ControlModifier


class _Quiet(GraphRenderer):
    def request(self, request) -> None:
        pass


def _box(item_id: str, x: float, **extra) -> Box:
    return Box(id=item_id, name=item_id, kind="rect", x=x, y=20.0, w=20.0, h=10.0, **extra)


def _graph(item_id: str, project: str) -> Graph:
    return Graph(id=item_id, name="g", x=5.0, y=40.0, w=50.0, h=40.0, project=project, font_pt=8.0)


def _doc(*items, projects=None, second=(), size=(180.0, 100.0)) -> Document:
    first = Page(id="p1", name="1", width=180.0, height=100.0, kind="paper", items=items)
    other = Page(id="p2", name="2", width=size[0], height=size[1], kind="paper", items=tuple(second))
    return Document(pages=(first, other), projects=projects or {})


@pytest.fixture
def window(qapp):
    win = MainWindow(theme="light", renderer=_Quiet())
    win.resize(1280, 720)
    win.show()
    return win


def _open(win: MainWindow, doc: Document) -> None:
    win._replace_document(doc, None)
    win.canvas_view.setFocus()
    QApplication.processEvents()


def _press(win: MainWindow, key: Qt.Key) -> None:
    QTest.keyClick(win.canvas_view, key, CTRL)


def _new(win: MainWindow, before: Document) -> list:
    old = {i.id for p in before.pages for i in p.items}
    return [i for i in win.current_page.items if i.id not in old]


def test_copy_changes_nothing_and_each_paste_is_shifted_and_one_undo(window) -> None:
    doc = _doc(_box("a", 10.0, locked=True), _box("b", 60.0))
    _open(window, doc)
    others = QGuiApplication.clipboard().text()  # 使っている人の本物なので、読むだけ
    window.canvas_view.set_selected_ids(("b", "a"))
    _press(window, K.Key_C)
    assert window.document == doc and not window.history.can_undo
    assert QGuiApplication.clipboard().text() == others

    _press(window, K.Key_V)
    one = _new(window, doc)
    assert [(i.x, i.y, i.name, i.locked) for i in one] == [(14.0, 24.0, "a", False), (64.0, 24.0, "b", False)]
    assert window.current_page.items[:2] == doc.pages[0].items, "元は変わらず、貼ったものがいちばん手前"
    assert [i.name for s in window.selected_ids for i in one if i.id == s] == ["b", "a"], "基準は、選んだ順のまま"
    after_one = window.document
    _press(window, K.Key_V)
    assert [i.x for i in _new(window, after_one)] == [18.0, 68.0]
    window.undo()
    assert window.document == after_one
    window.undo()
    assert window.document == doc


def test_paste_on_another_page_keeps_the_place_and_comes_inside_a_small_page(window) -> None:
    doc = _doc(_box("a", 150.0), size=(89.0, 60.0))
    _open(window, doc)
    window.canvas_view.set_selected_ids(("a",))
    _press(window, K.Key_C)
    window.select_page("p2")
    _press(window, K.Key_V)
    (pasted,) = window.current_page.items
    assert (pasted.x, pasted.y) == (69.0, 20.0), "シートの外に貼ると、どこへ行ったか分からない"

    _open(window, _doc(_box("a", 60.0)))
    window.canvas_view.set_selected_ids(("a",))
    _press(window, K.Key_C)
    window.select_page("p2")
    _press(window, K.Key_V)
    assert (window.current_page.items[0].x, window.current_page.items[0].y) == (60.0, 20.0)


def test_cut_and_paste_returns_to_the_same_place_and_skips_locked(window) -> None:
    doc = _doc(_box("a", 10.0), _box("b", 60.0, locked=True), _box("c", 100.0))
    _open(window, doc)
    window.canvas_view.set_selected_ids(("a", "b"))
    _press(window, K.Key_X)
    assert [i.id for i in window.current_page.items] == ["b", "c"]
    assert "切り取っていません" in window.toast_label.text()
    _press(window, K.Key_V)
    (back,) = _new(window, doc)
    assert (back.name, back.x, back.y) == ("a", 10.0, 20.0)
    window.undo()
    window.undo()
    assert window.document == doc

    window.canvas_view.set_selected_ids(("b",))
    cut = window.document
    _press(window, K.Key_X)
    assert window.document == cut
    _press(window, K.Key_V)
    assert [i.name for i in _new(window, cut)] == ["a"], "切り取れなかったときは、前に覚えたものを残す"


def test_groups_and_arrows_point_to_the_pasted_ones(window) -> None:
    a, b, c = _box("a", 10.0, group="G"), _box("b", 60.0, group="G"), _box("c", 120.0, group="H")
    inner = Arrow(id="in", name="in", x1=0.0, y1=0.0, x2=1.0, y2=1.0, from_id="a", to_id="b", group="G")
    outer = Arrow(id="out", name="out", x1=0.0, y1=0.0, x2=1.0, y2=1.0, from_id="b", to_id="c")
    hidden = _box("h", 150.0, group="H", hidden=True)
    doc = _doc(a, b, c, inner, outer, hidden)
    _open(window, doc)
    seen = arrow_endpoints(outer, {i.id: i for i in doc.pages[0].items})
    window.canvas_view.set_selected_ids(("a", "b", "in", "out"))
    _press(window, K.Key_C)
    _press(window, K.Key_V)
    new = {i.name: i for i in _new(window, doc)}
    assert set(new) == {"a", "b", "in", "out"}
    assert new["a"].group == new["b"].group == new["in"].group not in (None, "G", "H")
    assert (new["in"].from_id, new["in"].to_id) == (new["a"].id, new["b"].id)
    assert (new["out"].from_id, new["out"].to_id) == (new["b"].id, None)
    assert (new["out"].x2, new["out"].y2) == pytest.approx((seen[1][0] + 4.0, seen[1][1] + 4.0))

    before = window.document
    window.canvas_view.set_selected_ids(("c",))
    _press(window, K.Key_C)
    _press(window, K.Key_V)
    (only,) = _new(window, before)
    assert only.group is None and not only.hidden, "隠したものは覚えず、1つだけのまとまりも作らない"


def test_graph_pastes_into_another_file_with_its_own_data(window, tmp_path) -> None:
    mine, theirs = Project(id="j", file_name="a.gra", data=b"mine"), Project(id="j", file_name="b.gra", data=b"theirs")
    _open(window, _doc(_graph("g", "j"), projects={"j": mine}))
    window.canvas_view.set_selected_ids(("g",))
    _press(window, K.Key_C)
    _press(window, K.Key_V)
    assert window.document.projects == {"j": mine}, "同じファイルの中では、中身を増やさない"

    doc = _doc(_graph("g", "j"), projects={"j": theirs})
    _open(window, doc)
    _press(window, K.Key_V)
    (pasted,) = _new(window, doc)
    assert window.document.projects[pasted.project].data == b"mine"
    assert window.document.projects["j"] == theirs, "番号が同じでも、相手のグラフを書き換えない"
    save_document(window.document, tmp_path / "x.folica")
    assert load_document(tmp_path / "x.folica") == window.document

    _open(window, _doc())
    _press(window, K.Key_V)
    assert window.document.projects["j"] == mine


def test_nothing_to_paste_or_copy(window) -> None:
    doc = _doc(_box("a", 10.0))
    _open(window, doc)
    _press(window, K.Key_V)
    assert window.document == doc and "先にコピー" in window.toast_label.text()
    _press(window, K.Key_C)
    _press(window, K.Key_X)
    assert window.document == doc and not window.history.can_undo


def test_while_typing_the_keys_work_on_the_letters(window, monkeypatch) -> None:
    text = Text(id="t", name="文字", x=10.0, y=10.0, text=RichText(((Run("AB"),),), "Arial", 10.0, "#111111"))
    doc = _doc(text)
    _open(window, doc)
    window.canvas_view.set_selected_ids(("t",))
    kept: list[str] = [""]
    fake = SimpleNamespace(text=lambda: kept[0], setText=lambda value: kept.__setitem__(0, value))

    class App(QGuiApplication):
        clipboard = staticmethod(lambda: fake)

    monkeypatch.setattr("folica.ui.canvas.text_input.QGuiApplication", App)
    assert window.canvas_view.text_editor.start_existing("t")
    for key in (K.Key_A, K.Key_C):
        _press(window, key)
    assert kept == ["AB"]
    QTest.keyClick(window.canvas_view, K.Key_End)
    _press(window, K.Key_V)
    window.finish_editing()
    (item,) = window.current_page.items
    assert item.text.paragraphs[0][0].text == "ABAB"
