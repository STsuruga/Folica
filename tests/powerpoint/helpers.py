"""手書きの小さな SVG と、幅の決まった作り物の書体。"""

import base64
import io

from PIL import Image

from folica.powerpoint.parts import Drawing
from folica.powerpoint.svg_reader import read_svg


def svg(body: str, size: str = 'width="100pt" height="50pt" viewBox="0 0 100 50"') -> bytes:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" {size}>'
        f'<defs><style type="text/css">*{{stroke-linejoin: round; stroke-linecap: butt}}</style></defs>{body}</svg>'
    ).encode()


def read(body: str) -> Drawing:
    return read_svg(svg(body))


def png_uri(rows: list[list[tuple[int, ...]]]) -> str:
    image = Image.new("RGBA", (len(rows[0]), len(rows)))
    image.putdata([(*c, 255)[:4] for row in rows for c in row])
    out = io.BytesIO()
    image.save(out, "PNG")
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()


def open_png(data: bytes) -> Image.Image:
    return Image.open(io.BytesIO(data)).convert("RGBA")


class FakeFace:
    """どの文字も幅 0.5、基準線は上から 0.9。√ の形は、幅 0.4・高さ 0.8。"""

    ascent, descent = 0.9, 0.3
    up, down = 0.75, 0.25

    def __init__(self, missing: str = ""):
        self.missing = missing

    def has(self, char: str) -> bool:
        return char not in self.missing

    def width(self, _char: str) -> float:
        return 0.5

    def ink(self, _char: str) -> tuple[float, float, float, float]:
        return 0.0, 0.8, 0.4, 0.0


class FakeBook:
    def __init__(self, **faces: FakeFace):
        self.faces = {name.replace("_", " "): face for name, face in faces.items()} or {"Arial": FakeFace()}

    def face(self, family: str, _bold: bool = False, _italic: bool = False) -> FakeFace | None:
        return self.faces.get(family)

    def choose(self, wanted: tuple[str, ...], char: str, _italic: bool = False) -> str:
        there = [name for name in (*wanted, *self.faces) if name in self.faces]
        return next((name for name in there if self.faces[name].has(char)), there[0])
