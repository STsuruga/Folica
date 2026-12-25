"""切り抜き。PowerPoint の図形には切り抜きが無いので、形そのものを切る。

線と塗りは切り方が違う。塗りは切り口を縁に沿って閉じるが、線を同じように切ると、縁や枠の中に余分な線が出る。
線は切り口で分け、枠の中の部分だけを別々の線にする。
"""

from dataclasses import dataclass, replace

from folica.powerpoint.geometry import bounds, flatten_segment, polygon
from folica.powerpoint.parts import Box, PathPart, Point, SubPath

EVERYWHERE: Box = (float("-inf"), float("-inf"), float("inf"), float("inf"))
_EDGE = 1e-3  # pt。枠の上にある点を、外と見なさないための幅


@dataclass(frozen=True)
class Shape:
    """四角でない切り抜きの形。"""

    subpaths: tuple[SubPath, ...]
    even_odd: bool = False


@dataclass(frozen=True)
class Clip:
    """四角の枠と、四角でない形の両方の内側を残す。"""

    box: Box = EVERYWHERE
    shapes: tuple[Shape, ...] = ()

    def within(self, box: Box) -> "Clip":
        a, b = self.box, box
        return replace(self, box=(max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))

    def within_shape(self, shape: Shape) -> "Clip":
        inner = self.within(bounds([p for s in shape.subpaths for p in polygon(s)]))
        return replace(inner, shapes=(*self.shapes, shape))

    @property
    def empty(self) -> bool:
        return self.box[0] >= self.box[2] or self.box[1] >= self.box[3]


def as_box(subpaths: tuple[SubPath, ...]) -> Box | None:
    """縦と横の辺だけの四角なら、その範囲。"""
    if len(subpaths) != 1 or any(len(s) != 1 for s in subpaths[0].segments):
        return None
    points = subpaths[0].points()
    if len(points) == 5 and _near(points[0], points[4]):
        points = points[:4]
    if len(points) != 4:
        return None
    x0, y0, x1, y1 = bounds(points)
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    if x0 == x1 or y0 == y1 or not all(any(_near(p, c) for p in points) for c in corners):
        return None
    turns = [_near(a, b, axis) for a, b in zip(points, points[1:], strict=False) for axis in (0, 1)]
    return (x0, y0, x1, y1) if sum(turns) == 3 else None


def _near(a: Point, b: Point, axis: int | None = None) -> bool:
    return all(abs(a[i] - b[i]) < _EDGE for i in ((0, 1) if axis is None else (axis,)))


def _inside(points: list[Point], box: Box) -> bool:
    return all(box[0] - _EDGE <= x <= box[2] + _EDGE and box[1] - _EDGE <= y <= box[3] + _EDGE for x, y in points)


def clip_path(part: PathPart, box: Box) -> list[PathPart]:
    """枠の中に残る形。塗りと線の両方があって切れたときは、塗りだけと線だけの2つになる。"""
    if _inside([p for s in part.subpaths for p in s.points()], box):
        return [part]
    out = []
    if part.fill:
        filled = [clip_polygon(polygon(s), box) for s in part.subpaths]
        shapes = tuple(SubPath(p[0], tuple((q,) for q in p[1:]), True) for p in filled if len(p) >= 3)
        if shapes:
            out.append(replace(part, subpaths=shapes, stroke=None))
    if part.stroke:
        lines = tuple(piece for s in part.subpaths for piece in clip_line(s, box))
        if lines:
            # 四角い端は線の太さの半分だけ先へ伸びるので、切り口が枠からはみ出す
            cap = "butt" if part.stroke.cap == "square" else part.stroke.cap
            out.append(replace(part, subpaths=lines, fill=None, stroke=replace(part.stroke, cap=cap)))
    return out


def clip_polygon(points: list[Point], box: Box) -> list[Point]:
    """多角形の、枠の中に残る部分(切り口は枠の縁に沿って閉じる)。"""
    for axis, bound, sign in ((0, box[0], 1), (0, box[2], -1), (1, box[1], 1), (1, box[3], -1)):
        out: list[Point] = []
        for a, b in zip(points, points[1:] + points[:1], strict=True):
            a_in, b_in = (a[axis] - bound) * sign >= 0, (b[axis] - bound) * sign >= 0
            if a_in:
                out.append(a)
            if a_in != b_in:
                t = (bound - a[axis]) / (b[axis] - a[axis])
                cut = [a[i] + t * (b[i] - a[i]) for i in (0, 1)]
                cut[axis] = bound
                out.append((cut[0], cut[1]))
        points = out
        if not points:
            break
    return points


def clip_line(line: SubPath, box: Box) -> list[SubPath]:
    """線の、枠の中に残る部分。外へ出た所で分ける。枠の中だけを通る曲線は、曲線のまま残す。"""
    if _inside(line.points(), box):
        return [line]
    segments = list(line.segments)
    here = line.points()[-1]
    if line.closed and not _near(here, line.start):
        segments.append((line.start,))
    pieces: list[tuple[Point, list[tuple[Point, ...]]]] = []
    connected = False  # 直前の点まで、今の線がつながっているか
    here = line.start
    for segment in segments:
        if _inside([here, *segment], box):
            if not connected:
                pieces.append((here, []))
            pieces[-1][1].append(segment)
            connected = True
            here = segment[-1]
            continue
        for point in flatten_segment(here, segment):
            kept = _clip_segment(here, point, box)
            if kept is None:
                connected = False
            else:
                a, b, whole_start, whole_end = kept
                if not (connected and whole_start):
                    pieces.append((a, []))
                pieces[-1][1].append((b,))
                connected = whole_end
            here = point
    if line.closed and len(pieces) > 1 and connected and _near(pieces[0][0], line.start):
        # 始まりの点が枠の中にあるときは、最後の線と最初の線がつながっている
        last_start, last = pieces.pop()
        pieces[0] = (last_start, last + pieces[0][1])
    return [SubPath(start, tuple(kept)) for start, kept in pieces]


def _clip_segment(a: Point, b: Point, box: Box) -> tuple[Point, Point, bool, bool] | None:
    """直線の、枠の中の部分と、始まり・終わりが切れていないか。"""
    low, high = 0.0, 1.0
    for axis in (0, 1):
        delta = b[axis] - a[axis]
        for distance, step in ((a[axis] - (box[axis] - _EDGE), delta), ((box[axis + 2] + _EDGE) - a[axis], -delta)):
            if step == 0:
                if distance < 0:
                    return None
            elif step > 0:
                low = max(low, -distance / step)
            else:
                high = min(high, distance / -step)
    if low >= high:
        return None

    def at(t: float) -> Point:
        x, y = a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])
        return min(max(x, box[0]), box[2]), min(max(y, box[1]), box[3])

    return (a if low == 0 else at(low)), (b if high == 1 else at(high)), low == 0, high == 1
