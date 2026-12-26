"""ガラス器具。"""

from __future__ import annotations

import math

from folica.model.document import Page

from .kit import DARK_METAL, GLASS, INK, LIQUID, Drawing, arc, corner, corners

_THIN = 0.5
_CORK = "#D9B98C"


def _marks(d: Drawing, x: float, top: float, bottom: float, count: int, length: float = 1.6) -> None:
    for i in range(count):
        y = top + (bottom - top) * i / max(1, count - 1)
        d.line(x, y, x + (length if i % 2 == 0 else length * 0.6), y, pt=_THIN, name="目盛り")


def beaker() -> Page:
    d = Drawing("chem-beaker", "ビーカー")
    d.shape([*corner(0.3, 9), *corner(15.7, 9), *arc(14, 16.3, 1.7, 0, 90), *arc(2, 16.3, 1.7, 90, 180)], LIQUID, name="液")
    d.path([*corner(-1.4, -0.6), *corner(0, 0.8), *arc(2, 16, 2, 180, 90), *arc(14, 16, 2, 90, 0), *corner(16, 0)], name="ガラス")
    d.line(-1.4, -0.6, 16, 0, name="口")
    _marks(d, 1.6, 6, 14, 5, 2.4)
    return d.finish()


def conical_flask() -> Page:
    d = Drawing("chem-conical", "三角フラスコ")
    d.shape([*corner(5.0, 11.5), *corner(13.0, 11.5), *corner(16.6, 18.6), *arc(15.4, 19.0, 1.2, 0, 90),
             *arc(2.6, 19.0, 1.2, 90, 180), *corner(1.4, 18.6)], LIQUID, name="液")
    d.path([*corner(6.6, 0), *corner(6.6, 7), *corner(1.2, 18.2), *arc(2.7, 19, 1.6, 200, 90), *arc(15.3, 19, 1.6, 90, -20),
            *corner(16.8, 18.2), *corner(11.4, 7), *corner(11.4, 0)], name="ガラス")
    d.rect(6.0, -0.9, 6.0, 1.1, radius=0.5, name="口")
    return d.finish()


def _bulb(d: Drawing, cx: float, cy: float, r: float, half_neck: float, top: float, level: float) -> None:
    """丸い胴と首。level は、真ん中から液面までの下向きの長さ。"""
    side = math.degrees(math.asin(level / r))
    d.shape(arc(cx, cy, r - 0.15, side, 180 - side), LIQUID, name="液")
    open_at = math.degrees(math.asin(half_neck / r))
    d.path([*corner(cx + half_neck, top), *arc(cx, cy, r, -90 + open_at, 270 - open_at), *corner(cx - half_neck, top)], name="ガラス")


def round_flask() -> Page:
    d = Drawing("chem-round", "丸底フラスコ")
    _bulb(d, 8, 15, 8, 2, 0, 1.0)
    d.rect(5.4, -1.0, 5.2, 1.2, radius=0.5, name="口")
    return d.finish()


def three_neck_flask() -> Page:
    d = Drawing("chem-three-neck", "三口フラスコ")
    cx, cy, r = 10.0, 15.0, 8.5
    d.shape(arc(cx, cy, r - 0.15, 8, 172), LIQUID, name="液")
    points = []
    gap = math.degrees(math.asin(1.6 / r))
    for angle, reach in ((-45.0, 14.0), (-90.0, 14.5), (-135.0, 14.0)):  # 右の首から左の首へ
        ux, uy = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        ends = [(cx + ux * reach + s * 1.6 * -uy, cy + uy * reach + s * 1.6 * ux) for s in (1, -1)]
        points.append((angle, ends))
    right, middle, left = points
    d.path([*corner(*left[1][1]), *arc(cx, cy, r, left[0] - gap, right[0] + gap - 360), *corner(*right[1][0])], name="ガラス")
    d.path([*corner(*right[1][1]), *arc(cx, cy, r, right[0] - gap, middle[0] + gap), *corner(*middle[1][0])], name="ガラス")
    d.path([*corner(*middle[1][1]), *arc(cx, cy, r, middle[0] - gap, left[0] + gap), *corner(*left[1][0])], name="ガラス")
    for _angle, ends in points:
        d.line(*ends[0], *ends[1], pt=1.6, name="口")
    return d.finish()


