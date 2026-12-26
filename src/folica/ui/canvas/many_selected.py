"""いくつも選んでいるときの印。物の形をなぞり、角や端に小さな四角を付ける。

囲む枠だけだと、図形の縁と重なって消え、線では関係のない四角に見える。
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QBrush, QColor, QPainterPath
from PySide6.QtWidgets import QGraphicsItem, QGraphicsPathItem

from folica.model.document import Arrow, Box, Curve, Id, Item
from folica.model.geometry import Point, Rect
from folica.model.snap_points import marks_of, outline
from folica.ui.canvas.marks import SELECTION_COLOR, SQUARE_PX, CrispPathItem, mark_pen

_MOST_POINTS = 24  # 点の多い曲線で、線が印に埋まらないように


def follows_shape(item: Item) -> bool:
    """囲む枠ではなく、形をなぞるもの。角の四角い図形は、枠がそのまま形になる。"""
    return isinstance(item, (Arrow, Curve)) or (isinstance(item, Box) and (item.kind != "rect" or item.radius > 0))


def corners(rect: Rect) -> tuple[Point, ...]:
    return (rect.left, rect.top), (rect.right, rect.top), (rect.right, rect.bottom), (rect.left, rect.bottom)


def points_on(item: Item, items_by_id: Mapping[Id, Item]) -> tuple[Point, ...]:
    marks = marks_of(item, items_by_id)
    # 丸めた四角には角の点が無いので、辺の中点に付ける
    at = [(m.x, m.y) for m in marks if m.name in ("角", "端", "点")] or [(m.x, m.y) for m in marks if m.name == "中点"]
    step = -(-len(at) // _MOST_POINTS) or 1
    return tuple(at[::step])


def build(
    shapes: Iterable[Item], points: Iterable[Point], items_by_id: Mapping[Id, Item], px_per_mm: float,
    add: Callable[[QGraphicsItem, float], None], z_value: float,
) -> None:
    """数が多くても重くならないように、なぞる線も四角も、1つの絵にまとめる。"""
    lines = QPainterPath()
    for item in shapes:
        last: Point | None = None
        for a, b, c, d in outline(item, items_by_id):
            if a != last:
                lines.moveTo(*a)
            lines.cubicTo(QPointF(*b), QPointF(*c), QPointF(*d))
            last = d
    traced = QGraphicsPathItem(lines)
    traced.setPen(mark_pen(SELECTION_COLOR))
    add(traced, z_value)

    size, squares = SQUARE_PX / px_per_mm, QPainterPath()
    for x, y in points:
        squares.addRect(QRectF(x - size / 2, y - size / 2, size, size))
    marks = CrispPathItem(squares)
    marks.setPen(mark_pen("#FFFFFF"))  # 色の付いた図形の上でも、ふちで見分けられる
    marks.setBrush(QBrush(QColor(SELECTION_COLOR)))
    add(marks, z_value + 2.0)
