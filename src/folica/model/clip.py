"""コピー・切り取り・貼り付けの計算ロジック(Folica の中だけ。PySide6 に依存しない)。"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace

from folica.model.document import Arrow, Document, Graph, Id, Item, Project, new_id
from folica.model.edit import _all_group_ids, _all_item_ids, _freeze_arrow_ends, _shift_item, _unique_new_id, get_page, replace_page
from folica.model.geometry import Rect
from folica.model.graph_names import name_copies
from folica.model.layers import cleanup_singleton_groups_page
from folica.model.sync import give_own_data


@dataclass(frozen=True)
class ItemClip:
    """覚えたもの。元のファイルを閉じた後や、元を消した後でも貼れるように、グラフの中身も持つ。"""

    items: tuple[Item, ...]  # 奥から手前の順
    order: tuple[Id, ...]  # 選んだ順(先頭が基準)
    projects: tuple[Project, ...]


def copy_items(doc: Document, page_id: Id, item_ids: Iterable[Id]) -> ItemClip | None:
    """見えているものだけを覚える。一緒に覚えない相手につながった矢印は、今見えている位置で切り離す。"""
    page = get_page(doc, page_id)
    by_id = {item.id: item for item in page.items}
    order = tuple(i for i in dict.fromkeys(item_ids) if i in by_id and not by_id[i].hidden)
    if not order:
        return None
    wanted = set(order)
    items: list[Item] = []
    for item in page.items:
        if item.id not in wanted:
            continue
        if isinstance(item, Arrow):
            item = replace(
                _freeze_arrow_ends(item, by_id),
                from_id=item.from_id if item.from_id in wanted else None,
                to_id=item.to_id if item.to_id in wanted else None,
            )
        items.append(replace(item, locked=False))
    used = dict.fromkeys(item.project for item in items if isinstance(item, Graph))
    return ItemClip(items=tuple(items), order=order, projects=tuple(doc.projects[p] for p in used if p in doc.projects))


def offset_into_page(bounds: Rect, width: float, height: float) -> tuple[float, float]:
    """ページからはみ出さないようにずらす量。入りきらないときは左上に合わせる。"""

    def _axis(start: float, size: float, limit: float) -> float:
        return max(0.0, min(start, limit - size)) - start

    return _axis(bounds.x, bounds.w, width), _axis(bounds.y, bounds.h, height)


def _paste_apart(graph: Graph, projects: dict[Id, Project], clip: ItemClip, project_map: dict[Id, Id]) -> Graph:
    """同期を切ったグラフ。覚えたときの中身を持たせる。"""
    source = next(p for p in clip.projects if p.id == graph.project)
    target = source.id
    while projects.get(target, source) != source:
        target = new_id()
    projects.setdefault(target, replace(source, id=target))
    return replace(graph, project=target, apart_from=project_map.get(graph.apart_from or "", graph.apart_from))


def paste_items(doc: Document, page_id: Id, clip: ItemClip, *, dx: float = 0.0, dy: float = 0.0) -> tuple[Document, tuple[Id, ...]]:
    """覚えたものを新しい番号でいちばん手前に置き、(新 Document, 新 ID 群) を返す。"""
    page = get_page(doc, page_id)
    if not clip.items:
        return doc, ()
    projects = dict(doc.projects)
    project_map: dict[Id, Id] = {}
    together = {i.project for i in clip.items if isinstance(i, Graph) and i.apart_from is None}
    for project in clip.projects:
        target = project.id
        if project.id not in together:  # 同期を切ったグラフの中身は、後で1つずつ持たせる
            continue
        if projects.get(target, project) != project:  # 別のファイルの、同じ番号で中身の違うグラフ
            while (target := new_id()) in projects:
                pass
        projects.setdefault(target, replace(project, id=target))
        project_map[project.id] = target

    used_ids, used_groups = _all_item_ids(doc), _all_group_ids(doc)
    ids = {item.id: _unique_new_id(used_ids) for item in clip.items}
    groups = {g: _unique_new_id(used_groups) for g in dict.fromkeys(i.group for i in clip.items) if g is not None}
    pasted: list[Item] = []
    for item in clip.items:
        moved = replace(_shift_item(item, dx, dy), id=ids[item.id], group=groups.get(item.group) if item.group is not None else None)
        if isinstance(moved, Arrow):
            moved = replace(moved, from_id=ids.get(moved.from_id or ""), to_id=ids.get(moved.to_id or ""))
        elif isinstance(moved, Graph):
            moved = _paste_apart(moved, projects, clip, project_map) if moved.apart_from is not None else replace(
                moved, project=project_map.get(moved.project, moved.project))
        pasted.append(moved)
    used = {i.project for p in doc.pages for i in p.items if isinstance(i, Graph)}
    projects, given = give_own_data(projects, pasted, used)
    new_page = cleanup_singleton_groups_page(replace(page, items=page.items + name_copies(page.items, given)))
    return replace_page(replace(doc, projects=projects), new_page), tuple(ids[i] for i in clip.order)
