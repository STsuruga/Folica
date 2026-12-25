"""Folica の文字・四角・丸・矢印・曲線を、PowerPoint の図形の XML にする。長さは pt(ページの左上から)。"""

import math
from collections.abc import Mapping
from dataclasses import dataclass

from folica.model.document import Arrow, Box, Curve, Id, Item, Stroke, Text
from folica.model.geometry import PT_TO_MM, arrow_endpoints
from folica.powerpoint import parts
from folica.powerpoint.fonts import FontBook
from folica.powerpoint.geometry import bounds, polygon
from folica.powerpoint.parts import LineStyle, NoticeLog, Paint, PathPart, SubPath
from folica.powerpoint.rich_text import TextBlock, set_text
from folica.powerpoint.shapes import ShapeWriter
from folica.powerpoint.xml_parts import emu, named, outline, point, size, solid

PT = 1 / PT_TO_MM  # 1 mm の長さ(pt)
_DASH = {"solid": (), "dash": (3.0, 2.0), "dot": (1.0, 1.5)}  # 線の太さの何倍か(ui/canvas/items.py と同じ値)
_HEAD_SIZES = {"sm": 2, "med": 3, "lg": 5}  # PowerPoint の矢じりは、線の太さの何倍か(測った値)
_HEAD_BASE = 2.0  # これより細い線の矢じりは、この太さとして大きさが決まる(測った値)


@dataclass(frozen=True)
class Shape:
    """図形1つ。frame は位置と大きさ、ink は線の太さも入れた、見える範囲。"""

    xml: str
    frame: parts.Box
    ink: parts.Box


def _grown(box: parts.Box, by: float) -> parts.Box:
    return box[0] - by, box[1] - by, box[2] + by, box[3] + by


def _frame(box: parts.Box, flips: str = "") -> str:
    return f"<a:xfrm{flips}>{point('a:off', *box[:2])}{size('a:ext', box[2] - box[0], box[3] - box[1])}</a:xfrm>"


def _line(stroke: Stroke | None) -> LineStyle | None:
    if stroke is None:
        return None
    dash = tuple(v * stroke.width_pt for v in _DASH[stroke.dash])
    return LineStyle(Paint(stroke.color), stroke.width_pt, "round", "round", dash=dash)


def text_shape(item: Text, shape_id: int, width: float | None, book: FontBook, log: NoticeLog) -> Shape:
    """width は、画面で測った幅。無ければ、書体から計算する。"""
    block = set_text(item.text, book, log)
    x, y = item.x * PT, item.y * PT - block.lower
    box = (x, y, x + max(width or block.width, PT), y + block.height)
    body = '<a:bodyPr wrap="none" lIns="0" tIns="0" rIns="0" bIns="0" anchor="t"><a:noAutofit/></a:bodyPr>'
    xml = (
        f'<p:sp><p:nvSpPr>{named(shape_id, item.name or "文字")}<p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr><p:spPr>{_frame(box)}'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/><a:ln><a:noFill/></a:ln></p:spPr>'
        f"<p:txBody>{body}<a:lstStyle/>{block.paragraphs}</p:txBody></p:sp>"
    )
    return Shape(xml, box, box)


def box_shape(item: Box, shape_id: int, book: FontBook, log: NoticeLog) -> Shape:
    box = (item.x * PT, item.y * PT, (item.x + item.w) * PT, (item.y + item.h) * PT)
    geometry = '<a:prstGeom prst="ellipse"><a:avLst/></a:prstGeom>'
    if item.kind == "rect":
        short = min(item.w, item.h)
        turn = round(min(item.radius, short / 2) / short * 100000)
        guide = f'<a:gd name="adj" fmla="val {turn}"/>' if turn else ""
        geometry = f'<a:prstGeom prst="{"roundRect" if turn else "rect"}"><a:avLst>{guide}</a:avLst></a:prstGeom>'
    fill = solid(Paint(item.fill)) if item.fill else "<a:noFill/>"
    xml = (
        f'<p:sp><p:nvSpPr>{named(shape_id, item.name or "四角")}<p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr>{_frame(box)}'
        f"{geometry}{fill}{outline(_line(item.stroke))}</p:spPr>{_inside(item, book, log)}</p:sp>"
    )
    return Shape(xml, box, _grown(box, item.stroke.width_pt / 2 if item.stroke else 0.0))


def _inside(item: Box, book: FontBook, log: NoticeLog) -> str:
    if item.text is None:
        return ""
    block: TextBlock = set_text(item.text, book, log, align="center")
    # 上下の真ん中にそろえたときの、画面とのずれを、上か下の余白で直す
    down = (block.screen_height - block.height) / 2 + block.lower
    top, bottom = (0.0, 2 * down) if down > 0 else (-2 * down, 0.0)
    return (
        f'<p:txBody><a:bodyPr wrap="none" lIns="0" tIns="{emu(top)}" rIns="0" bIns="{emu(bottom)}" anchor="ctr"><a:noAutofit/></a:bodyPr>'
        f"<a:lstStyle/>{block.paragraphs}</p:txBody>"
    )


