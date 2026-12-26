"""画像の中身を読み、設定どおりの見た目にする。画面・書き出し・PowerPoint が同じものを使う(PySide6 に依存しない)。"""

from __future__ import annotations

import io
import threading
import warnings
from collections import OrderedDict
from pathlib import PurePath

from PIL import Image, ImageChops, ImageCms, ImageOps, UnidentifiedImageError

from folica.model.document import ImageFile, Picture

MAX_PIXELS = 80_000_000
FORMATS = ("PNG", "JPEG", "TIFF")
SUFFIXES = (".png", ".jpg", ".jpeg", ".tif", ".tiff")
DEEP_NOTE = "色の段階が多い画像なので、いちばん暗い所を黒、いちばん明るい所を白にして出しています。別の画像と明るさは比べられません。"
FIRST_NOTE = "何枚も入っている画像なので、最初の1枚だけを置きました。"
_SOFT = 12.0  # 背景と残す所の境目を、これだけの色の差でなめらかにつなぐ
_CACHE_PIXELS = 160_000_000


class ImageError(Exception):
    """画像を読めない。文は、そのまま画面に出せる。"""


def read_image(data: bytes) -> tuple[Image.Image, tuple[str, ...]]:
    """(8 ビットの RGB か RGBA, 知らせ)を返す。向きと色の規格は、ここで画面に合わせる。"""
    notes: list[str] = []
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            image = Image.open(io.BytesIO(data), formats=FORMATS)
            if image.width * image.height > MAX_PIXELS:
                raise ImageError(f"画像が大きすぎます({image.width} × {image.height} 画素)。小さくしてから置いてください。")
            if getattr(image, "n_frames", 1) > 1:
                notes.append(FIRST_NOTE)
            if image.mode == "CMYK":
                raise ImageError("印刷用の色(CMYK)の画像は、色が変わるので置けません。RGB の PNG にしてから置いてください。")
            image.load()
            profile = image.info.get("icc_profile")
            if image.mode.startswith(("I", "F")):
                image = _stretched(image)
                notes.append(DEEP_NOTE)
            else:
                image = image.convert("RGBA" if image.has_transparency_data else "RGB")
                image = _to_srgb(image, profile)
            return ImageOps.exif_transpose(image), tuple(notes)
    except UnidentifiedImageError as exc:
        raise ImageError("この形の画像は読めません。PNG・JPEG・TIFF にしてから置いてください。") from exc
    except MemoryError as exc:
        raise ImageError("メモリが足りないため、画像を読めませんでした。ほかのアプリを閉じてから、もう一度試してください。") from exc
    except (OSError, ValueError, SyntaxError, EOFError, TypeError, KeyError, Image.DecompressionBombError) as exc:
        raise ImageError("画像が壊れているか、読めない形です。PNG で保存し直してから置いてください。") from exc


def _stretched(image: Image.Image) -> Image.Image:
    """8 ビットに収まらない白黒の画像を、画像全体に同じ直線の式で 0〜255 に直す。"""
    flat = image.convert("F")
    low, high = flat.getextrema()
    if not (abs(low) < 1e30 and abs(high) < 1e30):  # 数でない値や無限大があると、明るさを決められない
        raise ValueError("明るさの範囲が決まらない")
    scale = 255.0 / (high - low) if high > low else 0.0
    out = flat.point(lambda v: v * scale + (0.5 - low * scale)).convert("L").convert("RGB")
    if (exif := image.getexif()):
        out.info["exif"] = exif.tobytes()
    return out


def _to_srgb(image: Image.Image, profile: bytes | None) -> Image.Image:
    if not profile:
        return image
    try:
        source = ImageCms.ImageCmsProfile(io.BytesIO(profile))
        if source.profile.xcolor_space.strip() != "RGB":
            return image
        info = dict(image.info)
        out = ImageCms.profileToProfile(image, source, ImageCms.createProfile("sRGB"), outputMode=image.mode)
        out.info.update(info)
        return out
    except (ImageCms.PyCMSError, OSError, ValueError):
        return image  # 色の規格が壊れていても、画素は読めている


def make_image_file(name: str, data: bytes) -> tuple[ImageFile, tuple[str, ...]]:
    """読めることを確かめてから、画像の中身を作る。"""
    image, notes = read_image(data)
    file = ImageFile(PurePath(name).name, data, image.width, image.height)
    _decoded.put(file, image)
    return file, notes


class _Decoded:
    """読んだ画像を少しだけ覚える。PowerPoint に渡すときは別の流れから呼ばれる。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._images: OrderedDict[ImageFile, Image.Image] = OrderedDict()

    def put(self, file: ImageFile, image: Image.Image) -> None:
        with self._lock:
            self._images[file] = image
            self._images.move_to_end(file)
            while len(self._images) > 1 and sum(i.width * i.height for i in self._images.values()) > _CACHE_PIXELS:
                self._images.popitem(last=False)

    def get(self, file: ImageFile) -> Image.Image:
        with self._lock:
            image = self._images.get(file)
            if image is not None:
                self._images.move_to_end(file)
                return image
        image, _notes = read_image(file.data)
        if image.size != (file.px_w, file.px_h):
            raise ImageError("画像の中身が、置いたときと違います。画像を置き直してください。")
        self.put(file, image)
        return image


_decoded = _Decoded()


def original(file: ImageFile) -> Image.Image:
    """手を加えていない画像。書き換えないこと。"""
    return _decoded.get(file)


def color_at(file: ImageFile, x: int, y: int) -> str:
    pixel = original(file).getpixel((min(max(x, 0), file.px_w - 1), min(max(y, 0), file.px_h - 1)))
    return "#{:02X}{:02X}{:02X}".format(*pixel[:3])


def shown_image(picture: Picture) -> Image.Image:
    """切り抜き・明るさ・背景を消した後の画像。画素は間引かず、足しもしない。"""
    image = original(picture.image)
    if picture.crop is not None:
        image = image.crop(picture.crop)
    alpha = image.getchannel("A") if image.mode == "RGBA" else None
    colors = image.convert("RGB")
    if picture.clear_color is not None:
        kept = _far_from(colors, picture.clear_color, picture.clear_range)
        alpha = kept if alpha is None else ImageChops.multiply(alpha, kept)
    if picture.brightness or picture.contrast:
        colors = colors.point(_curve(picture.brightness, picture.contrast) * 3)
    if alpha is None:
        return colors
    colors.putalpha(alpha)
    return colors


def _curve(brightness: float, contrast: float) -> list[int]:
    """画像全体に同じように効く、明るさの直線。"""
    slope = 2.0 ** (contrast / 50.0)
    return [round(min(255.0, max(0.0, (v - 127.5) * slope + 127.5 + brightness * 1.275))) for v in range(256)]


def _far_from(colors: Image.Image, color: str, reach: float) -> Image.Image:
    """選んだ色から遠いほど残す。差は、赤・緑・青のうちいちばん大きい差で測る。"""
    wanted = tuple(int(color[i : i + 2], 16) for i in (1, 3, 5))
    red, green, blue = ImageChops.difference(colors, Image.new("RGB", colors.size, wanted)).split()
    far = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    return far.point([round(min(255.0, max(0.0, (v - reach) * 255.0 / _SOFT))) for v in range(256)])


def bare_png(image: Image.Image) -> bytes:
    """画素だけの PNG。撮った日時・場所・装置の名前は入れない。"""
    bare = Image.frombytes(image.mode, image.size, image.tobytes())
    out = io.BytesIO()
    bare.save(out, "PNG")
    return out.getvalue()
