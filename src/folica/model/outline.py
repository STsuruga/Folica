"""図形の輪郭と矢じりの形。画面・書き出し・PowerPoint が、同じ計算を使う。長さは mm。"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from .document import Box, Head

Point = tuple[float, float]
Segment = tuple[Point, Point, Point, Point]  # 3次の曲線。始まり・持ち手・持ち手・終わり

_HEAD_SCALE = {"s": 0.65, "m": 1.0, "l": 1.5}
_HALF_WIDTH = 0.42  # 矢じりの幅の半分は、長さの何倍か
_STEALTH_NOTCH = 0.7  # 細い三角の、へこんだ根元の深さ


def corner_radii(box: Box) -> tuple[float, float, float, float]:
    """左上・右上・右下・左下の丸み。短い辺の半分を超えない。"""
    most = min(box.w, box.h) / 2
    a, b, c, d = box.corners or (box.radius,) * 4
    return min(a, most), min(b, most), min(c, most), min(d, most)


def corner_changes(corners: tuple[float, float, float, float]) -> dict[str, object]:
    """4つの角の丸みを、図形に入れる値にする。4つとも同じなら、前の版でも開ける形に戻す。"""
    return {"radius": max(corners), "corners": None if len(set(corners)) == 1 else corners}


def _unit_polygon(sides: int) -> tuple[tuple[Point, ...], float, float]:
    """真上の頂点から時計回りの正多角形を、左上が原点の箱に入れたもの。箱の幅と高さも返す。"""
    around = [(math.sin(2 * math.pi * k / sides), -math.cos(2 * math.pi * k / sides)) for k in range(sides)]
    left, top = min(x for x, _ in around), min(y for _, y in around)
    return (tuple((x - left, y - top) for x, y in around),
            max(x for x, _ in around) - left, max(y for _, y in around) - top)


def polygon_points(box: Box) -> tuple[Point, ...]:
    """箱いっぱいに伸ばした多角形の頂点。"""
    points, w, h = _unit_polygon(box.sides)
    return tuple((box.x + x / w * box.w, box.y + y / h * box.h) for x, y in points)


def regular_size(sides: int, w: float, h: float) -> tuple[float, float]:
    """w・h の大きい方に合わせて、正多角形になる幅と高さ。"""
    _points, unit_w, unit_h = _unit_polygon(sides)
    scale = max(w / unit_w, h / unit_h)
    return unit_w * scale, unit_h * scale


@dataclass(frozen=True)
class HeadDrawing:
    """先を原点、線の来る側を x の負にした矢じり。"""

    points: tuple[Point, ...]  # 丸では空
    filled: bool
    back: float  # 線を、先からどれだけ手前で止めるか
    length: float
    circle: float = 0.0  # 丸の半径。中心は原点


def head_length(head: Head, stroke_mm: float, room: float) -> float:
    return min(room, max(1.5, stroke_mm * 4.5 + 0.6) * _HEAD_SCALE[head.size])


def head_drawing(head: Head, stroke_mm: float, room: float) -> HeadDrawing:
    """room は、矢じりに使える長さ。短い矢印では、線の長さまでに縮める。"""
    long = head_length(head, stroke_mm, room)
    wide = long * _HALF_WIDTH
    if head.shape == "arrow":
        return HeadDrawing(((-long, wide), (0.0, 0.0), (-long, -wide)), False, 0.0, long)  # 線は先まで引く
    if head.shape == "stealth":
        notch = long * _STEALTH_NOTCH
        return HeadDrawing(((0.0, 0.0), (-long, wide), (-notch, 0.0), (-long, -wide)), True, notch, long)
    if head.shape == "diamond":
        return HeadDrawing(((wide, 0.0), (0.0, wide), (-wide, 0.0), (0.0, -wide)), True, 0.0, 2 * wide)
    if head.shape == "oval":
        return HeadDrawing((), True, 0.0, 2 * wide, circle=wide)
    return HeadDrawing(((0.0, 0.0), (-long, wide), (-long, -wide)), True, long, long)


_STEPS = 32  # 長さを測るとき、曲線1つを何本の線に分けるか


def _on_curve(segment: Segment, t: float) -> Point:
    s = 1 - t
    a, b, c, d = s * s * s, 3 * s * s * t, 3 * s * t * t, t * t * t
    p, q, r, e = segment
    return a * p[0] + b * q[0] + c * r[0] + d * e[0], a * p[1] + b * q[1] + c * r[1] + d * e[1]


def _lengths(segment: Segment) -> list[float]:
    """始まりから、t = k / _STEPS までの長さ。"""
    points = [_on_curve(segment, k / _STEPS) for k in range(_STEPS + 1)]
    found = [0.0]
    for (x0, y0), (x1, y1) in zip(points, points[1:], strict=False):
        found.append(found[-1] + math.hypot(x1 - x0, y1 - y0))
    return found


def path_length(segments: Sequence[Segment]) -> float:
    return sum(_lengths(s)[-1] for s in segments)


def _place(segments: Sequence[Segment], distance: float) -> tuple[int, float]:
    """始まりから distance の所が、何番目の曲線の、どの t か。"""
    left = max(0.0, distance)
    for index, segment in enumerate(segments):
        found = _lengths(segment)
        if left <= found[-1]:
            k = next(k for k in range(1, _STEPS + 1) if left <= found[k])
            step = found[k] - found[k - 1]
            return index, (k - 1 + (left - found[k - 1]) / step if step > 0 else k) / _STEPS
        left -= found[-1]
    return len(segments) - 1, 1.0


def point_at(segments: Sequence[Segment], distance: float, *, from_end: bool = False) -> Point:
    index, t = _place(segments, path_length(segments) - distance if from_end else distance)
    return _on_curve(segments[index], t)


def split_segment(segment: Segment, t: float) -> tuple[Segment, Segment]:
    """t の所で2つに分ける。形は変わらない。"""
    def mix(p: Point, q: Point) -> Point:
        return p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t

    a, b, c, d = segment
    ab, bc, cd = mix(a, b), mix(b, c), mix(c, d)
    abc, bcd = mix(ab, bc), mix(bc, cd)
    middle = mix(abc, bcd)
    return (a, ab, abc, middle), (middle, bcd, cd, d)


def trim_path(segments: Sequence[Segment], start: float, end: float) -> tuple[Segment, ...]:
    """始まりと終わりを、線に沿って start・end だけ短くする。"""
    total = path_length(segments)
    if start <= 0 and end <= 0 or total <= 0:
        return tuple(segments)
    (i, t), (j, u) = _place(segments, min(start, total)), _place(segments, max(start, total - end))
    if i == j:
        after = split_segment(segments[i], t)[1]
        return (split_segment(after, (u - t) / (1 - t) if t < 1 else 1.0)[0],)
    return (split_segment(segments[i], t)[1], *segments[i + 1:j], split_segment(segments[j], u)[0])
