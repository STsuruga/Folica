"""Folica の文字・四角・丸・多角形・矢印・曲線を、PowerPoint の図形の XML にする。長さは pt(ページの左上から)。"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

from folica.model import geometry
from folica.model.document import Arrow, Box, Curve, Head, Id, Item, Stroke, Text
from folica.model.geometry import PT_TO_MM, arrow_endpoints, heads_for
from folica.model.outline import HeadDrawing, corner_radii, head_drawing, path_length, polygon_points
from folica.powerpoint import parts
from folica.powerpoint.fonts import FontBook
from folica.powerpoint.geometry import bounds, polygon
from folica.powerpoint.parts import LineStyle, NoticeLog, Paint, SubPath
from folica.powerpoint.rich_text import TextBlock, set_text
from folica.powerpoint.xml_parts import emu, named, outline, point, size, solid

PT = 1 / PT_TO_MM  # 1 mm の長さ(pt)
_DASH = {"solid": (), "dash": (3.0, 2.0), "dot": (1.0, 1.5)}  # 線の太さの何倍か(ui/canvas/items.py と同じ値)
_HEAD_SIZES = {"sm": 2, "med": 3, "lg": 5}  # PowerPoint の矢じりは、線の太さの何倍か(測った値)
_HEAD_BASE = 2.0  # これより細い線の矢じりは、この太さとして大きさが決まる(測った値)
_ARC_K = 0.5522847498  # 四分円を3次の曲線で表す係数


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


def _fill(color: str | None, opacity: float) -> str:
    return solid(Paint(color, opacity)) if color and opacity > 0.0 else "<a:noFill/>"


def _line(stroke: Stroke | None) -> LineStyle | None:
    if stroke is None:
        return None
    dash = tuple(v * stroke.width_pt for v in _DASH[stroke.dash])
    return LineStyle(Paint(stroke.color), stroke.width_pt, "round", "round", dash=dash)


def _is_custom_box(item: Box) -> bool:
    return item.kind == "polygon" or (item.kind == "rect" and len(set(corner_radii(item))) > 1)


def _cust_geom(subpath: SubPath, box: parts.Box) -> str:
    x0, y0 = box[:2]

    def at(p: parts.Point) -> str:
        return f'<a:pt x="{emu(p[0] - x0)}" y="{emu(p[1] - y0)}"/>'

    steps = [f"<a:moveTo>{at(subpath.start)}</a:moveTo>"]
    for segment in subpath.segments:
        tag = ("a:lnTo", "a:quadBezTo", "a:cubicBezTo")[len(segment) - 1]
        steps.append(f"<{tag}>{''.join(map(at, segment))}</{tag}>")
    if subpath.closed:
        steps.append("<a:close/>")
    return (
        '<a:custGeom><a:avLst/><a:gdLst/><a:ahLst/><a:cxnLst/><a:rect l="0" t="0" r="r" b="b"/>'
        f'<a:pathLst><a:path w="{emu(box[2] - x0)}" h="{emu(box[3] - y0)}">{"".join(steps)}</a:path></a:pathLst></a:custGeom>'
    )


def _rounded_rect_path(box: parts.Box, corners: tuple[float, float, float, float]) -> SubPath:
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    a, b, c, d = (r * PT for r in corners)
    segs: list[tuple[parts.Point, ...]] = []
    if w - a - b > 1e-9:
        segs.append(((x0 + w - b, y0),))
    if b > 1e-9:
        k = b * _ARC_K
        segs.append(((x0 + w - b + k, y0), (x1, y0 + b - k), (x1, y0 + b)))
    if h - b - c > 1e-9:
        segs.append(((x1, y0 + h - c),))
    if c > 1e-9:
        k = c * _ARC_K
        segs.append(((x1, y0 + h - c + k), (x0 + w - c + k, y1), (x0 + w - c, y1)))
    if w - c - d > 1e-9:
        segs.append(((x0 + d, y1),))
    if d > 1e-9:
        k = d * _ARC_K
        segs.append(((x0 + d - k, y1), (x0, y0 + h - d + k), (x0, y0 + h - d)))
    if a > 1e-9:
        if h - d - a > 1e-9:
            segs.append(((x0, y0 + a),))
        k = a * _ARC_K
        segs.append(((x0, y0 + a - k), (x0 + a - k, y0), (x0 + a, y0)))
    return SubPath((x0 + a, y0), tuple(segs), True)


def _box_geom(item: Box, box: parts.Box) -> str:
    if item.kind == "ellipse":
        return '<a:prstGeom prst="ellipse"><a:avLst/></a:prstGeom>'
    if item.kind == "polygon":
        pts = tuple((x * PT, y * PT) for x, y in polygon_points(item))
        return _cust_geom(SubPath(pts[0], tuple((p,) for p in pts[1:]), True), box)
    corners = corner_radii(item)
    if len(set(corners)) > 1:
        return _cust_geom(_rounded_rect_path(box, corners), box)
    turn = round(corners[0] / min(item.w, item.h) * 100000)
    guide = f'<a:gd name="adj" fmla="val {turn}"/>' if turn else ""
    return f'<a:prstGeom prst="{"roundRect" if turn else "rect"}"><a:avLst>{guide}</a:avLst></a:prstGeom>'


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
    xml = (
        f'<p:sp><p:nvSpPr>{named(shape_id, item.name or "四角")}<p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr>{_frame(box)}'
        f"{_box_geom(item, box)}{_fill(item.fill, item.opacity)}{outline(_line(item.stroke))}</p:spPr>{_inside(item, book, log)}</p:sp>"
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


def _head_width(drawing: HeadDrawing) -> float:
    if drawing.circle:
        return 2.0 * drawing.circle
    ys = [y for _, y in drawing.points]
    return max(ys) - min(ys) if ys else 0.0


def _head_xml(tag: str, head: Head, drawing: HeadDrawing, stroke_pt: float) -> str:
    """画面の矢じりの長さと幅に、いちばん近い sm / med / lg。"""
    unit = max(stroke_pt, _HEAD_BASE)

    def nearest(wanted: float) -> str:
        return min(_HEAD_SIZES, key=lambda k: abs(_HEAD_SIZES[k] * unit - wanted))

    wide, long = nearest(_head_width(drawing) * PT), nearest(drawing.length * PT)
    if head.size == "l" and drawing.length >= head_drawing(head, stroke_pt * PT_TO_MM, math.inf).length:
        wide = long = "lg"  # 細い線では幅だけが中になり、つぶれて見える(短い矢印で縮めたときは、近い大きさのまま)
    return f'<{tag} type="{head.shape}" w="{wide}" len="{long}"/>'


def _line_ends(item: Arrow | Curve, first: HeadDrawing | None, last: HeadDrawing | None) -> str:
    start = _head_xml("a:headEnd", item.start_head, first, item.stroke.width_pt) if first else ""
    end = _head_xml("a:tailEnd", item.end_head, last, item.stroke.width_pt) if last else ""
    return start + end


def _line_pad(stroke: Stroke, has_head: bool) -> float:
    return 2.5 * max(stroke.width_pt, _HEAD_BASE) if has_head else stroke.width_pt / 2


def curve_shape(item: Curve, shape_id: int, book: FontBook) -> Shape:
    raw = geometry.curve_segments(item.points, item.closed, item.handles)
    path = SubPath((item.points[0][0] * PT, item.points[0][1] * PT), curve_segments(item), item.closed)
    box = bounds(polygon(path))
    first, last = heads_for(item, path_length(raw)) if raw else (None, None)
    fill = _fill(item.fill if item.closed else None, item.opacity)
    xml = (
        f'<p:sp><p:nvSpPr>{named(shape_id, item.name or "曲線")}<p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr>{_frame(box)}'
        f"{_cust_geom(path, box)}{fill}{outline(_line(item.stroke), _line_ends(item, first, last))}</p:spPr></p:sp>"
    )
    return Shape(xml, box, _grown(box, _line_pad(item.stroke, bool(first or last)) if item.stroke else 0.0))


def curve_segments(item: Curve) -> tuple[tuple[parts.Point, ...], ...]:
    """画面と同じ曲線を、pt で。"""
    found = geometry.curve_segments(item.points, item.closed, item.handles)
    return tuple(tuple((x * PT, y * PT) for x, y in segment[1:]) for segment in found)


def arrow_shape(item: Arrow, shape_id: int, items: Mapping[Id, Item], ids: Mapping[Id, int]) -> Shape | None:
    """ids は、一緒に渡す四角と丸の番号。長さの無い矢印は、画面にも出ないので None。"""
    p1_mm, p2_mm = arrow_endpoints(item, items)
    (x1, y1), (x2, y2) = (p1_mm[0] * PT, p1_mm[1] * PT), (p2_mm[0] * PT, p2_mm[1] * PT)
    if math.hypot(x2 - x1, y2 - y1) < 1e-5:
        return None
    box = (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
    flips = (' flipH="1"' if x2 < x1 else "") + (' flipV="1"' if y2 < y1 else "")
    joined = ""
    for tag, target, end in (("a:stCxn", item.from_id, (x1, y1)), ("a:endCxn", item.to_id, (x2, y2))):
        site = _site(items.get(target), end) if target in ids else None
        joined += f'<{tag} id="{ids[target]}" idx="{site}"/>' if site is not None else ""
    first, last = heads_for(item, math.hypot(p2_mm[0] - p1_mm[0], p2_mm[1] - p1_mm[1]))
    xml = (
        f'<p:cxnSp><p:nvCxnSpPr>{named(shape_id, item.name or "矢印")}<p:cNvCxnSpPr>{joined}</p:cNvCxnSpPr><p:nvPr/></p:nvCxnSpPr>'
        f'<p:spPr>{_frame(box, flips)}<a:prstGeom prst="straightConnector1"><a:avLst/></a:prstGeom>'
        f"{outline(_line(item.stroke), _line_ends(item, first, last))}</p:spPr></p:cxnSp>"
    )
    return Shape(xml, box, _grown(box, _line_pad(item.stroke, bool(first or last))))


def _site(item: Item | None, end: parts.Point) -> int | None:
    """end にいちばん近い、図形のつなぎ目の番号。

    PowerPoint のつなぎ目は、辺の真ん中など決まった所だけ。貼ったときは矢印の端は動かず、箱を動かしたときに、そのつなぎ目へ移る(試した)。
    """
    if not isinstance(item, Box) or _is_custom_box(item):
        return None
    cx, cy, rx, ry = (item.x + item.w / 2) * PT, (item.y + item.h / 2) * PT, item.w / 2 * PT, item.h / 2 * PT
    slant = math.sqrt(0.5)
    around = [(0, -1), (-slant, -slant), (-1, 0), (-slant, slant), (0, 1), (slant, slant), (1, 0), (slant, -slant)]
    sites = around if item.kind == "ellipse" else [(0, -1), (-1, 0), (0, 1), (1, 0)]
    gaps = [math.hypot(cx + dx * rx - end[0], cy + dy * ry - end[1]) for dx, dy in sites]
    return gaps.index(min(gaps))
