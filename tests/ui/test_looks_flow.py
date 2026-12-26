"""多角形の道具、透明度・角・矢じりの設定、「基準を動かさない」を、画面の操作で確かめる。"""

from __future__ import annotations

import math

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit

from folica.model.document import Arrow, Box, Curve, Document, Graph, Head, Page, Project
from folica.model.outline import polygon_points
from folica.ui.main_window import MainWindow

SHIFT, ALT, NO = Qt.KeyboardModifier.ShiftModifier, Qt.KeyboardModifier.AltModifier, Qt.KeyboardModifier.NoModifier
LEFT = Qt.MouseButton.LeftButton


def _window(*items) -> MainWindow:
    window = MainWindow(theme="light")
    window.resize(1280, 760)
    window._replace_document(Document((Page("p1", "論文用", 180.0, 100.0, items=items),)), None)
    window.show()
    window.canvas_view.setFocus()
    QApplication.processEvents()
    return window


def _item(window: MainWindow, item_id: str):
    return next(i for i in window.current_page.items if i.id == item_id)


def _select(window: MainWindow, *ids: str):
    window.canvas_view.set_selected_ids(ids)
    QApplication.processEvents()
    return window.inspector._sections[window.inspector._active_kind]


def _type(edit: QLineEdit, text: str) -> None:
    edit.setFocus()
    edit.selectAll()
    QTest.keyClicks(edit, text)
    QTest.keyClick(edit, Qt.Key.Key_Return)
    QApplication.processEvents()


def _drag(window: MainWindow, start: tuple[float, float], end: tuple[float, float], mods=NO) -> None:
    view = window.canvas_view
    points = [view.viewportTransform().map(QPointF(*p)).toPoint() for p in (start, end)]
    QTest.mousePress(view.viewport(), LEFT, mods, points[0])
    for p in (points[0] + QPoint(6, 6), points[1]):
        QApplication.sendEvent(view.viewport(), QMouseEvent(
            QEvent.Type.MouseMove, QPointF(p), QPointF(view.viewport().mapToGlobal(p)), Qt.MouseButton.NoButton, LEFT, mods))
    QTest.mouseRelease(view.viewport(), LEFT, mods, points[1])
    QApplication.processEvents()


RECT = Box("b", "四角", "rect", 20.0, 20.0, 40.0, 30.0, radius=2.0, fill="#112233")


def test_polygon_is_drawn_with_the_last_used_number_of_corners(qapp) -> None:
    window = _window()
    QTest.keyClick(window.canvas_view, Qt.Key.Key_Y)
    assert window.canvas_view.active_tool_name == "polygon"
    _drag(window, (20.0, 20.0), (60.0, 50.0), ALT)
    first = window.current_page.items[-1]
    assert (first.kind, first.sides, first.name) == ("polygon", 6, "多角形")
    assert (first.w, first.h) == pytest.approx((40.0, 30.0), abs=0.5)
    section = window.inspector._sections["box"]
    assert section._sides_slider.isVisible() and not section._radius_field.isVisible() and not section._each_corner.isVisible()
    _type(section._sides_slider.number, "3")
    assert window.current_page.items[-1].sides == 3

    window.canvas_view.setFocus()
    QTest.keyClick(window.canvas_view, Qt.Key.Key_Y)
    _drag(window, (150.0, 80.0), (110.0, 60.0), ALT | SHIFT)  # 左上へ引く
    second = window.current_page.items[-1]
    assert second.sides == 3 and (second.x + second.w, second.y + second.h) == pytest.approx((150.0, 80.0), abs=0.5)
    points = polygon_points(second)
    lengths = [math.dist(a, b) for a, b in zip(points, points[1:] + points[:1], strict=True)]
    assert max(lengths) == pytest.approx(min(lengths))


def test_clearness_changes_only_the_fill_and_is_undone_at_once(qapp) -> None:
    window = _window(RECT, Box("n", "塗りなし", "rect", 80.0, 20.0, 20.0, 20.0))
    section = _select(window, "b")
    assert section._clear_slider.number.text() == "0"
    _type(section._clear_slider.number, "35")
    assert _item(window, "b").opacity == pytest.approx(0.65) and _item(window, "b").fill == "#112233"
    window.undo()
    assert _item(window, "b").opacity == 1.0
    assert not _select(window, "n")._clear_slider.isVisible()
    _type(_select(window, "b", "n")._clear_slider.number, "50")
    assert (_item(window, "b").opacity, _item(window, "n").opacity) == (0.5, 1.0)


