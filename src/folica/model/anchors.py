"""点と方向線(アンカーポイント)を直す計算。図形を、自由な形に変えるのもここ。"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import replace
from typing import Literal

from folica.model.document import Box, Curve
from folica.model.geometry import Point, curve_segments
from folica.model.outline import corner_radii, polygon_points, split_segment

Handle = tuple[float, float, float, float]  # 入る側の x・y、出る側の x・y。点からの差
Side = Literal["in", "out"]
CORNER: Handle = (0.0, 0.0, 0.0, 0.0)
_ROUND = 0.5522847498  # 四分円を、3次の曲線で描くときの持ち手の長さ
_SAME_MM = 1e-9


def _merged(anchors: Iterable[tuple[Point, Handle]], closed: bool) -> tuple[tuple[Point, ...], tuple[Handle, ...]]:
    """同じ所に続く点を1つにする。入る側は前の点、出る側は後の点のものを残すので、形は変わらない。"""
    found: list[tuple[Point, Handle]] = []
    for point, handle in anchors:
        if found and math.dist(found[-1][0], point) <= _SAME_MM:
            found[-1] = (found[-1][0], (*found[-1][1][:2], *handle[2:]))
        else:
            found.append((point, handle))
    if closed and len(found) > 1 and math.dist(found[0][0], found[-1][0]) <= _SAME_MM:
        _point, last = found.pop()
        found[0] = (found[0][0], (*last[:2], *found[0][1][2:]))
    return tuple(p for p, _h in found), tuple(h for _p, h in found)


def with_handles(curve: Curve) -> Curve:
    """点をなめらかにつなぐだけの曲線に、同じ形のまま方向線を付ける。"""
    if curve.handles is not None:
        return curve
    count = len(curve.points)
    into: list[Point] = [(0.0, 0.0)] * count
    out: list[Point] = [(0.0, 0.0)] * count
    for i, (p1, c1, c2, p2) in enumerate(curve_segments(curve.points, curve.closed)):
        out[i] = (c1[0] - p1[0], c1[1] - p1[1])
        into[(i + 1) % count] = (c2[0] - p2[0], c2[1] - p2[1])
    points, handles = _merged(((p, (*a, *b)) for p, a, b in zip(curve.points, into, out, strict=True)), curve.closed)
    return replace(curve, points=points, handles=handles)


def _box_anchors(box: Box) -> list[tuple[Point, Handle]]:
    x, y, w, h = box.x, box.y, box.w, box.h
    if box.kind == "polygon":
        return [(p, CORNER) for p in polygon_points(box)]
    if box.kind == "ellipse":
        a, b = w / 2 * _ROUND, h / 2 * _ROUND
        return [
            ((x + w / 2, y), (-a, 0.0, a, 0.0)), ((x + w, y + h / 2), (0.0, -b, 0.0, b)),
            ((x + w / 2, y + h), (a, 0.0, -a, 0.0)), ((x, y + h / 2), (0.0, b, 0.0, -b))]
    found: list[tuple[Point, Handle]] = []
    # 時計回り。角ごとに、来る向き (ux, uy) と、出ていく向き (vx, vy)
    turns = (((x, y), (0, -1), (1, 0)), ((x + w, y), (1, 0), (0, 1)), ((x + w, y + h), (0, 1), (-1, 0)), ((x, y + h), (-1, 0), (0, -1)))
    for ((cx, cy), (ux, uy), (vx, vy)), r in zip(turns, corner_radii(box), strict=True):
        if r <= 0:
            found.append(((cx, cy), CORNER))
            continue
        k = r * _ROUND
        found.append(((cx - ux * r, cy - uy * r), (0.0, 0.0, ux * k, uy * k)))
        found.append(((cx + vx * r, cy + vy * r), (-vx * k, -vy * k, 0.0, 0.0)))
    return found


def as_path(item: Box | Curve) -> Curve:
    """図形や曲線を、同じ見た目の、方向線のある曲線にする。図形の中の文字は入らない。"""
    if isinstance(item, Curve):
        return with_handles(item)
    points, handles = _merged(_box_anchors(item), True)
    return Curve(
        item.id, item.name, points, closed=True, fill=item.fill, stroke=item.stroke, opacity=item.opacity, handles=handles,
        locked=item.locked, hidden=item.hidden, group=item.group)


def _with(curve: Curve, index: int, *, point: Point | None = None, handle: Handle | None = None) -> Curve:
    assert curve.handles is not None
    points, handles = list(curve.points), list(curve.handles)
    if point is not None:
        points[index] = point
    if handle is not None:
        handles[index] = handle
    return replace(curve, points=tuple(points), handles=tuple(handles))


def move_anchor(curve: Curve, index: int, to: Point) -> Curve:
    """方向線は点からの差なので、一緒に動く。"""
    return _with(with_handles(curve), index, point=to)


def is_smooth(handle: Handle) -> bool:
    """方向線が2本とも出て、一直線になっているか。"""
    ax, ay, bx, by = handle
    a, b = math.hypot(ax, ay), math.hypot(bx, by)
    return a > _SAME_MM and b > _SAME_MM and ax * bx + ay * by < 0 and abs(ax * by - ay * bx) <= 0.01 * a * b


def move_handle(curve: Curve, index: int, side: Side, to: Point, *, alone: bool = False) -> Curve:
    """方向線の先を to へ動かす。曲がる点では、反対側も一直線を保つ(長さは変えない)。alone なら片側だけ。"""
    curve = with_handles(curve)
    assert curve.handles is not None
    old, (px, py) = curve.handles[index], curve.points[index]
    dx, dy = to[0] - px, to[1] - py
    other = old[2:] if side == "in" else old[:2]
    length = math.hypot(dx, dy)
    if not alone and is_smooth(old) and length > _SAME_MM:
        far = math.hypot(*other)
        other = (-dx / length * far, -dy / length * far)
    return _with(curve, index, handle=(dx, dy, *other) if side == "in" else (*other, dx, dy))


def toggle_anchor(curve: Curve, index: int) -> Curve:
    """角の点と、曲がる点を入れ替える。"""
    curve = with_handles(curve)
    assert curve.handles is not None
    if any(curve.handles[index]):
        return _with(curve, index, handle=CORNER)
    count, here = len(curve.points), curve.points[index]
    before = curve.points[index - 1] if curve.closed or index > 0 else None
    after = curve.points[(index + 1) % count] if curve.closed or index < count - 1 else None
    start, end = before or here, after or here
    dx, dy = end[0] - start[0], end[1] - start[1]
    if math.hypot(dx, dy) <= _SAME_MM:  # 両どなりが同じ所。来た向きに直角に曲げる
        dx, dy = here[1] - start[1], start[0] - here[0]
    length = math.hypot(dx, dy)
    if length <= _SAME_MM:
        return curve
    a = math.dist(here, before) / 3 / length if before else 0.0
    b = math.dist(here, after) / 3 / length if after else 0.0
    return _with(curve, index, handle=(-dx * a, -dy * a, dx * b, dy * b))


def insert_anchor(curve: Curve, segment: int, t: float) -> Curve:
    """segment 番目の区間の t の所に点を足す。形は変わらない。足した点の番号は segment + 1。"""
    curve = with_handles(curve)
    assert curve.handles is not None
    p1, c1, c2, p2 = curve_segments(curve.points, curve.closed, curve.handles)[segment]
    (_a, out1, in2, middle), (_m, out2, in3, _d) = split_segment((p1, c1, c2, p2), t)
    points, handles = list(curve.points), list(curve.handles)
    straight = c1 == p1 and c2 == p2
    if not straight:
        last = (segment + 1) % len(points)
        handles[segment] = (*handles[segment][:2], out1[0] - p1[0], out1[1] - p1[1])
        handles[last] = (in3[0] - p2[0], in3[1] - p2[1], *handles[last][2:])
    new = CORNER if straight else (in2[0] - middle[0], in2[1] - middle[1], out2[0] - middle[0], out2[1] - middle[1])
    points.insert(segment + 1, middle)
    handles.insert(segment + 1, new)
    return replace(curve, points=tuple(points), handles=tuple(handles))


def remove_anchor(curve: Curve, index: int) -> Curve | None:
    """点を消す。開いた線は2点、閉じた線は3点より減らさない(そのときは None)。"""
    curve = with_handles(curve)
    assert curve.handles is not None
    if len(curve.points) <= (3 if curve.closed else 2):
        return None
    return replace(
        curve, points=curve.points[:index] + curve.points[index + 1:], handles=curve.handles[:index] + curve.handles[index + 1:])
