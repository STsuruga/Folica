"""タブとシートを、窓の中で使う。足す・消す・並べ替えが1回で戻り、見ている所が飛ばない。"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QInputMethodEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QPushButton

from folica.model.document import Box, Page, Project, validate_document
from folica.model.edit import add_items, add_page, add_project, update_page
from folica.model.sheets import sheets_with
from folica.ui.export_dialog import ExportChoice
from folica.ui.main_window import MainWindow
from folica.ui.sheet_controller import draw_thumbnail


@pytest.fixture
def window(qapp):
    win = MainWindow()
    win.show()
    win.apply_document(add_items(win.document, win.current_page_id, (Box("b", "箱", kind="rect", x=0, y=0, w=90, h=100, fill="#FF0000"),)))
    QApplication.processEvents()
    yield win
    win.history.mark_saved()
    win.close()


def _ids(window) -> list[str]:
    return [p.id for p in window.document.pages]


def _tab(window, page_id: str) -> QPushButton:
    return window.page_tabs.findChild(QPushButton, f"pageTab_{page_id}")


def test_add_sheet_is_one_step_and_shown_at_once(window) -> None:
    before, first = window.document, window.current_page_id
    zoom = window.canvas_view.set_zoom(2.0)
    window.sheet_list.add_button.click()
    assert len(window.document.pages) == 2 and window.current_page_id == _ids(window)[1] != first
    assert window.canvas_view.page_id == window.current_page_id and window.canvas_view.zoom_factor == pytest.approx(zoom)
    assert len(window.page_tabs.findChildren(QPushButton, f"pageTab_{first}")) == 1  # タブは増えない
    window.undo()
    assert window.document == before and window.current_page_id == first
    window.redo()
    validate_document(window.document)


def test_undo_stays_in_the_tab_that_was_open(window) -> None:
    window.add_page_from_preset("スライド 16:9", 338.7, 190.5, "slide")
    slide = window.current_page_id
    window.sheets.add()
    window.undo()
    assert window.current_page_id == slide


def test_duplicate_then_delete(window) -> None:
    first = window.current_page_id
    window.sheets.duplicate()
    copy = window.current_page
    assert copy.id != first and copy.items[0].id != "b" and copy.items[0].w == 90
    window.sheets.delete()
    assert _ids(window) == [first] == [window.current_page_id]
    assert not window.sheet_list.delete_button.isEnabled()
    depth = len(window.history._undo_stack)
    window.sheets.delete()  # 最後の1枚は消えない
    assert _ids(window) == [first] and len(window.history._undo_stack) == depth


def test_moving_a_sheet_keeps_the_shown_one(window) -> None:
    first = window.current_page_id
    window.sheets.add()
    second = window.current_page_id
    window.sheet_list.moved.emit(second, 0)
    assert _ids(window) == [second, first] and window.current_page_id == second
    window.undo()
    assert _ids(window) == [first, second]


def test_size_changes_every_sheet_of_the_tab(window) -> None:
    window.sheets.add()
    window.apply_document(update_page(window.document, window.current_page_id, width=120.0, height=80.0))
    assert {(p.width, p.height) for p in window.document.pages} == {(120.0, 80.0)}
    window.undo()
    assert {(p.width, p.height) for p in window.document.pages} == {(180.0, 100.0)}


def test_a_tab_opens_where_it_was_left(window) -> None:
    first = window.current_page_id
    window.sheets.add()
    second = window.current_page_id
    window.add_page_from_preset("スライド 16:9", 338.7, 190.5, "slide")
    QTest.mouseClick(_tab(window, first), Qt.MouseButton.LeftButton)
    assert window.current_page_id == second


def test_rename_and_escape(window) -> None:
    first = window.current_page_id
    window.sheets.add()
    window.page_tabs.start_rename(first)
    edit = window.page_tabs.findChild(QLineEdit, "tabNameEdit")
    edit.setText("図1")
    assert window.finish_editing()  # 保存などの前にも決まる
    assert {p.name for p in window.document.pages} == {"図1"}
    window.page_tabs.start_rename(first)
    edit = window.page_tabs.findChild(QLineEdit, "tabNameEdit")
    edit.setText("やめる")
    QTest.keyClick(edit, Qt.Key.Key_Escape)
    assert {p.name for p in window.document.pages} == {"図1"}
    window.undo()
    assert {p.name for p in window.document.pages} == {"論文用"}


def test_a_change_from_outside_keeps_the_name_being_typed(window) -> None:
    first = window.current_page_id
    window.page_tabs.start_rename(first)
    edit = window.page_tabs.findChild(QLineEdit, "tabNameEdit")
    edit.setText("図2")
    more = Box("c", "箱", kind="rect", x=100, y=0, w=80, h=100, fill="#00FF00")
    window.apply_document(add_items(window.document, first, (more,)))  # Graphica の保存が届いたときと同じ
    assert window.document.pages[0].name == "論文用" and edit.isVisible() and edit.text() == "図2"
    assert window.finish_editing() and window.document.pages[0].name == "図2"
    assert _tab(window, first).text().startswith("図2")


def test_deleting_a_tab_can_be_undone(window) -> None:
    first = window.current_page_id
    window.sheets.delete_tab(first)
    assert _ids(window) == [first]  # 最後のタブは消えない
    window.add_page_from_preset("スライド 16:9", 338.7, 190.5, "slide")
    slide, before = window.current_page_id, window.document
    window.sheets.delete_tab(first)
    assert _ids(window) == [slide] and window.current_page_id == slide
    window.sheets.add()
    window.undo()
    window.undo()
    assert window.document == before


def test_thumbnails_show_the_sheet_and_are_not_redrawn_for_nothing(window, monkeypatch) -> None:
    got, real = {}, window.sheet_list.set_thumbnail

    def keep(page_id: str, image) -> None:
        got[page_id] = image
        real(page_id, image)

    monkeypatch.setattr(window.sheet_list, "set_thumbnail", keep)
    window.sheets._drawn.clear()
    window.sheets.draw_now()
    image = got.pop(window.current_page_id)
    assert image.pixelColor(image.width() // 4, image.height() // 2).name() == "#ff0000"
    assert image.pixelColor(image.width() * 3 // 4, image.height() // 2).name() == "#ffffff"
    window.sheets.draw_now()
    assert not got
    window.nudge_selected(0, 0)
    more = Box("c", "箱", kind="rect", x=100, y=0, w=80, h=100, fill="#00FF00")
    window.apply_document(add_items(window.document, window.current_page_id, (more,)))
    window.sheets.draw_now()
    assert list(got) == [window.current_page_id]


def test_other_sheets_never_ask_for_a_new_render(window) -> None:
    from folica.model.document import Graph

    graph = Graph("g", "A", x=0, y=0, w=80, h=60, project="p")
    doc = add_project(window.document, Project("p", "a.gra", b"x"))
    doc = add_page(doc, Page("z", "論文用", 180.0, 100.0, items=(graph,), tab=window.current_page_id))
    window.apply_document(doc)
    asked = []
    window._graph_renderer.request = lambda request: asked.append(request)
    window.sheets.draw_now()
    assert not asked and window.graph_controller.still_visual(window.document, graph) is None


def test_a_new_figure_opens_a_new_window(window) -> None:
    started, before = [], window.document
    window.start_window = lambda: started.append(True)
    action = next(a for a in window._menu.actions() if a.text().startswith("新しいウィンドウ"))
    action.trigger()
    assert started == [True] and window.document is before

    def fail() -> None:
        raise OSError

    window.start_window = fail
    action.trigger()
    assert "開けませんでした" in window.toast_label.text()


def test_zoom_bar_and_keys(window) -> None:
    view = window.canvas_view
    window.zoom_bar.zoom_requested.emit(2.0)
    assert view.zoom_factor == pytest.approx(2.0) and window.zoom_bar.percent_button.text() == "200%"
    view.setFocus()
    QTest.keyClick(view, Qt.Key.Key_Plus, Qt.KeyboardModifier.ControlModifier)
    assert view.zoom_factor == pytest.approx(2.5)
    QTest.keyClick(view, Qt.Key.Key_Minus, Qt.KeyboardModifier.ControlModifier)
    assert view.zoom_factor == pytest.approx(2.0)
    window.zoom_bar.fit_requested.emit()
    assert view.is_fitted and view.zoom_factor != pytest.approx(2.0)


def test_opening_another_file_forgets_the_old_sheets(window) -> None:
    window.sheets.add()
    window.new_document(prompt_if_dirty=False)
    assert len(sheets_with(window.document, window.current_page_id)) == 1 and window.sheets._drawn == {}
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_exported_sheets_get_different_names(window, monkeypatch) -> None:
    asked = []
    window.export_controller.choose_format = lambda: ExportChoice("pdf", 600, False)
    window.export_controller.choose_save_path = lambda path, _format: asked.append(path.name)
    window.export_controller.export_current_page()
    window.sheets.add()
    window.export_controller.export_current_page()
    assert asked == ["無題_論文用.pdf", "無題_論文用 2.pdf"]


def test_pictures_come_back_when_returning_to_a_tab(window) -> None:
    first = window.current_page_id
    window.sheets.draw_now()
    window.add_page_from_preset("スライド 16:9", 338.7, 190.5, "slide")
    window.sheets.draw_now()
    window.sheets.open_tab(first)
    assert not window.sheet_list.card_for(first).has_thumbnail
    window.sheets.draw_now()
    assert window.sheet_list.card_for(first).has_thumbnail


def test_many_sheets_are_drawn_little_by_little(window, monkeypatch) -> None:
    for _ in range(5):
        window.sheets.add()
    monkeypatch.setattr("folica.ui.sheet_controller._AT_ONCE_S", 0.0)
    window.sheets._timer.stop()
    window.sheets.draw_now()
    done = [i for i in _ids(window) if window.sheet_list.card_for(i).has_thumbnail]
    assert done == [window.current_page_id]  # 今のシートが先
    QTest.qWait(300)
    assert all(window.sheet_list.card_for(i).has_thumbnail for i in _ids(window))


@pytest.mark.parametrize(("w", "h"), [(0.01, 5000.0), (5000.0, 0.01), (10.0, 5000.0)])
def test_a_very_thin_sheet_does_not_make_a_huge_picture(qapp, w: float, h: float) -> None:
    image = draw_thumbnail(Page("p", "細長い", w, h), {}, 184)
    assert 1 <= image.width() <= 184 and 1 <= image.height() <= 320


def test_double_click_renames_even_a_tab_that_was_not_open(window) -> None:
    first = window.current_page_id
    window.add_page_from_preset("スライド 16:9", 338.7, 190.5, "slide")
    button = _tab(window, first)
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    assert _tab(window, first) is button and window.current_page_id == first
    zoom = window.canvas_view.set_zoom(2.0)
    QTest.mouseDClick(button, Qt.MouseButton.LeftButton)
    edit = window.page_tabs.findChild(QLineEdit, "tabNameEdit")
    assert edit.text() == "論文用" and window.canvas_view.zoom_factor == pytest.approx(zoom)
    edit.finish_cancel()
    QTest.keyClick(button, Qt.Key.Key_F2)
    assert window.page_tabs._name_edit is not None


def test_a_name_still_being_converted_is_kept(window) -> None:
    window.page_tabs.start_rename(window.current_page_id)
    edit = window.page_tabs._name_edit
    edit.clear()
    QApplication.sendEvent(edit, QInputMethodEvent("図三", []))
    QTest.keyClick(edit, Qt.Key.Key_Escape)
    assert window.page_tabs._name_edit is edit  # 変換をやめるだけで、欄は閉じない
    assert window.finish_editing() and window.current_page.name == "図三"


def test_menu_of_a_tab_that_went_away_does_nothing(window) -> None:
    window.page_tabs.start_rename("もう無い")
    assert window.page_tabs._name_edit is None


def test_many_tabs_do_not_widen_the_window(window) -> None:
    before = window.minimumSizeHint().width()
    for _ in range(20):
        window.add_page_from_preset("スライド 16:9", 338.7, 190.5, "slide")
    QApplication.processEvents()
    QTest.qWait(20)
    assert window.minimumSizeHint().width() <= max(before, window.minimumWidth()) and window.width() < 1400
    last, view = _tab(window, window.current_page_id), window.page_tabs.scroll.viewport()
    assert view.rect().contains(last.mapTo(view, last.rect().center()))
    assert window.page_tabs.number_button.isVisible()


def test_a_wrong_number_stops_the_move_to_another_sheet(window) -> None:
    first = window.current_page_id
    window.sheets.add()
    second = window.current_page_id
    window.select_page(first)
    window.canvas_view.set_selected_ids(("b",))
    edit = window.inspector.findChild(QLineEdit, "itemWInput")
    edit.setText("-5")
    assert not window.select_page(second)
    assert window.current_page_id == first and "元の数に戻しました" in window.toast_label.text()
    assert edit.text() == "90" and window.select_page(second)
