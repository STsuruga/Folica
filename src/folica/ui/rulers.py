"""キャンバスの上と左に mm 目盛りを表示する枠と定規部品。"""

from __future__ import annotations

import math

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QHoverEvent, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QFrame, QGridLayout, QWidget

from .canvas.view import PageCanvasView
from .theme import ThemePalette, get_palette

RULER_SIZE = 20
_MIN_MAJOR_PX = 46.0
_LABEL_PAD_PX = 64.0
_RULER_FONT_PX = 9


def tick_steps(px_per_mm: float) -> tuple[float, float]:
    """画面で 46 px 以上になる最小の主目盛り間隔と、その 1/5 の副目盛り間隔(mm)を返す。"""
    if not math.isfinite(px_per_mm) or px_per_mm <= 0.0:
        raise ValueError(f"px_per_mm は正の有限数にしてください: {px_per_mm}")
    decade = 1.0
    while True:
        for base in (1.0, 2.0, 5.0):
            major = base * decade
            if major * px_per_mm >= _MIN_MAJOR_PX:
                return major, major / 5.0
        next_decade = decade * 10.0
        if not math.isfinite(next_decade):
            return decade, decade / 5.0
        decade = next_decade


def format_tick_label(value: float) -> str:
    """目盛りの数字を、余分な末尾の 0 を付けずに整形する。"""
    if abs(value) < 1e-9:
        return "0"
    text = f"{value:.6f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def _ruler_font(base: QFont) -> QFont:
    font = QFont(base)
    font.setPixelSize(_RULER_FONT_PX)
    return font


