"""GraphRenderCache の 256 MB 上限・LRU 破棄・現在表示中アイテムの保護を検証する。"""

from __future__ import annotations

import hashlib

from PySide6.QtGui import QImage

from folica.model.document import Project
from folica.model.geometry import Rect
from folica.render.base import RenderRequest, RenderResult
from folica.ui.graph_cache import (
    DEFAULT_CACHE_MAX_BYTES,
    CachedGraphRender,
    GraphRenderCache,
    make_cache_key,
)


def _entry(tag: str, size_bytes: int, token: int) -> tuple[tuple, CachedGraphRender]:
    proj = Project(id=f"p_{tag}", file_name=f"{tag}.gra", data=tag.encode("utf-8"))
    req = RenderRequest(item_id=f"g_{tag}", project=proj, width=80.0, height=58.0, font_pt=8.0, font="Arial")
    res = RenderResult(request=req, image=b"x", pdf=None, frames=((10.0, 2.0, 60.0, 45.0),))
    key = make_cache_key(req)
    cached = CachedGraphRender(
        result=res,
        image=QImage(2, 2, QImage.Format.Format_ARGB32),
        token=token,
        frames=(Rect(10.0, 2.0, 60.0, 45.0),),
        size_bytes=size_bytes,
    )
    return key, cached


def test_default_cache_limit_is_256mb() -> None:
    assert DEFAULT_CACHE_MAX_BYTES == 256 * 1024 * 1024
    cache = GraphRenderCache()
    assert cache.max_bytes == 256 * 1024 * 1024


def test_lru_evicts_oldest_and_get_refreshes_recency(qapp) -> None:
    cache = GraphRenderCache(max_bytes=100)
    k1, e1 = _entry("1", 40, 1)
    k2, e2 = _entry("2", 40, 2)
    k3, e3 = _entry("3", 40, 3)

    cache.put(k1, e1)
    cache.put(k2, e2)
    assert cache.total_bytes == 80
    # k1 を参照すると k2 の方が古くなる
    assert cache.get(k1) is e1
    cache.put(k3, e3)

    assert k1 in cache and k3 in cache
    assert k2 not in cache
    assert cache.total_bytes == 80


def test_protected_visible_entries_are_never_evicted_even_above_limit(qapp) -> None:
    cache = GraphRenderCache(max_bytes=100)
    k1, e1 = _entry("vis1", 60, 1)
    k2, e2 = _entry("old", 40, 2)
    k3, e3 = _entry("vis2", 60, 3)

    cache.put(k1, e1, protected_keys={k1})
    cache.put(k2, e2, protected_keys={k1})
    assert cache.total_bytes == 100

    # k1 と k3 の両方が今ページに見えている → 保護されていない k2 だけが捨てられ、k1・k3 は残る
    cache.put(k3, e3, protected_keys={k1, k3})
    assert k1 in cache and k3 in cache
    assert k2 not in cache
    assert cache.total_bytes == 120

    # ページ切替などで k1 が見えなくなると、evict_unused で古い k1 が捨てられて上限以内に戻る
    cache.evict_unused(protected_keys={k3})
    assert k1 not in cache and k3 in cache
    assert cache.total_bytes == 60


def test_cache_key_reads_each_project_only_once(monkeypatch) -> None:
    """1手ごとに全部のグラフの中身を読み直すと、大きなファイルで画面が止まる。"""
    calls: list[int] = []
    real = hashlib.sha256
    monkeypatch.setattr("folica.ui.graph_cache.hashlib.sha256", lambda data: (calls.append(len(data)), real(data))[1])

    def key(project: Project, width: float):
        return make_cache_key(RenderRequest(item_id="g", project=project, width=width, height=50.0, font_pt=8.0, font=None))

    first = Project(id="digest-once", file_name="a.gra", data=b"one")
    changed = Project(id="digest-once", file_name="a.gra", data=b"two")
    keys = {key(first, w) for w in (40.0, 41.0, 42.0)}
    assert len(keys) == 3 and len(calls) == 1
    assert key(changed, 40.0) != key(first, 40.0), "同じ番号でも、中身が変われば別の絵"
