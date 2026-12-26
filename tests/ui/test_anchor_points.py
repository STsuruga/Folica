"""ペンで置く点と、ダイレクト選択で直す点・方向線。"""

from __future__ import annotations

import math

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from folica.model.anchors import CORNER, as_path
from folica.model.document import Arrow, Box, Curve, Document, Page, RichText, Run, Stroke, Text
from folica.model.geometry import curve_bounds
from folica.model.richtext import plain_text
from folica.render.fake import FakeRenderer
from folica.ui.canvas.text_layout import layout_for_item
from folica.ui.main_window import MainWindow

NO, ALT, SHIFT = Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.AltModifier, Qt.KeyboardModifier.ShiftModifier
LEFT, NONE = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton


def _window(*items) -> MainWindow:
    window = MainWindow(theme="light", renderer=FakeRenderer())
    window._replace_document(Document((Page("p1", "図", 180.0, 100.0, items=items),)), None, ())
    window.resize(1360, 780)
    window.show()
    QApplication.processEvents()
    return window


def _px(window: MainWindow, at: tuple[float, float]) -> QPoint:
    return window.canvas_view.mapFromScene(QPointF(*at))


def _send(window: MainWindow, kind: QEvent.Type, at, *, held: bool, modifiers=NO) -> None:
    view = window.canvas_view
    pos = QPointF(_px(window, at))
    button = NONE if kind == QEvent.Type.MouseMove else LEFT
    event = QMouseEvent(kind, pos, view.viewport().mapToGlobal(pos), button, LEFT if held else NONE, modifiers)
    QApplication.sendEvent(view.viewport(), event)


def _press(window, at, modifiers=NO) -> None:
    _send(window, QEvent.Type.MouseButtonPress, at, held=True, modifiers=modifiers)


def _move(window, at, modifiers=NO, *, held: bool = True) -> None:
    _send(window, QEvent.Type.MouseMove, at, held=held, modifiers=modifiers)


def _release(window, at, modifiers=NO) -> None:
    _send(window, QEvent.Type.MouseButtonRelease, at, held=False, modifiers=modifiers)


def _click(window, at, modifiers=NO) -> None:
    _press(window, at, modifiers)
    _release(window, at, modifiers)


def _drag(window, start, end, modifiers=ALT) -> None:
    _press(window, start, modifiers)
    _move(window, ((start[0] + end[0]) / 2, (start[1] + end[1]) / 2), modifiers)
    _move(window, end, modifiers)
    _release(window, end, modifiers)


def _double(window, at) -> None:
    _click(window, at)
    _send(window, QEvent.Type.MouseButtonDblClick, at, held=True)
    _release(window, at)


def _key(window, key) -> None:
    QTest.keyClick(window.canvas_view, key)


def _item(window, item_id: str):
    return next(i for i in window.current_page.items if i.id == item_id)


def _direct(window, item_id: str):
    window.set_active_tool("direct")
    window.canvas_view.set_selected_ids((item_id,))
    return window.canvas_view.overlay_layer


def _near(actual, expected, tol: float = 0.4) -> bool:
    return all(abs(a - b) <= tol for a, b in zip(actual, expected, strict=True))


RECT = Box("b", "箱", "rect", 40.0, 30.0, 60.0, 40.0, fill="#B2D4DC", stroke=Stroke("#0F4C5C", 1.0), opacity=0.5)
PATH = Curve("c", "線", ((30.0, 50.0), (80.0, 50.0), (130.0, 50.0)),
             handles=(CORNER, (-15.0, 0.0, 15.0, 0.0), CORNER))


# --- ペン -----------------------------------------------------------------------------------------


def test_click_makes_corners_and_pulling_makes_a_smooth_point(qapp) -> None:
    window = _window()
    overlay = window.canvas_view.overlay_layer
    _key(window, Qt.Key.Key_P)
    _click(window, (20.0, 20.0), ALT)
    _press(window, (60.0, 60.0), ALT)
    _move(window, (75.0, 60.0), ALT)
    assert _near(overlay.curve_draft_handles[1], (-15.0, 0.0, 15.0, 0.0))
    _release(window, (75.0, 60.0), ALT)
    _move(window, (90.0, 30.0), ALT, held=False)  # 離した後は、次の点の予告だけ
    assert _near(overlay.curve_draft_handles[1], (-15.0, 0.0, 15.0, 0.0))
    _click(window, (100.0, 20.0), ALT)
    _key(window, Qt.Key.Key_Return)
    curve = window.current_page.items[0]
    assert isinstance(curve, Curve) and len(curve.points) == 3
    assert curve.handles[0] == CORNER == curve.handles[2]
    assert _near(curve.handles[1], (-15.0, 0.0, 15.0, 0.0)) and _near(curve.points[1], (60.0, 60.0))
    assert window.undo() and window.current_page.items == ()


def test_a_shaky_click_is_still_a_corner(qapp) -> None:
    window = _window()
    _key(window, Qt.Key.Key_P)
    start = (20.0, 20.0)
    small = 2.0 / window.canvas_view.px_per_mm
    _press(window, start, ALT)
    _move(window, (start[0] + small, start[1]), ALT)
    _release(window, start, ALT)
    assert window.canvas_view.overlay_layer.curve_draft_handles == (CORNER,)


