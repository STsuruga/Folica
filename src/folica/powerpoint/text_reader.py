"""SVG の文字を読む。"""

import math
import re
from collections.abc import Callable

from lxml import etree

from folica.powerpoint.geometry import Matrix, apply, is_similarity, numbers, scale_of
from folica.powerpoint.parts import NoticeLog, Paint, Rule, Span, TextPart
from folica.powerpoint.style import Style

StyleOf = Callable[[etree._Element, Style], Style]


def local_name(element: etree._Element) -> str:
    return etree.QName(element).localname if isinstance(element.tag, str) else ""


def families(text: str) -> tuple[str, ...]:
    names = (name.strip(" '\"") for name in text.split(","))
    return tuple(name for name in names if name and name not in ("sans-serif", "serif", "monospace", "cursive", "fantasy"))


def read_text(
    element: etree._Element, matrix: Matrix, style: Style, style_of: StyleOf, rules: list[etree._Element], name: str, log: NoticeLog
) -> TextPart | None:
    """<text> を1つ読む。rules は、同じまとまりにある数式の横棒(<rect>)。"""
    if not is_similarity(matrix):
        log.add("unsupported", "傾けたり縦横に伸ばしたりした文字は作れないので、まっすぐな文字にしました。")
    scale = scale_of(matrix)
    x0, y0 = _first(element, "x"), _first(element, "y")
    spans: list[Span] = []
    baselines: list[tuple[float, float]] = []  # 文字の大きさと、基準線の y

    def add(text: str, node: etree._Element, own: Style, xs: list[float], y: float) -> None:
        if not xs or not text:
            pieces = [(text, xs[0] if xs else None)]
        else:  # x が文字の数より少なければ、残りは続けて並べる
            pieces = [*zip(text[: len(xs) - 1], xs[:-1], strict=False), (text[len(xs) - 1 :], xs[-1])]
        size = own.number("font-size", "16", log) * scale
        fill = own.fill(log)
        for piece, x in pieces:
            if piece and fill and size > 0:
                weight = own.get("font-weight", "normal")
                spans.append(Span(
                    piece, None if x is None else (x - x0) * scale, -y * scale, size, families(own.get("font-family", "")), fill,
                    own.get("font-style", "normal") != "normal", weight in ("bold", "bolder") or (weight.isdigit() and int(weight) >= 600),
                ))  # fmt: skip
                baselines.append((size, y))

    y = y0
    add(_plain(element.text), element, style, [x0], y0)
    for child in element:
        kind = local_name(child)
        if kind == "tspan":
            own = style_of(child, style)
            y = _first(child, "y") if child.get("y") else y
            add(_plain(child.text), child, own, numbers(child.get("x", "")), y)
            if len(child):
                log.add("unsupported", "入れ子になった文字の一部を読めませんでした。")
        elif kind:
            log.add("unsupported", f"文字の中の「{kind}」は読めませんでした。")
        add(_plain(child.tail), child, style, [], y)
    if not spans or not "".join(s.text for s in spans).strip():
        return None
    # いちばん大きい文字のうち、最初のものの基準線を、全体の基準線にする
    base_y = max(baselines, key=lambda b: b[0])[1]
    spans = [Span(s.text, s.x, s.rise + base_y * scale, s.size, s.fonts, s.paint, s.italic, s.bold) for s in spans]
    anchor = style.get("text-anchor", "start")
    if anchor not in ("start", "middle", "end"):
        anchor = "start"
    bars = tuple(_rule(rect, x0, base_y, scale, style_of(rect, style).fill(log)) for rect in rules)
    angle = math.degrees(math.atan2(matrix[1], matrix[0]))
    return TextPart(name, apply(matrix, (x0, base_y)), angle, anchor, tuple(spans), tuple(b for b in bars if b))


def _plain(text: str | None) -> str:
    """改行は、書いてある所の都合なので空白と見なす。改行だけの所は文字ではない。"""
    if not text or ("\n" in text and not text.strip()):
        return ""
    return re.sub(r"\s*[\r\n]\s*", " ", text)


def _first(element: etree._Element, key: str) -> float:
    values = numbers(element.get(key, "0"))
    return values[0] if values else 0.0


def _rule(rect: etree._Element, x0: float, base_y: float, scale: float, paint: Paint | None) -> Rule | None:
    x, y, w, h = (_first(rect, key) for key in ("x", "y", "width", "height"))
    if paint is None or w <= 0 or h <= 0:
        return None
    return Rule((x - x0) * scale, (x + w - x0) * scale, (base_y - y) * scale, (base_y - y - h) * scale, paint)
