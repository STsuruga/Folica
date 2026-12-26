import pytest
from helpers import FakeBook
from lxml import etree
from pptx import Presentation

from folica.model.document import Arrow, Box, Curve, Head, Page, RichText, Run, Stroke
from folica.model.geometry import PT_TO_MM
from folica.model.outline import polygon_points
from folica.powerpoint.item_shapes import PT, arrow_shape, box_shape, curve_shape
from folica.powerpoint.page_shapes import build_page
from folica.powerpoint.parts import NoticeLog
from folica.powerpoint.slide import write_deck
from folica.powerpoint.xml_parts import NS_A, NS_P, NS_R, emu

NS = {"a": NS_A, "p": NS_P}
BOOK = FakeBook()


def tree(shape):
    return etree.fromstring(f'<x xmlns:p="{NS_P}" xmlns:a="{NS_A}" xmlns:r="{NS_R}">{shape.xml}</x>')[0]


def place(node) -> tuple[float, ...]:
    off, ext = node.find("p:spPr/a:xfrm/a:off", NS), node.find("p:spPr/a:xfrm/a:ext", NS)
    return tuple(int(v) / 12700 * PT_TO_MM for v in (off.get("x"), off.get("y"), ext.get("cx"), ext.get("cy")))


def words(text: str) -> RichText:
    return RichText(((Run(text),),), "Arial", 10.0, "#111111", "center")


def test_box_opacity():
    half = tree(
        box_shape(
            Box("b", "半透明", "rect", 10, 20, 40, 16, fill="#112233", stroke=Stroke("#445566", 1.5), text=words("a"), opacity=0.5),
            7,
            BOOK,
            NoticeLog(),
        )
    )
    fill = half.find("p:spPr/a:solidFill/a:srgbClr", NS)
    assert (fill.get("val"), fill.find("a:alpha", NS).get("val")) == ("112233", "50000")
    assert half.find("p:spPr/a:ln/a:solidFill/a:srgbClr/a:alpha", NS) is None
    assert half.find("p:txBody//a:alpha", NS) is None

    clear = tree(box_shape(Box("b", "透明", "rect", 0, 0, 10, 10, fill="#112233", opacity=0.0), 7, BOOK, NoticeLog()))
    assert clear.find("p:spPr/a:noFill", NS) is not None and clear.find("p:spPr/a:solidFill", NS) is None

    oval = tree(box_shape(Box("b", "丸", "ellipse", 0, 0, 10, 10, fill="#112233", opacity=0.25), 7, BOOK, NoticeLog()))
    assert oval.find("p:spPr/a:solidFill/a:srgbClr/a:alpha", NS).get("val") == "25000"


def test_box_corners_cust_geom_and_equal_corners_stay_preset():
    uneven = Box(
        "b",
        "角違い",
        "rect",
        10,
        20,
        40,
        20,
        fill="#abcdef",
        stroke=Stroke("#222222", 1.0),
        text=words("x"),
        corners=(4.0, 0.0, 2.0, 0.0),
    )
    node = tree(box_shape(uneven, 7, BOOK, NoticeLog()))
    assert place(node) == pytest.approx((10, 20, 40, 20), abs=0.001)
    assert node.find("p:spPr/a:prstGeom", NS) is None
    cust = node.find("p:spPr/a:custGeom", NS)
    rect = cust.find("a:rect", NS)
    assert (rect.get("l"), rect.get("t"), rect.get("r"), rect.get("b")) == ("0", "0", "r", "b")
    path = cust.find("a:pathLst/a:path", NS)
    assert (path.get("w"), path.get("h")) == (str(emu(40 * PT)), str(emu(20 * PT)))
    assert len(path.findall("a:cubicBezTo", NS)) == 2 and path.find("a:close", NS) is not None
    assert len(path.findall(".//a:pt", NS)) == 11
    br_pts = [(int(p.get("x")), int(p.get("y"))) for p in path.findall("a:cubicBezTo", NS)[0].findall("a:pt", NS)]
    k = 2.0 * PT * 0.5522847498
    assert br_pts[0] == pytest.approx((emu(40 * PT), emu(18 * PT + k)), abs=1)
    assert br_pts[1] == pytest.approx((emu(38 * PT + k), emu(20 * PT)), abs=1)
    assert "".join(node.find("p:txBody", NS).itertext()) == "x"
    assert node.find("p:spPr/a:ln", NS).get("w") == str(emu(1.0))

    four = tree(box_shape(Box("b", "四隅", "rect", 0, 0, 40, 20, corners=(1.0, 2.0, 3.0, 4.0)), 7, BOOK, NoticeLog()))
    assert len(four.findall(".//a:cubicBezTo", NS)) == 4 and len(four.findall(".//a:pt", NS)) == 17

    touch = tree(box_shape(Box("b", "半円", "rect", 0, 0, 10, 10, corners=(5.0, 5.0, 0.0, 0.0)), 7, BOOK, NoticeLog()))
    assert len(touch.findall(".//a:cubicBezTo", NS)) == 2 and len(touch.findall(".//a:lnTo", NS)) == 3

    for corners, expected in (((2.0, 2.0, 2.0, 2.0), "val 20000"), ((10.0, 20.0, 30.0, 40.0), "val 50000")):
        same = tree(box_shape(Box("b", "同じ", "rect", 0, 0, 40, 10, corners=corners), 7, BOOK, NoticeLog()))
        assert same.find("p:spPr/a:custGeom", NS) is None
        assert (same.find("p:spPr/a:prstGeom", NS).get("prst"), same.find(".//a:gd", NS).get("fmla")) == ("roundRect", expected)


