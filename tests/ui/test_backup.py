"""自動保存と復旧。"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest
from PySide6.QtWidgets import QApplication

import folica
from folica.model.backup import Origin, list_backups, write_backup
from folica.model.document import Box, RichText, Run, Text, default_document
from folica.model.edit import add_items
from folica.model.storage import StorageError, load_document, save_document
from folica.ui import backup_controller
from folica.ui.backup_dialog import BackupDialog
from folica.ui.main_window import MainWindow


@pytest.fixture
def folder(tmp_path):
    return tmp_path / "backup"


@pytest.fixture
def make(qapp, folder):
    windows: list[MainWindow] = []

    def _make() -> MainWindow:
        window = MainWindow()
        window.backup.start(folder)
        windows.append(window)
        return window

    yield _make
    for window in windows:
        window.backup.close()


def _box(name: str) -> Box:
    return Box(id=name, name=name, kind="rect", x=5.0, y=5.0, w=10.0, h=10.0)


def _add(window: MainWindow, name: str) -> None:
    window.apply_document(add_items(window.document, window.current_page_id, (_box(name),)))


def _settle(window: MainWindow) -> None:
    window.backup.check()
    window.backup._line.submit(lambda: None).result()
    window.backup._collect()


def _crash(folder: Path, original: Path | str = "") -> None:
    env = {**os.environ, "PYTHONPATH": str(Path(folica.__file__).parents[1])}
    script = Path(__file__).with_name("crash_window.py")
    subprocess.run([sys.executable, str(script), str(folder), str(original)], env=env, check=True, timeout=60)


def _leave(folder: Path, original: Path | None = None) -> None:
    """落ちた後と同じ控えを、すぐ作る(本当に落とすのは遅いので、2件だけ)。"""
    doc = default_document() if original is None else load_document(original)
    doc = add_items(doc, doc.pages[0].id, (_box("落ちる前に足した"),))
    write_backup(folder, uuid4().hex, (doc,), Origin.of(original))


def _pick(choice: str):
    return lambda backups: (choice, backups[0].id)


def _names(window: MainWindow) -> list[str]:
    return [i.name for i in window.current_page.items]


def test_does_nothing_until_started(qapp, folder) -> None:
    window = MainWindow()
    _add(window, "a")
    window.backup.check()
    assert not window.backup.offer() and not folder.exists()


def test_changes_are_kept_and_removed_after_saving(make, folder, tmp_path) -> None:
    window = make()
    _settle(window)
    assert not folder.exists() or not list_backups(folder), "変えていなければ、控えを作らない"
    _add(window, "a")
    _settle(window)
    (backup,) = list_backups(folder)
    assert load_document(backup.path) == window.document and window.history.is_dirty and backup.name is None

    assert window.save_file_as(tmp_path / "図.folica")
    _settle(window)
    assert not list_backups(folder)
    _add(window, "b")
    _settle(window)
    assert list_backups(folder)[0].name == "図.folica"
    assert load_document(tmp_path / "図.folica") != window.document, "使っている人のファイルは、勝手に書き換えない"
    window.undo()
    _settle(window)
    assert not list_backups(folder)


def test_only_writes_when_something_changed(make, folder, monkeypatch) -> None:
    window = make()
    calls: list[object] = []
    monkeypatch.setattr(backup_controller, "write_backup", lambda *a: calls.append(a))
    _add(window, "a")
    for _ in range(3):
        _settle(window)
    assert len(calls) == 1


def test_letters_being_typed_are_kept(make, folder) -> None:
    window = make()
    text = Text(id="t", name="文字", x=10.0, y=10.0, text=RichText(((Run("AB"),),), "Arial", 10.0, "#111111"))
    window._replace_document(add_items(window.document, window.current_page_id, (text,)), None)
    editor = window.canvas_view.text_editor
    assert editor.start_existing("t")
    editor.insert("CD")
    assert not window.history.is_dirty
    _settle(window)
    (backup,) = list_backups(folder)
    (item,) = load_document(backup.path).pages[0].items
    assert "CD" in "".join(run.text for run in item.text.paragraphs[0])
    assert window.canvas_view.is_editing_text, "自動保存で、打つのを止めない"


@pytest.mark.parametrize("choice", ["save", "discard"])
def test_closing_by_choice_leaves_nothing(make, folder, tmp_path, monkeypatch, choice) -> None:
    window = make()
    window.current_file = tmp_path / "a.folica"
    _add(window, "a")
    _settle(window)
    monkeypatch.setattr(window, "_ask_unsaved_choice", lambda: choice)
    assert window.close()
    assert list(folder.iterdir()) == []


def test_cancelled_closing_keeps_the_backup(make, folder, monkeypatch) -> None:
    window = make()
    _add(window, "a")
    _settle(window)
    monkeypatch.setattr(window, "_ask_unsaved_choice", lambda: "cancel")
    assert not window.close()
    assert len(list_backups(folder)) == 1
    _add(window, "b")
    _settle(window)
    assert load_document(list_backups(folder)[0].path) == window.document


def test_unnamed_drawing_comes_back_after_a_crash(make, folder) -> None:
    _crash(folder)
    window = make()
    assert window.backup.offer(_pick("restore"))
    assert _names(window) == ["落ちる前に足した"] and window.history.is_dirty and window.current_file is None
    _settle(window)
    assert len(list_backups(folder)) == 1, "保存するまで、控えを残す"
    _add(window, "続き")
    _settle(window)
    (backup,) = list_backups(folder)
    assert load_document(backup.path) == window.document


def test_named_drawing_comes_back_onto_its_file(make, folder, tmp_path) -> None:
    original = tmp_path / "図.folica"
    saved = default_document()
    saved = add_items(saved, saved.pages[0].id, (_box("保存済み"),))
    save_document(saved, original)
    _crash(folder, original)
    window = make()
    assert window.backup.offer(_pick("restore"))
    assert _names(window) == ["保存済み", "落ちる前に足した"] and window.current_file == original and window.history.is_dirty
    assert load_document(original) == saved
    window.undo()
    assert window.document == saved, "戻す前の、保存した図にも戻れる"
    window.redo()
    assert window.save_file()
    _settle(window)
    assert _names(window) == [i.name for i in load_document(original).pages[0].items] and not list_backups(folder)


@pytest.mark.parametrize("change", ["newer", "gone"])
def test_a_file_changed_later_is_not_overwritten(make, folder, tmp_path, change) -> None:
    original = tmp_path / "図.folica"
    save_document(default_document(), original)
    _leave(folder, original)
    if change == "newer":
        later = default_document()
        save_document(add_items(later, later.pages[0].id, (_box("後で"), _box("足した"))), original)
    else:
        original.unlink()
    window = make()
    assert window.backup.offer(_pick("restore"))
    assert window.current_file is None and "別の名前" in window.toast_label.text() and _names(window) == ["落ちる前に足した"]


def test_drawings_open_in_another_window_are_not_offered(make, folder) -> None:
    first = make()
    _add(first, "a")
    _settle(first)
    second = make()
    assert not second.backup.offer(lambda _: pytest.fail("使っている図を出した"))
    assert len(list_backups(folder)) == 1


def test_later_keeps_and_delete_removes(make, folder) -> None:
    _leave(folder)
    _leave(folder)
    window = make()
    assert not window.backup.offer(_pick("later"))
    assert len(list_backups(folder)) == 2
    answers = iter(["delete", "later"])
    assert not window.backup.offer(lambda backups: (next(answers), backups[0].id))
    assert len(list_backups(folder)) == 1
    assert window.backup.offer(_pick("restore")), "「あとで」の後も、メニューから戻せる"
    assert not window.backup.offer(_pick("restore"), tell_if_none=True)
    assert "残っていません" in window.toast_label.text()


def test_broken_backup_tells_and_stays(make, folder, monkeypatch) -> None:
    _leave(folder)
    (backup,) = list_backups(folder)
    backup.path.write_bytes(b"broken")
    window = make()
    errors: list[str] = []
    monkeypatch.setattr(window, "_show_error", lambda title, text: errors.append(title))
    before = window.document
    assert not window.backup.offer(_pick("restore"))
    assert errors == ["図を戻せません"] and window.document == before and backup.path.exists()


def test_restoring_asks_about_the_current_drawing_first(make, folder, monkeypatch) -> None:
    _leave(folder)
    window = make()
    _add(window, "今の")
    monkeypatch.setattr(window, "_ask_unsaved_choice", lambda: "cancel")
    assert not window.backup.offer(_pick("restore"))
    assert _names(window) == ["今の"]
    monkeypatch.setattr(window, "_ask_unsaved_choice", lambda: "discard")
    assert window.backup.offer(_pick("restore"))
    assert _names(window) == ["落ちる前に足した"]
    _settle(window)
    assert len(list_backups(folder)) == 1


def test_failure_is_told_once_and_tried_again(make, folder, monkeypatch) -> None:
    window = make()
    real = backup_controller.write_backup

    def full(*_):
        raise StorageError("いっぱい")

    monkeypatch.setattr(backup_controller, "write_backup", full)
    toasts: list[str] = []
    monkeypatch.setattr(window, "show_toast", toasts.append)
    _add(window, "a")
    for _ in range(3):
        _settle(window)
    assert len(toasts) == 1 and "自動保存ができていません" in toasts[0]
    monkeypatch.setattr(backup_controller, "write_backup", real)
    _settle(window)
    assert load_document(list_backups(folder)[0].path) == window.document


def test_dialog_choices(qapp, folder, monkeypatch) -> None:
    _leave(folder)
    backups = list_backups(folder)
    dialog = BackupDialog(backups)
    assert "無題" in dialog.list.item(0).text() and dialog.selected_id == backups[0].id
    monkeypatch.setattr(dialog, "confirm_delete", lambda: False)
    dialog.delete_button.click()
    assert dialog.choice == "later", "確かめて「やめる」なら、消さない"
    monkeypatch.setattr(dialog, "confirm_delete", lambda: True)
    dialog.delete_button.click()
    assert dialog.choice == "delete"
    again = BackupDialog(backups)
    again.restore_button.click()
    assert again.choice == "restore"
    QApplication.processEvents()
