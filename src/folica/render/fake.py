"""仮のグラフの絵を非同期に描くレンダラー(たたき台用)。"""

from __future__ import annotations

import hashlib
import math

from PySide6.QtCore import QBuffer, QIODevice, QObject, QPointF, QRectF, Qt, QTimerEvent
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QPen

from folica.model.geometry import PT_TO_MM
from folica.render.base import GraphRenderer, RenderRequest, RenderResult

FAKE_RENDER_DPI = 300.0
PX_PER_MM_300DPI = FAKE_RENDER_DPI / 25.4
# 拡大してもぼけない 300 dpi を基本としつつ、極端に大きなグラフでメモリを食いすぎない上限を設ける。
MAX_IMAGE_SIDE_PX = 4096
DEFAULT_DELAY_MS = 200
_FONT_BASE_PX = 100

_PALETTE: tuple[tuple[str, str], ...] = (
    ("#1F77B4", "#D62728"),
    ("#0F4C5C", "#E07A5F"),
    ("#2A9D8F", "#264653"),
    ("#1F77B4", "#FF7F0E"),
    ("#4E79A7", "#E15759"),
    ("#2E7D32", "#C62828"),
)


def fake_graph_frame(width_mm: float, height_mm: float, font_pt: float | None) -> tuple[float, float, float, float]:
    """仮のグラフの軸の枠(左, 上, 幅, 高さ、グラフ左上からの mm)を計算する。"""
    u = (font_pt if font_pt is not None else 8.0) * PT_TO_MM
    left = 4.3 * u
    top = 0.8 * u
    right_margin = 0.8 * u
    bottom_margin = 3.4 * u
    frame_w = max(5.0, width_mm - (left + right_margin))
    frame_h = max(5.0, height_mm - (top + bottom_margin))
    if left + frame_w > width_mm:
        left = max(0.0, min(left, width_mm * 0.25))
        frame_w = max(0.5, width_mm - left - min(right_margin, width_mm * 0.1))
    if top + frame_h > height_mm:
        top = max(0.0, min(top, height_mm * 0.1))
        frame_h = max(0.5, height_mm - top - min(bottom_margin, height_mm * 0.2))
    return (left, top, frame_w, frame_h)


def compute_image_pixel_size(
    width_mm: float,
    height_mm: float,
    *,
    dpi: float = FAKE_RENDER_DPI,
    max_side_px: int = MAX_IMAGE_SIDE_PX,
) -> tuple[int, int, float]:
    """mm 寸法から出力画像の (px 幅, px 高さ, 実効 dpi) を返す。長辺は max_side_px 以下に抑える。"""
    px_per_mm = dpi / 25.4
    raw_w = width_mm * px_per_mm
    raw_h = height_mm * px_per_mm
    longest = max(raw_w, raw_h, 1.0)
    scale = min(1.0, max_side_px / longest)
    px_w = max(1, min(max_side_px, round(raw_w * scale)))
    px_h = max(1, min(max_side_px, round(raw_h * scale)))
    return (px_w, px_h, dpi * scale)


def _make_scaled_font(family: str) -> QFont:
    font = QFont(family)
    font.setPixelSize(_FONT_BASE_PX)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return font


def _draw_scaled_text(
    painter: QPainter,
    font: QFont,
    font_mm: float,
    x_mm: float,
    y_mm: float,
    text: str,
    *,
    align: str = "center",
    rotate_deg: float = 0.0,
) -> None:
    if font_mm <= 0.0:
        return
    scale = font_mm / _FONT_BASE_PX
    fm = QFontMetricsF(font)
    text_w = fm.horizontalAdvance(text) * scale
    ascent = fm.ascent() * scale
    descent = fm.descent() * scale
    painter.save()
    painter.setFont(font)
    painter.translate(x_mm, y_mm)
    if rotate_deg != 0.0:
        painter.rotate(rotate_deg)
    if align == "center":
        dx = -text_w / 2.0
    elif align == "right":
        dx = -text_w
    else:
        dx = 0.0
    dy = (ascent - descent) / 2.0
    painter.translate(dx, dy)
    painter.scale(scale, scale)
    painter.drawText(QPointF(0.0, 0.0), text)
    painter.restore()


