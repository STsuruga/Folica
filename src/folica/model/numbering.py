"""ページ内のグラフと画像へ (a)(b)... の番号を自動で付ける計算ロジック(PySide6 に依存しない)。"""

from __future__ import annotations

from dataclasses import replace

from folica.model.document import Document, Graph, Id, Item, Page, Picture, RichText, Run, Text, new_id
from folica.model.layers import cleanup_singleton_groups_page

ROW_TOLERANCE_MM = 10.0
NUMBER_OFFSET_X_MM = 1.0
NUMBER_OFFSET_Y_MM = -4.5
PAPER_NUMBER_PT = 10.0
SLIDE_NUMBER_PT = 20.0
NUMBER_FONT = "Arial"
NUMBER_COLOR = "#111111"
NUMBER_NAME = "番号"
_ROW_EPS = 1e-9


def number_label(index: int) -> str:
    """0 始まりの番号を (a)..(z), (aa)..(az), (ba)... の文字列へ変換する。"""
    if isinstance(index, bool) or not isinstance(index, int) or index < 0:
        raise ValueError("番号は 0 以上の整数にしてください。")
    chars: list[str] = []
    n = index
    while True:
        n, rem = divmod(n, 26)
        chars.append(chr(ord("a") + rem))
        if n == 0:
            break
        n -= 1
    return f"({''.join(reversed(chars))})"


def order_graphs_for_numbering(page: Page, *, row_tolerance_mm: float = ROW_TOLERANCE_MM) -> tuple[Graph | Picture, ...]:
    """隠していないグラフと画像を上から行ごとにまとめ、行の中は左から順に並べる。

    各行では「その行の最初のグラフ」の y 座標と比べるため、少しずつ下にずれたグラフが
    連鎖して同じ行に入ることはなく、入力の並び順が変わっても結果は常に一致する。
    """
    visible = [item for item in page.items if isinstance(item, (Graph, Picture)) and not item.hidden]
    if not visible:
        return ()

    by_top = sorted(visible, key=lambda g: (g.y, g.x, g.id))
    rows: list[list[Graph | Picture]] = []
    row_anchor_y = by_top[0].y
    current_row: list[Graph | Picture] = [by_top[0]]

    for graph in by_top[1:]:
        if graph.y - row_anchor_y <= row_tolerance_mm + _ROW_EPS:
            current_row.append(graph)
        else:
            rows.append(current_row)
            row_anchor_y = graph.y
            current_row = [graph]
    rows.append(current_row)

    ordered: list[Graph | Picture] = []
    for row in rows:
        ordered.extend(sorted(row, key=lambda g: (g.x, g.y, g.id)))
    return tuple(ordered)


def _unused_item_id(used: set[Id]) -> Id:
    candidate = new_id()
    while candidate in used:
        candidate = new_id()
    used.add(candidate)
    return candidate


def _same_items_ignoring_number_ids(old_items: tuple[Item, ...], new_items: tuple[Item, ...]) -> bool:
    if len(old_items) != len(new_items):
        return False
    for old_item, new_item in zip(old_items, new_items, strict=True):
        if isinstance(old_item, Text) and old_item.number and isinstance(new_item, Text) and new_item.number:
            if replace(new_item, id=old_item.id) != old_item:
                return False
        elif old_item != new_item:
            return False
    return True


def number_page_graphs(doc: Document, page_id: Id) -> Document | None:
    """指定ページの表示中グラフと画像へ番号を付け直した新しい Document を返す。

    - 表示中のグラフも画像も無ければ None を返す(既存番号も消さない)。
    - このページの number=True の文字を(隠したもの・鍵の掛かったものも含め)全部消してから、
      新しい番号を最前面にまとまりなしで置く。
    - 付けた結果が今と(番号の id 以外)まったく同じなら元の doc をそのまま返す。
    """
    page_idx = next((idx for idx, p in enumerate(doc.pages) if p.id == page_id), None)
    if page_idx is None:
        raise KeyError(f"シート ID「{page_id}」が見つかりません。")
    page = doc.pages[page_idx]
    graphs = order_graphs_for_numbering(page)
    if not graphs:
        return None

    kept_items = tuple(item for item in page.items if not (isinstance(item, Text) and item.number))
    cleaned_page = cleanup_singleton_groups_page(replace(page, items=kept_items))
    used_ids = {item.id for p in doc.pages for item in p.items}
    size_pt = SLIDE_NUMBER_PT if page.kind == "slide" else PAPER_NUMBER_PT

    new_numbers: list[Text] = []
    for index, graph in enumerate(graphs):
        label = number_label(index)
        rich = RichText(
            paragraphs=((Run(text=label, bold=True),),),
            font=NUMBER_FONT,
            size_pt=size_pt,
            color=NUMBER_COLOR,
            align="left",
        )
        new_numbers.append(
            Text(
                id=_unused_item_id(used_ids),
                name=NUMBER_NAME,
                x=graph.x + NUMBER_OFFSET_X_MM,
                y=max(0.0, graph.y + NUMBER_OFFSET_Y_MM),
                text=rich,
                number=True,
                group=None,
                locked=False,
                hidden=False,
            )
        )

    final_items = cleaned_page.items + tuple(new_numbers)
    if _same_items_ignoring_number_ids(page.items, final_items):
        return doc

    new_page = replace(page, items=final_items)
    return Document(
        pages=doc.pages[:page_idx] + (new_page,) + doc.pages[page_idx + 1 :],
        projects=doc.projects,
    )