@pytest.mark.parametrize("sides", [3, 5, 6, 12])
def test_polygon_uses_cust_geom(sides):
    box = Box(
        "p",
        "多角形",
        "polygon",
        15,
        25,
        30,
        20,
        fill="#336699",
        stroke=Stroke("#111111", 1.0),
        text=words("P"),
        opacity=0.75,
        sides=sides,
    )
    node = tree(box_shape(box, 7, BOOK, NoticeLog()))
    assert place(node) == pytest.approx((15, 25, 30, 20), abs=0.001)
    assert node.find("p:spPr/a:prstGeom", NS) is None
    cust = node.find("p:spPr/a:custGeom", NS)
    rect = cust.find("a:rect", NS)
    assert (rect.get("l"), rect.get("t"), rect.get("r"), rect.get("b")) == ("0", "0", "r", "b")
    pts = [(int(p.get("x")), int(p.get("y"))) for p in cust.findall(".//a:pt", NS)]
    assert len(pts) == sides and cust.find(".//a:close", NS) is not None
    expected = [(emu((x - 15) * PT), emu((y - 25) * PT)) for x, y in polygon_points(box)]
    for actual, want in zip(pts, expected, strict=True):
        assert actual == pytest.approx(want, abs=1)
    assert node.find("p:spPr/a:solidFill/a:srgbClr/a:alpha", NS).get("val") == "75000"
    assert "".join(node.find("p:txBody", NS).itertext()) == "P"


@pytest.mark.parametrize("shape", ["triangle", "stealth", "arrow", "diamond", "oval"])
def test_arrow_head_shapes_and_sizes(shape):
    arrow = Arrow(
        "a",
        "矢印",
        0,
        0,
        50,
        0,
        stroke=Stroke("#000000", 1.2),
        head_start=True,
        head_end=True,
        start_head=Head(shape, "s"),
        end_head=Head(shape, "l"),
    )
    node = tree(arrow_shape(arrow, 9, {}, {}))
    head, tail = node.find(".//a:headEnd", NS), node.find(".//a:tailEnd", NS)
    assert (head.get("type"), head.get("w"), head.get("len")) == (shape, "sm", "sm")
    assert (tail.get("type"), tail.get("w"), tail.get("len")) == (shape, "lg", "lg")


def test_arrow_heads_respect_independent_ends_and_room():
    mixed = Arrow(
        "a",
        "矢印",
        0,
        0,
        50,
        0,
        stroke=Stroke("#000000", 1.2),
        head_start=True,
        head_end=True,
        start_head=Head("oval", "s"),
        end_head=Head("stealth", "l"),
    )
    node = tree(arrow_shape(mixed, 9, {}, {}))
    assert (node.find(".//a:headEnd", NS).get("type"), node.find(".//a:tailEnd", NS).get("type")) == ("oval", "stealth")

    both_short = tree(
        arrow_shape(
            Arrow(
                "a",
                "",
                0,
                0,
                3,
                0,
                stroke=Stroke("#000000", 1.2),
                head_start=True,
                head_end=True,
                start_head=Head("triangle", "l"),
                end_head=Head("triangle", "l"),
            ),
            9,
            {},
            {},
        )
    )
    assert (both_short.find(".//a:tailEnd", NS).get("w"), both_short.find(".//a:tailEnd", NS).get("len")) == ("sm", "sm")

    one_short = tree(
        arrow_shape(
            Arrow("a", "", 0, 0, 3, 0, stroke=Stroke("#000000", 1.2), head_start=False, head_end=True, end_head=Head("triangle", "l")),
            9,
            {},
            {},
        )
    )
    assert (one_short.find(".//a:tailEnd", NS).get("w"), one_short.find(".//a:tailEnd", NS).get("len")) == ("med", "lg")


