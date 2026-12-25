"""吸い付き(スナップ)計算ロジック(PySide6 に依存しない)。"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Literal

from folica.model.document import Box, Graph, Id, Page
from folica.model.geometry import (
    MIN_ITEM_SIZE_MM,
    HandleName,
    Rect,
    graph_frame,
    item_bounds,
    resize_rect,
    selection_bounds,
)

SNAP_THRESHOLD_PX = 6.0


@dataclass(frozen=True)
class SnapGuide:
    """吸い付き時に表示する補助線(mm)。"""

    axis: Literal["x", "y"]
    value: float


@dataclass(frozen=True)
class SnapTargets:
    """吸い付き候補となる X・Y 座標(mm)。"""

    xs: tuple[float, ...]
    ys: tuple[float, ...]


@dataclass(frozen=True)
class SnapResult:
    """移動時の吸い付き結果(補正後移動量と補助線)。"""

    dx: float
    dy: float
    guides: tuple[SnapGuide, ...]


def snap_threshold_mm(px_per_mm: float, threshold_px: float = SNAP_THRESHOLD_PX) -> float:
    """画面の倍率(1 mm あたりの px 数)から吸い付き距離(mm)を計算する。"""
    if isinstance(px_per_mm, bool) or not isinstance(px_per_mm, (int, float)) or not math.isfinite(px_per_mm) or px_per_mm <= 0:
        raise ValueError("表示倍率(px/mm)は 0 より大きい有限の数値にしてください。")
    if isinstance(threshold_px, bool) or not isinstance(threshold_px, (int, float)) or not math.isfinite(threshold_px) or threshold_px < 0:
        raise ValueError("吸い付き距離(px)は 0 以上の有限の数値にしてください。")
    return threshold_px / px_per_mm


def collect_snap_targets(
    page: Page,
    exclude_ids: Iterable[Id] = (),
    *,
    graph_frames: Mapping[Id, tuple[Rect, ...]] | None = None,
    text_sizes: Mapping[Id, tuple[float, float]] | None = None,
) -> SnapTargets:
    """ページの端・中心と、除外されない非表示でない要素(グラフは軸枠も)の候補座標を集める。"""
    excluded = set(exclude_ids)
    xs: list[float] = [0.0, page.width / 2.0, page.width]
    ys: list[float] = [0.0, page.height / 2.0, page.height]
    items_by_id = {item.id: item for item in page.items}
    for item in page.items:
        if item.hidden or item.id in excluded:
            continue
        bounds = item_bounds(item, items_by_id=items_by_id, text_sizes=text_sizes)
        xs.extend((bounds.left, bounds.cx, bounds.right))
        ys.extend((bounds.top, bounds.cy, bounds.bottom))
        if isinstance(item, Graph):
            rendered = graph_frames.get(item.id) if graph_frames is not None else None
            frame = graph_frame(item, rendered)
            xs.extend((frame.left, frame.cx, frame.right))
            ys.extend((frame.top, frame.cy, frame.bottom))
    return SnapTargets(xs=tuple(dict.fromkeys(xs)), ys=tuple(dict.fromkeys(ys)))


def snap_axis(
    values: Iterable[float],
    targets: Iterable[float],
    threshold_mm: float,
) -> tuple[float, float] | None:
    """values と targets のうち距離が threshold_mm 以下で最小の (補正量, 目標値) を返す。"""
    if not math.isfinite(threshold_mm) or threshold_mm < 0:
        return None
    target_tuple = tuple(targets)
    best: tuple[float, float] | None = None
    best_dist = math.inf
    for value in values:
        for target in target_tuple:
            diff = target - value
            dist = abs(diff)
            if dist <= threshold_mm and dist < best_dist:
                best_dist = dist
                best = (diff, target)
    return best


def compute_move_snap(
    page: Page,
    moving_ids: Iterable[Id],
    raw_dx: float,
    raw_dy: float,
    threshold_mm: float,
    *,
    graph_frames: Mapping[Id, tuple[Rect, ...]] | None = None,
    text_sizes: Mapping[Id, tuple[float, float]] | None = None,
) -> SnapResult:
    """移動対象の外接矩形(およびグラフの軸枠)を候補に吸い付き補正する。"""
    moving_set = set(moving_ids)
    items_by_id = {item.id: item for item in page.items}
    moving_items = [item for item in page.items if item.id in moving_set]
    if not moving_items:
        return SnapResult(dx=raw_dx, dy=raw_dy, guides=())

    union = selection_bounds(moving_items, items_by_id=items_by_id, text_sizes=text_sizes).translated(raw_dx, raw_dy)
    move_xs = [union.left, union.cx, union.right]
    move_ys = [union.top, union.cy, union.bottom]
    for item in moving_items:
        if isinstance(item, Graph):
            rendered = graph_frames.get(item.id) if graph_frames is not None else None
            frame = graph_frame(item, rendered).translated(raw_dx, raw_dy)
            move_xs.extend((frame.left, frame.cx, frame.right))
            move_ys.extend((frame.top, frame.cy, frame.bottom))

    targets = collect_snap_targets(page, exclude_ids=moving_set, graph_frames=graph_frames, text_sizes=text_sizes)
    guides: list[SnapGuide] = []
    sx = 0.0
    sy = 0.0
    x_hit = snap_axis(move_xs, targets.xs, threshold_mm)
    if x_hit is not None:
        sx, gx = x_hit
        guides.append(SnapGuide(axis="x", value=gx))
    y_hit = snap_axis(move_ys, targets.ys, threshold_mm)
    if y_hit is not None:
        sy, gy = y_hit
        guides.append(SnapGuide(axis="y", value=gy))
    return SnapResult(dx=raw_dx + sx, dy=raw_dy + sy, guides=tuple(guides))


def compute_resize_snap(
    page: Page,
    item: Graph | Box,
    handle: HandleName,
    target_x: float,
    target_y: float,
    threshold_mm: float,
    *,
    keep_ratio: bool = False,
    min_size: float = MIN_ITEM_SIZE_MM,
    graph_frames: Mapping[Id, tuple[Rect, ...]] | None = None,
    text_sizes: Mapping[Id, tuple[float, float]] | None = None,
) -> tuple[Rect, tuple[SnapGuide, ...]]:
    """大きさ変更時のハンドル座標を候補(グラフは軸枠の差も含む)に吸着させて新矩形を返す。"""
    orig = item_bounds(item)
    frame: Rect | None = None
    if isinstance(item, Graph):
        rendered = graph_frames.get(item.id) if graph_frames is not None else None
        frame = graph_frame(item, rendered)
    targets = collect_snap_targets(page, exclude_ids=(item.id,), graph_frames=graph_frames, text_sizes=text_sizes)

    snapped_x = target_x
    snapped_y = target_y
    guides: list[SnapGuide] = []

    if "e" in handle or "w" in handle:
        cand_xs = [target_x]
        if frame is not None:
            offset = (frame.right - orig.right) if "e" in handle else (frame.left - orig.left)
            cand_xs.append(target_x + offset)
        x_hit = snap_axis(cand_xs, targets.xs, threshold_mm)
        if x_hit is not None:
            dx, gx = x_hit
            snapped_x = target_x + dx
            guides.append(SnapGuide(axis="x", value=gx))

    if "s" in handle or "n" in handle:
        cand_ys = [target_y]
        if frame is not None:
            offset = (frame.bottom - orig.bottom) if "s" in handle else (frame.top - orig.top)
            cand_ys.append(target_y + offset)
        y_hit = snap_axis(cand_ys, targets.ys, threshold_mm)
        if y_hit is not None:
            dy, gy = y_hit
            snapped_y = target_y + dy
            guides.append(SnapGuide(axis="y", value=gy))

    new_rect = resize_rect(orig, handle, snapped_x, snapped_y, keep_ratio=keep_ratio, min_size=min_size)
    return new_rect, tuple(guides)
