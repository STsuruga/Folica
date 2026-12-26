"""グラフ要素の表示データ(GraphVisual)と描画関数(仮の絵の生成コードを持たない)。"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetricsF, QImage, QPainter, QPen

from folica.model.document import Graph

_PLACEHOLDER_BG = "#FFFFFF"
_PLACEHOLDER_BORDER = "#CBD0D5"
_PLACEHOLDER_TEXT = "#737C84"
_ERROR_COLOR = "#B93A30"
_NOTICE_COLOR = "#B45309"
_FONT_BASE_PX = 100


@dataclass(frozen=True)
class GraphVisual:
    """グラフ 1 つを描くために必要な表示状態(不変)。"""

    image: QImage | None = None
    token: int = 0
    pending: bool = False
    error: str | None = None
    notice: str | None = None  # 絵は出ているが、知らせること

    def same_appearance(self, other: GraphVisual | None) -> bool:
        """描画結果が同じ見た目になるか O(1) で判定する(items.py の shows() 用)。"""
        if other is None:
            return self.token == 0 and not self.pending and self.error is None and self.notice is None
        return (self.token, self.pending, self.error, self.notice) == (other.token, other.pending, other.error, other.notice)


def _cosmetic_pen(color: str, width_px: float = 1.0, *, dash: bool = False) -> QPen:
    pen = QPen(QColor(color))
    pen.setWidthF(width_px)
    pen.setCosmetic(True)
    if dash:
        pen.setStyle(Qt.PenStyle.DashLine)
    return pen


def _draw_centered_label(painter: QPainter, rect: QRectF, text: str, color: str, *, bold: bool = False) -> None:
    label_mm = min(3.4, rect.height() * 0.35, rect.width() / max(len(text), 1) * 0.85)
    if label_mm <= 0.1:
        return
    font = QFont("Yu Gothic UI")
    font.setPixelSize(_FONT_BASE_PX)
    font.setBold(bold)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    fm = QFontMetricsF(font)
    scale = label_mm / _FONT_BASE_PX
    tw = fm.horizontalAdvance(text) * scale
    dy = (fm.ascent() - fm.descent()) * scale / 2.0
    painter.save()
    painter.setFont(font)
    painter.setPen(QColor(color))
    painter.translate(rect.center().x() - tw / 2.0, rect.center().y() + dy)
    painter.scale(scale, scale)
    painter.drawText(QPointF(0.0, 0.0), text)
    painter.restore()


def _draw_badge(painter: QPainter, outer: QRectF, color: str) -> None:
    short_side = min(outer.width(), outer.height())
    if short_side <= 0.5:
        return
    radius = min(3.2, max(1.2, short_side * 0.14))
    margin = min(2.0, short_side * 0.08)
    cx = outer.right() - radius - margin
    cy = outer.top() + radius + margin
    badge_rect = QRectF(cx - radius, cy - radius, radius * 2.0, radius * 2.0)

    painter.save()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(QColor(color)))
    painter.drawEllipse(badge_rect)
    _draw_centered_label(painter, badge_rect, "!", "#FFFFFF", bold=True)
    painter.restore()


def draw_graph(painter: QPainter, item: Graph, visual: GraphVisual | None) -> None:
    """グラフの描画結果、または待機中/失敗の表示を描く。"""
    outer = QRectF(item.x, item.y, item.w, item.h)
    has_image = visual is not None and visual.image is not None and not visual.image.isNull()
    has_error = visual is not None and bool(visual.error)

    if has_image:
        assert visual is not None and visual.image is not None
        painter.drawImage(outer, visual.image)
    else:
        painter.fillRect(outer, QColor(_PLACEHOLDER_BG))
        painter.setPen(_cosmetic_pen(_ERROR_COLOR if has_error else _PLACEHOLDER_BORDER, 1.0, dash=not has_error))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(outer)
        if has_error:
            _draw_centered_label(painter, outer, "描けませんでした", _ERROR_COLOR)
        else:
            _draw_centered_label(painter, outer, "描いています", _PLACEHOLDER_TEXT)

    if has_error:
        _draw_badge(painter, outer, _ERROR_COLOR)
    elif visual is not None and visual.notice:
        _draw_badge(painter, outer, _NOTICE_COLOR)
