"""貼り付けの形、クリップボード、.pptx。本物のクリップボードには触らない。"""

import io
import sys
import types
import zipfile

import pytest
from lxml import etree
from pptx import Presentation
from test_page_shapes import box, graph, graph_svg

from folica.model.document import Arrow, Page
from folica.powerpoint import clipboard, output, slide
from folica.powerpoint.clip_format import pack
from folica.powerpoint.clipboard import ClipboardError, put_shapes
from folica.powerpoint.output import PowerPointError, copy_page, save_page
from folica.powerpoint.page_shapes import build_page
from folica.powerpoint.xml_parts import NS_A, NS_P, NS_R

NS = {"a": NS_A, "lc": "http://schemas.openxmlformats.org/drawingml/2006/lockedCanvas"}
MESH = "".join(f'<path d="M {i % 20} {i // 20} h 1 v 1 h -1 z" style="fill: #ff0000"/>' for i in range(300))


def page(*items, width=180.0, height=100.0) -> Page:
    return Page("p", "論文用", width, height, items=items)


def preview() -> bytes:
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (4, 2)).save(out, "PNG")
    return out.getvalue()


def test_clipboard_package():
    items = (graph(), Arrow("a", "", 0, 0, 0, 0, from_id="b", to_id="c"), box("b", 60, 5), box("c", 90, 5))
    data = pack(build_page(page(*items), {"g": graph_svg(f'<g id="map">{MESH}</g>')}))
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert z.testzip() is None
        root = etree.fromstring(z.read("clipboard/drawings/drawing1.xml"))
        links = etree.fromstring(z.read("clipboard/drawings/_rels/drawing1.xml.rels"))
        files = {link.get("Id"): z.read(link.get("Target").replace("..", "clipboard")) for link in links}
    canvas = root.find("a:graphicData/lc:lockedCanvas", NS)
    assert [etree.QName(c).localname for c in canvas] == ["nvGrpSpPr", "grpSpPr", "grpSp", "cxnSp", "sp", "sp"]
    frame = canvas.find("a:grpSpPr/a:xfrm", NS)
    assert [round(int(v) / 36000, 3) for e in frame for v in e.attrib.values()] == [0, 0, 90, 20, 10, 5, 90, 20]
    assert NS_P not in {etree.QName(e).namespace for e in root.iter()}  # スライドの書き方(p:)が残っていない
    assert not list(root.iter("{*}nvPr"))  # クリップボードの形には無い
    used = {e.get(f"{{{NS_R}}}embed") for e in root.iter(f"{{{NS_A}}}blip")}
    assert used == files.keys() and all(v.startswith(b"\x89PNG") for v in files.values())


def test_text_is_put_the_way_the_clipboard_wants():
    from test_item_shapes import words

    data = pack(build_page(page(box("b", text=words(["箱"]))), {}))
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        shape = etree.fromstring(z.read("clipboard/drawings/drawing1.xml")).find(".//lc:lockedCanvas/a:sp", NS)
        assert "clipboard/drawings/_rels/drawing1.xml.rels" not in z.namelist()
    assert [etree.QName(c).localname for c in shape.find("a:txSp", NS)] == ["txBody", "useSpRect"]
    assert "".join(shape.itertext()) == "箱"


def test_copy(monkeypatch):
    put = []
    monkeypatch.setattr(output, "put_shapes", put.append)
    result = copy_page(page(box("b"), graph()), {})
    assert (result.count, len(result.skipped), len(put)) == (1, 1, 1)
    for items, words in (((), "渡すものがありません"), ((graph(),), "まだありません")):
        with pytest.raises(PowerPointError, match=words):
            copy_page(page(*items), {})
    assert len(put) == 1  # 渡すものが無いときは、クリップボードを変えない

    def busy(_data):
        raise ClipboardError("使っている")

    monkeypatch.setattr(output, "put_shapes", busy)
    with pytest.raises(PowerPointError, match="使っている"):
        copy_page(page(box("b")), {})


class FakeClipboard(types.ModuleType):
    def __init__(self, busy: int = 0, broken: bool = False):
        super().__init__("win32clipboard")
        self.busy, self.broken, self.calls = busy, broken, []
        self.names, self.inside, self.count = {}, {}, 0

    def RegisterClipboardFormat(self, name):
        if name not in self.names.values():
            self.names[0xC000 + len(self.names)] = name
        return next(kind for kind, known in self.names.items() if known == name)

    def GetClipboardFormatName(self, kind):
        return self.names[kind]

    def EnumClipboardFormats(self, after):
        kinds = [0, *self.inside, 0]
        return kinds[kinds.index(after) + 1]

    def GetClipboardData(self, kind):
        return self.inside.get(kind, self.inside.get(13))

    def GetClipboardSequenceNumber(self):
        return self.count

    def OpenClipboard(self):
        self.busy -= 1
        if self.busy >= 0:
            raise OSError("busy")
        self.calls.append("open")

    def EmptyClipboard(self):
        self.calls.append("empty")
        self.inside = {}
        self.count += 1

    def SetClipboardData(self, kind, data):
        if self.broken:
            raise OSError("broken")
        self.calls.append((self.names.get(kind, kind), data))
        self.inside[kind] = data
        self.count += 1

    def CloseClipboard(self):
        self.calls.append("close")


