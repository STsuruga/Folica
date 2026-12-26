"""Folica の配色定義とスタイルシート生成。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from PySide6.QtWidgets import QApplication

ThemeName = Literal["light", "dark"]


@dataclass(frozen=True)
class ThemePalette:
    """画面全体の配色。明るい配色でも暗い配色でもページ背景は白に固定する。"""

    name: ThemeName
    bg: str
    surface: str
    surface2: str
    chrome: str
    border: str
    strong: str
    text: str
    sub: str
    muted: str
    accent: str
    on_accent: str
    soft: str
    warn: str
    danger: str
    selection: str
    page_bg: str
    page_border: str


# docs/mockup/template.html 先頭の CSS 変数と一致させる
LIGHT_PALETTE = ThemePalette(
    name="light",
    bg="#F1F2F4",
    surface="#FFFFFF",
    surface2="#F3F5F7",
    chrome="#E4E7EA",
    border="#E0E3E6",
    strong="#CBD0D5",
    text="#191D1F",
    sub="#56606A",
    muted="#737C84",
    accent="#0F4C5C",
    on_accent="#FFFFFF",
    soft="#DDE9EC",
    warn="#FDF1D8",
    danger="#B93A30",
    selection="#2563EB",
    page_bg="#FFFFFF",
    page_border="#9AA3AB",
)

DARK_PALETTE = ThemePalette(
    name="dark",
    bg="#111417",
    surface="#181B1F",
    surface2="#1F2328",
    chrome="#0E1013",
    border="#272C32",
    strong="#373E46",
    text="#E6E9EC",
    sub="#A0A9B1",
    muted="#858F98",
    accent="#6FB6C6",
    on_accent="#0C0E11",
    soft="#20353B",
    warn="#3A3214",
    danger="#F1857C",
    selection="#2563EB",
    page_bg="#FFFFFF",
    page_border="#9AA3AB",
)

PALETTES: dict[ThemeName, ThemePalette] = {"light": LIGHT_PALETTE, "dark": DARK_PALETTE}


def get_palette(name: ThemeName) -> ThemePalette:
    """配色名に対応するパレットを返す。未定義なら ValueError。"""
    if name not in PALETTES:
        raise ValueError(f"未定義の配色です: {name}")
    return PALETTES[name]


def _adjust_brightness(hex_color: str, factor: float) -> str:
    """QSS には filter: brightness が無いため、ホバー色を計算で作る。"""
    raw = hex_color.lstrip("#")
    r = min(255, max(0, round(int(raw[0:2], 16) * factor)))
    g = min(255, max(0, round(int(raw[2:4], 16) * factor)))
    b = min(255, max(0, round(int(raw[4:6], 16) * factor)))
    return f"#{r:02X}{g:02X}{b:02X}"


_UI_ASSETS = Path(__file__).resolve().parent.parent / "assets" / "ui"


def build_stylesheet(palette: ThemePalette) -> str:
    """パレットからアプリケーション全体の QSS を生成する。"""
    p = palette
    accent_hover = _adjust_brightness(p.accent, 1.12)
    chevron_icon = (_UI_ASSETS / f"chevron-{'light' if p.on_accent == '#FFFFFF' else 'dark'}.svg").as_posix()
    check_icon = (_UI_ASSETS / f"check-on-{'light' if p.on_accent == '#FFFFFF' else 'dark'}.svg").as_posix()
    accent_pressed = _adjust_brightness(p.accent, 0.92)
    font_family = '"Segoe UI", "Yu Gothic UI", "Meiryo", sans-serif'

    return f"""
QWidget {{ font-family: {font_family}; color: {p.text}; }}
QMainWindow {{ background-color: {p.bg}; }}
QFrame#headerBar, QFrame#statusBarRow {{ background-color: {p.chrome}; border: none; }}
QFrame#toolRail, QScrollArea#toolRailScroll, QWidget#toolRailContent {{ background-color: {p.chrome}; border: none; }}
QAbstractScrollArea::corner {{ background: transparent; border: none; }}
QFrame#centerArea {{ background-color: {p.bg}; border: none; }}

