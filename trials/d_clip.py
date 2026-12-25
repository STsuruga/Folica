"""0-D: グラフ1つを、PowerPoint にそのまま貼れる形(図形の入った zip)にしてクリップボードに置く。"""
import common
import io
import os
import zipfile

import win32clipboard as cb
from lxml import etree
from pptx import Presentation
from pptx.util import Mm

from c_native import A, P, R, Converter

A_, P_ = '{%s}' % A, '{%s}' % P
LC = 'http://schemas.openxmlformats.org/drawingml/2006/lockedCanvas'
REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
FORMAT = cb.RegisterClipboardFormat('Art::GVML ClipFormat')


def to_drawing(node):
    """スライドの書き方(p:)を、クリップボードの書き方(a:)に直す。文字は a:txSp に入れる。"""
    new = etree.Element(node.tag.replace(P_, A_), dict(node.attrib))
    for child in node:
        if child.tag == P_ + 'nvPr':
            continue
        if child.tag == P_ + 'txBody':
            holder = etree.SubElement(new, A_ + 'txSp')
            holder.append(to_drawing(child))
            etree.SubElement(holder, A_ + 'useSpRect')
        else:
            new.append(to_drawing(child))
    new.text = node.text
    return new


def package(name, sample_path, mark, size=(100.0, 70.0)):
    """描いて、図形に直して、貼れる zip を返す。mark は、後で入れ替えるための目印。"""
    svg = os.path.join(common.OUT, f'clip_{name}.svg')
    common.render_project(sample_path, size, {'svg': svg}, dpi=300, svg_text_as_path=False)
    deck = Presentation()
    deck.slide_width, deck.slide_height = Mm(338.667), Mm(190.5)
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    Converter(slide, svg, name, 20, 40).run()
    # python-pptx の要素は .text が別の意味なので、ふつうの XML に読み直す
    group = etree.fromstring(etree.tostring(slide.shapes._spTree[-1]))
    head = group.find(f'{P_}nvGrpSpPr/{P_}cNvPr')
    head.set('name', f'{name} [{mark}]')
    frame = group.find(f'{P_}grpSpPr/{A_}xfrm')
    off, ext = frame.find(A_ + 'off').attrib, frame.find(A_ + 'ext').attrib
    root = etree.Element(A_ + 'graphic', nsmap={'a': A, 'r': R})
    canvas = etree.SubElement(etree.SubElement(root, A_ + 'graphicData', uri=LC), '{%s}lockedCanvas' % LC, nsmap={'lc': LC})
    canvas.append(etree.fromstring(f'<a:nvGrpSpPr xmlns:a="{A}"><a:cNvPr id="0" name=""/><a:cNvGrpSpPr/></a:nvGrpSpPr>'))
    canvas.append(etree.fromstring(
        f'<a:grpSpPr xmlns:a="{A}"><a:xfrm><a:off x="0" y="0"/><a:ext cx="{ext["cx"]}" cy="{ext["cy"]}"/>'
        f'<a:chOff x="{off["x"]}" y="{off["y"]}"/><a:chExt cx="{ext["cx"]}" cy="{ext["cy"]}"/></a:xfrm></a:grpSpPr>'))
    canvas.append(to_drawing(group))
    rels, media = '', {}
    for blip in root.iter(A_ + 'blip'):
        rid = blip.get('{%s}embed' % R)
        if rid not in media:
            media[rid] = slide.part.related_part(rid).blob
            rels += f'<Relationship Id="{rid}" Type="{REL}/image" Target="../media/{rid}.png"/>'
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    pr = 'http://schemas.openxmlformats.org/package/2006/relationships'
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', head + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
                   '<Override PartName="/clipboard/drawings/drawing1.xml" ContentType="application/vnd.openxmlformats-officedocument.drawing+xml"/></Types>')
        z.writestr('_rels/.rels', f'{head}<Relationships xmlns="{pr}"><Relationship Id="rId1" Type="{REL}/drawing" Target="clipboard/drawings/drawing1.xml"/></Relationships>')
        z.writestr('clipboard/drawings/drawing1.xml', etree.tostring(root, xml_declaration=True, encoding='UTF-8', standalone=True))
        if rels:
            z.writestr('clipboard/drawings/_rels/drawing1.xml.rels', f'{head}<Relationships xmlns="{pr}">{rels}</Relationships>')
        for rid, blob in media.items():
            z.writestr(f'clipboard/media/{rid}.png', blob)
    return out.getvalue()


def put(data, png=None):
    cb.OpenClipboard()
    try:
        cb.EmptyClipboard()
        cb.SetClipboardData(FORMAT, data)
        if png:
            cb.SetClipboardData(cb.RegisterClipboardFormat('PNG'), png)
    finally:
        cb.CloseClipboard()