@pytest.fixture
def fake(monkeypatch):
    def use(**kinds) -> FakeClipboard:
        board, errors = FakeClipboard(**kinds), types.ModuleType("pywintypes")
        errors.error = OSError
        monkeypatch.setitem(sys.modules, "win32clipboard", board)
        monkeypatch.setitem(sys.modules, "pywintypes", errors)
        monkeypatch.setattr(clipboard.sys, "platform", "win32")
        monkeypatch.setattr(clipboard, "_WAIT", 0)
        return board

    return use


def test_clipboard_waits_and_always_closes(fake):
    board = fake(busy=3)
    put_shapes(b"zip")
    assert board.calls == ["open", "empty", ("Art::GVML ClipFormat", b"zip"), "close"]
    board = fake(busy=1000)
    with pytest.raises(ClipboardError, match="ほかのアプリ"):
        put_shapes(b"zip")
    assert board.calls == []
    board = fake(broken=True)
    with pytest.raises(ClipboardError, match="置けません"):
        put_shapes(b"zip")
    assert board.calls[-1] == "close"


def test_clipboard_is_put_back(fake):
    board = fake()
    html = board.RegisterClipboardFormat("HTML Format")
    before = {1: b"abc", 13: "abc", html: b"<b>abc</b>", 2: 99, 8: b"dib"}
    board.inside = dict(before)
    assert clipboard.can_put_back()
    kept = clipboard.remember()
    ours = put_shapes(b"zip")
    assert clipboard.is_still(ours) and clipboard.put_back(kept, ours)
    # 1 と 2 は、Windows が 13 と 8 から作り直す
    assert board.inside == {13: "abc", html: b"<b>abc</b>", 8: b"dib"}


def test_clipboard_from_office_cannot_be_put_back(fake):
    board = fake()
    board.inside = {13: "abc", board.RegisterClipboardFormat("Ole Private Data"): b"?", 3: b"meta"}
    assert not clipboard.can_put_back()
    kept = clipboard.remember()
    assert not kept.complete and dict(kept.data) == {13: "abc"}


def test_newer_copy_is_kept(fake):
    board = fake()
    kept = clipboard.remember()
    ours = put_shapes(b"zip")
    board.EmptyClipboard()
    board.SetClipboardData(13, "ユーザーが後でコピーしたもの")
    assert not clipboard.is_still(ours) and not clipboard.put_back(kept, ours)
    assert board.inside == {13: "ユーザーが後でコピーしたもの"}


def test_deck(tmp_path):
    path = tmp_path / "図.pptx"
    items = (graph("g1"), graph("g2", group="k"), box("b", 60, 5, group="k"), box("c", 90, 5))
    graphs = {"g1": graph_svg(f'<g id="map">{MESH}</g>'), "g2": graph_svg()}
    assert save_page(page(*items), graphs, path).count == 4
    deck = Presentation(path)
    assert (deck.slide_width.mm, deck.slide_height.mm, len(deck.slides)) == (pytest.approx(180, abs=0.01), pytest.approx(100, abs=0.01), 1)
    shapes = deck.slides[0].shapes
    assert [s.shape_type.name for s in shapes] == ["GROUP", "GROUP", "AUTO_SHAPE"]
    assert (shapes[0].left.mm, shapes[0].top.mm) == (pytest.approx(10, abs=0.01), pytest.approx(5, abs=0.01))
    picture = next(s for s in shapes[0].shapes if s.shape_type.name == "PICTURE")
    assert picture.image.blob.startswith(b"\x89PNG")
    assert (deck.core_properties.author, deck.core_properties.title) == ("", "")
    save_page(page(graph("g1")), graphs, path, as_picture=True, previews={"g1": preview()})
    with zipfile.ZipFile(path) as z:
        assert any(n.endswith(".svg") for n in z.namelist()) and b"image/svg+xml" in z.read("[Content_Types].xml")
    assert [p.name for p in tmp_path.iterdir()] == ["図.pptx"]


@pytest.mark.parametrize("step", ["replace", "fsync", "count"])
def test_old_deck_survives_a_failure(tmp_path, monkeypatch, step):
    path = tmp_path / "a.pptx"
    path.write_bytes(b"old")

    def fail(*_args):
        raise PermissionError("in use")

    if step == "count":
        monkeypatch.setattr(slide, "_add", lambda *_args: None)  # 図形が抜けた
    else:
        monkeypatch.setattr(slide.os, step, fail)
    with pytest.raises(PowerPointError):
        save_page(page(box("b")), {}, path)
    assert path.read_bytes() == b"old" and [p.name for p in tmp_path.iterdir()] == ["a.pptx"]


def test_deck_folder_and_size(tmp_path):
    with pytest.raises(PowerPointError, match="フォルダ"):
        save_page(page(box("b")), {}, tmp_path / "none" / "a.pptx")
    result = save_page(page(box("b"), width=20.0, height=2000.0), {}, tmp_path / "a.pptx")
    deck = Presentation(tmp_path / "a.pptx")
    assert [n.kind for n in result.notices] == ["size"] and (deck.slide_width.inches, deck.slide_height.inches) == (1, 56)
