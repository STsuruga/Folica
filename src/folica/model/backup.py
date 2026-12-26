"""自動保存の控えの読み書き(PySide6 に依存しない)。使っている人のファイルには触らない。"""

from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from folica.model.document import Document
from folica.model.storage import StorageError, save_document

_ID = re.compile(r"[0-9a-f]{8,32}")
_LEFTOVER_AGE_S = 24 * 60 * 60

Stamp = tuple[int, int]


@dataclass(frozen=True)
class Origin:
    """元のファイルと、開いた(保存した)ときの更新時刻・大きさ。"""

    path: Path
    stamp: Stamp

    @staticmethod
    def of(path: Path | None) -> Origin | None:
        stamp = _stamp(path) if path is not None else None
        return Origin(path, stamp) if path is not None and stamp is not None else None

    def is_unchanged(self) -> bool:
        return _stamp(self.path) == self.stamp


@dataclass(frozen=True)
class Backup:
    id: str
    path: Path
    saved_at: float
    name: str | None  # 名前を付けていない図は None
    origin: Origin | None


def _stamp(path: Path) -> Stamp | None:
    try:
        stat = path.stat()
    except (OSError, ValueError):
        return None
    return (stat.st_mtime_ns, stat.st_size)


def backup_path(folder: Path, backup_id: str) -> Path:
    return folder / f"{backup_id}.folica"


def _info_path(folder: Path, backup_id: str) -> Path:
    return folder / f"{backup_id}.json"


def write_backup(folder: Path, backup_id: str, candidates: Sequence[Document], origin: Origin | None) -> None:
    """candidates は、書きたい順。打ちかけの文字が入った図を保存できないときは、確定した図を書く。"""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        info = {} if origin is None else {"path": str(origin.path.absolute()), "stamp": list(origin.stamp)}
        temporary = folder / f"{backup_id}.json.tmp"
        temporary.write_text(json.dumps(info), encoding="utf-8")
        os.replace(temporary, _info_path(folder, backup_id))
    except OSError as exc:
        raise StorageError(f"控えを書けませんでした({exc})。") from exc
    for index, doc in enumerate(candidates):
        try:
            save_document(doc, backup_path(folder, backup_id))
            return
        except StorageError:
            if index == len(candidates) - 1:
                raise


def remove_backup(folder: Path, backup_id: str) -> None:
    """図の方から消す。途中で落ちても、何の図か分からない控えが残らない。"""
    for path in (backup_path(folder, backup_id), _info_path(folder, backup_id)):
        path.unlink(missing_ok=True)


def list_backups(folder: Path) -> tuple[Backup, ...]:
    """残っている控えを、新しい順に返す。"""
    found: list[Backup] = []
    try:
        paths = list(folder.glob("*.folica"))
    except OSError:
        return ()
    for path in paths:
        stamp = _stamp(path)
        if stamp is None or not _ID.fullmatch(path.stem):
            continue
        origin = _read_origin(_info_path(folder, path.stem))
        found.append(Backup(path.stem, path, stamp[0] / 1e9, origin.path.name if origin else None, origin))
    return tuple(sorted(found, key=lambda b: b.saved_at, reverse=True))


def _read_origin(path: Path) -> Origin | None:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        modified, size = raw["stamp"]
        if not isinstance(raw["path"], str) or not isinstance(modified, int) or not isinstance(size, int):
            return None
        return Origin(Path(raw["path"]), (modified, size))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def clean_leftovers(folder: Path) -> None:
    """控えを書いている途中で落ちたときの、書きかけを消す。今書いている別の Folica のものは残す。"""
    try:
        leftovers = [*folder.glob(".folica-tmp-*.tmp"), *folder.glob("*.json.tmp")]
    except OSError:
        return
    for path in leftovers:
        stamp = _stamp(path)
        if stamp is not None and time.time() - stamp[0] / 1e9 > _LEFTOVER_AGE_S:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
