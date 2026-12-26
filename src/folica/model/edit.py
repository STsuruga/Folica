"""Document を書き換えずに新しい Document を返す編集関数(PySide6 に依存しない)。"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import replace

from folica.model.document import (
    MAX_PAGE_SIZE_MM,
    PAGE_KINDS,
    Arrow,
    Box,
    Curve,
    Document,
    Graph,
    Id,
    Item,
    Margins,
    Page,
    PageKind,
    Picture,
    Project,
    Text,
    is_safe_project_id,
    margins_problem,
    new_id,
    sheet_tab,
)
from folica.model.geometry import arrow_endpoints
from folica.model.graph_names import name_copies
from folica.model.sync import give_own_data


def _require_finite(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{label}は有限の数値にしてください。")
    return float(value)


def _require_positive(value: object, label: str) -> float:
    num = _require_finite(value, label)
    if num <= 0:
        raise ValueError(f"{label}は 0 より大きい数値にしてください。")
    return num


def _all_item_ids(doc: Document) -> set[Id]:
    return {item.id for page in doc.pages for item in page.items}


def _all_group_ids(doc: Document) -> set[Id]:
    return {item.group for page in doc.pages for item in page.items if item.group is not None}


def _unique_new_id(used: set[Id]) -> Id:
    candidate = new_id()
    while candidate in used:
        candidate = new_id()
    used.add(candidate)
    return candidate


def _find_page_index(doc: Document, page_id: Id) -> int:
    for idx, page in enumerate(doc.pages):
        if page.id == page_id:
            return idx
    raise KeyError(f"シート ID「{page_id}」が見つかりません。")


def _replace_page_at(doc: Document, index: int, page: Page) -> Document:
    pages = doc.pages[:index] + (page,) + doc.pages[index + 1 :]
    return Document(pages=pages, projects=doc.projects)


def _replace_page_items(doc: Document, idx: int, page: Page, new_items: tuple[Item, ...]) -> Document:
    if new_items == page.items:
        return doc
    return _replace_page_at(doc, idx, replace(page, items=new_items))


def _check_unique_item_ids(doc: Document, items: Iterable[Item], *, reject_empty: bool = False) -> None:
    existing_ids = _all_item_ids(doc)
    batch_ids: set[Id] = set()
    for item in items:
        if reject_empty and (not isinstance(item.id, str) or not item.id):
            raise ValueError("要素 ID が空のため追加できません。")
        if item.id in existing_ids or item.id in batch_ids:
            raise ValueError(f"要素 ID「{item.id}」はすでに使われています。")
        batch_ids.add(item.id)


def _find_item_index(page: Page, item_id: Id) -> int:
    for item_idx, existing in enumerate(page.items):
        if existing.id == item_id:
            return item_idx
    raise KeyError(f"要素 ID「{item_id}」がシート内に見つかりません。")


def _reorder_to_edge(doc: Document, page_id: Id, item_ids: Iterable[Id], *, to_front: bool) -> Document:
    idx = _find_page_index(doc, page_id)
    target_ids = set(item_ids)
    if not target_ids:
        return doc
    page = doc.pages[idx]
    selected = [item for item in page.items if item.id in target_ids]
    others = [item for item in page.items if item.id not in target_ids]
    return _replace_page_items(doc, idx, page, tuple(others + selected if to_front else selected + others))


def _step_order(doc: Document, page_id: Id, item_ids: Iterable[Id], *, forward: bool) -> Document:
    idx = _find_page_index(doc, page_id)
    target_ids = set(item_ids)
    if not target_ids:
        return doc
    page = doc.pages[idx]
    items = list(page.items)
    if forward:
        for i in range(len(items) - 2, -1, -1):
            if items[i].id in target_ids and items[i + 1].id not in target_ids:
                items[i], items[i + 1] = items[i + 1], items[i]
    else:
        for i in range(1, len(items)):
            if items[i].id in target_ids and items[i - 1].id not in target_ids:
                items[i], items[i - 1] = items[i - 1], items[i]
    return _replace_page_items(doc, idx, page, tuple(items))


def _freeze_arrow_ends(arrow: Arrow, items_by_id: Mapping[Id, Item]) -> Arrow:
    """見えている端の位置を矢印自身に書き込む(つながりを外しても動かないように)。"""
    (x1, y1), (x2, y2) = arrow_endpoints(arrow, items_by_id)
    return replace(arrow, x1=x1, y1=y1, x2=x2, y2=y2)


def _require_page_size(value: object, label: str) -> float:
    num = _require_positive(value, label)
    if num > MAX_PAGE_SIZE_MM:
        raise ValueError(f"{label}は {MAX_PAGE_SIZE_MM:g} mm までにしてください。")
    return num


def _shift_item(item: Item, dx: float, dy: float, *, respect_connections: bool = False) -> Item:
    if isinstance(item, Arrow):
        move_start = not respect_connections or item.from_id is None
        move_end = not respect_connections or item.to_id is None
        if not move_start and not move_end:
            return item
        return replace(
            item,
            x1=item.x1 + (dx if move_start else 0.0),
            y1=item.y1 + (dy if move_start else 0.0),
            x2=item.x2 + (dx if move_end else 0.0),
            y2=item.y2 + (dy if move_end else 0.0),
        )
    if isinstance(item, Curve):
        return replace(item, points=tuple((px + dx, py + dy) for px, py in item.points))
    if isinstance(item, (Graph, Text, Box, Picture)):
        return replace(item, x=item.x + dx, y=item.y + dy)
    raise ValueError(f"要素「{item.name}」({item.id})は移動に対応していない種類です。")


def get_page(doc: Document, page_id: Id) -> Page:
    """指定 ID のページを返す。無ければ KeyError。"""
    return doc.pages[_find_page_index(doc, page_id)]


def replace_page(doc: Document, page: Page) -> Document:
    """同じ ID のページを差し替えた新しい Document を返す。"""
    idx = _find_page_index(doc, page.id)
    return _replace_page_at(doc, idx, page)


def add_page(doc: Document, page: Page, *, index: int | None = None) -> Document:
    """ページを追加した新しい Document を返す。"""
    if any(existing.id == page.id for existing in doc.pages):
        raise ValueError(f"シート ID「{page.id}」はすでに使われています。")
    _check_unique_item_ids(doc, page.items)
    pos = len(doc.pages) if index is None else max(0, min(index, len(doc.pages)))
    return Document(pages=doc.pages[:pos] + (page,) + doc.pages[pos:], projects=doc.projects)


def remove_page(doc: Document, page_id: Id) -> Document:
    """指定 ID のページを削除した新しい Document を返す。最後の 1 枚は削除しない。"""
    idx = _find_page_index(doc, page_id)
    if len(doc.pages) <= 1:
        raise ValueError("シートは 1 枚以上必要なため、最後のシートは削除できません。")
    return Document(pages=doc.pages[:idx] + doc.pages[idx + 1 :], projects=doc.projects)


def update_page(
    doc: Document, page_id: Id, *, name: str | None = None, width: float | None = None,
    height: float | None = None, kind: PageKind | None = None, margins: Margins | None = None,
) -> Document:
    """ページの属性を更新した新しい Document を返す。同じタブのシートは、いっしょに変える。"""
    page = doc.pages[_find_page_index(doc, page_id)]
    tab = sheet_tab(page)
    changes: dict[str, object] = {}
    if name is not None:
        if not isinstance(name, str):
            raise ValueError("シート名は文字列にしてください。")
        changes["name"] = name
    if width is not None:
        changes["width"] = _require_page_size(width, "シートの幅")
    if height is not None:
        changes["height"] = _require_page_size(height, "シートの高さ")
    if kind is not None:
        if kind not in PAGE_KINDS:
            raise ValueError(f"シートの種類「{kind}」は指定できません。")
        changes["kind"] = kind
    if margins is not None:
        changes["margins"] = margins
    if all(getattr(page, key) == value for key, value in changes.items()):
        return doc
    made = replace(page, **changes)
    if (problem := margins_problem(made.margins, made.width, made.height)) is not None:
        raise ValueError(f"{problem}。")
    return Document(tuple(replace(p, **changes) if sheet_tab(p) == tab else p for p in doc.pages), doc.projects)


def add_project(doc: Document, project: Project) -> Document:
    """グラフデータ(.gra)を追加した新しい Document を返す。"""
    if not is_safe_project_id(project.id):
        raise ValueError(f"グラフデータ ID「{project.id}」にファイル名として使えない文字が含まれています。")
    if project.id in doc.projects:
        raise ValueError(f"グラフデータ ID「{project.id}」はすでに存在します。")
    return Document(pages=doc.pages, projects={**doc.projects, project.id: project})


def replace_project_data(doc: Document, project_id: Id, data: bytes) -> Document:
    """指定したグラフデータの中身だけを差し替えた新しい Document を返す。"""
    if project_id not in doc.projects:
        raise KeyError(f"グラフデータ ID「{project_id}」が見つかりません。")
    if not isinstance(data, bytes):
        raise ValueError("グラフデータの中身はバイト列にしてください。")
    current = doc.projects[project_id]
    if current.data == data:
        return doc
    return Document(pages=doc.pages, projects={**doc.projects, project_id: replace(current, data=data)})


def add_item(doc: Document, page_id: Id, item: Item) -> Document:
    """ページ末尾に要素を 1 つ追加した新しい Document を返す。"""
    return add_items(doc, page_id, (item,))


def add_items(doc: Document, page_id: Id, items: Iterable[Item]) -> Document:
    """ページ末尾に複数要素を追加した新しい Document を返す。"""
    idx = _find_page_index(doc, page_id)
    new_items = tuple(items)
    if not new_items:
        return doc
    _check_unique_item_ids(doc, new_items, reject_empty=True)
    return _replace_page_at(doc, idx, replace(doc.pages[idx], items=doc.pages[idx].items + new_items))


def replace_item(doc: Document, page_id: Id, item: Item) -> Document:
    """ページ内の同じ ID の要素を差し替えた新しい Document を返す。"""
    idx = _find_page_index(doc, page_id)
    page = doc.pages[idx]
    item_idx = _find_item_index(page, item.id)
    return _replace_page_at(doc, idx, replace(page, items=page.items[:item_idx] + (item,) + page.items[item_idx + 1 :]))


_LOCKED_GEOMETRY_FIELDS = frozenset({"x", "y", "w", "h", "keep_ratio", "x1", "y1", "x2", "y2", "points"})


def update_items(
    doc: Document, page_id: Id, changes_by_id: Mapping[Id, Mapping[str, object]], *, respect_lock: bool = True,
) -> Document:
    """複数要素の変更を 1 回のページ差し替えで適用した新しい Document を返す。"""
    if not changes_by_id:
        return doc
    idx = _find_page_index(doc, page_id)
    page = doc.pages[idx]
    by_id = {item.id: item for item in page.items}
    for item_id, changes in changes_by_id.items():
        if item_id not in by_id:
            raise KeyError(f"要素 ID「{item_id}」がシート内に見つかりません。")
        if "id" in changes and changes["id"] != item_id:
            raise ValueError("要素の ID は変更できません。")
    new_items: list[Item] = []
    for item in page.items:
        raw = changes_by_id.get(item.id)
        if not raw:
            new_items.append(item)
            continue
        applied = {k: v for k, v in raw.items() if k not in _LOCKED_GEOMETRY_FIELDS} if respect_lock and item.locked else dict(raw)
        new_items.append(replace(item, **applied) if applied else item)
    return _replace_page_items(doc, idx, page, tuple(new_items))


def update_item(doc: Document, page_id: Id, item_id: Id, **changes: object) -> Document:
    """指定要素の一部フィールドを変更した新しい Document を返す。"""
    return update_items(doc, page_id, {item_id: changes})


def move_items(doc: Document, page_id: Id, item_ids: Iterable[Id], dx: float, dy: float, *, respect_lock: bool = True) -> Document:
    """指定した要素を (dx, dy) mm 平行移動した新しい Document を返す。"""
    dx_val, dy_val = _require_finite(dx, "横の移動量"), _require_finite(dy, "縦の移動量")
    idx = _find_page_index(doc, page_id)
    target_ids = set(item_ids)
    if not target_ids or (dx_val == 0 and dy_val == 0):
        return doc
    page = doc.pages[idx]
    new_items = tuple(
        _shift_item(item, dx_val, dy_val, respect_connections=True)
        if item.id in target_ids and (not respect_lock or not item.locked)
        else item
        for item in page.items
    )
    return _replace_page_items(doc, idx, page, new_items)


def delete_items(doc: Document, page_id: Id, item_ids: Iterable[Id]) -> Document:
    """指定要素を削除し、消された要素につながっていた矢印は、今の位置に残して接続だけ外す。"""
    idx = _find_page_index(doc, page_id)
    removed = set(item_ids)
    if not removed:
        return doc
    page = doc.pages[idx]
    by_id = {item.id: item for item in page.items}
    new_items: list[Item] = []
    changed = False
    for item in page.items:
        if item.id in removed:
            changed = True
            continue
        if isinstance(item, Arrow) and (item.from_id in removed or item.to_id in removed):
            new_from = None if item.from_id in removed else item.from_id
            new_to = None if item.to_id in removed else item.to_id
            item = replace(_freeze_arrow_ends(item, by_id), from_id=new_from, to_id=new_to)
            changed = True
        new_items.append(item)
    if not changed:
        return doc
    group_counts = Counter(item.group for item in new_items if item.group is not None)
    singles = {gid for gid, count in group_counts.items() if count == 1}
    final_items = tuple(replace(item, group=None) if item.group in singles else item for item in new_items)
    return _replace_page_at(doc, idx, replace(page, items=final_items))


def free_shape(doc: Document, page_id: Id, curve: Curve, text: Text | None) -> Document:
    """同じ番号の図形を、自由な形に替える。

    自由な形には、中の文字もつながる矢印も持たせられない。文字は別の文字 text として、すぐ手前に置き、
    矢印は今の位置に残してつながりだけを外す。
    """
    idx = _find_page_index(doc, page_id)
    page = doc.pages[idx]
    by_id = {item.id: item for item in page.items}
    if not isinstance(by_id.get(curve.id), Box):
        raise KeyError(f"図形「{curve.id}」がシート内に見つかりません。")
    items: list[Item] = []
    for item in page.items:
        if item.id == curve.id:
            items += [curve] if text is None else [curve, text]
        elif isinstance(item, Arrow) and curve.id in (item.from_id, item.to_id):
            items.append(replace(
                _freeze_arrow_ends(item, by_id),
                from_id=None if item.from_id == curve.id else item.from_id, to_id=None if item.to_id == curve.id else item.to_id))
        else:
            items.append(item)
    return _replace_page_at(doc, idx, replace(page, items=tuple(items)))


def group_items(doc: Document, page_id: Id, item_ids: Iterable[Id], *, group_id: Id | None = None) -> Document:
    """指定要素(および属していた既存まとまりの全要素)を 1 つのまとまりに統合する。"""
    idx = _find_page_index(doc, page_id)
    requested = set(item_ids)
    if not requested:
        return doc
    page = doc.pages[idx]
    existing_groups = {item.group for item in page.items if item.id in requested and item.group is not None}
    member_ids = {item.id for item in page.items if item.id in requested or item.group in existing_groups}
    if len(member_ids) < 2:
        return doc
    if group_id is None:
        member_groups = {item.group for item in page.items if item.id in member_ids}
        if len(member_groups) == 1 and None not in member_groups:
            return doc
        gid = _unique_new_id(_all_group_ids(doc))
    else:
        if not isinstance(group_id, str) or not group_id:
            raise ValueError("まとまり ID が空のため指定できません。")
        gid = group_id
    new_items = tuple(replace(item, group=gid) if item.id in member_ids and item.group != gid else item for item in page.items)
    return _replace_page_items(doc, idx, page, new_items)


def ungroup_items(doc: Document, page_id: Id, item_ids: Iterable[Id]) -> Document:
    """指定要素と同じまとまりに属する全要素のまとまりを解除する。"""
    idx = _find_page_index(doc, page_id)
    requested = set(item_ids)
    if not requested:
        return doc
    page = doc.pages[idx]
    target_groups = {item.group for item in page.items if item.id in requested and item.group is not None}
    if not target_groups:
        return doc
    return _replace_page_items(
        doc, idx, page, tuple(replace(item, group=None) if item.group in target_groups else item for item in page.items),
    )


def bring_to_front(doc: Document, page_id: Id, item_ids: Iterable[Id]) -> Document:
    """指定要素を相対順を保ったまま最前面(末尾)へ移す。"""
    return _reorder_to_edge(doc, page_id, item_ids, to_front=True)


def send_to_back(doc: Document, page_id: Id, item_ids: Iterable[Id]) -> Document:
    """指定要素を相対順を保ったまま最背面(先頭)へ移す。"""
    return _reorder_to_edge(doc, page_id, item_ids, to_front=False)


def bring_forward(doc: Document, page_id: Id, item_ids: Iterable[Id]) -> Document:
    """指定要素を 1 つずつ手前へ移す。"""
    return _step_order(doc, page_id, item_ids, forward=True)


def send_backward(doc: Document, page_id: Id, item_ids: Iterable[Id]) -> Document:
    """指定要素を 1 つずつ奥へ移す。"""
    return _step_order(doc, page_id, item_ids, forward=False)


def reorder_items(doc: Document, page_id: Id, ordered_ids: Iterable[Id]) -> Document:
    """ページ内の全要素を指定された ID 順(奥→手前)に並べ替える。"""
    idx = _find_page_index(doc, page_id)
    page = doc.pages[idx]
    order = tuple(ordered_ids)
    by_id = {item.id: item for item in page.items}
    if len(order) != len(by_id) or len(set(order)) != len(order) or set(order) != set(by_id):
        raise ValueError("並べ替えの要素一覧が現在のシートの要素と一致していません。")
    return _replace_page_items(doc, idx, page, tuple(by_id[item_id] for item_id in order))


def duplicate_items(
    doc: Document, page_id: Id, item_ids: Iterable[Id], *, dx: float = 4.0, dy: float = 4.0,
) -> tuple[Document, tuple[Id, ...]]:
    """指定要素を (dx, dy) mm ずらして複製し、(新 Document, 新 ID 群) を返す。"""
    dx_val, dy_val = _require_finite(dx, "複製の横のずらし量"), _require_finite(dy, "複製の縦のずらし量")
    idx = _find_page_index(doc, page_id)
    page = doc.pages[idx]
    by_id = {item.id: item for item in page.items}
    requested_order = tuple(dict.fromkeys(item_id for item_id in item_ids if item_id in by_id))
    target_ids = set(requested_order)
    sources = [item for item in page.items if item.id in target_ids]
    if not sources:
        return doc, ()
    used_ids, used_groups = _all_item_ids(doc), _all_group_ids(doc)
    id_map: dict[Id, Id] = {item.id: _unique_new_id(used_ids) for item in sources}
    group_map: dict[Id, Id] = {}
    for item in sources:
        if item.group is not None and item.group not in group_map:
            group_map[item.group] = _unique_new_id(used_groups)
    copies: list[Item] = []
    for item in sources:
        visible = _freeze_arrow_ends(item, by_id) if isinstance(item, Arrow) else item
        shifted = _shift_item(visible, dx_val, dy_val)
        new_group = group_map[item.group] if item.group is not None else None
        if isinstance(shifted, Arrow):
            new_from = id_map.get(item.from_id) if item.from_id is not None else None
            new_to = id_map.get(item.to_id) if item.to_id is not None else None
            copies.append(replace(shifted, id=id_map[item.id], group=new_group, from_id=new_from, to_id=new_to))
        else:
            copies.append(replace(shifted, id=id_map[item.id], group=new_group))
    new_ids = tuple(id_map[item_id] for item_id in requested_order)
    projects, given = give_own_data(doc.projects, copies, {i.project for p in doc.pages for i in p.items if isinstance(i, Graph)})
    new_page = replace(page, items=page.items + name_copies(page.items, given))
    return replace(_replace_page_at(doc, idx, new_page), projects=projects), new_ids
