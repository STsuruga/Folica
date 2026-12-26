"""点・線の上・同じ間隔への吸い付き(PySide6 に依存しない)。縦横の線への吸い付きは align.py。"""

from __future__ import annotations

import math
from collections.abc import Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations, pairwise
from typing import Literal

from folica.model.anchors import as_path
from folica.model.document import Arrow, Box, Curve, Graph, Id, Item, Page, Picture, Text
from folica.model.geometry import (
    CubicSegment,
    Point,
    Rect,
    arrow_endpoints,
    curve_nearest_point,
    curve_segments,
    eval_cubic,
    graph_frame,
    item_bounds,
)
from folica.model.outline import path_length, point_at

Axis = Literal["x", "y"]
_EPS = 1e-6
_PIECES = 48  # 交わる所を探すとき、曲線1つを何本の線に分けるか


@dataclass(frozen=True)
class SnapKinds:
    """吸い付く相手。どれも切れる。"""

    lines: bool = True  # 端や中心の縦横の線
    points: bool = True  # 端・中点・角・中心
    paths: bool = True  # 線の上と、線の交わる所
    spacing: bool = True  # となりと同じ間隔


ALL_KINDS = SnapKinds()


@dataclass(frozen=True)
class PointMark:
    """吸い付いた点と、その呼び名。"""

    x: float
    y: float
    name: str


@dataclass(frozen=True)
class GapMark:
    """同じ間隔の1つ。axis の向きに start から end まで。at は、もう一方の向きの位置。"""

    axis: Axis
    start: float
    end: float
    at: float


def _rect_marks(rect: Rect) -> Iterator[PointMark]:
    for x, across in ((rect.left, "端"), (rect.cx, "中"), (rect.right, "端")):
        for y, down in ((rect.top, "端"), (rect.cy, "中"), (rect.bottom, "端")):
            yield PointMark(x, y, "角" if across == down == "端" else "中心" if across == down else "中点")


def is_straight(segment: CubicSegment) -> bool:
    (ax, ay), c1, c2, (bx, by) = segment
    dx, dy = bx - ax, by - ay
    long = math.hypot(dx, dy)
    return all(abs((x - ax) * dy - (y - ay) * dx) <= _EPS * max(long, _EPS) for x, y in (c1, c2))


def _frames(item: Item, graph_frames: Mapping[Id, tuple[Rect, ...]] | None) -> tuple[Rect, ...]:
    """絵の枠。グラフは軸の枠も。中のデータの線は相手にしない。"""
    if not isinstance(item, (Graph, Picture)):
        return ()
    outer = Rect(item.x, item.y, item.w, item.h)
    rendered = (graph_frames or {}).get(item.id) if isinstance(item, Graph) else None
    frame = graph_frame(item, rendered) if rendered and isinstance(item, Graph) else None
    return (outer,) if frame is None else (outer, frame)


def _line(a: Point, b: Point) -> CubicSegment:
    return a, a, b, b


# 引いている間は、同じ図で何度も聞かれる。要素は書き換わらないので、覚えておける
@lru_cache(maxsize=1024)
def _shape_outline(item: Box | Curve) -> tuple[CubicSegment, ...]:
    path = as_path(item) if isinstance(item, Box) else item
    return tuple(s for s in curve_segments(path.points, path.closed, path.handles) if s[0] != s[3] or not is_straight(s))


@lru_cache(maxsize=4096)
def _middle(segment: CubicSegment) -> Point:
    if is_straight(segment):
        return (segment[0][0] + segment[3][0]) / 2, (segment[0][1] + segment[3][1]) / 2
    return point_at((segment,), path_length((segment,)) / 2)


def outline(
    item: Item, items_by_id: Mapping[Id, Item], graph_frames: Mapping[Id, tuple[Rect, ...]] | None = None,
) -> tuple[CubicSegment, ...]:
    """見えている線。文字には無い。"""
    if isinstance(item, Arrow):
        return (_line(*arrow_endpoints(item, items_by_id)),)
    if isinstance(item, (Box, Curve)):
        return _shape_outline(item)
    found: list[CubicSegment] = []
    for r in _frames(item, graph_frames):
        corners = ((r.left, r.top), (r.right, r.top), (r.right, r.bottom), (r.left, r.bottom))
        found += [_line(a, b) for a, b in zip(corners, corners[1:] + corners[:1], strict=True)]
    return tuple(found)


