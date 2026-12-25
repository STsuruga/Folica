"""theme.py の配色定義が mockup/template.html と一致し、暗色でもページが白であることを検証する。"""

from __future__ import annotations

import dataclasses
import re
from pathlib import Path

import pytest

from folica.ui.theme import (
    DARK_PALETTE,
    LIGHT_PALETTE,
    ThemePalette,
    apply_theme,
    build_stylesheet,
    get_palette,
)

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE_HTML = ROOT / "docs" / "mockup" / "template.html"

_CSS_TO_FIELD = {
    "bg": "bg",
    "surface": "surface",
    "surface2": "surface2",
    "chrome": "chrome",
    "border": "border",
    "strong": "strong",
    "text": "text",
    "sub": "sub",
    "muted": "muted",
    "accent": "accent",
    "on": "on_accent",
    "soft": "soft",
    "warn": "warn",
    "danger": "danger",
    "sel": "selection",
}


def _normalize_hex(value: str) -> str:
    raw = value.strip().lstrip("#").upper()
    if len(raw) == 3:
        raw = "".join(ch * 2 for ch in raw)
    return f"#{raw}"


def _parse_template_vars(selector_pattern: str) -> dict[str, str]:
    html = TEMPLATE_HTML.read_text(encoding="utf-8")
    match = re.search(selector_pattern + r"\s*\{([^}]+)\}", html)
    assert match is not None, f"template.html に {selector_pattern} が見つかりません"
    return {
        name: _normalize_hex(val)
        for name, val in re.findall(r"--([a-z0-9]+)\s*:\s*(#[0-9a-fA-F]{3,6})", match.group(1))
    }


def _assert_palette_matches(palette: ThemePalette, css_vars: dict[str, str]) -> None:
    assert set(_CSS_TO_FIELD) <= set(css_vars)
    for css_name, field_name in _CSS_TO_FIELD.items():
        actual = _normalize_hex(getattr(palette, field_name))
        expected = css_vars[css_name]
        assert actual == expected, f"{palette.name}.{field_name}: {actual} != {expected} (--{css_name})"


def test_light_palette_matches_template() -> None:
    light_vars = _parse_template_vars(r":root")
    _assert_palette_matches(LIGHT_PALETTE, light_vars)
    assert _normalize_hex(LIGHT_PALETTE.page_bg) == "#FFFFFF"


def test_dark_palette_matches_template() -> None:
    light_vars = _parse_template_vars(r":root")
    dark_vars = {**light_vars, **_parse_template_vars(r"\[data-dark\]")}
    _assert_palette_matches(DARK_PALETTE, dark_vars)
    assert _normalize_hex(DARK_PALETTE.page_bg) == "#FFFFFF"


def test_page_placeholder_is_white_in_dark_stylesheet() -> None:
    assert DARK_PALETTE.page_bg == "#FFFFFF"
    stylesheet = build_stylesheet(DARK_PALETTE)
    match = re.search(r"QFrame#pagePlaceholder\s*\{([^}]+)\}", stylesheet)
    assert match is not None, "#pagePlaceholder のスタイル定義が見つかりません"
    bg_match = re.search(r"background-color\s*:\s*(#[0-9a-fA-F]{3,6})", match.group(1))
    assert bg_match is not None, "#pagePlaceholder の background-color がありません"
    assert _normalize_hex(bg_match.group(1)) == "#FFFFFF"


def test_palette_is_frozen() -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        LIGHT_PALETTE.bg = "#000000"  # type: ignore[misc]


@pytest.mark.parametrize("bad_name", ["unknown", "", "sepia", "LIGHT"])
def test_get_palette_rejects_unknown_name(bad_name: str) -> None:
    with pytest.raises(ValueError):
        get_palette(bad_name)  # type: ignore[arg-type]


def test_apply_theme_switches_qapp_stylesheet(qapp) -> None:
    dark = apply_theme(qapp, "dark")
    assert dark == DARK_PALETTE
    dark_qss = qapp.styleSheet()
    assert DARK_PALETTE.bg in dark_qss
    assert DARK_PALETTE.chrome in dark_qss
    assert DARK_PALETTE.accent in dark_qss
    dark_page = re.search(r"QFrame#pagePlaceholder\s*\{([^}]+)\}", dark_qss)
    assert dark_page is not None and "#FFFFFF" in dark_page.group(1).upper()

    light = apply_theme(qapp, "light")
    assert light == LIGHT_PALETTE
    light_qss = qapp.styleSheet()
    assert LIGHT_PALETTE.bg in light_qss
    assert LIGHT_PALETTE.chrome in light_qss
    assert LIGHT_PALETTE.accent in light_qss


@pytest.mark.parametrize("name", ["light", "dark"])
def test_checked_indicator_uses_an_existing_image(name) -> None:
    match = re.search(r'QCheckBox::indicator:checked \{[^}]*url\("([^"]+)"\)', build_stylesheet(get_palette(name)))
    assert match is not None
    assert Path(match[1]).is_file()
