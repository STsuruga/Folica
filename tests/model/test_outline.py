"""図形の輪郭、矢じり、曲線の切り詰め。形 7 の保存と、基準を動かすそろえ方。"""

from __future__ import annotations

import json
import math
import zipfile
from dataclasses import replace
from pathlib import Path

import pytest

from folica.model.arrange import apply_arrange, plan_arrange
from folica.model.document import HEAD_SHAPES, HEAD_SIZES, Arrow, Box, Curve, Document, Head, Page, validate_document
from folica.model.geometry import box_contains_point, box_edge_intersection, curve_segments
from folica.model.outline import corner_radii, head_drawing, path_length, point_at, polygon_points, regular_size, trim_path
from folica.model.scale import scaled
from folica.model.storage import load_document, save_document

BOX = Box("b", "四角", "rect", 10.0, 20.0, 40.0, 30.0, fill="#112233")
CURVE = Curve("c", "曲線", ((0.0, 0.0), (20.0, 15.0), (40.0, 0.0)))


def _doc(*items) -> Document:
    return Document((Page("p", "論文用", 180.0, 100.0, items=items),))


def _saved_format(doc: Document, path: Path) -> int:
    save_document(doc, path)
    assert load_document(path) == doc
    with zipfile.ZipFile(path) as zf:
        return json.loads(zf.read("folica.json"))["format"]


def test_corners_stop_at_half_of_the_short_side() -> None:
    assert corner_radii(replace(BOX, radius=4.0)) == (4.0, 4.0, 4.0, 4.0)
    assert corner_radii(replace(BOX, radius=4.0, corners=(0.0, 5.0, 99.0, 1.0))) == (0.0, 5.0, 15.0, 1.0)


@pytest.mark.parametrize("sides", range(3, 13))
def test_polygon_fills_its_box_and_regular_size_is_regular(sides: int) -> None:
    points = polygon_points(replace(BOX, kind="polygon", sides=sides))
    assert len(points) == sides
    xs, ys = [x for x, _ in points], [y for _, y in points]
    assert (min(xs), max(xs), min(ys), max(ys)) == pytest.approx((10.0, 50.0, 20.0, 50.0))
    w, h = regular_size(sides, 40.0, 30.0)
    assert w >= 40.0 - 1e-9 and h >= 30.0 - 1e-9
    even = polygon_points(Box("r", "r", "polygon", 0.0, 0.0, w, h, sides=sides))
    lengths = [math.dist(p, q) for p, q in zip(even, even[1:] + even[:1], strict=True)]
    assert max(lengths) == pytest.approx(min(lengths))


def test_triangle_hit_and_arrow_end_follow_the_real_shape() -> None:
    triangle = replace(BOX, kind="polygon", sides=3)  # 頂点は (30, 20)、底辺は y = 50
    assert box_contains_point(triangle, 30.0, 40.0) and not box_contains_point(triangle, 12.0, 22.0)
    assert box_edge_intersection(triangle, 30.0, 0.0) == pytest.approx((30.0, 20.0))
    assert box_edge_intersection(triangle, 100.0, 35.0) == pytest.approx((40.0, 35.0))


def test_the_usual_head_is_as_before_and_shapes_differ() -> None:
    usual = head_drawing(Head(), 0.4, 50.0)
    assert usual.length == usual.back == pytest.approx(0.4 * 4.5 + 0.6) and usual.filled
    assert usual.points[1][1] == pytest.approx(usual.length * 0.42)
    assert head_drawing(Head(), 0.4, 1.0).length == 1.0  # 短い矢印では縮む
    assert not head_drawing(Head("arrow"), 0.4, 50.0).filled and head_drawing(Head("oval"), 0.4, 50.0).circle > 0
    for shape in HEAD_SHAPES:
        small, middle, large = (head_drawing(Head(shape, s), 0.4, 50.0).length for s in ("s", "m", "l"))
        assert small < middle < large


