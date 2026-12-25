"""設定の欄で、打ちかけの値や、触っていないものの値が変わらないことを確かめる。"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QLineEdit

from folica.model.document import Box, Document, Graph, Page, Project, RichText, Run, Stroke, Text
from folica.ui.inspector.fields import ColorField
from folica.ui.main_window import MainWindow

BOX = Box(id="b", name="箱", kind="rect", x=20.0, y=30.0, w=40.0, h=20.0, fill="#E6EEF0", stroke=Stroke("#0F4C5C", 1.0))
TEXT = Text(id="t", name="文", x=10.0, y=10.0, text=RichText(((Run("hello"),),), "Arial", 9.0, "#222222"))


def _graph(item_id: str, font_pt: float | None = None, *, name: str = "グラフ", font: str | None = None) -> Graph:
    return Graph(id=item_id, name=name, x=10.0, y=10.0, w=60.0, h=40.0, project="j", font_pt=font_pt, font=font)


def _open(*items, selected: tuple[str, ...] = ()) -> MainWindow:
    window = MainWindow(theme="light")
    window.resize(1280, 720)
    page = Page(id="p", name="論文用", width=180.0, height=100.0, kind="paper", items=items)
    window._replace_document(Document(pages=(page,), projects={"j": Project(id="j", file_name="a.gra", data=b"g")}), None)
    window.show()
    window.canvas_view.set_selected_ids(selected)
    QApplication.processEvents()
    return window


def _item(window: MainWindow, item_id: str):
    return next(i for i in window.current_page.items if i.id == item_id)


def _field(window: MainWindow, name: str) -> QLineEdit:
    """見えている欄を返す。"""
    return next(e for e in window.inspector.findChildren(QLineEdit, name) if e.isVisible())


def _type(edit: QLineEdit, text: str) -> None:
    edit.setFocus()
    edit.selectAll()
    QTest.keyClicks(edit, text)


def _pick_from_list(window: MainWindow, name: str, index: int) -> None:
    """一覧を開いて選ぶ。開いても、数の欄は editingFinished を出さない。"""
    combo = window.inspector.findChild(QComboBox, name)
    assert combo is not None
    combo.showPopup()
    QApplication.processEvents()
    combo.view().setCurrentIndex(combo.model().index(index, 0))
    QTest.keyClick(combo.view(), Qt.Key.Key_Return)
    QApplication.processEvents()


def test_typed_number_survives_choosing_from_a_list(qapp) -> None:
    window = _open(BOX, TEXT, selected=("b",))
    _type(_field(window, "strokeWidthInput"), "3")
    _pick_from_list(window, "strokeDashCombo", 2)
    assert _item(window, "b").stroke == Stroke("#0F4C5C", 3.0, "dot")

    window.canvas_view.set_selected_ids(("t",))
    _type(_field(window, "textSizePtInput"), "20")
    _pick_from_list(window, "textAlignCombo", 1)
    text = _item(window, "t").text
    assert (text.size_pt, text.align) == (20.0, "center")


def test_typed_number_survives_color_and_check(qapp, monkeypatch) -> None:
    monkeypatch.setattr(ColorField, "_pick_color", lambda _self, _init: QColor("#123456"))
    window = _open(BOX, selected=("b",))
    section = window.inspector._sections["box"]
    # 画面の押し方によっては欄から出た知らせが先に来るので、押した知らせだけを直接送る
    _type(_field(window, "strokeWidthInput"), "3")
    section._stroke_color._on_clicked()
    assert _item(window, "b").stroke == Stroke("#123456", 3.0)
    _type(_field(window, "itemWInput"), "80")
    section._ratio_check.click()
    box = _item(window, "b")
    assert (box.w, box.h, box.keep_ratio) == (80.0, 20.0, True)


def test_unusable_number_keeps_its_reason_after_choosing(qapp) -> None:
    window = _open(BOX, selected=("b",))
    section = window.inspector._sections["box"]
    _type(_field(window, "strokeWidthInput"), "999")
    section._stroke_dash.combo.setCurrentIndex(1)
    assert _item(window, "b").stroke == Stroke("#0F4C5C", 1.0, "dash")
    assert section._stroke_width.has_error and section._stroke_width._error_label.isVisible()


def test_wheel_over_a_list_changes_nothing(qapp) -> None:
    window = _open(TEXT, selected=("t",))
    before = window.document
    for name in ("textFontCombo", "textAlignCombo"):
        combo = window.inspector.findChild(QComboBox, name)
        at = QPointF(combo.rect().center())
        down = QPoint(0, -120)
        event = QWheelEvent(
            at, QPointF(combo.mapToGlobal(at.toPoint())), down, down,
            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False,
        )
        QApplication.sendEvent(combo, event)
    assert window.document == before


def test_typing_and_erasing_in_a_mixed_field_changes_nothing(qapp) -> None:
    window = _open(_graph("a", 8.0), _graph("c", 10.0))
    edit = _field(window, "allGraphsFontPtInput")
    assert (edit.text(), edit.placeholderText()) == ("", "複数")
    edit.setFocus()
    QTest.keyClicks(edit, "1")
    QTest.keyClick(edit, Qt.Key.Key_Backspace)
    QTest.keyClick(edit, Qt.Key.Key_Return)
    assert (_item(window, "a").font_pt, _item(window, "c").font_pt) == (8.0, 10.0)

    # 値をそろえた後なら、空にして「Graphica のまま」に戻せる
    _type(edit, "9")
    QTest.keyClick(edit, Qt.Key.Key_Return)
    edit.selectAll()
    QTest.keyClick(edit, Qt.Key.Key_Delete)
    QTest.keyClick(edit, Qt.Key.Key_Return)
    assert (_item(window, "a").font_pt, _item(window, "c").font_pt) == (None, None)
    assert edit.placeholderText() == "Graphica のまま"


def test_dimension_line_stays_and_follows_after_enter(qapp) -> None:
    window = _open(BOX, selected=("b",))
    overlay = window.canvas_view.overlay_layer
    edit = _field(window, "itemWInput")
    _type(edit, "50")
    QTest.keyClick(edit, Qt.Key.Key_Return)
    assert edit.hasFocus()
    assert overlay.dimension_mode == "w" and "50" in overlay.dimension_labels["w"]
    window.canvas_view.setFocus()
    assert overlay.dimension_mode == ""


@pytest.mark.parametrize("name", ["2026_測定_試料A_300K_" + "とても長い名前" * 8, "<b>x</b>"])
def test_long_or_markup_name_does_not_push_fields_out(qapp, name) -> None:
    window = _open(_graph("a", name=name, font="とても長い書体の名前" * 6), selected=("a",))
    panel = window.inspector
    for field in ("itemXInput", "itemWInput", "graphFontPtInput"):
        edit = _field(window, field)
        assert edit.mapTo(panel, QPoint(edit.width(), 0)).x() < panel.width()
    heading = panel.props_heading_label
    assert heading.textFormat() == Qt.TextFormat.PlainText
    assert heading.text() == name if len(name) < 20 else heading.text() != name and heading.toolTip()


def test_cards_do_not_stretch_after_a_taller_section(qapp) -> None:
    window = _open(BOX, TEXT, selected=("t",))
    card = next(c for c in window.inspector._sections["text"]._cards if c.isVisible())
    before = card.height()
    window.canvas_view.set_selected_ids(("b",))
    QApplication.processEvents()
    window.canvas_view.set_selected_ids(("t",))
    QApplication.processEvents()
    assert card.height() == before
