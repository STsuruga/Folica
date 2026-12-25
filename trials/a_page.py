"""0-A の2: 3つのグラフと番号を1ページに並べ、PDF・SVG・PNG・TIFF にして、位置と文字を確かめる。"""
import common
import os
import re
import warnings

# 画面なし(offscreen)の Qt は PC の書体を使えず、番号が消える。窓は出さないので、ふつうの Windows の方式で動かす
os.environ['QT_QPA_PLATFORM'] = 'windows'
warnings.simplefilter('ignore')
import numpy as np
from PIL import Image
from pypdf import PdfReader, PdfWriter, Transformation
from PySide6.QtCore import QMarginsF, QPointF, QSizeF
from PySide6.QtGui import QFont, QPageLayout, QPageSize, QPainter, QPdfWriter
from PySide6.QtWidgets import QApplication

from a_display import pdf_image

PAGE = (180.0, 130.0)
PLACED = [('01_line', 2.0, 4.0, 86.0, 60.0), ('19_japanese_math', 92.0, 4.0, 86.0, 60.0), ('13_heatmap', 2.0, 68.0, 120.0, 60.0)]
PT = 72 / 25.4
DPI = 600


def path(name):
    return os.path.join(common.OUT, name)


def write_labels(target):
    writer = QPdfWriter(target)
    writer.setPageLayout(QPageLayout(QPageSize(QSizeF(*PAGE), QPageSize.Unit.Millimeter, '', QPageSize.SizeMatchPolicy.ExactMatch),
                                     QPageLayout.Orientation.Portrait, QMarginsF()))
    writer.setResolution(1200)
    painter = QPainter(writer)
    font = QFont('Arial')
    font.setPointSizeF(9)
    font.setBold(True)
    painter.setFont(font)
    for i, (_name, left, top, _w, _h) in enumerate(PLACED):
        painter.drawText(QPointF((left + 1) * 1200 / 25.4, (top + 3) * 1200 / 25.4), f'({"abc"[i]})')
    painter.end()


def compose_pdf(target):
    writer = PdfWriter()
    page = writer.add_blank_page(PAGE[0] * PT, PAGE[1] * PT)
    for name, left, top, _w, h in PLACED:
        graph = PdfReader(path(f'page_{name}.pdf')).pages[0]
        page.merge_transformed_page(graph, Transformation().translate(left * PT, (PAGE[1] - top - h) * PT))
    write_labels(path('labels.pdf'))
    labels = PdfReader(path('labels.pdf')).pages[0]
    # Qt の PDF はページの大きさが 1 pt 単位に丸まる。左上でそろえる
    page.merge_transformed_page(labels, Transformation().translate(0, PAGE[1] * PT - float(labels.mediabox.height)))
    writer.compress_identical_objects()
    writer.write(target)


def compose_svg(target):
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{PAGE[0]}mm" '
             f'height="{PAGE[1]}mm" viewBox="0 0 {PAGE[0] * PT} {PAGE[1] * PT}"><rect width="100%" height="100%" fill="#fff"/>']
    for i, (name, left, top, _w, _h) in enumerate(PLACED):
        with open(path(f'page_{name}.svg'), encoding='utf-8') as f:
            svg = f.read()
        svg = re.sub(r'<metadata>.*?</metadata>', '', svg, flags=re.S)
        body = svg[svg.index('>', svg.index('<svg')) + 1:svg.rindex('</svg>')]
        body = re.sub(r'\bid="', f'id="g{i}-', body)
        body = re.sub(r'(href="#|url\(#)', rf'\g<1>g{i}-', body)
        # matplotlib の <style> は全体に効くので、群の中だけにする
        body = re.sub(r'<style type="text/css">\*\{(.*?)\}</style>', '', body)
        parts.append(f'<g id="graph{i}" style="stroke-linejoin:round;stroke-linecap:butt" '
                     f'transform="translate({left * PT} {top * PT})">{body}</g>'
                     f'<text x="{(left + 1) * PT}" y="{(top + 3) * PT}" font-family="Arial" font-weight="bold" font-size="9">({"abc"[i]})</text>')
    with open(target, 'w', encoding='utf-8') as f:
        f.write('\n'.join(parts) + '</svg>')


def shift_mm(page_image, name, left, top, w, h):
    """1つだけ描いた絵と、ページの中の絵のずれ(mm)。"""
    px = DPI / 25.4
    alone = pdf_image(path(f'page_{name}.pdf'), round(w * px), round(h * px)).mean(axis=2)
    alone = alone[200:-20, 20:-20]  # 番号が重なる上の端は除く
    best = None
    for dy in range(-4, 5):
        for dx in range(-4, 5):
            y, x = round(top * px) + 200 + dy, round(left * px) + 20 + dx
            part = page_image[y:y + alone.shape[0], x:x + alone.shape[1]]
            score = np.abs(part - alone).mean()
            if best is None or score < best[0]:
                best = (score, dx / px, dy / px)
    return best


if __name__ == '__main__':
    app = QApplication([])
    for name, _l, _t, w, h in PLACED:
        common.render_project(os.path.join(common.SAMPLES, name + '.gra'), (w, h), {f: path(f'page_{name}.{f}') for f in ('pdf', 'svg')})
    compose_pdf(path('page.pdf'))
    compose_svg(path('page.svg'))
    size = [round(side * DPI / 25.4) for side in PAGE]
    image = pdf_image(path('page.pdf'), *size)
    Image.fromarray(image).save(path('page.png'), dpi=(DPI, DPI))
    Image.fromarray(image).save(path('page.tiff'), dpi=(DPI, DPI), compression='tiff_lzw')
    gray = image.mean(axis=2)
    for item in PLACED:
        score, dx, dy = shift_mm(gray, *item)
        print(f'{item[0]:18s} ずれ 横 {dx:+.3f} mm 縦 {dy:+.3f} mm(絵の差 {score:.2f}/255)')
    for f in ('png', 'tiff'):
        with Image.open(path('page.' + f)) as im:
            print(f, im.size, im.info.get('dpi'), [round(s / im.info['dpi'][0] * 25.4, 2) for s in im.size], 'mm')
    page = PdfReader(path('page.pdf')).pages[0]
    print('ページ', [round(float(v) / PT, 2) for v in page.mediabox[2:]], 'mm')
    fonts = page['/Resources']['/Font']
    for key in fonts:
        font = fonts[key].get_object()
        inner = font['/DescendantFonts'][0].get_object() if '/DescendantFonts' in font else font
        descriptor = inner.get('/FontDescriptor', {})
        descriptor = descriptor.get_object() if hasattr(descriptor, 'get_object') else descriptor
        print('書体', font['/BaseFont'], font['/Subtype'], '埋め込み', any(k.startswith('/FontFile') for k in descriptor), '文字に戻せる', '/ToUnicode' in font)
    print('取り出した文字:', re.sub(r'\s+', ' ', page.extract_text()))
