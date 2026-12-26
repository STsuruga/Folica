"""何枚かのシートを、まとめて書き出す。"""

from __future__ import annotations

import os
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image
from pptx import Presentation
from pypdf import PdfReader, PdfWriter

from folica.export import files as export_files
from folica.export.files import ExportError
from folica.export.pdf import write_pages_pdf
from folica.export.raster import _draw, write_pages_image
from folica.export.svg import write_pages_svg
from folica.model.document import Box, Document, Graph, Page, Project
from folica.powerpoint.output import PowerPointError, save_pages

COLORS = ((200, 30, 30), (30, 140, 30), (30, 30, 200))


def _doc(*, graph_on: int | None = None) -> Document:
    pages = []
    for i, rgb in enumerate(COLORS):
        color = "#{:02X}{:02X}{:02X}".format(*rgb)
        items = (Box(f"b{i}", f"四角{i + 1}", "rect", 10.0, 10.0, 40.0, 30.0, fill=color, stroke=None),)
        if graph_on == i:
            items += (Graph("g", "吸収", 60.0, 10.0, 30.0, 20.0, "j"),)
        pages.append(Page(f"p{i}", "図", 100.0, 60.0, items=items, tab="t"))
    return Document(tuple(pages), {"j": Project("j", "a.gra", b"{}")} if graph_on is not None else {})


def _targets(folder: Path, suffix: str) -> tuple[Path, ...]:
    return tuple(folder / f"図_{i + 1}{suffix}" for i in range(3))


def _middle(path: Path) -> tuple[int, int, int]:
    with Image.open(path) as image:
        rgb = image.convert("RGB")
        return rgb.getpixel((round(rgb.width * 0.3), round(rgb.height * 25 / 60)))  # 四角の真ん中


def test_pdf_has_one_page_for_each_sheet_in_order(qapp, tmp_path: Path) -> None:
    doc, target = _doc(), tmp_path / "図.pdf"
    write_pages_pdf(doc.pages, {}, target, doc=doc)
    pages = PdfReader(target).pages
    assert len(pages) == 3
    assert all(float(p.mediabox.width) * 25.4 / 72 == pytest.approx(100.0, abs=0.01) for p in pages)

    # 1枚ずつの絵が、そのシートの色になっている(順と中身が入れ替わっていない)
    for i, page in enumerate(pages):
        writer, out = PdfWriter(), BytesIO()
        writer.add_page(page)
        writer.write(out)
        got = _draw(out.getvalue(), (200, 120)).convert("RGB").getpixel((60, 50))
        assert all(abs(a - b) <= 6 for a, b in zip(got, COLORS[i], strict=True))


@pytest.mark.parametrize("suffix", [".png", ".tif"])
def test_images_are_one_file_for_each_sheet(qapp, tmp_path: Path, suffix: str) -> None:
    doc, targets = _doc(), _targets(tmp_path, suffix)
    write_pages_image(doc.pages, {}, targets, 150, doc=doc)
    for target, rgb in zip(targets, COLORS, strict=True):
        assert all(abs(a - b) <= 6 for a, b in zip(_middle(target), rgb, strict=True))
    assert sorted(p.name for p in tmp_path.iterdir()) == [t.name for t in targets]


def test_svg_is_one_file_for_each_sheet(qapp, tmp_path: Path) -> None:
    doc, targets = _doc(), _targets(tmp_path, ".svg")
    write_pages_svg(doc.pages, {}, targets, doc=doc)
    for target, rgb in zip(targets, COLORS, strict=True):
        assert "#{:02x}{:02x}{:02x}".format(*rgb) in target.read_text(encoding="utf-8").lower()


def test_powerpoint_has_one_slide_for_each_sheet_in_order(tmp_path: Path) -> None:
    doc, target = _doc(), tmp_path / "図.pptx"
    outcome = save_pages(doc.pages, {}, target, doc=doc)
    assert outcome.count == 3 and not outcome.skipped
    slides = Presentation(target).slides
    assert [[s.name for s in slide.shapes] for slide in slides] == [["四角1"], ["四角2"], ["四角3"]]


def test_the_same_graph_picture_can_be_on_several_slides(tmp_path: Path) -> None:
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="30mm" height="20mm" viewBox="0 0 30 20"><path d="M1 1L9 9" stroke="#000"/></svg>'
    image = tmp_path / "a.png"
    Image.new("RGB", (30, 20), "white").save(image)
    pages = tuple(
        Page(f"p{i}", "図", 100.0, 60.0, items=(Graph(f"g{i}", f"グラフ{i}", 10.0, 10.0, 30.0, 20.0, "j"),), tab="t") for i in range(2)
    )
    doc = Document(pages, {"j": Project("j", "a.gra", b"{}")})
    target = tmp_path / "図.pptx"
    save_pages(pages, {"g0": svg, "g1": svg}, target, as_picture=True,
               previews={"g0": image.read_bytes(), "g1": image.read_bytes()}, doc=doc)
    deck = Presentation(target)
    names = [str(p.partname) for p in deck.part.package.iter_parts()]
    assert len(names) == len(set(names))  # 同じ名前の部品が2つあると、PowerPoint で開けない
    assert [len(s.shapes) for s in deck.slides] == [1, 1]


@pytest.mark.parametrize("kind", ["pdf", "image", "svg", "pptx"])
def test_nothing_is_written_when_one_sheet_cannot_be_made(qapp, tmp_path: Path, kind: str) -> None:
    doc = _doc(graph_on=2)  # 3枚目のグラフの絵を渡さない
    with pytest.raises((ExportError, PowerPointError)) as caught:
        if kind == "pdf":
            write_pages_pdf(doc.pages, {}, tmp_path / "図.pdf", doc=doc)
        elif kind == "image":
            write_pages_image(doc.pages, {}, _targets(tmp_path, ".png"), 72, doc=doc)
        elif kind == "svg":
            write_pages_svg(doc.pages, {}, _targets(tmp_path, ".svg"), doc=doc)
        else:
            save_pages(doc.pages, {}, tmp_path / "図.pptx", doc=doc)
    assert str(caught.value).startswith("シート「図 3」") and "吸収" in str(caught.value)
    assert list(tmp_path.iterdir()) == []


def test_tells_which_files_were_placed_when_it_stops_halfway(qapp, tmp_path: Path, monkeypatch) -> None:
    doc, targets = _doc(), _targets(tmp_path, ".png")
    targets[1].write_bytes(b"before")
    real = os.replace

    def replace(source, target) -> None:
        if Path(target) == targets[1]:
            raise PermissionError(13, "使用中")
        real(source, target)

    monkeypatch.setattr(export_files.os, "replace", replace)
    with pytest.raises(ExportError) as caught:
        write_pages_image(doc.pages, {}, targets, 72, doc=doc)
    assert "書き出せたもの: 「図_1.png」" in str(caught.value)
    assert "まだのもの: 「図_2.png」、「図_3.png」" in str(caught.value)
    assert targets[1].read_bytes() == b"before"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["図_1.png", "図_2.png"]  # 作りかけは残さない
