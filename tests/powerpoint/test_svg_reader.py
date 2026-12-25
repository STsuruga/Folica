import pytest
from helpers import open_png, png_uri, read, svg

from folica.powerpoint.parts import ImagePart, PathPart, SvgReadError, TextPart
from folica.powerpoint.svg_reader import read_svg

FRAME = '<defs><clipPath id="c"><rect x="10" y="10" width="40" height="30"/></clipPath></defs>'


def kinds(drawing) -> list[str]:
    return [n.kind for n in drawing.notices]


def test_size_and_units():
    assert (read("").width, read("").height) == (100, 50)
    line = '<path d="M 0 0 L 10 0" style="stroke: #000000; stroke-width: 2"/>'
    px = read_svg(svg(line, 'width="200" height="100" viewBox="0 0 100 50"'))
    assert (px.width, px.height) == (150, 75)
    assert px.parts[0].subpaths[0].points()[-1] == pytest.approx((15, 0))
    assert px.parts[0].stroke.width == pytest.approx(3)


def test_path_place_color_and_line():
    (part,) = read(
        '<g id="line2d_1" transform="translate(10 5)"><path d="M 1 2 L 3 4" style="fill: none; stroke: #1f77b4; '
        'stroke-width: 1.5; stroke-linecap: square; stroke-dasharray: 5.55,2.4; stroke-opacity: 0.5; opacity: 0.5"/></g>'
    ).parts
    assert part.name == "line2d_1"
    assert part.subpaths[0].points() == [(11, 7), (13, 9)]
    assert part.fill is None
    s = part.stroke
    assert (s.paint.color, s.paint.opacity, s.width, s.cap, s.join, s.dash) == ("#1F77B4", 0.25, 1.5, "square", "round", (5.55, 2.4))


def test_line_without_a_fill_setting_has_no_fill():
    """目盛りの線には fill が書かれていない。SVG の決まりでは黒の塗りだが、広さが無いので見えない。"""
    (part,) = read('<path d="M 0 0 L 0 3.5" style="stroke: #000000"/>').parts
    assert part.fill is None


def test_use_takes_its_place_and_color():
    drawing = read(
        '<defs><path id="m" d="M 0 -1 L 1 1 L -1 1 z"/></defs>'
        '<g id="PathCollection_1"><use xlink:href="#m" x="20" y="30" style="fill: #ff0000"/><use xlink:href="#m" x="40" y="30"/></g>'
    )
    assert [p.subpaths[0].start for p in drawing.parts] == [(20, 29), (40, 29)]
    assert [p.fill.color for p in drawing.parts] == ["#FF0000", "#000000"]


def test_clip_cuts_fill_and_drops_what_is_outside():
    drawing = read(
        f'{FRAME}<g clip-path="url(#c)"><path d="M 0 20 L 20 20 L 20 30 L 0 30 z" style="fill: #00ff00"/>'
        '<path d="M 0 0 L 5 0 L 5 5 z"/></g>'
    )
    (part,) = drawing.parts
    assert sorted(set(part.subpaths[0].points())) == [(10, 20), (10, 30), (20, 20), (20, 30)]
    assert drawing.notices == ()


def test_image_is_flipped_to_the_way_it_is_seen():
    red, blue = (255, 0, 0), (0, 0, 255)
    data = png_uri([[red], [blue]])
    (part,) = read(f'<image xlink:href="{data}" transform="scale(1 -1) translate(0 -20)" x="5" y="4" width="8" height="10"/>').parts
    assert isinstance(part, ImagePart)
    assert part.box == pytest.approx((5, 6, 13, 16))
    image = open_png(part.png)
    assert [image.getpixel((0, y))[:3] for y in (0, 1)] == [blue, red]