QLabel#logoBadge {{
    background-color: {p.accent}; color: {p.on_accent};
    border-radius: 6px; font-size: 10pt; font-weight: 700;
}}
QLabel#appTitle {{ background: transparent; color: {p.text}; font-size: 10pt; font-weight: 700; }}
QLabel#fileNameLabel {{ background: transparent; color: {p.sub}; font-size: 9.5pt; }}
QLabel#toolGroupTitle {{ background: transparent; color: {p.muted}; font-size: 8pt; }}

QFrame#sheetList {{ background-color: {p.surface2}; border: none; border-right: 1px solid {p.border}; }}
QFrame#sheetList QWidget {{ background: transparent; }}
QScrollArea#tabScroll, QWidget#tabScrollContent {{ background: transparent; border: none; }}
QFrame#sheetActions {{ border: none; border-top: 1px solid {p.border}; }}
QLabel[role="sheetNumber"] {{ color: {p.muted}; font-size: 9pt; }}
QLabel[role="sheetThumb"] {{ background-color: {p.page_bg}; border: 1px solid {p.strong}; border-radius: 2px; }}
QFrame[role="sheetCard"][active="true"] QLabel[role="sheetNumber"] {{ color: {p.accent}; font-weight: 700; }}
QFrame[role="sheetCard"][active="true"] QLabel[role="sheetThumb"] {{ border: 2px solid {p.accent}; }}
QFrame[role="sheetCard"][focused="true"] QLabel[role="sheetThumb"] {{ border: 2px solid {p.selection}; }}
QFrame#sheetList QLabel[role="sheetNumber"][folded="true"] {{ border: 2px solid transparent; border-radius: 6px; }}
QFrame#sheetList QFrame[active="true"] QLabel[role="sheetNumber"][folded="true"] {{ background-color: {p.soft}; }}
QFrame#sheetList QLabel[role="sheetNumber"][folded="true"][focused="true"] {{ border-color: {p.selection}; }}
QFrame#sheetDropLine {{ background-color: {p.selection}; border: none; }}
QFrame#sheetList QFrame#sheetDropLine {{ background-color: {p.selection}; }}

QWidget#zoomBar {{ background: transparent; }}
QWidget#zoomBar QToolButton, QWidget#zoomBar QPushButton {{
    background-color: transparent; color: {p.sub}; border: none; border-radius: 6px; padding: 0px 4px; font-size: 9pt;
}}
QWidget#zoomBar QToolButton:hover, QWidget#zoomBar QPushButton:hover {{ background-color: {p.soft}; color: {p.text}; }}
QSlider {{ background: transparent; }}
QSlider::groove:horizontal {{ height: 4px; border-radius: 2px; background-color: {p.strong}; }}
QSlider::handle:horizontal {{ width: 12px; height: 12px; margin: -4px 0; border-radius: 6px; background-color: {p.accent}; }}
QSlider::handle:horizontal:focus {{ background-color: {p.selection}; }}
QSlider::handle:horizontal:disabled {{ background-color: {p.strong}; }}
QFrame#zoomPopup {{ background-color: {p.surface}; border: 1px solid {p.strong}; border-radius: 8px; }}
QPushButton[role="zoomChoice"] {{
    background-color: transparent; color: {p.text}; border: none; border-radius: 6px; padding: 0px 8px; text-align: left; font-size: 9pt;
}}
QPushButton[role="zoomChoice"]:hover {{ background-color: {p.surface2}; }}
QPushButton[role="zoomChoice"][active="true"] {{ background-color: {p.soft}; font-weight: 600; }}

QToolButton[role="icon"], QToolButton#menuButton, QToolButton#copyMenuButton {{
    background-color: transparent; color: {p.sub}; border: none; border-radius: 8px; padding: 0px;
}}
QToolButton[role="icon"]:hover, QToolButton#menuButton:hover, QToolButton#copyMenuButton:hover {{
    background-color: {p.soft};
}}
QToolButton[role="icon"]:disabled {{ background-color: transparent; }}

QPushButton[role="action"] {{
    background-color: {p.surface}; color: {p.text};
    border: 1px solid {p.strong}; border-radius: 8px; padding: 0px 10px; font-size: 9pt;
}}
QPushButton[role="action"]:hover {{ background-color: {p.soft}; }}
QPushButton[role="action"]:disabled {{ background-color: transparent; color: {p.muted}; border-color: {p.border}; }}
QPushButton[role="action"]:checked {{ background-color: {p.soft}; border-color: {p.accent}; }}
QPushButton[role="action"]:focus {{ border-color: {p.selection}; }}