def volumetric_flask() -> Page:
    d = Drawing("chem-volumetric", "メスフラスコ")
    cx, cy, r, half = 7.0, 21.0, 6.6, 1.0
    level = 9.0
    side = math.degrees(math.asin(half / r))
    d.shape([*corner(cx - half, level), *corner(cx + half, level), *arc(cx, cy, r - 0.1, -90 + side, 52),
             *arc(cx, cy, r - 0.1, 128, 270 - side)], LIQUID, name="液")
    d.path([*corner(cx + half, 1), *arc(cx, cy, r, -90 + side, 52), *arc(cx, cy, r, 128, 270 - side), *corner(cx - half, 1)], name="ガラス")
    d.line(cx - half - 0.6, level, cx + half + 0.6, level, color="#C0392B", pt=0.7, name="標線")
    d.shape(corners((cx - 1.4, -1.6), (cx + 1.4, -1.6), (cx + 1.0, 1.4), (cx - 1.0, 1.4)), "#E8EDF1", color=GLASS, name="栓")
    return d.finish()


def cylinder() -> Page:
    d = Drawing("chem-cylinder", "メスシリンダー")
    d.rect(0.1, 9, 5.8, 14.9, fill=LIQUID, color=None, name="液")
    d.path(corners((-1.0, -0.7), (0, 0.6), (0, 24), (6, 24), (6, 0)), name="ガラス")
    d.line(-1.0, -0.7, 6, 0, name="口")
    d.shape(corners((1.6, 24), (4.4, 24), (7.4, 25.6), (-1.4, 25.6)), "#E8EDF1", color=GLASS, name="台")
    _marks(d, 0.6, 4, 21, 11, 2.4)
    return d.finish()


def test_tube() -> Page:
    d = Drawing("chem-test-tube", "試験管")
    d.shape([*corner(0.1, 9), *corner(4.9, 9), *arc(2.5, 19.5, 2.4, 0, 180)], LIQUID, name="液")
    d.path([*corner(5, 0), *arc(2.5, 19.5, 2.5, 0, 180), *corner(0, 0)], name="ガラス")
    d.rect(-0.6, -0.8, 6.2, 1.0, radius=0.5, name="口")
    return d.finish()


def vial() -> Page:
    d = Drawing("chem-vial", "バイアル瓶")
    d.rect(0.2, 9.5, 8.6, 8.3, fill=LIQUID, color=None, radius=0.8, name="液")
    d.path([*corner(2, 3.4), *corner(2, 4.4), (0.7, 5.0), *corner(0, 6.4), *arc(1, 17, 1, 180, 90), *arc(8, 17, 1, 90, 0),
            *corner(9, 6.4), (8.3, 5.0), *corner(7, 4.4), *corner(7, 3.4)], name="ガラス")
    d.rect(1.2, 0, 6.6, 3.4, fill="#4E5A65", color=INK, radius=0.5, name="ふた")
    return d.finish()


def centrifuge_tube() -> Page:
    d = Drawing("chem-centrifuge", "遠心管")
    d.shape(corners((0.1, 8), (5.9, 8), (5.9, 16), (3.7, 21.9), (2.3, 21.9), (0.1, 16)), LIQUID, name="液")
    d.shape(corners((1.0, 18.4), (5.0, 18.4), (3.7, 21.9), (2.3, 21.9)), "#B5793A", name="沈殿")
    d.path(corners((0, 3), (0, 16), (2.2, 22), (3.8, 22), (6, 16), (6, 3)), name="管")
    d.rect(-0.7, 0, 7.4, 3, fill="#3F7FBF", color="#2C5F92", radius=0.4, name="ふた")
    return d.finish()


def _stopcock(d: Drawing, cx: float, cy: float) -> None:
    d.rect(cx - 1.3, cy - 0.9, 2.6, 1.8, fill="#E8EDF1", radius=0.4, name="コック")
    d.rect(cx + 1.3, cy - 0.35, 1.8, 0.7, fill=DARK_METAL, color=INK, pt=_THIN, name="つまみ")
    d.rect(cx + 3.1, cy - 1.3, 0.8, 2.6, fill=DARK_METAL, color=INK, pt=_THIN, radius=0.3, name="つまみ")


