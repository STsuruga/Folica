"""画像の部品。切り抜きは、画像そのものを切って作る。"""

import base64
import binascii
import io
import math

from PIL import Image, ImageChops, ImageDraw

from folica.powerpoint.clip import Clip, Shape
from folica.powerpoint.geometry import Matrix, apply, bounds, polygon, signed_area
from folica.powerpoint.parts import Box, Point

EDGE_DPI = 300  # 切り口をなめらかに見せるための細かさ
MAX_SIDE = 4000  # 1辺の画素の上限
_SMOOTH = 4


def decode_data_uri(text: str) -> Image.Image:
    """埋め込まれた画像を読む。外のファイルやアドレスは読みに行かない。"""
    head, comma, body = text.partition(",")
    if not comma or not head.startswith("data:image/") or not head.endswith(";base64"):
        raise ValueError("埋め込みでない画像")
    try:
        image = Image.open(io.BytesIO(base64.b64decode("".join(body.split()), validate=True)))
        return image.convert("RGBA")
    except (binascii.Error, OSError, Image.DecompressionBombError) as e:
        raise ValueError("壊れた画像") from e


def place(image: Image.Image, x: float, y: float, w: float, h: float, m: Matrix) -> tuple[Image.Image, Box]:
    """変換を当てた後の向きと範囲。回したり傾けたりした画像は ValueError。"""
    if max(abs(m[1]), abs(m[2])) > 1e-6 * max(abs(m[0]), abs(m[3])) or w <= 0 or h <= 0:
        raise ValueError("傾いた画像")
    if m[0] < 0:
        image = image.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if m[3] < 0:
        image = image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    return image, bounds([apply(m, (x, y)), apply(m, (x + w, y + h))])


def cut(image: Image.Image, box: Box, clip: Clip) -> tuple[Image.Image, Box] | None:
    """切り抜きの内側だけの画像。何も残らなければ None。"""
    inner = clip.within(box)
    if inner.empty:
        return None
    if not clip.shapes and all(abs(a - b) < 0.01 for a, b in zip(inner.box, box, strict=True)):
        return image, box
    x0, y0, x1, y1 = inner.box
    per_x, per_y = image.width / (box[2] - box[0]), image.height / (box[3] - box[1])  # 元の画素の細かさ
    dense = min(max(per_x, per_y, EDGE_DPI / 72), MAX_SIDE / max(x1 - x0, y1 - y0))
    size = (max(1, math.ceil((x1 - x0) * dense)), max(1, math.ceil((y1 - y0) * dense)))
    step_x, step_y = (x1 - x0) / size[0] * per_x, (y1 - y0) / size[1] * per_y
    out = image.transform(
        size, Image.Transform.AFFINE, (step_x, 0, (x0 - box[0]) * per_x, 0, step_y, (y0 - box[1]) * per_y), Image.Resampling.NEAREST
    )
    for shape in clip.shapes:
        out.putalpha(ImageChops.multiply(out.getchannel("A"), _mask(shape, inner.box, size)))
    return out, inner.box


def _mask(shape: Shape, box: Box, size: tuple[int, int]) -> Image.Image:
    smooth = max(1, min(_SMOOTH, 8000 // max(size)))
    big = (size[0] * smooth, size[1] * smooth)
    kx, ky = big[0] / (box[2] - box[0]), big[1] / (box[3] - box[1])
    whole, turn = Image.new("L", big, 0), 0.0
    for subpath in shape.subpaths:
        points: list[Point] = [((x - box[0]) * kx, (y - box[1]) * ky) for x, y in polygon(subpath)]
        if len(points) < 3:
            continue
        one = Image.new("L", big, 0)
        ImageDraw.Draw(one).polygon(points, fill=255)
        area = signed_area(points)
        turn = turn or area
        if shape.even_odd:
            whole = ImageChops.difference(whole, one)
        elif area * turn < 0:  # 逆回りは穴
            whole = ImageChops.subtract(whole, one)
        else:
            whole = ImageChops.lighter(whole, one)
    return whole.resize(size, Image.Resampling.BOX)


def to_png(image: Image.Image) -> bytes:
    """画素だけを持つ PNG(元の画像に付いていた説明や日時は入れない)。"""
    bare = Image.frombytes(image.mode, image.size, image.tobytes())
    if bare.mode == "RGBA" and bare.getchannel("A").getextrema() == (255, 255):
        bare = bare.convert("RGB")
    out = io.BytesIO()
    bare.save(out, "PNG", optimize=False)
    return out.getvalue()
