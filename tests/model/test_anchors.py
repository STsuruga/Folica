"""点と方向線を直す計算。形が変わらないこと、図形から自由な形への変換、形 8 の保存。"""

from __future__ import annotations

import json
import math
import zipfile
from dataclasses import replace
from pathlib import Path

import pytest

from folica.model.anchors import (
    CORNER,
    as_path,
    insert_anchor,
    is_smooth,
    move_anchor,
    move_handle,
    remove_anchor,
    toggle_anchor,
    with_handles,
)
from folica.model.document import Arrow, Box, Curve, Document, Page, RichText, Run, Text, validate_document
from folica.model.edit import free_shape
from folica.model.geometry import curve_bounds, curve_nearest_point, curve_segments, eval_cubic, item_bounds
from folica.model.outline import point_at
from folica.model.scale import scaled
from folica.model.storage import load_document, save_document

OPEN = Curve("c", "曲線", ((0.0, 0.0), (20.0, 15.0), (40.0, 0.0), (55.0, 20.0)))
LOOP = replace(OPEN, closed=True, fill="#112233")
BOX = Box("b", "四角", "rect", 10.0, 20.0, 40.0, 30.0, fill="#112233")


def _segments(curve: Curve):
    return curve_segments(curve.points, curve.closed, curve.handles)


def _dots(curve: Curve, count: int = 60) -> list[tuple[float, float]]:
    return [eval_cubic(*s, k / count) for s in _segments(curve) for k in range(count + 1)]


def _same_line(a: Curve, b: Curve) -> bool:
    """a の線の上の点が、どれも b の線の上にあるか。"""
    return all(curve_nearest_point(b.points, b.closed, p, b.handles)[3] < 0.01 for p in _dots(a))


@pytest.mark.parametrize("curve", [OPEN, LOOP, replace(OPEN, points=((0.0, 0.0), (20.0, 15.0), (20.0, 15.0), (40.0, 0.0)))])
def test_old_curves_keep_their_shape(curve: Curve) -> None:
    made = with_handles(curve)
    assert len(made.points) == len(set(curve.points)) and _same_line(curve, made) and _same_line(made, curve)
    assert with_handles(made) is made


@pytest.mark.parametrize("box", [
    BOX, replace(BOX, radius=5.0), replace(BOX, corners=(0.0, 4.0, 15.0, 2.0), radius=15.0), replace(BOX, radius=99.0),
    replace(BOX, kind="ellipse"), replace(BOX, kind="polygon", sides=5),
])
def test_shapes_become_paths_of_the_same_size(box: Box) -> None:
    curve = as_path(box)
    bounds = curve_bounds(curve.points, True, curve.handles)
    assert (bounds.x, bounds.y, bounds.w, bounds.h) == pytest.approx((10.0, 20.0, 40.0, 30.0))
    assert curve.closed and curve.fill == box.fill and curve.stroke is None and len(set(curve.points)) == len(curve.points)
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(_dots(curve), _dots(curve)[1:], strict=False)) / 2
    assert area > 0  # 時計回り
    if box.kind == "ellipse":
        assert area == pytest.approx(math.pi * 20 * 15, rel=0.002)
    if box.radius == 5.0:
        assert area == pytest.approx(40 * 30 - (4 - math.pi) * 25, rel=0.001) and len(curve.points) == 8
    if box.radius == 99.0:  # 左右が半円。角と角の間の、長さの無い辺は残さない
        assert len(curve.points) == 6


def test_moving_a_point_carries_its_handles() -> None:
    before = with_handles(OPEN)
    after = move_anchor(OPEN, 1, (22.0, 10.0))
    assert after.points[1] == (22.0, 10.0) and after.handles == before.handles


def test_a_smooth_point_stays_straight_unless_one_side_is_moved_alone() -> None:
    curve = with_handles(OPEN)
    assert is_smooth(curve.handles[1])
    far = math.hypot(*curve.handles[1][:2])
    turned = move_handle(curve, 1, "out", (20.0, 25.0))
    assert turned.handles[1][2:] == (0.0, 10.0) and turned.handles[1][:2] == pytest.approx((0.0, -far))
    alone = move_handle(curve, 1, "in", (20.0, 25.0), alone=True)
    assert alone.handles[1] == (0.0, 10.0, *curve.handles[1][2:]) and not is_smooth(alone.handles[1])
    again = move_handle(alone, 1, "out", (30.0, 15.0))  # とがった点になった後は、片側だけ動く
    assert again.handles[1] == (0.0, 10.0, 10.0, 0.0)


