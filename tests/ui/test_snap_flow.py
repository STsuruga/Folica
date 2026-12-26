"""画面での吸い付き: 線の中点どうし、交点、同じ間隔、切り替え。"""

from __future__ import annotations

from dataclasses import replace

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QGraphicsEllipseItem

from folica.model.document import Arrow, Box, Curve, Document, Page, Stroke
from folica.model.snap_points import GapMark, PointMark, SnapKinds
from folica.ui.main_window import MainWindow
from folica.ui.settings import keep_snap_kinds, snap_kinds

CTRL, ALT, NONE = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.AltModifier, Qt.KeyboardModifier.NoModifier
FIXED = Arrow("f", "線1", x1=20.0, y1=20.0, x2=60.0, y2=40.0)
MOVING = Arrow("m", "線2", x1=100.0, y1=60.0, x2=130.0, y2=70.0)


@pytest.fixture
def window(qapp):
    keep_snap_kinds(SnapKinds())
    win = MainWindow()
    win.resize(1280, 720)
    win.show()
    QApplication.processEvents()
    yield win
    win.history.mark_saved()
    win.close()


def _open(window, *items) -> None:
    window._replace_document(Document((Page("p", "図", 180.0, 100.0, items=items),)), None)
    QApplication.processEvents()


def _send(window, kind, at, held=Qt.MouseButton.LeftButton, mods=NONE) -> None:
    view = window.canvas_view
    pos: QPoint = view.viewportTransform().map(QPointF(*at)).toPoint()
    button = Qt.MouseButton.NoButton if kind is QEvent.Type.MouseMove else Qt.MouseButton.LeftButton
    event = QMouseEvent(kind, QPointF(pos), QPointF(pos), QPointF(view.viewport().mapToGlobal(pos)), button, held, mods)
    QApplication.sendEvent(view.viewport(), event)


def _drag(window, start, end, mods=NONE, press=NONE):
    """引いて、離す前の印を返す。"""
    _send(window, QEvent.Type.MouseButtonPress, start, mods=press)
    _send(window, QEvent.Type.MouseMove, ((start[0] + end[0]) / 2, (start[1] + end[1]) / 2), mods=mods)
    _send(window, QEvent.Type.MouseMove, end, mods=mods)
    marks = window.canvas_view.overlay_layer.guides
    window.last_labels = window.canvas_view.overlay_layer.dimension_labels
    window.last_rings = [i for i in window.canvas_view.scene().items() if isinstance(i, QGraphicsEllipseItem) and i.zValue() == 1042.0]
    _send(window, QEvent.Type.MouseButtonRelease, end, Qt.MouseButton.NoButton, mods)
    return marks


def _item(window, name):
    return next(i for i in window.current_page.items if i.id == name)


def test_middles_of_two_lines_meet_and_it_is_one_undo(window) -> None:
    _open(window, FIXED, MOVING)
    marks = _drag(window, (115.0, 65.0), (40.7, 30.6))
    assert marks == (PointMark(40.0, 30.0, "中点"),) and len(window.last_rings) == 1
    line = _item(window, "m")
    assert ((line.x1 + line.x2) / 2, (line.y1 + line.y2) / 2) == pytest.approx((40.0, 30.0))
    assert (line.x2 - line.x1, line.y2 - line.y1) == pytest.approx((30.0, 10.0))
    assert not window.canvas_view.overlay_layer.guides, "離したら印は消える"
    assert window.undo() and _item(window, "m") == MOVING


def test_nothing_snaps_while_alt_is_held(window) -> None:
    _open(window, FIXED, MOVING)
    assert _drag(window, (115.0, 65.0), (40.7, 30.6), ALT) == ()
    line = _item(window, "m")
    assert (line.x1 + line.x2) / 2 == pytest.approx(40.7, abs=0.2) and (line.x1 + line.x2) / 2 != pytest.approx(40.0, abs=1e-3)


def test_drawing_starts_and_ends_on_points(window) -> None:
    _open(window, FIXED, MOVING)
    window.set_active_tool("arrow")
    marks = _drag(window, (40.6, 30.5), (115.5, 65.5))
    made = window.current_page.items[-1]
    assert (made.x1, made.y1, made.x2, made.y2) == pytest.approx((40.0, 30.0, 115.0, 65.0)) and marks[0].name == "中点"


