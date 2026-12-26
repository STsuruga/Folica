"""タブの切り替えを検証する。"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

from folica.ui.main_window import MainWindow


def _make_window() -> MainWindow:
    window = MainWindow(theme="light")
    window.resize(1280, 720)
    window.show()
    QApplication.processEvents()
    return window


def test_page_tabs_switch_without_creating_history(qapp) -> None:
    window = _make_window()
    p1 = window.current_page
    p2 = window.add_page_from_preset("スライド 16:9", 338.7, 190.5, "slide")
    window.history.mark_saved()
    window._sync_document_ui(fit=False)

    assert window.current_page_id == p2.id
    assert not window.history.is_dirty
    undo_before = window.history.can_undo

    tab_p1 = window.page_tabs.findChild(QPushButton, f"pageTab_{p1.id}")
    tab_p2 = window.page_tabs.findChild(QPushButton, f"pageTab_{p2.id}")
    assert tab_p1 is not None and tab_p2 is not None
    assert tab_p2.property("active") is True

    QTest.mouseClick(tab_p1, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert window.current_page_id == p1.id
    assert window.inspector.props_heading_label.text() == f"{p1.name}のタブ"
    assert window.canvas_view.page_rect_item.rect() == QRectF(0.0, 0.0, p1.width, p1.height)
    assert window.history.can_undo == undo_before
    assert not window.history.is_dirty
