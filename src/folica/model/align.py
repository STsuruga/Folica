"""吸い付き(スナップ)計算ロジック(PySide6 に依存しない)。"""

from __future__ import annotations

import math
from collections.abc import Container, Iterable, Mapping
from dataclasses import dataclass
from typing import Literal

from folica.model.document import NO_MARGINS, Arrow, Box, Graph, Id, Item, Page
from folica.model.geometry import (
    MIN_ITEM_SIZE_MM,
    HandleName,
    Rect,
    constrain_angle_45,
    drag_box_rect,
    graph_frame,
    item_bounds,
    page_area,
    resize_rect,
    union_rects,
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


def _resolve_graph_frame(graph: Graph, graph_frames: Mapping[Id, tuple[Rect, ...]] | None) -> Rect | None:
    if not graph_frames:
        return None
    rendered = graph_frames.get(graph.id)
    if not rendered:
        return None
    return graph_frame(graph, rendered)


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
    if page.margins != NO_MARGINS:
        area = page_area(page)
        xs.extend((area.left, area.cx, area.right))
        ys.extend((area.top, area.cy, area.bottom))
    items_by_id = {item.id: item for item in page.items}
    for item in page.items:
        if item.hidden or item.id in excluded:
            continue
        # 動かすものにつながった矢印は一緒に動くので、元の位置を候補にしない。
        if isinstance(item, Arrow) and (item.from_id in excluded or item.to_id in excluded):
            continue
        bounds = item_bounds(item, items_by_id=items_by_id, text_sizes=text_sizes)
        xs.extend((bounds.left, bounds.cx, bounds.right))
        ys.extend((bounds.top, bounds.cy, bounds.bottom))
        if isinstance(item, Graph):
            frame = _resolve_graph_frame(item, graph_frames)
            if frame is not None:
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


def _moving_rect(
    item: Item,
    moving_ids: Container[Id],
    items_by_id: Mapping[Id, Item],
    text_sizes: Mapping[Id, tuple[float, float]] | None,
) -> Rect | None:
    """引いた分だけ本当に動く範囲。動かない相手につながった矢印は、つながっていない端だけ。"""
    if isinstance(item, Arrow):
        start_moves = item.from_id is None or item.from_id in moving_ids
        end_moves = item.to_id is None or item.to_id in moving_ids
        if not (start_moves and end_moves):
            if item.from_id is None:
                return Rect(item.x1, item.y1, 0.0, 0.0)
            if item.to_id is None:
                return Rect(item.x2, item.y2, 0.0, 0.0)
            return None
    return item_bounds(item, items_by_id=items_by_id, text_sizes=text_sizes)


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
    # まとまりと一緒に動く隠した要素は、外側の枠・吸い付き計算には入れない。
    moving_items = [item for item in page.items if item.id in moving_set and not item.hidden]
    if not moving_items:
        return SnapResult(dx=raw_dx, dy=raw_dy, guides=())

    rects = [
        rect
        for item in moving_items
        if (rect := _moving_rect(item, moving_set, items_by_id, text_sizes)) is not None
    ]
    if not rects:
        return SnapResult(dx=0.0, dy=0.0, guides=())
    union = union_rects(rects).translated(raw_dx, raw_dy)
    move_xs = [union.left, union.cx, union.right]
    move_ys = [union.top, union.cy, union.bottom]
    for item in moving_items:
        if isinstance(item, Graph):
            frame = _resolve_graph_frame(item, graph_frames)
            if frame is not None:
                moved_frame = frame.translated(raw_dx, raw_dy)
                move_xs.extend((moved_frame.left, moved_frame.cx, moved_frame.right))
                move_ys.extend((moved_frame.top, moved_frame.cy, moved_frame.bottom))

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


def _compute_resize_with_offsets(
    orig: Rect,
    handle: HandleName,
    target_x: float,
    target_y: float,
    targets: SnapTargets,
    threshold_mm: float,
    *,
    keep_ratio: bool,
    min_size: float,
    offsets_x: list[float],
    offsets_y: list[float],
) -> tuple[Rect, tuple[float, float] | None, tuple[float, float] | None]:
    edge_x = "right" if "e" in handle else "left" if "w" in handle else None
    edge_y = "bottom" if "s" in handle else "top" if "n" in handle else None
    base_x, base_y = target_x, target_y
    if keep_ratio:
        raw = resize_rect(orig, handle, target_x, target_y, keep_ratio=True, min_size=min_size)
        base_x = getattr(raw, edge_x) if edge_x else target_x
        base_y = getattr(raw, edge_y) if edge_y else target_y
    x_hit = snap_axis([base_x + o for o in offsets_x], targets.xs, threshold_mm) if edge_x else None
    y_hit = snap_axis([base_y + o for o in offsets_y], targets.ys, threshold_mm) if edge_y else None

    if keep_ratio and x_hit is not None and y_hit is not None:
        # 比を保つと両方の辺を同時には合わせられないので、近い方だけに合わせる。
        if abs(x_hit[0]) <= abs(y_hit[0]):
            y_hit = None
        else:
            x_hit = None
    snapped_x = base_x + (x_hit[0] if x_hit is not None else 0.0)
    snapped_y = base_y + (y_hit[0] if y_hit is not None else 0.0)
    if keep_ratio and edge_x and edge_y:
        ratio = orig.w / orig.h
        anchor_x = orig.left if edge_x == "right" else orig.right
        anchor_y = orig.top if edge_y == "bottom" else orig.bottom
        if x_hit is not None:
            snapped_y = anchor_y + math.copysign(abs(snapped_x - anchor_x) / ratio, base_y - anchor_y)
        elif y_hit is not None:
            snapped_x = anchor_x + math.copysign(abs(snapped_y - anchor_y) * ratio, base_x - anchor_x)
    new_rect = resize_rect(orig, handle, snapped_x, snapped_y, keep_ratio=keep_ratio, min_size=min_size)
    return new_rect, x_hit, y_hit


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
    frame = _resolve_graph_frame(item, graph_frames) if isinstance(item, Graph) else None
    targets = collect_snap_targets(page, exclude_ids=(item.id,), graph_frames=graph_frames, text_sizes=text_sizes)

    # 外側の辺と、グラフなら軸の枠の辺。pt が変わらない限り、両者の差は大きさを変えても一定。
    edge_x = "right" if "e" in handle else "left" if "w" in handle else None
    edge_y = "bottom" if "s" in handle else "top" if "n" in handle else None
    frame_ox = (getattr(frame, edge_x) - getattr(orig, edge_x)) if frame is not None and edge_x else None
    frame_oy = (getattr(frame, edge_y) - getattr(orig, edge_y)) if frame is not None and edge_y else None
    margin_sum_x = ((frame.left - orig.left) + (orig.right - frame.right)) if frame is not None else 0.0
    margin_sum_y = ((frame.top - orig.top) + (orig.bottom - frame.bottom)) if frame is not None else 0.0

    offsets_x = [0.0] + ([frame_ox] if frame_ox is not None else [])
    offsets_y = [0.0] + ([frame_oy] if frame_oy is not None else [])
    new_rect, x_hit, y_hit = _compute_resize_with_offsets(
        orig, handle, target_x, target_y, targets, threshold_mm,
        keep_ratio=keep_ratio, min_size=min_size, offsets_x=offsets_x, offsets_y=offsets_y,
    )

    # 余白より小さく縮んで枠が消えたときは、存在しない枠の辺には吸い付かない。
    collapsed_x = frame_ox is not None and new_rect.w <= margin_sum_x + 1e-9
    collapsed_y = frame_oy is not None and new_rect.h <= margin_sum_y + 1e-9
    if collapsed_x or collapsed_y:
        if collapsed_x:
            offsets_x = [0.0]
        if collapsed_y:
            offsets_y = [0.0]
        new_rect, x_hit, y_hit = _compute_resize_with_offsets(
            orig, handle, target_x, target_y, targets, threshold_mm,
            keep_ratio=keep_ratio, min_size=min_size, offsets_x=offsets_x, offsets_y=offsets_y,
        )

    # 最小の大きさで止まったときなど、実際には合っていない線は出さない。
    guides: list[SnapGuide] = []
    if edge_x and x_hit is not None and any(abs(getattr(new_rect, edge_x) + o - x_hit[1]) < 1e-6 for o in offsets_x):
        guides.append(SnapGuide(axis="x", value=x_hit[1]))
    if edge_y and y_hit is not None and any(abs(getattr(new_rect, edge_y) + o - y_hit[1]) < 1e-6 for o in offsets_y):
        guides.append(SnapGuide(axis="y", value=y_hit[1]))
    return new_rect, tuple(guides)


def compute_point_snap(
    page: Page,
    point_mm: tuple[float, float],
    threshold_mm: float,
    *,
    exclude_ids: Iterable[Id] = (),
    graph_frames: Mapping[Id, tuple[Rect, ...]] | None = None,
    text_sizes: Mapping[Id, tuple[float, float]] | None = None,
) -> tuple[tuple[float, float], tuple[SnapGuide, ...]]:
    """1 点の座標を吸い付き候補へ吸着させた位置と補助線を返す。"""
    targets = collect_snap_targets(page, exclude_ids=exclude_ids, graph_frames=graph_frames, text_sizes=text_sizes)
    px, py = point_mm
    guides: list[SnapGuide] = []
    x_hit = snap_axis((px,), targets.xs, threshold_mm)
    if x_hit is not None:
        px += x_hit[0]
        guides.append(SnapGuide(axis="x", value=x_hit[1]))
    y_hit = snap_axis((py,), targets.ys, threshold_mm)
    if y_hit is not None:
        py += y_hit[0]
        guides.append(SnapGuide(axis="y", value=y_hit[1]))
    return (px, py), tuple(guides)


def compute_box_draw_snap(
    page: Page,
    start_mm: tuple[float, float],
    end_mm: tuple[float, float],
    threshold_mm: float,
    *,
    square: bool = False,
    min_size: float = MIN_ITEM_SIZE_MM,
    graph_frames: Mapping[Id, tuple[Rect, ...]] | None = None,
    text_sizes: Mapping[Id, tuple[float, float]] | None = None,
) -> tuple[Rect, tuple[SnapGuide, ...]]:
    """四角・丸を引いて描くときの終点吸い付き(正方形・最小サイズ込み)を計算する。"""
    targets = collect_snap_targets(page, graph_frames=graph_frames, text_sizes=text_sizes)
    sx = 1.0 if end_mm[0] >= start_mm[0] else -1.0
    sy = 1.0 if end_mm[1] >= start_mm[1] else -1.0

    if not square:
        x_hit = snap_axis((end_mm[0],), targets.xs, threshold_mm)
        y_hit = snap_axis((end_mm[1],), targets.ys, threshold_mm)
        snapped = (
            end_mm[0] + (x_hit[0] if x_hit is not None else 0.0),
            end_mm[1] + (y_hit[0] if y_hit is not None else 0.0),
        )
        rect = drag_box_rect(start_mm, snapped, square=False, min_size=min_size)
        move_x = rect.right if snapped[0] >= start_mm[0] else rect.left
        move_y = rect.bottom if snapped[1] >= start_mm[1] else rect.top
        guides: list[SnapGuide] = []
        if x_hit is not None and abs(move_x - x_hit[1]) < 1e-6:
            guides.append(SnapGuide(axis="x", value=x_hit[1]))
        if y_hit is not None and abs(move_y - y_hit[1]) < 1e-6:
            guides.append(SnapGuide(axis="y", value=y_hit[1]))
        return rect, tuple(guides)

    raw_side = max(abs(end_mm[0] - start_mm[0]), abs(end_mm[1] - start_mm[1]))
    base_x, base_y = start_mm[0] + sx * raw_side, start_mm[1] + sy * raw_side
    x_hit = snap_axis((base_x,), targets.xs, threshold_mm)
    y_hit = snap_axis((base_y,), targets.ys, threshold_mm)
    if x_hit is not None and y_hit is not None:
        if abs(x_hit[0]) <= abs(y_hit[0]):
            y_hit = None
        else:
            x_hit = None
    if x_hit is not None:
        side = max(min_size, sx * ((base_x + x_hit[0]) - start_mm[0]))
    elif y_hit is not None:
        side = max(min_size, sy * ((base_y + y_hit[0]) - start_mm[1]))
    else:
        side = max(min_size, raw_side)
    rect = Rect(start_mm[0] if sx > 0 else start_mm[0] - side, start_mm[1] if sy > 0 else start_mm[1] - side, side, side)
    move_x = rect.right if sx > 0 else rect.left
    move_y = rect.bottom if sy > 0 else rect.top
    guides = []
    if x_hit is not None and abs(move_x - x_hit[1]) < 1e-6:
        guides.append(SnapGuide(axis="x", value=x_hit[1]))
    if y_hit is not None and abs(move_y - y_hit[1]) < 1e-6:
        guides.append(SnapGuide(axis="y", value=y_hit[1]))
    return rect, tuple(guides)


def compute_arrow_end_snap(
    page: Page,
    origin_mm: tuple[float, float],
    raw_target_mm: tuple[float, float],
    threshold_mm: float,
    *,
    constrain_45: bool = False,
    exclude_ids: Iterable[Id] = (),
    graph_frames: Mapping[Id, tuple[Rect, ...]] | None = None,
    text_sizes: Mapping[Id, tuple[float, float]] | None = None,
) -> tuple[tuple[float, float], tuple[SnapGuide, ...]]:
    """矢印の終点を吸い付き候補へ吸着させる(45 度制約時は角度を崩さず合致する線だけ出す)。"""
    if not constrain_45:
        return compute_point_snap(
            page, raw_target_mm, threshold_mm, exclude_ids=exclude_ids, graph_frames=graph_frames, text_sizes=text_sizes
        )
    base = constrain_angle_45(origin_mm, raw_target_mm)
    dx, dy = base[0] - origin_mm[0], base[1] - origin_mm[1]
    targets = collect_snap_targets(page, exclude_ids=exclude_ids, graph_frames=graph_frames, text_sizes=text_sizes)

    if abs(dy) <= 1e-12:
        x_hit = snap_axis((base[0],), targets.xs, threshold_mm)
        if x_hit is not None:
            return (base[0] + x_hit[0], origin_mm[1]), (SnapGuide(axis="x", value=x_hit[1]),)
        return base, ()
    if abs(dx) <= 1e-12:
        y_hit = snap_axis((base[1],), targets.ys, threshold_mm)
        if y_hit is not None:
            return (origin_mm[0], base[1] + y_hit[0]), (SnapGuide(axis="y", value=y_hit[1]),)
        return base, ()

    sx = 1.0 if dx >= 0.0 else -1.0
    sy = 1.0 if dy >= 0.0 else -1.0
    x_hit = snap_axis((base[0],), targets.xs, threshold_mm)
    y_hit = snap_axis((base[1],), targets.ys, threshold_mm)
    if x_hit is not None and y_hit is not None:
        if abs(x_hit[0]) <= abs(y_hit[0]):
            y_hit = None
        else:
            x_hit = None
    pt = base
    if x_hit is not None:
        nx = base[0] + x_hit[0]
        delta = sx * (nx - origin_mm[0])
        if delta >= 0.0:
            pt = (nx, origin_mm[1] + sy * delta)
    elif y_hit is not None:
        ny = base[1] + y_hit[0]
        delta = sy * (ny - origin_mm[1])
        if delta >= 0.0:
            pt = (origin_mm[0] + sx * delta, ny)
    guides: list[SnapGuide] = []
    if x_hit is not None and abs(pt[0] - x_hit[1]) < 1e-6:
        guides.append(SnapGuide(axis="x", value=x_hit[1]))
    if y_hit is not None and abs(pt[1] - y_hit[1]) < 1e-6:
        guides.append(SnapGuide(axis="y", value=y_hit[1]))
    return pt, tuple(guides)
