"""材料の模式図と、反応の記号。"""

from __future__ import annotations

import math

from folica.model.document import Page

from .kit import INK, Drawing, arc, corner, corners
from .molecules import ring

_GOLD, _GOLD_EDGE = "#E7B93C", "#A37F12"
_BLUE, _BLUE_EDGE = "#7FB2DD", "#3E77A8"
_TAIL = "#B08D3C"


def nanoparticle() -> Page:
    d = Drawing("chem-particle", "ナノ粒子")
    d.oval(6, 6, 6, fill=_GOLD, color=_GOLD_EDGE, name="粒子")
    d.oval(4.0, 3.8, 1.7, 1.2, fill="#F8E2A0", color=None, name="つや")
    return d.finish()


def core_shell() -> Page:
    d = Drawing("chem-core-shell", "コアシェル粒子")
    d.oval(7, 7, 7, fill=_BLUE, color=_BLUE_EDGE, name="シェル")
    d.oval(7, 7, 4, fill=_GOLD, color=_GOLD_EDGE, name="コア")
    return d.finish()


def supported_catalyst() -> Page:
    d = Drawing("chem-catalyst", "担持触媒")
    for x, y, r in ((3.6, 3.4, 1.7), (9.2, 2.6, 2.0), (14.8, 3.2, 1.5), (19.6, 3.0, 1.9)):
        d.oval(x, y, r, fill=_GOLD, color=_GOLD_EDGE, pt=0.6, name="金属の粒子")
    d.path([*corner(0, 5.4), (4, 4.4), (9, 4.2), (14, 4.4), (19, 4.4), *corner(23, 5.2), *corner(23, 11), *corner(0, 11)], closed=True,
           fill="#C9D0D6", color=INK, name="担体")
    return d.finish()


def porous() -> Page:
    d = Drawing("chem-porous", "多孔質")
    d.rect(0, 0, 18, 14, fill="#C7B9DC", color="#7A66A0", radius=1.2, name="骨格")
    step, r = 4.2, 1.5
    for row in range(3):
        for column in range(4 if row % 2 == 0 else 3):
            x = 2.7 + column * step + (step / 2 if row % 2 else 0)
            d.oval(x, 2.9 + row * 4.1, r, fill="#FFFFFF", color="#7A66A0", pt=0.6, name="孔")
    return d.finish()


def graphene() -> Page:
    d = Drawing("chem-graphene", "グラフェン")
    side = 2.4
    wide, high = side * math.sqrt(3), side * 1.5
    seen: set[tuple[tuple[int, int], ...]] = set()
    dots: dict[tuple[int, int], tuple[float, float]] = {}
    for row in range(4):
        for column in range(5):
            points = ring(6, -90, side, (column * wide + (wide / 2 if row % 2 else 0), row * high))
            keys = [(round(x * 100), round(y * 100)) for x, y in points]
            dots.update(zip(keys, points, strict=True))
            for i in range(6):
                edge = tuple(sorted((keys[i], keys[(i + 1) % 6])))
                if edge not in seen:
                    seen.add(edge)
                    d.line(*points[i], *points[(i + 1) % 6], color="#4A4F55", pt=0.9, name="結合")
    for x, y in dots.values():
        d.oval(x, y, 0.5, fill="#4A4F55", color=None, name="炭素")
    return d.finish()


def cubic_lattice() -> Page:
    d = Drawing("chem-lattice", "立方格子")
    size, dx, dy = 10.0, 4.0, -3.4
    front = [(0.0, 0.0), (size, 0.0), (size, size), (0.0, size)]
    back = [(x + dx, y + dy) for x, y in front]
    for i in range(4):
        hidden = i in (2, 3)
        a, b = back[i], back[(i + 1) % 4]
        d.path([a, b], color="#9AA5AE" if hidden else INK, pt=0.7, dash="dash" if hidden else "solid", name="辺")
    d.path([front[3], back[3]], color="#9AA5AE", pt=0.7, dash="dash", name="辺")
    d.oval(*back[3], 1.2, fill=_BLUE, color=_BLUE_EDGE, pt=0.6, name="原子")
    for i in range(3):
        d.line(*front[i], *back[i], color=INK, pt=0.7, name="辺")
        d.oval(*back[i], 1.2, fill=_BLUE, color=_BLUE_EDGE, pt=0.6, name="原子")
    d.path(corners(*front), closed=True, color=INK, pt=0.7, name="辺")
    for at in front:
        d.oval(*at, 1.4, fill=_BLUE, color=_BLUE_EDGE, pt=0.6, name="原子")
    return d.finish()


def layered() -> Page:
    d = Drawing("chem-layered", "層状の構造")
    for row in range(3):
        y = row * 5.0
        d.shape(corners((3, y), (21, y), (18, y + 2.6), (0, y + 2.6)), "#A9CBE6", color=_BLUE_EDGE, pt=0.7, name="層")
        if row < 2:
            for i in range(5):
                d.oval(3.2 + i * 3.6, y + 3.8, 0.75, fill="#E58A3C", color="#A85A1B", pt=0.5, name="層の間のイオン")
    return d.finish()


