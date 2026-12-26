"""画像を読む・見た目を変える。測った値を、黙って変えないこと。"""

from __future__ import annotations

import io
from dataclasses import replace

import pytest
from PIL import Image

from folica.model import image_data
from folica.model.document import ImageFile, Picture
from folica.model.image_data import DEEP_NOTE, FIRST_NOTE, ImageError, bare_png, color_at, make_image_file, read_image, shown_image


def saved(image: Image.Image, kind: str = "PNG", **options) -> bytes:
    out = io.BytesIO()
    image.save(out, kind, **options)
    return out.getvalue()


def ramp(mode: str = "RGB") -> Image.Image:
    image = Image.new("RGB", (32, 8))
    image.putdata([(x * 8, y * 30, (x * y) % 256) for y in range(8) for x in range(32)])
    return image.convert(mode)


def picture(image: Image.Image, **values) -> Picture:
    file, _notes = make_image_file("a.png", saved(image))
    return Picture("i", "a", 0.0, 0.0, float(file.px_w), float(file.px_h), file, **values)


@pytest.mark.parametrize(("mode", "kind"), [("RGB", "PNG"), ("RGB", "TIFF"), ("L", "TIFF"), ("P", "PNG"), ("1", "TIFF"), ("RGBA", "PNG")])
def test_pixels_are_read_as_they_are(mode: str, kind: str) -> None:
    image = ramp(mode)
    got, notes = read_image(saved(image, kind))
    assert not notes and got.convert("RGB").tobytes() == image.convert("RGB").tobytes()


@pytest.mark.parametrize("mode", ["I;16", "I", "F"])
def test_deep_gray_is_stretched_evenly_and_told(mode: str) -> None:
    values = [1000, 1100, 2000, 3000]
    image = Image.new(mode, (4, 1))
    image.putdata(values)
    got, notes = read_image(saved(image, "TIFF"))
    assert notes == (DEEP_NOTE,)
    assert [p[0] for p in got.getdata()] == pytest.approx([(v - 1000) * 255 / 2000 for v in values], abs=0.51)


def test_flat_deep_gray_does_not_fail() -> None:
    assert read_image(saved(Image.new("I;16", (4, 4), 700), "TIFF"))[0].size == (4, 4)


def test_only_the_first_of_many_is_used_and_told() -> None:
    first = ramp()
    data = saved(first, "TIFF", save_all=True, append_images=[Image.new("RGB", (32, 8), "red")])
    got, notes = read_image(data)
    assert notes == (FIRST_NOTE,) and got.tobytes() == first.tobytes()


def test_photo_is_turned_the_right_way_up() -> None:
    exif = Image.Exif()
    exif[0x0112] = 6
    file, _notes = make_image_file("写真.jpg", saved(ramp(), "JPEG", exif=exif))
    assert (file.px_w, file.px_h) == (8, 32)


@pytest.mark.parametrize("data", [
    b"", b"not an image", saved(ramp())[:60], saved(ramp(), "BMP"), saved(ramp("CMYK"), "TIFF"), saved(ramp(), "TIFF")[:100],
], ids=["空", "文字", "途中まで", "別の形", "印刷用の色", "途中までのTIFF"])
def test_unreadable_files_are_refused_with_a_reason(data: bytes) -> None:
    with pytest.raises(ImageError) as caught:
        read_image(data)
    assert "ください" in str(caught.value)


def test_too_many_pixels_are_refused(monkeypatch) -> None:
    monkeypatch.setattr(image_data, "MAX_PIXELS", 100)
    with pytest.raises(ImageError, match="大きすぎ"):
        read_image(saved(ramp()))


def test_contents_that_differ_from_the_record_are_refused() -> None:
    file = ImageFile("a.png", saved(ramp()), 31, 8)
    with pytest.raises(ImageError):
        shown_image(Picture("i", "a", 0.0, 0.0, 1.0, 1.0, file))


def test_untouched_picture_keeps_every_pixel() -> None:
    assert shown_image(picture(ramp())).tobytes() == ramp().tobytes()
    assert shown_image(picture(ramp(), crop=(3, 1, 20, 7))).tobytes() == ramp().crop((3, 1, 20, 7)).tobytes()


def test_brightness_acts_the_same_everywhere_and_does_not_touch_the_original() -> None:
    item = picture(Image.new("RGB", (4, 1)))
    gray = picture(ramp("L").convert("RGB"), brightness=20.0, contrast=30.0)
    before, after = ramp("L").getdata(), [p[0] for p in shown_image(gray).getdata()]
    table: dict[int, set[int]] = {}
    for old, new in zip(before, after, strict=True):
        table.setdefault(old, set()).add(new)
    assert all(len(v) == 1 for v in table.values()), "同じ値は、どこにあっても同じ値になる"
    ordered = [min(table[k]) for k in sorted(table)]
    assert ordered == sorted(ordered), "明るさの順は入れ替わらない"
    assert shown_image(replace(gray, brightness=0.0, contrast=0.0)).tobytes() == ramp("L").convert("RGB").tobytes()
    assert shown_image(item).getpixel((0, 0)) == (0, 0, 0)


def test_clearing_a_color_leaves_the_rest() -> None:
    image = Image.new("RGB", (3, 1))
    image.putdata([(255, 255, 255), (250, 252, 255), (20, 90, 120)])
    item = picture(image, clear_color="#FFFFFF", clear_range=10.0, brightness=10.0)
    pixels = list(shown_image(item).getdata())
    assert [p[3] for p in pixels] == [0, 0, 255]
    assert color_at(item.image, 2, 0) == "#145A78" and color_at(item.image, 99, -5) == "#145A78"


def test_transparent_places_stay_transparent() -> None:
    image = Image.new("RGBA", (2, 1))
    image.putdata([(0, 0, 0, 0), (0, 0, 0, 255)])
    assert [p[3] for p in shown_image(picture(image, clear_color="#FF0000", brightness=5.0)).getdata()] == [0, 255]


def test_bare_png_has_only_pixels() -> None:
    image = ramp()
    image.info.update(dpi=(72, 72), comment="秘密")
    assert not Image.open(io.BytesIO(bare_png(image))).info