def test_curve_heads_opacity_no_trim_and_ink():
    pts = ((0.0, 0.0), (30.0, 30.0), (60.0, 0.0))
    plain = curve_shape(Curve("c", "曲線", pts, stroke=Stroke("#1F77B4", 1.5)), 8, BOOK)
    headed = curve_shape(
        Curve(
            "c",
            "曲線",
            pts,
            stroke=Stroke("#1F77B4", 1.5),
            head_start=True,
            head_end=True,
            start_head=Head("diamond", "s"),
            end_head=Head("arrow", "l"),
        ),
        8,
        BOOK,
    )
    plain_node, headed_node = tree(plain), tree(headed)
    head, tail = headed_node.find(".//a:headEnd", NS), headed_node.find(".//a:tailEnd", NS)
    assert (head.get("type"), head.get("w"), head.get("len")) == ("diamond", "sm", "sm")
    assert (tail.get("type"), tail.get("w"), tail.get("len")) == ("arrow", "lg", "lg")
    # PowerPoint が矢じりを描くので、線の点は短くしない
    assert [(p.get("x"), p.get("y")) for p in headed_node.findall(".//a:pt", NS)] == [
        (p.get("x"), p.get("y")) for p in plain_node.findall(".//a:pt", NS)
    ]
    assert headed.ink[0] < plain.ink[0] and headed.ink[2] > plain.ink[2]
    assert headed.ink[1] < plain.ink[1] and headed.ink[3] > plain.ink[3]

    closed = curve_shape(
        Curve("c", "閉曲線", pts, closed=True, fill="#224466", opacity=0.25, head_start=True, head_end=True),
        8,
        BOOK,
    )
    closed_node = tree(closed)
    assert closed_node.find(".//a:headEnd", NS) is None and closed_node.find(".//a:tailEnd", NS) is None
    assert closed_node.find("p:spPr/a:solidFill/a:srgbClr/a:alpha", NS).get("val") == "25000"
    assert closed.ink == pytest.approx(
        (closed.frame[0] - 0.75, closed.frame[1] - 0.75, closed.frame[2] + 0.75, closed.frame[3] + 0.75)
    )

    clear = tree(curve_shape(Curve("c", "透明", pts, closed=True, fill="#224466", opacity=0.0), 8, BOOK))
    assert clear.find("p:spPr/a:noFill", NS) is not None and clear.find("p:spPr/a:solidFill", NS) is None


def test_arrow_does_not_connect_to_cust_geom_boxes():
    poly = Box("p", "六角", "polygon", 0, 0, 20, 20, sides=6)
    uneven = Box("u", "角違い", "rect", 50, 0, 20, 20, corners=(4.0, 0.0, 0.0, 0.0))
    plain = Box("r", "四角", "rect", 50, 40, 20, 20)
    even = Box("e", "同じ角", "rect", 0, 40, 20, 20, corners=(2.0, 2.0, 2.0, 2.0))
    items = {"p": poly, "u": uneven, "r": plain, "e": even}
    ids = {"p": 2, "u": 3, "r": 4, "e": 5}

    both_custom = tree(arrow_shape(Arrow("a", "", 0, 0, 0, 0, from_id="p", to_id="u"), 9, items, ids))
    assert both_custom.find(".//a:stCxn", NS) is None and both_custom.find(".//a:endCxn", NS) is None

    one_custom = tree(arrow_shape(Arrow("a", "", 0, 0, 0, 0, from_id="p", to_id="r"), 9, items, ids))
    assert one_custom.find(".//a:stCxn", NS) is None and one_custom.find(".//a:endCxn", NS).get("id") == "4"

    both_preset = tree(arrow_shape(Arrow("a", "", 0, 0, 0, 0, from_id="e", to_id="r"), 9, items, ids))
    assert both_preset.find(".//a:stCxn", NS).get("id") == "5" and both_preset.find(".//a:endCxn", NS).get("id") == "4"


