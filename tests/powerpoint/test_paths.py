import pytest

from folica.powerpoint.geometry import apply, flatten_segment, is_similarity, parse_path, parse_transform


def test_transforms_are_applied_from_the_right():
    m = parse_transform("translate(10 20) scale(2, 3)")
    assert apply(m, (1, 1)) == pytest.approx((12, 23))


def test_rotate_around_a_point():
    m = parse_transform("rotate(-90 10 10)")
    assert apply(m, (20, 10)) == pytest.approx((10, 0))
    assert is_similarity(m)
    assert not is_similarity(parse_transform("scale(1 -1)"))


@pytest.mark.parametrize("text", ["skewX(10)", "translate(a)", "translate(1 2", "scale(nan)", "rotate(1 2)"])
def test_unreadable_transform_is_refused(text):
    with pytest.raises(ValueError):
        parse_transform(text)


def test_path_commands_absolute_and_relative():
    absolute = parse_path("M 1 2 L 3 4 H 10 V 20 Q 1 1 2 2 C 1 2 3 4 5 6 z M 0 0 L 1 1")
    assert [len(s.segments) for s in absolute] == [5, 1]
    assert absolute[0].closed and not absolute[1].closed
    assert absolute[0].segments[1:3] == (((10, 4),), ((10, 20),))
    assert absolute[0].segments[4] == ((1, 2), (3, 4), (5, 6))
    relative = parse_path("m1,2 2,2h7v16")
    assert relative[0].start == (1, 2)
    assert relative[0].segments == (((3, 4),), ((10, 4),), ((10, 20),))


def test_after_close_the_line_continues_from_its_start():
    second = parse_path("M 5 5 L 9 5 z l 1 1")[1]
    assert (second.start, second.segments, second.closed) == ((5, 5), (((6, 6),),), False)


@pytest.mark.parametrize("d", ["M 1", "L 1 2", "M 1 2 A 1 1 0 0 0 3 3", "M 1 2 L nan 3", "1 2", "M 1 2 z 3 4", "M 1 2 L 1e999 0"])
def test_unreadable_path_is_refused(d):
    with pytest.raises(ValueError):
        parse_path(d)


def test_curve_becomes_a_close_polyline():
    points = [(0, 0), *flatten_segment((0, 0), ((0, 40), (100, 40), (100, 0)))]
    assert points[-1] == (100, 0)
    assert max(p[1] for p in points) == pytest.approx(30, abs=0.02)