def test_shift_keeps_every_45_degrees_for_points_and_handles(qapp) -> None:
    window = _window()
    overlay = window.canvas_view.overlay_layer
    _key(window, Qt.Key.Key_P)
    _click(window, (20.0, 20.0), ALT)
    _press(window, (60.0, 24.0), SHIFT)
    assert overlay.curve_draft_points[1][1] == pytest.approx(overlay.curve_draft_points[0][1])
    _move(window, (80.0, 42.0), SHIFT)
    handle = overlay.curve_draft_handles[1]
    assert handle[2] == pytest.approx(handle[3]) and handle[2] > 10.0
    _release(window, (80.0, 42.0), SHIFT)


def test_backspace_takes_the_last_point_and_its_handles_even_while_pulling(qapp) -> None:
    window = _window()
    overlay = window.canvas_view.overlay_layer
    _key(window, Qt.Key.Key_P)
    _click(window, (20.0, 20.0), ALT)
    _press(window, (60.0, 60.0), ALT)
    _move(window, (75.0, 60.0), ALT)
    _key(window, Qt.Key.Key_Backspace)
    assert len(overlay.curve_draft_points) == 1 == len(overlay.curve_draft_handles)
    _move(window, (90.0, 60.0), ALT)  # 押したままでも、前の点は曲がらない
    assert overlay.curve_draft_handles == (CORNER,)


def test_closing_keeps_the_handles(qapp) -> None:
    window = _window()
    _key(window, Qt.Key.Key_P)
    _click(window, (40.0, 20.0), ALT)
    _drag(window, (80.0, 60.0), (80.0, 75.0))
    _click(window, (20.0, 60.0), ALT)
    _click(window, (40.0, 20.0), ALT)
    curve = window.current_page.items[0]
    assert curve.closed and len(curve.points) == len(curve.handles) == 3
    assert _near(curve.handles[1], (0.0, -15.0, 0.0, 15.0))
    assert window.canvas_view.active_tool_name == "select"


# --- 点を直す --------------------------------------------------------------------------------------


@pytest.mark.parametrize(("kind", "count"), [("rect", 4), ("ellipse", 4), ("polygon", 6)])
def test_direct_tool_shows_the_points_of_a_shape_and_choosing_one_changes_nothing(qapp, kind: str, count: int) -> None:
    window = _window(Box("b", "形", kind, 40.0, 30.0, 60.0, 40.0))
    overlay = _direct(window, "b")
    assert len(overlay.curve_point_positions) == count
    assert overlay.handle_positions == {} and overlay.corner_handle_positions == ()
    before = window.document
    _click(window, overlay.curve_point_positions[1])
    assert overlay.selected_curve_point == 1 and window.document == before and not window.history.can_undo
    window.set_active_tool("select")
    assert overlay.curve_point_positions == () and overlay.handle_positions


def test_no_points_for_locked_items_or_several(qapp) -> None:
    window = _window(Box("a", "鍵", "rect", 10.0, 10.0, 30.0, 20.0, locked=True), RECT, PATH)
    assert _direct(window, "a").curve_point_positions == ()
    window.canvas_view.set_selected_ids(("b", "c"))
    assert window.canvas_view.overlay_layer.curve_point_positions == ()


def test_moving_a_point_frees_the_shape_and_keeps_the_look(qapp) -> None:
    window = _window(RECT)
    overlay = _direct(window, "b")
    _drag(window, (100.0, 70.0), (120.0, 85.0))
    curve = _item(window, "b")
    assert isinstance(curve, Curve) and curve.closed
    assert (curve.fill, curve.stroke, curve.opacity, curve.name) == (RECT.fill, RECT.stroke, RECT.opacity, RECT.name)
    assert _near(curve.points[2], (120.0, 85.0)) and curve.points[0] == (40.0, 30.0)
    assert overlay.selected_curve_point == 2 and window.selected_ids == ("b",)
    assert window.toast_label.text() == "自由な形に変わりました"
    assert window.undo() and _item(window, "b") == RECT


def test_text_and_arrows_survive_when_a_shape_becomes_free(qapp) -> None:
    words = RichText(((Run("上の行"),), (Run("下"),)), "Arial", 10.0, "#111111")
    box = Box("b", "箱", "rect", 40.0, 30.0, 60.0, 40.0, text=words, group="g")
    arrow = Arrow("a", "矢印", 0.0, 0.0, 150.0, 50.0, from_id="b")
    window = _window(box, arrow, Box("z", "丸", "ellipse", 140.0, 70.0, 20.0, 20.0, group="g"))
    before = window.document
    place = layout_for_item(box).rect()
    _direct(window, "b")
    _drag(window, (40.0, 30.0), (30.0, 20.0))
    text = next(i for i in window.current_page.items if isinstance(i, Text))
    assert plain_text(text.text) == plain_text(words) and text.group == "g" and text.text.align == "center"
    now = layout_for_item(text).rect()
    assert _near((now.x(), now.y(), now.width(), now.height()), (place.x(), place.y(), place.width(), place.height()), 1e-6)
    freed = _item(window, "a")
    assert freed.from_id is None and (freed.x1, freed.y1) != (0.0, 0.0)
    assert window.toast_label.text() == "自由な形に変わりました。中の文字は、別の文字にしました"
    assert window.undo() and window.document == before


