"""部品を作る・置く・ファイルに入れる(PySide6 に依存しない)。

部品集は、1ページを1つの部品にした図のファイル。読み書きの確かめは、図と同じものを通る。プログラムは入らない。
"""

from __future__ import annotations

import math
from collections.abc import Collection, Mapping
from dataclasses import dataclass, replace
from pathlib import Path

from folica.model.clip import ItemClip, copy_items, paste_items
from folica.model.document import MAX_PAGE_SIZE_MM, Document, Graph, Id, Item, Page, Text, new_id
from folica.model.geometry import estimate_text_size, selection_bounds
from folica.model.scale import scaled
from folica.model.share import without_data
from folica.model.storage import StorageError, load_document, save_document

SUFFIX = ".folicaparts"
OWN_SET = "自分の部品"
SLIDE_SCALE = 2.0  # スライドは文字も線も、論文の図の約2倍の太さで使う
_FILL = 0.9  # ページより大きい部品は、ページのこの割合まで縮める
_MARGIN_MM = 0.5

Sizes = Mapping[Id, tuple[float, float]]


class PartError(Exception):
    """部品にできない・部品集を使えない理由。"""


@dataclass(frozen=True)
class PartSet:
    name: str
    parts: tuple[Page, ...]
    path: Path | None = None  # 最初から入っているものは None

    @property
    def is_own(self) -> bool:
        return self.path is not None and self.name == OWN_SET


def make_part(doc: Document, page_id: Id, item_ids: Collection[Id], name: str, text_sizes: Sizes | None = None) -> Page:
    """選んだものを、左上に寄せた1つのまとまりにする。"""
    clip = copy_items(doc, page_id, item_ids)
    if clip is None:
        raise PartError("部品にするものを選んでください。")
    if any(isinstance(i, Graph) for i in clip.items):
        raise PartError("グラフは部品にできません。グラフを外して、選び直してください。")
    if not name.strip():
        raise PartError("部品の名前を入れてください。")
    by_id = {i.id: i for i in clip.items}
    area = selection_bounds(clip.items, items_by_id=by_id, text_sizes=text_sizes)
    wide, high = area.w + _MARGIN_MM * 2, area.h + _MARGIN_MM * 2
    if max(wide, high) > MAX_PAGE_SIZE_MM:
        raise PartError("大きすぎるので、部品にできません。小さくしてから登録してください。")
    group = new_id() if len(clip.items) > 1 else None
    start, to = (area.x, area.y), (_MARGIN_MM, _MARGIN_MM)
    items = []
    for item in clip.items:
        moved: Item = replace(scaled(item, 1.0, start, to, text_size=(text_sizes or {}).get(item.id)), id=new_id(), group=group)
        if isinstance(moved, Text):
            moved = replace(moved, number=False)  # 番号のままだと、付け直したときに部品から消える
        items.append(moved)
    ids = {old.id: new.id for old, new in zip(clip.items, items, strict=True)}
    return Page(new_id(), name.strip(), wide, high, "paper", tuple(_rejoin(i, ids) for i in items))


def _rejoin(item: Item, ids: Mapping[Id, Id]) -> Item:
    if hasattr(item, "from_id"):
        return replace(item, from_id=ids.get(item.from_id), to_id=ids.get(item.to_id))  # type: ignore[call-arg]
    return item


def place_part(
    doc: Document, page_id: Id, part: Page, center: tuple[float, float], *, scale: float = 1.0
) -> tuple[Document, tuple[Id, ...]]:
    """真ん中が center に来るように置く。ページからはみ出さないように寄せ、大きすぎるときは縮める。"""
    page = next(p for p in doc.pages if p.id == page_id)
    factor = min(scale, page.width * _FILL / part.width, page.height * _FILL / part.height)
    wide, high = part.width * factor, part.height * factor
    x = min(max(0.0, center[0] - wide / 2), page.width - wide)
    y = min(max(0.0, center[1] - high / 2), page.height - high)
    items = tuple(scaled(i, factor, (0.0, 0.0), (x, y), looks=True) for i in part.items)
    return paste_items(doc, page_id, ItemClip(items, tuple(i.id for i in items), ()))


