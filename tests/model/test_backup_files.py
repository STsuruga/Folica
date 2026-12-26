from __future__ import annotations

import os
from dataclasses import replace

import pytest

from folica.model.backup import Origin, backup_path, clean_leftovers, list_backups, remove_backup, write_backup
from folica.model.document import Box, default_document
from folica.model.edit import add_items
from folica.model.storage import StorageError, load_document, save_document

A, B = "a" * 32, "b" * 32


def _doc(x: float = 5.0):
    doc = default_document()
    return add_items(doc, doc.pages[0].id, (Box(id="x", name="x", kind="rect", x=x, y=5.0, w=10.0, h=10.0),))


def test_write_list_and_remove(tmp_path) -> None:
    folder, original = tmp_path / "無い" / "backup", tmp_path / "図.folica"
    save_document(_doc(1.0), original)
    write_backup(folder, A, (_doc(),), Origin.of(original))
    write_backup(folder, B, (_doc(),), None)
    os.utime(backup_path(folder, A), (1000, 1000))
    newest, oldest = list_backups(folder)
    assert (newest.id, newest.name, newest.origin) == (B, None, None)
    assert (oldest.id, oldest.name) == (A, "図.folica") and oldest.origin.is_unchanged()
    save_document(_doc(2.0), original)
    assert not oldest.origin.is_unchanged()
    remove_backup(folder, A)
    remove_backup(folder, A)
    assert [b.id for b in list_backups(folder)] == [B]


def test_falls_back_to_the_settled_drawing_and_keeps_the_last_good_one(tmp_path) -> None:
    good, page = _doc(), _doc().pages[0]
    bad = replace(good, pages=(replace(page, width=-1.0),))
    write_backup(tmp_path, A, (bad, good), None)
    assert load_document(backup_path(tmp_path, A)) == good
    with pytest.raises(StorageError):
        write_backup(tmp_path, A, (bad,), None)
    assert load_document(backup_path(tmp_path, A)) == good


@pytest.mark.parametrize("text", [
    "", "[]", "{}", '{"path": 3, "stamp": [1, 2]}', '{"path": "a", "stamp": 3}', '{"path": "a", "stamp": ["a", 2]}',
])
def test_a_broken_note_does_not_hide_the_drawing(tmp_path, text) -> None:
    write_backup(tmp_path, A, (_doc(),), None)
    (tmp_path / f"{A}.json").write_text(text, encoding="utf-8")
    (backup,) = list_backups(tmp_path)
    assert backup.origin is None and backup.name is None


def test_other_files_are_not_listed_and_only_old_leftovers_are_removed(tmp_path) -> None:
    save_document(_doc(), tmp_path / "だれかの図.folica")
    old, new = tmp_path / ".folica-tmp-1.tmp", tmp_path / ".folica-tmp-2.tmp"
    old.write_bytes(b"x")
    new.write_bytes(b"x")
    os.utime(old, (1000, 1000))
    clean_leftovers(tmp_path)
    assert list_backups(tmp_path) == () and not old.exists() and new.exists() and (tmp_path / "だれかの図.folica").exists()
    assert list_backups(tmp_path / "無い") == ()
