"""ほかのプログラムを起動するときの準備。

配布用にまとめた Folica は、自分の部品の場所を環境に書き込んで動く。そのまま Graphica を起動すると、
Graphica が Folica の部品(版の違う Qt など)を読み込むことがあるので、起動する間だけ外す。
"""

from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager

_OURS = ("QT_PLUGIN_PATH", "QML2_IMPORT_PATH")


def without_our_parts(env: dict[str, str], folder: str) -> dict[str, str]:
    """env から、folder(まとめた部品の場所)を指すものだけを除く。"""
    home = os.path.normcase(os.path.normpath(folder))

    def ours(path: str) -> bool:
        path = os.path.normcase(os.path.normpath(path))
        return path == home or path.startswith(home + os.sep)

    kept = {k: v for k, v in env.items() if not (k.upper() in _OURS and ours(v)) and not k.upper().startswith("_PYI_")}
    for key in [k for k in kept if k.upper() == "PATH"]:
        kept[key] = os.pathsep.join(p for p in kept[key].split(os.pathsep) if not p or not ours(p))
    return kept


@contextmanager
def outside() -> Iterator[None]:
    """この中で、ほかのプログラムを起動する。開発中(Python で動かしているとき)は何もしない。"""
    folder = getattr(sys, "_MEIPASS", None)
    if not getattr(sys, "frozen", False) or folder is None:
        yield
        return
    import ctypes

    before = dict(os.environ)
    clean = without_our_parts(before, folder)
    set_folder = ctypes.windll.kernel32.SetDllDirectoryW
    set_folder.argtypes = [ctypes.c_wchar_p]
    _apply(clean)
    set_folder(None)
    try:
        yield
    finally:
        set_folder(folder)
        _apply(before)


def _apply(wanted: dict[str, str]) -> None:
    for key in [k for k in os.environ if k not in wanted]:
        del os.environ[key]
    for key, value in wanted.items():
        if os.environ.get(key) != value:
            os.environ[key] = value
