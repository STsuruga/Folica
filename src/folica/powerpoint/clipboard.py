"""クリップボードに置く、中身を覚えて戻す。クリップボードに触るのは、このファイルだけ。"""

import sys
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

FORMAT_NAME = "Art::GVML ClipFormat"
_TRIES, _WAIT = 20, 0.05  # ほかのアプリが使っている間、1秒まで待つ
_TEXT, _DIB = 13, 8
# Windows が互いに作り直す形。1つ戻せば、残りも戻る
_SAME_AS = {1: _TEXT, 7: _TEXT, 13: _TEXT, 16: _TEXT, 2: _DIB, 8: _DIB, 17: _DIB}
_REGISTERED = 0xC000  # これ以上は、アプリが名前を付けた形
# 元のアプリに頼って中身を渡す形(Office やエクスプローラーなど)。写しを取っても、元と同じには戻らない
_FROM_APP = {"DataObject", "Ole Private Data", FORMAT_NAME}
_PLAIN = {"HTML Format", "Rich Text Format"}


class ClipboardError(Exception):
    """クリップボードに置けない。文は、そのまま画面に出せる。"""


@dataclass(frozen=True)
class Kept:
    """覚えた中身。complete が False なら、戻しても元と同じにはならない。"""

    data: Mapping[int, Any]
    complete: bool


@contextmanager
def _opened() -> Iterator[Any]:
    if sys.platform != "win32":
        raise ClipboardError("PowerPoint とのやりとりは、Windows だけで使えます。")
    import pywintypes
    import win32clipboard

    for left in reversed(range(_TRIES)):
        try:
            win32clipboard.OpenClipboard()
            break
        except pywintypes.error as e:
            if not left:
                raise ClipboardError("ほかのアプリがクリップボードを使っているので、コピーできませんでした。少し待ってください。") from e
            time.sleep(_WAIT)
    try:
        yield win32clipboard
    except pywintypes.error as e:
        raise ClipboardError("クリップボードに置けませんでした。もう一度やり直してください。") from e
    finally:
        win32clipboard.CloseClipboard()


def put_shapes(package: bytes) -> int:
    """clip_format.pack で作ったものを置く。前にあった中身は消える。返り値は put_back に渡す番号。"""
    with _opened() as board:
        kind = board.RegisterClipboardFormat(FORMAT_NAME)
        board.EmptyClipboard()
        board.SetClipboardData(kind, package)
    return board.GetClipboardSequenceNumber()


def _kinds(board) -> Iterator[tuple[int, str]]:
    kind = 0
    while kind := board.EnumClipboardFormats(kind):
        yield kind, board.GetClipboardFormatName(kind) if kind >= _REGISTERED else ""


def can_put_back() -> bool:
    """今の中身を、覚えて元どおりに戻せるか。中身は読まない。"""
    with _opened() as board:
        return all(kind in _SAME_AS or (name and name not in _FROM_APP) for kind, name in _kinds(board))


def remember() -> Kept:
    """今の中身を覚える。元どおりに戻せないものが入っていれば、文字と画像だけを覚える。"""
    import pywintypes

    with _opened() as board:
        kinds = list(_kinds(board))
        complete = all(kind in _SAME_AS or (name and name not in _FROM_APP) for kind, name in kinds)
        data = {}
        for kind, name in kinds:
            if kind not in _SAME_AS and not (name if complete else name in _PLAIN):
                continue
            kind = _SAME_AS.get(kind, kind)
            if kind in data:
                continue
            try:
                data[kind] = board.GetClipboardData(kind)
            except (pywintypes.error, TypeError):
                complete = False
        return Kept(data, complete)


def is_still(ours: int) -> bool:
    """自分が置いたもののままか。"""
    with _opened() as board:
        return board.GetClipboardSequenceNumber() == ours


def put_back(kept: Kept, ours: int) -> bool:
    """覚えた中身を戻す。ours(自分が置いたときの番号)の後に誰かがコピーしていたら、そちらを残して False。"""
    with _opened() as board:
        if board.GetClipboardSequenceNumber() != ours:
            return False
        board.EmptyClipboard()
        for kind, data in kept.data.items():
            if data is not None:
                board.SetClipboardData(kind, data)
    return True
