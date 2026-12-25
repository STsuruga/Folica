import math

import pytest
from helpers import FakeBook, FakeFace
from lxml import etree

from folica.model.document import Arrow, Box, Curve, RichText, Run, Stroke, Text
from folica.model.geometry import PT_TO_MM
from folica.powerpoint.item_shapes import PT, arrow_shape, box_shape, curve_segments, curve_shape, text_shape
from folica.powerpoint.parts import NoticeLog
from folica.powerpoint.xml_parts import NS_A, NS_P, NS_R

NS = {"a": NS_A, "p": NS_P}
BOOK = FakeBook()


def tree(shape):
    return etree.fromstring(f'<x xmlns:p="{NS_P}" xmlns:a="{NS_A}" xmlns:r="{NS_R}">{shape.xml}</x>')[0]


def place(node) -> tuple[float, ...]:
    """位置と大きさ(mm)。"""
    off, ext = node.find("p:spPr/a:xfrm/a:off", NS), node.find("p:spPr/a:xfrm/a:ext", NS)
    return tuple(int(v) / 12700 * PT_TO_MM for v in (off.get("x"), off.get("y"), ext.get("cx"), ext.get("cy")))


def words(*paragraphs, size=10.0, align="left") -> RichText:
    return RichText(tuple(tuple(r if isinstance(r, Run) else Run(r) for r in p) for p in paragraphs), "Arial", size, "#aa1122", align)


def text(rich, **more):
    return tree(text_shape(Text("t", "文字", 20, 30, rich), 5, more.get("width"), more.get("book", BOOK), more.get("log", NoticeLog())))


def test_text_keeps_paragraphs_and_style():
    rich = words(["H", Run("2", script="sub"), Run("O", italic=True, bold=True)], [], ["b", Run("3", script="super")], align="right")
    node = text(rich)
    paragraphs = node.findall("p:txBody/a:p", NS)
    assert ["".join(p.itertext()) for p in paragraphs] == ["H2O", "", "b3"]
    assert {p.find("a:pPr", NS).get("algn") for p in paragraphs} == {"r"}
    h, two, o = (r.find("a:rPr", NS) for r in paragraphs[0].findall("a:r", NS))
    assert (h.get("sz"), h.get("baseline"), two.get("sz"), two.get("baseline")) == ("1000", None, "1000", "-18000")
    assert (o.get("i"), o.get("b"), o.find("a:solidFill/a:srgbClr", NS).get("val")) == ("1", "1", "AA1122")
    assert paragraphs[2].findall("a:r", NS)[1].find("a:rPr", NS).get("baseline") == "38000"
    assert paragraphs[1].find("a:endParaRPr", NS).get("sz") == "1000"  # 空の行も、同じ高さになる


def test_text_baselines_are_where_the_screen_draws_them():
    """画面: 1行は 1.25、基準線はその中で (1.25 + 上 − 下) / 2。PowerPoint: 1行は 1.2、基準線は上から 0.9(作り物の書体)。"""
    node = text(words(["a"], ["b"]))
    x, y, _w, h = place(node)
    assert x == pytest.approx(20, abs=0.001)
    first = (1.25 + 0.75 - 0.25) / 2 * 10 * PT_TO_MM
    assert y + 0.9 * 10 * PT_TO_MM == pytest.approx(30 + first, abs=0.001)
    before = [int(p.find("a:pPr/a:spcBef/a:spcPct", NS).get("val")) / 100000 for p in node.iterfind(".//a:p", NS)]
    assert before[0] == 0 and 1.2 * (1 + before[1]) == pytest.approx(1.25, abs=0.0001)
    assert h / PT_TO_MM == pytest.approx(24.5, abs=0.001)