def curve_shape(item: Curve, shape_id: int, book: FontBook) -> Shape:
    path = SubPath(tuple(v * PT for v in item.points[0]), curve_segments(item), item.closed)
    fill = Paint(item.fill) if item.closed and item.fill else None
    writer = ShapeWriter(0.0, 0.0, shape_id - 1, book)
    writer.path(PathPart(item.name or "曲線", (path,), fill, _line(item.stroke)))
    box = bounds(polygon(path))
    return Shape(writer.shapes[0], box, _grown(box, item.stroke.width_pt / 2))


def curve_segments(item: Curve) -> tuple[tuple[parts.Point, ...], ...]:
    """画面と同じ曲線。同じ式が ui/canvas/items.py にもある。T9 で model/geometry.py に移ったら、それを使う。"""
    points = [(x * PT, y * PT) for x, y in item.points]
    count = len(points)

    def at(i: int) -> parts.Point:
        return points[i % count] if item.closed else points[max(0, min(count - 1, i))]

    def segment(i: int) -> tuple[parts.Point, ...]:
        p0, p1, p2, p3 = at(i - 1), at(i), at(i + 1), at(i + 2)
        first = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        second = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        return first, second, p2

    return tuple(segment(i) for i in range(count if item.closed else count - 1))


def arrow_shape(item: Arrow, shape_id: int, items: Mapping[Id, Item], ids: Mapping[Id, int]) -> Shape | None:
    """ids は、一緒に渡す四角と丸の番号。長さの無い矢印は、画面にも出ないので None。"""
    (x1, y1), (x2, y2) = ((x * PT, y * PT) for x, y in arrow_endpoints(item, items))
    length = math.hypot(x2 - x1, y2 - y1)
    if length < 1e-5:
        return None
    box = (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
    flips = (' flipH="1"' if x2 < x1 else "") + (' flipV="1"' if y2 < y1 else "")
    joined = ""
    for tag, target, end in (("a:stCxn", item.from_id, (x1, y1)), ("a:endCxn", item.to_id, (x2, y2))):
        site = _site(items.get(target), end) if target in ids else None
        joined += f'<{tag} id="{ids[target]}" idx="{site}"/>' if site is not None else ""
    head = _head(item, length)
    ends = (f"<a:headEnd {head}/>" if item.head_start else "") + (f"<a:tailEnd {head}/>" if item.head_end else "")
    xml = (
        f'<p:cxnSp><p:nvCxnSpPr>{named(shape_id, item.name or "矢印")}<p:cNvCxnSpPr>{joined}</p:cNvCxnSpPr><p:nvPr/></p:nvCxnSpPr>'
        f'<p:spPr>{_frame(box, flips)}<a:prstGeom prst="straightConnector1"><a:avLst/></a:prstGeom>'
        f"{outline(_line(item.stroke), ends)}</p:spPr></p:cxnSp>"
    )
    return Shape(xml, box, _grown(box, 2.5 * max(item.stroke.width_pt, _HEAD_BASE)))


def _head(item: Arrow, length: float) -> str:
    """画面の矢じり(ui/canvas/items.py)に、いちばん近い大きさ。"""
    room = length * 0.48 if item.head_start and item.head_end else length
    long = min(room, max(1.5 * PT, item.stroke.width_pt * 4.5 + 0.6 * PT))
    unit = max(item.stroke.width_pt, _HEAD_BASE)

    def nearest(wanted: float) -> str:
        return min(_HEAD_SIZES, key=lambda k: abs(_HEAD_SIZES[k] * unit - wanted))

    return f'type="triangle" w="{nearest(long * 0.84)}" len="{nearest(long)}"'


def _site(item: Item | None, end: parts.Point) -> int | None:
    """end にいちばん近い、図形のつなぎ目の番号。

    PowerPoint のつなぎ目は、辺の真ん中など決まった所だけ。貼ったときは矢印の端は動かず、箱を動かしたときに、そのつなぎ目へ移る(試した)。
    """
    if not isinstance(item, Box):
        return None
    cx, cy, rx, ry = (item.x + item.w / 2) * PT, (item.y + item.h / 2) * PT, item.w / 2 * PT, item.h / 2 * PT
    slant = math.sqrt(0.5)
    around = [(0, -1), (-slant, -slant), (-1, 0), (-slant, slant), (0, 1), (slant, slant), (1, 0), (slant, -slant)]
    sites = around if item.kind == "ellipse" else [(0, -1), (-1, 0), (0, 1), (1, 0)]
    gaps = [math.hypot(cx + dx * rx - end[0], cy + dy * ry - end[1]) for dx, dy in sites]
    return gaps.index(min(gaps))
