"""部品の一覧から、PowerPoint の図形の XML を作る。グラフごとに1つのまとまりになる。"""

import math
from collections.abc import Iterator
from dataclasses import dataclass, field
from xml.sax.saxutils import escape, quoteattr

from folica.powerpoint.fonts import FontBook
from folica.powerpoint.geometry import bounds, polygon, signed_area
from folica.powerpoint.mesh import mesh_to_image
from folica.powerpoint.parts import (
    Box,
    Drawing,
    ImagePart,
    LineStyle,
    Notice,
    NoticeLog,
    Paint,
    PathPart,
    Point,
    Rule,
    SubPath,
    TextPart,
)
from folica.powerpoint.text_layout import Line, Run, is_wide, lay_out

NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
EMU_PER_PT = 12700
MANY_SHAPES = 2000


@dataclass(frozen=True)
class GroupShape:
    """グラフ1つのまとまり(p:grpSp)。images は、xml の中の r:embed の名前と PNG。"""

    xml: str
    images: tuple[tuple[str, bytes], ...]
    notices: tuple[Notice, ...]
    next_id: int


def build_group(
    drawing: Drawing, name: str, left: float = 0.0, top: float = 0.0, first_id: int = 1000, book: FontBook | None = None
) -> GroupShape:
    """left と top は、スライドの左上からの位置(pt)。first_id から順に、部品の番号を付ける。"""
    drawing = mesh_to_image(drawing)
    writer = _Writer(left, top, first_id, book or FontBook.of_this_pc())
    frame = (0.0, 0.0, drawing.width, drawing.height)
    if not any(isinstance(p, PathPart) and _covers(p, frame) for p in drawing.parts):
        writer.frame(frame)
    for part in drawing.parts:
        writer.add(part)
    if len(writer.shapes) > MANY_SHAPES:
        writer.log.add("heavy", f"図形が {len(writer.shapes)} 個あります。PowerPoint の動きが重くなることがあります。")
    place = f"{_point('a:off', left, top)}{_size('a:ext', drawing.width, drawing.height)}"
    inner = f"{_point('a:chOff', left, top)}{_size('a:chExt', drawing.width, drawing.height)}"
    xml = (
        f'<p:grpSp xmlns:p="{NS_P}" xmlns:a="{NS_A}" xmlns:r="{NS_R}"><p:nvGrpSpPr><p:cNvPr id="{first_id}" name={quoteattr(name)}/>'
        f"<p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm>{place}{inner}</a:xfrm></p:grpSpPr>{''.join(writer.shapes)}</p:grpSp>"
    )
    return GroupShape(xml, tuple(writer.images), writer.log.result(drawing.notices), writer.next_id)


def _covers(part: PathPart, frame: Box) -> bool:
    """図の全体を塗る下地か。あれば、まとまりの大きさがいつもグラフの大きさになる。"""
    box = bounds([p for s in part.subpaths for p in s.points()])
    return part.fill is not None and all(abs(a - b) < 0.01 for a, b in zip(box, frame, strict=True))


def _emu(value: float) -> int:
    return round(value * EMU_PER_PT)


def _point(tag: str, x: float, y: float) -> str:
    return f'<{tag} x="{_emu(x)}" y="{_emu(y)}"/>'


def _size(tag: str, w: float, h: float) -> str:
    return f'<{tag} cx="{_emu(w)}" cy="{_emu(h)}"/>'


def _solid(paint: Paint) -> str:
    alpha = f'<a:alpha val="{round(paint.opacity * 100000)}"/>' if paint.opacity < 1 else ""
    return f'<a:solidFill><a:srgbClr val="{paint.color[1:]}">{alpha}</a:srgbClr></a:solidFill>'