def test_line_pitch_is_kept_when_fonts_differ():
    low = FakeFace()
    low.ascent = 0.88
    book = FakeBook(Arial=FakeFace(missing="あ"), Yu_Gothic_UI=low)
    before = [int(e.get("val")) / 100000 * 1.2 for e in text(words(["a"], ["あ"], ["a"]), book=book).iterfind(".//a:spcBef/a:spcPct", NS)]
    # 基準線の間隔 = 前の行の残り + 間 + 次の行の基準線まで
    assert 0.3 + before[1] + 0.88 == pytest.approx(1.25, abs=0.0001)
    assert 0.32 + before[2] + 0.9 == pytest.approx(1.25, abs=0.0001)


def test_text_width_is_measured_or_calculated():
    assert place(text(words(["abcd"])))[2] == pytest.approx(4 * 5 * PT_TO_MM, abs=0.001)
    assert place(text(words(["ab", Run("cd", script="sub")])))[2] == pytest.approx((10 + 6.8) * PT_TO_MM, abs=0.001)
    assert place(text(words(["abcd"]), width=99.0))[2] == pytest.approx(99 * PT_TO_MM, abs=0.001)


def test_strange_characters_do_not_break_the_file():
    node = text(words(["a\x00\x0b<b>&\ud800\t\n\"c"]))
    assert "".join(node.find("p:txBody", NS).itertext()) == 'a<b>&  "c'


def test_missing_font_is_told_but_japanese_is_not():
    log = NoticeLog()
    text(words(["あ"]), book=FakeBook(Arial=FakeFace(missing="あ"), Yu_Gothic_UI=FakeFace()), log=log)
    assert log.result() == ()
    text(words(["a"]), book=FakeBook(Verdana=FakeFace()), log=log)
    assert [n.kind for n in log.result()] == ["font"] and "Arial" in log.result()[0].message


def test_boxes():
    stroke = Stroke("#0f4c5c", 1.5, "dash")
    node = tree(box_shape(Box("b", "箱", "rect", 10, 20, 40, 16, 2, "#e6eef0", stroke, words(["a"])), 7, BOOK, NoticeLog()))
    assert place(node) == pytest.approx((10, 20, 40, 16), abs=0.001)
    shape = node.find("p:spPr/a:prstGeom", NS)
    assert (shape.get("prst"), shape.find("a:avLst/a:gd", NS).get("fmla")) == ("roundRect", "val 12500")
    line = node.find("p:spPr/a:ln", NS)
    assert (line.get("w"), line.get("cap"), line.find(".//a:srgbClr", NS).get("val")) == ("19050", "rnd", "0F4C5C")
    assert (line.find("a:custDash/a:ds", NS).get("d"), line.find("a:custDash/a:ds", NS).get("sp")) == ("400000", "100000")
    body = node.find("p:txBody/a:bodyPr", NS)
    # 画面の基準線は中心から 0.25、PowerPoint は中心から 0.3(行の高さ 1.2 の中の 0.9)。0.05 上げるために、下の余白を倍にする
    assert (body.get("anchor"), body.get("tIns"), body.get("bIns")) == ("ctr", "0", str(round(2 * 0.05 * 10 * 12700)))
    assert node.find(".//a:pPr", NS).get("algn") == "ctr"
    plain = tree(box_shape(Box("b", "丸", "ellipse", 0, 0, 5, 5), 7, BOOK, NoticeLog()))
    assert plain.find("p:spPr/a:prstGeom", NS).get("prst") == "ellipse" and plain.find("p:spPr/a:noFill", NS) is not None
    assert plain.find("p:spPr/a:ln/a:noFill", NS) is not None and plain.find("p:txBody", NS) is None
    large = tree(box_shape(Box("b", "箱", "rect", 0, 0, 40, 10, 99), 7, BOOK, NoticeLog()))
    assert large.find(".//a:gd", NS).get("fmla") == "val 50000"