def test_an_anchor_point_meets_a_crossing(window) -> None:
    other = Arrow("o", "線3", x1=24.0, y1=40.0, x2=33.0, y2=17.5)
    curve = Curve("v", "曲線", ((100.0, 60.0), (130.0, 70.0), (150.0, 50.0)), stroke=Stroke("#111111", 1.0))
    _open(window, FIXED, other, curve)
    window.set_active_tool("direct")
    window.canvas_view.set_selected_ids(("v",))
    marks = _drag(window, (100.0, 60.0), (30.5, 25.4))
    assert [m.name for m in marks] == ["交点"] and _item(window, "v").points[0] == pytest.approx((30.0, 25.0))


def test_equal_gaps_are_shown_while_moving(window) -> None:
    boxes = (Box(n, n, kind="rect", x=x, y=20.0, w=20.0, h=14.0, fill="#DDDDDD") for n, x in (("a", 5.0), ("b", 35.0), ("m", 110.0)))
    _open(window, *boxes)
    marks = _drag(window, (114.0, 23.0), (69.6, 23.0))
    assert _item(window, "m").x == pytest.approx(65.0)
    assert [(m.start, m.end) for m in marks if isinstance(m, GapMark)] == [(25.0, 35.0), (55.0, pytest.approx(65.0))]
    assert set(window.last_labels) == {"y"}, "間隔の札と、横の位置の札を重ねない"


def test_kinds_are_chosen_in_the_menu_and_remembered(window) -> None:
    window.snap_actions["points"].trigger()
    window.snap_actions["paths"].trigger()
    assert window.canvas_view.snap_kinds == snap_kinds() == SnapKinds(points=False, paths=False)
    _open(window, FIXED, MOVING)
    assert not any(isinstance(m, PointMark) for m in _drag(window, (115.0, 65.0), (40.7, 30.6)))
    other = MainWindow()
    assert other.canvas_view.snap_kinds == snap_kinds() and not other.snap_actions["points"].isChecked()


# --- Ctrl を押しながら、選んだものの角を引く ----------------------------------------------------

BOX = Box("b", "四角", kind="rect", x=100.0, y=50.0, w=30.0, h=20.0, fill="#DDDDDD")


def test_ctrl_moves_the_selected_box_by_the_corner_it_grabbed(window) -> None:
    _open(window, FIXED, BOX)
    window.canvas_view.set_selected_ids(("b",))
    marks = _drag(window, (100.0, 50.0), (40.7, 30.6), CTRL, CTRL)
    assert marks == (PointMark(40.0, 30.0, "中点"),)
    box = _item(window, "b")
    assert (box.x, box.y, box.w, box.h) == pytest.approx((40.0, 30.0, 30.0, 20.0)), "大きさは変わらない"
    assert window.canvas_view.selected_ids == ("b",)
    assert window.undo() and _item(window, "b") == BOX


def test_ctrl_may_be_let_go_while_dragging_and_alt_still_frees(window) -> None:
    _open(window, FIXED, BOX)
    window.canvas_view.set_selected_ids(("b",))
    assert _drag(window, (130.0, 60.0), (40.7, 30.6), NONE, CTRL) == (PointMark(40.0, 30.0, "中点"),)
    box = _item(window, "b")
    assert (box.x + box.w, box.y + 10.0, box.w) == pytest.approx((40.0, 30.0, 30.0))
    window.undo()
    assert _drag(window, (130.0, 60.0), (40.7, 30.6), CTRL | ALT, CTRL) == ()
    assert _item(window, "b").w == 30.0


def test_without_ctrl_the_corner_still_changes_the_size(window) -> None:
    _open(window, FIXED, BOX)
    window.canvas_view.set_selected_ids(("b",))
    _drag(window, (100.0, 50.0), (90.0, 44.0))
    box = _item(window, "b")
    assert box.w == pytest.approx(40.0, abs=0.5) and box.x + box.w == pytest.approx(130.0)


def test_ctrl_moves_a_whole_line_by_its_end(window) -> None:
    _open(window, FIXED, MOVING)
    window.canvas_view.set_selected_ids(("m",))
    marks = _drag(window, (100.0, 60.0), (40.6, 30.5), CTRL, CTRL)
    line = _item(window, "m")
    assert marks[0].name == "中点" and (line.x1, line.y1, line.x2, line.y2) == pytest.approx((40.0, 30.0, 70.0, 40.0))


