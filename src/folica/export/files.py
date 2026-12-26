"""書き出したファイルを、確かめてから置き換える。途中で失敗しても、前のファイルは変わらない。"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Callable
from pathlib import Path

LOCKED_FILE_MESSAGE = "ほかのソフトで開いているかもしれません。閉じてから、もう一度書き出してください。"


class ExportError(Exception):
    """str(exc) は、そのまま画面に出せる日本語。"""


def check_target(target: Path) -> None:
    if not target.parent.is_dir():
        raise ExportError("書き出し先のフォルダが見つかりません。場所を確認してから、もう一度書き出してください。")
    if target.is_dir():
        raise ExportError("同じ名前のフォルダがあるため、書き出せませんでした。別の名前を選んでください。")


def save_checked(target: Path, data: bytes, verify: Callable[[Path], None], kind: str) -> None:
    """一時ファイルに書き、verify で読み直して確かめてから、target に置く。kind は「PDF」など。"""
    failed = f"{kind} を書き出せませんでした。保存先の空き容量や場所を確認してから、もう一度書き出してください。"
    temp: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("wb", dir=target.parent, prefix=".folica-export-", suffix=".tmp", delete=False) as f:
            temp = Path(f.name)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        verify(temp)
        os.replace(temp, target)
        temp = None
    except OSError as exc:
        locked = isinstance(exc, PermissionError) or getattr(exc, "winerror", None) in (5, 32, 33)
        raise ExportError(LOCKED_FILE_MESSAGE if locked else failed) from exc
    finally:
        if temp is not None:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass
