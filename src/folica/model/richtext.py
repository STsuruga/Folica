"""文字の足し引きと書式(PySide6 に依存しない)。どの関数も、元を変えずに新しい RichText を返す。"""

from __future__ import annotations

import unicodedata
from collections.abc import Callable, Iterator
from dataclasses import replace
from typing import Literal

from folica.model.document import RichText, Run, ScriptStyle

Position = tuple[int, int]  # (段落, その段落の先頭からの文字数)
_Paragraph = tuple[Run, ...]


def _same_style(a: Run, b: Run) -> bool:
    return (a.script, a.italic, a.bold) == (b.script, b.italic, b.bold)


def _merge(runs: _Paragraph) -> _Paragraph:
    merged: list[Run] = []
    for run in runs:
        if not run.text:
            continue
        if merged and _same_style(merged[-1], run):
            merged[-1] = replace(run, text=merged[-1].text + run.text)
        else:
            merged.append(run)
    return tuple(merged)


def _paragraphs(rich: RichText) -> tuple[_Paragraph, ...]:
    return rich.paragraphs or ((),)


def _length(paragraph: _Paragraph) -> int:
    return sum(len(run.text) for run in paragraph)


def _split(paragraph: _Paragraph, index: int) -> tuple[_Paragraph, _Paragraph]:
    before: list[Run] = []
    after: list[Run] = []
    offset = 0
    for run in paragraph:
        cut = max(0, min(len(run.text), index - offset))
        before.append(replace(run, text=run.text[:cut]))
        after.append(replace(run, text=run.text[cut:]))
        offset += len(run.text)
    return tuple(before), tuple(after)


def _build(rich: RichText, paragraphs: tuple[_Paragraph, ...]) -> RichText:
    return replace(rich, paragraphs=tuple(_merge(p) for p in paragraphs) or ((),))


def normalize(rich: RichText) -> RichText:
    """同じ書式の隣同士をつなぎ、空の Run を消す。段落は、空でも残す。"""
    return _build(rich, _paragraphs(rich))


def clean_input(text: str) -> str:
    """打った文字や貼り付けた文字から、図に置けないもの(制御文字、片割れの文字)を除く。改行は残す。"""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u2028", "\n").replace("\u2029", "\n").replace("\t", " ")
    return "".join(ch for ch in text if ch == "\n" or unicodedata.category(ch) not in ("Cc", "Cs"))


def plain_text(rich: RichText, start: Position | None = None, end: Position | None = None) -> str:
    """書式を除いた文字。段落の間は改行。範囲を渡せば、その中だけ。"""
    texts = ["".join(run.text for run in paragraph) for paragraph in _paragraphs(rich)]
    first, last = ordered(rich, start if start is not None else (0, 0), end if end is not None else end_position(rich))
    if first[0] == last[0]:
        return texts[first[0]][first[1]:last[1]]
    return "\n".join([texts[first[0]][first[1]:], *texts[first[0] + 1:last[0]], texts[last[0]][:last[1]]])


def is_blank(rich: RichText) -> bool:
    """目に見える文字が1つも無いか(空白と改行だけも、無いとみなす)。"""
    return not plain_text(rich).strip()


def end_position(rich: RichText) -> Position:
    paragraphs = _paragraphs(rich)
    return (len(paragraphs) - 1, _length(paragraphs[-1]))


def clamp_position(rich: RichText, pos: Position) -> Position:
    """はみ出した位置を、いちばん近い使える位置に直す。"""
    paragraphs = _paragraphs(rich)
    if pos[0] < 0:
        return (0, 0)
    if pos[0] >= len(paragraphs):
        return end_position(rich)
    return (pos[0], max(0, min(pos[1], _length(paragraphs[pos[0]]))))


def ordered(rich: RichText, a: Position, b: Position) -> tuple[Position, Position]:
    a, b = clamp_position(rich, a), clamp_position(rich, b)
    return (a, b) if a <= b else (b, a)


def position_after(pos: Position, text: str) -> Position:
    """pos に text を入れた後の、その終わりの位置。"""
    lines = text.split("\n")
    return (pos[0], pos[1] + len(text)) if len(lines) == 1 else (pos[0] + len(lines) - 1, len(lines[-1]))