def marks_of(
    item: Item, items_by_id: Mapping[Id, Item], *, graph_frames: Mapping[Id, tuple[Rect, ...]] | None = None,
    text_sizes: Mapping[Id, tuple[float, float]] | None = None,
) -> tuple[PointMark, ...]:
    """吸い付ける点。同じ所に2つあれば、先のものを使う。"""
    if isinstance(item, Text):
        return tuple(_rect_marks(item_bounds(item, text_sizes=text_sizes)))
    if isinstance(item, (Graph, Picture)):
        return tuple(m for r in _frames(item, graph_frames) for m in _rect_marks(r))
    segments = outline(item, items_by_id, graph_frames)
    if isinstance(item, Arrow):
        (a, _, _, b), = segments
        return PointMark(*a, "端"), PointMark(*b, "端"), PointMark(*_middle(segments[0]), "中点")
    middles = [PointMark(*_middle(s), "中点") for s in segments]
    if isinstance(item, Curve):
        last = len(item.points) - 1
        return *(PointMark(*p, "点" if item.closed or 0 < i < last else "端") for i, p in enumerate(item.points)), *middles
    centre = PointMark(item.x + item.w / 2, item.y + item.h / 2, "中心")
    if item.kind == "ellipse":
        return centre, *(PointMark(*s[0], "端") for s in segments)
    # 丸めた角には点が無いので、まっすぐな辺の中点だけ
    square = {p for s in segments if is_straight(s) for p in (s[0], s[3])} if item.kind == "polygon" else {
        (x, y) for (x, y) in (s[0] for s in segments)
        if x in (item.x, item.x + item.w) and y in (item.y, item.y + item.h)}
    return centre, *(PointMark(*p, "角") for p in sorted(square)), *(m for s, m in zip(segments, middles, strict=True) if is_straight(s))


def _pieces(segment: CubicSegment) -> list[tuple[float, Point]]:
    count = 1 if is_straight(segment) else _PIECES
    if count == 1:
        return [(0.0, segment[0]), (1.0, segment[3])]
    return [(k / count, eval_cubic(*segment, k / count)) for k in range(count + 1)]


def _far(a: Point, b: Point, point: Point, reach: float) -> bool:
    return (
        max(a[0], b[0]) < point[0] - reach or min(a[0], b[0]) > point[0] + reach
        or max(a[1], b[1]) < point[1] - reach or min(a[1], b[1]) > point[1] + reach)


def _at(segment: CubicSegment, straight: bool, t: float) -> Point:
    if straight:
        (ax, ay), _, _, (bx, by) = segment
        return ax + (bx - ax) * t, ay + (by - ay) * t
    return eval_cubic(*segment, t)


def _slope(segment: CubicSegment, straight: bool, t: float) -> Point:
    p, q, r, e = segment
    if straight:
        return e[0] - p[0], e[1] - p[1]
    s = 1 - t
    return tuple(  # type: ignore[return-value]
        3 * (s * s * (q[k] - p[k]) + 2 * s * t * (r[k] - q[k]) + t * t * (e[k] - r[k])) for k in (0, 1))


def crossings_near(a: CubicSegment, b: CubicSegment, point: Point, reach: float) -> list[Point]:
    """2本の線が交わる所のうち、point の近くのもの。"""
    straight_a, straight_b = is_straight(a), is_straight(b)
    found: list[Point] = []
    near_a, near_b = (
        [(u, v) for u, v in pairwise(_pieces(line)) if not _far(u[1], v[1], point, 2 * reach)] for line in (a, b))
    for (t0, p0), (t1, p1) in near_a:
        for (s0, q0), (s1, q1) in near_b:
            ux, uy, vx, vy = p1[0] - p0[0], p1[1] - p0[1], q1[0] - q0[0], q1[1] - q0[1]
            cross = ux * vy - uy * vx
            if abs(cross) <= 1e-9 * math.hypot(ux, uy) * math.hypot(vx, vy):
                continue
            wx, wy = q0[0] - p0[0], q0[1] - p0[1]
            u, v = (wx * vy - wy * vx) / cross, (wx * uy - wy * ux) / cross
            if not (-0.05 <= u <= 1.05 and -0.05 <= v <= 1.05):
                continue
            t, s = t0 + (t1 - t0) * u, s0 + (s1 - s0) * v
            for _ in range(6):  # 折れ線で見つけた所から、本物の線の上へ詰める
                pa, pb = _at(a, straight_a, t), _at(b, straight_b, s)
                (dax, day), (dbx, dby) = _slope(a, straight_a, t), _slope(b, straight_b, s)
                det = dax * dby - day * dbx
                if abs(det) < 1e-12:
                    break
                ex, ey = pb[0] - pa[0], pb[1] - pa[1]
                t, s = t + (ex * dby - ey * dbx) / det, s + (ex * day - ey * dax) / det
            if -1e-9 <= t <= 1 + 1e-9 and -1e-9 <= s <= 1 + 1e-9:
                pa, pb = _at(a, straight_a, t), _at(b, straight_b, s)
                if math.dist(pa, pb) < _EPS:
                    found.append(pa)
    return found


