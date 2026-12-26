"""図形の範囲・軸の枠・矢印の端点・大きさ変更の計算(PySide6 に依存しない)。"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Literal

from folica.model.document import Arrow, Box, Curve, Graph, Id, Item, Page, Picture, RichText, Text
from folica.model.outline import HeadDrawing, head_drawing, polygon_points

PT_TO_MM = 25.4 / 72.0
MIN_ITEM_SIZE_MM = 4.0
MIN_CURVE_SPAN_MM = 0.1
Point = tuple[float, float]
CubicSegment = tuple[Point, Point, Point, Point]
Handles = Sequence[tuple[float, float, float, float]]
_INV_SQRT2 = math.sqrt(0.5)
_OCTANT_DIRS: tuple[tuple[float, float], ...] = (
    (1.0, 0.0),
    (_INV_SQRT2, _INV_SQRT2),
    (0.0, 1.0),
    (-_INV_SQRT2, _INV_SQRT2),
    (-1.0, 0.0),
    (-_INV_SQRT2, -_INV_SQRT2),
    (0.0, -1.0),
    (_INV_SQRT2, -_INV_SQRT2),
)

HandleName = Literal["nw", "n", "ne", "e", "se", "s", "sw", "w"]
HANDLE_NAMES: tuple[HandleName, ...] = ("nw", "n", "ne", "e", "se", "s", "sw", "w")


@dataclass(frozen=True)
class Rect:
    """ページ座標(mm)での軸に平行な矩形。"""

    x: float
    y: float
    w: float
    h: float

    @property
    def left(self) -> float:
        return self.x

    @property
    def top(self) -> float:
        return self.y

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h

    @property
    def cx(self) -> float:
        return self.x + self.w / 2.0

    @property
    def cy(self) -> float:
        return self.y + self.h / 2.0

    def contains_rect(self, other: Rect) -> bool:
        """other が完全に内包されているか返す。"""
        return (
            self.left <= other.left
            and self.top <= other.top
            and other.right <= self.right
            and other.bottom <= self.bottom
        )

    def contains_point(self, px: float, py: float, margin: float = 0.0) -> bool:
        """点 (px, py) が margin を含めた矩形内にあるか返す。"""
        return (
            self.left - margin <= px <= self.right + margin
            and self.top - margin <= py <= self.bottom + margin
        )

    def translated(self, dx: float, dy: float) -> Rect:
        """(dx, dy) mm だけ平行移動した矩形を返す。"""
        return Rect(self.x + dx, self.y + dy, self.w, self.h)


def page_area(page: Page) -> Rect:
    """余白の内側。余白が無ければ、シート全体。"""
    m = page.margins
    return Rect(m.left, m.top, page.width - m.left - m.right, page.height - m.top - m.bottom)


def union_rects(rects: Iterable[Rect]) -> Rect:
    """複数の矩形を包む最小の外接矩形を返す。"""
    items = tuple(rects)
    if not items:
        raise ValueError("範囲が空のため統合できません。")
    min_x = min(r.left for r in items)
    min_y = min(r.top for r in items)
    max_x = max(r.right for r in items)
    max_y = max(r.bottom for r in items)
    return Rect(min_x, min_y, max_x - min_x, max_y - min_y)


def graph_frame(graph: Graph, rendered_frames: tuple[Rect, ...] | None = None) -> Rect | None:
    """描画結果の軸の枠(グラフ左上からの mm)をページ座標(mm)へ変換する。枠が無ければ None。"""
    if not rendered_frames:
        return None
    return union_rects(frame.translated(graph.x, graph.y) for frame in rendered_frames)


def estimate_text_size(rich: RichText) -> tuple[float, float]:
    """Qt を使わずに文字の大まかな幅と高さ(mm)を推定する。"""
    u = rich.size_pt * PT_TO_MM
    max_w = 0.0
    for paragraph in rich.paragraphs:
        para_w = 0.0
        for run in paragraph:
            scale = 0.68 if run.script in ("super", "sub") else 1.0
            for ch in run.text:
                para_w += (0.58 if ord(ch) < 128 else 1.0) * u * scale
        if para_w > max_w:
            max_w = para_w
    height = max(1, len(rich.paragraphs)) * u * 1.25
    return (max(1.0, max_w), height)


def _rect_edge_intersection(rect: Rect, target_x: float, target_y: float) -> tuple[float, float]:
    cx, cy = rect.cx, rect.cy
    dx, dy = target_x - cx, target_y - cy
    if dx == 0.0 and dy == 0.0:
        return (cx, cy)
    rx, ry = rect.w / 2.0, rect.h / 2.0
    if rx <= 0.0 or ry <= 0.0:
        return (cx, cy)
    tx = rx / abs(dx) if dx != 0.0 else math.inf
    ty = ry / abs(dy) if dy != 0.0 else math.inf
    t = min(tx, ty)
    return (cx + t * dx, cy + t * dy)


def box_edge_intersection(box: Box, target_x: float, target_y: float) -> tuple[float, float]:
    """Box の中心から (target_x, target_y) へ向かう線と外形の交点を返す。"""
    rect = Rect(box.x, box.y, box.w, box.h)
    if box.kind == "polygon":
        return _polygon_edge(box, rect.cx, rect.cy, target_x, target_y)
    if box.kind != "ellipse":
        return _rect_edge_intersection(rect, target_x, target_y)
    cx, cy = rect.cx, rect.cy
    dx, dy = target_x - cx, target_y - cy
    if dx == 0.0 and dy == 0.0:
        return (cx, cy)
    rx, ry = rect.w / 2.0, rect.h / 2.0
    if rx <= 0.0 or ry <= 0.0:
        return (cx, cy)
    denom = math.hypot(dx / rx, dy / ry)
    if denom == 0.0:
        return (cx, cy)
    t = 1.0 / denom
    return (cx + t * dx, cy + t * dy)


def _polygon_edge(box: Box, cx: float, cy: float, target_x: float, target_y: float) -> tuple[float, float]:
    dx, dy = target_x - cx, target_y - cy
    points = polygon_points(box)
    for (ax, ay), (bx, by) in zip(points, points[1:] + points[:1], strict=True):
        ex, ey = bx - ax, by - ay
        cross = dx * ey - dy * ex
        if abs(cross) < 1e-12:
            continue
        along = ((ax - cx) * ey - (ay - cy) * ex) / cross
        on_edge = ((ax - cx) * dy - (ay - cy) * dx) / cross
        if along > 0 and -1e-9 <= on_edge <= 1 + 1e-9:
            return (cx + along * dx, cy + along * dy)
    return (cx, cy)


def _raw_item_rect(item: Item, text_sizes: Mapping[Id, tuple[float, float]] | None = None) -> Rect:
    if isinstance(item, (Graph, Box, Picture)):
        return Rect(item.x, item.y, item.w, item.h)
    if isinstance(item, Text):
        if text_sizes is not None and item.id in text_sizes:
            w, h = text_sizes[item.id]
        else:
            w, h = estimate_text_size(item.text)
        return Rect(item.x, item.y, w, h)
    if isinstance(item, Arrow):
        min_x, max_x = min(item.x1, item.x2), max(item.x1, item.x2)
        min_y, max_y = min(item.y1, item.y2), max(item.y1, item.y2)
        return Rect(min_x, min_y, max_x - min_x, max_y - min_y)
    if isinstance(item, Curve):
        return curve_bounds(item.points, item.closed, item.handles)
    raise ValueError(f"要素「{item.name}」({item.id})の範囲計算に対応していません。")


def _item_edge_point(item: Item, target_x: float, target_y: float) -> tuple[float, float]:
    if isinstance(item, Box):
        return box_edge_intersection(item, target_x, target_y)
    return _rect_edge_intersection(_raw_item_rect(item), target_x, target_y)


def arrow_endpoints(
    arrow: Arrow,
    items_by_id: Mapping[Id, Item],
) -> tuple[tuple[float, float], tuple[float, float]]:
    """矢印の両端座標(接続先があれば外形との交点)を返す。"""
    src = items_by_id.get(arrow.from_id) if arrow.from_id is not None else None
    dst = items_by_id.get(arrow.to_id) if arrow.to_id is not None else None
    src_rect = _raw_item_rect(src) if src is not None else None
    dst_rect = _raw_item_rect(dst) if dst is not None else None
    p1_target = (dst_rect.cx, dst_rect.cy) if dst_rect is not None else (arrow.x2, arrow.y2)
    p2_target = (src_rect.cx, src_rect.cy) if src_rect is not None else (arrow.x1, arrow.y1)
    p1 = _item_edge_point(src, p1_target[0], p1_target[1]) if src is not None else (arrow.x1, arrow.y1)
    p2 = _item_edge_point(dst, p2_target[0], p2_target[1]) if dst is not None else (arrow.x2, arrow.y2)
    return (p1, p2)


def item_bounds(
    item: Item,
    *,
    items_by_id: Mapping[Id, Item] | None = None,
    text_sizes: Mapping[Id, tuple[float, float]] | None = None,
) -> Rect:
    """要素の外接矩形(ページ座標 mm)を返す。"""
    if isinstance(item, Arrow):
        p1, p2 = arrow_endpoints(item, items_by_id if items_by_id is not None else {})
        min_x, max_x = min(p1[0], p2[0]), max(p1[0], p2[0])
        min_y, max_y = min(p1[1], p2[1]), max(p1[1], p2[1])
        return Rect(min_x, min_y, max_x - min_x, max_y - min_y)
    return _raw_item_rect(item, text_sizes)


def selection_bounds(
    items: Iterable[Item],
    *,
    items_by_id: Mapping[Id, Item] | None = None,
    text_sizes: Mapping[Id, tuple[float, float]] | None = None,
) -> Rect:
    """選択された複数要素を包む外接矩形(ページ座標 mm)を返す。"""
    return union_rects(
        item_bounds(item, items_by_id=items_by_id, text_sizes=text_sizes) for item in items
    )


def expand_group_selection(page: Page, item_ids: Iterable[Id]) -> tuple[Id, ...]:
    """非表示でない対象 ID と、同じまとまりに属する非表示でない全 ID を返す。"""
    by_id = {item.id: item for item in page.items}
    result: list[Id] = []
    seen: set[Id] = set()
    groups: set[Id] = set()
    for item_id in item_ids:
        item = by_id.get(item_id)
        if item is None or item.hidden or item_id in seen:
            continue
        seen.add(item_id)
        result.append(item_id)
        if item.group is not None:
            groups.add(item.group)
    if groups:
        for item in page.items:
            if not item.hidden and item.group in groups and item.id not in seen:
                seen.add(item.id)
                result.append(item.id)
    return tuple(result)


def resize_rect(
    orig: Rect,
    handle: HandleName,
    target_x: float,
    target_y: float,
    *,
    keep_ratio: bool = False,
    min_size: float = MIN_ITEM_SIZE_MM,
) -> Rect:
    """対辺・対角を固定し、handle を (target_x, target_y) へ引いた新しい矩形を返す。"""
    if handle not in HANDLE_NAMES:
        raise ValueError(f"ハンドル名「{handle}」は指定できません。")
    if not math.isfinite(min_size) or min_size < 0:
        raise ValueError("最小サイズは 0 以上の有限の数値にしてください。")
    if not keep_ratio:
        left = min(target_x, orig.right - min_size) if "w" in handle else orig.left
        right = max(target_x, orig.left + min_size) if "e" in handle else orig.right
        top = min(target_y, orig.bottom - min_size) if "n" in handle else orig.top
        bottom = max(target_y, orig.top + min_size) if "s" in handle else orig.bottom
        return Rect(left, top, right - left, bottom - top)

    if orig.w <= 0 or orig.h <= 0:
        raise ValueError("幅と高さが 0 より大きい図形でないと縦横比を保てません。")
    ratio = orig.w / orig.h
    min_w = max(min_size, min_size * ratio)
    min_h = min_w / ratio

    if handle in ("nw", "ne", "se", "sw"):
        anchor_x = orig.right if "w" in handle else orig.left
        anchor_y = orig.bottom if "n" in handle else orig.top
        req_w = (anchor_x - target_x) if "w" in handle else (target_x - anchor_x)
        req_h = (anchor_y - target_y) if "n" in handle else (target_y - anchor_y)
        # 相対変化が大きい軸を基準にして、伸ばし・縮めともポインタに自然についていくようにする。
        if abs(req_w / orig.w - 1.0) >= abs(req_h / orig.h - 1.0):
            w = max(min_w, req_w)
            h = w / ratio
        else:
            h = max(min_h, req_h)
            w = h * ratio
        x = anchor_x - w if "w" in handle else anchor_x
        y = anchor_y - h if "n" in handle else anchor_y
        return Rect(x, y, w, h)

    if handle in ("e", "w"):
        anchor_x = orig.right if handle == "w" else orig.left
        req_w = (anchor_x - target_x) if handle == "w" else (target_x - anchor_x)
        w = max(min_w, req_w)
        h = w / ratio
        x = anchor_x - w if handle == "w" else anchor_x
        return Rect(x, orig.cy - h / 2.0, w, h)

    anchor_y = orig.bottom if handle == "n" else orig.top
    req_h = (anchor_y - target_y) if handle == "n" else (target_y - anchor_y)
    h = max(min_h, req_h)
    w = h * ratio
    y = anchor_y - h if handle == "n" else anchor_y
    return Rect(orig.cx - w / 2.0, y, w, h)


def resize_item(item: Graph | Box | Picture, new_rect: Rect) -> Graph | Box | Picture:
    """グラフ・図形・画像の位置と大きさを new_rect に更新した新しい要素を返す。"""
    return replace(item, x=new_rect.x, y=new_rect.y, w=new_rect.w, h=new_rect.h)


def box_contains_point(box: Box, px: float, py: float) -> bool:
    """点 (px, py) が Box(四角または丸)の内側にあるか返す。"""
    if box.kind == "ellipse":
        rx, ry = box.w / 2.0, box.h / 2.0
        if rx <= 1e-9 or ry <= 1e-9:
            return False
        return ((px - (box.x + rx)) / rx) ** 2 + ((py - (box.y + ry)) / ry) ** 2 <= 1.0
    if box.kind == "polygon":
        points = polygon_points(box)
        sides = [(bx - ax) * (py - ay) - (by - ay) * (px - ax) for (ax, ay), (bx, by) in zip(points, points[1:] + points[:1], strict=True)]
        return min(sides) >= -1e-9  # 時計回りの、へこみの無い形
    return box.x <= px <= box.x + box.w and box.y <= py <= box.y + box.h


def hit_test_box(
    page: Page,
    point_mm: tuple[float, float],
    *,
    exclude_id: Id | None = None,
) -> Box | None:
    """矢印がつながる相手(非表示でない四角・丸)を手前から探す。最前面が exclude_id なら None。"""
    px, py = point_mm
    for item in reversed(page.items):
        if item.hidden or not isinstance(item, Box):
            continue
        if box_contains_point(item, px, py):
            return None if item.id == exclude_id else item
    return None


def drag_box_rect(
    start: tuple[float, float],
    end: tuple[float, float],
    *,
    square: bool = False,
    min_size: float = MIN_ITEM_SIZE_MM,
) -> Rect:
    """start から end へ引いて描く四角・丸の矩形を返す(最小サイズ・正方形補正あり)。"""
    if not math.isfinite(min_size) or min_size < 0:
        raise ValueError("最小サイズは 0 以上の有限の数値にしてください。")
    dx, dy = end[0] - start[0], end[1] - start[1]
    if square:
        side = max(min_size, abs(dx), abs(dy))
        w = h = side
    else:
        w = max(min_size, abs(dx))
        h = max(min_size, abs(dy))
    x = start[0] if dx >= 0.0 else start[0] - w
    y = start[1] if dy >= 0.0 else start[1] - h
    return Rect(x, y, w, h)


def constrain_angle_45(
    origin: tuple[float, float],
    target: tuple[float, float],
) -> tuple[float, float]:
    """origin から target へ向かう向きを 45 度刻みにそろえた終点座標を返す。"""
    dx, dy = target[0] - origin[0], target[1] - origin[1]
    dist = math.hypot(dx, dy)
    if dist <= 1e-12:
        return origin
    octant = round(math.atan2(dy, dx) / (math.pi / 4.0)) % 8
    ux, uy = _OCTANT_DIRS[octant]
    return (origin[0] + dist * ux, origin[1] + dist * uy)


def move_curve_point(points: Sequence[Point], index: int, to: Point, closed: bool = False) -> tuple[Point, ...]:
    """点を動かす。角は同じ場所に重ねた点なので、角のまま一緒に動かす。"""
    count, moved = len(points), {index}
    for step in (1, -1):
        at = index + step
        while (closed or 0 <= at < count) and at % count not in moved and points[at % count] == points[index]:
            moved.add(at % count)
            at += step
    return tuple(to if i in moved else p for i, p in enumerate(points))


def curve_segments(points: Sequence[Point], closed: bool, handles: Handles | None = None) -> tuple[CubicSegment, ...]:
    """曲線の 3 次ベジェ区間 (p1, c1, c2, p2) を返す。

    handles が無ければ、点列から Catmull-Rom 相当で作る。同じ点が2つ続く所は、角になる。
    """
    count = len(points)
    if count < 2:
        return ()
    if handles is not None:
        return tuple(
            ((x1, y1), (x1 + out_x, y1 + out_y), (x2 + in_x, y2 + in_y), (x2, y2))
            for (x1, y1), (x2, y2), (_, _, out_x, out_y), (in_x, in_y, _, _) in (
                (points[i], points[(i + 1) % count], handles[i], handles[(i + 1) % count]) for i in range(count if closed else count - 1)))

    def _at(index: int) -> Point:
        return points[index % count] if closed else points[max(0, min(count - 1, index))]

    segs: list[CubicSegment] = []
    for i in range(count if closed else count - 1):
        p0, p1, p2, p3 = _at(i - 1), _at(i), _at(i + 1), _at(i + 2)
        if p1 == p2:  # 動かない。式のままだと、角の先に小さな輪が出る
            segs.append((p1, p1, p2, p2))
            continue
        c1 = (p1[0] + (p2[0] - p0[0]) / 6.0, p1[1] + (p2[1] - p0[1]) / 6.0)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6.0, p2[1] - (p3[1] - p1[1]) / 6.0)
        segs.append((p1, c1, c2, p2))
    return tuple(segs)


def _cubic_1d_eval(p0: float, c1: float, c2: float, p3: float, t: float) -> float:
    mt = 1.0 - t
    return ((mt * mt * mt) * p0) + (3.0 * mt * mt * t * c1) + (3.0 * mt * t * t * c2) + ((t * t * t) * p3)


def eval_cubic(p0: Point, c1: Point, c2: Point, p3: Point, t: float) -> Point:
    """3 次ベジェ曲線上のパラメータ t ∈ [0, 1] の座標を返す。"""
    return (_cubic_1d_eval(p0[0], c1[0], c2[0], p3[0], t), _cubic_1d_eval(p0[1], c1[1], c2[1], p3[1], t))


def _cubic_1d_bounds(p0: float, c1: float, c2: float, p3: float) -> tuple[float, float]:
    lo, hi = min(p0, p3), max(p0, p3)
    v0, v1, v2 = c1 - p0, c2 - c1, p3 - c2
    a, b, c = v0 - 2.0 * v1 + v2, 2.0 * (v1 - v0), v0
    roots: list[float] = []
    if abs(a) <= 1e-12:
        if abs(b) > 1e-12:
            roots.append(-c / b)
    else:
        disc = b * b - 4.0 * a * c
        if disc >= 0.0:
            sq = math.sqrt(disc)
            roots.extend(((-b - sq) / (2.0 * a), (-b + sq) / (2.0 * a)))
    for t in roots:
        if 0.0 < t < 1.0:
            val = _cubic_1d_eval(p0, c1, c2, p3, t)
            lo, hi = min(lo, val), max(hi, val)
    return (lo, hi)


def curve_bounds(points: Sequence[Point], closed: bool, handles: Handles | None = None) -> Rect:
    """3 次曲線の極値まで含めた外接矩形(線の太さは含まない)を返す。"""
    if not points:
        raise ValueError("曲線の点が空のため範囲を計算できません。")
    segs = curve_segments(points, closed, handles)
    if not segs:
        return Rect(points[0][0], points[0][1], 0.0, 0.0)
    min_x, max_x = math.inf, -math.inf
    min_y, max_y = math.inf, -math.inf
    for p1, c1, c2, p2 in segs:
        x0, x1 = _cubic_1d_bounds(p1[0], c1[0], c2[0], p2[0])
        y0, y1 = _cubic_1d_bounds(p1[1], c1[1], c2[1], p2[1])
        min_x, max_x = min(min_x, x0), max(max_x, x1)
        min_y, max_y = min(min_y, y0), max(max_y, y1)
    return Rect(min_x, min_y, max_x - min_x, max_y - min_y)


def curve_has_nonzero_span(points: Sequence[Point], min_span: float = MIN_CURVE_SPAN_MM) -> bool:
    """点列がすべて同じ場所に重なっていないか(広がりが min_span 以上か)返す。"""
    if len(points) < 2:
        return False
    x0, y0 = points[0]
    return max(math.hypot(px - x0, py - y0) for px, py in points[1:]) >= min_span


def curve_nearest_point(
    points: Sequence[Point],
    closed: bool,
    target: Point,
    handles: Handles | None = None,
    *,
    samples_per_segment: int = 32,
) -> tuple[int, float, Point, float] | None:
    """曲線上で target に最も近い (区間番号, t, 曲線上の座標, 距離 mm) を返す。"""
    segs = curve_segments(points, closed, handles)
    if not segs:
        return None
    px, py = target
    best_seg, best_t, best_dist = 0, 0.0, math.inf
    steps = max(8, samples_per_segment)
    for seg_idx, (p1, c1, c2, p2) in enumerate(segs):
        prev = p1
        for step in range(1, steps + 1):
            t1 = step / steps
            curr = eval_cubic(p1, c1, c2, p2, t1)
            vx, vy = curr[0] - prev[0], curr[1] - prev[1]
            len_sq = vx * vx + vy * vy
            u = 0.0 if len_sq <= 1e-12 else max(0.0, min(1.0, ((px - prev[0]) * vx + (py - prev[1]) * vy) / len_sq))
            dist = math.hypot(px - (prev[0] + u * vx), py - (prev[1] + u * vy))
            if dist < best_dist:
                best_dist = dist
                best_seg = seg_idx
                best_t = (step - 1 + u) / steps
            prev = curr

    # 最寄り区間の近傍を黄金分割探索で詰めて、曲線上の正確な点と距離を得る
    p1, c1, c2, p2 = segs[best_seg]
    lo, hi = max(0.0, best_t - 1.0 / steps), min(1.0, best_t + 1.0 / steps)
    inv_phi = (math.sqrt(5.0) - 1.0) / 2.0
    for _ in range(12):
        m1 = hi - inv_phi * (hi - lo)
        m2 = lo + inv_phi * (hi - lo)
        q1, q2 = eval_cubic(p1, c1, c2, p2, m1), eval_cubic(p1, c1, c2, p2, m2)
        if (q1[0] - px) ** 2 + (q1[1] - py) ** 2 <= (q2[0] - px) ** 2 + (q2[1] - py) ** 2:
            hi = m2
        else:
            lo = m1
    final_t = (lo + hi) / 2.0
    final_pt = eval_cubic(p1, c1, c2, p2, final_t)
    return (best_seg, final_t, final_pt, math.hypot(final_pt[0] - px, final_pt[1] - py))


def heads_for(item: Arrow | Curve, length: float) -> tuple[HeadDrawing | None, HeadDrawing | None]:
    """始まりと終わりの矢じり。付けない側は None。両方あるときは、短い線でも重ならないように半分ずつ使う。"""
    if isinstance(item, Curve) and item.closed:
        return None, None
    room = length * 0.48 if item.head_start and item.head_end else length
    wide = item.stroke.width_pt * PT_TO_MM
    return (head_drawing(item.start_head, wide, room) if item.head_start else None,
            head_drawing(item.end_head, wide, room) if item.head_end else None)
