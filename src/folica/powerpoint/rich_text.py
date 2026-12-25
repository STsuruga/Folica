"""Folica の文字を、PowerPoint の文字にする。画面(ui/canvas/items.py)と同じ所に基準線が来るように置く。"""

from dataclasses import dataclass

from folica.model.document import RichText
from folica.powerpoint.fonts import LINE_HEIGHT, FontBook
from folica.powerpoint.parts import NoticeLog, Paint
from folica.powerpoint.text_layout import Run, line_heights, split_by_font
from folica.powerpoint.xml_parts import clean, paragraph_xml

# 画面の決まり(ui/canvas/items.py と同じ値)
_LINE = 1.25
_SCRIPT_SIZE = 0.68
_RAISED = {"normal": 0.0, "super": 0.38, "sub": -0.18}
_JAPANESE = "Yu Gothic UI"  # 書体に無い日本語を、画面(Qt)が描くのに使う書体
_ALIGN = {"left": "l", "center": "ctr", "right": "r"}


@dataclass(frozen=True)
class TextBlock:
    """長さは pt。"""

    paragraphs: str
    width: float
    height: float  # PowerPoint での高さ
    lower: float  # PowerPoint では、上端から最初の基準線までが、画面よりこれだけ長い
    screen_height: float


def set_text(rich: RichText, book: FontBook, log: NoticeLog, align: str | None = None) -> TextBlock:
    family = rich.font or "Arial"
    if book.face(family) is None:
        log.add("font", f"書体「{family}」がこの PC に無いので、似た書体に替えました。")
    base = Run("", book.choose((family,), "A"), rich.size_pt, Paint(rich.color))
    base_face = book.face(base.font)
    lines = [_runs(paragraph, family, base, book) for paragraph in rich.paragraphs or ((),)]
    heights = [line_heights(line or [base], book) for line in lines]
    written, height = [], 0.0
    for i, line in enumerate(lines):
        # 書体によって行の中の基準線の位置が違うので、段落の前の間で、基準線の間隔を画面とそろえる
        before = 0.0
        if i:
            (last_up, last_height), up = heights[i - 1], heights[i][0]
            before = max(0.0, _LINE * rich.size_pt - (last_height - last_up) - up)
        written.append(paragraph_xml(line, _ALIGN[align or rich.align], before / (LINE_HEIGHT * rich.size_pt), kern=True, empty=base))
        height += before + heights[i][1]
    up, down = (base_face.up, base_face.down) if base_face else (0.9, 0.2)
    on_screen = (_LINE + up - down) / 2 * rich.size_pt
    width = max(_width(paragraph, family, rich.size_pt, book) for paragraph in rich.paragraphs or ((),))
    return TextBlock("".join(written), width, height, heights[0][0] - on_screen, _LINE * rich.size_pt * len(lines))


def _runs(paragraph, family: str, base: Run, book: FontBook) -> list[Run]:
    return [
        Run(text, font, base.size, base.paint, _RAISED[run.script], run.italic, run.bold)
        for run in paragraph
        for text, font in split_by_font(clean(run.text), (family, _JAPANESE), run.italic, book)
    ]


def _width(paragraph, family: str, size: float, book: FontBook) -> float:
    total = 0.0
    for run in paragraph:
        scale = size if run.script == "normal" else size * _SCRIPT_SIZE
        for text, font in split_by_font(clean(run.text), (family, _JAPANESE), run.italic, book):
            face = book.face(font, run.bold, run.italic)
            total += scale * sum(face.width(c) if face else 0.75 for c in text)
    return total
