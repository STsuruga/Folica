import pytest
from helpers import FakeBook, FakeFace

from folica.powerpoint.parts import NoticeLog, Paint, Rule, Span, TextPart
from folica.powerpoint.text_layout import lay_out

BLACK = Paint("#000000")


def span(text, x, rise=0.0, size=10.0, font="Arial"):
    return Span(text, x, rise, size, (font,), BLACK)


def layout(*spans, anchor="start", rules=(), book=None):
    log = NoticeLog()
    lines, rules = lay_out(TextPart("t", (0, 0), 0, anchor, spans, tuple(rules)), book or FakeBook(), log)
    return lines, rules, log.result()


@pytest.mark.parametrize(("anchor", "left"), [("start", 0), ("middle", -10), ("end", -20)])
def test_plain_text(anchor, left):
    ((line,), _rules, notices) = layout(span("abcd", 0), anchor=anchor)
    assert (line.left, line.width, line.height) == (left, 20, pytest.approx(12))
    assert line.ascent == pytest.approx(9)
    assert notices == ()


def test_superscript_and_subscript_become_powerpoint_ones():
    ((line,), _rules, _n) = layout(span("m", 0), span("−", 5, 4, 7), span("1", 8.5, 4, 7), span("x", 12), span("i", 17, -1.5, 7))
    assert [(r.text, r.size, round(r.raised, 2)) for r in line.runs] == [("m", 10, 0), ("−1", 10, 0.4), ("x", 10, 0), ("i", 10, -0.15)]
    assert line.height == pytest.approx(12)


def test_a_gap_in_math_is_kept_by_spacing():
    ((line,), _rules, _n) = layout(span("E", 0), span("=", 8), span("m", 13))
    assert [(r.text, r.spacing) for r in line.runs] == [("E", 3), ("=m", 0)]
    assert line.width == pytest.approx(18)


def test_letters_come_in_the_order_they_are_seen():
    ((line,), _rules, _n) = layout(span("強", 0), span("と", 15), span("c", 5), span("m", 10))
    assert "".join(r.text for r in line.runs) == "強cmと"


def test_fraction_is_split_and_told():
    lines, rules, notices = layout(
        span("y", 0), span("1", 10, 5, 7), span("2", 10, -5, 7), span("z", 20), rules=[Rule(10, 14, 3, 2.5, BLACK)]
    )
    assert [("".join(r.text for r in line.runs), line.left, line.rise) for line in lines] == [
        ("y", 0, 0), ("1", 10, 5), ("2", 10, -5), ("z", 20, 0),
    ]  # fmt: skip
    assert all(not r.raised for line in lines for r in line.runs)
    assert len(rules) == 1 and [n.kind for n in notices] == ["math"]


def test_root_reaches_its_bar():
    ((line,), (rule,), _n) = layout(span("√", 0, 0, 6), span("x", 7), rules=[Rule(6, 12, 9.6, 9.1, BLACK)])
    root, x = line.runs
    assert root.size == pytest.approx(12)  # 形の高さ 0.8 × 12 = 9.6
    assert rule.left == pytest.approx(4.8)  # 形の右端
    assert 0.5 * root.size + root.spacing == pytest.approx(7)  # x は元の位置のまま
    assert (x.text, x.size) == ("x", 10)


def test_missing_font_and_missing_letter_are_told_once_for_a_text():
    book = FakeBook(Verdana=FakeFace("強"), Yu_Gothic=FakeFace())
    ((line,), _rules, notices) = layout(Span("a強b", 0, 0, 10, ("Verdana",), BLACK), book=book)
    assert [(r.text, r.font) for r in line.runs] == [("a", "Verdana"), ("強", "Yu Gothic"), ("b", "Verdana")]
    assert "強" in notices[0].message
    _lines, _rules, (notice,) = layout(Span("abc", 0, 0, 10, ("DejaVu Sans",), BLACK), book=book)
    assert "DejaVu Sans" in notice.message and "Verdana" in notice.message and notice.count == 1
