"""シートスタイル(用紙の大きさ・向き・余白の組。PySide6 に依存しない)。

シートが持つのは、幅・高さ・種類・余白だけ。スタイルの名前は、大きさから見つける。
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable
from dataclasses import astuple, dataclass

from folica.model.document import MAX_PAGE_SIZE_MM, NO_MARGINS, PAGE_KINDS, Margins, Page, PageKind, margins_problem

WORD_MARGINS = Margins(35.0, 30.0, 30.0, 30.0)  # Word の A4 と同じ
NARROW_MARGINS = Margins(12.7, 12.7, 12.7, 12.7)
MARGIN_PRESETS: tuple[tuple[str, Margins], ...] = (("標準", WORD_MARGINS), ("狭い", NARROW_MARGINS), ("なし", NO_MARGINS))
MAX_NAME = 40


@dataclass(frozen=True)
class SheetStyle:
    name: str
    width: float
    height: float
    kind: PageKind = "paper"
    margins: Margins = NO_MARGINS


GROUPS: tuple[tuple[str, tuple[SheetStyle, ...]], ...] = (
    ("用紙", (
        SheetStyle("A4", 210.0, 297.0, margins=WORD_MARGINS),
        SheetStyle("A3", 297.0, 420.0, margins=WORD_MARGINS),
        SheetStyle("A5", 148.0, 210.0, margins=WORD_MARGINS),
        SheetStyle("B5", 182.0, 257.0, margins=WORD_MARGINS),
        SheetStyle("B4", 257.0, 364.0, margins=WORD_MARGINS),
        SheetStyle("レター", 215.9, 279.4, margins=WORD_MARGINS),
    )),
    ("論文", (SheetStyle("論文 1段幅", 89.0, 60.0), SheetStyle("論文 2段幅", 180.0, 100.0))),
    ("スライド", (SheetStyle("スライド 16:9", 338.7, 190.5, "slide"), SheetStyle("スライド 4:3", 254.0, 190.5, "slide"))),
)
BUILT_IN: tuple[SheetStyle, ...] = tuple(s for _title, styles in GROUPS for s in styles)


def size_problem(width: float, height: float) -> str | None:
    if all(math.isfinite(v) and 0 < v <= MAX_PAGE_SIZE_MM for v in (width, height)):
        return None
    return f"幅と高さは、0 より大きく {MAX_PAGE_SIZE_MM:g} mm までです"


def style_problem(style: SheetStyle) -> str | None:
    """シートに使えない理由。使えるなら None。"""
    return size_problem(style.width, style.height) or margins_problem(style.margins, style.width, style.height)


def find_style(page: Page, own: Iterable[SheetStyle] = ()) -> SheetStyle | None:
    """大きさの合うスタイル。向きは問わない。自分で作ったものは、余白も同じものを先に探す。"""
    def fits(s: SheetStyle) -> bool:
        return s.kind == page.kind and any(
            math.isclose(s.width, w, abs_tol=0.01) and math.isclose(s.height, h, abs_tol=0.01)
            for w, h in ((page.width, page.height), (page.height, page.width)))

    mine = [s for s in own if fits(s)]
    exact = next((s for s in mine if s.margins == page.margins), None)
    return exact or next((s for s in BUILT_IN if fits(s)), None) or (mine[0] if mine else None)


def style_label(page: Page, own: Iterable[SheetStyle] = ()) -> str:
    """「A4 縦」のような呼び名。向きを添えるのは用紙だけ(論文とスライドは、大きさが向きを決めている)。"""
    found = find_style(page, own)
    if found is None:
        return "ユーザー設定"
    if any(found is s for s in GROUPS[0][1]):
        return f"{found.name} {'横' if page.width > page.height else '縦'}"
    return found.name


def styles_to_text(styles: Iterable[SheetStyle]) -> str:
    return json.dumps(
        [{"name": s.name, "width": s.width, "height": s.height, "kind": s.kind, "margins": astuple(s.margins)} for s in styles],
        ensure_ascii=False)


def styles_from_text(text: object) -> tuple[SheetStyle, ...]:
    """覚えておいたスタイル。壊れたものは飛ばし、残りを使う。"""
    try:
        raw = json.loads(text) if isinstance(text, str) and text else []
    except ValueError:
        return ()
    found: dict[str, SheetStyle] = {}
    for one in raw if isinstance(raw, list) else ():
        try:
            name, kind = one["name"], one["kind"]
            width, height, *margins = (float(v) for v in (one["width"], one["height"], *one["margins"]))
            style = SheetStyle(name, width, height, kind, Margins(*margins))
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if isinstance(name, str) and 0 < len(name) <= MAX_NAME and kind in PAGE_KINDS and style_problem(style) is None:
            found[name] = style
    return tuple(found.values())
