"""model/graph_edit.py の作業用ファイル名・安全な読み書き・検証・片付けを検証する(Qt なし)。"""

from __future__ import annotations

import ast
import json
import os
from pathlib import Path

import pytest

from folica.model import graph_edit
from folica.model.graph_edit import (
    INFO_FILE_NAME,
    MAX_FILENAME_LEN,
    create_edit_file,
    data_sha256,
    file_matches_bytes,
    file_stamp,
    is_owned_edit_folder,
    is_valid_gra_bytes,
    read_edit_info,
    read_stable_gra,
    remove_edit_folder_if_clean,
    safe_gra_filename,
    write_edit_info,
)


def test_graph_edit_module_does_not_import_pyside6() -> None:
    source = Path(graph_edit.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert all(not alias.name.startswith("PySide6") for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert not (node.module or "").startswith("PySide6")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("吸光度.gra", "吸光度.gra"),
        ("plot.GRA", "plot.gra"),
        ("plain", "plain.gra"),
        ("a.b", "a.b.gra"),
        ("a/b\\c:d*e?f\"g<h>i|j.gra", "a_b_c_d_e_f_g_h_i_j.gra"),
        ("line1\x00\nline2.gra", "line1__line2.gra"),
        ("", "graph.gra"),
        ("   ", "graph.gra"),
        (".gra", "graph.gra"),
        ("...", "graph.gra"),
        ("..gra", "graph.gra"),
        ("CON", "_CON.gra"),
        ("con.gra", "_con.gra"),
        ("PRN.extra.gra", "_PRN.extra.gra"),
        ("aux.GRA", "_aux.gra"),
        ("NUL.gra", "_NUL.gra"),
        ("COM1.gra", "_COM1.gra"),
        ("lpt9.gra", "_lpt9.gra"),
    ],
)
def test_safe_gra_filename_rules(raw: str, expected: str) -> None:
    result = safe_gra_filename(raw)
    assert result == expected
    assert result.endswith(".gra")
    assert len(result) <= MAX_FILENAME_LEN


def test_safe_gra_filename_truncates_long_names_cleanly() -> None:
    long_ascii = "a" * 120 + ".gra"
    res_ascii = safe_gra_filename(long_ascii)
    assert len(res_ascii) == MAX_FILENAME_LEN
    assert res_ascii.endswith(".gra")

    long_jp = "吸光度測定結果" * 30 + ".gra"
    res_jp = safe_gra_filename(long_jp)
    assert len(res_jp) <= MAX_FILENAME_LEN
    assert res_jp.endswith(".gra")

    long_reserved = "CON." + "x" * 100 + ".gra"
    res_res = safe_gra_filename(long_reserved)
    assert len(res_res) <= MAX_FILENAME_LEN
    assert res_res.startswith("_CON.")
    assert res_res.endswith(".gra")

    trailing_dot_at_cut = "a" * 75 + ".bbb.gra"
    res_dot = safe_gra_filename(trailing_dot_at_cut)
    assert res_dot == "a" * 75 + ".gra"


def test_create_edit_file_writes_gra_and_info_json(tmp_path: Path) -> None:
    base = tmp_path / "editing"
    data = json.dumps({"title": "test", "x": [1, 2]}).encode("utf-8")
    created = create_edit_file(base, "p1", "a:b/吸光度.gra", data)

    assert created.folder.parent == base
    assert len(created.folder.name) == 32
    assert created.file_name == "a_b_吸光度.gra"
    assert created.path == created.folder / "a_b_吸光度.gra"
    assert created.path.read_bytes() == data
    assert created.taken_sha256 == data_sha256(data)
    assert file_matches_bytes(created.path, data)
    assert not file_matches_bytes(created.path, data + b" ")

    info = read_edit_info(created.folder)
    assert info is not None
    assert (info.project_id, info.file_name, info.taken_sha256) == ("p1", "a_b_吸光度.gra", data_sha256(data))
    # 一時ファイルが残っていないこと
    assert {p.name for p in created.folder.iterdir()} == {"a_b_吸光度.gra", INFO_FILE_NAME}