def test_existing_rect_ellipse_and_arrow_output_unchanged():
    rect = tree(box_shape(Box("b", "四角", "rect", 10, 20, 40, 16, 0.0, "#e6eef0", Stroke("#0f4c5c", 1.5)), 7, BOOK, NoticeLog()))
    assert rect.find("p:spPr/a:prstGeom", NS).get("prst") == "rect" and rect.find(".//a:gd", NS) is None
    assert rect.find("p:spPr/a:solidFill/a:srgbClr", NS).get("val") == "E6EEF0"
    assert rect.find(".//a:alpha", NS) is None and rect.find(".//a:custGeom", NS) is None

    rounded = tree(box_shape(Box("b", "角丸", "rect", 10, 20, 40, 16, 2.0, "#e6eef0"), 7, BOOK, NoticeLog()))
    assert (rounded.find("p:spPr/a:prstGeom", NS).get("prst"), rounded.find(".//a:gd", NS).get("fmla")) == ("roundRect", "val 12500")
    assert rounded.find(".//a:alpha", NS) is None

    ellipse = tree(box_shape(Box("b", "丸", "ellipse", 0, 0, 10, 10, fill="#112233"), 7, BOOK, NoticeLog()))
    assert ellipse.find("p:spPr/a:prstGeom", NS).get("prst") == "ellipse" and ellipse.find(".//a:alpha", NS) is None

    arrow = arrow_shape(Arrow("a", "矢印", 0, 0, 50, 0, stroke=Stroke("#333333", 1.2)), 9, {}, {})
    arrow_node = tree(arrow)
    tail = arrow_node.find(".//a:tailEnd", NS)
    assert arrow_node.find(".//a:headEnd", NS) is None
    assert (tail.get("type"), tail.get("w"), tail.get("len")) == ("triangle", "med", "med")
    assert arrow.ink == pytest.approx((-5.0, -5.0, 50 * PT + 5.0, 5.0))


def test_new_shapes_open_in_python_pptx(tmp_path):
    items = (
        Box("b1", "半透明四角", "rect", 5, 5, 25, 15, fill="#112233", opacity=0.4),
        Box("b2", "透明四角", "rect", 35, 5, 25, 15, fill="#112233", stroke=Stroke("#000000", 1.0), opacity=0.0),
        Box("b3", "角違い四角", "rect", 65, 5, 30, 15, fill="#abcdef", text=words("角"), corners=(4.0, 0.0, 2.0, 0.0)),
        Box("b4", "六角形", "polygon", 5, 30, 25, 25, fill="#336699", text=words("六"), opacity=0.8, sides=6),
        Arrow(
            "a1",
            "矢印",
            0,
            0,
            0,
            0,
            from_id="b4",
            to_id="b1",
            head_start=True,
            head_end=True,
            start_head=Head("oval", "s"),
            end_head=Head("stealth", "l"),
        ),
        Curve(
            "c1",
            "矢じり曲線",
            ((40.0, 35.0), (70.0, 55.0), (100.0, 35.0)),
            head_start=True,
            head_end=True,
            start_head=Head("diamond", "s"),
            end_head=Head("arrow", "l"),
        ),
        Curve(
            "c2",
            "半透明閉曲線",
            ((110.0, 20.0), (140.0, 45.0), (120.0, 60.0)),
            closed=True,
            fill="#44aa88",
            opacity=0.6,
            head_end=True,
        ),
    )
    page = Page("p", "論文用", 180.0, 100.0, items=items)
    built = build_page(page, {}, book=BOOK)
    assert built.skipped == () and built.count == len(items)

    out = tmp_path / "new_shapes.pptx"
    assert write_deck(built, out) == ()

    slide = Presentation(out).slides[0]
    assert [s.name for s in slide.shapes] == [item.name for item in items]
    ids = slide.shapes._spTree.xpath("//p:cNvPr/@id")
    assert len(ids) == len(set(ids))
    assert len(slide.shapes._spTree.xpath(".//a:alpha")) == 3
    assert len(slide.shapes._spTree.xpath(".//a:custGeom")) == 4
    assert len(slide.shapes._spTree.xpath(".//a:headEnd")) == 2
    assert len(slide.shapes._spTree.xpath(".//a:tailEnd")) == 2


def test_large_heads_are_large_in_both_directions_unless_the_arrow_is_short():
    def end(length: float) -> tuple[str, str]:
        arrow = Arrow("a", "矢印", 10.0, 10.0, 10.0 + length, 10.0, end_head=Head("triangle", "l"))
        node = tree(arrow_shape(arrow, 1, {}, {})).find(".//a:tailEnd", NS)
        return node.get("w"), node.get("len")

    assert end(40.0) == ("lg", "lg") and end(1.0) == ("sm", "sm")
