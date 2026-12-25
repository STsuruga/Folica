"""グラフ描画結果を合計 256 MB までの LRU で保持するキャッシュ。"""

from __future__ import annotations

import hashlib
from collections import OrderedDict
from collections.abc import Collection
from dataclasses import dataclass
from weakref import WeakKeyDictionary

from PySide6.QtGui import QImage

from folica.model.document import Id, Project
from folica.model.geometry import Rect
from folica.render.base import RenderRequest, RenderResult

DEFAULT_CACHE_MAX_BYTES = 256 * 1024 * 1024  # 256 MB

# 中身の指紋。1つ動かすたびに全部のグラフの中身を読み直すと、大きなファイルで画面が止まる
# グラフが要らなくなれば、覚えた分も自動で消える
_DIGESTS: WeakKeyDictionary[Project, bytes] = WeakKeyDictionary()

RenderCacheKey = tuple[Id, int, bytes, float, float, float | None, str | None]


def _digest(project: Project) -> bytes:
    digest = _DIGESTS.get(project)
    if digest is None:
        digest = _DIGESTS[project] = hashlib.sha256(project.data).digest()
    return digest


def make_cache_key(request: RenderRequest) -> RenderCacheKey:
    """頼みの中身(グラフの中身、幅、高さ、文字の大きさ、書体)からキャッシュ鍵を作る。"""
    font_pt = None if request.font_pt is None else float(request.font_pt)
    project = request.project
    return (project.id, len(project.data), _digest(project), float(request.width), float(request.height), font_pt, request.font)


@dataclass(frozen=True)
class CachedGraphRender:
    """キャッシュに覚える描画結果と表示用 QImage。"""

    result: RenderResult
    image: QImage
    token: int
    frames: tuple[Rect, ...]
    size_bytes: int


class GraphRenderCache:
    """古いものから捨てるグラフ描画キャッシュ。今ページに見えている鍵は捨てない。"""

    def __init__(self, max_bytes: int = DEFAULT_CACHE_MAX_BYTES) -> None:
        if max_bytes < 0:
            raise ValueError("キャッシュ上限は 0 以上のバイト数にしてください。")
        self._max_bytes = int(max_bytes)
        self._entries: OrderedDict[RenderCacheKey, CachedGraphRender] = OrderedDict()
        self._total_bytes = 0

    @property
    def max_bytes(self) -> int:
        return self._max_bytes

    @property
    def total_bytes(self) -> int:
        return self._total_bytes

    def __len__(self) -> int:
        return len(self._entries)

    def __contains__(self, key: object) -> bool:
        return key in self._entries

    def get(self, key: RenderCacheKey) -> CachedGraphRender | None:
        """鍵があれば最近使った側へ移して返す。無ければ None。"""
        entry = self._entries.get(key)
        if entry is not None:
            self._entries.move_to_end(key)
        return entry

    def put(
        self,
        key: RenderCacheKey,
        entry: CachedGraphRender,
        *,
        protected_keys: Collection[RenderCacheKey] = (),
    ) -> None:
        """描画結果を保存し、上限を超えていれば保護されていない古いものから捨てる。"""
        old = self._entries.pop(key, None)
        if old is not None:
            self._total_bytes -= old.size_bytes
        self._entries[key] = entry
        self._total_bytes += entry.size_bytes
        self.evict_unused(protected_keys)

    def evict_unused(self, protected_keys: Collection[RenderCacheKey] = ()) -> None:
        """上限を超えている間、protected_keys に無い最も古い項目から捨てる。"""
        if self._total_bytes <= self._max_bytes:
            return
        protected = set(protected_keys)
        for candidate in list(self._entries.keys()):
            if self._total_bytes <= self._max_bytes:
                break
            if candidate in protected:
                continue
            removed = self._entries.pop(candidate)
            self._total_bytes -= removed.size_bytes

    def clear(self) -> None:
        """キャッシュをすべて空にする。"""
        self._entries.clear()
        self._total_bytes = 0
