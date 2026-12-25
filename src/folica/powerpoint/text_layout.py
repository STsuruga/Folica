"""文字の部品を、PowerPoint の1行の文字枠に割り付ける。

PowerPoint では書体が替わると文字の幅が変わる。数式のように1文字ずつ位置が決まっているものは、字間を足し引きして元の位置に合わせる。
"""

import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, replace

from folica.powerpoint.fonts import LINE_HEIGHT, FontBook
from folica.powerpoint.parts import NoticeLog, Paint, Rule, Span, TextPart

SCRIPT_SIZE = 2 / 3  # PowerPoint の上付き・下付きの大きさ(測った値)
_LOOSE = 0.05  # 文字の大きさに対して、これより小さいずれは直さない
_NOT_KNOWN = 0.75  # 幅の分からない書体の、1文字の幅


@dataclass(frozen=True)
class Run:
    """同じ書式の文字。size は PowerPoint に書く大きさ、raised は基準線からの高さ(size に対する割合)。"""

    text: str
    font: str
    size: float
    paint: Paint
    raised: float = 0.0
    italic: bool = False
    bold: bool = False
    spacing: float = 0.0  # 1文字ごとに足す隙間(pt)

    @property
    def shown_size(self) -> float:
        return self.size * SCRIPT_SIZE if self.raised else self.size


@dataclass(frozen=True)
class Line:
    """1つの文字枠になる1行。left は文字の向きに測った左端、rise は基準線の高さ。"""

    runs: tuple[Run, ...]
    left: float
    rise: float
    width: float
    ascent: float
    height: float


@dataclass(frozen=True)
class _Glyph:
    text: str
    x: float | None
    rise: float
    size: float
    font: str
    span: Span


def lay_out(part: TextPart, book: FontBook, log: NoticeLog) -> tuple[list[Line], tuple[Rule, ...]]:
    """文字枠の並びと、位置を合わせた横棒を返す。"""
    changes: dict[str, None] = {}  # 書体の知らせは、1つの文字枠で1回にする
    glyphs = [g for span in part.spans for g in _split_by_font(span, book, changes)]
    for message in changes:
        log.add("font", message)
    if all(g.x is not None for g in glyphs):
        glyphs.sort(key=lambda g: g.x)
    rules = part.rules
    glyphs, rules = _fit_roots(glyphs, rules, book)
    rows = [glyphs]
    if _overlapping(glyphs, book):
        rows = _split_rows(glyphs, book)
        log.add("math", "上下に重なる数式(分数や Σ など)は、いくつかの文字枠に分けました。形が少し違うことがあります。")
    lines = [_line(row, part.anchor if len(rows) == 1 else "start", book) for row in rows]
    return lines, rules


def split_by_font(text: str, wanted: tuple[str, ...], italic: bool, book: FontBook) -> list[tuple[str, str]]:
    """文字の並びを、使う書体ごとに (文字, 書体) に分ける。"""
    pieces: list[tuple[str, str]] = []
    for char in text:
        # 空白だけで書体が変わらないように、空白は直前の書体のままにする
        font = pieces[-1][1] if char.isspace() and pieces else book.choose(wanted, char, italic)
        if pieces and pieces[-1][1] == font:
            pieces[-1] = (pieces[-1][0] + char, font)
        else:
            pieces.append((char, font))
    return pieces


def _split_by_font(span: Span, book: FontBook, changes: dict[str, None]) -> list[_Glyph]:
    wanted = span.fonts
    pieces = split_by_font(span.text, wanted, span.italic, book)
    for char, font in ((char, font) for text, font in pieces for char in text):
        if wanted and font.casefold() != wanted[0].casefold() and not char.isspace():
            face = book.face(wanted[0])
            if face is None:
                changes[f"書体「{wanted[0]}」は PowerPoint で使えないので、「{font}」に替えました。"] = None
            elif not face.has(char):
                changes[f"書体「{wanted[0]}」に無い文字「{char}」は、「{font}」にしました。"] = None
    return [_Glyph(text, span.x if i == 0 else None, span.rise, span.size, font, span) for i, (text, font) in enumerate(pieces)]


def _advance(glyph: _Glyph, book: FontBook, size: float | None = None) -> float:
    face = book.face(glyph.font, glyph.span.bold, glyph.span.italic)
    return sum(face.width(c) if face else _NOT_KNOWN for c in glyph.text) * (size or glyph.size)