def _outside(segment: CubicSegment, point: Point, reach: float) -> bool:
    """曲線は、端と方向線の先の4点を囲む枠から出ない。"""
    return any(
        max(p[k] for p in segment) < point[k] - reach or min(p[k] for p in segment) > point[k] + reach for k in (0, 1))


def nearest_on(segment: CubicSegment, point: Point) -> Point:
    if is_straight(segment):
        (ax, ay), _, _, (bx, by) = segment
        dx, dy = bx - ax, by - ay
        long = dx * dx + dy * dy
        t = 0.0 if long == 0 else min(1.0, max(0.0, ((point[0] - ax) * dx + (point[1] - ay) * dy) / long))
        return ax + dx * t, ay + dy * t
    p, q, r, e = segment
    handles = ((0.0, 0.0, q[0] - p[0], q[1] - p[1]), (r[0] - e[0], r[1] - e[1], 0.0, 0.0))
    hit = curve_nearest_point((p, e), False, point, handles)
    assert hit is not None
    lo, hi = max(0.0, hit[1] - 1e-3), min(1.0, hit[1] + 1e-3)

    def ahead(t: float) -> float:
        """いちばん近い所を過ぎていれば正。"""
        (ax, ay), (dx, dy) = eval_cubic(*segment, t), _slope(segment, False, t)
        return (ax - point[0]) * dx + (ay - point[1]) * dy

    if ahead(lo) < 0 < ahead(hi):
        for _ in range(40):
            mid = (lo + hi) / 2
            lo, hi = (lo, mid) if ahead(mid) > 0 else (mid, hi)
        return eval_cubic(*segment, (lo + hi) / 2)
    return hit[2]


def _level(segment: CubicSegment) -> bool:
    """縦か横のまっすぐな線。縦横の線への吸い付きが受け持つ。"""
    a, b = segment[0], segment[3]
    return is_straight(segment) and (abs(a[0] - b[0]) <= _EPS or abs(a[1] - b[1]) <= _EPS)


def targets_of(page: Page, excluded: Collection[Id]) -> tuple[Item, ...]:
    # 動かすものにつながった矢印は一緒に動くので、元の位置を相手にしない
    return tuple(
        i for i in page.items if not i.hidden and i.id not in excluded
        and not (isinstance(i, Arrow) and (i.from_id in excluded or i.to_id in excluded)))


def nearest_mark(marks: Iterable[PointMark], point: Point, reach: float) -> PointMark | None:
    best = min(marks, key=lambda m: math.dist((m.x, m.y), point), default=None)
    return best if best is not None and math.dist((best.x, best.y), point) <= reach else None


def near_snap(
    page: Page, point: Point, reach: float, *, exclude_ids: Iterable[Id] = (), kinds: SnapKinds = ALL_KINDS,
    graph_frames: Mapping[Id, tuple[Rect, ...]] | None = None, text_sizes: Mapping[Id, tuple[float, float]] | None = None,
) -> PointMark | None:
    """近くの点。無ければ線の交わる所、それも無ければ斜めや曲がった線の上。"""
    if not (kinds.points or kinds.paths):
        return None
    by_id = {i.id: i for i in page.items}
    x, y = point
    items = [
        i for i in targets_of(page, set(exclude_ids))
        if item_bounds(i, items_by_id=by_id, text_sizes=text_sizes).contains_point(x, y, reach)]
    if kinds.points:
        marks = (m for i in items for m in marks_of(i, by_id, graph_frames=graph_frames, text_sizes=text_sizes))
        if (mark := nearest_mark(marks, point, reach)) is not None:
            return mark
    if not kinds.paths:
        return None
    near: list[tuple[Id, CubicSegment, Point]] = []
    for item in items:
        for segment in outline(item, by_id, graph_frames):
            if _outside(segment, point, reach):
                continue
            on = nearest_on(segment, point)
            if math.dist(on, point) <= reach:
                near.append((item.id, segment, on))
    crossed = (
        PointMark(*at, "交点") for (one, a, _), (other, b, _) in combinations(near, 2) if one != other
        for at in crossings_near(a, b, point, reach))
    if (mark := nearest_mark(crossed, point, reach)) is not None:
        return mark
    return nearest_mark((PointMark(*on, "線の上") for _, s, on in near if not _level(s)), point, reach)


