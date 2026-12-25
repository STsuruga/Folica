"""ページタブ・4種プリセット追加・Undo/Redo・ページ幅/高さ編集と検証を検証する。"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QRectF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QPushButton, QRadioButton

from folica.model.document import Page
from folica.ui.main_window import MainWindow
from folica.ui.page_tabs import AddPageDialog


def _make_window() -> MainWindow:
    window = MainWindow(theme="light")
    window.resize(1280, 720)
    window.show()
    QApplication.processEvents()
    return window


def _set_line_edit_and_commit(widget, text: str) -> None:
    widget.setFocus()
    widget.setText(text)
    QTest.keyClick(widget, Qt.Key.Key_Return)
    QApplication.processEvents()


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
    assert window.inspector.props_heading_label.text() == f"{p1.name}のページ"
    assert window.canvas_view.page_rect_item.rect() == QRectF(0.0, 0.0, p1.width, p1.height)
    assert window.history.can_undo == undo_before
    assert not window.history.is_dirty


@pytest.mark.parametrize(
    ("index", "expected_title", "expected_w", "expected_h", "expected_kind"),
    [
        (0, "論文 1段幅", 89.0, 60.0, "paper"),
        (1, "論文 2段幅", 180.0, 100.0, "paper"),
        (2, "スライド 16:9", 338.7, 190.5, "slide"),
        (3, "スライド 4:3", 254.0, 190.5, "slide"),
    ],
)
def test_add_page_dialog_presets_and_undo_redo(
    qapp,
    monkeypatch,
    index: int,
    expected_title: str,
    expected_w: float,
    expected_h: float,
    expected_kind: str,
) -> None:
    dialog = AddPageDialog()
    radios = dialog.findChildren(QRadioButton)
    assert len(radios) == 4
    radios[index].setChecked(True)
    assert dialog.selected_preset() == (expected_title, expected_w, expected_h, expected_kind)

    window = _make_window()
    orig_pages = window.document.pages

    def fake_exec(self):
        self.findChildren(QRadioButton)[index].setChecked(True)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(AddPageDialog, "exec", fake_exec)
    added = window.open_add_page_dialog()
    QApplication.processEvents()

    assert added is not None
    assert isinstance(added, Page)
    assert (added.name, added.width, added.height, added.kind) == (
        expected_title,
        expected_w,
        expected_h,
        expected_kind,
    )
    assert len(window.document.pages) == 2
    assert window.current_page_id == added.id

    tab = window.page_tabs.findChild(QPushButton, f"pageTab_{added.id}")
    assert tab is not None
    assert expected_title in tab.text()

    assert window.undo() is True
    assert window.document.pages == orig_pages
    assert window.current_page_id == orig_pages[0].id

    assert window.redo() is True
    assert len(window.document.pages) == 2
    assert window.document.pages[1] == added


def test_edit_page_size_and_undo(qapp) -> None:
    window = _make_window()
    p = window.current_page
    w_in = window.inspector.width_input
    h_in = window.inspector.height_input

    _set_line_edit_and_commit(w_in, "210.5")
    assert window.current_page.width == pytest.approx(210.5)
    assert window.current_page.height == pytest.approx(p.height)
    assert window.canvas_view.page_rect_item.rect() == QRectF(0.0, 0.0, 210.5, p.height)
    tab = window.page_tabs.findChild(QPushButton, f"pageTab_{p.id}")
    assert tab is not None and "210.5" in tab.text()

    _set_line_edit_and_commit(h_in, "148")
    assert window.current_page.height == pytest.approx(148.0)
    assert window.canvas_view.page_rect_item.rect() == QRectF(0.0, 0.0, 210.5, 148.0)

    assert window.undo() is True
    assert window.current_page.width == pytest.approx(210.5)
    assert window.current_page.height == pytest.approx(p.height)

    assert window.undo() is True
    assert window.current_page == p
    assert window.canvas_view.page_rect_item.rect() == QRectF(0.0, 0.0, p.width, p.height)


@pytest.mark.parametrize("bad_text", ["0", "-12", "abc", "nan", "inf", ""])
def test_invalid_page_size_shows_error_reverts_and_recovers(qapp, bad_text: str) -> None:
    window = _make_window()
    initial_doc = window.document
    w_in = window.inspector.width_input
    h_in = window.inspector.height_input
    err = window.inspector.page_error_label

    _set_line_edit_and_commit(w_in, bad_text)
    assert w_in.property("error") is True
    assert err.isVisible() and err.text()
    assert w_in.text() == "180"
    assert window.document == initial_doc
    assert not window.history.can_undo

    # 正しい値を入れるとエラーが消えてサイズ更新される
    _set_line_edit_and_commit(w_in, "150")
    assert not bool(w_in.property("error"))
    assert not err.isVisible()
    assert window.current_page.width == pytest.approx(150.0)
    assert window.canvas_view.page_rect_item.rect() == QRectF(0.0, 0.0, 150.0, 100.0)

    # 高さ側の不正入力も同様に弾かれ、復帰できる
    doc_after_w = window.document
    _set_line_edit_and_commit(h_in, bad_text)
    assert h_in.property("error") is True
    assert err.isVisible() and err.text()
    assert h_in.text() == "100"
    assert window.document == doc_after_w

    _set_line_edit_and_commit(h_in, "85")
    assert not bool(h_in.property("error"))
    assert not err.isVisible()
    assert window.current_page.height == pytest.approx(85.0)