def test_trimmed_curve_stays_on_the_same_line() -> None:
    segments = curve_segments(CURVE.points, False)
    total = path_length(segments)
    cut = trim_path(segments, 3.0, 5.0)
    assert path_length(cut) == pytest.approx(total - 8.0, abs=0.05)
    assert cut[0][0] == pytest.approx(point_at(segments, 3.0)) and cut[-1][3] == pytest.approx(point_at(segments, 5.0, from_end=True))
    inside_one = trim_path(segments[:1], 2.0, 2.0)
    assert len(inside_one) == 1 and path_length(inside_one) == pytest.approx(path_length(segments[:1]) - 4.0, abs=0.05)
    assert trim_path(segments, 0.0, 0.0) == segments
    assert path_length(trim_path(segments, total, total)) == pytest.approx(0.0, abs=1e-6)


@pytest.mark.parametrize("item", [
    replace(BOX, opacity=0.4), replace(BOX, corners=(1.0, 2.0, 0.0, 3.0)), replace(BOX, kind="polygon", sides=5), replace(BOX, sides=5),
    Arrow("a", "矢印", 0.0, 0.0, 9.0, 9.0, end_head=Head("oval", "l")), replace(CURVE, head_end=True, start_head=Head("arrow", "s")),
    replace(CURVE, closed=True, fill="#445566", opacity=0.0),
])
def test_new_looks_are_kept_in_the_file(item, tmp_path: Path) -> None:
    assert _saved_format(_doc(item), tmp_path / "a.folica") == 7


def test_files_without_new_looks_can_still_be_opened_by_older_versions(tmp_path: Path) -> None:
    assert _saved_format(_doc(BOX, CURVE, Arrow("a", "矢印", 0.0, 0.0, 9.0, 9.0)), tmp_path / "a.folica") == 1


@pytest.mark.parametrize("item", [
    replace(BOX, opacity=1.5), replace(BOX, opacity=float("nan")), replace(BOX, corners=(1.0, 2.0)),
    replace(BOX, corners=(1.0, -2.0, 0.0, 0.0)),
    replace(BOX, kind="polygon", sides=2), replace(BOX, kind="polygon", sides=13), replace(CURVE, end_head=Head("star")),  # type: ignore[arg-type]
])
def test_wrong_values_are_refused(item) -> None:
    with pytest.raises(ValueError):
        validate_document(_doc(item))


def test_scaling_keeps_each_corner() -> None:
    assert scaled(replace(BOX, corners=(1.0, 2.0, 0.0, 3.0)), 2.0, (0.0, 0.0), (0.0, 0.0)).corners == (2.0, 4.0, 0.0, 6.0)


@pytest.mark.parametrize(("op", "keep", "lefts"), [
    ("l", True, [30.0, 30.0]), ("l", False, [10.0, 10.0]), ("c", False, [20.0, 17.5]), ("r", False, [30.0, 25.0])])
def test_everything_moves_when_the_first_one_is_not_kept(op, keep, lefts) -> None:
    first, second = replace(BOX, id="a", x=30.0, w=15.0), replace(BOX, id="b", x=10.0, w=20.0)
    doc = _doc(first, second)
    plan = plan_arrange(doc.pages[0], ("a", "b"), op, to_page=False, use_frames=False, graph_frames={}, keep_first=keep)
    assert [i.x for i in apply_arrange(doc, "p", plan).pages[0].items] == pytest.approx(lefts)


def test_a_locked_one_stays_even_when_the_first_one_is_not_kept() -> None:
    doc = _doc(replace(BOX, id="a", x=30.0, locked=True), replace(BOX, id="b", x=10.0))
    plan = plan_arrange(doc.pages[0], ("a", "b"), "r", to_page=False, use_frames=False, graph_frames={}, keep_first=False)
    assert [i.x for i in apply_arrange(doc, "p", plan).pages[0].items] == [30.0, 30.0]


def test_sizes_are_known() -> None:
    assert HEAD_SIZES == ("s", "m", "l")