def style_at(rich: RichText, pos: Position) -> Run | None:
    """pos で打つ文字の書式(文字の無い Run)。手前の文字に合わせ、段落の先頭なら次の文字に合わせる。空の段落なら None。"""
    para, index = clamp_position(rich, pos)
    offset = 0
    for run in _paragraphs(rich)[para]:
        offset += len(run.text)
        if run.text and offset >= max(1, index):
            return replace(run, text="")
    return None


def insert_text(rich: RichText, pos: Position, text: str, style: Run | None = None) -> RichText:
    """pos に文字を入れる。書式を渡さなければ、その場所の書式に合わせる。改行があれば段落を分ける。"""
    para, index = clamp_position(rich, pos)
    base = style or style_at(rich, (para, index)) or Run("")
    paragraphs = _paragraphs(rich)
    before, after = _split(paragraphs[para], index)
    rows: list[_Paragraph] = [(replace(base, text=line),) for line in text.split("\n")]
    rows[0] = (*before, *rows[0])
    rows[-1] = (*rows[-1], *after)
    return _build(rich, (*paragraphs[:para], *rows, *paragraphs[para + 1:]))


def split_paragraph(rich: RichText, pos: Position) -> RichText:
    """pos で段落を2つに分ける。"""
    return insert_text(rich, pos, "\n")


def delete_range(rich: RichText, start: Position, end: Position) -> RichText:
    """範囲の文字を消す。段落をまたげば、前後の段落をつなぐ。"""
    first, last = ordered(rich, start, end)
    paragraphs = _paragraphs(rich)
    joined = (*_split(paragraphs[first[0]], first[1])[0], *_split(paragraphs[last[0]], last[1])[1])
    return _build(rich, (*paragraphs[:first[0]], joined, *paragraphs[last[0] + 1:]))


def _pieces(rich: RichText, start: Position, end: Position) -> Iterator[tuple[int, _Paragraph, _Paragraph, _Paragraph]]:
    """範囲にかかる段落ごとに、(段落, 前, 範囲の中, 後ろ)。"""
    first, last = ordered(rich, start, end)
    paragraphs = _paragraphs(rich)
    for para in range(first[0], last[0] + 1):
        lo = first[1] if para == first[0] else 0
        hi = last[1] if para == last[0] else _length(paragraphs[para])
        head, after = _split(paragraphs[para], hi)
        before, inside = _split(head, lo)
        yield para, before, inside, after


def _restyle(rich: RichText, start: Position, end: Position, change: Callable[[Run], Run]) -> RichText:
    paragraphs = list(_paragraphs(rich))
    for para, before, inside, after in _pieces(rich, start, end):
        paragraphs[para] = (*before, *(change(run) for run in inside), *after)
    return _build(rich, tuple(paragraphs))


def range_style(rich: RichText, start: Position, end: Position) -> Run | None:
    """範囲の全部に共通する書式。そろっていないものは「普通」とする。文字が無ければ None。"""
    runs = [run for _para, _before, inside, _after in _pieces(rich, start, end) for run in inside if run.text]
    if not runs:
        return None
    script = runs[0].script if all(run.script == runs[0].script for run in runs) else "normal"
    return Run("", script, all(run.italic for run in runs), all(run.bold for run in runs))


def set_script(rich: RichText, start: Position, end: Position, script: ScriptStyle) -> RichText:
    """範囲を上付き・下付き・普通にする。"""
    return _restyle(rich, start, end, lambda run: replace(run, script=script))


def toggle_script(rich: RichText, start: Position, end: Position, script: ScriptStyle) -> RichText:
    """範囲を上付き(下付き)にする。もう全部そうなっていれば、普通に戻す。"""
    style = range_style(rich, start, end)
    return set_script(rich, start, end, "normal" if style is not None and style.script == script else script)


def _toggle_flag(rich: RichText, start: Position, end: Position, name: Literal["bold", "italic"]) -> RichText:
    style = range_style(rich, start, end)
    turn_on = style is None or not getattr(style, name)
    return _restyle(rich, start, end, lambda run: replace(run, **{name: turn_on}))


def toggle_bold(rich: RichText, start: Position, end: Position) -> RichText:
    """範囲を太字にする。もう全部太字なら、戻す。"""
    return _toggle_flag(rich, start, end, "bold")


def toggle_italic(rich: RichText, start: Position, end: Position) -> RichText:
    """範囲を斜体にする。もう全部斜体なら、戻す。"""
    return _toggle_flag(rich, start, end, "italic")