def _outline(stroke: LineStyle | None) -> str:
    if stroke is None:
        return "<a:ln><a:noFill/></a:ln>"
    dash = ""
    if stroke.dash:
        pairs = zip(stroke.dash[::2], stroke.dash[1::2], strict=True)
        each = (f'<a:ds d="{round(a / stroke.width * 100000)}" sp="{round(b / stroke.width * 100000)}"/>' for a, b in pairs)
        dash = f"<a:custDash>{''.join(each)}</a:custDash>"
    cap = {"butt": "flat", "round": "rnd", "square": "sq"}[stroke.cap]
    miter = f'<a:miter lim="{round(min(stroke.miter_limit, 1000) * 100000)}"/>'
    join = {"round": "<a:round/>", "bevel": "<a:bevel/>", "miter": miter}[stroke.join]
    return f'<a:ln w="{_emu(stroke.width)}" cap="{cap}">{_solid(stroke.paint)}{dash}{join}</a:ln>'


def _separate(part: PathPart) -> bool:
    """重なった塗りを分けて書くか。

    PowerPoint は、1つの図形の中で重なった塗りを必ず穴にする。SVG では、同じ向きに回る形が重なっても穴にならない。
    """
    if not part.fill or part.even_odd or len(part.subpaths) < 2:
        return False
    areas = [signed_area(polygon(s)) for s in part.subpaths]
    if any(a > 0 for a in areas) and any(a < 0 for a in areas):
        return False
    boxes = [bounds(s.points()) for s in part.subpaths]
    return any(
        a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3] for i, a in enumerate(boxes) for b in boxes[i + 1 :]
    )


