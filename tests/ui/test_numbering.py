"""(a)(b) 番号付けボタンの UI 連動・履歴・finish_editing・エラー案内を検証する。"""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QInputMethodEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

from folica.model.document import Box, Document, Graph, Page, Project, RichText, Run, Text
from folica.model.edit import move_items
from folica.model.richtext import plain_text
from folica.render.base import GraphRenderer, RenderRequest
from folica.ui.main_window import MainWindow


class _NoopRenderer(GraphRenderer):
    def request(self, request: RenderRequest) -> None:
        del request


def _make_window(items: tuple = (), *, extra_pages: tuple[Page, ...] = (), kind: str = "paper") -> MainWindow:
    name = "論文用" if kind == "paper" else "スライド用"
    page = Page(id="p1", name=name, width=180.0, height=100.0, kind=kind, items=items)  # type: ignore[arg-type]
    doc = Document(
        pages=(page, *extra_pages),
        projects={"j1": Project(id="j1", file_name="s.gra", data=b"sample")},
    )
    window = MainWindow(theme="light", renderer=_NoopRenderer())
    window.resize(1280, 720)
    window._replace_document(doc, None)
    window.show()
    window.canvas_view.setFocus()
    QApplication.processEvents()
    return window


def _commit_ime(widget, text: str) -> None:
    event = QInputMethodEvent()
    event.setCommitString(text)
    QApplication.sendEvent(widget, event)
    QApplication.processEvents()


def test_number_button_warns_without_graphs_and_preserves_existing_numbers(qapp) -> None:
    old_num = Text(id="n1", name="番号", x=3.0, y=2.5, text=RichText(((Run("(a)", bold=True),),), "Arial", 10.0, "#111111"), number=True)
    hid_graph = Graph(id="gh", name="隠グラフ", x=10.0, y=10.0, w=50.0, h=40.0, project="j1", hidden=True)
    window = _make_window((old_num, hid_graph))
    before = window.document

    btn = window.findChild(QPushButton, "numberButton")
    assert btn is not None
    QTest.mouseClick(btn, Qt.MouseButton.LeftButton)
    QApplication.processEvents()

    assert window.toast_label.isVisible()
    assert "グラフか画像を置いてから押してください" in window.toast_label.text()
    assert window.document == before
    assert not window.history.can_undo


def test_number_button_numbers_renumbers_idempotent_and_single_undo(qapp) -> None:
    g_right = Graph(id="g_r", name="右", x=95.0, y=10.0, w=60.0, h=45.0, project="j1")
    g_left = Graph(id="g_l", name="左", x=10.0, y=14.0, w=60.0, h=45.0, project="j1")
    manual = Text(id="tm", name="文字", x=5.0, y=80.0, text=RichText(((Run("(a)"),),), "Arial", 8.0, "#111111"), number=False)
    other_num = Text(id="np2", name="番号", x=3.0, y=2.5, text=RichText(((Run("(a)", bold=True),),), "Arial", 10.0, "#111111"), number=True)
    p2 = Page(id="p2", name="2枚目", width=180.0, height=100.0, items=(other_num,))
    window = _make_window((g_right, g_left, manual), extra_pages=(p2,))
    doc0 = window.document
    btn = window.page_tabs.number_button

    # 1 回目: 左→右の順で (a)(b) が最前面に付き、履歴が 1 つ増える
    QTest.mouseClick(btn, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert len(window.history._undo_stack) == 1
    nums = [i for i in window.current_page.items if isinstance(i, Text) and i.number]
    assert [plain_text(n.text) for n in nums] == ["(a)", "(b)"]
    assert (nums[0].x, nums[0].y) == pytest.approx((11.0, 9.5))
    assert (nums[1].x, nums[1].y) == pytest.approx((96.0, 5.5))
    assert manual in window.current_page.items
    assert window.document.pages[1].items == (other_num,)

    # 同じ状態で再度押しても履歴を増やさない
    doc1 = window.document
    QTest.mouseClick(btn, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert window.document == doc1
    assert len(window.history._undo_stack) == 1

    # グラフの位置を入れ替えて押すと 1 履歴で付け直される
    window.apply_document(move_items(window.document, "p1", ("g_l",), 0.0, 40.0))
    doc_before_renum = window.document
    undo_before = len(window.history._undo_stack)
    QTest.mouseClick(btn, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert len(window.history._undo_stack) == undo_before + 1
    nums2 = [i for i in window.current_page.items if isinstance(i, Text) and i.number]
    assert (nums2[0].x, nums2[0].y) == pytest.approx((96.0, 5.5))  # g_r が (a)
    assert (nums2[1].x, nums2[1].y) == pytest.approx((11.0, 49.5))  # g_l が (b)

    # 元に戻すと付け直し前・最初の Document にそれぞれ完全一致で戻る
    assert window.undo()
    assert window.document == doc_before_renum
    assert window.undo()
    assert window.undo()
    assert window.document == doc0


def test_number_button_calls_finish_editing_and_aborts_on_invalid_input(qapp) -> None:
    g1 = Graph(id="g1", name="グラフ1", x=10.0, y=10.0, w=60.0, h=45.0, project="j1")
    box = Box(id="b1", name="箱1", kind="rect", x=100.0, y=60.0, w=25.0, h=15.0)
    txt = Text(id="t1", name="文字", x=100.0, y=15.0, text=RichText(((Run("old"),),), "Arial", 8.0, "#111111"))
    window = _make_window((g1, box, txt))
    btn = window.page_tabs.number_button

    # 1) 使えない文字の大きさを打ちかけた状態で押すと finish_editing() が False を返し、何もしない
    window.inspector.all_graphs_input.setFocus()
    window.inspector.all_graphs_input.selectAll()
    QTest.keyClicks(window.inspector.all_graphs_input, "0")
    doc_before = window.document
    QTest.mouseClick(btn, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert window.document == doc_before
    assert not any(isinstance(i, Text) and i.number for i in window.current_page.items)

    # 2) 有効な文字編集中に押すと、文字を確定してから番号を付ける
    assert window.canvas_view.text_editor.start_existing("t1")
    _commit_ime(window.canvas_view, "確定文字")
    QTest.mouseClick(btn, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert not window.canvas_view.is_editing_text
    saved_txt = next(i for i in window.current_page.items if i.id == "t1")
    assert isinstance(saved_txt, Text) and plain_text(saved_txt.text) == "確定文字"
    assert any(isinstance(i, Text) and i.number for i in window.current_page.items)

    # 3) 重ね順の名前変更中に押すと、名前変更を確定してから番号を処理する
    layers_tab = window.inspector.findChild(QPushButton, "inspectorTabLayers")
    assert layers_tab is not None
    QTest.mouseClick(layers_tab, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert window.inspector.layers_panel.start_rename("b1")
    row = window.inspector.layers_panel.row_for("b1")
    assert row is not None and row.rename_edit is not None
    _commit_ime(row.rename_edit, "新しい箱")
    QTest.mouseClick(btn, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert not window.inspector.layers_panel.is_renaming()
    assert next(i for i in window.current_page.items if i.id == "b1").name == "新しい箱"
