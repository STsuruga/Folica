"""ひな形: ページのグラフと画像の並べ方(PySide6 に依存しない)。"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import astuple, dataclass, replace

from folica.model.document import NO_MARGINS, Document, Id, Item, Page, Text
from folica.model.edit import get_page, replace_page
from folica.model.geometry import MIN_ITEM_SIZE_MM, Rect, item_bounds, page_area, resize_item
from folica.model.layers import expand_group_with_hidden, group_has_locked
from folica.model.numbering import NUMBER_OFFSET_X_MM, NUMBER_OFFSET_Y_MM, order_graphs_for_numbering
from folica.model.scale import group_rect, resize_group

SLIDE_TITLE_END_MM = 40.0  # 題名の場所の下の端(ui/canvas/view.py の目安と同じ)
_NUMBER_REACH_MM = 10.0  # これより離れた番号は、そのグラフのものとみなさない

Cell = tuple[float, float, float, float]  # 左・上・幅・高さ。並べる範囲を 1 とした割合


@dataclass(frozen=True)
class Template:
    id: str
    name: str
    cells: tuple[Cell, ...]  # 上の行から、左から。(a)(b) の順と同じ


def _grid(columns: int, rows: int) -> tuple[Cell, ...]:
    return tuple((c / columns, r / rows, 1 / columns, 1 / rows) for r in range(rows) for c in range(columns))


TEMPLATES = (
    Template("h2", "横に2つ", _grid(2, 1)),
    Template("h3", "横に3つ", _grid(3, 1)),
    Template("v2", "縦に2つ", _grid(1, 2)),
    Template("v3", "縦に3つ", _grid(1, 3)),
    Template("g22", "2×2", _grid(2, 2)),
    Template("g32", "横3×縦2", _grid(3, 2)),
    Template("left", "左に大きく1つ、右に縦2つ", ((0, 0, 0.6, 1), (0.6, 0, 0.4, 0.5), (0.6, 0.5, 0.4, 0.5))),
    Template("top", "上に大きく1つ、下に横2つ", ((0, 0, 1, 0.6), (0, 0.6, 0.5, 0.4), (0.5, 0.6, 0.5, 0.4))),
)


@dataclass(frozen=True)
class Arranged:
    document: Document
    placed: int
    left_over: int  # 場所が足りず、動かしていない数
    locked: int  # 動かないようにしてあるので、動かしていない数
    others: bool  # 動かしていない文字や図形があるか


class TemplateError(Exception):
    """並べられない理由。"""


def cell_rects(template: Template, page: Page) -> tuple[Rect, ...]:
    """ページの上での枠(mm)。間には、番号の文字が入るだけの空きを取る。"""
    slide = page.kind == "slide"
    side, top, gap_x, gap_y = (14.0, SLIDE_TITLE_END_MM + 8.0, 10.0, 10.0) if slide else (5.0, 6.0, 5.0, 7.0)
    area = Rect(side, top, page.width - side * 2, page.height - top - side)
    if page.margins != NO_MARGINS:
        inner = page_area(page)
        top = max(inner.top, top) if slide else inner.top - NUMBER_OFFSET_Y_MM  # 番号も余白の内側に入れる
        area = Rect(inner.left, top, inner.w, inner.bottom - top)
    # 範囲を空きの分だけ広く取り、どの枠からも右と下の空きを引く
    wide, high = area.w + gap_x, area.h + gap_y
    found = tuple(Rect(area.x + x * wide, area.y + y * high, w * wide - gap_x, h * high - gap_y) for x, y, w, h in template.cells)
    if any(min(r.w, r.h) < MIN_ITEM_SIZE_MM for r in found):
        raise TemplateError("シートが小さくて、この並びにできません。シートを大きくするか、ほかの並びを選んでください。")
    return found


@dataclass(frozen=True)
class _Unit:
    ids: tuple[Id, ...]  # 見えているもの
    frame: Rect
    locked: bool
    is_group: bool


def _units(page: Page, text_sizes: Mapping[Id, tuple[float, float]] | None) -> list[_Unit]:
    """並べるもの。グラフや画像の入ったまとまりは、まとまりごと1つと数える。"""
    found: list[_Unit] = []
    seen: set[Id] = set()
    for item in order_graphs_for_numbering(page):
        if item.group is None:
            found.append(_Unit((item.id,), item_bounds(item), item.locked, False))
        elif item.group not in seen:
            seen.add(item.group)
            ids = tuple(i.id for i in page.items if i.group == item.group and not i.hidden)
            frame = group_rect(page, ids, text_sizes)
            if frame is not None:
                found.append(_Unit(ids, frame, group_has_locked(page, item.group), True))
    return found


def _fitted(frame: Rect, cell: Rect) -> Rect:
    """比を保って枠に入れる。上をそろえるのは、番号の順が見た目と食い違わないようにするため。"""
    factor = min(cell.w / frame.w, cell.h / frame.h)
    return Rect(cell.x + (cell.w - frame.w * factor) / 2, cell.y, frame.w * factor, frame.h * factor)


def _moved_numbers(before: Page, after: Page, moved: set[Id]) -> Page:
    """付けてある番号を、グラフと一緒に動かす。"""
    new_places = {i.id: item_bounds(i) for i in after.items if i.id in moved and hasattr(i, "w")}
    owners = [(i, item_bounds(i)) for i in order_graphs_for_numbering(before)]

    def follow(item: Item) -> Item:
        if not isinstance(item, Text) or not item.number or item.locked or item.id in moved or not owners:
            return item

        def away(place: Rect) -> float:
            return math.hypot(item.x - place.x - NUMBER_OFFSET_X_MM, item.y - max(0.0, place.y + NUMBER_OFFSET_Y_MM))

        owner, old = min(owners, key=lambda pair: away(pair[1]))
        new = new_places.get(owner.id)
        if new is None or away(old) > _NUMBER_REACH_MM:
            return item
        return replace(item, x=item.x + new.x - old.x, y=max(0.0, item.y + new.y - old.y))

    return replace(after, items=tuple(follow(i) for i in after.items))


def apply_template(
    doc: Document, page_id: Id, template: Template, text_sizes: Mapping[Id, tuple[float, float]] | None = None
) -> Arranged:
    page = get_page(doc, page_id)
    units = _units(page, text_sizes)
    if not units:
        raise TemplateError("グラフか画像を置いてから選んでください。")
    free = [u for u in units if not u.locked]
    if not free:
        raise TemplateError("グラフも画像も、ロックされています。ロックを解除してから選んでください。")
    made, moved = page, set()
    for unit, cell in zip(free, cell_rects(template, page), strict=False):
        place = _fitted(unit.frame, cell)
        if all(math.isclose(a, b, abs_tol=1e-6) for a, b in zip(astuple(place), astuple(unit.frame), strict=True)):
            continue  # もうこの場所にある。計算の誤差だけで、元に戻す操作を増やさない
        if unit.is_group:
            made = resize_group(made, unit.ids, unit.frame, place, text_sizes)
        else:
            made = replace(made, items=tuple(resize_item(i, place) if i.id == unit.ids[0] else i for i in made.items))  # type: ignore[arg-type]
        moved.update(expand_group_with_hidden(page, unit.ids))
    made = _moved_numbers(page, made, moved)
    placed = min(len(free), len(template.cells))
    in_units = {i for u in units for i in expand_group_with_hidden(page, u.ids)}
    others = any(not i.hidden and i.id not in in_units and not (isinstance(i, Text) and i.number) for i in page.items)
    return Arranged(
        doc if made == page else replace_page(doc, made), placed, len(free) - placed, len(units) - len(free), others)
