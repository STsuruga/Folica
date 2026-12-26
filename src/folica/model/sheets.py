"""タブとシート(PySide6 に依存しない)。

Page 1つがシート1枚。同じタブのシートは、続けて並び、名前・大きさ・種類が同じで、sheet_tab が等しい。
"""

from __future__ import annotations

from dataclasses import replace

from folica.model.document import Document, Graph, Id, Page, sheet_tab
from folica.model.edit import _unique_new_id, add_page, get_page
from folica.model.sync import give_own_data


def sheets_with(doc: Document, page_id: Id) -> tuple[Page, ...]:
    """このシートと同じタブのシート(自分も入る)。"""
    key = sheet_tab(get_page(doc, page_id))
    return tuple(p for p in doc.pages if sheet_tab(p) == key)


def tabs(doc: Document) -> tuple[tuple[Page, ...], ...]:
    found: dict[Id, list[Page]] = {}
    for page in doc.pages:
        found.setdefault(sheet_tab(page), []).append(page)
    return tuple(tuple(sheets) for sheets in found.values())


def sheet_label(doc: Document, page: Page) -> str:
    """ほかのシートと見分けがつく呼び名。シートが1枚のタブは、タブの名前だけ。"""
    sheets = sheets_with(doc, page.id)
    return page.name if len(sheets) == 1 else f"{page.name} {[s.id for s in sheets].index(page.id) + 1}"


def _after(doc: Document, page_id: Id) -> int:
    return next(i for i, p in enumerate(doc.pages) if p.id == page_id) + 1


def add_sheet(doc: Document, page_id: Id) -> tuple[Document, Id]:
    """このシートの次に、同じ大きさの空のシートを足す。"""
    page = get_page(doc, page_id)
    fresh = replace(page, id=_unique_new_id({p.id for p in doc.pages}), items=(), tab=sheet_tab(page))
    return add_page(doc, fresh, index=_after(doc, page_id)), fresh.id


def duplicate_sheet(doc: Document, page_id: Id) -> tuple[Document, Id]:
    """このシートの写しを、すぐ次に置く。同期がオンのグラフは、写しも同じ中身を使う。"""
    page = get_page(doc, page_id)
    used = {i.id for p in doc.pages for i in p.items}
    groups_used = {i.group for p in doc.pages for i in p.items if i.group is not None}
    ids = {i.id: _unique_new_id(used) for i in page.items}
    groups = {g: _unique_new_id(groups_used) for g in dict.fromkeys(i.group for i in page.items) if g is not None}
    copies = []
    for item in page.items:
        changes: dict[str, object] = {"id": ids[item.id], "group": groups.get(item.group) if item.group is not None else None}
        for end in ("from_id", "to_id"):
            if (target := getattr(item, end, None)) is not None:
                changes[end] = ids[target]
        copies.append(replace(item, **changes))  # type: ignore[arg-type]
    projects, given = give_own_data(doc.projects, copies, {i.project for p in doc.pages for i in p.items if isinstance(i, Graph)})
    fresh = replace(page, id=_unique_new_id({p.id for p in doc.pages}), items=given, tab=sheet_tab(page))
    return replace(add_page(doc, fresh, index=_after(doc, page_id)), projects=projects), fresh.id


def _without(doc: Document, gone: set[Id]) -> Document:
    return Document(tuple(p for p in doc.pages if p.id not in gone), doc.projects)


def remove_sheet(doc: Document, page_id: Id) -> tuple[Document, Id]:
    """シートを消し、次に見せるシートを返す。タブの最後の1枚は消さない。"""
    sheets = sheets_with(doc, page_id)
    if len(sheets) == 1:
        raise ValueError("シートは1枚以上必要なため、最後のシートは消せません。")
    at = [s.id for s in sheets].index(page_id)
    return _without(doc, {page_id}), sheets[at + 1 if at + 1 < len(sheets) else at - 1].id


def remove_tab(doc: Document, page_id: Id) -> tuple[Document, Id]:
    """このシートのあるタブを、シートごと消し、次に見せるシートを返す。最後のタブは消さない。"""
    every, gone = tabs(doc), {s.id for s in sheets_with(doc, page_id)}
    if len(every) == 1:
        raise ValueError("タブは1つ以上必要なため、最後のタブは消せません。")
    at = next(i for i, sheets in enumerate(every) if sheets[0].id in gone)
    return _without(doc, gone), every[at + 1 if at + 1 < len(every) else at - 1][0].id


def move_sheet(doc: Document, page_id: Id, index: int) -> Document:
    """タブの中で、シートを index 番目(0〜)に動かす。"""
    sheets = list(sheets_with(doc, page_id))
    page = next(s for s in sheets if s.id == page_id)
    sheets.remove(page)
    sheets.insert(max(0, min(index, len(sheets))), page)
    start = next(i for i, p in enumerate(doc.pages) if sheet_tab(p) == sheet_tab(page))
    pages = doc.pages[:start] + tuple(sheets) + doc.pages[start + len(sheets):]
    return doc if pages == doc.pages else Document(pages, doc.projects)
