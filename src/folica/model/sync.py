"""同じグラフを、いっしょに替えるか、別々にするか(PySide6 に依存しない)。

同期がオンのグラフどうしは、同じ project を指す。だから、直せばいっしょに替わる。
オフにしたグラフは、自分だけの写しを指し、離れる前の project の番号を apart_from に覚える。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Literal

from folica.model.document import Document, Graph, Id, Item, Page, Project, new_id

Keep = Literal["mine", "others"]


@dataclass(frozen=True)
class SyncState:
    """moving は、直すといっしょに替わるグラフのあるページ。apart は、同じ元だが、いっしょには替わらないもの。"""

    on: bool
    moving: tuple[Page, ...]
    apart: tuple[Page, ...]


def sync_key(graph: Graph) -> Id:
    """同じ元から来たグラフどうしで等しい番号。"""
    return graph.apart_from or graph.project


def _graphs(doc: Document) -> list[tuple[Page, Graph]]:
    return [(page, item) for page in doc.pages for item in page.items if isinstance(item, Graph)]


def find_graph(doc: Document, graph_id: Id) -> Graph | None:
    return next((graph for _page, graph in _graphs(doc) if graph.id == graph_id), None)


def _need(doc: Document, graph_id: Id) -> Graph:
    if (graph := find_graph(doc, graph_id)) is None:
        raise KeyError(f"グラフ「{graph_id}」が見つかりません。")
    return graph


def pages_using(doc: Document, project_id: Id) -> tuple[Page, ...]:
    return tuple(p for p in doc.pages if any(isinstance(i, Graph) and i.project == project_id for i in p.items))


def sync_state(doc: Document, graph_id: Id) -> SyncState:
    graph = _need(doc, graph_id)
    others = [(p, g) for p, g in _graphs(doc) if g.id != graph_id and sync_key(g) == sync_key(graph)]
    moving = {p.id: p for p, g in others if g.project == graph.project}
    apart = {p.id: p for p, g in others if g.project != graph.project}
    return SyncState(graph.apart_from is None, tuple(moving.values()), tuple(apart.values()))


def _with(doc: Document, graph: Graph, projects: Mapping[Id, Project], old: Id) -> Document:
    """graph を入れ替え、だれも使わなくなった old を片づける。"""
    pages = tuple(
        replace(p, items=tuple(graph if i.id == graph.id else i for i in p.items)) if any(i.id == graph.id for i in p.items) else p
        for p in doc.pages
    )
    if not any(isinstance(i, Graph) and i.project == old for p in pages for i in p.items):
        projects = {k: v for k, v in projects.items() if k != old}
    return Document(pages, projects)


def _unused(projects: Mapping[Id, Project]) -> Id:
    while (fresh := new_id()) in projects:
        pass
    return fresh


def set_apart(doc: Document, graph_id: Id) -> Document:
    """同期を切る。中身は今のまま、このグラフだけのものにする。"""
    graph = _need(doc, graph_id)
    source = doc.projects[graph.project]
    if graph.apart_from is not None or source.removed:
        return doc
    own = replace(source, id=_unused(doc.projects))
    return _with(doc, replace(graph, project=own.id, apart_from=source.id), {**doc.projects, own.id: own}, source.id)


def differs_from_others(doc: Document, graph_id: Id) -> bool:
    """同期を入れると、どちらかの中身が替わるか。"""
    graph = _need(doc, graph_id)
    if graph.apart_from is None or not pages_using(doc, graph.apart_from):
        return False
    return doc.projects[graph.apart_from].data != doc.projects[graph.project].data


def rejoin(doc: Document, graph_id: Id, keep: Keep) -> Document:
    """同期を入れる。mine はこのグラフの中身に、others はほかのグラフの中身に合わせる。"""
    graph = _need(doc, graph_id)
    if graph.apart_from is None:
        return doc
    key, projects = graph.apart_from, dict(doc.projects)
    if keep == "mine" or not pages_using(doc, key):
        projects[key] = replace(projects[graph.project], id=key)
    return _with(doc, replace(graph, project=key, apart_from=None), projects, graph.project)


def give_own_data(projects: Mapping[Id, Project], items: Iterable[Item], used: Iterable[Id]) -> tuple[dict[Id, Project], tuple[Item, ...]]:
    """写した items のうち、同期を切ったグラフに、自分だけの中身を持たせる。used は、ほかのグラフが使っている番号。"""
    result, taken, given = dict(projects), set(used), []
    for item in items:
        if isinstance(item, Graph) and item.apart_from is not None:
            if item.project in taken:
                own = replace(result[item.project], id=_unused(result))
                result[own.id] = own
                item = replace(item, project=own.id)
            taken.add(item.project)
        given.append(item)
    return result, tuple(given)


def project_to_update(doc: Document, graph_id: Id | None, key: Id | None, project_id: Id) -> Id:
    """Graphica で開いた後に同期を切り替えても、開いたグラフの方を直すように、差し替える先を選び直す。"""
    graph = find_graph(doc, graph_id) if graph_id is not None else None
    return graph.project if graph is not None and sync_key(graph) == key else project_id
