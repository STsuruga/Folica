"""分子。骨格式は線、小さい分子は玉で描く。"""

from __future__ import annotations

import math

from folica.model.document import Page

from .kit import Drawing, Point

BOND = "#222222"
_BOND_PT = 1.0
_SIDE = 5.0  # 結合の長さ
_GAP = 0.85  # 二重結合の間
ATOMS = {  # 塗り、ふち、文字、半径
    "H": ("#F4F6F8", "#7C8790", "#333333", 1.9), "C": ("#4A4F55", "#25292D", "#FFFFFF", 2.7), "N": ("#3F6FD1", "#294C96", "#FFFFFF", 2.6),
    "O": ("#D9463B", "#9C2E25", "#FFFFFF", 2.6), "S": ("#E3B62B", "#A37F12", "#333333", 2.9),
}


def ring(count: int, start: float, side: float = _SIDE, center: Point = (0.0, 0.0)) -> list[Point]:
    """正多角形の頂点。start は最初の頂点の角度(度。-90 が真上)。時計回り。"""
    r = side / (2 * math.sin(math.pi / count))
    return [
        (center[0] + r * math.cos(math.radians(start + 360 * i / count)), center[1] + r * math.sin(math.radians(start + 360 * i / count)))
        for i in range(count)
    ]


def bond(d: Drawing, a: Point, b: Point, *, cut_a: float = 0.0, cut_b: float = 0.0) -> None:
    length = math.dist(a, b)
    ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
    d.line(a[0] + ux * cut_a, a[1] + uy * cut_a, b[0] - ux * cut_b, b[1] - uy * cut_b, color=BOND, pt=_BOND_PT, name="結合")


def inner(d: Drawing, a: Point, b: Point, center: Point, *, cut_a: float = 0.0, cut_b: float = 0.0) -> None:
    """環の内側に引く、二重結合の2本目。"""
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    away = math.dist((mx, my), center)
    k = 1 - _GAP / away
    p, q = ((center[0] + (x - center[0]) * k, center[1] + (y - center[1]) * k) for x, y in (a, b))
    bond(d, p, q, cut_a=max(0.25, cut_a), cut_b=max(0.25, cut_b))


def cycle(d: Drawing, points: list[Point], double: set[int], center: Point, hetero: dict[int, str] | None = None) -> None:
    """double は、i 番から i+1 番への結合のうち二重のもの。hetero は、炭素でない原子。"""
    marks = hetero or {}
    for i, a in enumerate(points):
        j = (i + 1) % len(points)
        cuts = {"cut_a": 1.7 if i in marks else 0.0, "cut_b": 1.7 if j in marks else 0.0}
        bond(d, a, points[j], **cuts)
        if i in double:
            inner(d, a, points[j], center, cut_a=cuts["cut_a"] * 0.8, cut_b=cuts["cut_b"] * 0.8)
    for i, symbol in marks.items():
        d.label(*points[i], symbol, pt=9, color=BOND)


def benzene() -> Page:
    d = Drawing("chem-benzene", "ベンゼン環")
    cycle(d, ring(6, -90), {0, 2, 4}, (0, 0))
    return d.finish()


def cyclohexane() -> Page:
    d = Drawing("chem-cyclohexane", "シクロヘキサン")
    cycle(d, ring(6, -90), set(), (0, 0))
    return d.finish()


def naphthalene() -> Page:
    d = Drawing("chem-naphthalene", "ナフタレン")
    left, right = (0.0, 0.0), (_SIDE * math.sqrt(3), 0.0)
    a, b = ring(6, -90, center=left), ring(6, -90, center=right)
    cycle(d, a, {1, 3, 5}, left)  # 1 番は、2つの環が分け合う結合
    for i in (0, 1, 2, 3, 5):  # 4 番は、分け合う結合なので引かない
        bond(d, b[i], b[(i + 1) % 6])
        if i in (0, 2):
            inner(d, b[i], b[i + 1], right)
    return d.finish()


def pyridine() -> Page:
    d = Drawing("chem-pyridine", "ピリジン")
    cycle(d, ring(6, 90), {0, 2, 4}, (0, 0), {0: "N"})
    return d.finish()


def thiophene() -> Page:
    d = Drawing("chem-thiophene", "チオフェン")
    cycle(d, ring(5, 90), {1, 3}, (0, 0), {0: "S"})
    return d.finish()


def _atom(d: Drawing, symbol: str, at: Point) -> None:
    fill, edge, ink, r = ATOMS[symbol]
    d.oval(*at, r, fill=fill, color=edge, pt=0.6, label=symbol, label_pt=7 if symbol == "H" else 8.5, label_color=ink, name=symbol)


def _balls(d: Drawing, center: str, around: list[tuple[str, float, float, int]]) -> None:
    """(元素, 角度, 距離, 結合の数)。90 度が真下。"""
    ends = [(symbol, (dist * math.cos(math.radians(a)), dist * math.sin(math.radians(a))), order) for symbol, a, dist, order in around]
    for _symbol, (x, y), order in ends:
        length = math.hypot(x, y)
        for shift in ((0.0,) if order == 1 else (-0.7, 0.7)):
            nx, ny = -y / length * shift, x / length * shift
            d.line(nx, ny, x + nx, y + ny, color="#6A737B", pt=2.0, name="結合")
    _atom(d, center, (0, 0))
    for symbol, at, _order in ends:
        _atom(d, symbol, at)


def water() -> Page:
    d = Drawing("chem-water", "水分子")
    _balls(d, "O", [("H", 90 - 104.5 / 2, 5.4, 1), ("H", 90 + 104.5 / 2, 5.4, 1)])
    return d.finish()


def carbon_dioxide() -> Page:
    d = Drawing("chem-co2", "二酸化炭素")
    _balls(d, "C", [("O", 0, 7.0, 2), ("O", 180, 7.0, 2)])
    return d.finish()


def ammonia() -> Page:
    d = Drawing("chem-ammonia", "アンモニア")
    _balls(d, "N", [("H", 25, 5.6, 1), ("H", 155, 5.6, 1), ("H", 90, 5.4, 1)])
    return d.finish()


def methane() -> Page:
    d = Drawing("chem-methane", "メタン")
    _balls(d, "C", [("H", -90, 5.8, 1), ("H", 20, 5.8, 1), ("H", 160, 5.8, 1), ("H", 75, 5.4, 1)])
    return d.finish()


def _pair(d: Drawing, symbol: str, dist: float, order: int) -> None:
    for shift in ((0.0,) if order == 1 else (-0.7, 0.7)):
        d.line(0, shift, dist, shift, color="#6A737B", pt=2.0, name="結合")
    _atom(d, symbol, (0, 0))
    _atom(d, symbol, (dist, 0))


def hydrogen() -> Page:
    d = Drawing("chem-hydrogen", "水素分子")
    _pair(d, "H", 5.0, 1)
    return d.finish()


def oxygen() -> Page:
    d = Drawing("chem-oxygen", "酸素分子")
    _pair(d, "O", 6.8, 2)
    return d.finish()


PARTS = (
    benzene, naphthalene, cyclohexane, pyridine, thiophene, water, carbon_dioxide, ammonia, methane, hydrogen, oxygen,
)
