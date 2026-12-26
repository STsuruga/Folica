"""ZoomBar と ZoomPopup の配置・対数つまみ・±1.25倍・ポップアップ選択・入力・配色を検証する。"""

from __future__ import annotations

import math

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLineEdit, QWidget

from folica.ui.canvas.view import MAX_ZOOM, MIN_ZOOM
from folica.ui.theme import get_palette
from folica.ui.zoom_bar import ZOOM_PRESETS, ZoomBar, ZoomPopup


def _make_hosted_bar(*, pos: QPoint | None = None, frameless: bool = False) -> tuple[QWidget, ZoomBar]:
    flags = Qt.WindowType.FramelessWindowHint if frameless else Qt.WindowType.Widget
    host = QWidget(None, flags)
    layout = QHBoxLayout(host)
    layout.setContentsMargins(0, 0, 0, 0)
    bar = ZoomBar(host)
    layout.addWidget(bar)
    host.adjustSize()
    if pos is not None:
        host.move(pos)
    else:
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            host.move(avail.x() + avail.width() // 2, avail.y() + avail.height() - host.height() - 40)
    host.show()
    QApplication.processEvents()
    return host, bar


def test_zoom_bar_structure_sizes_roles_focus_and_cursor(qapp) -> None:
    _host, bar = _make_hosted_bar()

    assert isinstance(bar, QWidget)
    assert bar.objectName() == "zoomBar"
    assert bar.fit_button.text() == "全体"
    assert bar.slider.width() == 128
    assert bar.percent_button.width() == 52
    assert "text-align: right" in bar.percent_button.styleSheet()

    controls = (bar.fit_button, bar.minus_button, bar.slider, bar.plus_button, bar.percent_button)
    xs = [w.geometry().x() for w in controls]
    assert xs == sorted(xs)
    for w in controls:
        assert w.height() == 24
        assert w.focusPolicy() == Qt.FocusPolicy.TabFocus
        assert w.cursor().shape() == Qt.CursorShape.PointingHandCursor

    assert bar.minus_button.property("role") == "icon"
    assert bar.plus_button.property("role") == "icon"


def test_set_zoom_updates_display_without_emitting_signals(qapp) -> None:
    _host, bar = _make_hosted_bar()
    zoom_calls: list[float] = []
    fit_calls: list[bool] = []
    bar.zoom_requested.connect(zoom_calls.append)
    bar.fit_requested.connect(lambda: fit_calls.append(True))

    bar.set_zoom(0.664, fitted=False)
    assert bar.percent_button.text() == "66%"
    bar.set_zoom(2.0, fitted=True)
    assert bar.percent_button.text() == "200%"
    bar.set_zoom(MIN_ZOOM)
    assert bar.percent_button.text() == f"{round(MIN_ZOOM * 100)}%"
    assert bar.slider.value() == bar.slider.minimum()
    bar.set_zoom(MAX_ZOOM)
    assert bar.percent_button.text() == f"{round(MAX_ZOOM * 100)}%"
    assert bar.slider.value() == bar.slider.maximum()
    bar.set_zoom(math.nan)
    assert bar.percent_button.text() == f"{round(MAX_ZOOM * 100)}%"

    assert zoom_calls == []
    assert fit_calls == []


def test_fit_minus_plus_buttons_emit_expected_signals_and_clamp(qapp) -> None:
    _host, bar = _make_hosted_bar()
    zoom_calls: list[float] = []
    fit_calls: list[bool] = []
    bar.zoom_requested.connect(zoom_calls.append)
    bar.fit_requested.connect(lambda: fit_calls.append(True))

    QTest.mouseClick(bar.fit_button, Qt.MouseButton.LeftButton)
    assert len(fit_calls) == 1
    assert zoom_calls == []

    bar.set_zoom(1.0)
    QTest.mouseClick(bar.plus_button, Qt.MouseButton.LeftButton)
    assert zoom_calls[-1] == pytest.approx(1.25)

    QTest.mouseClick(bar.minus_button, Qt.MouseButton.LeftButton)
    assert zoom_calls[-1] == pytest.approx(1.0 / 1.25)

    bar.set_zoom(MAX_ZOOM * 0.95)
    QTest.mouseClick(bar.plus_button, Qt.MouseButton.LeftButton)
    assert zoom_calls[-1] == pytest.approx(MAX_ZOOM)

    bar.set_zoom(MIN_ZOOM * 1.05)
    QTest.mouseClick(bar.minus_button, Qt.MouseButton.LeftButton)
    assert zoom_calls[-1] == pytest.approx(MIN_ZOOM)


def test_slider_is_logarithmic_and_emits_zoom_requested(qapp) -> None:
    _host, bar = _make_hosted_bar()
    zoom_calls: list[float] = []
    bar.zoom_requested.connect(zoom_calls.append)

    positions: dict[float, int] = {}
    for z in (0.5, 1.0, 2.0, 4.0):
        bar.set_zoom(z)
        positions[z] = bar.slider.value()

    # 同じ倍率比 (×2) に対してつまみの移動量が等しい(対数スケール)
    d1 = positions[1.0] - positions[0.5]
    d2 = positions[2.0] - positions[1.0]
    d3 = positions[4.0] - positions[2.0]
    assert d1 > 0
    assert abs(d1 - d2) <= 1
    assert abs(d2 - d3) <= 1
    # 100% が端ではなく中央付近にある
    ratio_100 = (positions[1.0] - bar.slider.minimum()) / (bar.slider.maximum() - bar.slider.minimum())
    assert 0.35 <= ratio_100 <= 0.65

    # つまみ操作で zoom_requested が発火する
    bar.slider.setValue(positions[2.0])
    assert len(zoom_calls) == 1
    assert zoom_calls[0] == pytest.approx(2.0, rel=1e-2)


def test_percent_button_opens_popup_above_right_aligned_and_clamped_to_screen(qapp) -> None:
    _host, bar = _make_hosted_bar()
    bar.set_zoom(1.0, fitted=False)

    QTest.mouseClick(bar.percent_button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()

    popup = bar.popup
    assert isinstance(popup, ZoomPopup)
    assert isinstance(popup, QFrame)
    assert popup.objectName() == "zoomPopup"
    assert popup.windowType() == Qt.WindowType.Popup
    assert not bool(popup.windowFlags() & Qt.WindowType.WindowTitleHint)
    assert popup.isVisible()

    btn_tl = bar.percent_button.mapToGlobal(QPoint(0, 0))
    btn_right = btn_tl.x() + bar.percent_button.width()
    popup_geo = popup.geometry()
    assert popup_geo.x() + popup_geo.width() == btn_right
    assert popup_geo.y() + popup_geo.height() <= btn_tl.y()

    screen = QGuiApplication.screenAt(btn_tl) or QGuiApplication.primaryScreen()
    assert screen is not None
    avail = screen.availableGeometry()
    assert avail.contains(popup_geo)
    popup.close()

    # 画面左上端ギリギリに置いても画面外にはみ出さない
    _edge_host, edge_bar = _make_hosted_bar(pos=QPoint(avail.x(), avail.y()), frameless=True)
    QTest.mouseClick(edge_bar.percent_button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert edge_bar.popup.isVisible()
    assert avail.contains(edge_bar.popup.geometry())
    edge_bar.popup.close()


def test_popup_choice_can_be_taken_with_enter(qapp) -> None:
    _host, bar = _make_hosted_bar()
    asked: list[float] = []
    bar.zoom_requested.connect(asked.append)
    QTest.mouseClick(bar.percent_button, Qt.MouseButton.LeftButton)
    choice = bar.popup.preset_buttons[200]
    choice.setFocus()
    QTest.keyClick(choice, Qt.Key.Key_Return)
    assert asked == [2.0] and not bar.popup.isVisible()


def test_popup_choices_active_state_and_selection(qapp) -> None:
    _host, bar = _make_hosted_bar()
    zoom_calls: list[float] = []
    fit_calls: list[bool] = []
    bar.zoom_requested.connect(zoom_calls.append)
    bar.fit_requested.connect(lambda: fit_calls.append(True))

    # 倍率 100%(fit でない)で開く
    bar.set_zoom(1.0, fitted=False)
    QTest.mouseClick(bar.percent_button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()

    popup = bar.popup
    assert tuple(popup.preset_buttons.keys()) == ZOOM_PRESETS == (400, 200, 100, 66, 50, 33)
    assert popup.fit_button.text() == "全体に合わせる"
    assert popup.fit_button.property("role") == "zoomChoice"
    assert popup.fit_button.property("active") is False
    for pct, btn in popup.preset_buttons.items():
        assert btn.text() == f"{pct}%"
        assert btn.property("role") == "zoomChoice"
        assert btn.property("active") is (pct == 100)

    # 入力欄に今の数が入って選ばれている
    assert isinstance(popup.input_edit, QLineEdit)
    assert popup.input_edit.objectName() == "zoomInput"
    assert popup.input_edit.text() == "100"
    assert popup.input_edit.selectedText() == "100"

    # 200% を押すと zoom_requested(2.0) が出て閉じる
    QTest.mouseClick(popup.preset_buttons[200], Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert not popup.isVisible()
    assert zoom_calls == [pytest.approx(2.0)]

    # fitted=True で開くと「全体に合わせる」だけ active
    bar.set_zoom(0.85, fitted=True)
    QTest.mouseClick(bar.percent_button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert popup.fit_button.property("active") is True
    assert all(btn.property("active") is False for btn in popup.preset_buttons.values())
    assert popup.input_edit.text() == "85"
    assert popup.input_edit.selectedText() == "85"

    QTest.mouseClick(popup.fit_button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert not popup.isVisible()
    assert len(fit_calls) == 1


@pytest.mark.parametrize(
    ("raw_text", "expected_zoom"),
    [
        ("150", 1.5),
        ("150%", 1.5),
        ("２００", 2.0),
        ("６６％", 0.66),
        (" １２５．５％ ", 1.255),
        ("5", MIN_ZOOM),
        ("0", MIN_ZOOM),
        ("-20%", MIN_ZOOM),
        ("2000", MAX_ZOOM),
        ("９９９９％", MAX_ZOOM),
    ],
)
def test_popup_input_accepts_fullwidth_percent_and_clamps_bounds(qapp, raw_text: str, expected_zoom: float) -> None:
    _host, bar = _make_hosted_bar()
    zoom_calls: list[float] = []
    bar.zoom_requested.connect(zoom_calls.append)

    bar.set_zoom(1.0)
    QTest.mouseClick(bar.percent_button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()

    popup = bar.popup
    popup.input_edit.setText(raw_text)
    QTest.keyClick(popup.input_edit, Qt.Key.Key_Return)
    QApplication.processEvents()

    assert not popup.isVisible()
    assert len(zoom_calls) == 1
    assert zoom_calls[0] == pytest.approx(expected_zoom)


@pytest.mark.parametrize("bad_text", ["abc", "", "   ", "%", "100%%", "12a"])
def test_popup_invalid_input_sets_error_stays_open_and_escape_closes(qapp, bad_text: str) -> None:
    _host, bar = _make_hosted_bar()
    zoom_calls: list[float] = []
    bar.zoom_requested.connect(zoom_calls.append)

    bar.set_zoom(1.0)
    QTest.mouseClick(bar.percent_button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()

    popup = bar.popup
    popup.input_edit.setText(bad_text)
    QTest.keyClick(popup.input_edit, Qt.Key.Key_Return)
    QApplication.processEvents()

    assert zoom_calls == []
    assert popup.isVisible()
    assert popup.input_edit.property("error") is True

    # Esc で閉じる
    QTest.keyClick(popup.input_edit, Qt.Key.Key_Escape)
    QApplication.processEvents()
    assert not popup.isVisible()
    assert zoom_calls == []

    # 開き直すとエラー表示が消えている
    QTest.mouseClick(bar.percent_button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert popup.input_edit.property("error") is False
    popup.close()


def test_zoom_bar_update_icons_regenerates_minus_and_plus_icons(qapp) -> None:
    _host, bar = _make_hosted_bar()

    bar.update_icons(get_palette("light"))
    assert not bar.minus_button.icon().isNull()
    assert not bar.plus_button.icon().isNull()
    light_minus = bar.minus_button.icon().pixmap(16, 16).toImage()
    light_plus = bar.plus_button.icon().pixmap(16, 16).toImage()

    bar.update_icons(get_palette("dark"))
    dark_minus = bar.minus_button.icon().pixmap(16, 16).toImage()
    dark_plus = bar.plus_button.icon().pixmap(16, 16).toImage()

    assert light_minus != dark_minus
    assert light_plus != dark_plus
