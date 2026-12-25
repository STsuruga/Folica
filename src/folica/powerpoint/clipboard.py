"""クリップボードに置く。Windows だけの部分は、このファイルにまとめる。"""

import sys
import time

FORMAT_NAME = "Art::GVML ClipFormat"
_TRIES, _WAIT = 20, 0.05  # ほかのアプリが使っている間、1秒まで待つ


class ClipboardError(Exception):
    """クリップボードに置けない。文は、そのまま画面に出せる。"""


def put_shapes(package: bytes) -> None:
    """clip_format.pack で作ったものを置く。前にあった中身は消える。"""
    if sys.platform != "win32":
        raise ClipboardError("PowerPoint へのコピーは、Windows だけで使えます。")
    import pywintypes
    import win32clipboard

    kind = win32clipboard.RegisterClipboardFormat(FORMAT_NAME)
    for left in reversed(range(_TRIES)):
        try:
            win32clipboard.OpenClipboard()
            break
        except pywintypes.error as e:
            if not left:
                raise ClipboardError("ほかのアプリがクリップボードを使っているので、コピーできませんでした。少し待ってください。") from e
            time.sleep(_WAIT)
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(kind, package)
    except pywintypes.error as e:
        raise ClipboardError("クリップボードに置けませんでした。もう一度やり直してください。") from e
    finally:
        win32clipboard.CloseClipboard()
