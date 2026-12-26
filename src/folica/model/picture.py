"""画像の位置・切り抜き・スケールバーの計算(PySide6 に依存しない)。"""

from __future__ import annotations

from dataclasses import replace

from folica.model.document import Box, ImageFile, Page, Picture, RichText, Run, ScaleBar
from folica.model.geometry import PT_TO_MM, Rect

BAR_THICKNESS_MM = 1.0
BAR_MARGIN_MM = 2.0
CHANGED_NOTE = "背景を消しています。測定した画像なら、データを変えたことになります。論文に載せてよいか確かめてください。"

Crop = tuple[int, int, int, int]


def crop_of(picture: Picture) -> Crop:
    return picture.crop or (0, 0, picture.image.px_w, picture.image.px_h)


def initial_size(image: ImageFile, page: Page) -> tuple[float, float]:
    """縦横の比を保ち、ページに入る大きさ(mm)。"""
    wide, high = (150.0, 110.0) if page.kind == "slide" else (80.0, 80.0)
    scale = min(min(wide, page.width) / image.px_w, min(high, page.height) / image.px_h)
    return image.px_w * scale, image.px_h * scale


def with_crop(picture: Picture, crop: Crop) -> Picture:
    """残す所を変える。残した所は、ページの上で動かず、大きさも変わらない。"""
    left, top, right, bottom = crop
    if not (0 <= left < right <= picture.image.px_w and 0 <= top < bottom <= picture.image.px_h):
        raise ValueError("切り抜く範囲が、画像の外に出ています。")
    old = crop_of(picture)
    mm_x, mm_y = picture.w / (old[2] - old[0]), picture.h / (old[3] - old[1])
    whole = crop == (0, 0, picture.image.px_w, picture.image.px_h)
    return replace(
        picture, x=picture.x + (left - old[0]) * mm_x, y=picture.y + (top - old[1]) * mm_y,
        w=(right - left) * mm_x, h=(bottom - top) * mm_y, crop=None if whole else crop,
    )


def bar_length_mm(picture: Picture, bar: ScaleBar) -> float:
    left, _top, right, _bottom = crop_of(picture)
    return bar.length / bar.per_pixel / (right - left) * picture.w


def scale_bar_shapes(picture: Picture) -> tuple[Box, ...]:
    """棒と、その上の文字。画面でも PowerPoint でも、同じ図形として描く。"""
    bar = picture.bar
    if bar is None:
        return ()
    length = bar_length_mm(picture, bar)
    label = f"{bar.length:g} {bar.unit}"
    high = bar.font_pt * PT_TO_MM * 1.3
    wide = max(1, len(label)) * bar.font_pt * PT_TO_MM * 0.9  # 折り返さないように、広めに取る
    text_wide = wide * 0.7
    middle = picture.x + picture.w - BAR_MARGIN_MM - max(length, text_wide) / 2.0
    top = picture.y + picture.h - BAR_MARGIN_MM - BAR_THICKNESS_MM
    text = RichText(((Run(label),),), "Arial", bar.font_pt, bar.color, "center")
    return (
        Box(f"{picture.id}-bar", "スケールバー", "rect", middle - length / 2.0, top, length, BAR_THICKNESS_MM, fill=bar.color),
        Box(f"{picture.id}-label", "スケールバーの文字", "rect", middle - wide / 2.0, top - high, wide, high, text=text),
    )


def bar_fits(picture: Picture) -> bool:
    return picture.bar is None or bar_length_mm(picture, picture.bar) <= picture.w - 2 * BAR_MARGIN_MM


def visible_rect(picture: Picture) -> Rect:
    """スケールバーがはみ出した分も入れた範囲。"""
    rects = [Rect(picture.x, picture.y, picture.w, picture.h), *(Rect(b.x, b.y, b.w, b.h) for b in scale_bar_shapes(picture))]
    left, top = min(r.left for r in rects), min(r.top for r in rects)
    return Rect(left, top, max(r.right for r in rects) - left, max(r.bottom for r in rects) - top)
