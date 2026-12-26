"""分子の部品が、化学として正しいか。線と玉の数・角度を数える。"""

from __future__ import annotations

import math
from collections import Counter

import pytest

from folica.model.document import Arrow, Box, Page
from folica.parts import molecules

RINGS = {  # 原子ごとの、結合の数の和(水素は描かない)
    "benzene": (6, 3), "naphthalene": (10, 5), "cyclohexane": (6, 0), "pyridine": (6, 3), "thiophene": (5, 2),
}


def _lines(page: Page) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    return [((i.x1, i.y1), (i.x2, i.y2)) for i in page.items if isinstance(i, Arrow)]


@pytest.mark.parametrize("name", RINGS)
def test_double_bonds_of_rings(name: str) -> None:
    atoms, doubles = RINGS[name]
    rings = 2 if name == "naphthalene" else 1
    lines = _lines(getattr(molecules, name)())
    assert len(lines) == atoms + rings - 1 + doubles


@pytest.mark.parametrize("name", ["benzene", "naphthalene"])
def test_every_carbon_has_exactly_one_double_bond(name: str) -> None:
    lines = sorted(_lines(getattr(molecules, name)()), key=lambda s: -math.dist(*s))
    count, doubles = RINGS[name]
    whole, short = lines[: len(lines) - doubles], lines[len(lines) - doubles:]
    atoms = Counter()
    for line in short:  # 内側の線に、いちばん近い結合が二重
        middle = tuple((a + b) / 2 for a, b in zip(*line, strict=True))
        near = min(whole, key=lambda s: math.dist(middle, tuple((a + b) / 2 for a, b in zip(*s, strict=True))))
        atoms.update((round(x, 3), round(y, 3)) for x, y in near)
    assert len(atoms) == count and set(atoms.values()) == {1}


def _atoms(page: Page) -> list[tuple[str, tuple[float, float]]]:
    return [(i.name, (i.x + i.w / 2, i.y + i.h / 2)) for i in page.items if isinstance(i, Box)]


@pytest.mark.parametrize("name, formula, bonds", [
    ("water", {"O": 1, "H": 2}, 2), ("carbon_dioxide", {"C": 1, "O": 2}, 4), ("ammonia", {"N": 1, "H": 3}, 3),
    ("methane", {"C": 1, "H": 4}, 4), ("hydrogen", {"H": 2}, 1), ("oxygen", {"O": 2}, 2),
])
def test_small_molecules(name: str, formula: dict[str, int], bonds: int) -> None:
    page = getattr(molecules, name)()
    assert Counter(symbol for symbol, _at in _atoms(page)) == formula and len(_lines(page)) == bonds


def test_angles_of_water_and_carbon_dioxide() -> None:
    for name, center, expected in (("water", "O", 104.5), ("carbon_dioxide", "C", 180.0)):
        atoms = _atoms(getattr(molecules, name)())
        middle = next(at for symbol, at in atoms if symbol == center)
        first, second = (math.atan2(y - middle[1], x - middle[0]) for symbol, (x, y) in atoms if symbol != center)
        angle = abs(math.degrees(first - second)) % 360
        assert min(angle, 360 - angle) == pytest.approx(expected)
