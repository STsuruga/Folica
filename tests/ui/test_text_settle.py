"""打っている途中のほかの操作で、打った文字と、変えた書式の両方が残ることを確かめる。"""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QLineEdit
from text_helpers import BOX, TEXT, Key, click, compose, double_click, item, key, open_window, rich, type_text, undo_count, words

from folica.model.document import Page, Run, Text
from folica.model.edit import add_page
from folica.model.storage import load_document
from folica.ui.inspector.fields import ColorField


def _typing(*others, kind: str = "existing"):
    """文字を打っている途中の窓と、その id。"""
    window = open_window(TEXT, *others)
    if kind == "new":
        key(window, Key.Key_T)
        click(window, 30.0, 60.0)
    else:
        double_click(window, 23.0, 22.0)
    type_text(window, "typed")
    return window, window.canvas_view.text_editor.item_id


def _field(window, name: str) -> QLineEdit:
    return next(e for e in window.inspector.findChildren(QLineEdit, name) if e.isVisible())


def _type_number(edit: QLineEdit, text: str) -> None:
    edit.setFocus()
    edit.selectAll()
    QTest.keyClicks(edit, text)


def _pick(window, name: str, value: str) -> None:
    combo = next(c for c in window.inspector.findChildren(QComboBox, name) if c.isVisible())
    combo.setCurrentIndex(combo.findData(value))


@pytest.mark.parametrize("kind", ["existing", "new"])
@pytest.mark.parametrize(("change", "attr", "value"), [
    ("size", "size_pt", 20.0), ("font", "font", "Times New Roman"), ("color", "color", "#123456"), ("align", "align", "right"),
])
def test_changing_a_setting_keeps_typed_text(qapp, monkeypatch, kind, change, attr, value) -> None:
    monkeypatch.setattr(ColorField, "_pick_color", lambda _self, _init: QColor("#123456"))
    window, item_id = _typing(kind=kind)
    section = window.inspector._sections["text"]
    if change == "size":
        _type_number(_field(window, "textSizePtInput"), "20")
        QTest.keyClick(_field(window, "textSizePtInput"), Key.Key_Return)
    elif change == "font":
        _pick(window, "textFontCombo", value)
    elif change == "align":
        _pick(window, "textAlignCombo", value)
    else:
        section._text_color._on_clicked()
    text = item(window, item_id).text
    assert words(window, item_id) == "typed" and getattr(text, attr) == value
    assert undo_count(window) == 2  # 文字と書式で1つずつ


@pytest.mark.parametrize("kind", ["existing", "new"])
def test_typed_number_and_typed_text_are_both_saved(qapp, tmp_path, kind: str) -> None:
    window, item_id = _typing(kind=kind)
    _type_number(_field(window, "textSizePtInput"), "20")  # Enter を押さない
    _type_number(_field(window, "itemXInput"), "44")
    assert window.save_file_as(tmp_path / "a.folica")
    saved = next(i for i in load_document(tmp_path / "a.folica").pages[0].items if i.id == item_id)
    assert (saved.text.paragraphs, saved.text.size_pt, saved.x) == (((Run("typed"),),), 20.0, 44.0)


def test_unusable_number_does_not_lose_the_text(qapp, tmp_path) -> None:
    window, _ = _typing()
    edit = _field(window, "textSizePtInput")
    _type_number(edit, "9999")
    assert not window.save_file_as(tmp_path / "a.folica")
    assert words(window, "t") == "typed" and item(window, "t").text.size_pt == 9.0
    assert edit.property("error") is True  # 直す所が分かる


def test_box_settings_keep_typed_text(qapp) -> None:
    window = open_window(BOX)
    double_click(window, 85.0, 42.0)
    type_text(window, "typed")
    _type_number(_field(window, "boxTextSizeInput"), "15")
    window.inspector._sections["box"]._fill_check.click()
    box = item(window, "b")
    assert (words(window, "b"), box.text.size_pt, box.fill) == ("typed", 15.0, None)


def test_settings_before_typing_are_used_for_the_new_text(qapp) -> None:
    window = open_window()
    key(window, Key.Key_T)
    click(window, 30.0, 60.0)
    _pick(window, "textFontCombo", "Meiryo")
    _type_number(_field(window, "textSizePtInput"), "20")
    QTest.keyClick(_field(window, "textSizePtInput"), Key.Key_Return)
    assert window.canvas_view.is_editing_text and undo_count(window) == 0
    window.canvas_view.setFocus()
    type_text(window, "a")
    window.finish_editing()
    text = window.current_page.items[0].text
    assert (text.font, text.size_pt, text.paragraphs) == ("Meiryo", 20.0, ((Run("a"),),))


