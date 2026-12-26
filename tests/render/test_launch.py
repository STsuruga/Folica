"""まとめた Folica から Graphica を起動するとき、Folica の部品の場所を渡さないこと。"""

from __future__ import annotations

import os
import sys

import pytest

from folica.render.launch import outside, without_our_parts

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows の起動のしかた")


@windows_only
def test_only_our_places_are_removed() -> None:
    env = {
        "Path": r"C:\App\_internal;C:\Windows;c:\app\_INTERNAL\PySide6;C:\App\_internal2;;C:\App",
        "QT_PLUGIN_PATH": r"C:\App\_internal\PySide6\plugins", "QML2_IMPORT_PATH": r"D:\mine\qml", "_PYI_ARCHIVE_FILE": "x", "HOME": "h",
    }
    assert without_our_parts(env, r"C:\App\_internal") == {
        "Path": r"C:\Windows;C:\App\_internal2;;C:\App", "QML2_IMPORT_PATH": r"D:\mine\qml", "HOME": "h",
    }


@windows_only
def test_bundled_app_hides_its_parts_only_while_starting(tmp_path, monkeypatch) -> None:
    home = str(tmp_path / "_internal")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", home, raising=False)
    monkeypatch.setenv("QT_PLUGIN_PATH", home + r"\PySide6\plugins")
    monkeypatch.setenv("PATH", home + os.pathsep + os.environ["PATH"])
    calls: list[str | None] = []

    class _Function:
        argtypes = None

        def __call__(self, folder: str | None) -> int:
            calls.append(folder)
            return 1

    import ctypes

    monkeypatch.setattr(ctypes.windll.kernel32, "SetDllDirectoryW", _Function())
    before = dict(os.environ)
    with pytest.raises(OSError), outside():
        assert "QT_PLUGIN_PATH" not in os.environ and home not in os.environ["PATH"] and calls == [None]
        raise OSError("起動できない")
    assert dict(os.environ) == before and calls == [None, home], "失敗しても元に戻す"


def test_nothing_changes_during_development(monkeypatch) -> None:
    monkeypatch.setenv("QT_PLUGIN_PATH", "そのまま")
    before = dict(os.environ)
    with outside():
        assert dict(os.environ) == before
