"""PNG・TIFF・SVG の大きさ、位置、重ね順、混ざらないこと。"""

from __future__ import annotations

import io
import re
from pathlib import Path

import pytest
from lxml import etree
from PIL import Image
from pypdf import PdfWriter

from folica.export.files import ExportError
from folica.export.raster import write_page_image
from folica.export.svg import build_page_svg, write_page_svg
from folica.model.document import Box, Graph, Page, RichText, Run, Stroke, Text

NS = {"s": "http://www.w3.org/2000/svg"}
G1 = Graph(id="g1", name="吸光度", x=10.0, y=5.0, w=25.4, h=25.4, project="p")
G2 = Graph(id="g2", name="電流", x=50.0, y=5.0, w=25.4, h=25.4, project="p")


def _box(item: str, x: float, color: str, **more) -> Box:
    return Box(id=item, name=item, kind="rect", x=x, y=10.0, w=10.0, h=10.0, fill=color, stroke=None, **more)


def _page(*items, w: float = 90.0, h: float = 50.0) -> Page:
    return Page(id="p", name="1", width=w, height=h, items=items)


def _blank_pdf() -> bytes:
    writer, out = PdfWriter(), io.BytesIO()
    writer.add_blank_page(width=72, height=72)
    writer.write(out)
    return out.getvalue()


def _svg(color: str, *, size: float = 72.0, style: str = "*{stroke-linejoin: round; stroke-linecap: butt}") -> bytes:
    return f'''<?xml version="1.0"?><!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd">
<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 {size} {size}">
<metadata>2026-12-26 secret</metadata><title>secret.gra</title><defs><style type="text/css">{style}</style></defs>
<defs><path id="m1" d="M 0 0 L 9 9" style="stroke: {color}"/><clipPath id="c1"><rect width="9" height="9"/></clipPath></defs>
<g id="axes_1" clip-path="url(#c1)"><use xlink:href="#m1" style="fill: url(#m1)"/><text>距離</text></g></svg>'''.encode()


@pytest.mark.parametrize(("name", "kind"), [("a.png", "PNG"), ("a.tif", "TIFF"), ("A.TIFF", "TIFF")])
def test_picture_has_the_right_size_resolution_and_place(qapp, tmp_path: Path, name: str, kind: str) -> None:
    page = _page(_box("below", 12.0, "#D93025"), G1, _box("top", 30.0, "#1A73E8"), _box("no", 60.0, "#000000", hidden=True))
    write_page_image(page, {"g1": _blank_pdf()}, tmp_path / name, 300)
    with Image.open(tmp_path / name) as image:
        assert image.format == kind and image.mode == "RGB" and image.size == (1063, 591)
        assert [round(float(v)) for v in image.info["dpi"]] == [300, 300]
        at = lambda x, y: image.getpixel((round(x / 25.4 * 300), round(y / 25.4 * 300)))  # noqa: E731
        assert at(17, 15) == (0xD9, 0x30, 0x25) and at(35, 15) == (0x1A, 0x73, 0xE8)
        assert at(65, 15) == at(1, 1) == at(89, 49) == (255, 255, 255)
        edge = [x for x in range(300, 480) if image.getpixel((x, 177))[0] < 100]
        assert abs(edge[0] / 300 * 25.4 - 30.0) < 0.1, "左の端の位置"


def test_picture_refuses_what_it_cannot_make(qapp, tmp_path: Path) -> None:
    old = tmp_path / "a.png"
    old.write_bytes(b"old")
    for page, graphs, dpi in ((_page(w=1000.0, h=1000.0), {}, 1200), (_page(G1), {}, 300)):
        with pytest.raises(ExportError):
            write_page_image(page, graphs, old, dpi)
    assert old.read_bytes() == b"old" and [p.name for p in tmp_path.iterdir()] == ["a.png"]
    with pytest.raises(ExportError, match="tif"):
        write_page_image(_page(), {}, tmp_path / "a.gif", 300)
    with pytest.raises(ExportError, match="フォルダ"):
        write_page_image(_page(), {}, tmp_path / "none" / "a.png", 300)


