"""実験の装置。"""

from __future__ import annotations

from folica.model.document import Page

from .kit import DARK_METAL, GLASS, INK, LIQUID, METAL, Drawing, arc, corner, corners

_PALE = "#EEF1F4"
_HOT = "#E8743B"


def stirrer() -> Page:
    d = Drawing("chem-stirrer", "ホットスターラー")
    d.rect(1, 0, 18, 1.6, fill=METAL, color=INK, radius=0.5, name="天板")
    d.shape(corners((1.8, 1.6), (18.2, 1.6), (20, 8.4), (0, 8.4)), _PALE, color=INK, name="本体")
    for cx, text in ((5.0, "加熱"), (15.0, "撹拌")):
        d.oval(cx, 5.2, 1.5, fill="#FFFFFF", color=INK, name=text)
        d.line(cx, 5.2, cx + 0.9, 4.2, color=INK, name="つまみ")
    d.rect(8.2, 4.1, 3.6, 2.1, fill="#CFE6C8", color=INK, pt=0.5, name="表示")
    return d.finish()


def stand() -> Page:
    d = Drawing("chem-stand", "スタンド")
    d.rect(1.2, 0, 0.9, 33, fill=METAL, color=INK, pt=0.5, name="棒")
    d.rect(0, 33, 16, 1.8, fill=DARK_METAL, color=INK, radius=0.4, name="台")
    d.rect(0.6, 8.6, 2.1, 2.2, fill=DARK_METAL, color=INK, pt=0.5, radius=0.3, name="留め具")
    d.rect(2.7, 9.3, 6.3, 0.8, fill=METAL, color=INK, pt=0.5, name="腕")
    d.path([*corner(9, 9.7), (10, 8), (12, 7.4), *corner(14.4, 7.8)], color=INK, pt=1.6, name="つかみ")
    d.path([*corner(9, 9.7), (10, 11.4), (12, 12), *corner(14.4, 11.6)], color=INK, pt=1.6, name="つかみ")
    return d.finish()


def gas_cylinder() -> Page:
    d = Drawing("chem-gas", "ガスボンベ")
    d.path([*corner(0, 28), *corner(0, 8), (0.5, 5.6), (2, 4.2), *corner(3, 3.8), *corner(5, 3.8), (6, 4.2), (7.5, 5.6), *corner(8, 8),
            *corner(8, 28)], closed=True, fill="#9AA7B1", color=INK, name="本体")
    d.rect(3, 1.6, 2, 2.2, fill=DARK_METAL, color=INK, pt=0.6, name="弁")
    d.rect(5, 2.1, 1.8, 0.9, fill=DARK_METAL, color=INK, pt=0.5, name="口")
    d.rect(1.8, 0.2, 4.4, 1.2, fill=METAL, color=INK, pt=0.6, radius=0.5, name="ハンドル")
    d.rect(0, 12, 8, 6, fill="#FFFFFF", color=INK, pt=0.6, name="札")
    d.label(4, 15, "Gas", pt=7)
    return d.finish()


def three_electrodes() -> Page:
    d = Drawing("chem-electrodes", "三電極セル")
    d.shape([*corner(0.2, 9), *corner(19.8, 9), *arc(18, 20.2, 1.7, 0, 90), *arc(2, 20.2, 1.7, 90, 180)], LIQUID, name="電解液")
    for cx in (4.0, 10.0, 16.0):
        d.line(cx, -2, cx, 6, color=INK, name="導線")
    d.rect(2.7, 6, 2.6, 10, fill="#4E5A65", color=INK, pt=0.6, name="作用極")
    d.rect(9.1, 5, 1.8, 10, fill="#FFFFFF", color=INK, pt=0.6, radius=0.6, name="参照極")
    d.rect(9.1, 13.4, 1.8, 1.6, fill="#D9B98C", color=INK, pt=0.6, name="液絡")
    d.rect(14.7, 6, 2.6, 10, fill=METAL, color=INK, pt=0.6, name="対極")
    d.path([*corner(0, 3), *arc(2, 20, 2, 180, 90), *arc(18, 20, 2, 90, 0), *corner(20, 3)], name="ガラス")
    d.rect(-0.8, 1.6, 21.6, 1.6, fill="#E8EDF1", name="ふた")
    for cx, text in ((4.0, "WE"), (10.0, "RE"), (16.0, "CE")):
        d.label(cx, -3.8, text)
    return d.finish()