QPushButton#exportButton, QPushButton[role="primary"] {{
    background-color: {p.accent}; color: {p.on_accent};
    border: 1px solid {p.accent}; border-radius: 8px; padding: 0px 12px; font-size: 9pt; font-weight: 600;
}}
QPushButton#exportButton:hover, QPushButton[role="primary"]:hover {{ background-color: {accent_hover}; border-color: {accent_hover}; }}
QPushButton#exportButton:pressed, QPushButton[role="primary"]:pressed {{
    background-color: {accent_pressed}; border-color: {accent_pressed};
}}
QPushButton#exportButton:focus, QPushButton[role="primary"]:focus {{ border-color: {p.selection}; }}

QFrame[orientation="verticalDivider"], QFrame[orientation="horizontalDivider"] {{
    background-color: {p.strong}; border: none;
}}

QToolButton[role="tool"] {{
    background-color: transparent; color: {p.sub}; border: none;
    border-radius: 8px; padding: 0px;
}}
QToolButton[role="tool"][open="true"] {{ background-color: {p.soft}; color: {p.text}; }}
QToolButton[role="tool"]:hover {{ background-color: {p.soft}; color: {p.text}; }}
QToolButton[role="tool"]:checked, QToolButton[role="tool"][active="true"], QToolButton[role="tool"][active="true"]:hover {{
    background-color: {p.accent}; color: {p.on_accent};
}}

QFrame#textBar {{ background-color: {p.surface}; border: 1px solid {p.strong}; border-radius: 10px; }}
QFrame#textBar QWidget {{ background: transparent; }}
QToolButton[role="textStyle"], QToolButton[role="textSymbol"] {{
    background-color: transparent; color: {p.text}; border: none; border-radius: 6px; font-size: 10pt;
}}
QToolButton[role="textStyle"] {{ min-height: 26px; padding: 0px 9px; }}
QToolButton[role="textSymbol"] {{ padding: 0px; font-size: 11pt; }}
QFrame#textBar QToolButton:hover {{ background-color: {p.soft}; }}
QFrame#textBar QToolButton:checked {{ background-color: {p.accent}; color: {p.on_accent}; }}

QFrame#canvasCard {{
    background-color: {p.surface}; border: none;
}}
QFrame#pageTabRow {{
    background-color: {p.surface}; border: none; border-bottom: 1px solid {p.border};
}}
QFrame#pageTabBadge {{ background-color: {p.soft}; border: none; border-radius: 8px; }}
QLabel#pageTabTitle {{ background: transparent; color: {p.text}; font-size: 9pt; font-weight: 600; }}
QLabel#pageSizeHint, QLabel#alignHint, QLabel[role="status"] {{
    background: transparent; color: {p.sub}; font-size: 8.5pt;
}}
QLabel#alignBasisLabel {{
    background-color: {p.surface2}; color: {p.text}; border-radius: 7px; padding: 3px 9px; font-size: 8.5pt;
}}
QPlainTextEdit {{ background-color: {p.surface2}; color: {p.text}; border: 1px solid {p.border}; border-radius: 6px; }}
QCheckBox {{ background: transparent; color: {p.sub}; font-size: 8.5pt; spacing: 5px; }}
QCheckBox::indicator {{ width: 13px; height: 13px; border: 1px solid {p.strong}; border-radius: 4px; background: {p.surface}; }}
QCheckBox::indicator:checked {{ background: {p.accent}; border-color: {p.accent}; image: url("{check_icon}"); }}
QCheckBox::indicator:focus {{ border-color: {p.accent}; }}
QFrame#alignBarRow {{ background-color: {p.surface}; border: none; border-bottom: 1px solid {p.border}; }}
QFrame#stageArea {{
    background-color: {p.surface2}; border: none;
}}
QFrame#pagePlaceholder {{
    background-color: {p.page_bg}; border: 1px solid {p.page_border}; border-radius: 0px;
}}

