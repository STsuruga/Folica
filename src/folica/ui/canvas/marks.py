"""図の上に重ねる印(選択の枠、点、案内の線)の色・太さ・大きさ。図より目立たないように、ここでまとめて決める。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QGraphicsLineItem, QGraphicsPathItem, QGraphicsRectItem, QStyleOptionGraphicsItem, QWidget

SELECTION_COLOR = "#6C9BEA"
GUIDE_COLOR = "#E58DB4"
BASIS_COLOR = "#D49A5B"
MARGIN_COLOR = "#B9CDEC"
# 札は白い文字を載せるので、線より濃くする
GUIDE_BADGE_COLOR = "#C2477F"
BASIS_BADGE_COLOR = "#A8651F"
LINE_PX = 1.0
BASIS_LINE_PX = 1.5
SQUARE_PX = 6.0
ROUND_PX = 7.0


def mark_pen(color: str, width_px: float = LINE_PX, *, dash: bool = False) -> QPen:
    pen = QPen(QColor(color))
    pen.setWidthF(width_px)
    pen.setCosmetic(True)
    if dash:
        pen.setStyle(Qt.PenStyle.DashLine)
    return pen


class CrispRectItem(QGraphicsRectItem):
    """縦横の線だけの枠。なめらかに描くと、細い線が2画素にまたがって太く見える。"""

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget | None = None) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        super().paint(painter, option, widget)


class CrispPathItem(QGraphicsPathItem):
    """小さな四角の集まり。"""

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget | None = None) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        super().paint(painter, option, widget)


class CrispLineItem(QGraphicsLineItem):
    """縦か横の線。"""

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget | None = None) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        super().paint(painter, option, widget)
