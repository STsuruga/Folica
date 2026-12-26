"""python-pptx のスライドに図形を足す。1枚の .pptx に書き出す。"""

import io
import os
import tempfile
from collections.abc import Iterable
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI
from pptx.oxml import parse_xml
from pptx.slide import Slide
from pptx.util import Pt

from folica.powerpoint.fonts import FontBook
from folica.powerpoint.page_shapes import Media, PageShapes
from folica.powerpoint.parts import Drawing, Notice
from folica.powerpoint.shapes import build_group
from folica.powerpoint.xml_parts import NS_A, NS_P, NS_R

_EMBED = f"{{{NS_R}}}embed"
_IMAGE = f"{NS_R}/image"
_PT_PER_MM = 72 / 25.4
_SMALLEST, _LARGEST = 72.0, 56 * 72.0  # PowerPoint のスライドの1辺(pt)


class DeckError(Exception):
    """ファイルに書き出せない。文は、そのまま画面に出せる。"""


def add_graph(slide: Slide, drawing: Drawing, name: str, left_mm: float, top_mm: float, book: FontBook | None = None) -> tuple[Notice, ...]:
    """グラフを、直せる図形のまとまりとして足す。返り値は、そのまま直せなかったことの一覧。"""
    used = [int(v) for v in slide.shapes._spTree.xpath("//p:cNvPr/@id") if v.isdigit()]
    group = build_group(drawing, name, left_mm * _PT_PER_MM, top_mm * _PT_PER_MM, max(used, default=1) + 1, book)
    _add(slide, (group.xml,), (Media(key, "png", png) for key, png in group.images))
    return group.notices


def _add(slide: Slide, shapes: Iterable[str], media: Iterable[Media]) -> None:
    names = {}
    for i, m in enumerate(media, 1):
        if m.kind == "svg":
            part = Part(PackURI(f"/ppt/media/graph{i}.svg"), "image/svg+xml", slide.part.package, m.data)
            names[m.key] = slide.part.relate_to(part, _IMAGE)
        else:
            names[m.key] = slide.part.get_or_add_image_part(io.BytesIO(m.data))[1]
    head = f'<x xmlns:p="{NS_P}" xmlns:a="{NS_A}" xmlns:r="{NS_R}">'
    root = etree.fromstring(f"{head}{''.join(shapes)}</x>", etree.XMLParser(huge_tree=True))
    for element in root.iter():
        if element.get(_EMBED) in names:
            element.set(_EMBED, names[element.get(_EMBED)])
    for shape in root:
        slide.shapes._spTree.append(parse_xml(etree.tostring(shape)))


def write_deck(page: PageShapes, path: Path | str) -> tuple[Notice, ...]:
    """一時ファイルに書き、読み直して確かめてから置き換える。途中で失敗しても、前のファイルは変わらない。"""
    target = Path(path)
    if not target.parent.is_dir():
        raise DeckError("保存先のフォルダが見つかりません。保存先を確認してからやり直してください。")
    deck = Presentation()
    sides = [min(max(v, _SMALLEST), _LARGEST) for v in (page.width, page.height)]
    deck.slide_width, deck.slide_height = map(Pt, sides)
    info = deck.core_properties
    info.author = info.last_modified_by = info.title = ""  # python-pptx の見本に入っている名前と題名
    _add(deck.slides.add_slide(deck.slide_layouts[6]), page.shapes, page.media)
    temp: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("wb", dir=target.parent, prefix=".folica-tmp-", suffix=".tmp", delete=False) as f:
            temp = Path(f.name)
            deck.save(f)
            f.flush()
            os.fsync(f.fileno())
        with open(temp, "rb") as f:
            written = Presentation(f).slides[0].shapes._spTree
        if len(written.xpath("./p:sp|./p:pic|./p:grpSp|./p:cxnSp")) != len(page.shapes):
            raise DeckError("書き出した後の確認で、中身が足りませんでした。前のファイルは変更していません。")
        os.replace(temp, target)
        temp = None
    except OSError as e:
        raise DeckError("ファイルに書き出せませんでした。PowerPoint で開いていれば閉じ、保存先の空きも確かめてください。") from e
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    if sides != [page.width, page.height]:
        limits = "PowerPoint のスライドの1辺は 25.4〜1422.4 mm なので、スライドの大きさがシートと違います。"
        return (Notice("size", f"{limits}図の大きさは変わりません。"),)
    return ()