class _RulerCorner(QWidget):
    """上と左の目盛りが交わる 20×20 px の角。単位「mm」を描く。"""

    def __init__(self, palette: ThemePalette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("rulerCorner")
        self.setFixedSize(RULER_SIZE, RULER_SIZE)
        self._palette = palette

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.fillRect(self.rect(), QColor(self._palette.surface))

        border_pen = QPen(QColor(self._palette.border), 1.0)
        painter.setPen(border_pen)
        painter.drawLine(RULER_SIZE - 1, 0, RULER_SIZE - 1, RULER_SIZE - 1)
        painter.drawLine(0, RULER_SIZE - 1, RULER_SIZE - 1, RULER_SIZE - 1)

        painter.setFont(_ruler_font(self.font()))
        painter.setPen(QPen(QColor(self._palette.sub)))
        painter.drawText(QRectF(0.0, 0.0, RULER_SIZE - 1.0, RULER_SIZE - 1.0), Qt.AlignmentFlag.AlignCenter, "mm")
        painter.end()


class _RulerBar(QWidget):
    """横(上)または縦(左)の mm 目盛り。描くたびに viewportTransform() から位置を求める。"""

    def __init__(
        self,
        view: PageCanvasView,
        orientation: Qt.Orientation,
        palette: ThemePalette,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._view = view
        self._orientation = orientation
        self._palette = palette
        self._cursor_vp_pos: float | None = None

        if orientation == Qt.Orientation.Horizontal:
            self.setObjectName("topRuler")
            self.setFixedHeight(RULER_SIZE)
        else:
            self.setObjectName("leftRuler")
            self.setFixedWidth(RULER_SIZE)

    @property
    def cursor_pos(self) -> float | None:
        """ビューポート上のカーソル位置(px)。外に出ているときは None。"""
        return self._cursor_vp_pos

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def set_cursor_pos(self, pos: float | None) -> None:
        if pos == self._cursor_vp_pos:
            return
        self._cursor_vp_pos = pos
        self.update()

    def _viewport_offset(self) -> float:
        viewport = self._view.viewport()
        frame = self.parentWidget()
        if frame is not None and frame.isAncestorOf(viewport):
            delta = viewport.mapTo(frame, QPoint(0, 0)) - self.mapTo(frame, QPoint(0, 0))
            return float(delta.x() if self._orientation == Qt.Orientation.Horizontal else delta.y())
        return 0.0

    def current_ticks(self) -> list[tuple[float, float, bool]]:
        """現在の viewportTransform() から (ルーラー上 px 位置, mm 値, 主目盛りか) を返す。"""
        transform = self._view.viewportTransform()
        horizontal = self._orientation == Qt.Orientation.Horizontal
        px_per_mm = transform.m11() if horizontal else transform.m22()
        if not math.isfinite(px_per_mm) or px_per_mm <= 0.0:
            return []

        length = float(self.width() if horizontal else self.height())
        if length <= 0.0:
            return []

        origin_px = (transform.dx() if horizontal else transform.dy()) + self._viewport_offset()
        major, minor = tick_steps(px_per_mm)
        mm_start = (-_LABEL_PAD_PX - origin_px) / px_per_mm
        mm_end = (length + _LABEL_PAD_PX - origin_px) / px_per_mm
        k_start = math.floor(mm_start / minor)
        k_end = math.ceil(mm_end / minor)

        ticks: list[tuple[float, float, bool]] = []
        for k in range(k_start, k_end + 1):
            is_major = (k % 5) == 0
            mm = (k // 5) * major if is_major else k * minor
            pos = origin_px + mm * px_per_mm
            ticks.append((pos, mm, is_major))
        return ticks

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.fillRect(self.rect(), QColor(self._palette.surface))

        horizontal = self._orientation == Qt.Orientation.Horizontal
        w, h = self.width(), self.height()

        border_pen = QPen(QColor(self._palette.border), 1.0)
        tick_pen = QPen(QColor(self._palette.muted), 1.0)
        text_pen = QPen(QColor(self._palette.sub))
        painter.setFont(_ruler_font(self.font()))

        for pos, mm, is_major in self.current_ticks():
            px = round(pos)
            start = 9 if is_major else 14
            if horizontal:
                if -1 <= px <= w:
                    painter.setPen(tick_pen)
                    painter.drawLine(px, start, px, h)
                if is_major:
                    painter.setPen(text_pen)
                    painter.drawText(QPointF(pos + 2.5, 9.5), format_tick_label(mm))
            else:
                if -1 <= px <= h:
                    painter.setPen(tick_pen)
                    painter.drawLine(start, px, w, px)
                if is_major:
                    painter.setPen(text_pen)
                    painter.save()
                    painter.translate(9.5, pos - 2.5)
                    painter.rotate(-90.0)
                    painter.drawText(QPointF(0.0, 0.0), format_tick_label(mm))
                    painter.restore()

        painter.setPen(border_pen)
        if horizontal:
            painter.drawLine(0, h - 1, w - 1, h - 1)
        else:
            painter.drawLine(w - 1, 0, w - 1, h - 1)

        if self._cursor_vp_pos is not None:
            cursor_px = round(self._cursor_vp_pos + self._viewport_offset())
            painter.setPen(QPen(QColor(self._palette.selection), 1.0))
            if horizontal and 0 <= cursor_px < w:
                painter.drawLine(cursor_px, 0, cursor_px, h)
            elif not horizontal and 0 <= cursor_px < h:
                painter.drawLine(0, cursor_px, w, cursor_px)

        painter.end()


class RulerFrame(QFrame):
    """左上の角・上目盛り・左目盛りと PageCanvasView をまとめる枠。"""

    def __init__(self, view: PageCanvasView, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("rulerFrame")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self._view = view
        self._palette = get_palette("light")

        self.corner = _RulerCorner(self._palette, self)
        self.top_ruler = _RulerBar(view, Qt.Orientation.Horizontal, self._palette, self)
        self.left_ruler = _RulerBar(view, Qt.Orientation.Vertical, self._palette, self)

        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setHorizontalSpacing(0)
        layout.setVerticalSpacing(0)
        layout.addWidget(self.corner, 0, 0)
        layout.addWidget(self.top_ruler, 0, 1)
        layout.addWidget(self.left_ruler, 1, 0)
        layout.addWidget(view, 1, 1)
        layout.setRowStretch(1, 1)
        layout.setColumnStretch(1, 1)

        view.zoom_changed.connect(self._redraw_rulers)
        hbar = view.horizontalScrollBar()
        vbar = view.verticalScrollBar()
        hbar.valueChanged.connect(self._redraw_rulers)
        hbar.rangeChanged.connect(self._redraw_rulers)
        vbar.valueChanged.connect(self._redraw_rulers)
        vbar.rangeChanged.connect(self._redraw_rulers)

        viewport = view.viewport()
        viewport.setMouseTracking(True)
        viewport.installEventFilter(self)

    @property
    def view(self) -> PageCanvasView:
        return self._view

    def _redraw_rulers(self, *_args: object) -> None:
        self.top_ruler.update()
        self.left_ruler.update()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._view.viewport():
            etype = event.type()
            if etype == QEvent.Type.Resize:
                self._redraw_rulers()
            elif etype in (QEvent.Type.MouseMove, QEvent.Type.HoverMove) and isinstance(event, (QMouseEvent, QHoverEvent)):
                pos = event.position()
                self.top_ruler.set_cursor_pos(float(pos.x()))
                self.left_ruler.set_cursor_pos(float(pos.y()))
            elif etype in (QEvent.Type.Leave, QEvent.Type.HoverLeave):
                self.top_ruler.set_cursor_pos(None)
                self.left_ruler.set_cursor_pos(None)
        return False

    def update_icons(self, palette: ThemePalette) -> None:
        """現在の配色に合わせて目盛りの色を替える。"""
        self._palette = palette
        self.corner.set_palette(palette)
        self.top_ruler.set_palette(palette)
        self.left_ruler.set_palette(palette)