def test_svg_keeps_order_text_and_size(qapp, tmp_path: Path) -> None:
    words = Text(id="t", name="t", x=5.0, y=40.0, text=RichText(((Run("試料"),),), "Arial", 10.0, "#111111"))
    page = _page(_box("a", 1.0, "#d93025"), G1, _box("b", 30.0, "#1a73e8"), G2, words)
    write_page_svg(page, {"g1": _svg("#ff0000"), "g2": _svg("#00ff00")}, tmp_path / "a.svg")
    data = (tmp_path / "a.svg").read_bytes()
    root = etree.fromstring(data)
    assert (root.get("width"), root.get("height")) == ("90mm", "50mm")
    assert [g.get("id") for g in root.findall("s:g", NS)] == [None, "graph1", None, "graph2", None]
    assert [t.text.strip() for t in root.iterfind(".//s:text", NS)] == ["距離", "距離", "試料"]
    assert root.findall("s:g", NS)[1].get("transform") == f"translate({10 / 25.4 * 72:.6f} {5 / 25.4 * 72:.6f})"
    for hidden in (b"secret", b"Qt", "吸光度".encode(), b"DOCTYPE"):
        assert hidden not in data


def test_two_graphs_never_share_parts_or_styles(qapp) -> None:
    root = etree.fromstring(build_page_svg(_page(G1, G2), {"g1": _svg("#ff0000"), "g2": _svg("#00ff00")}))
    ids = root.xpath("//@id")
    assert len(ids) == len(set(ids)) and not root.findall(".//s:style", NS)
    text = etree.tostring(root).decode()
    used = set(re.findall(r"url\(#([^)]+)\)", text)) | set(re.findall(r'href="#([^"]+)"', text))
    assert used <= set(ids) and {"graph1-m1", "graph2-m1", "graph1-c1", "graph2-frame"} <= used
    assert text.count("stroke-linejoin: round; stroke-linecap: butt") == 2, "全部に効く決まりは、グラフごとの属性にする"


@pytest.mark.parametrize("data", [None, b"broken", b"<svg/>", _svg("#ff0000", size=80.0), _svg("#ff0000", style="path{fill:red}")])
def test_bad_graph_svg_writes_nothing(qapp, tmp_path: Path, data) -> None:
    with pytest.raises(ExportError, match="吸光度"):
        write_page_svg(_page(G1), {} if data is None else {"g1": data}, tmp_path / "a.svg")
    assert not list(tmp_path.iterdir())


def test_dashes_are_as_long_as_on_the_screen(qapp) -> None:
    boxes = [Box(id=d, name=d, kind="rect", x=5.0, y=5.0, w=40.0, h=20.0, stroke=Stroke("#111111", 2.0, d)) for d in ("dash", "dot")]
    root = etree.fromstring(build_page_svg(_page(*boxes), {}))
    lines = [g for g in root.iterfind(".//s:g", NS) if g.get("stroke-dasharray") and g.find("s:path", NS) is not None]
    width = 2.0 / 72 * 25.4
    found = [[float(v) for v in g.get("stroke-dasharray").split(",")] for g in lines]
    assert found == [pytest.approx([3 * width, 2 * width], rel=1e-4), pytest.approx([width, 1.5 * width], rel=1e-4)]


def test_words_can_become_shapes_at_the_same_place(qapp) -> None:
    words = Text(id="t", name="t", x=5.0, y=20.0, text=RichText(((Run("試料 A"),),), "Arial", 10.0, "#d93025"))
    root = etree.fromstring(build_page_svg(_page(words), {}, as_shapes=True))
    assert not root.findall(".//s:text", NS) and "試料" not in etree.tostring(root, encoding="unicode")
    path = root.find(".//s:path", NS)
    numbers = [float(v) for v in re.findall(r"-?[0-9.]+(?:e-?[0-9]+)?", path.get("d"))]
    assert len(numbers) > 100
    owner = path.getparent()
    assert "#d93025" in (path.get("fill"), owner.get("fill"))
    a, _b, _c, d, e, f = (float(v) for v in re.findall(r"-?[0-9.]+", owner.get("transform")))
    xs, ys = [(a * x + e) / 100 for x in numbers[::2]], [(d * y + f) / 100 for y in numbers[1::2]]
    assert 5.0 <= min(xs) and max(xs) < 20.0 and 20.0 <= min(ys) and max(ys) < 26.0