def test_emptied_text_with_a_pending_number_just_disappears(qapp, tmp_path) -> None:
    window = open_window(TEXT)
    double_click(window, 23.0, 22.0)
    key(window, Key.Key_Delete)
    _type_number(_field(window, "itemXInput"), "44")
    assert window.save_file_as(tmp_path / "a.folica")
    assert window.current_page.items == ()


@pytest.mark.parametrize("typing", ["typed", "converting"])
def test_closing_asks_and_saves_typed_text(qapp, monkeypatch, tmp_path, typing: str) -> None:
    window = open_window(TEXT)
    window.current_file = tmp_path / "a.folica"
    double_click(window, 23.0, 22.0)
    type_text(window, "typed") if typing == "typed" else compose(window, "typed")
    asked = []
    monkeypatch.setattr(window, "_ask_unsaved_choice", lambda: asked.append(1) or "save")
    assert window.close() and asked == [1]
    assert load_document(tmp_path / "a.folica").pages[0].items[0].text.paragraphs == ((Run("typed"),),)


def test_page_change_and_back_keeps_typed_text(qapp) -> None:
    window = open_window(TEXT)
    window.apply_document(add_page(window.document, Page("q", "2枚目", 100.0, 80.0)))
    double_click(window, 23.0, 22.0)
    type_text(window, "typed")
    window.select_page("q")
    assert window.canvas_view.page.id == "q" and not window.canvas_view.is_editing_text
    window.select_page("p")
    assert words(window, "t") == "typed"


@pytest.mark.parametrize("kind", ["existing", "new"])
def test_align_uses_the_typed_size(qapp, kind: str) -> None:
    window, item_id = _typing(kind=kind)
    window.arrange.preview("r")
    (target,) = window.canvas_view.overlay_layer.preview_targets
    window.align_bar.align_clicked.emit("r", "右")
    text = item(window, item_id)
    assert words(window, item_id) == "typed"
    width = window.canvas_view.measure_page_text_sizes(window.current_page)[item_id][0]
    assert text.x + width == pytest.approx(180.0) and target.x == pytest.approx(text.x)


def test_undo_button_returns_the_whole_edit(qapp) -> None:
    window, _ = _typing()
    window.undo()
    assert words(window, "t") == "hello" and not window.canvas_view.is_editing_text
    window.redo()
    assert words(window, "t") == "typed"


def test_keys_do_not_reach_the_page_while_a_button_has_focus(qapp) -> None:
    window, _ = _typing(BOX)
    window.theme_toggle_button.setFocus(Qt.FocusReason.TabFocusReason)
    assert not window.canvas_view.hasFocus()
    QTest.keyClick(window.theme_toggle_button, Key.Key_Delete)
    assert item(window, "t") is not None and window.canvas_view.is_editing_text


def test_missing_character_note_follows_typing(qapp) -> None:
    window = open_window(TEXT, BOX)
    double_click(window, 23.0, 22.0)
    note = window.inspector._sections["text"]._missing_note
    assert note.isHidden()
    compose(window, "", commit="⇌")
    assert not note.isHidden() and note.text().startswith("この書体に無い文字: ⇌")
    key(window, Key.Key_Backspace)
    assert note.isHidden()
    window.canvas_view.text_editor.start_existing("b")
    compose(window, "", commit="⇌")
    window.finish_editing()
    assert not window.inspector._sections["box"]._missing_note.isHidden()


def test_long_text_in_a_small_box_is_drawn_to_its_end(qapp) -> None:
    window = open_window(BOX)
    double_click(window, 85.0, 42.0)
    type_text(window, "w" * 60)
    QApplication.processEvents()
    editor = window.canvas_view.text_editor
    assert editor.text_rect().width() > BOX.w
    assert window.canvas_view.item_graphics["b"].boundingRect().contains(editor.text_rect())


def test_hidden_text_is_not_started(qapp) -> None:
    window = open_window(Text("h", "文字", 20.0, 20.0, rich((Run("a"),)), hidden=True))
    assert not window.canvas_view.text_editor.start_existing("h")