def test_each_corner_can_be_set_and_put_back_together(qapp) -> None:
    window = _window(RECT)
    section = _select(window, "b")
    before = window.document
    assert section._radius_field.isVisible() and not section._corner_fields[0].isVisible()
    QTest.mouseClick(section._each_corner, LEFT, pos=QPoint(8, 7))
    assert window.document is before and not section._radius_field.isVisible()
    assert [f.line_edit.text() for f in section._corner_fields] == [section._corner_fields[0].line_edit.text()] * 4
    _type(section._corner_fields[1].line_edit, "8")
    assert _item(window, "b").corners == (2.0, 8.0, 2.0, 2.0)
    _type(section._corner_fields[1].line_edit, "2")
    assert _item(window, "b").corners is None and _item(window, "b").radius == 2.0
    assert section._corner_fields[0].isVisible()  # 同じ値になっても、打っている欄は消えない
    _type(section._corner_fields[3].line_edit, "5")
    QTest.mouseClick(section._each_corner, LEFT, pos=QPoint(8, 7))
    assert (_item(window, "b").corners, _item(window, "b").radius) == (None, 5.0)
    assert section._radius_field.isVisible() and not section._corner_fields[0].isVisible()


def test_heads_of_arrows_and_open_curves(qapp) -> None:
    points = ((10.0, 60.0), (30.0, 80.0), (50.0, 60.0))
    window = _window(Arrow("a", "矢印", 10.0, 10.0, 60.0, 10.0), Curve("c", "曲線", points), Curve("d", "輪", points, closed=True))
    heads = _select(window, "a")._heads
    assert heads["start"].shape.currentText() == "なし" and not heads["start"].size_box.isVisible()
    assert heads["end"].shape.currentText() == "三角" and heads["end"].size_box.currentText() == "中"
    heads["end"].size_box.setCurrentIndex(2)
    heads["start"].shape.setCurrentIndex(heads["start"].shape.findData("oval"))
    arrow = _item(window, "a")
    assert (arrow.head_start, arrow.start_head, arrow.end_head) == (True, Head("oval", "m"), Head("triangle", "l"))
    heads["end"].shape.setCurrentIndex(0)
    assert _item(window, "a").head_end is False and _item(window, "a").end_head.size == "l"

    curve_heads = _select(window, "c")._heads
    curve_heads["end"].shape.setCurrentIndex(curve_heads["end"].shape.findData("stealth"))
    assert _item(window, "c").head_end and _item(window, "c").end_head.shape == "stealth"
    assert not _select(window, "d")._heads["end"].isVisible()


def test_when_the_basis_moves_everything_goes_to_the_edge(qapp) -> None:
    window = _window(Box("a", "箱1", "rect", 60.0, 10.0, 20.0, 10.0), Box("b", "箱2", "rect", 20.0, 40.0, 20.0, 10.0))
    bar, overlay = window.align_bar, window.canvas_view.overlay_layer
    _select(window, "a")
    assert not bar.keep_first_checkbox.isVisible()
    _select(window, "a", "b")
    assert bar.keep_first and bar.keep_first_checkbox.isVisible() and overlay.basis_rect is not None
    bar.keep_first_checkbox.setChecked(False)
    assert overlay.basis_rect is None and not bar.basis_label.isVisible()
    bar.align_buttons["l"].click()
    assert [i.x for i in window.current_page.items] == [20.0, 20.0]
    window.undo()
    assert [i.x for i in window.current_page.items] == [60.0, 20.0]
    bar.to_page_checkbox.setChecked(True)
    assert not bar.keep_first_checkbox.isEnabled() and bar.basis_label.text() == "基準: シート"
    bar.align_buttons["l"].click()
    assert [i.x for i in window.current_page.items] == [0.0, 0.0]


@pytest.mark.parametrize("width", [1120, 1280, 1500])
def test_the_bar_stays_inside_the_window(qapp, width: int) -> None:
    window = _window()
    page = Page("p1", "論文用", 180.0, 100.0, items=(
        Graph("g", "とても長い名前のグラフ" * 4, 10.0, 10.0, 50.0, 40.0, "j"), Box("b", "箱", "rect", 80.0, 10.0, 20.0, 20.0)))
    window._replace_document(Document((page,), projects={"j": Project("j", "a.gra", b"g")}), None)
    window.resize(width, 700)
    _select(window, "g", "b")
    bar = window.align_bar
    assert window.width() == width
    for box in (bar.keep_first_checkbox, bar.to_page_checkbox, bar.use_frames_checkbox):
        assert box.isVisible() and box.geometry().right() <= bar.width() and box.width() >= box.minimumSizeHint().width()
