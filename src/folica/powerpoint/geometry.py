"""座標の変換と、線の道のり(path の d)。"""

import math
import re

from folica.powerpoint.parts import Box, Point, SubPath

Matrix = tuple[float, float, float, float, float, float]  # SVG の matrix(a b c d e f) と同じ並び
IDENTITY: Matrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)

_NUMBER = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
_TOKEN = re.compile(rf"\s*,?\s*(?:([A-Za-z])|({_NUMBER}))")
_FUNCTION = re.compile(r"[\s,]*([A-Za-z]+)\s*\(([^)]*)\)")


def multiply(m: Matrix, n: Matrix) -> Matrix:
    """n を当ててから m を当てる変換。"""
    a, b, c, d, e, f = m
    p, q, r, s, t, u = n
    return (a * p + c * q, b * p + d * q, a * r + c * s, b * r + d * s, a * t + c * u + e, b * t + d * u + f)


def apply(m: Matrix, point: Point) -> Point:
    x, y = point
    return (m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5])


def scale_of(m: Matrix) -> float:
    return math.sqrt(abs(m[0] * m[3] - m[1] * m[2]))


def is_similarity(m: Matrix) -> bool:
    """縦と横の比が変わらず、裏返しでもない(文字をそのまま置ける)。"""
    size = max(map(abs, m[:4]))
    return size > 0 and abs(m[0] - m[3]) <= 1e-6 * size and abs(m[1] + m[2]) <= 1e-6 * size


def numbers(text: str) -> list[float]:
    values = [float(v) for v in re.split(r"[\s,]+", text.strip()) if v]
    if not all(map(math.isfinite, values)):
        raise ValueError(text)
    return values


def parse_transform(text: str | None) -> Matrix:
    m, at = IDENTITY, 0
    text = (text or "").strip()
    while at < len(text):
        found = _FUNCTION.match(text, at)
        if not found:
            raise ValueError(text)
        m = multiply(m, _one_transform(found[1], numbers(found[2])))
        at = found.end()
    return m


def _one_transform(name: str, v: list[float]) -> Matrix:
    if name == "translate" and len(v) in (1, 2):
        return (1, 0, 0, 1, v[0], v[1] if len(v) == 2 else 0)
    if name == "scale" and len(v) in (1, 2):
        return (v[0], 0, 0, v[-1], 0, 0)
    if name == "rotate" and len(v) in (1, 3):
        cos, sin = math.cos(math.radians(v[0])), math.sin(math.radians(v[0]))
        x, y = v[1:] or (0, 0)
        return (cos, sin, -sin, cos, x - cos * x + sin * y, y - sin * x - cos * y)
    if name == "matrix" and len(v) == 6:
        return tuple(v)
    raise ValueError(name)


def parse_path(d: str) -> tuple[SubPath, ...]:
    """d を読む。読めない命令や数の不足は ValueError。"""
    tokens, at = [], 0
    d = d.rstrip()
    while at < len(d):
        found = _TOKEN.match(d, at)
        if not found:
            raise ValueError(d[at : at + 20])
        tokens.append(found[1] or float(found[2]))
        at = found.end()
    out: list[SubPath] = []
    start: Point | None = None
    segments: list[tuple[Point, ...]] = []
    here: Point = (0.0, 0.0)
    command, i = "", 0

    def finish(closed: bool) -> None:
        if start is not None and (segments or closed):
            out.append(SubPath(start, tuple(segments), closed))

    while i < len(tokens):
        if isinstance(tokens[i], str):
            command = tokens[i]
            i += 1
        elif command in ("", "Z", "z"):
            raise ValueError("命令の無い数")
        kind = command.upper()
        if kind == "Z":
            if start is None:
                raise ValueError("始まりの無い線")
            finish(True)
            here, segments = start, []
            continue
        need = {"M": 2, "L": 2, "H": 1, "V": 1, "Q": 4, "C": 6}.get(kind)
        if need is None:
            raise ValueError(command)
        values = tokens[i : i + need]
        if len(values) < need or any(isinstance(v, str) for v in values):
            raise ValueError("数が足りない")
        i += need
        dx, dy = here if command.islower() else (0.0, 0.0)
        if kind == "H":
            points = [(values[0] + dx, here[1])]
        elif kind == "V":
            points = [(here[0], values[0] + dy)]
        else:
            points = [(values[k] + dx, values[k + 1] + dy) for k in range(0, need, 2)]
        if not all(math.isfinite(v) for p in points for v in p):
            raise ValueError("数でない")
        here = points[-1]
        if kind == "M":
            finish(False)
            start, segments = here, []
            command = "l" if command == "m" else "L"  # M の後に続く組は、直線になる
        elif start is None:
            raise ValueError("始まりの無い線")
        else:
            segments.append(tuple(points))
    finish(False)
    return tuple(out)


def transform_path(subpaths: tuple[SubPath, ...], m: Matrix) -> tuple[SubPath, ...]:
    if m == IDENTITY:
        return subpaths
    return tuple(
        SubPath(apply(m, s.start), tuple(tuple(apply(m, p) for p in segment) for segment in s.segments), s.closed) for s in subpaths
    )


def bounds(points: list[Point]) -> Box:
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def flatten_segment(start: Point, segment: tuple[Point, ...], tolerance: float = 0.01) -> list[Point]:
    """曲線を、ずれが tolerance pt 以内の折れ線にする。始まりの点は入れない。"""
    if len(segment) == 1:
        return [segment[0]]
    points = [start, *segment]
    bend = max(
        math.hypot(a[0] - 2 * b[0] + c[0], a[1] - 2 * b[1] + c[1]) for a, b, c in zip(points, points[1:], points[2:], strict=False)
    )
    n = len(segment)
    count = min(200, max(1, math.ceil(math.sqrt(n * (n - 1) / 8 * bend / tolerance))))
    out = []
    for k in range(1, count):
        t, level = k / count, points
        while len(level) > 1:
            level = [(a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])) for a, b in zip(level, level[1:], strict=False)]
        out.append(level[0])
    return [*out, segment[-1]]


def polygon(subpath: SubPath) -> list[Point]:
    out = [subpath.start]
    for segment in subpath.segments:
        out += flatten_segment(out[-1], segment)
    return out


def signed_area(points: list[Point]) -> float:
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, points[1:] + points[:1], strict=True)) / 2
