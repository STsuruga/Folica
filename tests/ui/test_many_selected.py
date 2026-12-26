"""いくつも選んでいるときの印。"""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication, QGraphicsPathItem

from folica.model.document import Arrow, Box, Curve, Document, Page
from folica.ui.canvas.many_selected import points_on
from folica.ui.canvas.marks import SELECTION_COLOR, SQUARE_PX, CrispPathItem, CrispRectItem
from folica.ui.main_window import MainWindow

RECT = Box("r", "四角", kind="rect", x=10.0, y=10.0, w=20.0, h=10.0)
ROUND = Box("e", "丸", kind="ellipse", x=50.0, y=10.0, w=20.0, h=10.0)
LINE = Arrow("a", "線", x1=10.0, y1=40.0, x2=60.0, y2=70.0)
IN_GROUP = (Box("g1", "g1", kind="rect", x=100.0, y=10.0, w=20.0, h=10.0, group="g"),
            Box("g2", "g2", kind="ellipse", x=130.0, y=30.0, w=20.0, h=10.0, group="g"))


@pytest.fixture
def window(qapp):
    win = MainWindow()
    win.resize(1280, 720)
    win.show()
    win._replace_document(Document((Page("p", "図", 180.0, 100.0, items=(RECT, ROUND, LINE, *IN_GROUP)),)), None)
    QApplication.processEvents()
    yield win
    win.close()


def _marks(window, *ids):
    """(形をなぞる線の範囲、四角い印の真ん中、青い枠の範囲)。"""
    window.canvas_view.set_selected_ids(ids)
    items = window.canvas_view.scene().items()
    squares = [i for i in items if isinstance(i, CrispPathItem)]
    traced = [i for i in items if type(i) is QGraphicsPathItem and i.pen().color().name().upper() == SELECTION_COLOR]
    frames = [i.rect() for i in items if isinstance(i, CrispRectItem) and i.pen().color().name().upper() == SELECTION_COLOR]
    at = set()
    for item in squares:
        at |= {(round(r.center().x(), 3), round(r.center().y(), 3)) for r in (p.boundingRect() for p in item.path().toSubpathPolygons())}
    return traced, at, {(f.x(), f.y(), f.width(), f.height()) for f in frames if f.width() > 3}


def test_each_selected_thing_shows_its_own_shape_and_points(window) -> None:
    traced, at, frames = _marks(window, "r", "e", "a")
    box = traced[0].path().boundingRect()
    assert (box.left(), box.right(), box.bottom()) == pytest.approx((10.0, 70.0, 70.0)), "丸と線は、形をなぞる"
    assert at == {(10, 10), (30, 10), (30, 20), (10, 20), (60, 10), (70, 15), (60, 20), (50, 15), (10, 40), (60, 70)}
    assert frames == {(10.0, 10.0, 20.0, 10.0)}, "線や丸のまわりに、関係のない四角を出さない"


def test_a_group_counts_as_one(window) -> None:
    _traced, at, frames = _marks(window, "r", "g1", "g2")
    assert (100.0, 10.0, 50.0, 30.0) in frames and {(100, 10), (150, 10), (150, 40), (100, 40)} <= at and len(at) == 8


@pytest.mark.parametrize("ids", [("r",), ("e",), ("a",), ("g1", "g2")])
def test_one_thing_or_one_group_looks_as_before(window, ids) -> None:
    traced, at, _frames = _marks(window, *ids)
    assert not at and not traced


def test_squares_keep_their_size_on_screen(window) -> None:
    view = window.canvas_view
    for _ in range(2):
        _marks(window, "r", "e")
        square = next(i for i in view.scene().items() if isinstance(i, CrispPathItem)).path().toSubpathPolygons()[0].boundingRect()
        assert square.width() * view.px_per_mm == pytest.approx(SQUARE_PX, abs=0.01)
        view.scale(2.0, 2.0)
        view.overlay_layer.refresh_scale(view.px_per_mm)


def test_rounded_boxes_and_long_curves_have_a_few_points() -> None:
    assert len(points_on(Box("b", "b", kind="rect", x=0.0, y=0.0, w=20.0, h=10.0, radius=2.0), {})) == 4
    assert 2 <= len(points_on(Curve("c", "c", tuple((float(i), float(i % 7)) for i in range(300))), {})) <= 24
