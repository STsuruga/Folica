"""画像を置く。切り抜く範囲と、消す色を決める。"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QFileDialog

from folica.model.document import Document, Id, ImageFile, Page, Picture
from folica.model.edit import add_items, get_page, update_items
from folica.model.image_data import SUFFIXES, ImageError, color_at
from folica.model.picture import Crop, crop_of, initial_size, with_crop

from .image_view import ask_color, ask_crop

if TYPE_CHECKING:
    from .main_window import MainWindow

IMAGE_FILTER = "画像 (*.png *.jpg *.jpeg *.tif *.tiff);;すべてのファイル (*.*)"
MAX_IMAGE_BYTES = 500 * 1024 * 1024
_ORIGIN_MM = 10.0
_STEP_MM = 4.0


def is_image(path: Path) -> bool:
    return path.suffix.lower() in SUFFIXES


def add_pictures(
    doc: Document, page_id: Id, files: Sequence[ImageFile], *, center_mm: tuple[float, float] | None, unused_id: Callable[[set[Id]], Id],
) -> tuple[Document, tuple[Id, ...]]:
    """画像を、いちばん手前に少しずつずらして置く。"""
    page = get_page(doc, page_id)
    used = {item.id for p in doc.pages for item in p.items}
    made = []
    for index, file in enumerate(files):
        w, h = initial_size(file, page)
        x, y = (center_mm[0] - w / 2, center_mm[1] - h / 2) if center_mm is not None else (_ORIGIN_MM, _ORIGIN_MM)
        x, y = _inside(x + index * _STEP_MM, w, page.width), _inside(y + index * _STEP_MM, h, page.height)
        made.append(Picture(unused_id(used), Path(file.file_name).stem or "画像", x, y, w, h, file))
    return add_items(doc, page_id, made), tuple(i.id for i in made)


def _inside(start: float, size: float, limit: float) -> float:
    return min(max(0.0, start), max(0.0, limit - size))


class PictureController(QObject):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self._window = window
        self.choose_files: Callable[[], Sequence[Path]] = self._choose_files
        self.ask_crop: Callable[[Picture], Crop | None] = lambda picture: ask_crop(window, picture)
        self.ask_color: Callable[[Picture], str | None] = lambda picture: ask_color(window, picture)
        window.canvas_view.image_pick_requested.connect(self.pick_and_place)

    def _choose_files(self) -> Sequence[Path]:
        chosen, _ = QFileDialog.getOpenFileNames(self._window, "画像を選ぶ", "", IMAGE_FILTER)
        return [Path(p) for p in chosen]

    def pick_and_place(self) -> tuple[Id, ...]:
        self._window.finish_editing()
        paths = self.choose_files()
        return self._window.graph_drop.place_paths(paths, center_mm=None) if paths else ()

    def _selected(self) -> list[Picture]:
        ids = self._window.canvas_view.selected_ids
        return [i for i in self._window.current_page.items if i.id in ids and isinstance(i, Picture)]

    def _change(self, changes: dict[Id, dict[str, object]]) -> bool:
        window = self._window
        return window.apply_document(update_items(window.document, window.current_page_id, changes), fit=False)

    def crop(self) -> bool:
        self._window.finish_editing()
        found = self._selected()
        if len(found) != 1 or found[0].locked:
            return False
        picture = found[0]
        try:
            crop = self.ask_crop(picture)
        except ImageError as exc:
            self._window._show_error("切り抜けませんでした", str(exc))
            return False
        if crop is None or crop == crop_of(picture):
            return False
        cut = with_crop(picture, crop)
        return self._change({picture.id: {"x": cut.x, "y": cut.y, "w": cut.w, "h": cut.h, "crop": cut.crop}})

    def set_clear(self, on: bool) -> bool:
        """最初は、残した所の左上のすみの色を消す。背景であることが多い。"""
        self._window.finish_editing()
        try:
            return self._change({
                p.id: {"clear_color": (p.clear_color or color_at(p.image, *crop_of(p)[:2])) if on else None} for p in self._selected()
            })
        except ImageError as exc:
            self._window._show_error("背景を消せませんでした", str(exc))
            return False

    def pick_clear_color(self) -> bool:
        self._window.finish_editing()
        found = self._selected()
        if len(found) != 1:
            return False
        try:
            color = self.ask_color(found[0])
        except ImageError as exc:
            self._window._show_error("色を選べませんでした", str(exc))
            return False
        return color is not None and self._change({found[0].id: {"clear_color": color}})


def preview_of(page: Page, changes: dict[Id, dict[str, object]]) -> Page:
    """つまみを動かしている間だけ見せる、仮のページ。"""
    return replace(page, items=tuple(replace(i, **changes[i.id]) if i.id in changes else i for i in page.items))
