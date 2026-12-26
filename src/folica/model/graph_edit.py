"""Graphica で直すときの作業用ファイルと info.json の読み書き・検証(PySide6 に依存しない)。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from uuid import uuid4

from folica.model.document import Id

MAX_FILENAME_LEN = 80
INFO_FILE_NAME = "info.json"
_GRA_SUFFIX = ".gra"
_MAX_STEM_LEN = MAX_FILENAME_LEN - len(_GRA_SUFFIX)
_INVALID_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_SESSION_DIR_RE = re.compile(r"^[0-9a-f]{32}$")
_WINDOWS_RESERVED = frozenset({
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
})

Stamp = tuple[int, int]  # (st_mtime_ns, st_size)
FileSignature = tuple[int, int, int]  # (st_mtime_ns, st_size, st_ino)
ReadStatus = Literal["ok", "missing", "changing", "invalid"]


@dataclass(frozen=True)
class EditInfo:
    """作業用フォルダに置く info.json の中身。"""

    project_id: Id
    file_name: str
    taken_sha256: str


@dataclass(frozen=True)
class EditFile:
    """作業用フォルダに書き出した .gra ファイルの情報。"""

    folder: Path
    path: Path
    project_id: Id
    file_name: str
    taken_sha256: str
    signature: FileSignature | None


@dataclass(frozen=True)
class StableReadResult:
    """作業用 .gra の読み込み結果。"""

    status: ReadStatus
    data: bytes | None = None
    stamp: Stamp | None = None
    signature: FileSignature | None = None


def safe_gra_filename(file_name: str) -> str:
    """作業用 .gra の安全なファイル名を返す(拡張子は .gra、80 字まで、Windows 予約名回避)。"""
    cleaned = _INVALID_CHARS_RE.sub("_", file_name).strip().rstrip(".")
    stem = cleaned[: -len(_GRA_SUFFIX)] if cleaned.lower().endswith(_GRA_SUFFIX) else cleaned
    stem = stem.strip().rstrip(".")
    if len(stem) > _MAX_STEM_LEN:
        stem = stem[:_MAX_STEM_LEN].strip().rstrip(".")
    if stem and stem.split(".", 1)[0].strip().upper() in _WINDOWS_RESERVED:
        stem = f"_{stem}"[:_MAX_STEM_LEN].strip().rstrip(".")
    if not stem:
        stem = "graph"
    return f"{stem}{_GRA_SUFFIX}"


def data_sha256(data: bytes) -> str:
    """バイト列の SHA-256(小文字 16 進)を返す。"""
    return hashlib.sha256(data).hexdigest()


def file_signature(path: Path) -> FileSignature | None:
    """通常ファイルの (更新時刻 ns, 大きさ, inode) を返す。無いか読めなければ None。"""
    try:
        st = path.stat()
    except (OSError, ValueError):
        return None
    if not stat.S_ISREG(st.st_mode):
        return None
    return (st.st_mtime_ns, st.st_size, st.st_ino)


def file_stamp(path: Path) -> Stamp | None:
    """通常ファイルの (更新時刻 ns, 大きさ) を返す。無いか読めなければ None。"""
    sig = file_signature(path)
    return None if sig is None else (sig[0], sig[1])


def is_valid_gra_bytes(data: bytes) -> bool:
    """空でなく、JSON として読めて、いちばん外が {} か確かめる。"""
    if not data:
        return False
    try:
        parsed = json.loads(data)
    except (UnicodeDecodeError, ValueError):
        return False
    return isinstance(parsed, dict)


def _atomic_write_bytes(target: Path, data: bytes) -> None:
    """同じフォルダに別名で書いて閉じてから os.replace で置き換える。"""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.parent / f".folica-edit-{uuid4().hex[:8]}.tmp"
    try:
        with tmp.open("wb") as stream:
            stream.write(data)
        os.replace(tmp, target)
    except OSError:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def write_edit_info(edit_dir: Path, project_id: Id, file_name: str, taken_sha256: str) -> None:
    """作業用フォルダの info.json を安全な手順で書く。"""
    payload = json.dumps(
        {"project_id": project_id, "file_name": file_name, "taken_sha256": taken_sha256},
        ensure_ascii=False,
    ).encode("utf-8")
    _atomic_write_bytes(edit_dir / INFO_FILE_NAME, payload)


def read_edit_info(edit_dir: Path) -> EditInfo | None:
    """作業用フォルダの info.json を読む。壊れているか無ければ None。"""
    try:
        raw = json.loads((edit_dir / INFO_FILE_NAME).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    project_id = raw.get("project_id")
    file_name = raw.get("file_name")
    taken_sha256 = raw.get("taken_sha256")
    if not (isinstance(project_id, str) and isinstance(file_name, str) and isinstance(taken_sha256, str)):
        return None
    if not project_id or not file_name or not taken_sha256:
        return None
    return EditInfo(project_id=project_id, file_name=file_name, taken_sha256=taken_sha256)


def create_edit_file(base_folder: Path, project_id: Id, file_name: str, data: bytes) -> EditFile:
    """editing/<uuid4().hex>/<安全な名前> に .gra と info.json を書く。"""
    folder = base_folder / uuid4().hex
    folder.mkdir(parents=True, exist_ok=True)
    safe_name = safe_gra_filename(file_name)
    path = folder / safe_name
    digest = data_sha256(data)
    _atomic_write_bytes(path, data)
    write_edit_info(folder, project_id, safe_name, digest)
    return EditFile(
        folder=folder,
        path=path,
        project_id=project_id,
        file_name=safe_name,
        taken_sha256=digest,
        signature=file_signature(path),
    )


def file_matches_bytes(path: Path, expected: bytes) -> bool:
    """ファイルが存在して中身が expected と完全に一致するか調べる。"""
    try:
        st = path.stat()
        if not stat.S_ISREG(st.st_mode) or st.st_size != len(expected):
            return False
        return path.read_bytes() == expected
    except (OSError, ValueError):
        return False


def read_stable_gra(path: Path) -> StableReadResult:
    """読む前後で更新時刻と大きさが一致することと、JSON の形({})を確かめて読む。"""
    before = file_stamp(path)
    if before is None:
        return StableReadResult("missing")
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return StableReadResult("missing")
    except OSError:
        return StableReadResult("invalid", stamp=before)
    after = file_stamp(path)
    if after is None:
        return StableReadResult("missing")
    if before != after:
        return StableReadResult("changing", stamp=after)
    sig = file_signature(path)
    if sig is None:
        return StableReadResult("missing")
    if sig[:2] != after:
        return StableReadResult("changing", stamp=sig[:2])
    if not is_valid_gra_bytes(data):
        return StableReadResult("invalid", stamp=after, signature=sig)
    return StableReadResult("ok", data=data, stamp=after, signature=sig)


def is_owned_edit_folder(base_folder: Path, edit_dir: Path) -> bool:
    """edit_dir が base_folder 直下の、自分で作った形式の作業用フォルダか確かめる。"""
    if not _SESSION_DIR_RE.fullmatch(edit_dir.name):
        return False
    try:
        if edit_dir.is_symlink() or not edit_dir.is_dir():
            return False
        base_resolved = base_folder.resolve()
        target_resolved = edit_dir.resolve()
    except OSError:
        return False
    return target_resolved != base_resolved and target_resolved.parent == base_resolved


def remove_edit_folder_if_clean(base_folder: Path, edit_dir: Path, file_name: str, taken_sha256: str) -> bool:
    """中身が taken_sha256 と完全一致し、想定外のファイルが無い作業用フォルダだけ消す。消したら True。"""
    if not is_owned_edit_folder(base_folder, edit_dir):
        return False
    allowed = {file_name, INFO_FILE_NAME}
    try:
        entries = list(edit_dir.iterdir())
    except OSError:
        return False
    if any(entry.name not in allowed or entry.is_symlink() or not entry.is_file() for entry in entries):
        return False
    target = edit_dir / file_name
    try:
        if not target.is_file():
            return False
        current = target.read_bytes()
    except OSError:
        return False
    if data_sha256(current) != taken_sha256:
        return False
    info_path = edit_dir / INFO_FILE_NAME
    if info_path.exists():
        info = read_edit_info(edit_dir)
        if info is None or info.taken_sha256 != taken_sha256:
            return False
    try:
        info_path.unlink(missing_ok=True)
        target.unlink()
        edit_dir.rmdir()
    except OSError:
        return False
    return True
