"""画面での吸い付き: 線の中点どうし、交点、同じ間隔、切り替え。"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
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


def _drag(window, start, end, mods=NONE):
    """引いて、離す前の印を返す。"""
    _send(window, QEvent.Type.MouseButtonPress, start)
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


@pytest.mark.parametrize("key", [CTRL, ALT])
def test_nothing_snaps_while_the_key_is_held(window, key) -> None:
    _open(window, FIXED, MOVING)
    assert _drag(window, (115.0, 65.0), (40.7, 30.6), key) == ()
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
