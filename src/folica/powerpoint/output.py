"""画面から呼ぶ入口。「PowerPoint 用にコピー」と「.pptx に書き出す」。

グラフが重いと数秒かかる。画面を止めないように、裏で呼んでよい(Qt は使っていない)。
"""

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from pathlib import Path

from folica.model.document import Id, Page
from folica.powerpoint.clip_format import pack
from folica.powerpoint.clipboard import ClipboardError, put_shapes
from folica.powerpoint.page_shapes import PageShapes, Skipped, build_page
from folica.powerpoint.parts import Notice
from folica.powerpoint.slide import DeckError, write_deck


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


def _need_something(shapes: PageShapes) -> None:
    if shapes.count:
        return
    if shapes.skipped:
        raise PowerPointError(shapes.skipped[0].reason)
    raise PowerPointError("渡すものがありません。ページに何か置くか、隠したものを出してから、やり直してください。")
