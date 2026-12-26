"""グラフ描画結果を合計 256 MB までの LRU で保持するキャッシュ。"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Collection
from dataclasses import dataclass

from PySide6.QtGui import QImage

from folica.model.geometry import Rect
from folica.model.renders import RenderKey, render_key
from folica.render.base import RenderRequest, RenderResult

DEFAULT_CACHE_MAX_BYTES = 256 * 1024 * 1024  # 256 MB

def make_cache_key(request: RenderRequest) -> RenderKey:
    """頼みの中身(グラフの中身、幅、高さ、文字の大きさ、書体)からキャッシュ鍵を作る。"""
    return render_key(request.project, request.width, request.height, request.font_pt, request.font)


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
        self._entries: OrderedDict[RenderKey, CachedGraphRender] = OrderedDict()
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

    def get(self, key: RenderKey) -> CachedGraphRender | None:
        """鍵があれば最近使った側へ移して返す。無ければ None。"""
        entry = self._entries.get(key)
        if entry is not None:
            self._entries.move_to_end(key)
        return entry

    def put(
        self,
        key: RenderKey,
        entry: CachedGraphRender,
        *,
        protected_keys: Collection[RenderKey] = (),
    ) -> None:
        """描画結果を保存し、上限を超えていれば保護されていない古いものから捨てる。"""
        old = self._entries.pop(key, None)
        if old is not None:
            self._total_bytes -= old.size_bytes
        self._entries[key] = entry
        self._total_bytes += entry.size_bytes
        self.evict_unused(protected_keys)

    def evict_unused(self, protected_keys: Collection[RenderKey] = ()) -> None:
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
