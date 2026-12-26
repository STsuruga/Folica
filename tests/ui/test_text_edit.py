"""図の上で文字を打つ。入り方、終わり方、キー、日本語の変換、マウス。"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QGuiApplication, QImage, QInputMethodEvent, QInputMethodQueryEvent, QMouseEvent, QPainter, QTextCharFormat
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton
from text_helpers import (
    BOX,
    CTRL,
    SHIFT,
    TEXT,
    Key,
    at,
    click,
    compose,
    double_click,
    item,
    key,
    open_window,
    rich,
    type_text,
    undo_count,
    words,
)

from folica.model.document import RichText, Run, Text
from folica.model.edit import add_item, update_page
from folica.model.geometry import item_bounds
from folica.model.storage import load_document
from folica.ui.canvas import text_input


def _place(window, x: float = 30.0, y: float = 30.0) -> None:
    key(window, Key.Key_T)
    click(window, x, y)


# --- 入り方と終わり方 ---


def test_tool_places_text_and_typing_starts_at_once(qapp) -> None:
    window = open_window()
    before = window.document
    _place(window)
    assert window.canvas_view.is_editing_text and window.document is before
    assert window.tool_rail.active_tool_id == "select"
    type_text(window, "vAg r")  # 道具のキーも、動かすための Space も、文字になる
    assert window.document is before and window.tool_rail.active_tool_id == "select"
    key(window, Key.Key_Escape)
    (text,) = window.current_page.items
    assert (text.x, text.y) == pytest.approx((30.0, 30.0), abs=0.3)
    assert text.text == RichText(((Run("vAg r"),),), "Arial", 8.0, "#111111")
    assert window.selected_ids == (text.id,) and undo_count(window) == 1
    window.undo()
    assert window.document == before


def test_slide_starts_larger(qapp) -> None:
    window = open_window(kind="slide")
    _place(window)
    type_text(window, "a")
    assert window.finish_editing() and window.current_page.items[0].text.size_pt == 18.0


@pytest.mark.parametrize("typed", ["", "  "])
def test_empty_text_leaves_nothing(qapp, typed: str) -> None:
    window = open_window()
    before = window.document
    _place(window)
    type_text(window, typed)
    key(window, Key.Key_Escape)
    assert window.document is before and undo_count(window) == 0 and window.selected_ids == ()
    assert window.canvas_view.page == window.current_page


@pytest.mark.parametrize("how", ["escape", "ctrl_enter", "click_outside", "tool_key", "tool_button"])
def test_every_way_out_keeps_the_text(qapp, how: str) -> None:
    window = open_window(TEXT)
    double_click(window, 23.0, 22.0)
    type_text(window, "new")
    {
        "escape": lambda: key(window, Key.Key_Escape),
        "ctrl_enter": lambda: key(window, Key.Key_Return, CTRL),
        "click_outside": lambda: click(window, 150.0, 80.0),
        "tool_key": lambda: window.set_active_tool("text"),
        "tool_button": lambda: window.tool_rail.tool_clicked.emit("select", "選択"),
    }[how]()
    assert not window.canvas_view.is_editing_text
    assert words(window, "t") == "new" and undo_count(window) == 1
    assert window.selected_ids == (() if how == "click_outside" else ("t",))


def test_double_click_selects_all_and_emptying_removes(qapp) -> None:
    window = open_window(TEXT, BOX)
    double_click(window, 23.0, 22.0)
    editor = window.canvas_view.text_editor
    assert editor.item_id == "t" and editor.selection == ((0, 0), (0, 5))
    key(window, Key.Key_Delete)
    key(window, Key.Key_Escape)
    assert item(window, "t") is None and undo_count(window) == 1

    double_click(window, 85.0, 42.0)  # 四角の、文字の無い所でもよい
    assert editor.item_id == "b"
    key(window, Key.Key_Backspace)
    key(window, Key.Key_Escape)
    assert item(window, "b").text is None and undo_count(window) == 2
    double_click(window, 85.0, 42.0)
    type_text(window, "x")
    window.finish_editing()
    assert item(window, "b").text == RichText(((Run("x"),),), "Arial", 8.0, "#111111", "center")


def test_leaving_without_a_change_adds_no_history(qapp) -> None:
    # 分かれたままの文字を、触っていないのに書き換えない
    split = Text("t", "文字", 20.0, 20.0, rich((Run("he"), Run("llo"))))
    window = open_window(split)
    before = window.document
    double_click(window, 23.0, 22.0)
    type_text(window, "x")
    key(window, Key.Key_Z, CTRL)
    key(window, Key.Key_Escape)
    assert window.document is before and undo_count(window) == 0 and window.canvas_view.page == window.current_page


def test_locked_text_is_not_edited(qapp) -> None:
    window = open_window(Text("t", "文字", 20.0, 20.0, TEXT.text, locked=True))
    double_click(window, 23.0, 22.0)
    assert not window.canvas_view.is_editing_text


def test_text_in_a_group_keeps_the_group_selected(qapp) -> None:
    window = open_window(Text("t", "文字", 20.0, 20.0, TEXT.text, group="g"), Text("u", "文字", 20.0, 60.0, TEXT.text, group="g"))
    double_click(window, 23.0, 22.0)
    assert window.canvas_view.text_editor.item_id == "t"
    type_text(window, "x")
    window.finish_editing()
    assert (words(window, "t"), words(window, "u")) == ("x", "hello") and set(window.selected_ids) == {"t", "u"}


def test_change_from_elsewhere_does_not_drop_typed_text(qapp) -> None:
    window = open_window(TEXT)
    double_click(window, 23.0, 22.0)
    type_text(window, "new")
    window.apply_document(add_item(update_page(window.document, "p", width=170.0), "p", BOX))
    assert window.canvas_view.is_editing_text
    assert window.canvas_view.page.items[0].text.paragraphs == ((Run("new"),),)  # 見えている文字も、打ったまま
    window.finish_editing()
    assert words(window, "t") == "new" and item(window, "b") == BOX and window.current_page.width == 170.0


# --- 位置が動かない ---


@pytest.mark.parametrize("align", ["left", "center", "right"])
def test_place_does_not_move_before_during_and_after(qapp, align: str) -> None:
    body = rich((Run("cm"), Run("−1", "super"), Run(" AVAT")), (Run("日本", bold=True), Run("C", "sub")), (Run("右 fi", italic=True),),
                size=14.0, align=align)
    window = open_window(Text("t", "文字", 20.0, 20.0, body), Text("n", "文字", 100.0, 20.0, rich((Run("x"),))))
    view = window.canvas_view

    def bounds():
        return item_bounds(view.page.items[0], text_sizes=view.measure_page_text_sizes(view.page))

    def picture(clip_x: float) -> QImage:
        QApplication.processEvents()
        image = QImage(600, 400, QImage.Format.Format_RGB32)
        image.fill(Qt.GlobalColor.white)
        painter = QPainter(image)
        painter.scale(8.0, 8.0)
        painter.translate(-clip_x, -15.0)
        view.item_graphics["t"].paint(painter, None)
        painter.end()
        return image

    before, drawn = bounds(), picture(15.0)
    view.text_editor.start_existing("t")
    assert bounds() == before and picture(15.0) == drawn
    editing = view.text_editor.text_rect()
    assert (editing.x(), editing.y(), editing.width(), editing.height()) == pytest.approx((before.x, before.y, before.w, before.h))
    key(window, Key.Key_End, CTRL)
    type_text(window, "x")
    key(window, Key.Key_Backspace)
    key(window, Key.Key_Escape)
    after = bounds()
    assert (after.x, after.y, after.w, after.h) == pytest.approx((before.x, before.y, before.w, before.h), abs=1e-6)
    assert picture(15.0) == drawn


def test_frame_grows_with_the_text(qapp) -> None:
    window = open_window()
    _place(window)
    view = window.canvas_view
    sizes = []
    for text in ("a", "bc"):
        type_text(window, text)
        sizes.append(view.text_editor.text_rect())
    key(window, Key.Key_Return)
    type_text(window, "d")
    sizes.append(view.text_editor.text_rect())
    assert sizes[0].width() < sizes[1].width() == sizes[2].width() and sizes[1].height() < sizes[2].height()
    assert sizes[0].topLeft() == sizes[2].topLeft()


# --- キー ---


@pytest.mark.parametrize("mods", [CTRL | SHIFT, CTRL])
def test_script_keys(qapp, mods) -> None:
    window = open_window()
    _place(window)
    type_text(window, "cm")
    key(window, Key.Key_Plus, mods)
    type_text(window, "2")
    key(window, Key.Key_Plus, mods)
    type_text(window, "E")
    key(window, Key.Key_Equal, mods)
    type_text(window, "C")
    window.finish_editing()
    expected = ((Run("cm"), Run("2", "super"), Run("E"), Run("C", "sub")),)
    assert window.current_page.items[0].text.paragraphs == expected


def test_part_of_the_text_becomes_superscript_bold_italic(qapp, tmp_path) -> None:
    window = open_window(Text("t", "文字", 20.0, 20.0, rich((Run("cm−1"),))))
    window.canvas_view.text_editor.start_existing("t")
    key(window, Key.Key_End)
    for _ in range(2):
        key(window, Key.Key_Left, SHIFT)
    key(window, Key.Key_Plus, CTRL | SHIFT)
    key(window, Key.Key_Home)
    key(window, Key.Key_Right, SHIFT)
    key(window, Key.Key_B, CTRL)
    key(window, Key.Key_I, CTRL)
    key(window, Key.Key_End)
    type_text(window, "3")  # 上付きの後ろに足すと、上付きになる
    path = tmp_path / "図.folica"
    assert window.save_file_as(path)
    expected = ((Run("c", bold=True, italic=True), Run("m"), Run("−13", "super")),)
    assert load_document(path).pages[0].items[0].text.paragraphs == expected


def test_undo_in_editing_only_returns_typed_text(qapp) -> None:
    window = open_window(TEXT, BOX)
    window.canvas_view.set_selected_ids(("b",))
    window.nudge_selected(5.0, 0.0)
    double_click(window, 23.0, 22.0)
    editor = window.canvas_view.text_editor
    type_text(window, "ab")
    key(window, Key.Key_Z, CTRL)
    assert editor.rich.paragraphs == ((Run("a"),),)
    for _ in range(5):
        key(window, Key.Key_Z, CTRL)
    assert editor.rich.paragraphs == ((Run("hello"),),) and editor.is_active
    assert item(window, "b").x == 85.0  # 図の履歴は戻らない
    key(window, Key.Key_Y, CTRL)
    key(window, Key.Key_Z, CTRL | SHIFT)
    assert editor.rich.paragraphs == ((Run("ab"),),)
    key(window, Key.Key_Escape)
    key(window, Key.Key_Z, CTRL)
    assert words(window, "t") == "hello" and item(window, "b").x == 85.0


def test_moving_and_deleting_by_what_is_seen_as_one_letter(qapp) -> None:
    window = open_window(Text("t", "文字", 20.0, 20.0, rich((Run("e\u0301𝛼 two"),), (Run("b"),))))
    editor = window.canvas_view.text_editor
    editor.start_existing("t")
    key(window, Key.Key_Left)
    assert editor.caret == (0, 0) and not editor.has_selection
    key(window, Key.Key_Right)
    assert editor.caret == (0, 2)
    key(window, Key.Key_Right)
    key(window, Key.Key_Backspace)
    key(window, Key.Key_Backspace)
    assert editor.rich.paragraphs[0] == (Run(" two"),)
    key(window, Key.Key_Right, CTRL)
    assert editor.caret == (0, 1)
    key(window, Key.Key_Delete, CTRL)
    key(window, Key.Key_Delete)  # 行の終わりで消すと、次の行とつながる
    assert editor.rich.paragraphs == ((Run(" b"),),)
    key(window, Key.Key_Return)
    key(window, Key.Key_Up)
    assert editor.caret[0] == 0
    key(window, Key.Key_A, CTRL)
    assert editor.selection == ((0, 0), (1, 1))


class _Clipboard:
    text_value = ""

    def text(self) -> str: return self.text_value
    def setText(self, value: str) -> None: self.text_value = value


def test_copy_cut_and_paste_plain_text(qapp, monkeypatch) -> None:
    board = _Clipboard()  # 使っている人のクリップボードに触らない

    class Gui:
        inputMethod = staticmethod(QGuiApplication.inputMethod)
        clipboard = staticmethod(lambda: board)

    monkeypatch.setattr(text_input, "QGuiApplication", Gui)
    window = open_window(TEXT)
    double_click(window, 23.0, 22.0)
    key(window, Key.Key_C, CTRL)
    assert board.text_value == "hello"
    key(window, Key.Key_X, CTRL)
    board.text_value = "a\r\nb\tc\x07"
    key(window, Key.Key_V, CTRL)
    key(window, Key.Key_Escape)
    assert words(window, "t") == "a\nb c"
    assert window.selected_ids == ("t",)


def test_save_shortcut_works_while_typing(qapp, tmp_path) -> None:
    window = open_window(TEXT)
    window.current_file = tmp_path / "a.folica"
    double_click(window, 23.0, 22.0)
    type_text(window, "saved")
    key(window, Key.Key_S, CTRL)
    assert load_document(tmp_path / "a.folica").pages[0].items[0].text.paragraphs == ((Run("saved"),),)
    assert not window.history.is_dirty


# --- 日本語の変換 ---


def test_enter_and_escape_in_conversion_do_not_finish(qapp) -> None:
    window = open_window(TEXT)
    double_click(window, 23.0, 22.0)
    editor = window.canvas_view.text_editor
    compose(window, "にほん")
    assert editor.preedit == "にほん" and editor.rich.paragraphs == ((Run("hello"),),)
    assert window.canvas_view.page.items[0].text.paragraphs == ((Run("にほん"),),)  # 見た目は置き換わる
    assert len(editor.marks.underlines) == 1 and editor.marks.selection == ()
    for code in (Key.Key_Return, Key.Key_Escape):
        key(window, code)
        assert editor.is_active and editor.preedit == "にほん"
    compose(window, "", commit="日本")
    assert editor.rich.paragraphs == ((Run("日本"),),) and editor.preedit == ""
    key(window, Key.Key_Return)
    compose(window, "ご")
    compose(window, "")  # 変換をやめた
    key(window, Key.Key_Escape)
    assert words(window, "t") == "日本\n" and undo_count(window) == 1


def test_cancelled_conversion_gives_back_the_chosen_text(qapp) -> None:
    window = open_window(TEXT)
    double_click(window, 23.0, 22.0)
    compose(window, "に")
    compose(window, "")
    key(window, Key.Key_Escape)
    assert words(window, "t") == "hello" and undo_count(window) == 0


@pytest.mark.parametrize("how", ["finish", "tool", "outside", "focus", "save"])
def test_visible_conversion_is_kept_when_finished_midway(qapp, tmp_path, how: str) -> None:
    window = open_window()
    _place(window)
    type_text(window, "a")
    compose(window, "へんかん")
    {
        "finish": window.finish_editing,
        "tool": lambda: window.set_active_tool("text"),
        "outside": lambda: click(window, 150.0, 80.0),
        "focus": lambda: window.inspector.findChild(QPushButton, "inspectorTabProps").setFocus(),
        "save": lambda: window.save_file_as(tmp_path / "a.folica"),
    }[how]()
    window.finish_editing()
    assert window.current_page.items[0].text.paragraphs == ((Run("aへんかん"),),)


def test_conversion_committed_by_the_system_is_not_doubled(qapp, monkeypatch) -> None:
    """Windows は、終える途中に「変換中の文字の確定」を送ってくる。"""
    window = open_window()
    _place(window)
    compose(window, "かな")

    class Method:
        def commit(self) -> None: pass
        def update(self, _queries) -> None: pass
        def reset(self) -> None: compose(window, "", commit="かな")

    class Gui:
        inputMethod = staticmethod(Method)

    monkeypatch.setattr("folica.ui.canvas.text_edit.QGuiApplication", Gui)
    window.finish_editing()
    assert window.current_page.items[0].text.paragraphs == ((Run("かな"),),)


def test_conversion_caret_target_and_candidate_place(qapp) -> None:
    window = open_window(TEXT)
    view = window.canvas_view
    double_click(window, 23.0, 22.0)
    key(window, Key.Key_End)
    clause = QTextCharFormat()
    clause.setBackground(Qt.GlobalColor.yellow)
    kinds = QInputMethodEvent.AttributeType
    compose(window, "日本語", attributes=[
        QInputMethodEvent.Attribute(kinds.Cursor, 1, 1, None), QInputMethodEvent.Attribute(kinds.TextFormat, 0, 2, clause)])
    editor = view.text_editor
    (whole, thin), (target, thick) = editor.marks.underlines
    assert thick > thin and target.length() == pytest.approx(whole.length() * 2 / 3)
    assert editor.caret_rect().x() == pytest.approx(whole.x1() + whole.length() / 3)

    query = QInputMethodQueryEvent(Qt.InputMethodQuery.ImEnabled | Qt.InputMethodQuery.ImCursorRectangle)
    QApplication.sendEvent(view, query)
    assert query.value(Qt.InputMethodQuery.ImEnabled) is True
    rect = query.value(Qt.InputMethodQuery.ImCursorRectangle)
    expected = view.viewportTransform().map(editor.caret_rect().bottomLeft()) + QPointF(view.viewport().pos())
    assert (rect.x(), rect.bottom()) == pytest.approx((expected.x(), expected.y()), abs=1.0)
    window.finish_editing()
    QApplication.sendEvent(view, query := QInputMethodQueryEvent(Qt.InputMethodQuery.ImEnabled))
    assert not query.value(Qt.InputMethodQuery.ImEnabled)  # 打っていないときは、キーが道具に届く


def test_reconversion_replaces_the_chosen_word(qapp) -> None:
    window = open_window(Text("t", "文字", 20.0, 20.0, rich((Run("𝛼日本語"),))))
    editor = window.canvas_view.text_editor
    editor.start_existing("t")
    kinds = QInputMethodEvent.AttributeType
    compose(window, "", attributes=[QInputMethodEvent.Attribute(kinds.Selection, 2, 2, None)])
    assert editor.selection == ((0, 1), (0, 3))
    compose(window, "", commit="英")
    window.finish_editing()
    assert words(window, "t") == "𝛼英語"


# --- マウス ---


def test_click_drag_shift_and_double_click_choose_text(qapp) -> None:
    window = open_window(Text("t", "文字", 20.0, 20.0, rich((Run("one two"),), size=20.0)))
    view, editor = window.canvas_view, window.canvas_view.text_editor
    editor.start_existing("t")

    def place(index: int) -> tuple[float, float]:
        rect = editor._layout.caret_rect((0, index))
        return rect.x(), rect.center().y()

    click(window, *place(3))
    assert editor.caret == (0, 3) and not editor.has_selection
    click(window, *place(5), modifiers=SHIFT)
    assert editor.selection == ((0, 3), (0, 5))
    # QTest の mouseMove は押しているボタンを伝えないので、引いている知らせを直接送る
    pos = QPointF(at(window, *place(4)))
    QTest.mousePress(view.viewport(), Qt.MouseButton.LeftButton, pos=at(window, *place(1)))
    QApplication.sendEvent(view.viewport(), QMouseEvent(
        QEvent.Type.MouseMove, pos, QPointF(view.viewport().mapToGlobal(pos.toPoint())),
        Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    QTest.mouseRelease(view.viewport(), Qt.MouseButton.LeftButton, pos=pos.toPoint())
    assert editor.selection == ((0, 1), (0, 4))
    x, y = place(5)
    QTest.mouseDClick(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at(window, x, y))
    assert editor.selection == ((0, 4), (0, 7))
    assert item(window, "t").x == 20.0


def test_click_outside_also_selects_what_was_clicked(qapp) -> None:
    window = open_window(TEXT, BOX)
    double_click(window, 23.0, 22.0)
    type_text(window, "x")
    click(window, 82.0, 42.0)
    assert words(window, "t") == "x" and window.selected_ids == ("b",)


def test_zoom_and_theme_do_not_end_typing(qapp) -> None:
    window = open_window(TEXT)
    double_click(window, 23.0, 22.0)
    type_text(window, "x")
    window.canvas_view.set_zoom(3.0)
    window.toggle_theme()
    window.fit_page()
    type_text(window, "y")
    window.finish_editing()
    assert words(window, "t") == "xy"
