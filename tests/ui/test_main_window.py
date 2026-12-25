"""MainWindow の基本レイアウト・表示切れ・配色切替・タブ切替・未実装案内を検証する。"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QLabel,
    QPushButton,
    QScrollArea,
    QToolButton,
    QWidget,
)

from folica.ui.main_window import MainWindow
from folica.ui.tools import TOOL_CLASSES, CanvasTool


def _make_shown_window(theme: str = "light") -> MainWindow:
    window = MainWindow(theme=theme)  # type: ignore[arg-type]
    window.resize(1280, 720)
    window.show()
    QApplication.processEvents()
    return window


def _rect_in_ancestor(widget: QWidget, ancestor: QWidget):
    top_left = widget.mapTo(ancestor, QPoint(0, 0))
    return top_left.x(), top_left.y(), top_left.x() + widget.width(), top_left.y() + widget.height()


def test_platform_is_not_offscreen(qapp) -> None:
    assert qapp.platformName().lower() != "offscreen"


def test_window_open_and_close(qapp) -> None:
    window = MainWindow()
    window.show()
    QApplication.processEvents()
    assert window.isVisible()
    assert window.close()
    QApplication.processEvents()
    assert not window.isVisible()


def test_initial_layout_regions_and_dimensions(qapp) -> None:
    window = _make_shown_window("light")
    assert window.width() == 1280
    assert window.height() == 720

    header = window.findChild(QFrame, "headerBar")
    tool_rail = window.findChild(QFrame, "toolRail")
    center = window.findChild(QFrame, "centerArea")
    inspector = window.findChild(QFrame, "inspectorPanel")
    status_bar = window.findChild(QFrame, "statusBarRow")

    assert header is not None and header.isVisible()
    assert tool_rail is not None and tool_rail.isVisible()
    assert center is not None and center.isVisible()
    assert inspector is not None and inspector.isVisible()
    assert status_bar is not None and status_bar.isVisible()

    assert header.height() == 48
    assert tool_rail.width() == 72
    assert inspector.width() == 300
    assert status_bar.height() == 26
    assert center.width() == 1280 - 72 - 300
    assert center.height() == 720 - 48 - 26


def test_header_buttons_are_not_clipped_or_overlapping(qapp) -> None:
    window = _make_shown_window("light")
    header = window.findChild(QFrame, "headerBar")
    assert header is not None

    for obj_name, expected_text in (
        ("swapButton", "スライドのグラフを入れ替える"),
        ("copyPptButton", "PowerPoint 用にコピー"),
        ("exportButton", "書き出す"),
    ):
        btn = header.findChild(QPushButton, obj_name)
        assert btn is not None and btn.isVisible()
        assert btn.text() == expected_text

    controls: list[QWidget] = [
        *header.findChildren(QPushButton),
        *header.findChildren(QToolButton),
    ]
    assert controls
    rects: list[tuple[str, tuple[int, int, int, int]]] = []
    for ctrl in controls:
        assert ctrl.isVisible(), f"{ctrl.objectName() or ctrl.text()} が非表示です"
        x1, y1, x2, y2 = _rect_in_ancestor(ctrl, header)
        label = ctrl.objectName() or ctrl.text() or ctrl.toolTip()
        assert x1 >= 0 and y1 >= 0, f"ヘッダー左上にはみ出しています: {label} ({x1}, {y1})"
        assert x2 <= header.width() and y2 <= header.height(), (
            f"ヘッダー右下にはみ出しています: {label} ({x2}, {y2}) > ({header.width()}, {header.height()})"
        )
        assert ctrl.width() >= ctrl.sizeHint().width(), (
            f"ヘッダーボタン幅が不足しています: {label} ({ctrl.width()} < {ctrl.sizeHint().width()})"
        )
        rects.append((label, (x1, y1, x2, y2)))

    for i, (name_a, (ax1, ay1, ax2, ay2)) in enumerate(rects):
        for name_b, (bx1, by1, bx2, by2) in rects[i + 1 :]:
            overlap = ax1 < bx2 and bx1 < ax2 and ay1 < by2 and by1 < ay2
            assert not overlap, f"ヘッダーボタンが重なっています: {name_a} と {name_b}"


def test_tool_rail_buttons_are_not_clipped(qapp) -> None:
    window = _make_shown_window("light")
    tool_rail = window.findChild(QFrame, "toolRail")
    scroll = window.findChild(QScrollArea, "toolRailScroll")
    assert tool_rail is not None and scroll is not None
    viewport = scroll.viewport()

    tool_buttons = [b for b in tool_rail.findChildren(QToolButton) if b.property("role") == "tool"]
    labels = [b.text() for b in tool_buttons]
    assert "ダイレクト" in labels
    assert len(tool_buttons) == 10

    for btn in tool_buttons:
        assert btn.isVisible()
        x1, _y1, x2, _y2 = _rect_in_ancestor(btn, viewport)
        assert x1 >= 0 and x2 <= viewport.width(), (
            f"左道具バーから横にはみ出しています: {btn.text()} ({x1}..{x2}, viewport幅={viewport.width()})"
        )
        text_width = btn.fontMetrics().horizontalAdvance(btn.text())
        assert btn.width() >= text_width + 4, (
            f"左道具バーの文言が切れる恐れがあります: {btn.text()} (width={btn.width()}, text={text_width})"
        )


def test_theme_toggle_updates_signal_labels_menu_and_keeps_page_white(qapp) -> None:
    window = _make_shown_window("light")
    emitted: list[str] = []
    window.theme_changed.connect(emitted.append)

    assert window.theme_name == "light"
    assert window.theme_toggle_button.text() == "暗い配色"
    assert not window._dark_theme_action.isChecked()

    QTest.mouseClick(window.theme_toggle_button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()

    assert emitted == ["dark"]
    assert window.theme_name == "dark"
    assert window.theme_toggle_button.text() == "明るい配色"
    assert window._dark_theme_action.isChecked()

    page = window.current_page
    view = window.canvas_view
    assert view.isVisible()
    vp = view.viewport()
    vp_img = vp.grab().toImage()
    center_px = view.mapFromScene(page.width / 2.0, page.height / 2.0)
    center_color = vp_img.pixelColor(center_px.x(), center_px.y())
    assert (center_color.red(), center_color.green(), center_color.blue()) == (255, 255, 255), (
        f"暗い配色時のページ背景が白ではありません: {center_color.name()}"
    )

    edge_color = vp_img.pixelColor(4, 4)
    expected_stage = QColor(window.palette_colors.surface2)
    assert edge_color.name().upper() == expected_stage.name().upper(), (
        f"暗い配色時のステージ余白が surface2 と異なります: {edge_color.name()} != {expected_stage.name()}"
    )

    QTest.mouseClick(window.theme_toggle_button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()

    assert emitted == ["dark", "light"]
    assert window.theme_name == "light"
    assert window.theme_toggle_button.text() == "暗い配色"
    assert not window._dark_theme_action.isChecked()


def test_inspector_tabs_switch_by_click(qapp) -> None:
    window = _make_shown_window("light")
    props_tab = window.findChild(QPushButton, "inspectorTabProps")
    layers_tab = window.findChild(QPushButton, "inspectorTabLayers")
    assert props_tab is not None and layers_tab is not None
    assert props_tab.isChecked()
    assert not layers_tab.isChecked()
    assert window._inspector_stack.currentIndex() == 0

    QTest.mouseClick(layers_tab, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert layers_tab.isChecked()
    assert not props_tab.isChecked()
    assert window._inspector_stack.currentIndex() == 1
    current_page = window._inspector_stack.currentWidget()
    heading = current_page.findChild(QLabel, "inspectorHeading")
    assert heading is not None and heading.text() == "重ね順"

    QTest.mouseClick(props_tab, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert props_tab.isChecked()
    assert not layers_tab.isChecked()
    assert window._inspector_stack.currentIndex() == 0
    current_page = window._inspector_stack.currentWidget()
    heading = current_page.findChild(QLabel, "inspectorHeading")
    assert heading is not None and heading.text() == f"{window.current_page.name}のページ"
    assert heading.text() == "論文用のページ"


@pytest.mark.parametrize(
    "selector",
    [
        ("push", "exportButton"),
        ("push", "copyPptButton"),
        ("push", "swapButton"),
        ("push", "numberButton"),
        ("tool_text", "ダイレクト"),
        ("tool_text", "グラフ"),
        ("tool_text", "画像"),
        ("tool_text", "部品集"),
        ("tool_tip", "左をそろえる"),
        ("tool_tip", "左右の間隔を同じにする"),
    ],
)
def test_unimplemented_buttons_show_not_implemented_notice(qapp, selector: tuple[str, str]) -> None:
    window = _make_shown_window("light")
    kind, key = selector
    target: QWidget | None = None
    if kind == "push":
        target = window.findChild(QPushButton, key)
    elif kind == "tool_text":
        target = next((b for b in window.findChildren(QToolButton) if b.text() == key), None)
    elif kind == "tool_tip":
        target = next((b for b in window.findChildren(QToolButton) if b.toolTip() == key), None)

    assert target is not None, f"対象ボタンが見つかりません: {selector}"
    QTest.mouseClick(target, Qt.MouseButton.LeftButton)
    QApplication.processEvents()

    assert window.toast_label.isVisible()
    assert "まだ作っていません" in window.toast_label.text()
    assert "まだ作っていません" in window.status_message_label.text()


def test_select_tool_is_active_by_default_and_shows_hint_on_click(qapp) -> None:
    window = _make_shown_window("light")
    select_btn = next((b for b in window.findChildren(QToolButton) if b.text() == "選択"), None)
    assert select_btn is not None
    assert window.tool_rail.active_tool_id == "select"
    assert select_btn.property("active") is True

    QTest.mouseClick(select_btn, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert window.tool_rail.active_tool_id == "select"
    assert not window.toast_label.isVisible()
    assert "まだ作っていません" not in window.status_message_label.text()
    assert "クリックで選ぶ" in window.status_message_label.text()


def test_clicking_buttons_leaves_keys_working_on_the_page(qapp) -> None:
    window = MainWindow()
    window.show()
    QApplication.processEvents()
    assert window.focusWidget() is window.canvas_view
    for button in window.findChildren(QPushButton) + window.findChildren(QToolButton):
        assert not button.focusPolicy() & Qt.FocusPolicy.ClickFocus, button.text() or button.toolTip()

    window.inspector.width_input.setFocus()
    window.select_page(window.current_page_id)
    assert window.focusWidget() is window.canvas_view


def test_tools_are_plugged_in_through_one_table(qapp, monkeypatch) -> None:
    class PenTool(CanvasTool):
        status_hint = "描く"
        cursor = Qt.CursorShape.CrossCursor
        calls: list[str] = []

        def key_press(self, event) -> bool:
            self.calls.append("key")
            return event.key() == Qt.Key.Key_Return

        def mouse_double_click(self, event) -> bool:
            self.calls.append("double")
            return True

    monkeypatch.setitem(TOOL_CLASSES, "curve", PenTool)
    window = MainWindow()
    window.show()
    view = window.canvas_view
    QTest.keyClick(view, Qt.Key.Key_P)
    assert view.active_tool_name == window.tool_rail.active_tool_id == "curve"
    assert view.viewport().cursor().shape() == Qt.CursorShape.CrossCursor
    assert window.status_message_label.text() == "描く"

    QTest.keyClick(view, Qt.Key.Key_Return)
    QTest.mouseDClick(view.viewport(), Qt.MouseButton.LeftButton)
    assert PenTool.calls == ["key", "double"]

    view.tool_finished.emit()
    assert view.active_tool_name == window.tool_rail.active_tool_id == "select"

    # まだ作っていない道具のキーは、道具を変えずに知らせる
    QTest.keyClick(view, Qt.Key.Key_I)
    assert view.active_tool_name == "select"
    assert "まだ作っていません" in window.toast_label.text()
