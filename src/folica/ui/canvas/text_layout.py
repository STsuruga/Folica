"""文字の置き方。表示・大きさ・カーソル・クリックした場所の全部で、ここの同じ計算を使う。"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

from PySide6.QtCore import QLineF, QPointF, QRectF
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetricsF, QPainter

from folica.model.document import Box, RichText, Run, ScriptStyle, Text
from folica.model.geometry import PT_TO_MM
from folica.model.richtext import Position, clamp_position, normalize, ordered
from folica.ui.canvas.text_breaks import grapheme_stops, utf16_length

_FONT_PX_BASE = 100
_SCRIPT_SCALE = 0.68
_SCRIPT_OFFSETS: dict[ScriptStyle, float] = {"normal": 0.0, "super": -0.38, "sub": 0.18}
_LINE_HEIGHT_RATIO = 1.25
_MIN_WIDTH_MM = 1.0
_EMPTY_LINE_MARK = 0.3  # 改行だけの行を選んだときに見せる幅(文字の大きさに対して)


def make_rich_text_font(font_family: str, *, bold: bool = False, italic: bool = False) -> QFont:
    """7章の決まりに従い、100 px・ヒンティング無しで書体を作る。"""
    font = QFont(font_family or "Arial")
    font.setPixelSize(_FONT_PX_BASE)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    font.setBold(bold)
    font.setItalic(italic)
    return font


@dataclass(frozen=True)
class _PlacedRun:
    text: str
    start: int  # 段落の先頭からの文字数
    x: float  # 行の左端から
    width: float
    scale: float
    dy: float
    font: QFont
    metrics: QFontMetricsF

    def advance(self, count: int) -> float:
        """先頭から count 文字目までの幅。字詰めが変わらないよう、全体を渡して途中までを測る。"""
        if count <= 0:
            return 0.0
        return self.metrics.horizontalAdvance(self.text, utf16_length(self.text[:count])) * self.scale


@dataclass(frozen=True)
class _Line:
    text: str
    runs: tuple[_PlacedRun, ...]
    width: float


class TextLayout:
    """1つの文字の、行と文字の置き場所(mm)。(x, y) が左上。box_w・box_h を渡せば、その中に置く。"""

    def __init__(
        self, rich: RichText, x: float = 0.0, y: float = 0.0, box_w: float | None = None, box_h: float | None = None,
        *, align: str | None = None, center_v: bool = False,
    ) -> None:
        self._rich = normalize(rich)
        self._font_mm = rich.size_pt * PT_TO_MM
        self._base_scale = self._font_mm / _FONT_PX_BASE
        self.line_height = self._font_mm * _LINE_HEIGHT_RATIO
        self._lines = tuple(self._place(paragraph) for paragraph in self._rich.paragraphs)
        self.width = max(_MIN_WIDTH_MM, *(line.width for line in self._lines))
        self.height = self.line_height * len(self._lines)
        self._x, self._box_w = x, self.width if box_w is None else box_w
        self._top = y + (box_h - self.height) / 2.0 if center_v and box_h is not None else y
        self._align = align if align is not None else rich.align
        base = QFontMetricsF(make_rich_text_font(rich.font))
        self._ascent, self._descent = base.ascent() * self._base_scale, base.descent() * self._base_scale
        self._first_baseline = self._top + (self.line_height - self._ascent - self._descent) / 2.0 + self._ascent

    def _place(self, paragraph: tuple[Run, ...]) -> _Line:
        placed: list[_PlacedRun] = []
        x, start = 0.0, 0
        for run in paragraph:
            font = make_rich_text_font(self._rich.font, bold=run.bold, italic=run.italic)
            metrics = QFontMetricsF(font)
            scale = self._base_scale * (1.0 if run.script == "normal" else _SCRIPT_SCALE)
            width = metrics.horizontalAdvance(run.text) * scale
            placed.append(_PlacedRun(run.text, start, x, width, scale, _SCRIPT_OFFSETS[run.script] * self._font_mm, font, metrics))
            x += width
            start += len(run.text)
        return _Line("".join(run.text for run in paragraph), tuple(placed), x)

    def _line_left(self, line: _Line) -> float:
        spare = self._box_w - line.width
        return self._x + (spare / 2.0 if self._align == "center" else spare if self._align == "right" else 0.0)

    def rect(self) -> QRectF:
        """文字の入る範囲。"""
        left = min(self._line_left(line) for line in self._lines)
        return QRectF(left, self._top, self.width, self.height)

    def draw(self, painter: QPainter) -> None:
        painter.save()
        painter.setPen(QColor(self._rich.color))
        for row, line in enumerate(self._lines):
            left, baseline = self._line_left(line), self._first_baseline + row * self.line_height
            for run in line.runs:
                painter.save()
                painter.setFont(run.font)
                painter.translate(left + run.x, baseline + run.dy)
                painter.scale(run.scale, run.scale)
                painter.drawText(QPointF(0.0, 0.0), run.text)
                painter.restore()
        painter.restore()

    def _x_at(self, para: int, index: int) -> float:
        line = self._lines[para]
        x = 0.0
        for run in line.runs:
            if index <= run.start:
                break
            count = index - run.start
            x = run.x + (run.width if count >= len(run.text) else run.advance(count))
        return self._line_left(line) + x

    def caret_rect(self, pos: Position, script: ScriptStyle = "normal") -> QRectF:
        """pos に立てるカーソル(幅 0)。上付き・下付きを打つときは、小さく、その高さに立てる。"""
        para, index = clamp_position(self._rich, pos)
        scale = 1.0 if script == "normal" else _SCRIPT_SCALE
        baseline = self._first_baseline + para * self.line_height + _SCRIPT_OFFSETS[script] * self._font_mm
        return QRectF(self._x_at(para, index), baseline - self._ascent * scale, 0.0, (self._ascent + self._descent) * scale)

    def position_at(self, x: float, y: float) -> Position:
        """ページの (x, y) にいちばん近い、文字と文字の間。"""
        para = max(0, min(len(self._lines) - 1, int((y - self._top) // self.line_height)))
        return (para, min(grapheme_stops(self._lines[para].text), key=lambda index: abs(self._x_at(para, index) - x)))

    def range_rects(self, start: Position, end: Position) -> tuple[QRectF, ...]:
        """範囲を行ごとに分けた四角。改行だけの行も、細く見せる。"""
        first, last = ordered(self._rich, start, end)
        rects: list[QRectF] = []
        for para in range(first[0], last[0] + 1):
            left = self._x_at(para, first[1] if para == first[0] else 0)
            right = self._x_at(para, last[1] if para == last[0] else len(self._lines[para].text))
            if para < last[0]:
                right = max(right, left + _EMPTY_LINE_MARK * self._font_mm)
            if right > left:
                rects.append(QRectF(left, self._top + para * self.line_height, right - left, self.line_height))
        return tuple(rects)

    def underlines(self, start: Position, length: int, target: tuple[int, int] | None) -> tuple[tuple[QLineF, float], ...]:
        """変換中の文字に引く (線, 太さ px)。いま変換している所 target は太くする。"""
        para, index = start
        y = self._first_baseline + para * self.line_height + self._descent * 0.6
        spans = [(0, length, 1.0)] if length else []
        if length and target is not None and target[1] > target[0]:
            spans.append((*target, 2.6))
        return tuple((QLineF(self._x_at(para, index + a), y, self._x_at(para, index + b), y), width) for a, b, width in spans)


def measure_text_size_mm(rich: RichText) -> tuple[float, float]:
    """文字の幅と高さ(mm)。"""
    layout = TextLayout(rich)
    return (layout.width, layout.height)


def layout_for_item(item: Text | Box, *, text_size: tuple[float, float] | None = None) -> TextLayout | None:
    """置いたものの中の、文字の置き場所。四角と丸の中は、いつも中央。文字が無ければ None。"""
    if isinstance(item, Text):
        return TextLayout(item.text, item.x, item.y, *(text_size or (None, None)))
    if item.text is None:
        return None
    return TextLayout(item.text, item.x, item.y, item.w, item.h, align="center", center_v=True)


def missing_characters(rich: RichText) -> tuple[str, ...]:
    """書体に無く、別の書体で代わりに描かれる文字。書体そのものがこの PC に無いときは、調べようがないので空。"""
    if not QFontDatabase.hasFamily(rich.font or "Arial"):
        return ()
    found: dict[str, None] = {}
    for paragraph in rich.paragraphs:
        for run in paragraph:
            font = make_rich_text_font(rich.font, bold=run.bold, italic=run.italic)
            # 付けないと、代わりの書体にある文字まで「ある」と答える
            font.setStyleStrategy(QFont.StyleStrategy.NoFontMerging)
            metrics = QFontMetricsF(font)
            for ch in dict.fromkeys(run.text):
                invisible = unicodedata.category(ch) in ("Cc", "Cf", "Cs", "Zs") or 0xFE00 <= ord(ch) <= 0xFE0F
                if not invisible and not metrics.inFontUcs4(ord(ch)):
                    found[ch] = None
    return tuple(found)
