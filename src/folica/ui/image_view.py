"""画像を見ながら、残す所や消す色を決める画面。"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QWidget

from folica.model.document import ImageFile, Picture
from folica.model.image_data import color_at, original
from folica.model.picture import Crop, crop_of
from folica.ui.canvas.picture_item import to_qimage

from .powerpoint_dialog import PlainDialog, small_label

_AREA = QSize(640, 440)
_MARGIN = 10
_GRAB_PX = 9.0
_FRAME = "#1E88E5"


class _ImageArea(QWidget):
    """画像全体を、枠に入る大きさで見せる。座標は、元の画像の画素で扱う。"""

    def __init__(self, file: ImageFile) -> None:
        super().__init__()
        self.setFixedSize(_AREA)
        self._file = file
        self._scale = min((_AREA.width() - 2 * _MARGIN) / file.px_w, (_AREA.height() - 2 * _MARGIN) / file.px_h)
        wide, high = file.px_w * self._scale, file.px_h * self._scale
        self._place = QRectF((_AREA.width() - wide) / 2, (_AREA.height() - high) / 2, wide, high)
        dense = min(1.0, self._scale * 2)  # 細かい画面でも、ぼけないように
        small = original(file).resize((max(1, round(file.px_w * dense)), max(1, round(file.px_h * dense)))) if dense < 1 else original(file)
        self._shown: QImage = to_qimage(small)

    def to_pixel(self, pos: QPointF) -> tuple[float, float]:
        return (pos.x() - self._place.x()) / self._scale, (pos.y() - self._place.y()) / self._scale

    def to_view(self, x: float, y: float) -> QPointF:
        return QPointF(self._place.x() + x * self._scale, self._place.y() + y * self._scale)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.fillRect(self.rect(), QColor("#8A9198"))
        painter.drawImage(self._place, self._shown)
        self.draw_over(painter)

    def draw_over(self, painter: QPainter) -> None:
        pass


class CropArea(_ImageArea):
    changed = Signal()

    def __init__(self, file: ImageFile, crop: Crop) -> None:
        super().__init__(file)
        self.crop = crop
        self._drag: tuple[str, tuple[float, float], Crop] | None = None
        self.setMouseTracking(True)

    def set_crop(self, crop: Crop) -> None:
        self.crop = crop
        self.changed.emit()
        self.update()

    def _frame(self) -> QRectF:
        left, top, right, bottom = self.crop
        return QRectF(self.to_view(left, top), self.to_view(right, bottom))

    def _part_at(self, pos: QPointF) -> str:
        """つかんだ所。辺と角は n・s・e・w、中は move、外は空。"""
        frame = self._frame()
        if not frame.adjusted(-_GRAB_PX, -_GRAB_PX, _GRAB_PX, _GRAB_PX).contains(pos):
            return ""
        up, down = abs(pos.y() - frame.top()), abs(pos.y() - frame.bottom())
        west, east = abs(pos.x() - frame.left()), abs(pos.x() - frame.right())
        part = ("n" if up <= down else "s") if min(up, down) <= _GRAB_PX else ""
        part += ("w" if west <= east else "e") if min(west, east) <= _GRAB_PX else ""
        return part or "move"

    def mousePressEvent(self, event: QMouseEvent) -> None:
        part = self._part_at(event.position())
        if event.button() == Qt.MouseButton.LeftButton and part:
            self._drag = (part, self.to_pixel(event.position()), self.crop)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag is None:
            shapes = {
                "": Qt.CursorShape.ArrowCursor, "move": Qt.CursorShape.SizeAllCursor, "n": Qt.CursorShape.SizeVerCursor,
                "s": Qt.CursorShape.SizeVerCursor, "e": Qt.CursorShape.SizeHorCursor, "w": Qt.CursorShape.SizeHorCursor,
                "nw": Qt.CursorShape.SizeFDiagCursor, "se": Qt.CursorShape.SizeFDiagCursor,
                "ne": Qt.CursorShape.SizeBDiagCursor, "sw": Qt.CursorShape.SizeBDiagCursor,
            }
            self.setCursor(shapes[self._part_at(event.position())])
            return
        part, start, (left, top, right, bottom) = self._drag
        now = self.to_pixel(event.position())
        dx, dy = round(now[0] - start[0]), round(now[1] - start[1])
        wide, high = self._file.px_w, self._file.px_h
        if part == "move":
            dx, dy = min(max(dx, -left), wide - right), min(max(dy, -top), high - bottom)
            left, right, top, bottom = left + dx, right + dx, top + dy, bottom + dy
        if "w" in part:
            left = min(max(left + dx, 0), right - 1)
        if "e" in part and part != "move":
            right = max(min(right + dx, wide), left + 1)
        if "n" in part:
            top = min(max(top + dy, 0), bottom - 1)
        if "s" in part:
            bottom = max(min(bottom + dy, high), top + 1)
        self.set_crop((left, top, right, bottom))

    def mouseReleaseEvent(self, _event: QMouseEvent) -> None:
        self._drag = None

    def draw_over(self, painter: QPainter) -> None:
        frame, place = self._frame(), self._place
        shade = QColor(0, 0, 0, 130)
        for dark in (
            QRectF(place.left(), place.top(), place.width(), frame.top() - place.top()),
            QRectF(place.left(), frame.bottom(), place.width(), place.bottom() - frame.bottom()),
            QRectF(place.left(), frame.top(), frame.left() - place.left(), frame.height()),
            QRectF(frame.right(), frame.top(), place.right() - frame.right(), frame.height()),
        ):
            painter.fillRect(dark, shade)
        painter.setPen(QPen(QColor(_FRAME), 2))
        painter.drawRect(frame)
        for x in (frame.left(), frame.center().x(), frame.right()):
            for y in (frame.top(), frame.center().y(), frame.bottom()):
                if QPointF(x, y) != frame.center():
                    painter.fillRect(QRectF(x - 4, y - 4, 8, 8), QColor(_FRAME))


class ColorArea(_ImageArea):
    picked = Signal(str)

    def __init__(self, file: ImageFile) -> None:
        super().__init__(file)
        self.setCursor(Qt.CursorShape.CrossCursor)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._place.contains(event.position()):
            x, y = self.to_pixel(event.position())
            self.picked.emit(color_at(self._file, int(x), int(y)))


class CropDialog(PlainDialog):
    def __init__(self, picture: Picture, parent: QWidget | None = None) -> None:
        super().__init__("切り抜く", parent)
        file = picture.image
        self.add_heading("残す所を決めてください")
        self.body.addWidget(small_label("枠の辺や角を引きます。元の画像は残るので、後から範囲を変えられます。"))
        self.area = CropArea(file, crop_of(picture))
        self.body.addWidget(self.area)
        row = QHBoxLayout()
        self.size_label = small_label("")
        self.whole_button = self._button("全体に戻す", "action", lambda: self.area.set_crop((0, 0, file.px_w, file.px_h)))
        row.addWidget(self.size_label, stretch=1)
        row.addWidget(self.whole_button)
        self.body.addLayout(row)
        self.area.changed.connect(self._show_size)
        self._show_size()
        self.add_buttons("切り抜く")

    def _show_size(self) -> None:
        left, top, right, bottom = self.area.crop
        self.size_label.setText(f"残す所: {right - left} × {bottom - top} 画素")


class PickColorDialog(PlainDialog):
    def __init__(self, picture: Picture, parent: QWidget | None = None) -> None:
        super().__init__("消す色を選ぶ", parent)
        self.color = picture.clear_color
        self.add_heading("消したい色の所を押してください")
        self.body.addWidget(small_label("この色に近い所が、画像の全体で透明になります。"))
        self.area = ColorArea(picture.image)
        self.body.addWidget(self.area)
        self.swatch = QLabel()
        self.swatch.setFixedHeight(22)
        self.body.addWidget(self.swatch)
        self.area.picked.connect(self._pick)
        self.add_buttons("この色にする")
        self._pick(self.color)

    def _pick(self, color: str | None) -> None:
        self.color = color
        self.ok_button.setEnabled(color is not None)
        self.swatch.setStyleSheet(f"background: {color}; border: 1px solid #737C84; border-radius: 4px;" if color else "")


def ask_crop(parent: QWidget | None, picture: Picture) -> Crop | None:
    dialog = CropDialog(picture, parent)
    accepted = dialog.exec() == QDialog.DialogCode.Accepted
    dialog.deleteLater()
    return dialog.area.crop if accepted else None


def ask_color(parent: QWidget | None, picture: Picture) -> str | None:
    dialog = PickColorDialog(picture, parent)
    accepted = dialog.exec() == QDialog.DialogCode.Accepted
    dialog.deleteLater()
    return dialog.color if accepted else None