def separating_funnel() -> Page:
    d = Drawing("chem-separating", "分液漏斗")
    d.shape([*corner(0.9, 9.4), *corner(11.1, 9.4), (10.6, 11.2), (9.2, 14), *corner(8.3, 15.4), *corner(3.7, 15.4), (2.8, 14),
             (1.4, 11.2)], "#F5E3A8", name="上の層")
    d.shape(corners((3.7, 15.4), (8.3, 15.4), (6.6, 19), (5.4, 19)), LIQUID, name="下の層")
    d.path([*corner(4.8, 1.6), *corner(4.8, 3), (2.2, 4.4), (0.6, 7.5), (1.4, 11.2), (3.2, 14.6), *corner(5.3, 19),
            *corner(5.3, 25.5)], name="ガラス")
    d.path([*corner(7.2, 1.6), *corner(7.2, 3), (9.8, 4.4), (11.4, 7.5), (10.6, 11.2), (8.8, 14.6), *corner(6.7, 19),
            *corner(6.7, 26.6), *corner(5.3, 25.5)], name="ガラス")
    d.shape(corners((4.4, -0.4), (7.6, -0.4), (7.0, 2.2), (5.0, 2.2)), "#E8EDF1", color=GLASS, name="栓")
    _stopcock(d, 6, 20.6)
    return d.finish()


def funnel() -> Page:
    d = Drawing("chem-funnel", "漏斗")
    d.path(corners((0, 0), (6.1, 8), (6.1, 16.5), (7.9, 15.2), (7.9, 8), (14, 0)), closed=True, fill="#EEF4F8", name="ガラス")
    d.path(corners((1.7, 0.9), (7, 7.8), (12.3, 0.9)), pt=_THIN, color="#A8B4BD", name="ろ紙")
    return d.finish()


def burette() -> Page:
    d = Drawing("chem-burette", "ビュレット")
    d.rect(0.1, 5, 2.8, 23, fill=LIQUID, color=None, name="液")
    d.path(corners((0, 0), (0, 28), (1.0, 29.6), (1.0, 31)), name="ガラス")
    d.path(corners((3, 0), (3, 28), (2.0, 29.6), (2.0, 31)), name="ガラス")
    _marks(d, 0.2, 2, 27, 21, 1.6)
    _stopcock(d, 1.5, 31.8)
    d.path(corners((1.0, 32.7), (1.2, 36), (1.8, 36), (2.0, 32.7)), name="先")
    return d.finish()


def dropper() -> Page:
    d = Drawing("chem-dropper", "スポイト")
    d.rect(1.15, 14.5, 1.7, 4.5, fill=LIQUID, color=None, name="液")
    d.shape([*corner(0.9, 6), (0.2, 4), (0.4, 1.4), (2, 0), (3.6, 1.4), (3.8, 4), *corner(3.1, 6)], "#D9685C", color="#A8473D", name="ゴム")
    d.path(corners((1.0, 6), (1.0, 19), (1.7, 22), (1.7, 25), (2.3, 25), (2.3, 22), (3.0, 19), (3.0, 6)), name="ガラス")
    return d.finish()


def condenser() -> Page:
    d = Drawing("chem-condenser", "冷却管")
    d.path([*corner(1.9, 4), (0.6, 4.4), *corner(0, 5.6), *corner(0, 22.4), (0.6, 23.6), *corner(1.9, 24), *corner(4.1, 24), (5.4, 23.6),
            *corner(6, 22.4), *corner(6, 5.6), (5.4, 4.4), *corner(4.1, 4)], closed=True, fill="#D9ECF7", name="外の管")
    d.shape(corners((1.9, 0), (4.1, 0), (4.1, 28), (1.9, 28)), "#FFFFFF", color=GLASS, name="中の管")
    for x, y, out in ((6.0, 7.5, 2.6), (0.0, 20.5, -2.6)):
        d.shape(corners((x, y - 0.8), (x + out, y - 0.8), (x + out, y + 0.8), (x, y + 0.8)), "#D9ECF7", color=GLASS, name="水の口")
    d.rect(1.3, -0.9, 3.4, 1.0, radius=0.4, fill="#FFFFFF", name="口")
    d.shape(corners((1.6, 26.2), (4.4, 26.2), (4.0, 29.4), (2.0, 29.4)), "#E8EDF1", color=GLASS, name="すり")
    return d.finish()


def petri_dish() -> Page:
    d = Drawing("chem-petri", "シャーレ")
    d.shape([*arc(9, 4.4, 8.4, 0, 180, 2.6), *arc(9, 4.4, 8.4, 180, 360, 2.6)], "#F2E2B6", name="培地")
    d.path([*corner(0, 2.8), *corner(0, 4.6), *arc(9, 4.6, 9, 180, 0, 3.0), *corner(18, 2.8)], name="ガラス")
    d.oval(9, 2.8, 9, 2.8, name="ふち")
    return d.finish()


PARTS = (
    beaker, conical_flask, round_flask, three_neck_flask, volumetric_flask, cylinder, test_tube, vial, centrifuge_tube,
    separating_funnel, funnel, burette, dropper, condenser, petri_dish,
)
