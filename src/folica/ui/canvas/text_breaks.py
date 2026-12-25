"""見た目の1文字と、単語の区切り。Qt は UTF-16、Python は文字の数で数えるので、ここで直す。"""

from __future__ import annotations

from PySide6.QtCore import QTextBoundaryFinder


def utf16_length(text: str) -> int:
    return len(text) + sum(ord(ch) > 0xFFFF for ch in text)


def index_from_utf16(text: str, units: int) -> int:
    """UTF-16 で units 個目にあたる、文字の番号。"""
    count = 0
    for index, ch in enumerate(text):
        if count >= units:
            return index
        count += 2 if ord(ch) > 0xFFFF else 1
    return len(text)


def _stops(text: str, kind: QTextBoundaryFinder.BoundaryType) -> tuple[int, ...]:
    if not text:
        return (0,)
    finder = QTextBoundaryFinder(kind, text)
    stops = [0]
    while (units := finder.toNextBoundary()) != -1:
        stops.append(index_from_utf16(text, units))
    return tuple(dict.fromkeys((*stops, len(text))))


def grapheme_stops(text: str) -> tuple[int, ...]:
    """カーソルを置ける所(両端を含む)。組み合わせた文字の途中には置かない。"""
    return _stops(text, QTextBoundaryFinder.BoundaryType.Grapheme)


def word_stops(text: str) -> tuple[int, ...]:
    """単語の区切り(両端を含む)。"""
    return _stops(text, QTextBoundaryFinder.BoundaryType.Word)


def word_around(text: str, index: int) -> tuple[int, int]:
    """index のある単語の範囲。"""
    stops = word_stops(text)
    start = max(s for s in stops if s <= max(0, min(index, len(text) - 1)))
    return start, next((s for s in stops if s > start), len(text))
