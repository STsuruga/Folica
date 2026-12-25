"""PowerPoint の XML の、小さな部品。長さは pt で受け取る。"""

import re
from collections.abc import Iterable
from xml.sax.saxutils import escape, quoteattr

from folica.powerpoint.parts import LineStyle, Paint
from folica.powerpoint.text_layout import Run, is_wide

NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
EMU_PER_PT = 12700
_WIDEST_LINE = 1584.0  # PowerPoint の線の太さの上限(pt)
_NOT_XML = re.compile("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


def clean(text: str) -> str:
    """XML に書けない文字(貼り付けで紛れ込む制御文字や、片割れの文字)を除く。改行とタブは空白にする。"""
    return re.sub(r"[\t\n\r]", " ", _NOT_XML.sub("", text))


def named(shape_id: int, name: str) -> str:
    return f'<p:cNvPr id="{shape_id}" name={quoteattr(clean(name) or "図形")}/>'


def emu(value: float) -> int:
    return round(value * EMU_PER_PT)


def point(tag: str, x: float, y: float) -> str:
    return f'<{tag} x="{emu(x)}" y="{emu(y)}"/>'


def size(tag: str, w: float, h: float) -> str:
    return f'<{tag} cx="{emu(w)}" cy="{emu(h)}"/>'


def solid(paint: Paint) -> str:
    alpha = f'<a:alpha val="{round(paint.opacity * 100000)}"/>' if paint.opacity < 1 else ""
    return f'<a:solidFill><a:srgbClr val="{paint.color[1:].upper()}">{alpha}</a:srgbClr></a:solidFill>'


def outline(stroke: LineStyle | None, ends: str = "") -> str:
    """ends は、矢じり(a:headEnd と a:tailEnd)。"""
    if stroke is None:
        return "<a:ln><a:noFill/></a:ln>"
    dash = ""
    if stroke.dash:
        # SVG では、丸い端と四角い端が線の両側に太さの半分ずつ伸びる。PowerPoint の点線では伸びない(測った)
        more = 0.0 if stroke.cap == "butt" else stroke.width
        pairs = [(on + more, max(0.0, off - more)) for on, off in zip(stroke.dash[::2], stroke.dash[1::2], strict=True)]
        each = (f'<a:ds d="{round(on / stroke.width * 100000)}" sp="{round(off / stroke.width * 100000)}"/>' for on, off in pairs)
        dash = f"<a:custDash>{''.join(each)}</a:custDash>" if any(off for _, off in pairs) else ""
    cap = {"butt": "flat", "round": "rnd", "square": "sq"}[stroke.cap]
    miter = f'<a:miter lim="{round(min(stroke.miter_limit, 1000) * 100000)}"/>'
    join = {"round": "<a:round/>", "bevel": "<a:bevel/>", "miter": miter}[stroke.join]
    return f'<a:ln w="{emu(min(stroke.width, _WIDEST_LINE))}" cap="{cap}">{solid(stroke.paint)}{dash}{join}{ends}</a:ln>'


def _font_size(run: Run) -> int:
    """PowerPoint の文字は 1〜4000 pt。"""
    return min(max(100, round(run.size * 100)), 400000)


def run_xml(run: Run, kern: bool = False) -> str:
    """kern は、AV のような組の字間を詰めるか。書かないと、PowerPoint は大きい文字だけを詰める。"""
    marks = f' lang="{"ja-JP" if is_wide(run.text) else "en-US"}" sz="{_font_size(run)}"'
    marks += ' b="1"' if run.bold else ""
    marks += ' i="1"' if run.italic else ""
    marks += f' baseline="{round(run.raised * 100000)}"' if run.raised else ""
    marks += f' spc="{round(run.spacing * 100)}"' if run.spacing else ""
    marks += f' kern="{100 if kern else 0}"'
    face = quoteattr(run.font)
    return (
        f"<a:r><a:rPr{marks}>{solid(run.paint)}<a:latin typeface={face}/><a:ea typeface={face}/><a:cs typeface={face}/></a:rPr>"
        f"<a:t>{escape(clean(run.text))}</a:t></a:r>"
    )


def paragraph_xml(runs: Iterable[Run], align: str, before: float = 0.0, kern: bool = False, empty: Run | None = None) -> str:
    """段落1つ。行の間隔は、貼る先の資料の決まりに左右されないように、はっきり書く。

    before は段落の前の間(1行の高さに対する割合。pt で書くと、PowerPoint が整数に丸める)。empty は、空の行の文字の大きさ。
    """
    body = "".join(run_xml(run, kern) for run in runs)
    if not body and empty:
        face = "".join(f"<a:{script} typeface={quoteattr(empty.font)}/>" for script in ("latin", "ea", "cs"))
        body = f'<a:endParaRPr lang="en-US" sz="{_font_size(empty)}">{face}</a:endParaRPr>'
    return (
        f'<a:p><a:pPr marL="0" indent="0" algn="{align}"><a:lnSpc><a:spcPct val="100000"/></a:lnSpc>'
        f'<a:spcBef><a:spcPct val="{round(before * 100000)}"/></a:spcBef><a:spcAft><a:spcPts val="0"/></a:spcAft><a:buNone/></a:pPr>'
        f"{body}</a:p>"
    )
