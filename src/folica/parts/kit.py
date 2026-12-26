"""部品の絵を描く道具。長さは mm、y は下向き。"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import replace

from folica.model.document import Arrow, Box, Curve, Item, Page, RichText, Run, Stroke
from folica.model.geometry import PT_TO_MM, arrow_endpoints, curve_bounds, union_rects
from folica.model.geometry import Rect as Area
from folica.model.scale import scaled

Point = tuple[float, float]

INK = "#3B4650"
GLASS = "#5B6B78"
LIQUID = "#BCDDF0"
METAL = "#C9D0D6"
DARK_METAL = "#8C979F"
LINE_PT = 0.8
_MARGIN_MM = 0.5


def corner(x: float, y: float) -> tuple[Point, Point]:
    """曲線は点をなめらかにつなぐ。同じ点を2つ重ねると、そこが角になる。"""
    return (x, y), (x, y)


def corners(*points: Point) -> list[Point]:
    return [p for x, y in points for p in corner(x, y)]


def arc(cx: float, cy: float, rx: float, start: float, end: float, ry: float | None = None) -> list[Point]:
    """角度は度。0 が右、90 が下。両端は角にする。"""
    count = max(2, math.ceil(abs(end - start) / 15))
    tall = rx if ry is None else ry
    found = [
        (cx + rx * math.cos(math.radians(a)), cy + tall * math.sin(math.radians(a)))
        for a in (start + (end - start) * i / count for i in range(count + 1))
    ]
    return [found[0], *found, found[-1]]


class Drawing:
    def __init__(self, part_id: str, name: str) -> None:
        self._id, self._name = part_id, name
        self._items: list[Item] = []

    def _next(self) -> str:
        return f"{self._id}-{len(self._items)}"

    def path(
        self, points: Sequence[Point], *, fill: str | None = None, color: str = GLASS, pt: float = LINE_PT,
        closed: bool = False, name: str = "線", dash: str = "solid",
    ) -> None:
        self._items.append(Curve(self._next(), name, tuple(points), closed, fill, Stroke(color, pt, dash)))  # type: ignore[arg-type]

    def shape(self, points: Sequence[Point], fill: str, *, color: str | None = None, pt: float = LINE_PT, name: str = "面") -> None:
        """塗った面。color を決めないと、ふちは塗りと同じ色の細い線になる。"""
        self.path(points, fill=fill, color=color or fill, pt=pt if color else 0.1, closed=True, name=name)

    def line(self, x1: float, y1: float, x2: float, y2: float, *, color: str = GLASS, pt: float = LINE_PT, head: bool = False,
             both: bool = False, name: str = "線") -> None:
        self._items.append(Arrow(self._next(), name, x1, y1, x2, y2, stroke=Stroke(color, pt), head_start=both, head_end=head or both))

    def rect(self, x: float, y: float, w: float, h: float, *, fill: str | None = None, color: str | None = GLASS, pt: float = LINE_PT,
             radius: float = 0.0, name: str = "四角") -> None:
        self._box("rect", x, y, w, h, fill, color, pt, radius, name)

    def oval(self, cx: float, cy: float, rx: float, ry: float | None = None, *, fill: str | None = None, color: str | None = GLASS,
             pt: float = LINE_PT, label: str = "", raised: str = "", label_pt: float = 8.0, label_color: str = "#FFFFFF",
             name: str = "丸") -> None:
        tall = rx if ry is None else ry
        text = _text(label, raised, label_pt, label_color) if label else None
        self._box("ellipse", cx - rx, cy - tall, rx * 2, tall * 2, fill, color, pt, 0.0, name, text)

    def label(self, cx: float, cy: float, text: str, *, pt: float = 7.0, color: str = INK, raised: str = "") -> None:
        """真ん中が (cx, cy) の文字。"""
        high = pt * PT_TO_MM * 1.25
        wide = max(high, (len(text) + len(raised) * 0.6) * pt * PT_TO_MM * 0.95)
        self._box("rect", cx - wide / 2, cy - high / 2, wide, high, None, None, 0.0, 0.0, "文字", _text(text, raised, pt, color))

    def _box(self, kind: str, x: float, y: float, w: float, h: float, fill: str | None, color: str | None, pt: float, radius: float,
             name: str, text: RichText | None = None) -> None:
        stroke = Stroke(color, pt) if color else None
        self._items.append(Box(self._next(), name, kind, x, y, w, h, radius, fill, stroke, text))  # type: ignore[arg-type]

    def finish(self) -> Page:
        """左上へ寄せて、1つのまとまりにする。"""
        area = drawn_area(self._items)
        moved: Iterable[Item] = (scaled(i, 1.0, (area.x, area.y), (_MARGIN_MM, _MARGIN_MM)) for i in self._items)
        items = tuple(grouped(moved, f"{self._id}-group"))
        return Page(self._id, self._name, area.w + _MARGIN_MM * 2, area.h + _MARGIN_MM * 2, "paper", items)


def grouped(items: Iterable[Item], group: str) -> list[Item]:
    found = list(items)
    return [replace(i, group=group if len(found) > 1 else None) for i in found]


def drawn_area(items: Sequence[Item]) -> Area:
    areas = []
    for item in items:
        if isinstance(item, Curve):
            areas.append(curve_bounds(item.points, item.closed, item.handles))
        elif isinstance(item, Arrow):
            (x1, y1), (x2, y2) = arrow_endpoints(item, {})
            areas.append(Area(min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1)))
        elif isinstance(item, Box):
            areas.append(Area(item.x, item.y, item.w, item.h))
    return union_rects(areas)


def _text(label: str, raised: str, pt: float, color: str) -> RichText:
    runs = (Run(label),) + ((Run(raised, script="super"),) if raised else ())
    return RichText((runs,), "Arial", pt, color, "center")