def test_corner_and_curve_are_switched() -> None:
    corner = toggle_anchor(OPEN, 1)
    assert corner.handles[1] == CORNER
    curve = toggle_anchor(corner, 1)
    assert is_smooth(curve.handles[1])
    assert math.hypot(*curve.handles[1][2:]) == pytest.approx(math.dist((20.0, 15.0), (40.0, 0.0)) / 3)
    end = toggle_anchor(toggle_anchor(OPEN, 0), 0)
    assert end.handles[0][:2] == (0.0, 0.0) and end.handles[0][2:] == pytest.approx((20 / 3, 5.0))
    assert is_smooth(toggle_anchor(as_path(BOX), 0).handles[0])


@pytest.mark.parametrize(("curve", "segment"), [(OPEN, 0), (OPEN, 2), (LOOP, 3), (as_path(replace(BOX, radius=5.0)), 0), (as_path(BOX), 3)])
def test_adding_a_point_does_not_change_the_shape(curve: Curve, segment: int) -> None:
    before = with_handles(curve)
    after = insert_anchor(curve, segment, 0.3)
    assert len(after.points) == len(before.points) + 1 and _same_line(before, after) and _same_line(after, before)
    assert after.points[segment + 1] == pytest.approx(eval_cubic(*_segments(before)[segment], 0.3))


def test_a_point_added_to_a_straight_side_is_a_corner() -> None:
    assert insert_anchor(as_path(BOX), 1, 0.5).handles == (CORNER,) * 5


def test_points_are_not_removed_below_the_smallest_shape() -> None:
    two = remove_anchor(remove_anchor(OPEN, 1), 1)
    assert two.points == ((0.0, 0.0), (55.0, 20.0)) and remove_anchor(two, 0) is None
    three = remove_anchor(LOOP, 0)
    assert len(three.points) == 3 and remove_anchor(three, 0) is None


def _doc(*items) -> Document:
    return Document((Page("p", "論文用", 180.0, 100.0, items=items),))


@pytest.mark.parametrize("item", [with_handles(OPEN), as_path(BOX)])
def test_handles_are_kept_in_the_file(item, tmp_path: Path) -> None:
    save_document(_doc(item), tmp_path / "a.folica")
    assert load_document(tmp_path / "a.folica") == _doc(item)
    with zipfile.ZipFile(tmp_path / "a.folica") as zf:
        assert json.loads(zf.read("folica.json"))["format"] == 8


@pytest.mark.parametrize("item", [
    replace(OPEN, handles=(CORNER,)), replace(OPEN, handles=((0.0, 0.0),) * 4),  # type: ignore[arg-type]
    replace(OPEN, handles=((float("inf"), 0.0, 0.0, 0.0),) * 4), replace(OPEN, stroke=None),
])
def test_wrong_curves_are_refused(item) -> None:
    with pytest.raises(ValueError):
        validate_document(_doc(item))


def test_scaling_scales_the_handles() -> None:
    curve = with_handles(OPEN)
    big = scaled(curve, 2.0, (0.0, 0.0), (0.0, 0.0))
    assert point_at(_segments(big), 30.0) == pytest.approx(tuple(2 * v for v in point_at(_segments(curve), 15.0)))


def test_nothing_is_lost_when_a_shape_becomes_free() -> None:
    words = RichText(((Run("加熱"),),), "Arial", 8.0, "#111111")
    box, other = replace(BOX, text=words, group="g"), replace(BOX, id="o", x=100.0, group="g")
    arrow = Arrow("a", "矢印", 0.0, 0.0, 1.0, 1.0, from_id="b", to_id="o")
    doc = _doc(box, other, arrow)
    ends = item_bounds(arrow, items_by_id={i.id: i for i in doc.pages[0].items})
    made = free_shape(doc, "p", as_path(box), Text("t", "文字", 25.0, 33.0, words, group="g"))
    validate_document(made)
    curve, text, second, line = made.pages[0].items
    assert (curve.id, curve.group, text.text, second) == ("b", "g", words, other)
    assert (line.from_id, line.to_id) == (None, "o")
    after = item_bounds(line, items_by_id={i.id: i for i in made.pages[0].items})
    assert (after.x, after.y, after.w, after.h) == pytest.approx((ends.x, ends.y, ends.w, ends.h))
