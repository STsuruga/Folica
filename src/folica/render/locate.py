"""描く役のある Graphica を探す。古い版は、ふつうの窓が開いてしまうので、決して起動しない。"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from pathlib import Path

SOURCE_ENV = "FOLICA_GRAPHICA"  # 開発用: 公開前の Graphica を、ソースのフォルダから動かす
_INSTALL_KEY = r"Software\Graphica\Install"
_UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{6B0C2F4E-9A1D-4E7B-8C53-5F2D7E9A1B64}_is1"

NOT_FOUND = "グラフを描ける Graphica が見つかりません。新しい Graphica を入れてください。"
REINSTALL = "入っている Graphica が古いか、壊れています。新しい Graphica を入れ直してください。"

ReadValue = Callable[[str, str, str], str | None]  # (HKCU か HKLM, 場所, 名前) → 値


class GraphicaUnavailable(Exception):
    """描く役を起動できない。文は、そのまま画面に出せる。"""


def _read_registry(hive: str, key: str, name: str) -> str | None:
    if sys.platform != "win32":
        return None
    import winreg

    root = winreg.HKEY_CURRENT_USER if hive == "HKCU" else winreg.HKEY_LOCAL_MACHINE
    try:
        with winreg.OpenKey(root, key, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as handle:
            value, _ = winreg.QueryValueEx(handle, name)
    except OSError:
        return None
    return value if isinstance(value, str) else None


def find_graphica(read: ReadValue = _read_registry) -> tuple[str, ...]:
    """描く役を起動する命令。無ければ GraphicaUnavailable。"""
    if source := os.environ.get(SOURCE_ENV):
        main = Path(source) / "main.py"
        if not main.is_file():
            raise GraphicaUnavailable(f"{SOURCE_ENV} の場所に main.py がありません。")
        return (sys.executable, str(main))
    for hive in ("HKCU", "HKLM"):
        exe, version = read(hive, _INSTALL_KEY, "ExePath"), read(hive, _INSTALL_KEY, "Version")
        if not exe or not version:
            continue
        # 古い版を上から入れ直すと、描く役の登録だけが新しいまま残る。インストーラーの記録と比べて見分ける
        installed = read(hive, _UNINSTALL_KEY, "DisplayVersion")
        if (installed is not None and installed != version) or not Path(exe).is_file():
            raise GraphicaUnavailable(REINSTALL)
        return (exe,)
    raise GraphicaUnavailable(NOT_FOUND)


def editor_command(path: Path | str, read: ReadValue = _read_registry) -> tuple[str, ...] | None:
    """Graphica をふつうの窓で開く命令。見つからなければ None(関連付けで開く)。描く役と違い古い版も可。"""
    target = str(path)
    if source := os.environ.get(SOURCE_ENV):
        main = Path(source) / "main.py"
        if main.is_file():
            return (sys.executable, str(main), target)
    for hive in ("HKCU", "HKLM"):
        exe = read(hive, _INSTALL_KEY, "ExePath")
        if exe and Path(exe).is_file():
            return (exe, target)
    return None
