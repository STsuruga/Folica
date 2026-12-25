import io

import pytest
from helpers import FakeBook, open_png, png_uri, svg
from lxml import etree
from PIL import Image, PngImagePlugin

from folica.model.document import Arrow, Box, Curve, Graph, Item, Page, RichText, Run, Text
from folica.powerpoint.item_shapes import PT
from folica.powerpoint.mark import graph_mark
from folica.powerpoint.page_shapes import build_page, summarize
from folica.powerpoint.parts import Notice
from folica.powerpoint.xml_parts import NS_A, NS_P, NS_R

NS = {"a": NS_A, "p": NS_P, "r": NS_R}
SIZE = f'width="{40 * PT}pt" height="{20 * PT}pt" viewBox="0 0 80 40"'
LINE = '<path d="M 10 10 L 30 30" style="fill: none; stroke: #ff0000"/>'


def graph_svg(body: str = LINE) -> bytes:
    return svg(body, SIZE)


def graph(key: str = "g", **more) -> Graph:
    return Graph(key, "未発表の試料.gra", 10, 5, 40, 20, project="p", **more)


def box(key: str, x: float = 0, y: float = 0, **more) -> Box:
    return Box(key, key, "rect", x, y, 10, 10, fill="#ffffff", **more)


def build(*items, graphs=None, ids=None, **more):
    return build_page(Page("p", "論文用", 180.0, 100.0, items=items), graphs or {}, ids, book=FakeBook(), **more)


def names(result) -> list:
    """外側から、名前だけを並べる。まとまりは、その中の並びにする。"""

    def name(node):
        inner = [name(c) for c in node if c.tag in {f"{{{NS_P}}}{t}" for t in ("sp", "pic", "grpSp", "cxnSp")}]
        return inner or node.find("./*/p:cNvPr", NS).get("name")

    return [name(node) for node in root_of(result)]


def root_of(result):
    return etree.fromstring(f'<x xmlns:p="{NS_P}" xmlns:a="{NS_A}" xmlns:r="{NS_R}">{"".join(result.shapes)}</x>')


def test_order_hidden_and_selection():
    items = (box("a"), box("b", hidden=True), box("c"), box("d"))
    assert names(build(*items)) == ["a", "c", "d"]
    chosen = build(*items, ids={"d", "b", "a"})
    assert names(chosen) == ["a", "d"] and chosen.count == 2
    nothing = build(box("b", hidden=True))
    assert (nothing.shapes, nothing.count, nothing.skipped) == ((), 0, ())


def test_graph_has_a_mark_and_no_file_name():
    result = build(graph(), graphs={"g": graph_svg()})
    group = root_of(result)[0]
    mark = f"[{graph_mark('g')}]"
    marked = [e.get("name") for e in group.iter(f"{{{NS_P}}}cNvPr") if mark in e.get("name")]
    assert marked == [f"グラフ {mark}", f"枠 {mark}"]  # まとまりと、いちばん奥の部品
    assert "試料" not in "".join(result.shapes)
    off, ext = group.find("p:grpSpPr/a:xfrm/a:off", NS), group.find("p:grpSpPr/a:xfrm/a:ext", NS)
    assert [round(int(v) / 36000, 3) for v in (off.get("x"), off.get("y"), ext.get("cx"), ext.get("cy"))] == [10, 5, 40, 20]


def test_mark_depends_only_on_the_id():
    marks = {graph_mark(f"{i:08x}") for i in range(20000)}
    assert len(marks) == 20000 and all(len(m) == 8 and m.isalnum() for m in marks)
    assert graph_mark("a1b2c3d4") == "ZGQXWMGR"  # 前の版で貼ったグラフも見つかるように、作り方を変えない


def test_numbers_do_not_repeat_and_arrows_find_boxes_in_front():
    picture = f'<image x="0" y="0" width="80" height="40" xlink:href="{png_uri([[(1, 2, 3)]])}"/>'
    boxes = (box("b1"), box("b2", 50, 0, group="k"), box("b3", 60, 0, group="k"))
    arrow = Arrow("a", "", 0, 0, 0, 0, from_id="b1", to_id="b2")
    result = build(arrow, graph("g1"), graph("g2"), *boxes, graphs={"g1": graph_svg(picture), "g2": graph_svg(picture)})
    root = root_of(result)
    ids = [e.get("id") for e in root.iter(f"{{{NS_P}}}cNvPr")]
    assert len(set(ids)) == len(ids)
    by_id = {e.get("id"): e.get("name") for e in root.iter(f"{{{NS_P}}}cNvPr")}
    assert by_id[root.find(".//a:stCxn", NS).get("id")] == "b1" and by_id[root.find(".//a:endCxn", NS).get("id")] == "b2"
    used = [e.get(f"{{{NS_R}}}embed") for e in root.iter(f"{{{NS_A}}}blip")]
    assert len(set(used)) == 2 and sorted(used) == sorted(m.key for m in result.media)


