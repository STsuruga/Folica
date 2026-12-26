"""人に渡すための、研究データを抜いた写しを作る(PySide6 に依存しない)。"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from pathlib import PurePath
from uuid import uuid4

from folica.model.document import Document, Graph, Id, Item, Page, Picture, Project
from folica.model.image_data import bare_png, make_image_file, shown_image
from folica.model.renders import KeptRender, render_key
from folica.model.sheets import sheet_label


@dataclass(frozen=True)
class Shared:
    """without_picture は、絵が無いので空の枠になる、隠したグラフの名前。only_pixels は、線を残せなかったグラフの名前。"""

    document: Document
    renders: tuple[KeptRender, ...]
    without_picture: tuple[str, ...]
    only_pixels: tuple[str, ...]


class PictureMissing(Exception):
    """見えているグラフの絵が、まだ無い。"""

    def __init__(self, page: str, graph: str) -> None:
        super().__init__(page, graph)
        self.page, self.graph = page, graph


def without_data(
    doc: Document, pictures: Mapping[Id, KeptRender], *, keep_lines: bool, new_id: Callable[[], Id] = lambda: uuid4().hex
) -> Shared:
    """pictures は、今の中身と大きさにぴったり合う、要素ごとの絵。

    画像は、見えている所だけの、画素だけの絵にする。切り抜いた外側や、撮った場所・日時・ファイルの名前を残さない。
    グラフのファイルの中身・名前・指紋を残さない。keep_lines なら PDF も入れる(線の元になった点の座標が残る)。
    """
    projects: dict[Id, Project] = {}  # 元の id から、空の代わりへ
    renders: list[KeptRender] = []
    empty: list[str] = []
    pixels: list[str] = []
    count = photos = 0

    def bare(graph: Graph, page: Page) -> Graph:
        nonlocal count
        count += 1
        source = doc.projects[graph.project]
        if source.id not in projects:
            projects[source.id] = Project(new_id(), "", b"", removed=True)
        project, name = projects[source.id], graph.name
        if source.file_name and PurePath(source.file_name).stem in name:  # 初めの名前は、ファイルの名前から付く
            name = f"グラフ {count}"
        picture = pictures.get(graph.id)
        if picture is None:
            if not graph.hidden:
                raise PictureMissing(sheet_label(doc, page), graph.name)
            empty.append(graph.name)
        else:
            if keep_lines and picture.pdf is None:
                pixels.append(graph.name)
            key = render_key(project, graph.w, graph.h, graph.font_pt, graph.font)
            renders.append(replace(picture, item=graph.id, key=key, pdf=picture.pdf if keep_lines else None))
        return replace(graph, project=project.id, name=name, apart_from=None)

    def flat(picture: Picture) -> Picture:
        nonlocal photos
        photos += 1
        file, _notes = make_image_file("", bare_png(shown_image(picture)))
        name = f"画像 {photos}" if picture.image.file_name and PurePath(picture.image.file_name).stem in picture.name else picture.name
        return replace(picture, name=name, image=file, crop=None, brightness=0.0, contrast=0.0, clear_color=None)

    def items(page: Page) -> tuple[Item, ...]:
        return tuple(
            bare(item, page) if isinstance(item, Graph) else flat(item) if isinstance(item, Picture) else item for item in page.items)

    pages = tuple(replace(page, items=items(page)) for page in doc.pages)
    # どのグラフも使っていないデータは、元の図に残っていても写さない
    return Shared(Document(pages, {p.id: p for p in projects.values()}), tuple(renders), tuple(empty), tuple(pixels))
