"""グラフを「図」(SVG に、予備の PNG を付けたもの)にする。"""

import io

from lxml import etree
from PIL import Image

from folica.powerpoint.images import to_png
from folica.powerpoint.parts import Box, Notice
from folica.powerpoint.xml_parts import NS_A, NS_R, named, point, size

_SVG_BLIP = "{96DAC541-7B7A-43D3-8B79-37D633B846F1}"
_NS_SVG_BLIP = "http://schemas.microsoft.com/office/drawing/2016/SVG/main"
_NOT_SHOWN = ("metadata", "title", "desc")


class PictureError(Exception):
    """図にできない。文は、そのまま画面に出せる。"""


def png_shape(name: str, shape_id: int, box: Box, key: str) -> str:
    """置いた画像。key は PNG の r:embed の名前。"""
    return (
        f'<p:pic><p:nvPicPr>{named(shape_id, name)}<p:cNvPicPr><a:picLocks xmlns:a="{NS_A}" noChangeAspect="1"/></p:cNvPicPr><p:nvPr/>'
        f'</p:nvPicPr><p:blipFill><a:blip r:embed="{key}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
        f"<p:spPr><a:xfrm>{point('a:off', *box[:2])}{size('a:ext', box[2] - box[0], box[3] - box[1])}</a:xfrm>"
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>'
    )


def picture_shape(
    svg: bytes, preview: bytes | None, name: str, shape_id: int, box: Box, keys: tuple[str, str]
) -> tuple[str, bytes, bytes, Notice | None]:
    """(XML, PNG, SVG, 知らせ)を返す。svg は、read_svg で読めることを確かめたもの。keys は PNG と SVG の r:embed の名前。"""
    if preview is None:
        raise PictureError("グラフの予備の画像がまだありません。絵が出てから、もう一度やり直してください。")
    try:
        with Image.open(io.BytesIO(preview)) as image:
            png = to_png(image.convert("RGBA"))
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as e:
        raise PictureError("グラフの予備の画像が壊れていて読めません。グラフを描き直してください。") from e
    root = etree.fromstring(svg, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True, remove_comments=True))
    # 日時や題名は、スライドを渡した相手に見えるので入れない
    for element in [e for tag in _NOT_SHOWN for e in root.iter(f"{{*}}{tag}")]:
        element.getparent().remove(element)
    notice = None
    if next(root.iter("{*}text"), None) is not None:
        notice = Notice("svg_text", "図の中の文字は、書体が PowerPoint に無いと、別の書体で出ることがあります。")
    vector = f'<asvg:svgBlip xmlns:asvg="{_NS_SVG_BLIP}" xmlns:r="{NS_R}" r:embed="{keys[1]}"/>'
    ext = f'<a:extLst><a:ext uri="{_SVG_BLIP}">{vector}</a:ext></a:extLst>'
    xml = (
        f'<p:pic><p:nvPicPr>{named(shape_id, name)}<p:cNvPicPr><a:picLocks xmlns:a="{NS_A}" noChangeAspect="1"/></p:cNvPicPr><p:nvPr/>'
        f'</p:nvPicPr><p:blipFill><a:blip r:embed="{keys[0]}">{ext}</a:blip><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
        f"<p:spPr><a:xfrm>{point('a:off', *box[:2])}{size('a:ext', box[2] - box[0], box[3] - box[1])}</a:xfrm>"
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>'
    )
    return xml, png, etree.tostring(root, xml_declaration=True, encoding="UTF-8"), notice
