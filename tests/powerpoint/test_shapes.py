import io
import os
import subprocess
import sys
from pathlib import Path

import pytest
from helpers import FakeBook, FakeFace, png_uri, read
from lxml import etree
from pptx import Presentation

from folica.powerpoint.shapes import NS_A, NS_P, build_group
from folica.powerpoint.slide import add_graph

NS = {"a": NS_A, "p": NS_P}
PT = 12700


def group(body: str, book=None, **place):
    result = build_group(read(body), "g", book=book or FakeBook(), **place)
    return etree.fromstring(result.xml), result


def frame_of(shape) -> tuple[float, ...]:
    off, ext = shape.find(".//a:xfrm/a:off", NS), shape.find(".//a:xfrm/a:ext", NS)
    return tuple(int(v) / PT for v in (off.get("x"), off.get("y"), ext.get("cx"), ext.get("cy")))


def test_group_has_the_size_of_the_graph_and_ids_do_not_repeat():
    root, result = group('<path d="M 10 10 L 30 10 L 30 20 z" style="fill: #ff0000; fill-opacity: 0.5"/>', left=100, top=200, first_id=7)
    assert frame_of(root.find("p:grpSpPr", NS)) == (100, 200, 100, 50)
    hidden, triangle = root.findall("p:sp", NS)
    assert frame_of(hidden) == (100, 200, 100, 50) and hidden.find("p:spPr/a:noFill", NS) is not None
    assert frame_of(triangle) == (110, 210, 20, 10)
    color = triangle.find("p:spPr/a:solidFill/a:srgbClr", NS)
    assert (color.get("val"), color.find("a:alpha", NS).get("val")) == ("FF0000", "50000")
    points = [(int(p.get("x")) / PT, int(p.get("y")) / PT) for p in triangle.iterfind(".//a:pt", NS)]
    assert points == [(0, 0), (20, 0), (20, 10)]
    ids = [e.get("id") for e in root.iter(f"{{{NS_P}}}cNvPr")]
    assert ids == ["7", "8", "9"] and result.next_id == 9


def test_background_makes_the_hidden_frame_unnecessary():
    root, _ = group('<path d="M 0 0 L 100 0 L 100 50 L 0 50 z" style="fill: #ffffff"/>')
    assert len(root.findall("p:sp", NS)) == 1


def test_marked_part_always_has_the_size_of_the_graph():
    """スライドのグラフを入れ替えるとき、目印の付いた部品で大きさを測る。"""
    ground = '<path d="M 0 0 L 100 0 L 100 50 L 0 50 z" style="fill: #ffffff"/>'
    line = '<path d="M 10 10 L 30 10" style="stroke: #000000"/>'
    for body in (ground + line, line + ground, line):
        root, _ = group(body, mark="ABC")
        parts = [s for s in root.findall("p:sp", NS) if s.find("p:nvSpPr/p:cNvPr", NS).get("name").endswith("[ABC]")]
        assert len(parts) == 1 and frame_of(parts[0]) == (0, 0, 100, 50)


def test_line_style():
    style = "fill: none; stroke: #0000ff; stroke-width: 2; stroke-dasharray: 5 3; stroke-linecap: round"
    root, _ = group(f'<path d="M 0 0 L 9 0" style="{style}"/>')
    line = root.findall("p:sp", NS)[-1].find("p:spPr/a:ln", NS)
    assert (line.get("w"), line.get("cap")) == ("25400", "rnd")
    dash = line.find("a:custDash/a:ds", NS)
    # 丸い端は、SVG では線の両側に太さの半分ずつ伸びる。PowerPoint では伸びないので、その分を長さに足す(測って決めた)
    assert (dash.get("d"), dash.get("sp")) == ("350000", "50000")
    assert line.find("a:round", NS) is not None


@pytest.mark.parametrize(
    ("cap", "gap", "written"), [("butt", 3, ("250000", "150000")), ("square", 3, ("350000", "50000")), ("round", 2, None)]
)
def test_dash_looks_the_same_with_any_line_end(cap, gap, written):
    style = f"fill: none; stroke: #0000ff; stroke-width: 2; stroke-dasharray: 5 {gap}; stroke-linecap: {cap}"
    root, _ = group(f'<path d="M 0 0 L 90 0" style="{style}"/>')
    dash = root.findall("p:sp", NS)[-1].find("p:spPr/a:ln/a:custDash/a:ds", NS)
    assert (dash is None) == (written is None)  # 隙間が埋まる点線は、つながった線
    assert dash is None or (dash.get("d"), dash.get("sp")) == written


