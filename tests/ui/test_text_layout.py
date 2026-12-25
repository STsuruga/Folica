"""文字の置き場所。表示・大きさ・カーソル・クリックした場所が、同じ計算になっていることを確かめる。"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QImage, QPainter

from folica.model.document import Box, RichText, Run
from folica.ui.canvas.text_breaks import grapheme_stops, index_from_utf16, utf16_length, word_around
from folica.ui.canvas.text_layout import TextLayout, layout_for_item, measure_text_size_mm, missing_characters

SAMPLES = [
    ((Run("AVATo fi"),),),
    ((Run("cm"), Run("−1", "super")), (), (Run("E", italic=True), Run("C", "sub", bold=True), Run(" 日本語"))),
]
PX_PER_MM = 20


def _rich(paragraphs, align: str = "left", font: str = "Arial") -> RichText:
    return RichText(paragraphs, font, 12.0, "#000000", align)


def _ink(layout: TextLayout) -> QRectF:
    """実際に描かれた所の範囲(mm)。"""
    image = QImage(1200, 800, QImage.Format.Format_Grayscale8)
    image.fill(QColor("white"))
    painter = QPainter(image)
    painter.scale(PX_PER_MM, PX_PER_MM)
    layout.draw(painter)
    painter.end()
    pixels = [(x, y) for y in range(image.height()) for x, v in enumerate(bytes(image.constScanLine(y))) if v < 128]
    xs, ys = [p[0] for p in pixels], [p[1] for p in pixels]
    return QRectF(min(xs) / PX_PER_MM, min(ys) / PX_PER_MM, (max(xs) - min(xs)) / PX_PER_MM, (max(ys) - min(ys)) / PX_PER_MM)


@pytest.mark.parametrize("paragraphs", SAMPLES)
@pytest.mark.parametrize("align", ["left", "center", "right"])
def test_caret_ends_match_the_drawn_width(qapp, paragraphs, align: str) -> None:
    rich = _rich(paragraphs, align)
    layout = TextLayout(rich, 5.0, 6.0)
    width, height = measure_text_size_mm(rich)
    assert (layout.width, layout.height) == (width, height)
    for para, runs in enumerate(paragraphs):
        length = sum(len(r.text) for r in runs)
        left, right = layout.caret_rect((para, 0)).x(), layout.caret_rect((para, length)).x()
        spare = width - (right - left)
        assert left == pytest.approx(5.0 + {"left": 0.0, "center": spare / 2.0, "right": spare}[align])
    ink = _ink(layout)
    assert layout.rect().adjusted(-0.4, -0.4, 0.4, 0.4).contains(ink)


@pytest.mark.parametrize("paragraphs", SAMPLES)
def test_clicking_at_each_caret_returns_the_same_place(qapp, paragraphs) -> None:
    layout = TextLayout(_rich(paragraphs, "center"), 5.0, 6.0)
    for para, runs in enumerate(paragraphs):
        for index in range(sum(len(r.text) for r in runs) + 1):
            caret = layout.caret_rect((para, index))
            assert layout.position_at(caret.x(), caret.center().y()) == (para, index)
    assert layout.position_at(-100.0, -100.0) == (0, 0)
    assert layout.position_at(500.0, 500.0) == (len(paragraphs) - 1, sum(len(r.text) for r in paragraphs[-1]))


def test_caret_between_kerned_letters_is_where_they_are_drawn(qapp) -> None:
    """「AV」は詰めて描かれる。1文字ずつ測ると、カーソルが右へずれる。"""
    layout = TextLayout(_rich(((Run("AVAVAV"),),)))
    alone = measure_text_size_mm(_rich(((Run("A"),),)))[0]
    assert layout.caret_rect((0, 1)).x() < alone - 0.1
    assert layout.caret_rect((0, 6)).x() == pytest.approx(layout.width)


def test_split_runs_do_not_change_the_place(qapp) -> None:
    whole, split = _rich(((Run("AVA"),),)), _rich(((Run("A"), Run(""), Run("VA")),))
    assert measure_text_size_mm(whole) == measure_text_size_mm(split)


def test_caret_follows_script_height(qapp) -> None:
    layout = TextLayout(_rich(SAMPLES[1]))
    normal, raised, lowered = (layout.caret_rect((0, 2), s) for s in ("normal", "super", "sub"))
    assert raised.height() == lowered.height() == pytest.approx(normal.height() * 0.68)
    assert raised.bottom() < lowered.bottom()


def test_box_text_is_centered_even_when_longer_than_the_box(qapp) -> None:
    box = Box("b", "箱", "rect", 50.0, 40.0, 10.0, 8.0, text=_rich(((Run("とても長い文字"),), (Run("ab"),))))
    rect = layout_for_item(box).rect()
    assert (rect.center().x(), rect.center().y()) == pytest.approx((55.0, 44.0))
    assert rect.width() > 10.0


def test_range_rects_per_line_and_empty_line(qapp) -> None:
    layout = TextLayout(_rich(SAMPLES[1]))
    rects = layout.range_rects((0, 1), (2, 1))
    assert len(rects) == 3 and all(r.width() > 0.5 for r in rects)
    assert rects[0].left() == pytest.approx(layout.caret_rect((0, 1)).x())
    assert layout.range_rects((0, 1), (0, 1)) == ()


def test_combined_letters_are_one_step() -> None:
    assert grapheme_stops("e\u0301𝛼b") == (0, 2, 3, 4)
    assert utf16_length("a𝛼b") == 4
    assert [index_from_utf16("a𝛼b", n) for n in (0, 1, 3, 4, 9)] == [0, 1, 2, 3, 3]
    assert word_around("abc def", 5) == (4, 7)
    assert word_around("", 0) == (0, 0)


def test_missing_characters(qapp) -> None:
    assert missing_characters(_rich(((Run("cm"), Run("−1 α", "super")),))) == ()
    assert missing_characters(_rich(((Run("aあい"), Run("あ⇌", bold=True)),))) == ("あ", "い", "⇌")
    # 書体そのものが無いときは、書体の欄の「この PC に無い」で知らせる
    assert missing_characters(_rich(((Run("あ"),),), font="Folica No Such Font")) == ()