# --- 同じ間隔 -----------------------------------------------------------------------------------


def _units(page: Page, moving: Collection[Id], with_text: bool, text_sizes: Mapping[Id, tuple[float, float]] | None) -> list[Rect]:
    """間隔を数える相手。まとまりは1つに数え、線は数えない。ほかの物の中にあるものも数えない。"""
    groups: dict[Id, list[Rect]] = {}
    for item in targets_of(page, moving):
        if isinstance(item, (Graph, Picture, Box)) or (with_text and isinstance(item, Text)):
            groups.setdefault(item.group or item.id, []).append(item_bounds(item, text_sizes=text_sizes))
    rects = []
    for found in groups.values():
        left, top = min(r.left for r in found), min(r.top for r in found)
        rects.append(Rect(left, top, max(r.right for r in found) - left, max(r.bottom for r in found) - top))
    rects = list(dict.fromkeys(rects))
    return [r for r in rects if not any(o is not r and o.contains_rect(r) for o in rects)]


def _turned(rect: Rect) -> Rect:
    return Rect(rect.y, rect.x, rect.h, rect.w)


def _overlap(a: Rect, b: Rect) -> bool:
    return min(a.bottom, b.bottom) - max(a.top, b.top) > _EPS


def _mark(axis: Axis, a: Rect, b: Rect) -> GapMark:
    return GapMark(axis, a.right, b.left, (max(a.top, b.top) + min(a.bottom, b.bottom)) / 2)


def spacing_snap(units: Iterable[Rect], rect: Rect, axis: Axis, reach: float) -> tuple[float, tuple[GapMark, ...]] | None:
    """間隔がそろうまでの、いちばん短い動きと、そろった間隔。"""
    if axis == "y":
        units, rect = [_turned(u) for u in units], _turned(rect)
    row = sorted((u for u in units if _overlap(u, rect)), key=lambda u: u.left)
    left = [u for u in row if u.right <= rect.left + reach]
    right = [u for u in row if u.left >= rect.right - reach]
    a = max(left, key=lambda u: u.right, default=None)
    b = min(right, key=lambda u: u.left, default=None)
    wanted: list[float] = []
    if a is not None and b is not None and b.left - a.right > rect.w:
        wanted.append((a.right + b.left - rect.w) / 2)
    before = max((u for u in left if a is not None and u.right < a.left and _overlap(u, a)), key=lambda u: u.right, default=None)
    after = min((u for u in right if b is not None and u.left > b.right and _overlap(u, b)), key=lambda u: u.left, default=None)
    if a is not None and before is not None:
        wanted.append(a.right + a.left - before.right)
    if b is not None and after is not None:
        wanted.append(b.left - (after.left - b.right) - rect.w)
    best = min((x - rect.left for x in wanted), key=abs, default=None)
    if best is None or abs(best) > reach:
        return None
    placed = rect.translated(best, 0.0)
    chain = [u for u in (before, a, placed, b, after) if u is not None]
    here = chain.index(placed)
    gaps = [(q.left - p.right, _mark(axis, p, q)) for p, q in pairwise(chain)]
    near = [g for i, (g, _m) in enumerate(gaps) if i in (here - 1, here)]
    # そろった組のうち、置いた物に接する間隔と等しいもの
    for size in near:
        same = tuple(m for g, m in gaps if abs(g - size) < _EPS)
        if len(same) >= 2 and size > _EPS:
            return best, same
    return None


def moving_units(
    page: Page, moving: Collection[Id], text_sizes: Mapping[Id, tuple[float, float]] | None = None,
) -> list[Rect]:
    """間隔を数える相手。文字は、文字だけを動かすときに数える((a) などが間に入ると、間隔が分からなくなる)。"""
    only_text = all(isinstance(i, Text) for i in page.items if i.id in moving)
    return _units(page, moving, only_text, text_sizes)