def test_groups():
    assert names(build(box("a", group="k"), box("b", 20, group="k"), box("c", 40))) == [["a", "b"], "c"]
    assert names(build(box("a", group="k"), box("c", 40), ids={"a"})) == ["a"]  # 1つだけなら、まとまりにしない
    # 間のものと重なっていなければ、集めても見た目は同じ
    assert names(build(box("a", group="k"), box("c", 40), box("b", 20, group="k"), box("d", 40))) == ["c", ["a", "b"], "d"]
    # a と c が重なるので、a は前に出せない。b を後ろに下げる
    assert names(build(box("a", group="k"), box("c", 5), box("b", 20, group="k"))) == [["a", "b"], "c"]
    both = build(box("a", group="k"), box("c", 5), box("b", 12, group="k"))
    assert names(both) == ["a", "c", "b"] and [n.kind for n in both.notices] == ["group"]
    nested = build(box("a", group="k"), graph(group="k"), graphs={"g": graph_svg()})
    assert len(names(nested)[0]) == 2 and f"枠 [{graph_mark('g')}]" in names(nested)[0][1]


def test_group_frame_is_around_its_members():
    frame = root_of(build(box("a", 10, 20, group="k"), box("b", 50, 70, group="k")))[0].find("p:grpSpPr/a:xfrm", NS)
    numbers = [[int(v) / 36000 for v in e.attrib.values()] for e in frame]
    assert [pytest.approx(v, abs=0.001) for v in ([10, 20], [50, 60], [10, 20], [50, 60])] == numbers


def test_what_cannot_be_drawn_is_told():
    items = (box("a"), graph("none"), graph("broken"), graph("old"), Item("x", "知らないもの"))
    result = build(*items, graphs={"broken": b"<svg", "old": svg(LINE)})
    assert names(result) == ["a"] and result.count == 1
    assert [s.item_id for s in result.skipped] == ["none", "broken", "old", "x"]
    assert "まだありません" in result.skipped[0].reason and "今の大きさ" in result.skipped[2].reason


def test_what_powerpoint_cannot_hold():
    huge = RichText(((Run("a"),),), "Arial", 9000.0, "#111111")
    result = build(box("far", 1e6), box("farther", 1e300), box("a"), Text("t", "文字", 0, 0, huge))
    assert [s.item_id for s in result.skipped] == ["far", "farther"] and names(result) == ["a", "文字"]
    assert root_of(result).find(".//a:rPr", NS).get("sz") == "400000"


def test_picture():
    preview = io.BytesIO()
    info = PngImagePlugin.PngInfo()
    info.add_text("Source", "secret")
    Image.new("RGB", (4, 2), "#112233").save(preview, "PNG", pnginfo=info)
    drawn = graph_svg("<metadata>secret</metadata><title>secret</title><!-- secret --><text>a</text>" + LINE)
    result = build(graph(), box("b"), graphs={"g": drawn}, as_picture=True, previews={"g": preview.getvalue()})
    picture = root_of(result)[0]
    assert picture.tag == f"{{{NS_P}}}pic" and names(result) == [f"グラフ [{graph_mark('g')}]", "b"]
    png, vector = result.media
    assert (png.kind, vector.kind) == ("png", "svg")
    assert open_png(png.data).getpixel((0, 0)) == (0x11, 0x22, 0x33, 255)
    assert b"secret" not in png.data + vector.data and b"M 10 10 L 30 30" in vector.data
    assert picture.find(".//a:blip", NS).get(f"{{{NS_R}}}embed") == png.key
    blip = picture.find(".//{http://schemas.microsoft.com/office/drawing/2016/SVG/main}svgBlip")
    assert blip.get(f"{{{NS_R}}}embed") == vector.key
    assert [n.kind for n in result.notices] == ["svg_text"]
    for previews in (None, {"g": b"broken"}):
        assert "予備の画像" in build(graph(), graphs={"g": graph_svg()}, as_picture=True, previews=previews).skipped[0].reason


def test_notices_are_gathered():
    notices = [Notice("font", "A。", 3), Notice("mesh", "m"), Notice("font", "B。"), Notice("font", "A。", 2), Notice("mesh", "m")]
    assert summarize(notices) == (Notice("mesh", "m", 2), Notice("font", "A。ほかに 1 種類の書体や文字を替えました。", 6))
    assert summarize([Notice("font", "A。")]) == (Notice("font", "A。"),)


def test_every_kind_of_item_together():
    rich = RichText(((Run("a"),),), "Arial", 9.0, "#111111")
    items = (graph(), Text("t", "文字", 1, 1, rich), box("b"), Arrow("a", "矢印", 0, 0, 9, 9), Curve("c", "曲線", ((0, 0), (5, 5))))
    result = build(*items, graphs={"g": graph_svg()}, text_sizes={"t": (12.0, 4.0)})
    assert names(result)[1:] == ["文字", "b", "矢印", "曲線"] and result.count == 5 and result.skipped == ()
    assert (result.width, result.height) == pytest.approx((180 * PT, 100 * PT))
