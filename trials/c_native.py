"""0-C の2: Graphica の SVG を、PowerPoint でそのまま直せる図形と文字にして書き出す(グラフごとに1つのまとまり)。"""
import common
import base64
import io
import math
import os
import re
import sys

import numpy as np
from fontTools.ttLib import TTFont
from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.oxml import parse_xml
from pptx.util import Emu, Mm

A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
XLINK = '{http://www.w3.org/1999/xlink}href'
EMU = 12700  # SVG の1単位 = 1 pt
# matplotlib に付いている書体は、ふつうの PC の PowerPoint には無い
SUBSTITUTE = {'DejaVu Sans': 'Verdana', 'STIXSizeOneSym': 'Cambria Math'}
FONT_FILES = {'Verdana': 'verdana.ttf', 'Arial': 'arial.ttf', 'Yu Gothic': 'YuGothR.ttc'}
_metrics = {}


def ascent_and_height(font):
    if font not in _metrics:
        with TTFont(os.path.join(os.environ['WINDIR'], 'Fonts', FONT_FILES.get(font, 'arial.ttf')), fontNumber=0) as f:
            up, down, unit = f['OS/2'].usWinAscent, f['OS/2'].usWinDescent, f['head'].unitsPerEm
        _metrics[font] = up / unit, (up + down) / unit
    return _metrics[font]


def tag(element):
    return etree.QName(element).localname if isinstance(element.tag, str) else ''


def style_of(element, inherited):
    style = dict(inherited)
    for item in element.get('style', '').split(';'):
        if ':' in item:
            key, value = item.split(':', 1)
            style[key.strip()] = value.strip()
    if element.get('clip-path'):
        style['clip'] = element.get('clip-path')[5:-1]
    return style


def matrix_of(text):
    m = np.eye(3)
    for name, args in re.findall(r'(\w+)\(([^)]*)\)', text or ''):
        v = [float(x) for x in re.split(r'[ ,]+', args.strip())]
        t = np.eye(3)
        if name == 'translate':
            t[0, 2], t[1, 2] = v[0], v[1] if len(v) > 1 else 0
        elif name == 'scale':
            t[0, 0], t[1, 1] = v[0], v[1] if len(v) > 1 else v[0]
        elif name == 'rotate':
            c, s = math.cos(math.radians(v[0])), math.sin(math.radians(v[0]))
            t[:2, :2] = [[c, -s], [s, c]]
            if len(v) == 3:
                move = np.eye(3)
                move[:2, 2] = v[1:]
                t = move @ t @ np.linalg.inv(move)
        elif name == 'matrix':
            t[:2] = [[v[0], v[2], v[4]], [v[1], v[3], v[5]]]
        m = m @ t
    return m


def parse_path(d):
    out = []
    for command, args in re.findall(r'([MLCQzZ])([^MLCQzZ]*)', d):
        v = [float(x) for x in args.split()]
        out.append((command.upper(), np.array(v).reshape(-1, 2)))
    return out


def color_xml(value, opacity):
    alpha = f'<a:alpha val="{round(float(opacity) * 100000)}"/>' if float(opacity) < 1 else ''
    return f'<a:solidFill><a:srgbClr val="{value.lstrip("#").upper()}">{alpha}</a:srgbClr></a:solidFill>'


def clip_polygon(points, box):
    """凸の四角形の窓で多角形を切る。"""
    for axis, bound, keep_greater in ((0, box[0], True), (0, box[2], False), (1, box[1], True), (1, box[3], False)):
        out = []
        for a, b in zip(points, points[1:] + points[:1]):
            inside_a, inside_b = ((p[axis] >= bound) == keep_greater or p[axis] == bound for p in (a, b))
            if inside_a:
                out.append(a)
            if inside_a != inside_b:
                t = (bound - a[axis]) / (b[axis] - a[axis])
                out.append(tuple(a[i] + t * (b[i] - a[i]) for i in (0, 1)))
        points = out
        if not points:
            return []
    return points