def _fit_roots(glyphs: list[_Glyph], rules: tuple[Rule, ...], book: FontBook) -> tuple[list[_Glyph], tuple[Rule, ...]]:
    """√ の頭が横棒に届く大きさにし、横棒の左端を √ につなげる。"""
    glyphs, rules = list(glyphs), list(rules)
    for i, glyph in enumerate(glyphs):
        face = book.face(glyph.font)
        if glyph.text != "√" or glyph.x is None or face is None:
            continue
        near = [k for k, r in enumerate(rules) if r.top > glyph.rise and glyph.x < r.left < glyph.x + 2 * glyph.size]
        if not near:
            continue
        k = min(near, key=lambda k: rules[k].left)
        _left, top, right, _bottom = face.ink("√")
        size = (rules[k].top - glyph.rise) / top
        if not 0.5 * glyph.size < size < 4 * glyph.size:
            continue
        glyphs[i] = replace(glyph, size=size)
        rules[k] = replace(rules[k], left=min(rules[k].left, glyph.x + right * size))
    return glyphs, tuple(rules)


def _overlapping(glyphs: list[_Glyph], book: FontBook) -> bool:
    """分数や、上付きと下付きが同じ所にある数式か。1行には並べられない。"""
    if any(g.x is None for g in glyphs):
        return False
    return any(_same_row(a, b) is False and b.x < a.x + 0.5 * _advance(a, book) for a, b in zip(glyphs, glyphs[1:], strict=False))


def _same_row(a: _Glyph, b: _Glyph) -> bool:
    return abs(a.rise - b.rise) <= _LOOSE * max(a.size, b.size)


def _split_rows(glyphs: list[_Glyph], book: FontBook) -> list[list[_Glyph]]:
    """同じ高さで続いている文字ごとに分ける。"""
    rows: list[list[_Glyph]] = []
    for glyph in glyphs:
        for row in rows:
            end = row[-1].x + _advance(row[-1], book)
            if _same_row(row[-1], glyph) and glyph.x - end < 0.6 * glyph.size:
                row.append(glyph)
                break
        else:
            rows.append([glyph])
    return [row for row in rows if "".join(g.text for g in row).strip()]


def _line(glyphs: list[_Glyph], anchor: str, book: FontBook) -> Line:
    level = [g for g in glyphs if g.text != "√"] or glyphs
    base = max(level, key=lambda g: g.size)
    left = glyphs[0].x or 0.0
    runs: list[Run] = []
    at = left  # 今の並べ方で、次の文字が来る所
    for glyph in glyphs:
        run = _run(glyph, base)
        if glyph.x is not None and runs and abs(glyph.x - at) > _LOOSE * base.size:
            _add_gap(runs, glyph.x - at)
            at = glyph.x
        at += _advance(glyph, book, run.shown_size)
        if runs and replace(runs[-1], text="") == replace(run, text=""):
            runs[-1] = replace(runs[-1], text=runs[-1].text + run.text)
        else:
            runs.append(run)
    width = at - left
    ascent, height = line_heights(runs, book)
    if anchor == "middle":
        left -= width / 2
    elif anchor == "end":
        left -= width
    return Line(tuple(runs), left, base.rise, width, ascent, height)


def _run(glyph: _Glyph, base: _Glyph) -> Run:
    span = glyph.span
    lift = glyph.rise - base.rise
    if abs(lift) <= _LOOSE * base.size:
        return Run(glyph.text, glyph.font, glyph.size, span.paint, 0.0, span.italic, span.bold)
    # ふつうの上付き・下付きは、直しやすいように、まわりと同じ大きさの指定にする
    ordinary = abs(glyph.size / base.size - SCRIPT_SIZE) < 0.07
    size = base.size if ordinary else glyph.size / SCRIPT_SIZE
    return Run(glyph.text, glyph.font, size, span.paint, lift / size, span.italic, span.bold)


def _add_gap(runs: list[Run], gap: float) -> None:
    """最後の1文字の後ろに隙間を入れる。"""
    last = runs.pop()
    if len(last.text) > 1:
        runs.append(replace(last, text=last.text[:-1]))
    runs.append(replace(last, text=last.text[-1], spacing=last.spacing + gap))


def line_heights(runs: Iterable[Run], book: FontBook) -> tuple[float, float]:
    """PowerPoint が決める、1行の上端から基準線までと、1行の高さ。"""
    up = down = largest = 0.0
    for run in runs:
        face = book.face(run.font, run.bold, run.italic)
        ascent = face.ascent if face else 0.97
        size = run.shown_size
        up, down, largest = max(up, ascent * size), max(down, (LINE_HEIGHT - ascent) * size), max(largest, size)
    height = LINE_HEIGHT * largest
    return up / (up + down) * height, height


def is_wide(text: str) -> bool:
    return any(unicodedata.east_asian_width(c) in "WF" for c in text)