def test_handles_show_for_the_chosen_point_and_stay_in_line(qapp) -> None:
    window = _window(PATH)
    overlay = _direct(window, "c")
    assert overlay.curve_handle_positions == {}
    _click(window, (80.0, 50.0))
    assert set(overlay.curve_handle_positions) == {(1, "in"), (1, "out")}
    _drag(window, (95.0, 50.0), (80.0, 70.0), NO)
    handle = _item(window, "c").handles[1]
    assert _near(handle, (0.0, -15.0, 0.0, 20.0))  # 反対側は一直線を保ち、長さは変わらない
    assert overlay.selected_curve_point == 1
    assert window.undo() and _item(window, "c") == PATH


def test_alt_moves_one_handle_only(qapp) -> None:
    window = _window(PATH)
    _direct(window, "c")
    _click(window, (80.0, 50.0))
    _drag(window, (95.0, 50.0), (80.0, 70.0), ALT)
    assert _near(_item(window, "c").handles[1], (-15.0, 0.0, 0.0, 20.0))


def test_neighbours_show_the_handle_facing_the_chosen_point(qapp) -> None:
    window = _window(PATH)
    overlay = _direct(window, "c")
    _click(window, (30.0, 50.0))
    assert set(overlay.curve_handle_positions) == {(1, "in")}
    _drag(window, (65.0, 50.0), (70.0, 60.0), ALT)
    assert overlay.selected_curve_point == 0
    assert _near(_item(window, "c").handles[1], (-10.0, 10.0, 15.0, 0.0))


def test_alt_click_switches_between_corner_and_smooth(qapp) -> None:
    window = _window(PATH)
    _direct(window, "c")
    _click(window, (80.0, 50.0), ALT)
    assert _item(window, "c").handles[1] == CORNER
    _click(window, (80.0, 50.0), ALT)
    handle = _item(window, "c").handles[1]
    assert handle == pytest.approx((-50.0 / 3, 0.0, 50.0 / 3, 0.0))
    assert window.undo() and window.undo() and _item(window, "c") == PATH


def test_double_click_on_the_edge_adds_a_point_without_changing_the_form(qapp) -> None:
    window = _window(Box("b", "丸", "ellipse", 40.0, 30.0, 60.0, 40.0))
    overlay = _direct(window, "b")
    at = (70.0 + 30.0 * math.cos(math.pi / 4), 50.0 + 20.0 * math.sin(math.pi / 4))
    _double(window, at)
    curve = _item(window, "b")
    assert isinstance(curve, Curve) and len(curve.points) == 5 and overlay.selected_curve_point == 2
    old = curve_bounds(as_path(Box("b", "丸", "ellipse", 40.0, 30.0, 60.0, 40.0)).points, True,
                       as_path(Box("b", "丸", "ellipse", 40.0, 30.0, 60.0, 40.0)).handles)
    new = curve_bounds(curve.points, True, curve.handles)
    assert _near((new.x, new.y, new.w, new.h), (old.x, old.y, old.w, old.h), 1e-6)


def test_delete_removes_points_but_leaves_a_triangle(qapp) -> None:
    window = _window(RECT)
    overlay = _direct(window, "b")
    _click(window, (40.0, 30.0))
    _key(window, Qt.Key.Key_Delete)
    assert len(_item(window, "b").points) == 3 and overlay.selected_curve_point is None
    _click(window, _item(window, "b").points[0])
    before = window.document
    _key(window, Qt.Key.Key_Delete)
    assert window.document == before


def test_escape_while_pulling_restores_the_shape(qapp) -> None:
    window = _window(RECT)
    overlay = _direct(window, "b")
    _press(window, (100.0, 70.0), ALT)
    _move(window, (130.0, 90.0), ALT)
    _key(window, Qt.Key.Key_Escape)
    _release(window, (130.0, 90.0), ALT)
    assert _item(window, "b") == RECT and not window.history.can_undo
    assert len(overlay.curve_point_positions) == 4 and overlay.curve_point_positions[2] == (100.0, 70.0)


def test_an_old_curve_keeps_its_form_when_a_point_is_added(qapp) -> None:
    old = Curve("c", "線", ((30.0, 30.0), (80.0, 70.0), (130.0, 30.0)))
    window = _window(old)
    _direct(window, "c")
    path = as_path(old)
    before = curve_bounds(old.points, False)
    _click(window, (80.0, 70.0))
    assert _item(window, "c") == old  # 選んだだけでは変わらない
    _drag(window, (30.0, 30.0), (30.0, 40.0))
    changed = _item(window, "c")
    assert changed.handles == path.handles and changed.points[1:] == old.points[1:]
    now = curve_bounds(changed.points, False, changed.handles)
    assert now.y + now.h == pytest.approx(before.y + before.h, abs=0.5)