def test_image_cut_by_a_curve_is_clear_outside_it():
    """段階0の崩れ: グラデーションの塗りが、曲線の外まで塗られた。"""
    drawing = read(
        '<defs><clipPath id="c"><path d="M 0 0 L 40 0 L 0 40 z"/></clipPath></defs>'
        f'<g clip-path="url(#c)"><image xlink:href="{png_uri([[(255, 0, 0)]])}" x="0" y="0" width="40" height="40"/></g>'
    )
    (part,) = drawing.parts
    image = open_png(part.png)
    w, h = image.size
    assert part.box == pytest.approx((0, 0, 40, 40))
    assert image.getpixel((w // 4, h // 4)) == (255, 0, 0, 255)
    assert image.getpixel((w * 3 // 4, h * 3 // 4))[3] == 0
    covered = sum(v * n for v, n in enumerate(image.getchannel("A").histogram())) / 255 / (w * h)
    assert covered == pytest.approx(0.5, abs=0.01)


def test_image_cut_by_the_frame_keeps_the_right_part():
    red, blue = (255, 0, 0), (0, 0, 255)
    data = png_uri([[red, blue]])
    (part,) = read(f'{FRAME}<g clip-path="url(#c)"><image xlink:href="{data}" x="0" y="0" width="40" height="50"/></g>').parts
    assert part.box == pytest.approx((10, 10, 40, 40))
    image = open_png(part.png)
    assert image.getpixel((image.width // 3 - 3, 0))[:3] == red
    assert image.getpixel((image.width // 3 + 3, 0))[:3] == blue


def test_text_and_its_format():
    (part,) = read(
        """<g id="text_1"><text style="font-size: 10px; font-family: 'DejaVu Sans', 'Verdana', sans-serif; text-anchor: end;"""
        """ font-weight: 700; fill: #333333" x="30" y="20" transform="rotate(-90 30 20)">a &lt; b</text></g>"""
    ).parts
    assert isinstance(part, TextPart)
    assert (part.text, part.anchor, part.name) == ("a < b", "end", "text_1")
    assert part.origin == pytest.approx((30, 20))
    assert part.angle == pytest.approx(-90)
    (span,) = part.spans
    assert (span.size, span.fonts, span.bold, span.italic, span.paint.color) == (10, ("DejaVu Sans", "Verdana"), True, False, "#333333")


def test_math_keeps_heights_and_the_bar_of_a_root():
    """段階0の崩れ: √ の横棒が消えた。"""
    (part,) = read(
        """<g id="text_1"><g transform="translate(20 40) scale(2)"><text>
        <tspan x="0" y="-1" style="font-size: 10px; font-family: 'A'">1</tspan>
        <tspan x="6" y="-5" style="font-size: 7px; font-family: 'A'">2</tspan>
        <tspan x="12 18" y="-1" style="font-size: 10px; font-style: oblique; font-family: 'A'">√xy</tspan>
        </text><rect x="18" y="-11" width="12" height="0.5"/></g></g>"""
    ).parts
    assert part.origin == pytest.approx((20, 38))
    assert [(s.text, s.x, s.rise, s.size) for s in part.spans] == [("1", 0, 0, 20), ("2", 12, 8, 14), ("√", 24, 0, 20), ("xy", 36, 0, 20)]
    assert part.spans[2].italic
    (rule,) = part.rules
    assert (rule.left, rule.right, rule.top, rule.bottom) == (36, 60, 20, 19)


def test_unknown_things_are_told_and_the_rest_is_kept():
    drawing = read(
        '<circle cx="1" cy="1" r="1"/><path d="M 0 0 L 9 9" style="stroke: #000000; mix-blend-mode: multiply"/>'
        '<path d="M 0 0 A 1 1 0 0 0 3 3"/><path d="M 0 0 L 9 0 L 9 9 z" style="fill: url(#h)" mask="url(#m)"/>'
        '<image xlink:href="https://example.com/a.png" width="1" height="1"/><use xlink:href="#none"/><rect width="5" height="5" rx="1"/>'
    )
    assert len(drawing.parts) == 2
    told = " ".join(n.message for n in drawing.notices)
    for word in ("circle", "mix-blend-mode", "読めない部品", "模様", "mask", "埋め込みでない画像", "指す先の無い", "rx"):
        assert word in told


def test_one_broken_part_does_not_take_its_neighbours_along():
    drawing = read(
        '<g id="g"><text transform="bad" x="1" y="1"><tspan x="0" y="0">a</tspan></text><rect x="1" y="1" width="2" height="2"/>'
        '<path d="M 0 0 L 9 0 L 9 9 z"/></g>'
    )
    assert [type(p) for p in drawing.parts] == [PathPart]
    assert kinds(drawing) == ["broken"]


def test_a_reference_to_itself_ends():
    drawing = read('<g id="a"><use xlink:href="#a"/></g>')
    assert drawing.parts == () and kinds(drawing) == ["broken"]


def test_outlined_text_and_odd_clips_are_told():
    outlined = read('<defs><path id="A-1" d="M 0 0 L 5 0 L 5 5 z"/></defs><g id="text_1"><g><use xlink:href="#A-1"/></g></g>')
    assert kinds(outlined) == ["outline"] and len(outlined.parts) == 1
    round_clip = read(
        '<defs><clipPath id="c"><path d="M 0 5 L 5 0 L 10 5 L 5 10 z"/></clipPath></defs>'
        '<path clip-path="url(#c)" d="M 0 0 L 30 0 L 30 30 z"/><path clip-path="url(#none)" d="M 0 0 L 3 0 L 3 3 z"/>'
    )
    assert kinds(round_clip) == ["clip", "clip"]


def test_same_notice_is_counted():
    (notice,) = read('<circle r="1"/><circle r="2"/>').notices
    assert notice.count == 2


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"not xml",
        b"<svg xmlns='http://www.w3.org/2000/svg' width='10' height='10'><g></svg>",
        b"<html/>",
        b"<svg xmlns='http://www.w3.org/2000/svg'/>",
        b"<svg xmlns='http://www.w3.org/2000/svg' width='0' height='10'/>",
        b"<svg xmlns='http://www.w3.org/2000/svg' width='100%' height='10' viewBox='0 0 1'/>",
        b"<!DOCTYPE svg [<!ENTITY a 'aaaa'>]><svg xmlns='http://www.w3.org/2000/svg' width='10' height='10' id='&a;'/>",
    ],
)
def test_broken_svg_has_its_own_error(data):
    with pytest.raises(SvgReadError) as e:
        read_svg(data)
    assert "SVG" in str(e.value)
