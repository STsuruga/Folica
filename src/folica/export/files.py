"""書き出したファイルを、確かめてから置き換える。途中で失敗しても、前のファイルは変わらない。"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from folica.model.document import Document, Page
from folica.model.sheets import sheet_label

LOCKED_FILE_MESSAGE = "ほかのソフトで開いているかもしれません。閉じてから、もう一度書き出してください。"


class ExportError(Exception):
    """str(exc) は、そのまま画面に出せる日本語。"""


@dataclass(frozen=True)
class PreparedFile:
    target: Path
    data: bytes
    verify: Callable[[Path], None]
    kind: str


def label_for_sheet(doc: Document | None, page: Page) -> str:
    if doc is not None and any(p.id == page.id for p in doc.pages):
        return sheet_label(doc, page)
    return page.name


def with_sheet_label(exc: ExportError, sheet: str) -> ExportError:
    if not sheet:
        return exc
    msg = str(exc)
    if msg.startswith(f"シート「{sheet}」"):
        return exc
    prefix = f"シート「{sheet}」の" if msg.startswith("「") else f"シート「{sheet}」: "
    return ExportError(f"{prefix}{msg}")


def check_target(target: Path) -> None:
    if not target.parent.is_dir():
        raise ExportError("書き出し先のフォルダが見つかりません。場所を確認してから、もう一度書き出してください。")
    if target.is_dir():
        raise ExportError("同じ名前のフォルダがあるため、書き出せませんでした。別の名前を選んでください。")


def save_checked(target: Path, data: bytes, verify: Callable[[Path], None], kind: str) -> None:
    """一時ファイルに書き、verify で読み直して確かめてから、target に置く。kind は「PDF」など。"""
    save_all_checked((PreparedFile(Path(target), data, verify, kind),))


def save_all_checked(files: Sequence[PreparedFile]) -> None:
    """全部の一時ファイルを書いて確かめてから、順に target へ置く。途中で失敗したら、置けた分と残りを知らせる。"""
    if not files:
        return
    for item in files:
        check_target(item.target)
    temps: list[Path | None] = [None] * len(files)
    placed: list[Path] = []
    try:
        for idx, item in enumerate(files):
            failed = f"{item.kind} を書き出せませんでした。保存先の空き容量や場所を確認してから、もう一度書き出してください。"
            try:
                with tempfile.NamedTemporaryFile(
                    "wb", dir=item.target.parent, prefix=".folica-export-", suffix=".tmp", delete=False,
                ) as f:
                    temp = Path(f.name)
                    temps[idx] = temp
                    f.write(item.data)
                    f.flush()
                    os.fsync(f.fileno())
                item.verify(temp)
            except OSError as exc:
                locked = isinstance(exc, PermissionError) or getattr(exc, "winerror", None) in (5, 32, 33)
                raise ExportError(LOCKED_FILE_MESSAGE if locked else failed) from exc

        for idx, item in enumerate(files):
            temp = temps[idx]
            assert temp is not None
            failed = f"{item.kind} を書き出せませんでした。保存先の空き容量や場所を確認してから、もう一度書き出してください。"
            try:
                os.replace(temp, item.target)
                temps[idx] = None
                placed.append(item.target)
            except OSError as exc:
                locked = isinstance(exc, PermissionError) or getattr(exc, "winerror", None) in (5, 32, 33)
                reason = LOCKED_FILE_MESSAGE if locked else failed
                if not placed:
                    raise ExportError(reason) from exc
                done_names = "、".join(f"「{p.name}」" for p in placed)
                left_names = "、".join(f"「{rest.target.name}」" for rest in files[idx:])
                raise ExportError(f"{reason}\n書き出せたもの: {done_names}\nまだのもの: {left_names}") from exc
    finally:
        for temp in temps:
            if temp is not None:
                try:
                    temp.unlink(missing_ok=True)
                except OSError:
                    pass
