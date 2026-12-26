"""シートスタイルの窓: 選ぶ、向き、余白、マイスタイル、今のタブの編集。"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QRectF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPushButton

from folica.model.document import NO_MARGINS, Box, Margins, Page
from folica.model.edit import add_items
from folica.model.geometry import item_bounds
from folica.model.sheet_style import BUILT_IN, WORD_MARGINS, SheetStyle, style_problem
from folica.ui.main_window import MainWindow
from folica.ui.settings import keep_own_styles, own_styles, user_settings
from folica.ui.sheet_controller import draw_thumbnail
from folica.ui.sheet_style_dialog import CUSTOM, SheetStyleDialog

BOX = Box("b", "箱", kind="rect", x=100.0, y=70.0, w=60.0, h=20.0)


@pytest.fixture(autouse=True)
def no_own_styles(qapp):
    keep_own_styles(())
    yield
    keep_own_styles(())


@pytest.fixture
def window(qapp):
    win = MainWindow()
    win.resize(1280, 720)
    win.show()
    QApplication.processEvents()
    yield win
    win.history.mark_saved()
    win.close()


def _pick(dialog: SheetStyleDialog, name: str) -> None:
    for row in range(dialog.list.count()):
        style = dialog.list.item(row).data(Qt.ItemDataRole.UserRole)
        if style is not None and style.name == name:
            dialog.list.setCurrentRow(row)
            return
    raise AssertionError(name)


def _answer(monkeypatch, act, ok: bool = True) -> list[SheetStyleDialog]:
    """窓が開いたら act をして、決める(ok=False ならキャンセル)。"""
    opened: list[SheetStyleDialog] = []

    def run(self) -> int:
        opened.append(self)
        act(self)
        QTest.mouseClick(self.ok_button if ok else self.cancel_button, Qt.MouseButton.LeftButton)
        return self.result()

    monkeypatch.setattr(SheetStyleDialog, "exec", run)
    return opened


def _numbers(dialog: SheetStyleDialog) -> tuple[str, ...]:
    return tuple(e.text() for e in (dialog.width_edit, dialog.height_edit, *dialog.margin_edits))


@pytest.mark.parametrize("style", BUILT_IN, ids=lambda s: s.name)
def test_every_style_makes_a_tab_and_can_be_undone(window, monkeypatch, style) -> None:
    before = window.document
    _answer(monkeypatch, lambda d: _pick(d, style.name))
    window.page_tabs.add_page_requested.emit()
    page = window.current_page
    assert (page.name, page.width, page.height, page.kind, page.margins) == (
        style.name, style.width, style.height, style.kind, style.margins)
    assert len(window.document.pages) == 2
    tab = window.page_tabs.findChild(QPushButton, f"pageTab_{page.id}")
    assert tab is not None and style.name in tab.text()
    assert window.undo() and window.document == before
    assert window.redo() and window.document.pages[1] == page


def test_cancel_adds_nothing(window, monkeypatch) -> None:
    before = window.document
    _answer(monkeypatch, lambda d: _pick(d, "A3"), ok=False)
    window.sheets.add_tab()
    window.sheets.edit_style()
    assert window.document is before and not window.history.can_undo


def test_turning_and_margins(qapp) -> None:
    dialog = SheetStyleDialog()
    assert _numbers(dialog) == ("210", "297", "35", "30", "30", "30") and dialog.tall_button.isChecked()
    assert dialog.name_label.text() == "A4 縦" and dialog.margin_box.currentText() == "標準"
    dialog.wide_button.click()
    assert _numbers(dialog)[:2] == ("297", "210") and dialog.name_label.text() == "A4 横" and dialog.wide_button.isChecked()
    dialog.wide_button.click()
    assert _numbers(dialog)[:2] == ("297", "210")
    dialog.margin_edits[0].setText("20")
    assert dialog.margin_box.currentText() == CUSTOM and dialog.chosen().margins == Margins(20, 30, 30, 30)
    dialog.margin_box.setCurrentIndex(2)
    dialog.margin_box.activated.emit(2)
    assert dialog.chosen().margins == NO_MARGINS and dialog.chosen().name == "A4"
    dialog.width_edit.setText("200")
    assert dialog.name_label.text() == CUSTOM and dialog.chosen().name == CUSTOM


@pytest.mark.parametrize("bad", ["", "abc", "-1", "nan", "inf", "0", "5001"])
def test_an_unusable_size_cannot_be_decided(qapp, bad) -> None:
    dialog = SheetStyleDialog()
    for edit in (dialog.width_edit, dialog.height_edit):
        good = edit.text()
        edit.setText(bad)
        assert dialog.problem_label.text() and not dialog.ok_button.isEnabled() and not dialog.keep_button.isEnabled()
        dialog.accept()  # Enter でも決まらない
        assert dialog.result() != QDialog.DialogCode.Accepted
        edit.setText(good)
        assert not dialog.problem_label.text() and dialog.ok_button.isEnabled()


def test_margins_too_large_are_told(qapp) -> None:
    dialog = SheetStyleDialog()
    dialog.margin_edits[2].setText("180")
    assert dialog.problem_label.text() == "余白が大きすぎます" and not dialog.ok_button.isEnabled()


def test_own_styles_are_kept_replaced_and_removed(qapp) -> None:
    dialog = SheetStyleDialog()
    dialog.width_edit.setText("300")
    dialog.ask_name = lambda: "A4"
    dialog._keep()
    assert "最初からある" in dialog.problem_label.text() and own_styles() == ()
    dialog.ask_name = lambda: " ポスター "
    dialog._keep()
    assert own_styles() == (SheetStyle("ポスター", 300.0, 297.0, margins=WORD_MARGINS),)
    assert dialog.name_label.text() == "ポスター" and not dialog.remove_button.isHidden()

    again = SheetStyleDialog()  # 次に開いても残っている
    _pick(again, "ポスター")
    assert _numbers(again)[:2] == ("300", "297")
    again.height_edit.setText("400")
    again.ask_name, asked = (lambda: "ポスター"), []
    again.confirm = lambda text, _yes: asked.append(text) or False
    again._keep()
    assert asked and own_styles()[0].height == 297.0
    again.confirm = lambda _text, _yes: True
    again._keep()
    assert [s.height for s in own_styles()] == [400.0]
    again.remove_button.click()
    assert own_styles() == () and again.remove_button.isHidden()


def test_broken_memory_of_own_styles_is_ignored(qapp) -> None:
    user_settings().setValue("sheet/ownStyles", "{broken")
    assert own_styles() == () and style_problem(SheetStyleDialog().chosen()) is None


def test_inspector_shows_the_style_and_edits_it(window, monkeypatch) -> None:
    window.apply_document(add_items(window.document, window.current_page_id, (BOX,)))
    window.canvas_view.set_selected_ids(())
    window.sheets.add()
    window.select_page(window.document.pages[0].id)
    before = window.document
    name = window.inspector.findChild(QLabel, "sheetStyleName")
    assert name.text() == "論文 2段幅" and window.inspector.all_graphs_input is not None

    opened = _answer(monkeypatch, lambda d: (_pick(d, "A5"), d.wide_button.click()))
    QTest.mouseClick(window.inspector.findChild(QPushButton, "editSheetStyleButton"), Qt.MouseButton.LeftButton)
    assert any("2 枚すべて" in label.text() for label in opened[0].findChildren(QLabel))
    assert {(p.width, p.height, p.margins) for p in window.document.pages} == {(210.0, 148.0, WORD_MARGINS)}
    assert window.document.pages[0].items == (BOX,)  # 中身は動かない
    assert name.text() == "A5 横" and window.canvas_view.page_rect_item.rect() == QRectF(0, 0, 210, 148)
    assert window.undo() and window.document == before and name.text() == "論文 2段幅"


def test_editing_opens_with_the_current_numbers_and_no_change_keeps_history(window, monkeypatch) -> None:
    page = window.add_page_from_preset("図1", 123.5, 80.0, "paper", Margins(1, 2, 3, 4))
    window.history.reset(window.document)
    opened = _answer(monkeypatch, lambda d: None)
    window.sheets.edit_style()
    assert _numbers(opened[0]) == ("123.5", "80", "1", "2", "3", "4") and opened[0].ok_button.text() == "適用"
    assert not window.history.can_undo and window.current_page == page


def test_the_tab_name_follows_only_when_it_is_the_style_name(window, monkeypatch) -> None:
    window.add_page_from_preset("A4", 210.0, 297.0, "paper", WORD_MARGINS)
    _answer(monkeypatch, lambda d: _pick(d, "B5"))
    window.sheets.edit_style()
    assert window.current_page.name == "B5"
    window.sheets.rename(window.current_page_id, "図1")
    _answer(monkeypatch, lambda d: _pick(d, "A3"))
    window.sheets.edit_style()
    assert (window.current_page.name, window.current_page.width) == ("図1", 297.0)


def test_margin_line_is_on_the_canvas_only(window) -> None:
    line = window.canvas_view._margin_item
    assert not line.isVisible()
    window.add_page_from_preset("A4", 210.0, 297.0, "paper", WORD_MARGINS)
    assert line.isVisible() and line.rect() == QRectF(30.0, 35.0, 150.0, 232.0)
    page = window.current_page

    plain = Page(page.id, page.name, page.width, page.height, page.kind)
    assert draw_thumbnail(page, {}, 120) == draw_thumbnail(plain, {}, 120)
    window.select_page(window.document.pages[0].id)
    assert not line.isVisible()


def test_aligning_to_the_sheet_uses_the_margin(window) -> None:
    window.add_page_from_preset("A4", 210.0, 297.0, "paper", WORD_MARGINS)
    window.apply_document(add_items(window.document, window.current_page_id, (BOX,)))
    window.canvas_view.set_selected_ids(("b",))
    window.align_bar.to_page_checkbox.setChecked(True)
    assert window.align_bar.basis_label.text() == "基準: 余白"
    assert window.arrange.run("l")
    assert item_bounds(window.current_page.items[0]).left == pytest.approx(30.0)