def syringe() -> Page:
    d = Drawing("chem-syringe", "注射器")
    d.rect(8, 1.6, 9, 4.8, fill=LIQUID, color=None, name="液")
    d.rect(-6, 3.4, 13, 1.2, fill=_PALE, color=INK, pt=0.6, name="押し棒")
    d.rect(-7, 1.4, 1.0, 5.2, fill=_PALE, color=INK, pt=0.6, name="押し手")
    d.rect(7, 1.6, 1.4, 4.8, fill="#4E5A65", color=INK, pt=0.5, name="ゴム")
    d.rect(0, 1.5, 17, 5, name="筒")
    d.rect(-0.5, 0, 1.0, 8, fill=_PALE, name="つば")
    d.shape(corners((17, 3.2), (19.4, 3.5), (19.4, 4.5), (17, 4.8)), "#5C9BD1", color=INK, pt=0.5, name="針の元")
    d.line(19.4, 4, 28, 4, color=INK, pt=0.8, name="針")
    for i in range(6):
        d.line(9.4 + i * 1.3, 1.6, 9.4 + i * 1.3, 3.0 if i % 2 == 0 else 2.4, pt=0.5, name="目盛り")
    return d.finish()


def autoclave() -> Page:
    d = Drawing("chem-autoclave", "水熱合成の容器")
    d.rect(0, 4.4, 14, 17, fill=METAL, color=INK, radius=0.8, name="外の容器")
    d.rect(2.4, 5.2, 9.2, 13.8, fill="#FFFFFF", color=INK, pt=0.6, radius=0.6, name="中の容器")
    d.rect(3.6, 10.4, 6.8, 7.4, fill=LIQUID, color=GLASS, pt=0.5, name="液")
    d.rect(3.6, 6.4, 6.8, 4.0, fill="#F6F8FA", color=GLASS, pt=0.5, name="空き")
    d.rect(-0.8, 1.2, 15.6, 4.2, fill=DARK_METAL, color=INK, radius=0.6, name="ふた")
    d.rect(4.8, -0.4, 4.4, 1.6, fill=METAL, color=INK, pt=0.6, radius=0.3, name="ねじ")
    return d.finish()


def crucible() -> Page:
    d = Drawing("chem-crucible", "るつぼ")
    d.shape(corners((0, 3), (12, 3), (9.4, 12), (2.6, 12)), "#F4F1EA", color=INK, name="本体")
    d.path([*corner(-0.8, 3), (1.2, 1.4), (6, 0.6), (10.8, 1.4), *corner(12.8, 3)], closed=True, fill="#E6E0D3", color=INK, name="ふた")
    d.rect(5.1, -0.8, 1.8, 1.4, fill="#E6E0D3", color=INK, pt=0.6, radius=0.5, name="つまみ")
    return d.finish()


def tube_furnace() -> Page:
    d = Drawing("chem-furnace", "管状炉")
    d.rect(6, 0, 22, 13, fill=_PALE, color=INK, radius=1.0, name="本体")
    d.rect(8, 3.6, 18, 5.8, fill="#F9D9C3", color=_HOT, pt=0.6, name="加熱部")
    for i in range(6):
        for y in (2.6, 10.4):
            d.oval(10 + i * 2.8, y, 0.55, fill=_HOT, color=None, name="ヒーター")
    d.rect(0, 5, 34, 3, fill="#FFFFFF", name="管")
    d.shape(corners((14.4, 6.6), (19.6, 6.6), (19.0, 7.8), (15.0, 7.8)), "#E6E0D3", color=INK, pt=0.5, name="ボート")
    d.shape([*corner(15.2, 6.6), (16, 6.0), (17, 5.8), (18, 6.0), *corner(18.8, 6.6)], "#6B7BB5", name="試料")
    for x in (-0.6, 33.0):
        d.rect(x, 4.2, 1.6, 4.6, fill=METAL, color=INK, pt=0.6, name="栓")
    d.line(-7, 6.5, -1.2, 6.5, color=INK, head=True, name="ガスの入口")
    d.line(35.2, 6.5, 41, 6.5, color=INK, head=True, name="ガスの出口")
    return d.finish()


def balance() -> Page:
    d = Drawing("chem-balance", "電子天秤")
    d.rect(2, 0, 14, 11, fill="#F3F8FB", name="風よけ")
    d.line(9, 0, 9, 11, pt=0.5, name="風よけ")
    d.rect(5, 8.6, 8, 0.8, fill=METAL, color=INK, pt=0.6, radius=0.3, name="皿")
    d.rect(8.5, 9.4, 1, 1.6, fill=METAL, color=INK, pt=0.5, name="軸")
    d.shape(corners((0.8, 11), (17.2, 11), (18, 16.4), (0, 16.4)), _PALE, color=INK, name="本体")
    d.rect(4.6, 12.2, 8.8, 2.9, fill="#CFE6C8", color=INK, pt=0.5, name="表示")
    d.label(9, 13.65, "0.0000", pt=5.5)
    return d.finish()


