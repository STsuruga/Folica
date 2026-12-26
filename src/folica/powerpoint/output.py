"""画面から呼ぶ入口。「PowerPoint 用にコピー」と「.pptx に書き出す」。

グラフが重いと数秒かかる。画面を止めないように、裏で呼んでよい(Qt は使っていない)。
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from folica.model.document import Document, Graph, Id, Page
from folica.model.sheets import sheet_label
from folica.powerpoint.clip_format import pack
from folica.powerpoint.clipboard import ClipboardError, put_shapes
from folica.powerpoint.fonts import FontBook
from folica.powerpoint.page_shapes import PageShapes, Skipped, build_page, summarize
from folica.powerpoint.parts import Notice
from folica.powerpoint.slide import DeckError, write_deck, write_slides


class PowerPointError(Exception):
    """できなかった理由。文は、そのまま画面に出せる。"""


@dataclass(frozen=True)
class Outcome:
    """count は渡した要素の数。skipped は渡せなかったもの、notices はそのまま直せなかったこと。どちらも画面に出す。"""

    count: int
    skipped: tuple[Skipped, ...]
    notices: tuple[Notice, ...]


def copy_page(
    page: Page,
    graphs: Mapping[Id, bytes],
    ids: Collection[Id] | None = None,
    *,
    as_picture: bool = False,
    previews: Mapping[Id, bytes] | None = None,
    text_sizes: Mapping[Id, tuple[float, float]] | None = None,
) -> Outcome:
    """クリップボードに置く。引数は build_page と同じ。渡せるものが1つも無ければ、クリップボードは変えない。"""
    shapes = build_page(page, graphs, ids, as_picture=as_picture, previews=previews, text_sizes=text_sizes)
    _need_something(shapes)
    try:
        put_shapes(pack(shapes))
    except ClipboardError as e:
        raise PowerPointError(str(e)) from e
    return Outcome(shapes.count, shapes.skipped, shapes.notices)


def save_page(
    page: Page,
    graphs: Mapping[Id, bytes],
    path: Path | str,
    ids: Collection[Id] | None = None,
    *,
    as_picture: bool = False,
    previews: Mapping[Id, bytes] | None = None,
    text_sizes: Mapping[Id, tuple[float, float]] | None = None,
) -> Outcome:
    """1枚の .pptx に書き出す。スライドの大きさは、ページと同じ。"""
    shapes = build_page(page, graphs, ids, as_picture=as_picture, previews=previews, text_sizes=text_sizes)
    _need_something(shapes)
    try:
        notices = write_deck(shapes, path)
    except DeckError as e:
        raise PowerPointError(str(e)) from e
    return Outcome(shapes.count, shapes.skipped, (*notices, *shapes.notices))


def save_pages(
    pages: Sequence[Page],
    graphs: Mapping[Id, bytes],
    path: Path | str,
    *,
    as_picture: bool = False,
    previews: Mapping[Id, bytes] | None = None,
    text_sizes: Mapping[Id, tuple[float, float]] | None = None,
    doc: Document | None = None,
) -> Outcome:
    """複数のシートを、シートの順で 1 つの .pptx に書き出す。どれか 1 枚でも作れなければ 1 つも書かない。"""
    if not pages:
        raise PowerPointError("書き出すシートがありません。")
    book = FontBook.of_this_pc()
    built: list[PageShapes] = []
    skipped_all: list[Skipped] = []
    for page in pages:
        has_page = doc is not None and any(p.id == page.id for p in doc.pages)
        label = sheet_label(doc, page) if doc is not None and has_page else (page.name if len(pages) > 1 else "")
        shapes = build_page(page, graphs, as_picture=as_picture, previews=previews, text_sizes=text_sizes, book=book)
        graph_ids = {item.id for item in page.items if isinstance(item, Graph) and not item.hidden}
        bad_graph = next((s for s in shapes.skipped if s.item_id in graph_ids), None)
        if bad_graph is not None:
            where = f"シート「{label}」の" if label else ""
            raise PowerPointError(f"{where}「{bad_graph.name or 'グラフ'}」を描けなかったので、書き出しませんでした。\n{bad_graph.reason}")
        if any(not item.hidden for item in page.items) and shapes.count == 0 and shapes.skipped:
            bad = shapes.skipped[0]
            where = f"シート「{label}」の" if label else ""
            raise PowerPointError(f"{where}「{bad.name}」: {bad.reason}")
        for s in shapes.skipped:
            skipped_all.append(replace(s, name=f"{label}の{s.name}") if label and len(pages) > 1 else s)
        built.append(shapes)

    total_count = sum(s.count for s in built)
    if total_count == 0:
        raise PowerPointError("渡すものがありません。シートに何か置くか、隠したものを出してから、やり直してください。")
    try:
        deck_notices = write_slides(built, path)
    except DeckError as e:
        raise PowerPointError(str(e)) from e
    merged_notices = summarize([*deck_notices, *(n for s in built for n in s.notices)])
    return Outcome(total_count, tuple(skipped_all), merged_notices)


def _need_something(shapes: PageShapes) -> None:
    if shapes.count:
        return
    if shapes.skipped:
        raise PowerPointError(shapes.skipped[0].reason)
    raise PowerPointError("渡すものがありません。シートに何か置くか、隠したものを出してから、やり直してください。")
