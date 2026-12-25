"""MainWindow のファイル操作・履歴操作・未保存確認ダイアログの挙動を検証する。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from folica.model.document import Box, Project
from folica.model.edit import add_item, add_project
from folica.ui.main_window import MainWindow


def _make_window() -> MainWindow:
    window = MainWindow(theme="light")
    window.resize(1280, 720)
    window.show()
    QApplication.processEvents()
    return window


def _modified_doc(window: MainWindow):
    doc = add_project(window.document, Project(id="j1", file_name="測定.gra", data=b"sample"))
    page_id = doc.pages[0].id
    return add_item(doc, page_id, Box(id="b1", name="箱", kind="rect", x=10.0, y=15.0, w=20.0, h=10.0))


def test_title_tab_dirty_and_saved_states(qapp, tmp_path: Path) -> None:
    window = _make_window()
    assert window.file_tab_label.text() == "無題"
    assert window.windowTitle() == "Folica - 無題"
    assert not window.undo_button.isEnabled()
    assert not window.redo_button.isEnabled()

    assert window.apply_document(_modified_doc(window)) is True
    assert window.file_tab_label.text() == "無題 ●"
    assert window.windowTitle() == "Folica - 無題 ●"
    assert window.undo_button.isEnabled()
    assert not window.redo_button.isEnabled()

    target = tmp_path / "保存テスト.folica"
    assert window.save_file_as(target) is True
    assert window.current_file == target
    assert window.file_tab_label.text() == "保存テスト.folica"
    assert window.windowTitle() == "Folica - 保存テスト.folica"
    assert "●" not in window.file_tab_label.text()


def test_undo_redo_buttons_and_document_restoration(qapp) -> None:
    window = _make_window()
    initial = window.document
    updated = _modified_doc(window)

    assert window.apply_document(updated) is True
    assert window.apply_document(updated) is False
    assert window.document == updated
    assert window.undo_button.isEnabled()
    assert not window.redo_button.isEnabled()

    QTest.mouseClick(window.undo_button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert window.document == initial
    assert not window.undo_button.isEnabled()
    assert window.redo_button.isEnabled()
    assert window.file_tab_label.text() == "無題"

    QTest.mouseClick(window.redo_button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert window.document == updated
    assert window.undo_button.isEnabled()
    assert not window.redo_button.isEnabled()
    assert window.file_tab_label.text() == "無題 ●"


def test_save_new_reopen_with_japanese_path(qapp, tmp_path: Path) -> None:
    window = _make_window()
    doc = _modified_doc(window)
    window.apply_document(doc)

    target = tmp_path / "論文用フォルダ" / "図面_完成版.folica"
    target.parent.mkdir()
    assert window.save_file_as(target) is True

    assert window.new_document(prompt_if_dirty=False) is True
    assert window.current_file is None
    assert window.document != doc
    assert window.file_tab_label.text() == "無題"

    assert window.open_file(target, prompt_if_dirty=False) is True
    assert window.current_file == target
    assert window.document == doc
    assert window.file_tab_label.text() == "図面_完成版.folica"


def test_open_corrupted_file_shows_error_and_preserves_state(qapp, tmp_path: Path, monkeypatch) -> None:
    window = _make_window()
    doc = _modified_doc(window)
    window.apply_document(doc)

    good_path = tmp_path / "正常.folica"
    assert window.save_file_as(good_path) is True

    broken_path = tmp_path / "壊れた.folica"
    broken_path.write_bytes(b"corrupted zip content")

    errors: list[tuple[str, str]] = []
    monkeypatch.setattr(window, "_show_error", lambda title, msg: errors.append((title, msg)))

    assert window.open_file(broken_path, prompt_if_dirty=False) is False
    assert len(errors) == 1
    assert errors[0][0] == "ファイルを開けません"
    assert errors[0][1]
    assert window.document == doc
    assert window.current_file == good_path
    assert window.file_tab_label.text() == "正常.folica"


def test_close_event_clean_closes_without_prompt(qapp, monkeypatch) -> None:
    window = _make_window()
    called = False

    def fail_if_called():
        nonlocal called
        called = True
        return "cancel"

    monkeypatch.setattr(window, "_ask_unsaved_choice", fail_if_called)
    event = QCloseEvent()
    window.closeEvent(event)
    assert not called
    assert event.isAccepted()


def test_close_event_dirty_cancel_and_discard(qapp, monkeypatch) -> None:
    window = _make_window()
    window.apply_document(_modified_doc(window))

    monkeypatch.setattr(window, "_ask_unsaved_choice", lambda: "cancel")
    ev_cancel = QCloseEvent()
    window.closeEvent(ev_cancel)
    assert not ev_cancel.isAccepted()

    monkeypatch.setattr(window, "_ask_unsaved_choice", lambda: "discard")
    ev_discard = QCloseEvent()
    window.closeEvent(ev_discard)
    assert ev_discard.isAccepted()


def test_close_event_dirty_save_success_cancel_and_failure(qapp, tmp_path: Path, monkeypatch) -> None:
    window = _make_window()
    window.apply_document(_modified_doc(window))
    monkeypatch.setattr(window, "_ask_unsaved_choice", lambda: "save")

    # 保存ダイアログキャンセル（保存失敗扱い）→ 閉じない
    monkeypatch.setattr(window, "save_file", lambda: False)
    ev_cancel_save = QCloseEvent()
    window.closeEvent(ev_cancel_save)
    assert not ev_cancel_save.isAccepted()

    # 既存ファイル先で保存失敗（権限/フォルダ無し等）→ 閉じない
    monkeypatch.undo()
    monkeypatch.setattr(window, "_ask_unsaved_choice", lambda: "save")
    errors: list[tuple[str, str]] = []
    monkeypatch.setattr(window, "_show_error", lambda title, msg: errors.append((title, msg)))
    window.current_file = tmp_path / "存在しないフォルダ" / "test.folica"
    ev_fail_save = QCloseEvent()
    window.closeEvent(ev_fail_save)
    assert not ev_fail_save.isAccepted()
    assert len(errors) == 1

    # 保存成功 → 閉じる
    target = tmp_path / "正常保存.folica"
    window.current_file = target
    ev_ok_save = QCloseEvent()
    window.closeEvent(ev_ok_save)
    assert ev_ok_save.isAccepted()
    assert target.is_file()
    assert not window.history.is_dirty