def test_ctrl_grabs_the_frame_corner_of_an_ellipse_and_of_a_group(window) -> None:
    ellipse = replace(BOX, id="e", kind="ellipse", radius=0.0)
    _open(window, FIXED, ellipse)
    window.canvas_view.set_selected_ids(("e",))
    _drag(window, (100.0, 50.0), (40.7, 30.6), CTRL, CTRL)
    assert (_item(window, "e").x, _item(window, "e").y, _item(window, "e").w) == pytest.approx((40.0, 30.0, 30.0))

    pair = (replace(ellipse, group="g"), replace(BOX, id="r", x=140.0, y=60.0, group="g"))
    _open(window, FIXED, *pair)
    window.canvas_view.set_selected_ids(("e", "r"))
    _drag(window, (100.0, 50.0), (40.7, 30.6), CTRL, CTRL)
    moved = [(i.x, i.y, i.w) for i in window.current_page.items[1:]]
    assert moved == [pytest.approx((40.0, 30.0, 30.0)), pytest.approx((80.0, 40.0, 30.0))]


def test_ctrl_does_not_move_locked_things_and_a_click_changes_nothing(window) -> None:
    _open(window, FIXED, replace(BOX, locked=True))
    window.canvas_view.set_selected_ids(("b",))
    before = window.document
    _drag(window, (100.0, 50.0), (40.7, 30.6), CTRL, CTRL)
    assert window.document == before
    _open(window, FIXED, BOX)
    window.canvas_view.set_selected_ids(("b",))
    before = window.document
    _send(window, QEvent.Type.MouseButtonPress, (100.0, 50.0), mods=CTRL)
    _send(window, QEvent.Type.MouseButtonRelease, (100.0, 50.0), Qt.MouseButton.NoButton, CTRL)
    assert window.document == before and window.canvas_view.selected_ids == ("b",)


def _shape(window):
    return window.canvas_view.viewport().cursor().shape()


def test_the_cursor_and_the_ring_tell_what_ctrl_grabs(window) -> None:
    _open(window, BOX)
    view = window.canvas_view
    view.set_selected_ids(("b",))
    _send(window, QEvent.Type.MouseMove, (100.0, 50.0), Qt.MouseButton.NoButton)
    assert _shape(window) == Qt.CursorShape.SizeFDiagCursor and view.overlay_layer.hover_mark is None
    # マウスを止めたまま押しても、離しても、すぐ替わる
    QTest.keyPress(view, Qt.Key.Key_Control)
    assert _shape(window) == Qt.CursorShape.ArrowCursor and view.overlay_layer.hover_mark == PointMark(100.0, 50.0, "角")
    QTest.keyRelease(view, Qt.Key.Key_Control)
    assert _shape(window) == Qt.CursorShape.SizeFDiagCursor and view.overlay_layer.hover_mark is None

    _send(window, QEvent.Type.MouseButtonPress, (100.0, 50.0), mods=CTRL)
    _send(window, QEvent.Type.MouseMove, (90.0, 45.0), mods=CTRL)
    assert _shape(window) == Qt.CursorShape.ArrowCursor, "引いている間も、つかんだ所が見える"
    _send(window, QEvent.Type.MouseButtonRelease, (90.0, 45.0), Qt.MouseButton.NoButton, CTRL)


def test_near_a_point_the_ring_shows_and_elsewhere_the_cross_stays(window) -> None:
    _open(window, FIXED, BOX)
    overlay = window.canvas_view.overlay_layer
    _send(window, QEvent.Type.MouseMove, (40.3, 30.2), Qt.MouseButton.NoButton)
    assert _shape(window) == Qt.CursorShape.ArrowCursor and overlay.hover_mark == PointMark(40.0, 30.0, "")
    _send(window, QEvent.Type.MouseMove, (107.0, 55.0), Qt.MouseButton.NoButton)
    assert _shape(window) == Qt.CursorShape.SizeAllCursor and overlay.hover_mark is None
    _send(window, QEvent.Type.MouseMove, (40.3, 30.2), Qt.MouseButton.NoButton, ALT)
    assert _shape(window) == Qt.CursorShape.SizeAllCursor and overlay.hover_mark is None
    _send(window, QEvent.Type.MouseMove, (40.3, 30.2), Qt.MouseButton.NoButton)
    QApplication.sendEvent(window.canvas_view, QEvent(QEvent.Type.Leave))
    assert overlay.hover_mark is None


def test_locked_things_show_no_ring(window) -> None:
    _open(window, replace(BOX, locked=True))
    window.canvas_view.set_selected_ids(("b",))
    for mods in (NONE, CTRL):
        _send(window, QEvent.Type.MouseMove, (100.0, 50.0), Qt.MouseButton.NoButton, mods)
        assert window.canvas_view.overlay_layer.hover_mark is None
