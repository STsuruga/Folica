from helpers import open_png, read

from folica.powerpoint.mesh import mesh_to_image
from folica.powerpoint.parts import ImagePart, PathPart


def cells(columns: int, rows: int, size: float = 5, step: float = 5) -> str:
    out = ""
    for j in range(rows):
        for i in range(columns):
            x, y, color = i * step, j * step, f"#{i * 20:02x}{j * 20:02x}80"
            out += (
                f'<path d="M {x} {y} L {x + size} {y} L {x + size} {y + size} L {x} {y + size} z" clip-path="url(#c)" '
                f'style="fill: {color}; stroke: {color}; stroke-width: 0.4"/>'
            )
    clip = '<defs><clipPath id="c"><rect x="2" y="2" width="96" height="46"/></clipPath></defs>'
    line = '<path d="M 0 0 L 50 50" style="fill: none; stroke: #000000"/>'
    return f'{clip}<g id="QuadMesh_1">{out}</g><g id="line2d_1">{line}</g>'


def test_fine_map_becomes_one_image_and_the_rest_stays():
    drawing = mesh_to_image(read(cells(10, 5)), limit=49)
    image, line = drawing.parts
    assert isinstance(image, ImagePart) and isinstance(line, PathPart)
    assert image.box == (2, 2, 50, 25)
    pixels = open_png(image.png)
    k = pixels.width / 48
    for i, j in ((0, 0), (3, 2), (9, 4)):
        assert pixels.getpixel((round((i * 5 + 3.5 - 2) * k), round((j * 5 + 3.5 - 2) * k))) == (i * 20, j * 20, 128, 255)
    assert [n.kind for n in drawing.notices] == ["mesh"]


def test_coarse_map_stays_editable():
    drawing = read(cells(10, 5))
    assert mesh_to_image(drawing, limit=50) == drawing


def test_many_separate_squares_are_not_a_map():
    drawing = read(cells(10, 5, size=3))
    assert mesh_to_image(drawing, limit=10) == drawing
