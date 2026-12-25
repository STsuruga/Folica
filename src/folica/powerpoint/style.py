"""SVG の書式(style と、書式を表す属性)。"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field

from folica.powerpoint.geometry import numbers
from folica.powerpoint.parts import LineStyle, NoticeLog, Paint

# 子に受け継がれるもの
_INHERITED = {
    "fill", "fill-opacity", "fill-rule", "stroke", "stroke-width", "stroke-opacity", "stroke-linecap", "stroke-linejoin",
    "stroke-miterlimit", "stroke-dasharray", "stroke-dashoffset", "font-size", "font-family", "font-style", "font-weight",
    "text-anchor", "visibility", "clip-rule",
}  # fmt: skip
_OWN = {"opacity", "clip-path", "display"}
_HARMLESS = {"image-rendering", "shape-rendering", "text-rendering", "font-variant", "font-stretch", "white-space"}
_GEOMETRY = {
    "id", "d", "x", "y", "width", "height", "href", "transform", "style", "version", "viewBox", "type", "preserveAspectRatio", "space",
}  # fmt: skip
_COLORS = {"black": "#000000", "white": "#FFFFFF", "red": "#FF0000", "green": "#008000", "blue": "#0000FF", "gray": "#808080"}
_PX = 0.75  # 1 px は 0.75 pt
_UNITS = {"": _PX, "px": _PX, "pt": 1.0, "pc": 12.0, "mm": 72 / 25.4, "cm": 72 / 2.54, "in": 72.0}  # pt に直す


def length(text: str) -> float:
    """単位付きの長さを、SVG の中の単位(px)で返す。"""
    return length_pt(text) / _PX


def length_pt(text: str) -> float:
    found = re.fullmatch(r"\s*([-+.\deE]+?)\s*([a-z]*)\s*", text)
    if not found or found[2] not in _UNITS:
        raise ValueError(text)
    return numbers(found[1])[0] * _UNITS[found[2]]


def parse_declarations(text: str) -> dict[str, str]:
    pairs = (item.split(":", 1) for item in text.split(";") if ":" in item)
    return {key.strip(): value.strip() for key, value in pairs}


def _amount(text: str) -> float:
    """0〜1 の濃さ。"""
    value = numbers(text.rstrip("% "))[0] / (100 if text.strip().endswith("%") else 1)
    return min(1.0, max(0.0, value))


@dataclass(frozen=True)
class Style:
    values: Mapping[str, str] = field(default_factory=dict)
    opacity: float = 1.0  # 親の濃さも掛けたもの

    def get(self, key: str, default: str) -> str:
        return self.values.get(key, default)

    @property
    def visible(self) -> bool:
        return self.get("visibility", "visible") == "visible"

    def child(self, attributes: Mapping[str, str], everywhere: Mapping[str, str], log: NoticeLog) -> tuple["Style", dict[str, str]]:
        """1つ内側の要素の書式と、受け継がれない指定(切り抜きなど)。"""
        written: dict[str, str] = {}
        for key, value in attributes.items():
            if key in _INHERITED or key in _OWN:
                written[key] = value
            elif key not in _GEOMETRY and key not in _HARMLESS:
                log.add("unsupported", f"SVG の指定「{key}」は読めないので、無いものとして扱いました。")
        written.update(everywhere)
        written.update(parse_declarations(attributes.get("style", "")))
        values, own = dict(self.values), {}
        for key, value in written.items():
            if key in _INHERITED:
                values[key] = value
            elif key in _OWN:
                own[key] = value
            elif key not in _HARMLESS:
                log.add("unsupported", f"SVG の書式「{key}」は読めないので、無いものとして扱いました。")
        return Style(values, self.opacity * _read(_amount, own.get("opacity", "1"), 1.0, "opacity", log)), own

    def number(self, key: str, default: str, log: NoticeLog) -> float:
        return _read(length, self.get(key, default), length(default), key, log)

    def fill(self, log: NoticeLog) -> Paint | None:
        return self._paint("fill", "#000000", log)

    def stroke(self, scale: float, log: NoticeLog) -> LineStyle | None:
        paint = self._paint("stroke", "none", log)
        width = self.number("stroke-width", "1", log) * scale
        if paint is None or width <= 0:
            return None
        dash = _read(numbers, self.get("stroke-dasharray", "none").replace("none", ""), [], "stroke-dasharray", log)
        if any(v < 0 for v in dash) or not any(dash):
            dash = []
        if len(dash) % 2:
            dash = dash * 2
        if dash and self.number("stroke-dashoffset", "0", log):
            log.add("unsupported", "点線の始まりをずらす指定は PowerPoint に無いので、点線の切れ目の位置が少し違います。")
        cap, join = self.get("stroke-linecap", "butt"), self.get("stroke-linejoin", "miter")
        if cap not in ("butt", "round", "square") or join not in ("miter", "round", "bevel"):
            log.add("unsupported", f"線の端か角の形「{cap} / {join}」は読めないので、ふつうの形にしました。")
            cap, join = "butt", "miter"
        return LineStyle(paint, width, cap, join, self.number("stroke-miterlimit", "4", log), tuple(v * scale for v in dash))

    def _paint(self, key: str, default: str, log: NoticeLog) -> Paint | None:
        text = self.get(key, default).strip()
        if text in ("none", "transparent"):
            return None
        color = parse_color(text)
        if color is None:
            if text.startswith("url("):
                log.add("unsupported", "模様やグラデーションの塗りは図形にできないので、塗りなしにしました。")
                return None
            log.add("unsupported", f"色「{text}」は読めないので、黒にしました。")
            color = "#000000"
        return Paint(color, self.opacity * _read(_amount, self.get(f"{key}-opacity", "1"), 1.0, f"{key}-opacity", log))


def _read(reader, text: str, default, key: str, log: NoticeLog):
    try:
        return reader(text)
    except ValueError:
        log.add("broken", f"SVG の「{key}」の値が読めないので、ふつうの値にしました。")
        return default


def parse_color(text: str) -> str | None:
    if re.fullmatch(r"#[0-9a-fA-F]{6}", text):
        return text.upper()
    if re.fullmatch(r"#[0-9a-fA-F]{3}", text):
        return "#" + "".join(c * 2 for c in text[1:]).upper()
    if found := re.fullmatch(r"rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)", text):
        return "#" + "".join(f"{min(255, int(v)):02X}" for v in found.groups())
    return _COLORS.get(text.lower())