@dataclass
class _Writer:
    left: float
    top: float
    next_id: int
    book: FontBook
    shapes: list[str] = field(default_factory=list)
    images: list[tuple[str, bytes]] = field(default_factory=list)
    log: NoticeLog = field(default_factory=NoticeLog)

    def _new_id(self, name: str) -> str:
        self.next_id += 1
        return f'<p:cNvPr id="{self.next_id}" name={quoteattr(name or "図形")}/>'

    def add(self, part: PathPart | TextPart | ImagePart) -> None:
        if isinstance(part, PathPart):
            self.path(part)
        elif isinstance(part, ImagePart):
            self.image(part)
        else:
            self.text(part)

    def frame(self, box: Box) -> None:
        """見えない四角。まとまりの大きさを、グラフの大きさに保つ。"""
        self.shapes.append(
            f'<p:sp><p:nvSpPr>{self._new_id("枠")}<p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr>{self._place(box)}'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/><a:ln><a:noFill/></a:ln></p:spPr></p:sp>'
        )

    def _place(self, box: Box, angle: float = 0.0) -> str:
        turn = round(angle % 360 * 60000) % 21600000
        rot = f' rot="{turn}"' if turn else ""
        return (
            f"<a:xfrm{rot}>{_point('a:off', box[0] + self.left, box[1] + self.top)}"
            f"{_size('a:ext', box[2] - box[0], box[3] - box[1])}</a:xfrm>"
        )

    def path(self, part: PathPart) -> None:
        # 位置は曲線の外形で測る。制御点は外形の外に出ることがあり、そのまま使うとまとまりが広がる
        box = bounds([p for s in part.subpaths for p in polygon(s)])
        x0, y0 = box[:2]

        def at(p: Point) -> str:
            return f'<a:pt x="{_emu(p[0] - x0)}" y="{_emu(p[1] - y0)}"/>'

        def steps(subpath: SubPath) -> Iterator[str]:
            yield f"<a:moveTo>{at(subpath.start)}</a:moveTo>"
            for segment in subpath.segments:
                tag = ("a:lnTo", "a:quadBezTo", "a:cubicBezTo")[len(segment) - 1]
                yield f"<{tag}>{''.join(map(at, segment))}</{tag}>"
            if subpath.closed:
                yield "<a:close/>"

        written = ["".join(steps(s)) for s in part.subpaths]
        if not _separate(part):
            written = ["".join(written)]
        head = f'<a:path w="{_emu(box[2] - x0)}" h="{_emu(box[3] - y0)}">'
        self.shapes.append(
            f"<p:sp><p:nvSpPr>{self._new_id(part.name)}<p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr>{self._place(box)}"
            '<a:custGeom><a:avLst/><a:gdLst/><a:ahLst/><a:cxnLst/><a:rect l="0" t="0" r="r" b="b"/>'
            f"<a:pathLst>{''.join(f'{head}{w}</a:path>' for w in written)}</a:pathLst></a:custGeom>"
            f"{_solid(part.fill) if part.fill else '<a:noFill/>'}{_outline(part.stroke)}</p:spPr></p:sp>"
        )

    def image(self, part: ImagePart) -> None:
        key = f"rIdFolica{len(self.images) + 1}"
        self.images.append((key, part.png))
        fade = f'<a:alphaModFix amt="{round(part.opacity * 100000)}"/>' if part.opacity < 1 else ""
        self.shapes.append(
            f'<p:pic><p:nvPicPr>{self._new_id(part.name)}<p:cNvPicPr/><p:nvPr/></p:nvPicPr><p:blipFill><a:blip r:embed="{key}">{fade}'
            f"</a:blip><a:stretch><a:fillRect/></a:stretch></p:blipFill><p:spPr>{self._place(part.box)}"
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>'
        )

    def text(self, part: TextPart) -> None:
        lines, rules = lay_out(part, self.book, self.log)
        cos, sin = math.cos(math.radians(part.angle)), math.sin(math.radians(part.angle))

        def place(x: float, rise: float) -> Point:
            return part.origin[0] + cos * x + sin * rise, part.origin[1] + sin * x - cos * rise

        for line in lines:
            x, y = place(line.left + line.width / 2, line.rise + line.ascent - line.height / 2)
            half_w, half_h = line.width / 2, line.height / 2
            self._text_box(part, line, (x - half_w, y - half_h, x + half_w, y + half_h))
        for rule in rules:
            self.path(_rule_path(part.name, rule, place))

    def _text_box(self, part: TextPart, line: Line, box: Box) -> None:
        align = {"start": "l", "middle": "ctr", "end": "r"}[part.anchor]
        self.shapes.append(
            f'<p:sp><p:nvSpPr>{self._new_id(part.name)}<p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr><p:spPr>{self._place(box, part.angle)}'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr><p:txBody>'
            '<a:bodyPr wrap="none" lIns="0" tIns="0" rIns="0" bIns="0" anchor="t"><a:noAutofit/></a:bodyPr><a:lstStyle/>'
            f'<a:p><a:pPr algn="{align}"/>{"".join(map(_run_xml, line.runs))}</a:p></p:txBody></p:sp>'
        )


def _rule_path(name: str, rule: Rule, place) -> PathPart:
    corners = [place(x, y) for x, y in ((rule.left, rule.top), (rule.right, rule.top), (rule.right, rule.bottom), (rule.left, rule.bottom))]
    return PathPart(name, (SubPath(corners[0], tuple((c,) for c in corners[1:]), True),), rule.paint, None)


def _run_xml(run: Run) -> str:
    marks = f' lang="{"ja-JP" if is_wide(run.text) else "en-US"}" sz="{max(100, round(run.size * 100))}"'
    marks += ' b="1"' if run.bold else ""
    marks += ' i="1"' if run.italic else ""
    marks += f' baseline="{round(run.raised * 100000)}"' if run.raised else ""
    marks += f' spc="{round(run.spacing * 100)}"' if run.spacing else ""
    face = quoteattr(run.font)
    return (
        f"<a:r><a:rPr{marks}>{_solid(run.paint)}<a:latin typeface={face}/><a:ea typeface={face}/><a:cs typeface={face}/></a:rPr>"
        f"<a:t>{escape(run.text)}</a:t></a:r>"
    )
