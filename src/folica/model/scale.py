"""いくつかの要素を、縦横の比を保って一緒に大きくする・小さくする(PySide6 に依存しない)。"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import replace

from folica.model.document import Arrow, Box, Curve, Graph, Id, Item, Page, Picture, ScaleBar, Stroke, Text
from folica.model.geometry import Rect, estimate_text_size, selection_bounds
from folica.model.layers import expand_group_with_hidden, group_has_locked

_THIN_MM = 0.5


def scaled(
    item: Item, factor: float, start: tuple[float, float], to: tuple[float, float], *,
    text_size: tuple[float, float] | None = None, looks: bool = False,
) -> Item:
    """start にあった点が to に来るように拡大する。looks なら、線の太さと文字の大きさも変える。"""

    def at(x: float, y: float) -> tuple[float, float]:
        return to[0] + (x - start[0]) * factor, to[1] + (y - start[1]) * factor

    def line(stroke: Stroke | None) -> Stroke | None:
        return replace(stroke, width_pt=stroke.width_pt * factor) if looks and stroke is not None else stroke

    if isinstance(item, Arrow):
        (x1, y1), (x2, y2) = at(item.x1, item.y1), at(item.x2, item.y2)
        return replace(item, x1=x1, y1=y1, x2=x2, y2=y2, stroke=line(item.stroke))
    if isinstance(item, Curve):
        handles = None if item.handles is None else tuple(tuple(v * factor for v in h) for h in item.handles)
        return replace(item, points=tuple(at(*p) for p in item.points), handles=handles, stroke=line(item.stroke))
    if isinstance(item, Text):
        if looks:
            x, y = at(item.x, item.y)
            return replace(item, x=x, y=y, text=replace(item.text, size_pt=item.text.size_pt * factor))
        wide, high = text_size or estimate_text_size(item.text)  # 文字の大きさは変えないので、真ん中の位置を合わせる
        x, y = at(item.x + wide / 2, item.y + high / 2)
        return replace(item, x=x - wide / 2, y=y - high / 2)
    if isinstance(item, (Graph, Box, Picture)):
        x, y = at(item.x, item.y)
        changed = replace(item, x=x, y=y, w=item.w * factor, h=item.h * factor)
        if isinstance(changed, Box):
            text = changed.text
            if looks and text is not None:
                text = replace(text, size_pt=text.size_pt * factor)
            corners = None if changed.corners is None else tuple(c * factor for c in changed.corners)
            return replace(changed, radius=changed.radius * factor, corners=corners, stroke=line(changed.stroke), text=text)
        if looks and isinstance(changed, Picture) and isinstance(changed.bar, ScaleBar):
            return replace(changed, bar=replace(changed.bar, font_pt=changed.bar.font_pt * factor))
        return changed
    raise ValueError(f"要素「{item.name}」({item.id})は大きさを変えられない種類です。")


def resizable_group(page: Page, ids: Collection[Id]) -> tuple[Id, ...]:
    """選んだものが1つのまとまりの全部で、動かせるなら、見えている要素の番号。そうでなければ空。"""
    groups = {i.group for i in page.items if i.id in ids}
    if len(groups) != 1 or None in groups:
        return ()
    group = next(iter(groups))
    visible = tuple(i.id for i in page.items if i.group == group and not i.hidden)
    return visible if len(visible) > 1 and set(visible) == set(ids) and not group_has_locked(page, group) else ()


def group_rect(page: Page, ids: Collection[Id], text_sizes: Mapping[Id, tuple[float, float]] | None = None) -> Rect | None:
    """まとまりの範囲。まっすぐな線だけなど、厚みの無いものは None。"""
    by_id = {i.id: i for i in page.items}
    rect = selection_bounds([by_id[i] for i in ids], items_by_id=by_id, text_sizes=text_sizes)
    return rect if min(rect.w, rect.h) >= _THIN_MM else None


def resize_group(
    page: Page, ids: Collection[Id], old: Rect, new: Rect, text_sizes: Mapping[Id, tuple[float, float]] | None = None
) -> Page:
    """まとまりを old から new へ。隠した仲間も一緒に変える。縦横の比は old のまま。"""
    members = set(expand_group_with_hidden(page, ids))
    factor, sizes = new.w / old.w, text_sizes or {}
    return replace(page, items=tuple(
        scaled(i, factor, (old.x, old.y), (new.x, new.y), text_size=sizes.get(i.id)) if i.id in members else i for i in page.items))
