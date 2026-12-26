"""SVG アイコンの読み込みと高 DPI 描画。"""

from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import QByteArray, QCoreApplication, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

ICONS_DIR = Path(__file__).resolve().parent.parent / "assets" / "icons"
APP_ICON = ICONS_DIR.parent / "folica.ico"
_DEFAULT_DPRS: tuple[float, ...] = (1.0, 1.5, 2.0)
_PIXMAP_CACHE: dict[tuple[int, str, str, int, str, float], QPixmap] = {}
_ICON_CACHE: dict[tuple[int, str, str, int, str, float | None, str | None], QIcon] = {}


def _app_id() -> int:
    app = QCoreApplication.instance()
    return 0 if app is None else id(app)


def available_icons() -> list[str]:
    """利用できる SVG アイコン名（拡張子なし）を昇順で返す。"""
    if not ICONS_DIR.is_dir():
        return []
    return sorted(path.stem for path in ICONS_DIR.glob("*.svg") if path.is_file())


def render_icon_pixmap(name: str, size: int = 20, color: str = "#56606A", dpr: float = 1.0) -> QPixmap:
    """SVG の currentColor を差し替え、指定 DPI 倍率でくっきり描いた QPixmap を返す。"""
    if size <= 0 or not math.isfinite(dpr) or dpr <= 0:
        raise ValueError(f"size と dpr は正の有限数にしてください: size={size}, dpr={dpr}")
    if not name or "/" in name or "\\" in name or ".." in name or Path(name).name != name:
        raise FileNotFoundError(f"不正なアイコン名です: {name}")

    icons_root = ICONS_DIR.resolve()
    svg_path = (ICONS_DIR / f"{name}.svg").resolve()
    if icons_root not in svg_path.parents or not svg_path.is_file():
        raise FileNotFoundError(f"アイコンが見つかりません: {name}")

    cache_key = (_app_id(), str(icons_root), name, size, color, dpr)
    cached = _PIXMAP_CACHE.get(cache_key)
    if cached is not None:
        return QPixmap(cached)

    svg_text = svg_path.read_text(encoding="utf-8").replace("currentColor", color)
    renderer = QSvgRenderer(QByteArray(svg_text.encode("utf-8")))
    if not renderer.isValid():
        raise ValueError(f"アイコンを読み込めませんでした: {name}")
    renderer.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)

    pixel_size = max(1, round(size * dpr))
    pixmap = QPixmap(pixel_size, pixel_size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    renderer.render(painter, QRectF(0.0, 0.0, float(pixel_size), float(pixel_size)))
    painter.end()

    # 物理ピクセルサイズで描いてから倍率を設定し、150%/200% 表示でのぼけを防ぐ
    pixmap.setDevicePixelRatio(dpr)
    _PIXMAP_CACHE[cache_key] = pixmap
    return QPixmap(pixmap)


def load_icon(
    name: str, size: int = 20, color: str = "#56606A", dpr: float | None = None, *, disabled_color: str | None = None,
) -> QIcon:
    """高 DPI 用の解像度をまとめて登録した QIcon を返す。

    disabled_color が無いと Qt が押せないときの色を決め、暗い配色ではかえって明るく見える。
    """
    cache_key = (_app_id(), str(ICONS_DIR.resolve()), name, size, color, dpr, disabled_color)
    cached = _ICON_CACHE.get(cache_key)
    if cached is not None:
        return QIcon(cached)

    icon = QIcon()
    scales = _DEFAULT_DPRS if dpr is None else (dpr,)
    for scale in scales:
        icon.addPixmap(render_icon_pixmap(name, size=size, color=color, dpr=scale))
        if disabled_color is not None:
            icon.addPixmap(render_icon_pixmap(name, size=size, color=disabled_color, dpr=scale), QIcon.Mode.Disabled)
    _ICON_CACHE[cache_key] = icon
    return QIcon(icon)
