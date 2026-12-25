"""0-C: SVG の図(予備の PNG 付き)と文字・矢印・四角を入れた .pptx を作る。"""
import common
import os

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI
from pptx.oxml import parse_xml
from pptx.oxml.ns import qn
from pptx.util import Mm, Pt

IMAGE_REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/image'
GRAPHS = [('01_line', 12, 30), ('19_japanese_math', 122, 30), ('13_heatmap', 232, 30)]
SIZE = (100.0, 70.0)


def add_graph(slide, index, name, left, top):
    out = {f: os.path.join(common.OUT, f'slide_{name}.{f}') for f in ('png', 'svg')}
    common.render_project(os.path.join(common.SAMPLES, name + '.gra'), SIZE, out, dpi=300)
    picture = slide.shapes.add_picture(out['png'], Mm(left), Mm(top), Mm(SIZE[0]), Mm(SIZE[1]))
    picture.name = name
    with open(out['svg'], 'rb') as f:
        part = Part(PackURI(f'/ppt/media/graph{index}.svg'), 'image/svg+xml', slide.part.package, f.read())
    rel = slide.part.relate_to(part, IMAGE_REL)
    blip = picture._element.find('.//' + qn('a:blip'))
    blip.append(parse_xml(
        '<a:extLst xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        '<a:ext uri="{96DAC541-7B7A-43D3-8B79-37D633B846F1}">'
        '<asvg:svgBlip xmlns:asvg="http://schemas.microsoft.com/office/drawing/2016/SVG/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        f'r:embed="{rel}"/></a:ext></a:extLst>'))


if __name__ == '__main__':
    deck = Presentation()
    deck.slide_width, deck.slide_height = Mm(338.667), Mm(190.5)
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    for i, (name, left, top) in enumerate(GRAPHS):
        add_graph(slide, i, name, left, top)
    box = slide.shapes.add_textbox(Mm(12), Mm(8), Mm(200), Mm(15))
    box.name = 'title'
    box.text_frame.text = '見本のスライド (a)(b)(c)'
    box.text_frame.paragraphs[0].runs[0].font.size = Pt(28)
    arrow = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Mm(60), Mm(130), Mm(120), Mm(110))
    arrow.name = 'arrow'
    arrow.line.width = Pt(3)
    arrow.line.color.rgb = RGBColor(0xD6, 0x27, 0x28)
    arrow.line._get_or_add_ln().append(parse_xml(
        '<a:tailEnd xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" type="triangle"/>'))
    rect = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Mm(130), Mm(115), Mm(60), Mm(25))
    rect.name = 'box'
    rect.text_frame.text = '四角の中の文字'
    deck.save(os.path.join(common.OUT, 'slide.pptx'))
    print('slide.pptx を作った')
