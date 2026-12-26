"""下の帯右端の拡大縮小バーと、倍率選択ポップアップ。"""

from __future__ import annotations

import math
import unicodedata

from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtGui import QGuiApplication, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .canvas.view import MAX_ZOOM, MIN_ZOOM
from .icons import load_icon
from .theme import ThemePalette, get_palette

ZOOM_PRESETS: tuple[int, ...] = (400, 200, 100, 66, 50, 33)
_ZOOM_STEP_FACTOR = 1.25
_SLIDER_MAX = 1000
_LOG_MIN = math.log(MIN_ZOOM)
_LOG_SPAN = math.log(MAX_ZOOM) - _LOG_MIN
_POPUP_GAP_PX = 4
_POPUP_WIDTH_PX = 192
_CONTROL_HEIGHT = 24
_ICON_SIZE = 16


def _clamp_zoom(zoom: float) -> float:
    return max(MIN_ZOOM, min(MAX_ZOOM, float(zoom)))


def _zoom_to_slider(zoom: float) -> int:
    clamped = _clamp_zoom(zoom)
    ratio = (math.log(clamped) - _LOG_MIN) / _LOG_SPAN
    return max(0, min(_SLIDER_MAX, round(ratio * _SLIDER_MAX)))


def _slider_to_zoom(value: int) -> float:
    ratio = max(0, min(_SLIDER_MAX, int(value))) / _SLIDER_MAX
    return _clamp_zoom(math.exp(_LOG_MIN + ratio * _LOG_SPAN))


def _parse_zoom_input(raw: str) -> float | None:
    """全角数字や末尾の % を含む倍率文字列を倍率(1.0 = 100%)へ変換する。不正なら None。"""
    text = unicodedata.normalize("NFKC", raw).strip()
    if text.endswith("%"):
        text = text[:-1].strip()
    if not text or "_" in text:
        return None
    text = text.replace("\u2212", "-")
    try:
        percent = float(text)
    except ValueError:
        return None
    if not math.isfinite(percent):
        return None
    return _clamp_zoom(percent / 100.0)


def _repolish(widget: QWidget) -> None:
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


class ZoomPopup(QFrame):
    """% ボタンの上に開く倍率一覧と数値入力のポップアップ。"""

    zoom_requested = Signal(float)
    fit_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("zoomPopup")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFixedWidth(_POPUP_WIDTH_PX)
        self._anchor: QWidget | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(4)

        self.fit_button = self._choice_button("全体に合わせる")
        self.fit_button.clicked.connect(self._on_fit_clicked)
        layout.addWidget(self.fit_button)

        self.preset_buttons: dict[int, QPushButton] = {}
        for pct in ZOOM_PRESETS:
            btn = self._choice_button(f"{pct}%")
            btn.clicked.connect(lambda _checked=False, p=pct: self._on_preset_clicked(p))
            self.preset_buttons[pct] = btn
            layout.addWidget(btn)

        divider = QFrame(self)
        divider.setFrameShape(QFrame.Shape.NoFrame)
        divider.setProperty("orientation", "horizontalDivider")
        divider.setFixedHeight(1)
        layout.addWidget(divider)

        input_row = QHBoxLayout()
        input_row.setContentsMargins(8, 4, 0, 0)
        input_row.setSpacing(8)
        label = QLabel("数で決める")
        label.setProperty("role", "fieldLabel")
        input_row.addWidget(label)

        self.input_edit = QLineEdit()
        self.input_edit.setObjectName("zoomInput")
        self.input_edit.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.input_edit.returnPressed.connect(self._commit_input)
        self.input_edit.textEdited.connect(lambda _text: self._set_error(False))
        input_row.addWidget(self.input_edit, stretch=1)

        percent_unit = QLabel("%")
        percent_unit.setProperty("role", "unitLabel")
        input_row.addWidget(percent_unit)
        layout.addLayout(input_row)

    def _choice_button(self, text: str) -> QPushButton:
        btn = QPushButton(text)
        btn.setProperty("role", "zoomChoice")
        btn.setProperty("active", False)
        btn.setFixedHeight(32)
        btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        return btn

    def _set_active(self, btn: QPushButton, active: bool) -> None:
        if bool(btn.property("active")) != active:
            btn.setProperty("active", active)
            _repolish(btn)

    def _set_error(self, has_error: bool) -> None:
        if bool(self.input_edit.property("error")) != has_error:
            self.input_edit.setProperty("error", has_error)
            _repolish(self.input_edit)

    def _on_fit_clicked(self) -> None:
        self.close()
        self.fit_requested.emit()

    def _on_preset_clicked(self, percent: int) -> None:
        self.close()
        self.zoom_requested.emit(_clamp_zoom(percent / 100.0))

    def _commit_input(self) -> None:
        parsed = _parse_zoom_input(self.input_edit.text())
        if parsed is None:
            self._set_error(True)
            return
        self._set_error(False)
        self.close()
        self.zoom_requested.emit(parsed)

    def open_for(self, zoom: float, *, fitted: bool, anchor: QWidget) -> None:
        """現在の倍率に合わせて中身を整え、anchor の右端にそろえて上に出す。"""
        percent = round(_clamp_zoom(zoom) * 100)
        self._set_active(self.fit_button, fitted)
        for pct, btn in self.preset_buttons.items():
            self._set_active(btn, (not fitted) and pct == percent)

        self._set_error(False)
        self.input_edit.setText(str(percent))

        self.ensurePolished()
        self.adjustSize()
        popup_w, popup_h = self.width(), self.height()
        self._anchor = anchor

        anchor_top_left = anchor.mapToGlobal(QPoint(0, 0))
        x = anchor_top_left.x() + anchor.width() - popup_w
        y = anchor_top_left.y() - popup_h - _POPUP_GAP_PX

        screen = QGuiApplication.screenAt(anchor_top_left) or anchor.screen() or QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            max_x = max(avail.x(), avail.x() + avail.width() - popup_w)
            max_y = max(avail.y(), avail.y() + avail.height() - popup_h)
            x = max(avail.x(), min(x, max_x))
            if y < avail.y():
                below_y = anchor_top_left.y() + anchor.height() + _POPUP_GAP_PX
                y = below_y if below_y + popup_h <= avail.y() + avail.height() else avail.y()
            y = max(avail.y(), min(y, max_y))

        self.move(x, y)
        self.show()
        self.activateWindow()
        self.input_edit.setFocus(Qt.FocusReason.PopupFocusReason)
        self.input_edit.selectAll()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        # 開いたボタンを押して閉じたとき、同じ押しでまた開かないように
        anchor = self._anchor
        on_anchor = anchor is not None and anchor.rect().contains(anchor.mapFromGlobal(event.globalPosition().toPoint()))
        self.setAttribute(Qt.WidgetAttribute.WA_NoMouseReplay, on_anchor)
        super().mousePressEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            event.accept()
            return
        chosen = self.focusWidget()
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and isinstance(chosen, QPushButton):
            event.accept()
            chosen.click()
            return
        super().keyPressEvent(event)