def test_overlapping_fills_do_not_become_a_hole():
    """PowerPoint は、1つの形の中で重なった塗りを穴にする。穴は、逆回りの形だけ。"""
    square = "M {0} {0} L {1} {0} L {1} {1} L {0} {1} z "
    same, _ = group(f'<path d="{square.format(0, 20)}{square.format(10, 30)}"/>')
    assert len(same.findall(".//a:path", NS)) == 2
    hole, _ = group(f'<path d="{square.format(0, 30)}M 10 10 L 10 20 L 20 20 L 20 10 z"/>')
    assert len(hole.findall(".//a:path", NS)) == 1


def test_curve_frame_follows_the_curve_and_not_its_control_points():
    root, _ = group('<path d="M 0 30 C 0 -10 40 -10 40 30" style="fill: none; stroke: #000000"/>')
    assert frame_of(root.findall("p:sp", NS)[-1]) == pytest.approx((0, 0, 40, 30), abs=0.02)


# 文字 3 つで幅 15、高さ 12、基準線は上から 9。回した文字は、回す前の枠で書く(中心は、始まりから左へ 3、上へ 7.5)
@pytest.mark.parametrize(("angle", "place"), [(0, (20, 31, 15, 12)), (-90, (17 - 7.5, 32.5 - 6, 15, 12))])
def test_text_box_puts_the_baseline_where_the_svg_does(angle, place):
    root, _ = group(f'<text style="font-size: 10px; font-family: Arial" x="20" y="40" transform="rotate({angle} 20 40)">a&amp;b</text>')
    box = root.findall("p:sp", NS)[-1]
    assert box.find(".//a:xfrm", NS).get("rot") == (str(270 * 60000) if angle else None)
    assert frame_of(box) == pytest.approx(place)
    assert box.findtext(".//a:t", namespaces=NS) == "a&b"


def test_superscript_is_written_as_powerpoint_writes_it():
    root, _ = group(
        '<g><text><tspan x="0" y="0" style="font-size: 10px; font-family: Arial">m</tspan>'
        '<tspan x="5" y="-4" style="font-size: 7px; font-family: Arial">2</tspan></text></g>'
    )
    first, second = root.findall(".//a:rPr", NS)
    assert (first.get("sz"), first.get("baseline"), second.get("sz"), second.get("baseline")) == ("1000", None, "1000", "40000")
    assert second.find("a:latin", NS).get("typeface") == "Arial"


def test_added_to_a_slide_and_read_again():
    body = (
        f'<image xlink:href="{png_uri([[(1, 2, 3)]])}" x="1" y="1" width="8" height="8" style="opacity: 0.5"/>'
        '<text x="5" y="5" style="font-family: DejaVu Sans">α</text>'
    )
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    book = FakeBook(Verdana=FakeFace())
    for _ in range(2):
        notices = add_graph(slide, read(body), 'A & "B"', 10, 20, book)
    assert [n.kind for n in notices] == ["font"]
    data = io.BytesIO()
    deck.save(data)
    again = Presentation(data).slides[0]
    assert [s.name for s in again.shapes] == ['A & "B"'] * 2
    assert again.shapes[0].left == pytest.approx(360000, abs=1) and again.shapes[0].top == pytest.approx(720000, abs=1)
    assert again.shapes[0].shapes[1].image.size == (1, 1)
    ids = again.shapes._spTree.xpath("//p:cNvPr/@id")
    assert len(ids) == len(set(ids))


def test_qt_is_not_loaded():
    code = "import sys, folica.powerpoint.slide, folica.powerpoint.svg_reader; sys.exit(any(m.startswith('PySide6') for m in sys.modules))"
    source = Path(__file__).resolve().parents[2] / "src"
    assert subprocess.run([sys.executable, "-c", code], env={**os.environ, "PYTHONPATH": str(source)}).returncode == 0
