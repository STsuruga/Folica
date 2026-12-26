"""文字のそばの小さな帯。"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, QRect, QRectF, QSettings, QSize, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QToolButton
from text_helpers import TEXT, Key, click, double_click, item, key, open_window, rich, type_text, words

from folica.model.document import Run, Text
from folica.ui import symbols
from folica.ui.text_bar import place_bar


def _bar(window):
    return window.text_bar_link.bar


def _press(button: QToolButton) -> None:
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)


def test_bar_appears_only_while_typing(qapp) -> None:
    window = open_window(TEXT)
    assert _bar(window) is None
    double_click(window, 23.0, 22.0)
    assert _bar(window).isVisible() and _bar(window).palette_box.isHidden()
    key(window, Key.Key_Escape)
    assert not _bar(window).isVisible()


def test_buttons_change_the_chosen_text_and_keep_the_choice(qapp) -> None:
    window = open_window(TEXT)
    double_click(window, 23.0, 22.0)
    bar, editor, view = _bar(window), window.canvas_view.text_editor, window.canvas_view
    for name, run in (("super", Run("hello", "super")), ("sub", Run("hello", "sub")), ("bold", Run("hello", "sub", bold=True)),
                      ("italic", Run("hello", "sub", True, True)), ("sub", Run("hello", "normal", True, True))):
        _press(bar.style_buttons[name])
        assert editor.rich.paragraphs == ((run,),)
        assert editor.selection == ((0, 0), (0, 5)) and view.hasFocus() and editor.is_active
        assert bar.style_buttons["super"].isChecked() == (run.script == "super")
        assert bar.style_buttons["sub"].isChecked() == (run.script == "sub")
        assert (bar.style_buttons["bold"].isChecked(), bar.style_buttons["italic"].isChecked()) == (run.bold, run.italic)


def test_button_shows_where_the_caret_is(qapp) -> None:
    window = open_window(Text("t", "文字", 20.0, 20.0, rich((Run("cm"), Run("−1", "super")))))
    window.canvas_view.text_editor.start_existing("t")
    button = _bar(window).style_buttons["super"]
    key(window, Key.Key_End)
    assert button.isChecked()
    key(window, Key.Key_Home)
    assert not button.isChecked()
    _press(button)  # 選んでいなければ、次に打つ文字から
    assert button.isChecked()
    type_text(window, "x")
    assert window.canvas_view.text_editor.rich.paragraphs[0][0] == Run("x", "super")


def test_symbols_are_inserted_and_remembered(qapp) -> None:
    window = open_window(TEXT)
    double_click(window, 23.0, 22.0)
    bar = _bar(window)
    _press(bar.symbols_button)
    assert bar.palette_box.isVisible()
    shown = [b for b in bar.palette_box.findChildren(QToolButton) if b.text() and b not in bar.recent_buttons]
    assert "".join(b.text() for b in shown) == "".join(chars for _title, chars in symbols.SYMBOL_GROUPS)
    for ch in "α≥α":
        _press(next(b for b in shown if b.text() == ch))
    assert window.canvas_view.hasFocus()
    key(window, Key.Key_Escape)
    assert words(window, "t") == "α≥α" and symbols.recent_symbols() == "α≥"

    again = open_window(TEXT)  # 次に開いたときも、先頭に出る
    double_click(again, 23.0, 22.0)
    assert [b.text() for b in _bar(again).recent_buttons][:3] == ["α", "≥", ""]


def test_recent_symbols_keep_eight_and_ignore_broken_memory(qapp) -> None:
    for ch in "αβγδεζηθκ":
        symbols.remember_symbol(ch)
    assert symbols.recent_symbols() == "κθηζεδγβ"
    settings: QSettings = symbols.user_settings()
    settings.setValue(symbols._KEY, "zα<b>")
    assert symbols.recent_symbols() == "α"


def test_pressing_between_buttons_does_not_finish(qapp) -> None:
    window = open_window(TEXT)
    double_click(window, 23.0, 22.0)
    QTest.mouseClick(_bar(window), Qt.MouseButton.LeftButton, pos=QPoint(2, 2))
    assert window.canvas_view.is_editing_text


@pytest.mark.parametrize(("target", "expected"), [
    (QRectF(100, 200, 50, 20), (96, 150)),  # 上
    (QRectF(100, 20, 50, 20), (96, 50)),  # 上に入らなければ下
    (QRectF(100, 45, 50, 220), (160, 45)),  # 上下に入らなければ右
    (QRectF(400, 45, 190, 220), (190, 45)),  # 左
    (QRectF(590, 200, 50, 20), (396, 150)),  # 右の端からはみ出さない
    (QRectF(-90, 200, 50, 20), (4, 150)),
    (QRectF(4, 4, 590, 290), (4, 256)),  # どこも空いていなければ、窓の中に収める
])
def test_place_near_the_text(target: QRectF, expected: tuple[int, int]) -> None:
    assert place_bar(target, QSize(200, 40), QSize(600, 300)) == expected


@pytest.mark.parametrize("point", [(1.0, 1.0), (170.0, 1.0), (1.0, 95.0), (170.0, 95.0), (90.0, 50.0)])
@pytest.mark.parametrize("zoom", [None, 4.0])
def test_bar_stays_in_the_window_and_off_the_text(qapp, point, zoom) -> None:
    window = open_window()
    window.resize(window.minimumSize())
    qapp.processEvents()
    view = window.canvas_view
    if zoom:
        view.set_zoom(zoom)
        view.centerOn(*point)
    key(window, Key.Key_T)
    click(window, *point)
    type_text(window, "abc")
    bar = _bar(window)
    size = bar.size()
    for opened in (False, True):
        bar.symbols_button.setChecked(opened)
        area, place = view.viewport().rect(), QRect(bar.pos(), bar.size())
        assert area.contains(place), (area, place)
        text = view.viewportTransform().mapRect(view.text_editor.text_rect()).toAlignedRect()
        assert not place.intersects(text)
    bar.symbols_button.setChecked(False)
    view.set_zoom(1.0)
    assert bar.size() == size and item(window, "x") is None