def lamp() -> Page:
    d = Drawing("chem-lamp", "光源")
    d.rect(0, 1.5, 8, 7, fill="#4E5A65", color=INK, radius=0.8, name="本体")
    d.shape(corners((8, 2.6), (10.4, 1.2), (10.4, 8.8), (8, 7.4)), DARK_METAL, color=INK, name="口")
    d.shape(corners((10.8, 1.6), (20, -1.6), (20, 11.6), (10.8, 8.4)), "#FFF1B8", name="光")
    for y1, y2 in ((3.4, 1.4), (5.0, 5.0), (6.6, 8.6)):
        d.line(11.6, y1, 18.8, y2, color="#E0A91B", head=True, name="光")
    return d.finish()


def cuvette() -> Page:
    d = Drawing("chem-cuvette", "測定用のセル")
    d.shape(corners((0.3, 6), (5.7, 6), (5.7, 16.6), (0.3, 16.6)), "#E9A7C4", name="液")
    d.shape(corners((6.1, 5.8), (8.3, 4.2), (8.3, 14.8), (6.1, 16.6)), "#D98AAE", name="液")
    d.path(corners((0, 2), (6, 2), (6, 17), (0, 17)), closed=True, name="ガラス")
    d.path(corners((0, 2), (2.5, 0), (8.5, 0), (6, 2)), closed=True, name="ガラス")
    d.path(corners((8.5, 0), (8.5, 15), (6, 17)), name="ガラス")
    return d.finish()


def oil_bath() -> Page:
    d = Drawing("chem-bath", "オイルバス")
    d.shape([*corner(0.3, 3.6), *corner(21.7, 3.6), *arc(20, 9, 1.7, 0, 90), *arc(2, 9, 1.7, 90, 180)], "#F3D98B", name="油")
    d.path([*corner(-1, 0), *corner(0, 0), *arc(2, 9, 2, 180, 90), *arc(20, 9, 2, 90, 0), *corner(22, 0), *corner(23, 0)],
           color=INK, pt=1.2, name="容器")
    d.path([*corner(4, 8.6), (5.5, 7.6), (7, 8.6), (8.5, 9.6), (10, 8.6), (11.5, 7.6), (13, 8.6),
            (14.5, 9.6), (16, 8.6), (17.2, 7.8), *corner(18, 8.4)], color=_HOT, pt=1.4, name="ヒーター")
    return d.finish()


def thermometer() -> Page:
    d = Drawing("chem-thermometer", "温度計")
    d.path([*arc(1.6, 1.6, 1.6, 180, 360), *corner(3.2, 19.7), *arc(1.6, 21.8, 2.6, -52, 232), *corner(0, 19.7)],
           closed=True, fill="#FFFFFF", name="ガラス")
    d.rect(1.1, 8, 1.0, 12.5, fill="#D6453A", color=None, name="液")
    d.oval(1.6, 21.8, 1.7, fill="#D6453A", color=None, name="液だめ")
    for i in range(9):
        d.line(3.2, 3 + i * 1.8, 5.0 if i % 2 == 0 else 4.3, 3 + i * 1.8, pt=0.5, name="目盛り")
    return d.finish()


def coin_cell() -> Page:
    d = Drawing("chem-coin", "コイン電池")
    layers = (("#AAB4BC", 20, 2.4, "ふた"), ("#8C979F", 8, 1.0, "ばね"), ("#C9D0D6", 15, 1.2, "スペーサー"), ("#6FA8DC", 15, 1.0, "負極"),
              ("#FFF6D6", 17, 0.9, "セパレーター"), ("#4E5A65", 14, 1.0, "正極"), ("#AAB4BC", 21, 2.6, "缶"))
    y = 0.0
    for color, wide, high, name in layers:
        d.rect(-wide / 2, y, wide, high, fill=color, color=INK, pt=0.6, radius=0.3, name=name)
        y += high + 1.3
    return d.finish()


def spin_coater() -> Page:
    d = Drawing("chem-spin", "スピンコート")
    d.oval(9, 9, 9, 2.6, fill=METAL, color=INK, name="台")
    d.shape(corners((9, 5.4), (16, 7.6), (9, 9.8), (2, 7.6)), "#DDEBF5", color=INK, name="基板")
    d.oval(9, 7.6, 3.2, 1.0, fill="#8E7CC3", color=None, name="液")
    d.path([*corner(9, 1.2), (8.3, 2.6), (9, 3.6), (9.7, 2.6), *corner(9, 1.2)],
           closed=True, fill="#8E7CC3", color="#6B5AA3", pt=0.5, name="しずく")
    d.rect(8.2, 11.6, 1.6, 4.4, fill=DARK_METAL, color=INK, pt=0.6, name="軸")
    d.path(arc(9, 14, 5, 160, 20, 1.8), color=INK, name="回る向き")
    d.line(13.3, 14.9, 13.9, 14.1, color=INK, head=True, name="回る向き")
    return d.finish()


PARTS = (
    stirrer, stand, gas_cylinder, three_electrodes, syringe, autoclave, crucible, tube_furnace, balance, lamp, cuvette, oil_bath,
    thermometer, coin_cell, spin_coater,
)
