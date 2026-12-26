"""icons.py の全部の SVG 読み込み・高 DPI 描画・不正入力防御を検証する。"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QIcon

from folica.ui.icons import available_icons, load_icon, render_icon_pixmap

TABLER_ICONS = (
    "menu-2",
    "plus",
    "arrow-back-up",
    "arrow-forward-up",
    "device-floppy",
    "refresh",
    "copy",
    "file-export",
    "pointer",
    "chart-line",
    "typography",
    "puzzle",
    "sidebar",
    "chevron-down",
)

CUSTOM_ICONS = (
    "x",
    "minus",
    "trash",
    "pointer2",
    "arrow",
    "rect",
    "circle",
    "polygon",
    "curve",
    "photo",
    "crop",
    "pos",
    "size",
    "al",
    "ac",
    "ar",
    "at",
    "am",
    "ab",
    "dh",
    "dv",
    "sw",
    "sh",
    "eye",
    "eye-off",
    "lock",
    "lock-open",
)

EXPECTED_ICONS = tuple(sorted(TABLER_ICONS + CUSTOM_ICONS))


def _has_visible_pixels(pixmap) -> bool:
    image = pixmap.toImage()
    for y in range(image.height()):
        for x in range(image.width()):
            if image.pixelColor(x, y).alpha() > 0:
                return True
    return False


def _has_color_tinted_pixels(pixmap, target_hex: str) -> bool:
    target = QColor(target_hex)
    image = pixmap.toImage()
    for y in range(image.height()):
        for x in range(image.width()):
            px = image.pixelColor(x, y)
            if px.alpha() > 32:
                if (
                    abs(px.red() - target.red()) <= 8
                    and abs(px.green() - target.green()) <= 8
                    and abs(px.blue() - target.blue()) <= 8
                ):
                    return True
    return False


def test_available_icons_contains_all() -> None:
    assert len(TABLER_ICONS) == 14
    assert len(CUSTOM_ICONS) == 27
    actual = available_icons()
    assert len(actual) == 41
    assert tuple(actual) == EXPECTED_ICONS


@pytest.mark.parametrize("dpr", [1.0, 1.5, 2.0])
@pytest.mark.parametrize("name", EXPECTED_ICONS)
def test_render_icon_pixmap_all_icons_and_dprs(qapp, name: str, dpr: float) -> None:
    color = "#0F4C5C"
    pixmap = render_icon_pixmap(name, size=20, color=color, dpr=dpr)
    expected_px = round(20 * dpr)
    assert not pixmap.isNull()
    assert pixmap.width() == expected_px
    assert pixmap.height() == expected_px
    assert pixmap.devicePixelRatio() == pytest.approx(dpr)
    assert _has_visible_pixels(pixmap), f"{name} (dpr={dpr}) が完全に透明です"
    assert _has_color_tinted_pixels(pixmap, color), f"{name} (dpr={dpr}) に指定色 {color} が反映されていません"


def test_render_icon_pixmap_applies_color_replacement(qapp) -> None:
    teal = render_icon_pixmap("rect", size=20, color="#0F4C5C", dpr=1.0).toImage()
    red = render_icon_pixmap("rect", size=20, color="#B93A30", dpr=1.0).toImage()
    assert teal != red


@pytest.mark.parametrize("name", EXPECTED_ICONS)
def test_load_icon_returns_non_empty_qicon(qapp, name: str) -> None:
    icon = load_icon(name, size=20, color="#0F4C5C")
    assert not icon.isNull()
    sizes = icon.availableSizes()
    assert sizes
    rendered = icon.pixmap(QSize(20, 20))
    assert not rendered.isNull()


@pytest.mark.parametrize(
    "bad_name",
    ["", "does-not-exist", "../__init__", "../../ui/icons", "..\\__init__", "sub/../menu-2"],
)
def test_render_icon_pixmap_rejects_missing_or_traversal(qapp, bad_name: str) -> None:
    with pytest.raises(FileNotFoundError):
        render_icon_pixmap(bad_name)


@pytest.mark.parametrize(
    ("size", "dpr"),
    [
        (0, 1.0),
        (-20, 1.0),
        (20, 0.0),
        (20, -1.5),
        (20, float("nan")),
        (20, float("inf")),
        (20, float("-inf")),
    ],
)
def test_render_icon_pixmap_rejects_invalid_size_or_dpr(qapp, size: int, dpr: float) -> None:
    with pytest.raises(ValueError):
        render_icon_pixmap("rect", size=size, dpr=dpr)


def test_disabled_icon_uses_the_given_color(qapp) -> None:
    icon = load_icon("plus", size=20, color="#FFFFFF", dpr=1.0, disabled_color="#373E46")
    disabled = icon.pixmap(20, 20, QIcon.Mode.Disabled).toImage()
    expected = render_icon_pixmap("plus", size=20, color="#373E46", dpr=1.0).toImage()
    assert disabled.convertToFormat(expected.format()) == expected
