"""C3 後半: model/graph_edit.py の拾えなかった保存の一覧・古いフォルダの片付け・削除を検証する(Qt なし)。"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from folica.model import graph_edit
from folica.model.graph_edit import (
    CLEANUP_AGE_SECONDS,
    INFO_FILE_NAME,
    cleanup_old_edit_folders,
    create_edit_file,
    data_sha256,
    list_leftover_edits,
    remove_edit_folder,
    write_edit_info,
)

BASE_TIME = 1_700_000_000.0


@pytest.fixture(autouse=True)
def _written_by_first_version(monkeypatch) -> None:
    """0.1.0 が書いた、印の無い作業用ファイル。新しい版でも、同じに拾い、片付ける。"""
    monkeypatch.setattr(graph_edit, "edit_gra_filename", graph_edit.safe_gra_filename)


def _fid(ch: str) -> str:
    return ch * 32


def _set_mtime(path: Path, ts: float) -> None:
    os.utime(path, (ts, ts))


def _make_leftover(
    base: Path,
    folder_id: str,
    file_name: str,
    project_id: str,
    old_data: bytes,
    new_data: bytes,
    saved_at: float,
) -> Path:
    created = create_edit_file(base, project_id, file_name, old_data, folder_id=folder_id)
    created.path.write_bytes(new_data)
    _set_mtime(created.path, saved_at)
    return created.folder


def test_list_leftover_edits_returns_valid_changed_unlocked_newest_first(tmp_path: Path) -> None:
    base = tmp_path / "editing"
    v1, v2, v3 = b'{"v": 1}', b'{"v": 2}', b'{"v": 3}'
    f_old = _make_leftover(base, _fid("1"), "old.gra", "p1", v1, v2, BASE_TIME + 10)
    f_new = _make_leftover(base, _fid("2"), "吸光度.gra", "p2", v1, v3, BASE_TIME + 100)
    _make_leftover(base, _fid("3"), "locked.gra", "p3", v1, v2, BASE_TIME + 200)
    clean = create_edit_file(base, "p4", "clean.gra", v1, folder_id=_fid("4"))
    _set_mtime(clean.path, BASE_TIME + 300)

    lock_calls: list[str] = []
    released: list[str] = []

    def _take_lock(_base: Path, folder_id: str):
        lock_calls.append(folder_id)
        if folder_id == _fid("3"):
            return None
        return lambda fid=folder_id: released.append(fid)

    items = list_leftover_edits(base, take_lock=_take_lock)
    assert [item.folder_id for item in items] == [_fid("2"), _fid("1")]

    newest, oldest = items
    assert (newest.folder, newest.path, newest.project_id, newest.file_name) == (f_new, f_new / "吸光度.gra", "p2", "吸光度.gra")
    assert newest.taken_sha256 == data_sha256(v1)
    assert newest.current_sha256 == data_sha256(v3)
    assert newest.saved_at == pytest.approx(BASE_TIME + 100, abs=1e-3)
    assert oldest.folder == f_old
    assert oldest.current_sha256 == data_sha256(v2)

    assert set(lock_calls) == {_fid("1"), _fid("2"), _fid("3"), _fid("4")}
    assert set(released) == {_fid("1"), _fid("2"), _fid("4")}


def test_list_leftover_edits_skips_unreadable_invalid_and_unowned_without_deleting(
    tmp_path: Path,
    monkeypatch,
) -> None:
    base = tmp_path / "editing"
    v1, v2 = b'{"v": 1}', b'{"v": 2}'

    # info.json が無い
    no_info = _make_leftover(base, _fid("1"), "no_info.gra", "p1", v1, v2, BASE_TIME)
    (no_info / INFO_FILE_NAME).unlink()

    # info.json が壊れている
    bad_info = _make_leftover(base, _fid("2"), "bad_info.gra", "p2", v1, v2, BASE_TIME)
    (bad_info / INFO_FILE_NAME).write_text("{broken", encoding="utf-8")

    # .gra が無い
    no_gra = _make_leftover(base, _fid("3"), "no_gra.gra", "p3", v1, v2, BASE_TIME)
    (no_gra / "no_gra.gra").unlink()

    # .gra が壊れた JSON / 空 / 配列
    bad_json = _make_leftover(base, _fid("4"), "bad.gra", "p4", v1, b"{bad", BASE_TIME)
    empty_gra = _make_leftover(base, _fid("5"), "empty.gra", "p5", v1, b"", BASE_TIME)
    array_gra = _make_leftover(base, _fid("6"), "arr.gra", "p6", v1, b"[1, 2]", BASE_TIME)

    # 読み取り中に変化している(.gra の stamp が前後で違う)
    changing = _make_leftover(base, _fid("7"), "changing.gra", "p7", v1, v2, BASE_TIME)

    # 自分で作った形ではないフォルダ / 外側のフォルダ
    not_uuid = base / "not-a-uuid"
    not_uuid.mkdir(parents=True)
    (not_uuid / "a.gra").write_bytes(v2)
    write_edit_info(not_uuid, "p8", "a.gra", data_sha256(v1))

    upper = base / ("A" * 32)
    upper.mkdir(parents=True)
    (upper / "a.gra").write_bytes(v2)
    write_edit_info(upper, "p9", "a.gra", data_sha256(v1))

    outside = tmp_path / _fid("a")
    outside.mkdir(parents=True)
    (outside / "a.gra").write_bytes(v2)
    write_edit_info(outside, "p0", "a.gra", data_sha256(v1))

    real_stamp = graph_edit.file_stamp
    ticks = iter([(10, len(v2)), (20, len(v2) + 5)])

    def _stamp_with_change(path: Path):
        if path == changing / "changing.gra":
            return next(ticks)
        return real_stamp(path)

    monkeypatch.setattr(graph_edit, "file_stamp", _stamp_with_change)
    lock_calls: list[str] = []

    def _take_lock(_base: Path, folder_id: str):
        lock_calls.append(folder_id)
        return lambda: None

    assert list_leftover_edits(base, take_lock=_take_lock) == ()
    assert "not-a-uuid" not in lock_calls
    assert ("A" * 32) not in lock_calls

    for folder in (no_info, bad_info, no_gra, bad_json, empty_gra, array_gra, changing, not_uuid, upper, outside):
        assert folder.exists(), f"{folder.name} は消してはいけない"


def test_list_leftover_edits_skips_symlink_entries_and_handles_missing_base(
    tmp_path: Path,
    monkeypatch,
) -> None:
    missing = tmp_path / "does_not_exist"
    assert list_leftover_edits(missing) == ()

    base = tmp_path / "editing"
    sym_dir = _make_leftover(base, _fid("1"), "a.gra", "p1", b'{"v": 1}', b'{"v": 2}', BASE_TIME)
    sym_gra = _make_leftover(base, _fid("2"), "b.gra", "p2", b'{"v": 1}', b'{"v": 2}', BASE_TIME)
    sym_info = _make_leftover(base, _fid("3"), "c.gra", "p3", b'{"v": 1}', b'{"v": 2}', BASE_TIME)

    real_is_symlink = Path.is_symlink
    flagged = {sym_dir, sym_gra / "b.gra", sym_info / INFO_FILE_NAME}
    monkeypatch.setattr(Path, "is_symlink", lambda self: True if self in flagged else real_is_symlink(self))

    assert list_leftover_edits(base) == ()
    for folder in (sym_dir, sym_gra, sym_info):
        assert folder.exists()


def test_list_leftover_edits_releases_lock_when_read_raises(tmp_path: Path, monkeypatch) -> None:
    base = tmp_path / "editing"
    _make_leftover(base, _fid("1"), "a.gra", "p1", b'{"v": 1}', b'{"v": 2}', BASE_TIME)
    released: list[bool] = []

    def _boom(_base: Path, _dir: Path):
        raise RuntimeError("unexpected")

    monkeypatch.setattr(graph_edit, "read_leftover_edit", _boom)
    with pytest.raises(RuntimeError, match="unexpected"):
        list_leftover_edits(base, take_lock=lambda _b, _id: (lambda: released.append(True)))
    assert released == [True]


def test_cleanup_old_edit_folders_removes_only_clean_stale_unlocked_owned(tmp_path: Path) -> None:
    base = tmp_path / "editing"
    v1, v2 = b'{"v": 1}', b'{"v": 2}'
    old_ts = BASE_TIME - CLEANUP_AGE_SECONDS - 10.0
    exact_ts = BASE_TIME - CLEANUP_AGE_SECONDS
    new_ts = BASE_TIME - CLEANUP_AGE_SECONDS + 60.0

    def _age_both(folder: Path, file_name: str, gra_ts: float, info_ts: float) -> None:
        _set_mtime(folder / file_name, gra_ts)
        _set_mtime(folder / INFO_FILE_NAME, info_ts)

    # 消してよい(すべて満たす)
    removable = create_edit_file(base, "p1", "ok.gra", v1, folder_id=_fid("1"))
    _age_both(removable.folder, "ok.gra", old_ts, old_ts)

    # .gra だけ古い / info.json だけ古い / ちょうど 7 日
    gra_only_old = create_edit_file(base, "p2", "a.gra", v1, folder_id=_fid("2"))
    _age_both(gra_only_old.folder, "a.gra", old_ts, new_ts)

    info_only_old = create_edit_file(base, "p3", "b.gra", v1, folder_id=_fid("3"))
    _age_both(info_only_old.folder, "b.gra", new_ts, old_ts)

    exact_age = create_edit_file(base, "p4", "c.gra", v1, folder_id=_fid("4"))
    _age_both(exact_age.folder, "c.gra", exact_ts, exact_ts)

    # 中身が違う(未取り込み)
    changed = _make_leftover(base, _fid("5"), "d.gra", "p5", v1, v2, old_ts)
    _set_mtime(changed / INFO_FILE_NAME, old_ts)

    # 鍵が掛かっている
    locked = create_edit_file(base, "p6", "e.gra", v1, folder_id=_fid("6"))
    _age_both(locked.folder, "e.gra", old_ts, old_ts)

    # 余計なファイルがある
    extra = create_edit_file(base, "p7", "f.gra", v1, folder_id=_fid("7"))
    (extra.folder / "memo.tmp").write_bytes(b"x")
    _age_both(extra.folder, "f.gra", old_ts, old_ts)

    # info.json が無い / 壊れている
    no_info = create_edit_file(base, "p8", "g.gra", v1, folder_id=_fid("8"))
    _set_mtime(no_info.path, old_ts)
    (no_info.folder / INFO_FILE_NAME).unlink()

    bad_info = create_edit_file(base, "p9", "h.gra", v1, folder_id=_fid("9"))
    _set_mtime(bad_info.path, old_ts)
    (bad_info.folder / INFO_FILE_NAME).write_text("not json", encoding="utf-8")
    _set_mtime(bad_info.folder / INFO_FILE_NAME, old_ts)

    # 形が違う / 外側
    non_uuid = base / "not-a-uuid"
    non_uuid.mkdir(parents=True)
    (non_uuid / "x.gra").write_bytes(v1)
    write_edit_info(non_uuid, "px", "x.gra", data_sha256(v1))
    _age_both(non_uuid, "x.gra", old_ts, old_ts)

    upper = base / ("B" * 32)
    upper.mkdir(parents=True)
    (upper / "y.gra").write_bytes(v1)
    write_edit_info(upper, "py", "y.gra", data_sha256(v1))
    _age_both(upper, "y.gra", old_ts, old_ts)

    outside = tmp_path / _fid("c")
    outside.mkdir(parents=True)
    (outside / "z.gra").write_bytes(v1)
    write_edit_info(outside, "pz", "z.gra", data_sha256(v1))
    _age_both(outside, "z.gra", old_ts, old_ts)

    lock_calls: list[str] = []
    released: list[str] = []

    def _take_lock(_base: Path, folder_id: str):
        lock_calls.append(folder_id)
        if folder_id == _fid("6"):
            return None
        return lambda fid=folder_id: released.append(fid)

    removed = cleanup_old_edit_folders(base, take_lock=_take_lock, now=lambda: BASE_TIME)
    assert removed == (removable.folder,)
    assert not removable.folder.exists()
    assert _fid("1") in released
    assert _fid("6") not in released
    assert "not-a-uuid" not in lock_calls
    assert ("B" * 32) not in lock_calls

    for kept in (
        gra_only_old.folder,
        info_only_old.folder,
        exact_age.folder,
        changed,
        locked.folder,
        extra.folder,
        no_info.folder,
        bad_info.folder,
        non_uuid,
        upper,
        outside,
    ):
        assert kept.exists(), f"{kept.name} は消してはいけない"


def test_cleanup_old_edit_folders_missing_base_and_deletes_gra_before_info(
    tmp_path: Path,
    monkeypatch,
) -> None:
    assert cleanup_old_edit_folders(tmp_path / "missing", now=BASE_TIME) == ()

    base = tmp_path / "editing"
    old_ts = BASE_TIME - CLEANUP_AGE_SECONDS - 10.0
    created = create_edit_file(base, "p1", "order.gra", b'{"v": 1}', folder_id=_fid("1"))
    _set_mtime(created.path, old_ts)
    _set_mtime(created.folder / INFO_FILE_NAME, old_ts)

    unlinked: list[str] = []
    orig_unlink = Path.unlink

    def _record_unlink(self: Path, *args, **kwargs):
        unlinked.append(self.name)
        return orig_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", _record_unlink)
    assert cleanup_old_edit_folders(base, now=BASE_TIME) == (created.folder,)
    assert unlinked == ["order.gra", INFO_FILE_NAME]


def test_cleanup_old_edit_folders_keeps_folder_if_stamp_changes_and_releases_lock(
    tmp_path: Path,
    monkeypatch,
) -> None:
    base = tmp_path / "editing"
    data = b'{"v": 1}'
    old_ts = BASE_TIME - CLEANUP_AGE_SECONDS - 10.0
    created = create_edit_file(base, "p1", "race.gra", data, folder_id=_fid("1"))
    _set_mtime(created.path, old_ts)
    _set_mtime(created.folder / INFO_FILE_NAME, old_ts)

    real_stamp = graph_edit.file_stamp
    old_ns = int(old_ts * 1e9)
    gra_calls = 0

    def _mutating_stamp(path: Path):
        nonlocal gra_calls
        if path == created.path:
            gra_calls += 1
            return (old_ns, len(data)) if gra_calls <= 2 else (old_ns + 1_000_000, len(data) + 1)
        return real_stamp(path)

    released: list[bool] = []
    monkeypatch.setattr(graph_edit, "file_stamp", _mutating_stamp)
    assert cleanup_old_edit_folders(
        base,
        take_lock=lambda _b, _id: (lambda: released.append(True)),
        now=BASE_TIME,
    ) == ()
    assert created.folder.exists()
    assert released == [True]


def test_remove_edit_folder_deletes_only_target_and_guards_invalid_requests(tmp_path: Path) -> None:
    base = tmp_path / "editing"
    target = _make_leftover(base, _fid("1"), "a.gra", "p1", b'{"v": 1}', b'{"v": 2}', BASE_TIME)
    sibling = _make_leftover(base, _fid("2"), "b.gra", "p2", b'{"v": 1}', b'{"v": 3}', BASE_TIME)

    # 違う名前・パス抜けは拒否
    assert remove_edit_folder(base, target, "other.gra") is False
    assert remove_edit_folder(base, target, "../b.gra") is False
    assert target.exists()

    # 形が違う・外側・info.json 無しは拒否
    non_uuid = base / "not-a-uuid"
    non_uuid.mkdir(parents=True)
    (non_uuid / "a.gra").write_bytes(b"{}")
    write_edit_info(non_uuid, "p", "a.gra", data_sha256(b"{}"))
    assert remove_edit_folder(base, non_uuid, "a.gra") is False
    assert non_uuid.exists()

    outside = tmp_path / _fid("f")
    outside.mkdir(parents=True)
    (outside / "a.gra").write_bytes(b"{}")
    write_edit_info(outside, "p", "a.gra", data_sha256(b"{}"))
    assert remove_edit_folder(base, outside, "a.gra") is False
    assert outside.exists()

    # 対象だけ消えて、隣は残る
    assert remove_edit_folder(base, target, "a.gra") is True
    assert not target.exists()
    assert sibling.exists()

    # 余計なファイルがあれば、そのファイルは消さない
    keep_extra = _make_leftover(base, _fid("3"), "c.gra", "p3", b'{"v": 1}', b'{"v": 2}', BASE_TIME)
    extra_file = keep_extra / "keep.txt"
    extra_file.write_text("stay", encoding="utf-8")
    assert remove_edit_folder(base, keep_extra, "c.gra") is True
    assert not (keep_extra / "c.gra").exists()
    assert not (keep_extra / INFO_FILE_NAME).exists()
    assert extra_file.read_text(encoding="utf-8") == "stay"

    # info.json が無いフォルダは拒否
    no_info = _make_leftover(base, _fid("4"), "d.gra", "p4", b'{"v": 1}', b'{"v": 2}', BASE_TIME)
    (no_info / INFO_FILE_NAME).unlink()
    assert remove_edit_folder(base, no_info, "d.gra") is False
    assert no_info.exists()

    # .gra がすでに消えていても info.json と空フォルダを消せる
    missing_gra = _make_leftover(base, _fid("5"), "e.gra", "p5", b'{"v": 1}', b'{"v": 2}', BASE_TIME)
    (missing_gra / "e.gra").unlink()
    assert remove_edit_folder(base, missing_gra, "e.gra") is True
    assert not missing_gra.exists()


def test_remove_edit_folder_checks_expected_sha256_and_stamp(tmp_path: Path, monkeypatch) -> None:
    base = tmp_path / "editing"
    v1, v2, v3 = b'{"v": 1}', b'{"v": 2}', b'{"v": 3}'
    target = _make_leftover(base, _fid("1"), "a.gra", "p1", v1, v2, BASE_TIME)

    # 消す直前に Graphica が新しい中身を保存していれば消さない
    (target / "a.gra").write_bytes(v3)
    assert remove_edit_folder(base, target, "a.gra", data_sha256(v2)) is False
    assert (target / "a.gra").read_bytes() == v3
    assert (target / INFO_FILE_NAME).is_file()

    # 読んだ後〜消す直前で更新時刻と大きさが変わったら消さない
    real_stamp = graph_edit.file_stamp
    gra_calls = 0

    def _changing_stamp(path: Path):
        nonlocal gra_calls
        if path == target / "a.gra":
            gra_calls += 1
            return (1000, len(v3)) if gra_calls <= 2 else (2000, len(v3) + 1)
        return real_stamp(path)

    monkeypatch.setattr(graph_edit, "file_stamp", _changing_stamp)
    assert remove_edit_folder(base, target, "a.gra", data_sha256(v3)) is False
    assert (target / "a.gra").is_file() and (target / INFO_FILE_NAME).is_file()
    monkeypatch.setattr(graph_edit, "file_stamp", real_stamp)

    # expected_sha256 指定時に .gra が消えていれば消さない
    missing_gra = _make_leftover(base, _fid("2"), "b.gra", "p2", v1, v2, BASE_TIME)
    (missing_gra / "b.gra").unlink()
    assert remove_edit_folder(base, missing_gra, "b.gra", data_sha256(v2)) is False
    assert (missing_gra / INFO_FILE_NAME).is_file()

    # 期待する SHA-256 と一致していれば消える
    assert remove_edit_folder(base, target, "a.gra", data_sha256(v3)) is True
    assert not target.exists()