def test_arrow_uses_the_shown_ends_and_joins_boxes():
    boxes = {"b1": Box("b1", "", "rect", 0, 0, 20, 10), "b2": Box("b2", "", "ellipse", 40, 40, 20, 10)}
    old = Arrow("a", "矢印", 1, 2, 3, 4, from_id="b2", to_id="b1", head_start=True)
    node = tree(arrow_shape(old, 9, boxes, {"b1": 3, "b2": 4}))
    # b2 の中心 (50, 45) から b1 の中心 (10, 5) へ。右下から左上へ向かう
    x, y, w, h = place(node)
    assert (x, y) == pytest.approx((15, 10), abs=0.001)
    t = 1 / math.hypot(40 / 10, 40 / 5)
    assert (x + w, y + h) == pytest.approx((50 - 40 * t, 45 - 40 * t), abs=0.001)
    frame = node.find("p:spPr/a:xfrm", NS)
    assert (frame.get("flipH"), frame.get("flipV")) == ("1", "1")
    begin, end = node.find(".//a:stCxn", NS), node.find(".//a:endCxn", NS)
    assert (begin.get("id"), begin.get("idx"), end.get("id"), end.get("idx")) == ("4", "1", "3", "2")
    assert node.find(".//a:headEnd", NS) is not None and node.find(".//a:tailEnd", NS) is not None


def test_arrow_does_not_point_at_a_box_that_is_left_out():
    boxes = {"b1": Box("b1", "", "rect", 0, 0, 20, 10)}
    node = tree(arrow_shape(Arrow("a", "", 60, 5, 0, 0, to_id="b1"), 9, boxes, {}))
    assert place(node) == pytest.approx((20, 5, 40, 0), abs=0.001)
    assert node.find(".//a:endCxn", NS) is None and node.find(".//a:headEnd", NS) is None
    assert arrow_shape(Arrow("a", "", 5, 5, 5, 5), 9, {}, {}) is None


@pytest.mark.parametrize(("width", "size"), [(0.5, "sm"), (1.2, "med"), (3.0, "lg")])
def test_arrow_head_is_close_to_the_screen(width, size):
    node = tree(arrow_shape(Arrow("a", "", 0, 0, 50, 0, stroke=Stroke("#000000", width)), 9, {}, {}))
    head = node.find(".//a:tailEnd", NS)
    assert (head.get("type"), head.get("len")) == ("triangle", size)


def test_curve_is_the_same_as_the_screen():
    """同じ式が ui/ にもある。T9 で model/geometry.py に移ったら、powerpoint/ の方を消して、このテストも消す。"""
    from folica.ui.canvas.items import make_catmull_rom_path

    points = ((3, 4), (30, 31), (62, 5), (70, 44))
    for closed in (False, True):
        path = make_catmull_rom_path(points, closed)
        screen = [(path.elementAt(i).x * PT, path.elementAt(i).y * PT) for i in range(1, path.elementCount())]
        ours = [p for segment in curve_segments(Curve("c", "", points, closed)) for p in segment]
        assert [v for p in ours for v in p] == pytest.approx([v for p in screen[: len(ours)] for v in p])


def test_curve():
    item = Curve("c", "曲線", ((0, 0), (30, 30), (60, 0)), fill="#ffffff")
    first, second = curve_segments(item)
    assert first == (pytest.approx((5 * PT, 5 * PT)), pytest.approx((20 * PT, 30 * PT)), pytest.approx((30 * PT, 30 * PT)))
    assert second[2] == pytest.approx((60 * PT, 0))
    node = tree(curve_shape(item, 8, BOOK))
    assert node.find("p:nvSpPr/p:cNvPr", NS).get("id") == "8"
    assert node.find("p:spPr/a:noFill", NS) is not None  # 開いた曲線は塗らない
    assert len(node.findall(".//a:cubicBezTo", NS)) == 2 and node.find(".//a:close", NS) is None
    closed = tree(curve_shape(Curve("c", "", item.points, True, "#abcdef"), 8, BOOK))
    assert len(closed.findall(".//a:cubicBezTo", NS)) == 3 and closed.find(".//a:close", NS) is not None
    assert closed.find("p:spPr/a:solidFill/a:srgbClr", NS).get("val") == "ABCDEF"
