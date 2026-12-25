"""打っている文字の上に描く、カーソル・選んだ範囲・変換中の下線。文字そのものは描かない。"""

from __future__ import annotations

from collections.abc import Iterable

from PySide6.QtCore import QLineF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QGraphicsItem, QStyleOptionGraphicsItem, QWidget

_SELECTION_FILL = QColor(0x25, 0x63, 0xEB, 0x4D)
_CARET_PX = 1.6
_Z_VALUE = 1100.0  # 選択の枠より手前


def _pen(color: str, width_px: float) -> QPen:
    pen = QPen(QColor(color))
    pen.setWidthF(width_px)
    pen.setCosmetic(True)
    pen.setCapStyle(Qt.PenCapStyle.FlatCap)
    return pen


class TextMarksItem(QGraphicsItem):
    """場所は全部ページの mm。"""

    def __init__(self) -> None:
        super().__init__()
        self._caret: QRectF | None = None
        self._selection: tuple[QRectF, ...] = ()
        self._underlines: tuple[tuple[QLineF, float], ...] = ()
        self._color = "#111111"
        self._bounds = QRectF()
        self.setZValue(_Z_VALUE)
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)

    @property
    def caret(self) -> QRectF | None: return self._caret

    @property
    def selection(self) -> tuple[QRectF, ...]: return self._selection

    @property
    def underlines(self) -> tuple[tuple[QLineF, float], ...]: return self._underlines

    def set_marks(
        self, *, caret: QRectF | None, selection: Iterable[QRectF], underlines: Iterable[tuple[QLineF, float]], color: str,
    ) -> None:
        """underlines は (線, 太さ px)。"""
        self.prepareGeometryChange()
        self._caret, self._selection, self._underlines, self._color = caret, tuple(selection), tuple(underlines), color
        bounds = QRectF()
        for rect in (*self._selection, *((caret.adjusted(-0.01, 0.0, 0.01, 0.0),) if caret is not None else ())):
            bounds = bounds.united(rect)
        for line, _width in self._underlines:
            bounds = bounds.united(QRectF(line.p1(), line.p2()).normalized().adjusted(-0.01, -0.01, 0.01, 0.01))
        self._bounds = bounds.adjusted(-2.0, -2.0, 2.0, 2.0)
        self.update()

    def boundingRect(self) -> QRectF:
        return self._bounds

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget | None = None) -> None:
        for rect in self._selection:
            painter.fillRect(rect, _SELECTION_FILL)
        for line, width in self._underlines:
            painter.setPen(_pen(self._color, width))
            painter.drawLine(line)
        if self._caret is not None:
            painter.setPen(_pen(self._color, _CARET_PX))
            painter.drawLine(self._caret.topLeft(), self._caret.bottomLeft())
