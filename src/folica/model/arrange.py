"""要素のそろえる・間隔・幅/高さ合わせの計画と適用(PySide6 に依存しない)。"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Literal

from folica.model.align import SnapGuide
from folica.model.document import Arrow, Box, Curve, Document, Graph, Id, Item, Page, Picture, Text
from folica.model.geometry import MIN_ITEM_SIZE_MM, Rect, resize_item, selection_bounds, union_rects

AlignOp = Literal["l", "c", "r", "t", "m", "b", "dh", "dv", "sw", "sh"]
_EPS = 1e-12
_WHITESPACE_RE = re.compile(r"\s+")
_LABEL_MAX_CHARS = 12


@dataclass(frozen=True)
class ArrangePlan:
    """そろえる操作の実行計画(予告と適用で共有する)。"""

    moves: Mapping[Id, tuple[float, float]]
    sizes: Mapping[Id, Rect]
    targets: tuple[Rect, ...]
    line: SnapGuide | None

    def __post_init__(self) -> None:
        object.__setattr__(self, "moves", MappingProxyType(dict(self.moves)))
        object.__setattr__(self, "sizes", MappingProxyType(dict(self.sizes)))


def _is_connected_arrow(item: Item) -> bool:
    return isinstance(item, Arrow) and (item.from_id is not None or item.to_id is not None)


def _can_join_unit(item: Item, by_id: Mapping[Id, Item], *, ungrouped: bool) -> bool:
    """単位に入れてよいか。つながった矢印は相手に付いて動くので、相手も同じまとまりにあるときだけ入れる。"""
    if item.hidden:
        return False
    if not _is_connected_arrow(item):
        return True
    if ungrouped or item.group is None:
        return False
    targets = [by_id.get(end) for end in (item.from_id, item.to_id) if end is not None]
    return all(target is not None and not target.hidden and target.group == item.group for target in targets)


def _find_page_index(doc: Document, page_id: Id) -> int:
    for idx, page in enumerate(doc.pages):
        if page.id == page_id:
            return idx
    raise KeyError(f"シート ID「{page_id}」が見つかりません。")


def _shift_item(item: Item, dx: float, dy: float) -> Item:
    if isinstance(item, Arrow):
        return replace(item, x1=item.x1 + dx, y1=item.y1 + dy, x2=item.x2 + dx, y2=item.y2 + dy)
    if isinstance(item, Curve):
        return replace(item, points=tuple((px + dx, py + dy) for px, py in item.points))
    if isinstance(item, (Graph, Text, Box, Picture)):
        return replace(item, x=item.x + dx, y=item.y + dy)
    raise ValueError(f"要素「{item.name}」({item.id})は移動に対応していない種類です。")


def selection_units(
    page: Page,
    item_ids: Iterable[Id],
    *,
    ungrouped: bool = False,
) -> tuple[tuple[Id, ...], ...]:
    """選択 ID を操作単位の並びへまとめる。非表示と、単位に入れない矢印は除く。"""
    by_id = {item.id: item for item in page.items}
    if ungrouped:
        seen: set[Id] = set()
        units: list[tuple[Id, ...]] = []
        for item_id in item_ids:
            item = by_id.get(item_id)
            if item is None or item_id in seen or not _can_join_unit(item, by_id, ungrouped=True):
                continue
            seen.add(item_id)
            units.append((item_id,))
        return tuple(units)

    grouped_units: list[list[Id]] = []
    group_index: dict[Id, int] = {}
    seen_ids: set[Id] = set()
    for item_id in item_ids:
        item = by_id.get(item_id)
        if item is None or item_id in seen_ids or not _can_join_unit(item, by_id, ungrouped=False):
            continue
        seen_ids.add(item_id)
        if item.group is None:
            grouped_units.append([item_id])
        elif item.group in group_index:
            grouped_units[group_index[item.group]].append(item_id)
        else:
            group_index[item.group] = len(grouped_units)
            grouped_units.append([item_id])
    if group_index:
        for item in page.items:
            if item.id in seen_ids or not _can_join_unit(item, by_id, ungrouped=False):
                continue
            if item.group is not None and item.group in group_index:
                seen_ids.add(item.id)
                grouped_units[group_index[item.group]].append(item.id)
    return tuple(tuple(unit) for unit in grouped_units)


def is_single_graph_unit(page: Page, unit: tuple[Id, ...], *, ungrouped: bool = False) -> bool:
    """単位がグラフ 1 つだけ(まとまり外、または ungrouped=True)か判定する。"""
    if len(unit) != 1:
        return False
    for item in page.items:
        if item.id == unit[0]:
            return isinstance(item, Graph) and (ungrouped or item.group is None)
    return False


def has_graph_unit(
    page: Page,
    units: tuple[tuple[Id, ...], ...],
    *,
    ungrouped: bool = False,
) -> bool:
    """単位一覧にグラフ 1 つだけの単位が含まれるか判定する。"""
    return any(is_single_graph_unit(page, unit, ungrouped=ungrouped) for unit in units)


def unit_is_locked(page: Page, unit: tuple[Id, ...], *, ungrouped: bool = False) -> bool:
    """単位内にロックされた要素が 1 つでも含まれるか判定する(通常選択時はまとまり内の非表示も見る)。"""
    by_id = {item.id: item for item in page.items}
    if any(by_id[item_id].locked for item_id in unit if item_id in by_id):
        return True
    if not ungrouped:
        groups = {by_id[item_id].group for item_id in unit if item_id in by_id and by_id[item_id].group is not None}
        if groups and any(item.group in groups and item.locked for item in page.items):
            return True
    return False


def _unit_move_ids(page: Page, unit: tuple[Id, ...], *, ungrouped: bool) -> tuple[Id, ...]:
    """単位と一緒に動かす全 ID を返す(通常選択時は同じまとまりの隠したものも含める)。"""
    if ungrouped:
        return unit
    by_id = {item.id: item for item in page.items}
    groups = {by_id[item_id].group for item_id in unit if item_id in by_id and by_id[item_id].group is not None}
    if not groups:
        return unit
    extra = tuple(item.id for item in page.items if item.hidden and item.group in groups and item.id not in unit)
    return unit + extra


def unit_label(page: Page, unit: tuple[Id, ...], *, ungrouped: bool = False) -> str:
    """帯に表示する単位の名前を返す。"""
    if len(unit) > 1:
        return "まとまり"
    if not unit:
        return ""
    by_id = {item.id: item for item in page.items}
    item = by_id.get(unit[0])
    if item is None:
        return ""
    if not ungrouped and item.group is not None:
        return "まとまり"
    if isinstance(item, Text):
        raw = "\n".join("".join(run.text for run in para) for para in item.text.paragraphs)
        collapsed = _WHITESPACE_RE.sub(" ", raw).strip()
        if not collapsed:
            return item.name
        if len(collapsed) > _LABEL_MAX_CHARS:
            return collapsed[:_LABEL_MAX_CHARS] + "…"
        return collapsed
    return item.name


def unit_bounds(
    page: Page,
    unit: tuple[Id, ...],
    *,
    use_frames: bool,
    graph_frames: Mapping[Id, tuple[Rect, ...]],
    items_by_id: Mapping[Id, Item] | None = None,
    text_sizes: Mapping[Id, tuple[float, float]] | None = None,
    ungrouped: bool = False,
) -> Rect:
    """単位の範囲(mm)を返す。枠情報が無いグラフは推定せず外側を使う。"""
    by_id = items_by_id if items_by_id is not None else {item.id: item for item in page.items}
    if use_frames and len(unit) == 1:
        item = by_id.get(unit[0])
        if isinstance(item, Graph) and (ungrouped or item.group is None):
            rendered = graph_frames.get(item.id)
            if rendered:
                return union_rects(frame.translated(item.x, item.y) for frame in rendered)
    return selection_bounds((by_id[item_id] for item_id in unit), items_by_id=by_id, text_sizes=text_sizes)


def promote_unit_to_front(
    page: Page,
    item_ids: tuple[Id, ...],
    clicked_id: Id,
    *,
    ungrouped: bool = False,
) -> tuple[Id, ...]:
    """clicked_id が属する単位を先頭(基準)へ移し、ほかの相対順は変えない。"""
    units = selection_units(page, item_ids, ungrouped=ungrouped)
    if len(units) < 2:
        return item_ids
    target_unit = next((unit for unit in units if clicked_id in unit), None)
    if target_unit is None:
        return item_ids
    target_set = set(target_unit)
    front = tuple(item_id for item_id in item_ids if item_id in target_set)
    rest = tuple(item_id for item_id in item_ids if item_id not in target_set)
    return front + rest


def can_run_arrange(unit_count: int, op: AlignOp) -> bool:
    """単位数から操作を実行できるか判定する。"""
    if unit_count < 1:
        return False
    if op in ("dh", "dv"):
        return unit_count >= 3
    if op in ("sw", "sh"):
        return unit_count >= 2
    return True


def has_resizable_target(
    page: Page,
    units: tuple[tuple[Id, ...], ...],
    *,
    to_page: bool,
    ungrouped: bool = False,
) -> bool:
    """幅・高さを変えられる対象(グラフ・四角・丸・画像の単独単位)が候補に含まれるか判定する。"""
    by_id = {item.id: item for item in page.items}
    candidates = units if to_page else units[1:]
    for unit in candidates:
        if len(unit) != 1:
            continue
        item = by_id.get(unit[0])
        if isinstance(item, (Graph, Box, Picture)) and (ungrouped or item.group is None):
            return True
    return False


def _plan_edge_align(
    page: Page,
    units: tuple[tuple[Id, ...], ...],
    unit_rects: list[Rect],
    ref: Rect,
    op: AlignOp,
    *,
    move_first: bool,
    ungrouped: bool,
) -> ArrangePlan:
    moves: dict[Id, tuple[float, float]] = {}
    targets: list[Rect] = []
    start_idx = 0 if move_first else 1
    line_axis: Literal["x", "y"] = "x" if op in ("l", "c", "r") else "y"
    line_val = {
        "l": ref.left, "c": ref.cx, "r": ref.right,
        "t": ref.top, "m": ref.cy, "b": ref.bottom,
    }[op]
    for idx in range(start_idx, len(units)):
        unit = units[idx]
        if unit_is_locked(page, unit, ungrouped=ungrouped):
            continue
        urect = unit_rects[idx]
        if line_axis == "x":
            cur = {"l": urect.left, "c": urect.cx, "r": urect.right}[op]
            dx, dy = line_val - cur, 0.0
        else:
            cur = {"t": urect.top, "m": urect.cy, "b": urect.bottom}[op]
            dx, dy = 0.0, line_val - cur
        if abs(dx) > _EPS or abs(dy) > _EPS:
            for item_id in _unit_move_ids(page, unit, ungrouped=ungrouped):
                moves[item_id] = (dx, dy)
            targets.append(urect.translated(dx, dy))
    line = SnapGuide(axis=line_axis, value=line_val) if moves else None
    return ArrangePlan(moves=moves, sizes={}, targets=tuple(targets), line=line)


def _plan_distribute(
    page: Page,
    units: tuple[tuple[Id, ...], ...],
    unit_rects: list[Rect],
    *,
    horizontal: bool,
    ungrouped: bool,
) -> ArrangePlan:
    ordered = sorted(
        range(len(units)),
        key=lambda i: (unit_rects[i].left if horizontal else unit_rects[i].top, i),
    )
    start = unit_rects[ordered[0]].left if horizontal else unit_rects[ordered[0]].top
    end = max(unit_rects[i].right if horizontal else unit_rects[i].bottom for i in ordered)
    total_size = sum(unit_rects[i].w if horizontal else unit_rects[i].h for i in ordered)
    gap = (end - start - total_size) / (len(ordered) - 1)
    moves: dict[Id, tuple[float, float]] = {}
    targets: list[Rect] = []
    cursor = start
    for idx in ordered:
        unit = units[idx]
        urect = unit_rects[idx]
        cur = urect.left if horizontal else urect.top
        delta = cursor - cur
        cursor += (urect.w if horizontal else urect.h) + gap
        if unit_is_locked(page, unit, ungrouped=ungrouped) or abs(delta) <= _EPS:
            continue
        dx, dy = (delta, 0.0) if horizontal else (0.0, delta)
        for item_id in _unit_move_ids(page, unit, ungrouped=ungrouped):
            moves[item_id] = (dx, dy)
        targets.append(urect.translated(dx, dy))
    return ArrangePlan(moves=moves, sizes={}, targets=tuple(targets), line=None)


def _plan_match_size(
    page: Page,
    by_id: Mapping[Id, Item],
    units: tuple[tuple[Id, ...], ...],
    unit_rects: list[Rect],
    ref: Rect,
    *,
    match_width: bool,
    use_page: bool,
    ungrouped: bool,
) -> ArrangePlan:
    sizes: dict[Id, Rect] = {}
    targets: list[Rect] = []
    start_idx = 0 if use_page else 1
    for idx in range(start_idx, len(units)):
        unit = units[idx]
        if len(unit) != 1 or unit_is_locked(page, unit, ungrouped=ungrouped):
            continue
        item = by_id[unit[0]]
        if not isinstance(item, (Graph, Box, Picture)) or (not ungrouped and item.group is not None):
            continue
        urect = unit_rects[idx]
        margin_w = item.w - urect.w
        margin_h = item.h - urect.h
        if item.keep_ratio and item.w > 0 and item.h > 0:
            ratio = item.w / item.h
            min_w = max(MIN_ITEM_SIZE_MM, MIN_ITEM_SIZE_MM * ratio)
            min_h = min_w / ratio
            if match_width:
                new_w = max(min_w, item.w + (ref.w - urect.w))
                new_h = new_w / ratio
            else:
                new_h = max(min_h, item.h + (ref.h - urect.h))
                new_w = new_h * ratio
        elif match_width:
            new_w = max(MIN_ITEM_SIZE_MM, item.w + (ref.w - urect.w))
            new_h = item.h
        else:
            new_w = item.w
            new_h = max(MIN_ITEM_SIZE_MM, item.h + (ref.h - urect.h))
        if abs(new_w - item.w) > _EPS or abs(new_h - item.h) > _EPS:
            sizes[item.id] = Rect(item.x, item.y, new_w, new_h)
            targets.append(Rect(urect.x, urect.y, max(0.0, new_w - margin_w), max(0.0, new_h - margin_h)))
    return ArrangePlan(moves={}, sizes=sizes, targets=tuple(targets), line=None)


def plan_arrange(
    page: Page,
    item_ids: Iterable[Id],
    op: AlignOp,
    *,
    to_page: bool,
    use_frames: bool,
    graph_frames: Mapping[Id, tuple[Rect, ...]],
    text_sizes: Mapping[Id, tuple[float, float]] | None = None,
    ungrouped: bool = False,
    keep_first: bool = True,
) -> ArrangePlan | None:
    """そろえる・間隔・幅/高さ合わせの実行計画を計算する。実行不可なら None。

    keep_first でなければ、端と中心は、選んだもの全体の囲みに合わせ、最初に選んだものも動かす。
    """
    units = selection_units(page, item_ids, ungrouped=ungrouped)
    if not can_run_arrange(len(units), op):
        return None
    if op in ("sw", "sh") and not has_resizable_target(page, units, to_page=to_page, ungrouped=ungrouped):
        return None
    by_id = {item.id: item for item in page.items}
    unit_rects = [
        unit_bounds(
            page, unit, use_frames=use_frames, graph_frames=graph_frames,
            items_by_id=by_id, text_sizes=text_sizes, ungrouped=ungrouped,
        )
        for unit in units
    ]
    use_page = to_page or len(units) < 2
    ref = Rect(0.0, 0.0, page.width, page.height) if use_page else unit_rects[0]
    if op in ("dh", "dv"):
        return _plan_distribute(page, units, unit_rects, horizontal=(op == "dh"), ungrouped=ungrouped)
    if op in ("sw", "sh"):
        return _plan_match_size(
            page, by_id, units, unit_rects, ref,
            match_width=(op == "sw"), use_page=use_page, ungrouped=ungrouped,
        )
    if not use_page and not keep_first:
        ref = union_rects(unit_rects)
    return _plan_edge_align(page, units, unit_rects, ref, op, move_first=use_page or not keep_first, ungrouped=ungrouped)


def apply_arrange(doc: Document, page_id: Id, plan: ArrangePlan) -> Document:
    """ArrangePlan を 1 回のページ差し替えで適用した新しい Document を返す。"""
    if not plan.moves and not plan.sizes:
        return doc
    idx = _find_page_index(doc, page_id)
    page = doc.pages[idx]
    changed = False
    new_items: list[Item] = []
    for item in page.items:
        updated = item
        if item.id in plan.sizes and isinstance(updated, (Graph, Box, Picture)):
            updated = resize_item(updated, plan.sizes[item.id])
        if item.id in plan.moves:
            dx, dy = plan.moves[item.id]
            updated = _shift_item(updated, dx, dy)
        if updated != item:
            changed = True
        new_items.append(updated)
    if not changed:
        return doc
    new_page = replace(page, items=tuple(new_items))
    return Document(pages=doc.pages[:idx] + (new_page,) + doc.pages[idx + 1 :], projects=doc.projects)