def render_fake_graph(request: RenderRequest) -> RenderResult:
    """RenderRequest から仮のグラフ PNG(300 dpi 基準)と軸の枠を生成する。"""
    w_mm, h_mm = request.width, request.height
    if not (math.isfinite(w_mm) and math.isfinite(h_mm) and w_mm > 0.0 and h_mm > 0.0):
        raise ValueError("グラフの幅と高さは 0 より大きい有限の値にしてください。")
    if request.font_pt is not None and (not math.isfinite(request.font_pt) or request.font_pt <= 0.0):
        raise ValueError("グラフの文字の大きさは 0 より大きい有限の値にしてください。")

    px_w, px_h, effective_dpi = compute_image_pixel_size(w_mm, h_mm)
    image = QImage(px_w, px_h, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor("#FFFFFF"))
    dpm = round(effective_dpi / 0.0254)
    image.setDotsPerMeterX(dpm)
    image.setDotsPerMeterY(dpm)

    frame = fake_graph_frame(w_mm, h_mm, request.font_pt)
    fx, fy, fw, fh = frame
    f_rect = QRectF(fx, fy, fw, fh)

    digest = hashlib.sha256(request.project.id.encode("utf-8")).digest()
    c1, c2 = _PALETTE[digest[0] % len(_PALETTE)]
    phase = (digest[1] / 255.0) * math.tau
    freq = 1.5 + (digest[2] % 3) * 0.5

    font_pt = request.font_pt if request.font_pt is not None else 8.0
    u = font_pt * PT_TO_MM
    font = _make_scaled_font(request.font or "Arial")

    painter = QPainter(image)
    try:
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.TextAntialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
        )
        # 描画座標は mm(0..w_mm, 0..h_mm)にそろえる。
        painter.scale(px_w / w_mm, px_h / h_mm)

        border_pen = QPen(QColor("#D0D7DE"))
        border_pen.setWidthF(0.4 * PT_TO_MM)
        painter.setPen(border_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(QRectF(0.0, 0.0, w_mm, h_mm))

        # 枠の中に 2 本の sin 曲線を描く。
        painter.save()
        painter.setClipRect(f_rect)
        for color, amp, shift, bias in ((c1, 0.36, 0.0, 0.52), (c2, 0.24, 0.9, 0.48)):
            path = QPainterPath()
            for idx in range(121):
                t = idx / 120.0
                val = bias + amp * math.sin(t * math.tau * freq + phase + shift)
                pt = QPointF(fx + t * fw, fy + (1.0 - max(0.04, min(0.96, val))) * fh)
                if idx == 0:
                    path.moveTo(pt)
                else:
                    path.lineTo(pt)
            curve_pen = QPen(QColor(color))
            curve_pen.setWidthF(1.3 * PT_TO_MM)
            curve_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            curve_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(curve_pen)
            painter.drawPath(path)
        painter.restore()

        axis_pen = QPen(QColor("#111111"))
        axis_pen.setWidthF(0.8 * PT_TO_MM)
        painter.setPen(axis_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(f_rect)

        tick_len = min(max(0.5, 0.35 * u), max(0.5, min(fw, fh) * 0.12))
        painter.setPen(axis_pen)
        for i, label in enumerate(("0", "0.5", "1.0")):
            tx = fx + fw * (i / 2.0)
            painter.drawLine(QPointF(tx, fy + fh), QPointF(tx, fy + fh + tick_len))
            _draw_scaled_text(painter, font, u, tx, fy + fh + 1.15 * u, label, align="center")

        for i, label in enumerate(("-1", "0", "1")):
            ty = fy + fh - fh * (0.08 + 0.84 * (i / 2.0))
            painter.drawLine(QPointF(fx, ty), QPointF(fx - tick_len, ty))
            _draw_scaled_text(painter, font, u, fx - 0.55 * u, ty, label, align="right")

        _draw_scaled_text(painter, font, u, fx + fw / 2.0, fy + fh + 2.45 * u, "X (a.u.)", align="center")
        _draw_scaled_text(painter, font, u, max(0.7 * u, fx - 3.1 * u), fy + fh / 2.0, "Y (a.u.)", align="center", rotate_deg=-90.0)
    finally:
        painter.end()

    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    ok = image.save(buf, "PNG")
    buf.close()
    if not ok:
        raise RuntimeError("仮のグラフを PNG に変換できませんでした。")
    return RenderResult(request=request, image=bytes(buf.data()), pdf=None, frames=(frame,))


class FakeRenderer(GraphRenderer):
    """指定時間(既定 0.2 秒)後に仮のグラフの絵を返すレンダラー。"""

    def __init__(self, *, delay_ms: int = DEFAULT_DELAY_MS, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._delay_ms = max(0, int(delay_ms))
        self._waiting: dict[int, RenderRequest] = {}

    def request(self, request: RenderRequest) -> None:
        """すぐ戻り、delay_ms ミリ秒後に仮の絵を描いて rendered を送る。"""
        for timer_id in [t for t, waiting in self._waiting.items() if waiting.item_id == request.item_id]:
            self._forget(timer_id)
        # QTimer を部品ごとに作って片づけると、この部品が先に消えたときにプロセスごと落ちる
        self._waiting[self.startTimer(self._delay_ms)] = request

    def cancel_all(self) -> None:
        """待っている頼みをすべて取りやめる。"""
        for timer_id in list(self._waiting):
            self._forget(timer_id)

    def _forget(self, timer_id: int) -> RenderRequest | None:
        self.killTimer(timer_id)
        return self._waiting.pop(timer_id, None)

    def timerEvent(self, event: QTimerEvent) -> None:
        request = self._forget(event.timerId())
        if request is None:
            return
        try:
            result = render_fake_graph(request)
        except Exception as exc:
            self.failed.emit(request, str(exc))
            return
        self.rendered.emit(result)
