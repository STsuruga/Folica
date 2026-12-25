"""PowerPoint が図形をコピーするときと同じ形のデータ(zip)を作る。

この形の公式の説明は確かめていない。PowerPoint がクリップボードに置いたものを見て、同じに作った(docs/trial-results.md の 0-D)。
"""

import io
import zipfile

from lxml import etree

from folica.powerpoint.page_shapes import PageShapes
from folica.powerpoint.xml_parts import NS_A, NS_P, NS_R, point, size

_A, _P = f"{{{NS_A}}}", f"{{{NS_P}}}"
_LOCKED = "http://schemas.openxmlformats.org/drawingml/2006/lockedCanvas"
_PACKAGE = "http://schemas.openxmlformats.org/package/2006"
_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
_TYPES = (
    f'{_HEAD}<Types xmlns="{_PACKAGE}/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
    '<Default Extension="svg" ContentType="image/svg+xml"/><Override PartName="/clipboard/drawings/drawing1.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.drawing+xml"/></Types>'
)


def pack(page: PageShapes) -> bytes:
    left, top, right, bottom = page.frame
    place = size("a:ext", right - left, bottom - top)
    inner = point("a:chOff", left, top) + size("a:chExt", right - left, bottom - top)
    whole = f'<x xmlns:p="{NS_P}" xmlns:a="{NS_A}" xmlns:r="{NS_R}">{"".join(page.shapes)}</x>'
    slide = etree.fromstring(whole, etree.XMLParser(huge_tree=True))
    root = etree.fromstring(
        f'<a:graphic xmlns:a="{NS_A}" xmlns:r="{NS_R}"><a:graphicData uri="{_LOCKED}"><lc:lockedCanvas xmlns:lc="{_LOCKED}">'
        f'<a:nvGrpSpPr><a:cNvPr id="0" name=""/><a:cNvGrpSpPr/></a:nvGrpSpPr><a:grpSpPr><a:xfrm>{point("a:off", 0, 0)}{place}{inner}'
        "</a:xfrm></a:grpSpPr></lc:lockedCanvas></a:graphicData></a:graphic>"
    )
    root[0][0].extend(_to_drawing(shape) for shape in slide)
    links = "".join(f'<Relationship Id="{m.key}" Type="{NS_R}/image" Target="../media/{m.key}.{m.kind}"/>' for m in page.media)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", _TYPES)
        z.writestr("_rels/.rels", _links(f'<Relationship Id="rId1" Type="{NS_R}/drawing" Target="clipboard/drawings/drawing1.xml"/>'))
        z.writestr("clipboard/drawings/drawing1.xml", etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True))
        if links:
            z.writestr("clipboard/drawings/_rels/drawing1.xml.rels", _links(links))
        for m in page.media:
            z.writestr(f"clipboard/media/{m.key}.{m.kind}", m.data)
    return out.getvalue()


def _links(body: str) -> str:
    return f'{_HEAD}<Relationships xmlns="{_PACKAGE}/relationships">{body}</Relationships>'


def _to_drawing(node: etree._Element) -> etree._Element:
    """スライドの書き方(p:)を、クリップボードの書き方(a:)に直す。文字は a:txSp に入れる。"""
    new = etree.Element(node.tag.replace(_P, _A), dict(node.attrib))
    new.text = node.text
    for child in node:
        if child.tag == _P + "nvPr":
            continue
        if child.tag == _P + "txBody":
            holder = etree.SubElement(new, _A + "txSp")
            holder.append(_to_drawing(child))
            etree.SubElement(holder, _A + "useSpRect")
        else:
            new.append(_to_drawing(child))
    return new
