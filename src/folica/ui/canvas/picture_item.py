"""画像の要素を描く。画面では縮めた写しを、書き出しでは全部の画素を使う。"""

from __future__ import annotations

from collections import OrderedDict

from PIL import Image
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPaintEngine, QPainter, QPen

from folica.model.document import Picture
from folica.model.image_data import ImageError, shown_image

_FILES = (QPaintEngine.Type.Pdf, QPaintEngine.Type.SVG)
_CACHE_BYTES = 400_000_000
_levels: OrderedDict[tuple, list[QImage]] = OrderedDict()  # 見た目ごとに、元の大きさ・半分・その半分…


def to_qimage(image: Image.Image) -> QImage:
    alpha = image.mode == "RGBA"
    kind = QImage.Format.Format_RGBA8888 if alpha else QImage.Format.Format_RGB888
    return QImage(image.tobytes(), image.width, image.height, image.width * (4 if alpha else 3), kind).copy()


def _for_screen(picture: Picture, wanted_px: float) -> QImage:
    key = (picture.image, picture.crop, picture.brightness, picture.contrast, picture.clear_color, picture.clear_range)
    levels = _levels.get(key)
    if levels is None:
        full = to_qimage(shown_image(picture))
        kind = QImage.Format.Format_ARGB32_Premultiplied if full.hasAlphaChannel() else QImage.Format.Format_RGB32
        levels = _levels[key] = [full.convertToFormat(kind)]
        while len(_levels) > 1 and sum(i.sizeInBytes() for kept in _levels.values() for i in kept) > _CACHE_BYTES:
            _levels.popitem(last=False)
    _levels.move_to_end(key)
    index = 0
    while levels[index].width() >= 2 * wanted_px and min(levels[index].width(), levels[index].height()) >= 2:
        if index + 1 == len(levels):
            size = levels[index].size() / 2
            levels.append(levels[index].scaled(
                max(1, size.width()), max(1, size.height()), Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation))
        index += 1
    return levels[index]


def draw_picture(painter: QPainter, item: Picture) -> None:
    """画面なら、読めない画像は枠と文で知らせる。書き出しなら ImageError。"""
    rect = QRectF(item.x, item.y, item.w, item.h)
    painter.save()
    try:
        if painter.paintEngine().type() in _FILES:
            # 何も言わないと、Qt は PDF の画像を JPEG にして、画素の値を変える
            painter.setRenderHint(QPainter.RenderHint.LosslessImageRendering)
            painter.drawImage(rect, to_qimage(shown_image(item)))
            return
        try:
            transform = painter.deviceTransform()
            image = _for_screen(item, item.w * abs(transform.m11()))
        except ImageError:
            _draw_unreadable(painter, rect)
            return
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(rect, image)
    finally:
        painter.restore()


def _draw_unreadable(painter: QPainter, rect: QRectF) -> None:
    from folica.ui.canvas.graph_item import _draw_centered_label

    pen = QPen(QColor("#B93A30"))
    pen.setCosmetic(True)
    painter.fillRect(rect, QColor("#FFFFFF"))
    painter.setPen(pen)
    painter.drawRect(rect)
    _draw_centered_label(painter, rect, "画像を読めません", "#B93A30")