QFrame#partsPanel {{ background-color: {p.surface}; border: none; border-right: 1px solid {p.border}; }}
QListWidget#partList {{
    background-color: {p.surface2}; color: {p.text}; border: 1px solid {p.border}; border-radius: 8px; padding: 4px; font-size: 8.5pt;
}}
QListWidget#partList::item {{ border-radius: 6px; padding: 3px; }}
QListWidget#partList::item:hover, QListWidget#partList::item:selected {{ background-color: {p.soft}; color: {p.text}; }}

QFrame#inspectorPanel {{
    background-color: {p.surface}; border: none; border-left: 1px solid {p.border};
}}
QFrame#inspectorTabs {{ background-color: {p.surface}; border: none; border-bottom: 1px solid {p.border}; }}
QPushButton[role="inspectorTab"] {{
    background-color: transparent; color: {p.sub}; border: none;
    border-bottom: 2px solid transparent; border-radius: 0px; padding: 9px 4px 7px 4px; font-size: 9.5pt;
}}
QPushButton[role="inspectorTab"]:hover {{ color: {p.text}; }}
QPushButton[role="inspectorTab"]:checked {{
    color: {p.text}; font-weight: 600; border-bottom: 2px solid {p.accent};
}}
QLabel#inspectorHeading {{ background: transparent; color: {p.text}; font-size: 10pt; font-weight: 600; }}
QFrame#inspectorGroupCard {{ background: transparent; border: none; }}
QLabel#inspectorGroupTitle {{ background: transparent; color: {p.text}; font-size: 9.5pt; font-weight: 600; }}
QFrame#inspectorNoteCard, QFrame#presetOptionCard {{ background-color: {p.surface2}; border: none; border-radius: 8px; }}
QLabel#inspectorHint {{ background: transparent; color: {p.sub}; font-size: 9pt; }}
QLabel[role="fieldLabel"] {{ background: transparent; color: {p.sub}; font-size: 9pt; }}
QLabel[role="unitLabel"] {{ background: transparent; color: {p.muted}; font-size: 8.5pt; }}
QLabel[role="errorNote"] {{ background: transparent; color: {p.danger}; font-size: 8.5pt; }}

QPushButton[role="pageTab"] {{
    background-color: transparent; color: {p.sub};
    border: none; border-radius: 8px; padding: 4px 10px; font-size: 9pt;
}}
QPushButton[role="pageTab"]:hover {{ background-color: {p.soft}; color: {p.text}; }}
QPushButton[role="pageTab"][active="true"] {{ background-color: {p.soft}; color: {p.text}; font-weight: 600; }}

QLineEdit {{
    background-color: {p.surface}; color: {p.text};
    border: 1px solid {p.strong}; border-radius: 7px; padding: 0px 8px; min-height: 28px; font-size: 9pt;
}}
QLineEdit:focus {{ border: 1px solid {p.selection}; }}
QLineEdit[error="true"] {{ border: 1.5px solid {p.danger}; }}

QLineEdit[role="sliderNumber"] {{ background: transparent; border-color: transparent; padding: 0px 4px; }}
QLineEdit[role="sliderNumber"]:hover {{ border-color: {p.strong}; }}
QLineEdit[role="sliderNumber"]:focus {{ background-color: {p.surface}; border-color: {p.selection}; }}