class Converter:
    def __init__(self, slide, svg_path, name, left_mm, top_mm):
        self.slide, self.name = slide, name
        self.offset = np.array([left_mm, top_mm]) * 72 / 25.4
        self.root = etree.parse(svg_path, etree.XMLParser(resolve_entities=False, no_network=True)).getroot()
        self.ids = {e.get('id'): e for e in self.root.iter() if isinstance(e.tag, str) and e.get('id')}
        self.shapes, self.counts, self.boxes = [], {}, []
        self.next_id = 1000 * (len(slide.shapes) + 1)

    def new_id(self, kind):
        self.counts[kind] = self.counts.get(kind, 0) + 1
        self.next_id += 1
        return self.next_id

    def run(self):
        self.walk(self.root, np.eye(3), {'stroke-linejoin': 'round', 'stroke-linecap': 'butt'}, '')
        x0, y0 = np.min([b[:2] for b in self.boxes], axis=0)
        x1, y1 = np.max([b[2:] for b in self.boxes], axis=0)
        frame = f'x="{round(x0 * EMU)}" y="{round(y0 * EMU)}"', f'cx="{round((x1 - x0) * EMU)}" cy="{round((y1 - y0) * EMU)}"'
        self.slide.shapes._spTree.append(parse_xml(
            f'<p:grpSp xmlns:p="{P}" xmlns:a="{A}" xmlns:r="{R}"><p:nvGrpSpPr><p:cNvPr id="{self.new_id("まとまり")}" name="{self.name}"/>'
            f'<p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off {frame[0]}/><a:ext {frame[1]}/>'
            f'<a:chOff {frame[0]}/><a:chExt {frame[1]}/></a:xfrm></p:grpSpPr>{"".join(self.shapes)}</p:grpSp>'))
        return self.counts

    def walk(self, element, matrix, style, label):
        kind = tag(element)
        if kind in ('defs', 'metadata', 'clipPath', ''):
            return
        matrix = matrix @ matrix_of(element.get('transform'))
        style = style_of(element, style)
        if kind == 'g' and element.get('id'):
            label = element.get('id')
        if kind == 'path' and element.get('d'):
            self.add_path(element.get('d'), matrix, style, label)
        elif kind == 'use':
            target = self.ids[element.get(XLINK)[1:]]
            shift = np.eye(3)
            shift[:2, 2] = float(element.get('x', 0)), float(element.get('y', 0))
            self.add_path(target.get('d'), matrix @ shift @ matrix_of(target.get('transform')), style_of(target, {}) | style, label)
        elif kind == 'image':
            self.add_image(element, matrix, label)
        elif kind == 'text':
            self.add_text(element, matrix, style, label)
        else:
            for child in element:
                self.walk(child, matrix, style, label)

    def clip_box(self, style):
        if 'clip' not in style:
            return None
        rect = self.ids[style['clip']][0]
        x, y, w, h = (float(rect.get(k)) for k in ('x', 'y', 'width', 'height'))
        return x, y, x + w, y + h

    def add_path(self, d, matrix, style, label):
        parts = [(c, (p @ matrix[:2, :2].T + matrix[:2, 2]) if len(p) else p) for c, p in parse_path(d)]
        box = self.clip_box(style)
        if box is not None:
            points = [tuple(q) for c, p in parts for q in p]
            if any(not (box[0] - .01 <= x <= box[2] + .01 and box[1] - .01 <= y <= box[3] + .01) for x, y in points):
                if any(c in 'CQ' for c, _p in parts):
                    self.counts['切れなかった'] = self.counts.get('切れなかった', 0) + 1
                else:
                    points = clip_polygon(points, box)
                    if len(points) < 3:
                        return
                    parts = [('M', np.array(points[:1])), ('L', np.array(points[1:])), ('Z', np.empty((0, 2)))]
        every = np.vstack([p for _c, p in parts if len(p)])
        low, high = every.min(axis=0), every.max(axis=0)
        size = np.maximum(high - low, 0)
        q = lambda p: f'<a:pt x="{round((p[0] - low[0]) * EMU)}" y="{round((p[1] - low[1]) * EMU)}"/>'
        body = ''
        for c, p in parts:
            if c == 'M':
                body += f'<a:moveTo>{q(p[0])}</a:moveTo>'
            elif c == 'L':
                body += ''.join(f'<a:lnTo>{q(x)}</a:lnTo>' for x in p)
            elif c == 'C':
                body += ''.join(f'<a:cubicBezTo>{"".join(map(q, p[i:i + 3]))}</a:cubicBezTo>' for i in range(0, len(p), 3))
            elif c == 'Q':
                body += ''.join(f'<a:quadBezTo>{"".join(map(q, p[i:i + 2]))}</a:quadBezTo>' for i in range(0, len(p), 2))
            else:
                body += '<a:close/>'
        opacity = float(style.get('opacity', 1))
        fill = style.get('fill', '#000000')
        fill_xml = '<a:noFill/>' if fill == 'none' or (fill == '#000000' and 'fill' not in style and len(every) < 3) \
            else color_xml(fill, opacity * float(style.get('fill-opacity', 1)))
        line = style.get('stroke', 'none')
        if line == 'none':
            line_xml = '<a:ln><a:noFill/></a:ln>'
        else:
            width = float(style.get('stroke-width', 1))
            dash = ''
            if style.get('stroke-dasharray', 'none') != 'none':
                v = [float(x) / width for x in re.split(r'[ ,]+', style['stroke-dasharray'])]
                dash = '<a:custDash>' + ''.join(f'<a:ds d="{round(a * 100000)}" sp="{round(b * 100000)}"/>' for a, b in zip(v[::2], v[1::2])) + '</a:custDash>'
            cap = {'butt': 'flat', 'round': 'rnd', 'square': 'sq'}[style.get('stroke-linecap', 'butt')]
            join = {'round': '<a:round/>', 'bevel': '<a:bevel/>', 'miter': '<a:miter lim="800000"/>'}[style.get('stroke-linejoin', 'round')]
            line_xml = (f'<a:ln w="{round(width * EMU)}" cap="{cap}">'
                        f'{color_xml(line, opacity * float(style.get("stroke-opacity", 1)))}{dash}{join}</a:ln>')
        at = low + self.offset
        self.boxes.append((*at, *(at + size)))
        w, h = (round(s * EMU) for s in size)
        self.shapes.append(
            f'<p:sp><p:nvSpPr><p:cNvPr id="{self.new_id("図形")}" name="{label}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr>'
            f'<a:xfrm><a:off x="{round(at[0] * EMU)}" y="{round(at[1] * EMU)}"/><a:ext cx="{w}" cy="{h}"/></a:xfrm>'
            f'<a:custGeom><a:avLst/><a:gdLst/><a:ahLst/><a:cxnLst/><a:rect l="0" t="0" r="r" b="b"/><a:pathLst>'
            f'<a:path w="{w}" h="{h}">{body}</a:path></a:pathLst></a:custGeom>{fill_xml}{line_xml}</p:spPr></p:sp>')

    def add_image(self, element, matrix, label):
        x, y, w, h = (float(element.get(k, 0)) for k in ('x', 'y', 'width', 'height'))
        corners = np.array([[x, y], [x + w, y + h]]) @ matrix[:2, :2].T + matrix[:2, 2]
        with Image.open(io.BytesIO(base64.b64decode(element.get(XLINK).split(',', 1)[1]))) as image:
            if matrix[1, 1] < 0:
                image = image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
            data = io.BytesIO()
            image.save(data, 'PNG')
        data.seek(0)
        _part, rel = self.slide.part.get_or_add_image_part(data)
        low, high = corners.min(axis=0) + self.offset, corners.max(axis=0) + self.offset
        self.boxes.append((*low, *high))
        self.shapes.append(
            f'<p:pic><p:nvPicPr><p:cNvPr id="{self.new_id("画像")}" name="{label}"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr>'
            f'<p:blipFill><a:blip r:embed="{rel}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill><p:spPr><a:xfrm>'
            f'<a:off x="{round(low[0] * EMU)}" y="{round(low[1] * EMU)}"/><a:ext cx="{round((high - low)[0] * EMU)}" cy="{round((high - low)[1] * EMU)}"/>'
            '</a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>')

    def add_text(self, element, matrix, style, label):
        """1つの文字の並びを1つのテキストボックスにする。数式は、上付き・下付きの付いた1行にする。"""
        def font_of(s):
            name = s.get('font-family', 'Arial').split(',')[0].strip(" '\"")
            return SUBSTITUTE.get(name, name)

        glyphs = []
        for span in element.iter():
            if tag(span) != 'tspan':
                continue
            s = style_of(span, style)
            for x, y, char in zip([float(v) for v in span.get('x').split()], [float(span.get('y'))] * 999, span.text or ' '):
                glyphs.append((x, y, char, font_of(s), float(s['font-size'].rstrip('px')), 'italic' in s.get('font-style', '')))
        if glyphs:
            glyphs.sort(key=lambda g: g[0])
            base_size = max(g[4] for g in glyphs)
            base_y = [g[1] for g in glyphs if g[4] == base_size][0]
            origin, anchor = np.array([0.0, base_y]), 'start'
            runs = []
            for _x, y, char, font, size, italic in glyphs:
                raised = round((base_y - y) / base_size * 100) if size < base_size * .9 else 0
                key = (font, italic, raised)
                if runs and runs[-1][0] == key:
                    runs[-1][1] += char
                else:
                    runs.append([key, char])
        else:
            if not (element.text or '').strip():
                return
            origin = np.array([float(element.get('x', 0)), float(element.get('y', 0))])
            anchor = style.get('text-anchor', 'start')
            base_size = float(style['font-size'].rstrip('px'))
            runs = [[(font_of(style), 'italic' in style.get('font-style', ''), 0), element.text]]
        up, line = ascent_and_height(runs[0][0][0])
        height = line * base_size
        width = max(sum(len(r[1]) for r in runs) * base_size * .7, base_size)
        shift = {'start': width / 2, 'middle': 0, 'end': -width / 2}[anchor]
        center = matrix[:2, :2] @ (origin + [shift, height / 2 - up * base_size]) + matrix[:2, 2] + self.offset
        angle = math.degrees(math.atan2(matrix[1, 0], matrix[0, 0])) % 360
        self.boxes.append((*(center - 1), *(center + 1)))
        color = style.get('fill', '#000000')
        text = ''
        for (font, italic, raised), chars in runs:
            chars = chars.replace('&', '&amp;').replace('<', '&lt;')
            text += (f'<a:r><a:rPr lang="ja-JP" sz="{round(base_size * 100)}"{" i=\"1\"" if italic else ""}'
                     f'{f" baseline=\"{30000 if raised > 0 else -25000}\"" if raised else ""}>{color_xml(color, style.get("opacity", 1))}'
                     f'<a:latin typeface="{font}"/><a:ea typeface="{font}"/></a:rPr><a:t>{chars}</a:t></a:r>')
        at = center - [width / 2, height / 2]
        self.shapes.append(
            f'<p:sp><p:nvSpPr><p:cNvPr id="{self.new_id("文字")}" name="{label}"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr><p:spPr>'
            f'<a:xfrm rot="{round(angle * 60000)}"><a:off x="{round(at[0] * EMU)}" y="{round(at[1] * EMU)}"/>'
            f'<a:ext cx="{round(width * EMU)}" cy="{round(height * EMU)}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>'
            f'<p:txBody><a:bodyPr wrap="none" lIns="0" tIns="0" rIns="0" bIns="0" anchor="t"><a:noAutofit/></a:bodyPr><a:lstStyle/>'
            f'<a:p><a:pPr algn="{dict(start="l", middle="ctr", end="r")[anchor]}"/>{text}</a:p></p:txBody></p:sp>')


if __name__ == '__main__':
    names = sys.argv[2:]
    size = (100.0, 70.0)
    deck = Presentation()
    deck.slide_width, deck.slide_height = Mm(338.667), Mm(190.5)
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    for i, name in enumerate(names):
        out = {f: os.path.join(common.OUT, f'native_{name}.{f}') for f in ('svg', 'png')}
        common.render_project(os.path.join(common.SAMPLES, name + '.gra'), size, out, dpi=200, svg_text_as_path=False)
        print(name, Converter(slide, out['svg'], name, 8 + 108 * (i % 3), 15 + 85 * (i // 3)).run())
    deck.save(os.path.join(common.OUT, sys.argv[1] + '.pptx'))
