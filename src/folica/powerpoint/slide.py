"""python-pptx のスライドに、グラフを1つ足す。"""

import io

from lxml import etree
from pptx.oxml import parse_xml
from pptx.slide import Slide

from folica.powerpoint.fonts import FontBook
from folica.powerpoint.parts import Drawing, Notice
from folica.powerpoint.shapes import NS_R, build_group

_EMBED = f"{{{NS_R}}}embed"
_PT_PER_MM = 72 / 25.4


def add_graph(slide: Slide, drawing: Drawing, name: str, left_mm: float, top_mm: float, book: FontBook | None = None) -> tuple[Notice, ...]:
    """グラフを、直せる図形のまとまりとして足す。返り値は、そのまま直せなかったことの一覧。"""
    used = [int(v) for v in slide.shapes._spTree.xpath("//p:cNvPr/@id") if v.isdigit()]
    group = build_group(drawing, name, left_mm * _PT_PER_MM, top_mm * _PT_PER_MM, max(used, default=1) + 1, book)
    names = {key: slide.part.get_or_add_image_part(io.BytesIO(png))[1] for key, png in group.images}
    root = etree.fromstring(group.xml)
    for element in root.iter():
        if element.get(_EMBED) in names:
            element.set(_EMBED, names[element.get(_EMBED)])
    slide.shapes._spTree.append(parse_xml(etree.tostring(root)))
    return group.notices