QComboBox {{
    background-color: {p.surface}; color: {p.text};
    border: 1px solid {p.strong}; border-radius: 7px; padding: 0px 8px; min-height: 28px; font-size: 9pt;
}}
QComboBox:focus {{ border: 1px solid {p.selection}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow {{ image: url("{chevron_icon}"); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{
    background-color: {p.surface}; color: {p.text};
    border: 1px solid {p.strong}; selection-background-color: {p.soft}; selection-color: {p.text};
}}

QPushButton[role="colorSwatch"] {{
    background-color: {p.surface2}; border: 1px solid {p.strong}; border-radius: 6px; padding: 0px;
}}
QPushButton[role="colorSwatch"]:focus {{ border-color: {p.selection}; }}

QScrollArea#inspectorScroll, QWidget#inspectorScrollContent {{ background: transparent; border: none; }}
QScrollArea#layersScroll, QWidget#layersListContent {{ background: transparent; border: none; }}
QScrollArea#exportSheetPicker, QWidget#exportSheetPickerContent {{ background: transparent; border: none; }}

QFrame[role="layerRow"] {{
    background-color: transparent; border: 1px solid transparent; border-radius: 7px;
}}
QFrame[role="layerRow"]:hover {{ background-color: {p.surface2}; }}
QFrame[role="layerRow"][selected="true"] {{ background-color: {p.soft}; }}
QFrame[role="layerRow"][hiddenRow="true"] QLabel[role="layerName"] {{ color: {p.muted}; }}
QLabel[role="layerName"] {{ background: transparent; color: {p.text}; font-size: 9pt; }}
QFrame[role="layerGroupBar"] {{ background-color: {p.accent}; border: none; border-radius: 1px; }}
QLineEdit[role="layerRename"] {{
    background-color: {p.surface}; color: {p.text};
    border: 1px solid {p.selection}; border-radius: 5px; padding: 0px 5px; min-height: 22px; font-size: 9pt;
}}
QToolButton[role="layerIcon"] {{
    background-color: transparent; border: none; border-radius: 6px; padding: 0px;
}}
QToolButton[role="layerIcon"]:hover {{ background-color: {p.surface2}; }}
QFrame[role="layerRow"][selected="true"] QToolButton[role="layerIcon"]:hover {{ background-color: {p.surface}; }}

QLabel#sheetStyleName {{ background: transparent; color: {p.text}; font-size: 9.5pt; }}
QListWidget#sheetStyleList {{
    background-color: {p.surface2}; color: {p.text}; border: none; border-radius: 8px; padding: 6px; font-size: 9.5pt; outline: none;
}}
QListWidget#sheetStyleList::item {{ padding: 0px 8px; border-radius: 6px; }}
QListWidget#sheetStyleList::item:selected {{ background-color: {p.soft}; color: {p.text}; }}
QListWidget#sheetStyleList::item:disabled {{ color: {p.muted}; padding: 0px 2px; }}

QDialog {{ background-color: {p.surface}; color: {p.text}; }}
QRadioButton {{ background: transparent; color: {p.text}; font-size: 9.5pt; spacing: 6px; }}
QRadioButton::indicator {{ width: 14px; height: 14px; border: 1px solid {p.strong}; border-radius: 8px; background: {p.surface}; }}
QRadioButton::indicator:checked {{ width: 6px; height: 6px; border: 5px solid {p.accent}; }}
QRadioButton::indicator:focus {{ border-color: {p.accent}; }}
QRadioButton::indicator:disabled {{ border-color: {p.border}; background: transparent; }}
QRadioButton:disabled {{ color: {p.muted}; }}

QPushButton#themeToggleButton {{
    background-color: transparent; color: {p.sub};
    border: 1px solid {p.strong}; border-radius: 6px; padding: 1px 8px; font-size: 8.5pt;
}}
QPushButton#themeToggleButton:hover {{ background-color: {p.soft}; color: {p.text}; }}
QPushButton#themeToggleButton:focus {{ border-color: {p.selection}; }}

QMenu {{
    background-color: {p.surface}; color: {p.text};
    border: 1px solid {p.strong}; border-radius: 8px; padding: 4px; font-size: 9pt;
}}
QMenu::item {{ padding: 6px 20px 6px 26px; border-radius: 5px; }}
QMenu::item:selected {{ background-color: {p.soft}; color: {p.text}; }}
QMenu::separator {{ height: 1px; background-color: {p.border}; margin: 4px 6px; }}

QLabel#toastLabel {{
    background-color: {p.text}; color: {p.bg}; border-radius: 9px; padding: 9px 16px; font-size: 9.5pt;
}}
QToolTip {{
    background-color: {p.text}; color: {p.bg}; border: none; padding: 4px 8px; font-size: 8.5pt;
}}

QScrollBar:vertical {{ background: transparent; width: 6px; margin: 2px 0px; }}
QScrollBar::handle:vertical {{ background: {p.strong}; border-radius: 3px; min-height: 24px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; height: 0px; }}
"""


def apply_theme(app: QApplication, name: ThemeName = "light") -> ThemePalette:
    """指定した配色をアプリケーションへ適用し、そのパレットを返す。"""
    palette = get_palette(name)
    qss = build_stylesheet(palette)
    if app.styleSheet() != qss:
        app.setStyleSheet(qss)
    return palette
