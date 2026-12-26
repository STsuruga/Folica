"""Graphica で直すときの作業用ファイルと info.json の読み書き・検証(PySide6 に依存しない)。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from uuid import uuid4

from folica.model.document import Document, Id
from folica.model.graph_names import numbered, own_names, split_ordinal

MAX_FILENAME_LEN = 80
INFO_FILE_NAME = "info.json"
CLEANUP_AGE_SECONDS = 7 * 24 * 60 * 60
_GRA_SUFFIX = ".gra"
# Graphica のタブで、元のファイルや、ほかのグラフと見分ける印。タブは長い名前の後ろを省くので、前に付ける
_EDIT_MARK_RE = re.compile(r"\[Folica(?: (\d{1,6}))?\] ")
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
LockRelease = Callable[[], None]
LockAcquirer = Callable[[Path, str], LockRelease | None]
Clock = Callable[[], float]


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


@dataclass(frozen=True)
class LeftoverEdit:
    """図に入っていない、作業用フォルダに残った .gra の情報。"""

    folder_id: str
    folder: Path
    path: Path
    project_id: Id
    file_name: str
    taken_sha256: str
    current_sha256: str
    saved_at: float

    @property
    def shown_name(self) -> str:
        """画面と図で使う名前。作業用の印は外す。"""
        return without_edit_mark(self.file_name)


def without_edit_mark(file_name: str) -> str:
    """作業用の印を、図の中の名前の形に戻す。Graphica で別名保存したり、送り返したりしたものにも付いている。"""
    number = 1
    while (found := _EDIT_MARK_RE.match(file_name)) and file_name[found.end():].lower() not in ("", _GRA_SUFFIX):
        file_name, number = file_name[found.end():], int(found[1] or 1)
    if number < 2:
        return file_name
    stem, suffix = _split_gra(file_name)
    return numbered(stem, number) + suffix


def edit_gra_filename(file_name: str) -> str:
    """作業用 .gra の名前。「名前 (2つ目)」は「[Folica 2] 名前.gra」になる。長い名前は後ろを縮める。"""
    stem, number = split_ordinal(_split_gra(without_edit_mark(file_name))[0])
    mark = "[Folica] " if number < 2 else f"[Folica {number}] "
    return mark + safe_gra_filename(stem, _MAX_STEM_LEN - len(mark))


def edit_file_names(doc: Document, opened: Mapping[Id, str] | None = None) -> dict[Id, str]:
    """中身ごとの作業用ファイルの名前。どれも重ならず、同じ図ならいつも同じ。

    opened は、もう開いている名前。Graphica のタブに残っているので、ほかの中身には使わない。
    """
    opened = opened or {}
    names = {project_id: edit_gra_filename(f"{name}{_GRA_SUFFIX}") for project_id, name in own_names(doc).items()}
    reserved, used = {n.casefold() for n in names.values()}, {n.casefold() for n in opened.values()}
    for project_id, name in names.items():
        if project_id in opened:
            names[project_id] = opened[project_id]
            continue
        if name.casefold() in used:
            base, number = split_ordinal(_split_gra(without_edit_mark(name))[0])[0], 2
            while (name := edit_gra_filename(numbered(base, number) + _GRA_SUFFIX)).casefold() in reserved | used:
                number += 1
            names[project_id] = name
        used.add(name.casefold())
    return names


def _split_gra(file_name: str) -> tuple[str, str]:
    at = -len(_GRA_SUFFIX)
    return (file_name[:at], file_name[at:]) if file_name.lower().endswith(_GRA_SUFFIX) else (file_name, "")


def safe_gra_filename(file_name: str, max_stem: int = _MAX_STEM_LEN) -> str:
    """安全な .gra のファイル名を返す(拡張子は .gra、80 字まで、Windows 予約名回避)。"""
    cleaned = _INVALID_CHARS_RE.sub("_", file_name).strip().rstrip(".")
    stem = cleaned[: -len(_GRA_SUFFIX)] if cleaned.lower().endswith(_GRA_SUFFIX) else cleaned
    stem = stem.strip().rstrip(".")
    if len(stem) > max_stem:
        stem = stem[:max_stem].strip().rstrip(".")
    if stem and stem.split(".", 1)[0].strip().upper() in _WINDOWS_RESERVED:
        stem = f"_{stem}"[:max_stem].strip().rstrip(".")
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


def write_gra_atomic(target: Path, data: bytes) -> None:
    """同じフォルダに別名で書いて閉じてから os.replace で置き換える。"""
    _atomic_write_bytes(target, data)


def _is_direct_child_name(name: str) -> bool:
    return bool(name) and name not in (".", "..") and "/" not in name and "\\" not in name and Path(name).name == name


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
    if not project_id or not _is_direct_child_name(file_name) or not taken_sha256:
        return None
    return EditInfo(project_id=project_id, file_name=file_name, taken_sha256=taken_sha256)


def create_edit_file(
    base_folder: Path,
    project_id: Id,
    file_name: str,
    data: bytes,
    *,
    folder_id: str | None = None,
) -> EditFile:
    """editing/<uuid4().hex>/<印を付けた安全な名前> に .gra と info.json を書く。"""
    fid = folder_id if folder_id is not None and _SESSION_DIR_RE.fullmatch(folder_id) else uuid4().hex
    folder = base_folder / fid
    folder.mkdir(parents=True, exist_ok=True)
    safe_name = edit_gra_filename(file_name)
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


def remove_edit_folder_if_clean(
    base_folder: Path,
    edit_dir: Path,
    file_name: str,
    taken_sha256: str,
    *,
    min_age_seconds: float | None = None,
    now: float | None = None,
) -> bool:
    """中身が taken_sha256 と一致し、info.json があり、想定外のファイルが無い作業用フォルダだけ消す。"""
    if not is_owned_edit_folder(base_folder, edit_dir) or not _is_direct_child_name(file_name):
        return False
    allowed = {file_name, INFO_FILE_NAME}
    try:
        entries = list(edit_dir.iterdir())
    except OSError:
        return False
    if any(entry.name not in allowed or entry.is_symlink() or not entry.is_file() for entry in entries):
        return False
    info_path = edit_dir / INFO_FILE_NAME
    target = edit_dir / file_name
    info_stamp = file_stamp(info_path)
    if info_stamp is None or info_path.is_symlink():
        return False
    info = read_edit_info(edit_dir)
    if info is None or info.file_name != file_name or info.taken_sha256 != taken_sha256:
        return False

    before_stamp = file_stamp(target)
    if before_stamp is None or target.is_symlink():
        return False
    if min_age_seconds is not None:
        current_time = time.time() if now is None else now
        if current_time - (before_stamp[0] / 1e9) <= min_age_seconds:
            return False
        if current_time - (info_stamp[0] / 1e9) <= min_age_seconds:
            return False

    try:
        current = target.read_bytes()
    except OSError:
        return False
    if file_stamp(target) != before_stamp:
        return False
    if data_sha256(current) != taken_sha256:
        return False

    # 消す直前に更新時刻と大きさをもう一度確かめ、.gra → info.json の順で消す
    if file_stamp(target) != before_stamp or file_stamp(info_path) != info_stamp:
        return False
    try:
        target.unlink()
        info_path.unlink()
        edit_dir.rmdir()
    except OSError:
        return False
    return True


def read_leftover_edit(base_folder: Path, edit_dir: Path) -> LeftoverEdit | None:
    """1 つの作業用フォルダが「拾えなかった保存」なら情報を返す。読めないか一致済みなら None。"""
    if not is_owned_edit_folder(base_folder, edit_dir):
        return None
    info_path = edit_dir / INFO_FILE_NAME
    if info_path.is_symlink():
        return None
    info = read_edit_info(edit_dir)
    if info is None:
        return None
    gra_path = edit_dir / info.file_name
    if gra_path.is_symlink():
        return None
    result = read_stable_gra(gra_path)
    if result.status != "ok" or result.data is None or result.stamp is None:
        return None
    current_sha = data_sha256(result.data)
    if current_sha == info.taken_sha256:
        return None
    return LeftoverEdit(
        folder_id=edit_dir.name,
        folder=edit_dir,
        path=gra_path,
        project_id=info.project_id,
        file_name=info.file_name,
        taken_sha256=info.taken_sha256,
        current_sha256=current_sha,
        saved_at=result.stamp[0] / 1e9,
    )


def list_leftover_edits(
    base_folder: Path,
    *,
    take_lock: LockAcquirer | None = None,
) -> tuple[LeftoverEdit, ...]:
    """base_folder 内の拾えなかった保存を新しい順に返す。鍵が取れないものと読めないものは除く。"""
    try:
        if not base_folder.is_dir():
            return ()
        entries = list(base_folder.iterdir())
    except OSError:
        return ()

    found: list[LeftoverEdit] = []
    for entry in entries:
        if not is_owned_edit_folder(base_folder, entry):
            continue
        release: LockRelease | None = None
        if take_lock is not None:
            release = take_lock(base_folder, entry.name)
            if release is None:
                continue
        try:
            leftover = read_leftover_edit(base_folder, entry)
            if leftover is not None:
                found.append(leftover)
        finally:
            if release is not None:
                release()
    return tuple(sorted(found, key=lambda item: item.saved_at, reverse=True))


def cleanup_old_edit_folders(
    base_folder: Path,
    *,
    take_lock: LockAcquirer | None = None,
    now: Clock | float | None = None,
    max_age_seconds: float = CLEANUP_AGE_SECONDS,
) -> tuple[Path, ...]:
    """図に入ったまま 7 日より長く変わっていない、他で使っていない作業用フォルダだけを片付ける。"""
    try:
        if not base_folder.is_dir():
            return ()
        entries = list(base_folder.iterdir())
    except OSError:
        return ()

    current_time = time.time() if now is None else (float(now()) if callable(now) else float(now))
    removed: list[Path] = []
    for entry in entries:
        if not is_owned_edit_folder(base_folder, entry):
            continue
        release: LockRelease | None = None
        if take_lock is not None:
            release = take_lock(base_folder, entry.name)
            if release is None:
                continue
        try:
            info = read_edit_info(entry)
            if info is None:
                continue
            if remove_edit_folder_if_clean(
                base_folder,
                entry,
                info.file_name,
                info.taken_sha256,
                min_age_seconds=max_age_seconds,
                now=current_time,
            ):
                removed.append(entry)
        finally:
            if release is not None:
                release()
    return tuple(removed)


def remove_edit_folder(
    base_folder: Path,
    edit_dir: Path,
    file_name: str,
    expected_sha256: str | None = None,
) -> bool:
    """ユーザーの確認後に、自分で作った作業用フォルダの .gra と info.json を安全に消す。"""
    if not is_owned_edit_folder(base_folder, edit_dir) or not _is_direct_child_name(file_name):
        return False
    info_path = edit_dir / INFO_FILE_NAME
    if info_path.is_symlink():
        return False
    info = read_edit_info(edit_dir)
    if info is None or info.file_name != file_name:
        return False
    target = edit_dir / file_name
    if target.is_symlink():
        return False
    before_stamp: Stamp | None = None
    if expected_sha256 is not None:
        before_stamp = file_stamp(target)
        if before_stamp is None:
            return False
        try:
            current = target.read_bytes()
        except OSError:
            return False
        if file_stamp(target) != before_stamp:
            return False
        if data_sha256(current) != expected_sha256:
            return False
    try:
        if expected_sha256 is not None:
            if file_stamp(target) != before_stamp:
                return False
            target.unlink()
        elif target.exists():
            target.unlink()
        info_path.unlink()
        try:
            edit_dir.rmdir()
        except OSError:
            pass
    except OSError:
        return False
    return True