def polymer() -> Page:
    d = Drawing("chem-polymer", "高分子の鎖")
    d.path([(0, 6), (2, 2), (5, 1.4), (6.4, 4.6), (5, 8), (7.6, 10), (11, 8), (11.4, 4), (14, 1.6), (17, 3),
            (16.6, 6.6), (18.6, 9.2), (22, 7.6)], color="#3C8D6E", pt=2.0, name="鎖")
    return d.finish()


def _lipid(d: Drawing, x: float, y: float, ux: float, uy: float, tail: float, head: float = 1.1) -> None:
    """頭が (x, y)、(ux, uy) の向きに2本の尾。"""
    for side in (-0.45, 0.45):
        nx, ny = -uy * side, ux * side
        start, wave = head * 0.8, 0.35 if side > 0 else -0.35
        points = [
            (x + ux * (start + tail * t) + nx + -uy * wave * w, y + uy * (start + tail * t) + ny + ux * wave * w)
            for t, w in ((0, 0), (0.33, 1), (0.66, -1), (1, 0))
        ]
        d.path(points, color=_TAIL, pt=0.8, name="尾")
    d.oval(x, y, head, fill="#5C9BD1", color=_BLUE_EDGE, pt=0.6, name="頭")


def micelle() -> Page:
    d = Drawing("chem-micelle", "ミセル")
    for i in range(16):
        a = math.radians(360 * i / 16)
        _lipid(d, 8.5 * math.cos(a), 8.5 * math.sin(a), -math.cos(a), -math.sin(a), 5.2)
    return d.finish()


def bilayer() -> Page:
    d = Drawing("chem-bilayer", "脂質二重膜")
    for i in range(9):
        _lipid(d, i * 2.5, 0, 0, 1, 4.6)
        _lipid(d, i * 2.5, 11.6, 0, -1, 4.6)
    return d.finish()


def thin_film() -> Page:
    d = Drawing("chem-film", "基板と薄膜")
    for y, high, front, top, side, name in (
        (5.0, 5.0, "#C9D0D6", "#DDE2E6", "#AEB7BE", "基板"), (3.4, 1.6, "#8E7CC3", "#AFA0D9", "#6F5DA6", "薄膜"),
    ):
        d.shape(corners((0, y), (18, y), (18, y + high), (0, y + high)), front, color=INK, pt=0.6, name=name)
        d.shape(corners((0, y), (5, y - 3.4), (23, y - 3.4), (18, y)), top, color=INK, pt=0.6, name=name)
        d.shape(corners((18, y), (23, y - 3.4), (23, y - 3.4 + high), (18, y + high)), side, color=INK, pt=0.6, name=name)
    return d.finish()


def equilibrium() -> Page:
    d = Drawing("chem-equilibrium", "平衡の矢印")
    d.path(corners((0, 0), (15, 0), (12.4, -1.7)), color=INK, pt=1.2, name="右向き")
    d.path(corners((15, 1.8), (0, 1.8), (2.6, 3.5)), color=INK, pt=1.2, name="左向き")
    return d.finish()


def resonance() -> Page:
    d = Drawing("chem-resonance", "共鳴の矢印")
    d.line(0, 0, 15, 0, color=INK, pt=1.2, both=True, name="共鳴")
    return d.finish()


def reaction() -> Page:
    d = Drawing("chem-reaction", "反応の矢印")
    d.label(10, -2.6, "条件", pt=8)
    d.line(0, 0, 20, 0, color=INK, pt=1.2, head=True, name="反応")
    return d.finish()


def light() -> Page:
    d = Drawing("chem-light", "光")
    d.path([(i * 0.75, math.sin(math.pi * i / 2) * 1.5) for i in range(17)], color="#E0A91B", pt=1.4, name="光")
    d.line(12, 0, 15.4, 0, color="#E0A91B", pt=1.4, head=True, name="光")
    d.label(7, -4, "hν", pt=9)
    return d.finish()


def _ion(part_id: str, name: str, label: str, raised: str, fill: str, edge: str) -> Page:
    d = Drawing(part_id, name)
    d.oval(3, 3, 3, fill=fill, color=edge, pt=0.7, label=label, raised=raised, label_pt=11, name=name)
    return d.finish()


def electron() -> Page:
    return _ion("chem-electron", "電子", "e", "−", "#4E5A65", INK)


def cation() -> Page:
    return _ion("chem-cation", "陽イオン", "+", "", "#D9463B", "#9C2E25")


def anion() -> Page:
    return _ion("chem-anion", "陰イオン", "−", "", "#3F6FD1", "#294C96")


def electron_flow() -> Page:
    d = Drawing("chem-transfer", "電子の移動")
    d.path(arc(8, 7, 8, 200, 330, 6), color=INK, pt=1.2, name="電子の移動")
    d.line(14.93, 4.0, 15.9, 6.2, color=INK, pt=1.2, head=True, name="電子の移動")
    d.label(8, -1.4, "e", raised="−", pt=9)
    return d.finish()


PARTS = (
    nanoparticle, core_shell, supported_catalyst, porous, graphene, cubic_lattice, layered, polymer, micelle, bilayer, thin_film,
    reaction, equilibrium, resonance, electron_flow, light, electron, cation, anion,
)
