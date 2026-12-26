"""重ね順・鍵(locked)・隠す(hidden)・まとまり整理の計算ロジック(PySide6 に依存しない)。"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import replace

from folica.model.document import Arrow, Box, Curve, Document, Graph, Id, Item, Page, Picture, Text
from folica.model.edit import delete_items, duplicate_items, get_page, reorder_items, replace_page, update_items

_WHITESPACE_RE = re.compile(r"\s+")


def cleanup_singleton_groups_page(page: Page) -> Page:
    """1 つだけになったまとまり(隠したものも数える)をまとまりなしへ戻した Page を返す。"""
    counts = Counter(item.group for item in page.items if item.group is not None)
    singles = {gid for gid, count in counts.items() if count == 1}
    if not singles:
        return page
    new_items = tuple(replace(item, group=None) if item.group in singles else item for item in page.items)
    return replace(page, items=new_items)


def cleanup_singleton_groups(doc: Document, page_id: Id) -> Document:
    """指定ページで 1 つだけになったまとまりを解消した新しい Document を返す。"""
    page = get_page(doc, page_id)
    cleaned = cleanup_singleton_groups_page(page)
    if cleaned == page:
        return doc
    return replace_page(doc, cleaned)


def group_has_locked(page: Page, group_id: Id | None) -> bool:
    """指定まとまりの中に(隠したものも含め)鍵が掛かった要素が 1 つでもあるか返す。"""
    if group_id is None:
        return False
    return any(item.locked for item in page.items if item.group == group_id)


def is_item_locked_for_edit(page: Page, item_id: Id, *, ungrouped: bool = False) -> bool:
    """要素が編集不可(鍵あり)か返す。まとまり選択時は 1 つでも鍵があれば全体が不可。"""
    item = next((i for i in page.items if i.id == item_id), None)
    if item is None:
        return False
    if item.locked:
        return True
    if not ungrouped and item.group is not None:
        return group_has_locked(page, item.group)
    return False


def expand_group_with_hidden(page: Page, item_ids: Iterable[Id]) -> tuple[Id, ...]:
    """指定 ID と、同じまとまりに属する全要素(隠したものも含む)の ID を重複なく返す。"""
    by_id = {item.id: item for item in page.items}
    result: list[Id] = []
    seen: set[Id] = set()
    groups: set[Id] = set()
    for item_id in item_ids:
        item = by_id.get(item_id)
        if item is None or item_id in seen:
            continue
        seen.add(item_id)
        result.append(item_id)
        if item.group is not None:
            groups.add(item.group)
    if groups:
        for item in page.items:
            if item.group in groups and item.id not in seen:
                seen.add(item.id)
                result.append(item.id)
    return tuple(result)


def expand_move_ids(page: Page, item_ids: Iterable[Id], *, ungrouped: bool = False) -> tuple[Id, ...]:
    """移動対象(ドラッグ・矢印キー)の ID 群を返す。

    - 通常選択(ungrouped=False): まとまり内の隠したものも含めるが、まとまりの 1 つでも
      鍵が掛かっていればまとまり全体を除外する。
    - ダイレクト選択(ungrouped=True): まとまりを広げず、鍵あり・非表示を除く。
    - 両端がつながった矢印は単体移動できないため除外する。
    """
    by_id = {item.id: item for item in page.items}
    locked_groups = {item.group for item in page.items if item.group is not None and item.locked}
    candidates = tuple(dict.fromkeys(item_ids)) if ungrouped else expand_group_with_hidden(page, item_ids)

    movable: list[Id] = []
    for item_id in candidates:
        item = by_id.get(item_id)
        if item is None or item.locked:
            continue
        if ungrouped and item.hidden:
            continue
        if not ungrouped and item.group is not None and item.group in locked_groups:
            continue
        if isinstance(item, Arrow) and item.from_id is not None and item.to_id is not None:
            continue
        movable.append(item_id)
    return tuple(movable)


def set_items_locked(doc: Document, page_id: Id, item_ids: Iterable[Id], locked: bool) -> Document:
    """指定要素の鍵状態を切り替える。まとまりの 1 つを変えるとまとまり全体(隠したものも含む)に掛かる。"""
    page = get_page(doc, page_id)
    expanded = expand_group_with_hidden(page, item_ids)
    if not expanded:
        return doc
    by_id = {item.id: item for item in page.items}
    changes = {iid: {"locked": locked} for iid in expanded if by_id[iid].locked != locked}
    if not changes:
        return doc
    return update_items(doc, page_id, changes, respect_lock=False)


def set_item_hidden(doc: Document, page_id: Id, item_id: Id, hidden: bool) -> Document:
    """指定要素 1 つの表示・非表示を切り替える(まとまりには広げない)。"""
    page = get_page(doc, page_id)
    item = next((i for i in page.items if i.id == item_id), None)
    if item is None or item.hidden == hidden:
        return doc
    return update_items(doc, page_id, {item_id: {"hidden": hidden}}, respect_lock=False)


def rename_item(doc: Document, page_id: Id, item_id: Id, new_name: str) -> Document:
    """要素の名前を変更する。空白のみ・文字要素・変更なしの場合は元の Document を返す。"""
    cleaned = new_name.strip()
    if not cleaned:
        return doc
    page = get_page(doc, page_id)
    item = next((i for i in page.items if i.id == item_id), None)
    if item is None or isinstance(item, Text) or item.name == cleaned:
        return doc
    return update_items(doc, page_id, {item_id: {"name": cleaned}}, respect_lock=False)


def delete_unlocked_visible_items(
    doc: Document,
    page_id: Id,
    item_ids: Iterable[Id],
    *,
    ungrouped: bool = False,
) -> tuple[Document, tuple[Id, ...], bool]:
    """見えている・鍵の掛かっていない要素だけを消し、(新 Document, 消した ID 群, 鍵で残したか) を返す。

    削除後に 1 つだけ残ったまとまり(隠したものも数える)は同じ Document 内でまとまりなしへ戻す。
    """
    page = get_page(doc, page_id)
    by_id = {item.id: item for item in page.items}
    locked_groups = {item.group for item in page.items if item.group is not None and item.locked}

    deletable: list[Id] = []
    skipped_locked = False
    for item_id in dict.fromkeys(item_ids):
        item = by_id.get(item_id)
        if item is None or item.hidden:
            continue
        is_locked = item.locked or (not ungrouped and item.group is not None and item.group in locked_groups)
        if is_locked:
            skipped_locked = True
            continue
        deletable.append(item_id)

    if not deletable:
        return doc, (), skipped_locked
    after_delete = delete_items(doc, page_id, deletable)
    cleaned = cleanup_singleton_groups(after_delete, page_id)
    return cleaned, tuple(deletable), skipped_locked


def duplicate_visible_items(
    doc: Document,
    page_id: Id,
    item_ids: Iterable[Id],
    *,
    dx: float = 4.0,
    dy: float = 4.0,
) -> tuple[Document, tuple[Id, ...]]:
    """見えている要素だけを複製する。複製には鍵を掛けず、1 つだけのまとまりも作らない。"""
    page = get_page(doc, page_id)
    by_id = {item.id: item for item in page.items}
    visible_ids = tuple(
        item_id for item_id in dict.fromkeys(item_ids)
        if item_id in by_id and not by_id[item_id].hidden
    )
    if not visible_ids:
        return doc, ()
    duped_doc, new_ids = duplicate_items(doc, page_id, visible_ids, dx=dx, dy=dy)
    if not new_ids:
        return doc, ()

    duped_page = get_page(duped_doc, page_id)
    new_id_set = set(new_ids)
    # 複製したものには鍵を掛けない
    unlocked_items = tuple(
        replace(item, locked=False) if item.id in new_id_set and item.locked else item
        for item in duped_page.items
    )
    cleaned_page = cleanup_singleton_groups_page(replace(duped_page, items=unlocked_items))
    return replace_page(duped_doc, cleaned_page), new_ids


def _group_span_in_order(items: list[Item], group_id: Id) -> tuple[int, int]:
    indices = [idx for idx, item in enumerate(items) if item.group == group_id]
    return indices[0], indices[-1]


def _snap_slot_outside_groups(ui_items: list[Item], raw_slot: int, *, moving_down: bool) -> int:
    """UI 並び(上が手前)上の挿入位置が他まとまりの途中なら、そのまとまりの外へ寄せる。"""
    n = len(ui_items)
    slot = max(0, min(n, raw_slot))
    visited: set[int] = set()
    while slot not in visited:
        visited.add(slot)
        split_group: Id | None = None
        if 0 < slot < n:
            before_groups = {item.group for item in ui_items[:slot] if item.group is not None}
            after_groups = {item.group for item in ui_items[slot:] if item.group is not None}
            shared = before_groups & after_groups
            if shared:
                # 最も狭い範囲のまとまりから順に外側へ逃がす
                split_group = min(shared, key=lambda g: _group_span_in_order(ui_items, g)[1] - _group_span_in_order(ui_items, g)[0])
        if split_group is None:
            return slot
        first_idx, last_idx = _group_span_in_order(ui_items, split_group)
        top_edge = first_idx
        bottom_edge = last_idx + 1
        dist_top = slot - top_edge
        dist_bottom = bottom_edge - slot
        if dist_top < dist_bottom:
            slot = top_edge
        elif dist_bottom < dist_top:
            slot = bottom_edge
        else:
            slot = bottom_edge if moving_down else top_edge
    return slot


def resolve_drop_slot(page: Page, moving_ids: Iterable[Id], raw_ui_slot: int) -> int:
    """ドラッグ先の UI スロット番号(0=最前面 .. len(items)=最背面)を、まとまりを割らない位置へ補正する。"""
    expanded = set(expand_group_with_hidden(page, moving_ids))
    ui_all = list(reversed(page.items))
    n = len(ui_all)
    clamped = max(0, min(n, raw_ui_slot))
    if not expanded:
        return clamped
    orig_indices = [idx for idx, item in enumerate(ui_all) if item.id in expanded]
    if not orig_indices:
        return clamped
    avg_orig = (orig_indices[0] + orig_indices[-1] + 1) / 2.0
    moving_down = clamped >= avg_orig

    # 残る要素だけでスロット位置を計算し、全体リスト座標へ戻す
    remaining_before = sum(1 for item in ui_all[:clamped] if item.id not in expanded)
    ui_remaining = [item for item in ui_all if item.id not in expanded]
    snapped_rem = _snap_slot_outside_groups(ui_remaining, remaining_before, moving_down=moving_down)
    if snapped_rem <= 0:
        return 0
    if snapped_rem >= len(ui_remaining):
        return n
    anchor_id = ui_remaining[snapped_rem].id
    return next(idx for idx, item in enumerate(ui_all) if item.id == anchor_id)


def drop_reorder_items(doc: Document, page_id: Id, moving_ids: Iterable[Id], raw_ui_slot: int) -> Document:
    """ドラッグ＆ドロップで重ね順を変える。まとまり全体が中の順を保って動き、他まとまりへ割り込まない。"""
    page = get_page(doc, page_id)
    expanded = set(expand_group_with_hidden(page, moving_ids))
    if not expanded:
        return doc

    ui_all = list(reversed(page.items))
    clamped = max(0, min(len(ui_all), raw_ui_slot))
    orig_indices = [idx for idx, item in enumerate(ui_all) if item.id in expanded]
    if not orig_indices:
        return doc
    moving_down = clamped >= (orig_indices[0] + orig_indices[-1] + 1) / 2.0

    ui_moving = [item for item in ui_all if item.id in expanded]
    ui_remaining = [item for item in ui_all if item.id not in expanded]
    rem_slot = sum(1 for item in ui_all[:clamped] if item.id not in expanded)
    snapped_rem = _snap_slot_outside_groups(ui_remaining, rem_slot, moving_down=moving_down)
    new_ui_order = ui_remaining[:snapped_rem] + ui_moving + ui_remaining[snapped_rem:]
    new_back_to_front = tuple(item.id for item in reversed(new_ui_order))
    return reorder_items(doc, page_id, new_back_to_front)


def _step_order_ids(page: Page, item_ids: Iterable[Id], *, forward: bool) -> tuple[Id, ...]:
    """まとまり単位で 1 つ手前(forward=True)または奥(forward=False)へ動かした新しい奥→手前 ID 順を返す。"""
    expanded = set(expand_group_with_hidden(page, item_ids))
    if not expanded:
        return tuple(item.id for item in page.items)

    items = list(page.items)
    # 選択対象をまとまりごとの塊(グループ ID または単体 ID)へ分ける
    block_keys: list[tuple[bool, Id]] = []
    seen_keys: set[tuple[bool, Id]] = set()
    for item in items:
        if item.id not in expanded:
            continue
        key = (True, item.group) if item.group is not None else (False, item.id)
        if key not in seen_keys:
            seen_keys.add(key)
            block_keys.append(key)

    def _block_indices(key: tuple[bool, Id]) -> list[int]:
        is_group, target = key
        if is_group:
            return [idx for idx, it in enumerate(items) if it.group == target]
        return [idx for idx, it in enumerate(items) if it.id == target]

    if forward:
        block_keys.sort(key=lambda k: _block_indices(k)[-1], reverse=True)
        for key in block_keys:
            indices = _block_indices(key)
            first_idx, last_idx = indices[0], indices[-1]
            is_contiguous = len(indices) == last_idx - first_idx + 1
            if last_idx == len(items) - 1 and is_contiguous:
                continue
            block_set = set(indices)
            block_items = [items[i] for i in indices]
            if last_idx == len(items) - 1:
                items = [it for idx, it in enumerate(items) if idx not in block_set] + block_items
                continue
            next_item = items[last_idx + 1]
            if next_item.id in expanded:
                continue
            if next_item.group is not None:
                anchor_idx = max(idx for idx, it in enumerate(items) if it.group == next_item.group)
            else:
                anchor_idx = last_idx + 1
            anchor_id = items[anchor_idx].id
            remaining = [it for idx, it in enumerate(items) if idx not in block_set]
            insert_pos = next(idx for idx, it in enumerate(remaining) if it.id == anchor_id) + 1
            items = remaining[:insert_pos] + block_items + remaining[insert_pos:]
    else:
        block_keys.sort(key=lambda k: _block_indices(k)[0])
        for key in block_keys:
            indices = _block_indices(key)
            first_idx, last_idx = indices[0], indices[-1]
            is_contiguous = len(indices) == last_idx - first_idx + 1
            if first_idx == 0 and is_contiguous:
                continue
            block_set = set(indices)
            block_items = [items[i] for i in indices]
            if first_idx == 0:
                items = block_items + [it for idx, it in enumerate(items) if idx not in block_set]
                continue
            prev_item = items[first_idx - 1]
            if prev_item.id in expanded:
                continue
            if prev_item.group is not None:
                anchor_idx = min(idx for idx, it in enumerate(items) if it.group == prev_item.group)
            else:
                anchor_idx = first_idx - 1
            anchor_id = items[anchor_idx].id
            remaining = [it for idx, it in enumerate(items) if idx not in block_set]
            insert_pos = next(idx for idx, it in enumerate(remaining) if it.id == anchor_id)
            items = remaining[:insert_pos] + block_items + remaining[insert_pos:]

    return tuple(item.id for item in items)


def can_step_z_order(page: Page, item_ids: Iterable[Id], *, forward: bool) -> bool:
    """指定要素を 1 つ手前・奥へ動かせるか返す(いちばん端なら False)。"""
    current = tuple(item.id for item in page.items)
    if not current:
        return False
    return _step_order_ids(page, item_ids, forward=forward) != current


def step_z_order(doc: Document, page_id: Id, item_ids: Iterable[Id], *, forward: bool) -> Document:
    """Ctrl+] / Ctrl+[ 用: まとまりごとに 1 つ手前または奥へ移した新しい Document を返す。"""
    page = get_page(doc, page_id)
    new_order = _step_order_ids(page, item_ids, forward=forward)
    return reorder_items(doc, page_id, new_order)


def layer_display_name(item: Item) -> str:
    """重ね順一覧に出す表示名を返す(文字は中身、ほかは item.name)。"""
    if isinstance(item, Text):
        raw = "\n".join("".join(run.text for run in para) for para in item.text.paragraphs)
        collapsed = _WHITESPACE_RE.sub(" ", raw).strip()
        return collapsed if collapsed else (item.name or "文字")
    return item.name


def layer_icon_name(item: Item) -> str:
    """重ね順一覧の行頭に使うアイコン名を返す。"""
    if isinstance(item, Graph):
        return "chart-line"
    if isinstance(item, Picture):
        return "photo"
    if isinstance(item, Text):
        return "typography"
    if isinstance(item, Box):
        return {"ellipse": "circle", "polygon": "polygon"}.get(item.kind, "rect")
    if isinstance(item, Arrow):
        return "arrow"
    if isinstance(item, Curve):
        return "curve"
    return "rect"


def select_layer_range(
    page: Page,
    anchor_id: Id,
    target_id: Id,
    *,
    ungrouped: bool = False,
) -> tuple[Id, ...]:
    """重ね順一覧で anchor_id から target_id までの範囲にある表示中要素 ID 群を返す。

    anchor 側を先頭(基準)にした順で返し、通常選択時はまとまり全体へ広げる。
    """
    ui_ids = [item.id for item in reversed(page.items)]
    if anchor_id not in ui_ids or target_id not in ui_ids:
        return ()
    a_idx = ui_ids.index(anchor_id)
    t_idx = ui_ids.index(target_id)
    step = 1 if t_idx >= a_idx else -1
    span_ids = [ui_ids[i] for i in range(a_idx, t_idx + step, step)]

    by_id = {item.id: item for item in page.items}
    result: list[Id] = []
    seen: set[Id] = set()
    for item_id in span_ids:
        item = by_id.get(item_id)
        if item is None or item.hidden:
            continue
        if ungrouped or item.group is None:
            if item_id not in seen:
                seen.add(item_id)
                result.append(item_id)
        else:
            for member in page.items:
                if not member.hidden and member.group == item.group and member.id not in seen:
                    seen.add(member.id)
                    result.append(member.id)
    return tuple(result)
