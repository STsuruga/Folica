"""打っている途中の文字、カーソル、選んだ範囲、次に打つ書式、編集の中だけの元に戻す。画面のことは知らない。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Literal

from folica.model import richtext as rt
from folica.model.document import RichText, Run, ScriptStyle
from folica.model.richtext import Position
from folica.ui.canvas.text_breaks import grapheme_stops, word_around, word_stops

Step = Literal["char", "word"]
_Snapshot = tuple[tuple[tuple[Run, ...], ...], Position, Position, Run]


class TextBuffer:
    """始めは、全部を選んだ状態。"""

    def __init__(self, rich: RichText) -> None:
        self.rich = rt.normalize(rich)
        self.anchor: Position = (0, 0)
        self.caret: Position = rt.end_position(self.rich)
        self.style = rt.style_at(self.rich, (0, 0)) or Run("")  # 選んでいないとき、次に打つ文字の書式
        self._undo: list[_Snapshot] = []
        self._redo: list[_Snapshot] = []

    @property
    def selection(self) -> tuple[Position, Position]: return rt.ordered(self.rich, self.anchor, self.caret)

    @property
    def has_selection(self) -> bool: return self.anchor != self.caret

    @property
    def current_style(self) -> Run:
        """選んだ範囲の書式。選んでいなければ、次に打つ文字の書式。"""
        return (rt.range_style(self.rich, *self.selection) if self.has_selection else None) or self.style

    @property
    def typing_style(self) -> Run:
        """今打つ文字の書式。選んだ所に打つと、その先頭の文字の書式になる。"""
        if not self.has_selection:
            return self.style
        rest = rt.delete_range(self.rich, (0, 0), self.selection[0])
        return rt.style_at(rest, (0, 0)) or self.style

    def selected_text(self) -> str:
        return rt.plain_text(self.rich, *self.selection) if self.has_selection else ""

    def line(self, para: int) -> str:
        return "".join(run.text for run in self.rich.paragraphs[para])

    def with_preedit(self, preedit: str) -> RichText:
        """変換中の文字も入れて見せる文字。"""
        if not preedit:
            return self.rich
        start, end = self.selection
        return rt.insert_text(rt.delete_range(self.rich, start, end), start, preedit, self.typing_style)

    # --- 文字を変える ---

    def _snapshot(self) -> _Snapshot:
        return (self.rich.paragraphs, self.anchor, self.caret, self.style)

    def _apply(self, rich: RichText, anchor: Position, caret: Position, style: Run) -> None:
        self._undo.append(self._snapshot())
        self._redo.clear()
        self.rich, self.anchor, self.caret, self.style = rich, anchor, caret, style

    def insert(self, text: str) -> None:
        """選んでいた所は置き換わる。"""
        text = rt.clean_input(text)
        if not text:
            return
        style, (start, end) = self.typing_style, self.selection
        rich = rt.insert_text(rt.delete_range(self.rich, start, end), start, text, style)
        caret = rt.position_after(start, text)
        # 上付きの後で改行したら、次の行は普通の高さから
        self._apply(rich, caret, caret, replace(style, script="normal") if text.endswith("\n") else style)

    def delete(self, step: Step, forward: bool) -> None:
        if self.has_selection:
            # 書き換えようとして消したときは、元の書式で打てるようにする
            style, (start, end) = self.typing_style, self.selection
            self._apply(rt.delete_range(self.rich, start, end), start, start, style)
            return
        start, end = rt.ordered(self.rich, self.caret, self.neighbor(self.caret, step, forward))
        if start != end:
            rich = rt.delete_range(self.rich, start, end)
            self._apply(rich, start, start, rt.style_at(rich, start) or self.style)

    def toggle_script(self, script: ScriptStyle) -> None:
        self._toggle(
            lambda rich, start, end: rt.toggle_script(rich, start, end, script),
            lambda style: replace(style, script="normal" if style.script == script else script),
        )

    def toggle_bold(self) -> None:
        self._toggle(rt.toggle_bold, lambda style: replace(style, bold=not style.bold))

    def toggle_italic(self) -> None:
        self._toggle(rt.toggle_italic, lambda style: replace(style, italic=not style.italic))

    def _toggle(self, on_range: Callable[[RichText, Position, Position], RichText], on_style: Callable[[Run], Run]) -> None:
        if not self.has_selection:
            self.style = on_style(self.style)
            return
        rich = on_range(self.rich, *self.selection)
        if rich != self.rich:
            self._apply(rich, self.anchor, self.caret, rt.style_at(rich, self.caret) or self.style)

    def set_format(self, rich: RichText) -> None:
        """文字はそのままで、書体・大きさ・色・そろえを替える。"""
        self.rich = replace(rich, paragraphs=self.rich.paragraphs)

    def undo(self) -> None:
        """打った文字を戻す。打つ前まで戻ったら、何もしない。"""
        self._step(self._undo, self._redo)

    def redo(self) -> None:
        self._step(self._redo, self._undo)

    def _step(self, source: list[_Snapshot], target: list[_Snapshot]) -> None:
        if source:
            target.append(self._snapshot())
            paragraphs, self.anchor, self.caret, self.style = source.pop()
            self.rich = replace(self.rich, paragraphs=paragraphs)

    # --- カーソル ---

    def set_caret(self, pos: Position, *, extend: bool = False, anchor: Position | None = None) -> None:
        """カーソルを動かす。extend なら選んだ範囲を伸ばし、anchor を渡せばそこからの範囲を選ぶ。"""
        self.caret = rt.clamp_position(self.rich, pos)
        if anchor is not None:
            self.anchor = rt.clamp_position(self.rich, anchor)
        elif not extend:
            self.anchor = self.caret
        self.style = rt.style_at(self.rich, self.caret) or replace(self.style, script="normal")

    def neighbor(self, pos: Position, step: Step, forward: bool) -> Position:
        """1文字(1単語)隣の位置。行の端では、隣の行へ移る。"""
        para, index = pos
        text = self.line(para)
        stops = grapheme_stops(text)
        if step == "word":
            stops = tuple(s for s in word_stops(text) if s in (0, len(text)) or not text[s].isspace())
        if forward:
            following = [s for s in stops if s > index]
            if following:
                return (para, following[0])
            return (para + 1, 0) if para + 1 < len(self.rich.paragraphs) else pos
        before = [s for s in stops if s < index]
        if before:
            return (para, before[-1])
        return (para - 1, len(self.line(para - 1))) if para > 0 else pos

    def select_word(self, pos: Position) -> None:
        start, end = word_around(self.line(pos[0]), pos[1])
        self.set_caret((pos[0], end), anchor=(pos[0], start))