def test_write_and_read_edit_info_handles_corrupt_or_missing(tmp_path: Path) -> None:
    assert read_edit_info(tmp_path) is None
    write_edit_info(tmp_path, "proj1", "g.gra", "abc123")
    info = read_edit_info(tmp_path)
    assert info is not None and info.taken_sha256 == "abc123"

    for bad in ("", "[]", "{}", '{"project_id": "p", "file_name": 1, "taken_sha256": "x"}', "not json"):
        (tmp_path / INFO_FILE_NAME).write_text(bad, encoding="utf-8")
        assert read_edit_info(tmp_path) is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (b"{}", True),
        (b'{"a": 1, "b": [2, 3]}', True),
        (b"", False),
        (b"   ", False),
        (b"[]", False),
        (b'"text"', False),
        (b"123", False),
        (b"{broken", False),
        (b"\xff\xfe", False),
    ],
)
def test_is_valid_gra_bytes(raw: bytes, expected: bool) -> None:
    assert is_valid_gra_bytes(raw) is expected


def test_read_stable_gra_handles_valid_invalid_missing_and_changing(tmp_path: Path, monkeypatch) -> None:
    missing = tmp_path / "missing.gra"
    assert read_stable_gra(missing).status == "missing"

    target = tmp_path / "g.gra"
    valid_bytes = b'{"ok": true}'
    target.write_bytes(valid_bytes)
    res_ok = read_stable_gra(target)
    assert res_ok.status == "ok" and res_ok.data == valid_bytes and res_ok.stamp == file_stamp(target)

    for bad in (b"", b"[1, 2]", b"{bad"):
        target.write_bytes(bad)
        res_bad = read_stable_gra(target)
        assert res_bad.status == "invalid" and res_bad.data is None

    # 読む前と後で更新時刻と大きさが違えば changing を返し、書きかけを返さない
    target.write_bytes(valid_bytes)
    stamps = iter([(100, 12), (200, 24)])
    monkeypatch.setattr(graph_edit, "file_stamp", lambda _p: next(stamps))
    res_changing = read_stable_gra(target)
    assert res_changing.status == "changing" and res_changing.data is None


def test_remove_edit_folder_if_clean_guards_changes_extras_and_outside_paths(tmp_path: Path) -> None:
    base = tmp_path / "editing"
    data = b'{"v": 1}'
    created = create_edit_file(base, "j1", "a.gra", data)
    assert is_owned_edit_folder(base, created.folder)

    # 1 バイトでも違えば残す
    created.path.write_bytes(b'{"v": 2}')
    assert not remove_edit_folder_if_clean(base, created.folder, created.file_name, created.taken_sha256)
    assert created.folder.exists()

    # 元に戻しても、余計なファイルがあれば残す
    created.path.write_bytes(data)
    extra = created.folder / "temp.tmp"
    extra.write_bytes(b"writing")
    assert not remove_edit_folder_if_clean(base, created.folder, created.file_name, created.taken_sha256)
    assert created.folder.exists()
    extra.unlink()

    # 一致して余計なファイルが無ければ消える
    assert remove_edit_folder_if_clean(base, created.folder, created.file_name, created.taken_sha256)
    assert not created.folder.exists()
    assert base.exists()

    # editing 自体や外側のフォルダ、32桁 hex 以外のフォルダは決して消さない
    outside = tmp_path / ("a" * 32)
    outside.mkdir()
    (outside / "a.gra").write_bytes(data)
    write_edit_info(outside, "j1", "a.gra", data_sha256(data))
    assert not is_owned_edit_folder(base, outside)
    assert not remove_edit_folder_if_clean(base, outside, "a.gra", data_sha256(data))
    assert outside.exists()

    non_uuid = base / "not-a-uuid"
    non_uuid.mkdir()
    (non_uuid / "a.gra").write_bytes(data)
    write_edit_info(non_uuid, "j1", "a.gra", data_sha256(data))
    assert not is_owned_edit_folder(base, non_uuid)
    assert not remove_edit_folder_if_clean(base, non_uuid, "a.gra", data_sha256(data))
    assert non_uuid.exists()

    assert not is_owned_edit_folder(base, base)
    assert not remove_edit_folder_if_clean(base, base, "a.gra", data_sha256(data))

    # os.replace で同じフォルダに置き換えてもスタンプが更新され安全に読める
    created2 = create_edit_file(base, "j1", "b.gra", data)
    tmp = created2.folder / "next.tmp"
    new_data = b'{"v": 2, "replaced": true}'
    tmp.write_bytes(new_data)
    os.replace(tmp, created2.path)
    assert read_stable_gra(created2.path).data == new_data
    assert not remove_edit_folder_if_clean(base, created2.folder, created2.file_name, created2.taken_sha256)