def area_of(part: Page) -> tuple[float, float]:
    """見本の絵を描く範囲。中身が枠より大きいファイルでも、全部が入るようにする。"""
    by_id = {i.id: i for i in part.items}
    sizes = {i.id: estimate_text_size(i.text) for i in part.items if isinstance(i, Text)}
    area = selection_bounds(part.items, items_by_id=by_id, text_sizes=sizes)
    return max(part.width, area.right), max(part.height, area.bottom)


def read_set(path: Path) -> PartSet:
    """部品集として使えるか確かめて読む。"""
    try:
        doc = load_document(path)
    except StorageError as exc:
        raise PartError(str(exc)) from exc
    if doc.projects or any(isinstance(i, Graph) for p in doc.pages for i in p.items):
        raise PartError("グラフの入ったファイルなので、部品集として読めません。部品集のファイルを選んでください。")
    parts = tuple(p for p in doc.pages if p.items)
    if not parts:
        raise PartError("部品が1つも入っていません。部品集のファイルを選んでください。")
    return PartSet(path.stem, parts, path)


def _write(parts: tuple[Page, ...], path: Path) -> None:
    try:
        save_document(Document(pages=parts), path)
    except StorageError as exc:
        raise PartError(str(exc)) from exc


def export_set(parts: tuple[Page, ...], path: Path) -> None:
    """人に渡すファイル。画像は見えている所だけにし、元のファイルの名前を残さない。"""
    if not parts:
        raise PartError("書き出す部品がありません。")
    _write(without_data(Document(pages=parts), {}, keep_lines=False).document.pages, path)


class PartFolder:
    """この PC に置く部品集。1ファイルが1つの部品集。"""

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    @property
    def own_path(self) -> Path:
        return self._folder / f"{OWN_SET}{SUFFIX}"

    def load(self) -> tuple[list[PartSet], list[tuple[str, str]]]:
        """読めた部品集と、読めなかったものの(名前, 理由)。読めないファイルも消さない。"""
        found: list[PartSet] = []
        failed: list[tuple[str, str]] = []
        paths = self._folder.glob(f"*{SUFFIX}") if self._folder.is_dir() else ()
        for path in sorted(paths, key=lambda p: (p != self.own_path, p.stem)):
            try:
                found.append(read_set(path))
            except PartError as exc:
                failed.append((path.stem, str(exc)))
        return found, failed

    def _own_parts(self) -> tuple[Page, ...]:
        """書く直前に読み直す。別の窓で足した部品を消さないため。読めないときは、上書きしない。"""
        return read_set(self.own_path).parts if self.own_path.exists() else ()

    def add(self, part: Page) -> None:
        self._make_folder()
        _write((*self._own_parts(), part), self.own_path)

    def rename(self, part_id: Id, name: str) -> None:
        if not name.strip():
            raise PartError("部品の名前を入れてください。")
        _write(tuple(replace(p, name=name.strip()) if p.id == part_id else p for p in self._own_parts()), self.own_path)

    def remove(self, part_id: Id) -> None:
        left = tuple(p for p in self._own_parts() if p.id != part_id)
        if left:
            _write(left, self.own_path)
        else:
            self._unlink(self.own_path)

    def bring_in(self, source: Path) -> PartSet:
        """もらった部品集を写す。同じ名前があるときは、番号を足す。"""
        parts = read_set(source).parts
        self._make_folder()
        name, count = source.stem, 2
        while name == OWN_SET or (self._folder / f"{name}{SUFFIX}").exists():
            name, count = f"{source.stem} ({count})", count + 1
        target = self._folder / f"{name}{SUFFIX}"
        _write(parts, target)
        return PartSet(name, parts, target)

    def remove_set(self, path: Path) -> None:
        self._unlink(path)

    def _make_folder(self) -> None:
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise PartError("部品をしまうフォルダを作れませんでした。空き容量を確かめてください。") from exc

    @staticmethod
    def _unlink(path: Path) -> None:
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            raise PartError("消せませんでした。ほかの Folica で使っていないか確かめてください。") from exc


def step_offset(count: int, step_mm: float = 4.0) -> float:
    """続けて置いたとき、重なって見えなくならないようにずらす量。"""
    return math.fmod(count, 8) * step_mm