class ZoomBar(QWidget):
    """「全体」、−、対数つまみ、＋、% ボタンを並べた拡大縮小バー。"""

    zoom_requested = Signal(float)
    fit_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("zoomBar")
        self.setFixedHeight(_CONTROL_HEIGHT)

        self._zoom = 1.0
        self._fitted = False
        self._syncing = False

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        self.fit_button = QPushButton("全体")
        self.fit_button.setObjectName("zoomFitButton")
        self.fit_button.setFixedHeight(_CONTROL_HEIGHT)
        self.fit_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.fit_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fit_button.setToolTip("シート全体を表示 (Ctrl+0)")
        self.fit_button.clicked.connect(lambda _checked=False: self.fit_requested.emit())
        layout.addWidget(self.fit_button)

        self.minus_button = self._icon_button("縮小 (Ctrl+-)", self._on_minus_clicked, name="zoomMinusButton")
        layout.addWidget(self.minus_button)

        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setObjectName("zoomSlider")
        self.slider.setRange(0, _SLIDER_MAX)
        self.slider.setSingleStep(20)
        self.slider.setPageStep(100)
        self.slider.setFixedSize(128, _CONTROL_HEIGHT)
        self.slider.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.slider.setCursor(Qt.CursorShape.PointingHandCursor)
        self.slider.setToolTip("拡大率")
        self.slider.valueChanged.connect(self._on_slider_changed)
        layout.addWidget(self.slider)

        self.plus_button = self._icon_button("拡大 (Ctrl++)", self._on_plus_clicked, name="zoomPlusButton")
        layout.addWidget(self.plus_button)

        self.percent_button = QPushButton("100%")
        self.percent_button.setObjectName("zoomPercentButton")
        self.percent_button.setFixedSize(52, _CONTROL_HEIGHT)
        self.percent_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.percent_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.percent_button.setToolTip("倍率を選ぶ、数で決める")
        self.percent_button.setStyleSheet("text-align: right;")
        self.percent_button.clicked.connect(lambda _checked=False: self._toggle_popup())
        layout.addWidget(self.percent_button)

        self.popup = ZoomPopup(self)
        self.popup.zoom_requested.connect(self.zoom_requested.emit)
        self.popup.fit_requested.connect(self.fit_requested.emit)

        self.set_zoom(1.0, fitted=False)
        self.update_icons(get_palette("light"))

    def _icon_button(self, tip: str, on_click, *, name: str) -> QToolButton:
        button = QToolButton()
        button.setObjectName(name)
        button.setProperty("role", "icon")
        button.setFixedSize(_CONTROL_HEIGHT, _CONTROL_HEIGHT)
        button.setToolTip(tip)
        button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda _checked=False: on_click())
        return button

    def _on_minus_clicked(self) -> None:
        self.zoom_requested.emit(_clamp_zoom(self._zoom / _ZOOM_STEP_FACTOR))

    def _on_plus_clicked(self) -> None:
        self.zoom_requested.emit(_clamp_zoom(self._zoom * _ZOOM_STEP_FACTOR))

    def _on_slider_changed(self, value: int) -> None:
        if self._syncing:
            return
        self.zoom_requested.emit(_slider_to_zoom(value))

    def _toggle_popup(self) -> None:
        if self.popup.isVisible():
            self.popup.close()
            return
        self.popup.open_for(self._zoom, fitted=self._fitted, anchor=self.percent_button)

    def set_zoom(self, zoom: float, fitted: bool = False) -> None:
        """表示だけを合わせる。合図は出さない。"""
        if not math.isfinite(zoom):
            return
        clamped = _clamp_zoom(zoom)
        self._zoom = clamped
        self._fitted = bool(fitted)
        self.percent_button.setText(f"{round(clamped * 100)}%")
        self._syncing = True
        try:
            self.slider.setValue(_zoom_to_slider(clamped))
        finally:
            self._syncing = False

    def update_icons(self, palette: ThemePalette) -> None:
        """現在の配色に合わせて − と ＋ の絵を作り直す。"""
        for button, icon_name in ((self.minus_button, "minus"), (self.plus_button, "plus")):
            button.setIcon(load_icon(icon_name, size=_ICON_SIZE, color=palette.sub, disabled_color=palette.strong))
            button.setIconSize(QSize(_ICON_SIZE, _ICON_SIZE))
