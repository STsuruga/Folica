"""Graphica の「Folica に送る」の使い(`Folica.exe --add-graph ファイル.gra`)。約束は docs/receive-protocol.md。

開いている Folica に渡して、すぐ終わる。開いていなければ、Folica を起動してから渡す。
呼んだ側は、この使いが終わったら、渡したファイルを消してよい。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterable
from pathlib import Path

from PySide6.QtCore import QLockFile
from PySide6.QtNetwork import QLocalSocket

from folica.render.launch import outside

FLAG = "--add-graph"
NAME = "Folica-Receive-"  # 受け口の名前。後ろに、窓を持つプロセスの番号が付く
RECEIVED, BAD_FILE, NO_ANSWER = 0, 2, 3
START_WAIT_S = 60.0
_ANSWER_WAIT_MS = 60_000
_CONNECT_WAIT_MS = 2_000


def run(args: list[str]) -> int:
    return send(Path(args[0]).absolute()) if len(args) == 1 else BAD_FILE


def open_names(prefix: str = NAME) -> list[str]:
    """開いている Folica の受け口。手前の窓が先。"""
    if sys.platform != "win32":
        return []
    found = [n for n in os.listdir("\\\\.\\pipe\\") if n.startswith(prefix) and n[len(prefix):].isdigit()]
    order = {pid: i for i, pid in enumerate(dict.fromkeys(_window_owners()))}
    return sorted(found, key=lambda n: order.get(int(n[len(prefix):]), len(order)))


def _window_owners() -> Iterable[int]:
    """見えている窓を持つプロセスの番号を、手前から。"""
    import ctypes
    from ctypes import wintypes

    user32, owners = ctypes.WinDLL("user32"), []
    kind = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def note(window: int, _: int) -> bool:
        if user32.IsWindowVisible(wintypes.HWND(window)):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(wintypes.HWND(window), ctypes.byref(pid))
            owners.append(pid.value)
        return True

    user32.EnumWindows(kind(note), 0)
    return owners


def start_folica() -> None:
    command = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "folica"]
    with outside():
        subprocess.Popen(command, close_fds=True)  # noqa: S603


def send(path: Path, *, prefix: str = NAME, start: Callable[[], None] = start_folica, wait_s: float = START_WAIT_S) -> int:
    try:
        if path.suffix.lower() != ".gra" or path.stat().st_size == 0:
            return BAD_FILE
    except OSError:
        return BAD_FILE
    # 続けて2回押されたとき、Folica を2つ起動しない
    lock = QLockFile(str(Path(tempfile.gettempdir()) / f"{prefix}sending.lock"))
    lock.setStaleLockTime(0)  # 持ち主が動いている間は、長くかかっても奪わない
    if not lock.tryLock(int(wait_s * 1000)):
        return NO_ANSWER
    try:
        for name in open_names(prefix):
            if (answer := _hand_over(name, prefix, path)) is not None:
                return answer
        before = set(open_names(prefix))
        try:
            start()
        except OSError:
            return NO_ANSWER
        end = time.monotonic() + wait_s
        while time.monotonic() < end:
            for name in open_names(prefix):
                if name not in before and (answer := _hand_over(name, prefix, path)) is not None:
                    return answer
            time.sleep(0.1)
        return NO_ANSWER
    finally:
        lock.unlock()


def _hand_over(name: str, prefix: str, path: Path) -> int | None:
    """渡して、返事を待つ。None は、その窓につながらなかった(まだ何も渡していない)。"""
    socket = QLocalSocket()
    socket.connectToServer(name)
    if not socket.waitForConnected(_CONNECT_WAIT_MS):
        return None
    _allow_front(int(name[len(prefix):]))
    socket.write(json.dumps({"add_graph": str(path)}).encode("ascii") + b"\n")
    socket.flush()
    got, end = b"", time.monotonic() + _ANSWER_WAIT_MS / 1000
    while b"\n" not in got and time.monotonic() < end:
        if not socket.waitForReadyRead(500) and socket.state() != QLocalSocket.LocalSocketState.ConnectedState:
            break
        got += bytes(socket.readAll().data())
    # 渡した後に返事が無くても、ほかの窓には渡さない。同じグラフが2か所に置かれるため
    return {b"ok": RECEIVED, b"bad": BAD_FILE}.get(got.strip(), NO_ANSWER)


def _allow_front(pid: int) -> None:
    """相手の窓が、自分で手前に出られるようにする。Windows は、今使っている側からの許しが無いと出さない。"""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.AllowSetForegroundWindow(pid)
