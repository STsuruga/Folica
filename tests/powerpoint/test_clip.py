import pytest

from folica.powerpoint.clip import as_box, clip_line, clip_path
from folica.powerpoint.geometry import parse_path, polygon, signed_area
from folica.powerpoint.parts import LineStyle, Paint, PathPart

BOX = (0, 0, 10, 10)
BLUE = Paint("#0000FF")


def pieces(d: str) -> list[list[tuple[float, float]]]:
    (line,) = parse_path(d)
    return [[(round(x, 3), round(y, 3)) for x, y in p.points()] for p in clip_line(line, BOX)]


def test_line_is_split_where_it_leaves_the_frame():
    assert pieces("M 5 5 L 15 5 L 15 8 L 5 8") == [[(5, 5), (10, 5)], [(10, 8), (5, 8)]]


def test_no_line_is_drawn_along_the_frame_or_across_it():
    """段階0の崩れ: 塗りと同じ切り方をすると、枠の中を横切る線が残った。"""
    result = pieces("M 2 -5 L 2 5 L 8 5 L 8 -5")
    assert result == [[(2, 0), (2, 5), (8, 5), (8, 0)]]
    (part,) = clip_path(PathPart("contour", parse_path("M 2 -5 L 2 5 L 8 5 L 8 -5"), None, LineStyle(BLUE, 1)), BOX)
    assert not part.subpaths[0].closed


def test_closed_line_joins_at_its_start_when_the_start_is_inside():
    assert pieces("M 5 5 L 5 8 L 15 8 L 15 2 L 5 2 z") == [[(10, 2), (5, 2), (5, 5), (5, 8), (10, 8)]]


def test_closed_line_with_its_start_outside():
    assert pieces("M 15 5 L 5 5 L 5 8 L 15 8 z") == [[(10, 5), (5, 5), (5, 8), (10, 8)]]


def test_line_that_only_passes_outside_is_gone_and_one_through_the_frame_remains():
    assert pieces("M -5 -5 L 15 -5") == []
    assert pieces("M -5 5 L 15 5") == [[(0, 5), (10, 5)]]
    assert pieces("M -5 8 L 8 20") == []


def test_line_on_the_frame_is_kept_whole():
    assert pieces("M 0 0 L 10 0 L 10 10") == [[(0, 0), (10, 0), (10, 10)]]


def test_curve_inside_stays_a_curve_and_only_the_crossing_one_is_flattened():
    (line,) = parse_path("M 1 1 C 1 2 2 3 3 3 C 5 3 9 3 20 3")
    (kept,) = clip_line(line, BOX)
    assert kept.segments[0] == ((1, 2), (2, 3), (3, 3))
    assert all(len(s) == 1 for s in kept.segments[1:])
    assert kept.points()[-1] == pytest.approx((10, 3))


def test_fill_and_line_are_cut_separately():
    part = PathPart("bar", parse_path("M 5 5 L 15 5 L 15 9 L 5 9 z"), BLUE, LineStyle(Paint("#000000"), 1, "square"))
    fill, line = clip_path(part, BOX)
    assert (fill.stroke, line.fill) == (None, None)
    assert abs(signed_area(polygon(fill.subpaths[0]))) == pytest.approx(20)
    assert [p for p in line.subpaths[0].points()] == [(10, 9), (5, 9), (5, 5), (10, 5)]
    assert line.stroke.cap == "butt"  # 四角い端のままだと、枠の外へ半分はみ出す


def test_part_inside_the_frame_is_untouched():
    part = PathPart("dot", parse_path("M 5 5 C 5 6 6 6 6 5 z"), BLUE, None)
    assert clip_path(part, BOX) == [part]


def test_as_box():
    assert as_box(parse_path("M 1 2 L 5 2 L 5 9 L 1 9 z")) == (1, 2, 5, 9)
    assert as_box(parse_path("M 1 2 L 5 2 L 5 9 L 1 9 L 1 2 z")) == (1, 2, 5, 9)
    assert as_box(parse_path("M 1 2 L 5 9 L 5 2 L 1 9 z")) is None  # 8 の字
    assert as_box(parse_path("M 1 2 L 5 3 L 5 9 L 1 9 z")) is None
