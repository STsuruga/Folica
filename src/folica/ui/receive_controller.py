"""Graphica から送られたグラフを受け取り、今のページに置く。"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Qt, QTimer
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from folica.model.document import Graph
from folica.model.graph_edit import without_edit_mark
from folica.receive import NAME

from .graph_drop import initial_graph_layout, read_gra_file

if TYPE_CHECKING:
    from .main_window import MainWindow

_MAX_MESSAGE = 100_000
_FIRST_MM, _STEP_MM, _STEPS = 10.0, 4.0, 12


class ReceiveController(QObject):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self._window = window
        self._waiting: list[tuple[str, bytes]] = []  # 受け取ったが、まだ置いていないもの
        self._buffers: dict[QLocalSocket, bytes] = {}
        self._server = QLocalServer(self)
        self._server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)  # ほかの利用者からは受け取らない
        self._server.newConnection.connect(self._on_connection)
        self._timer = QTimer(self, interval=200)
        self._timer.timeout.connect(self._place)

    def start(self, prefix: str = NAME) -> bool:
        return self._server.listen(f"{prefix}{os.getpid()}")

    def _on_connection(self) -> None:
        while (socket := self._server.nextPendingConnection()) is not None:
            self._buffers[socket] = b""
            socket.readyRead.connect(lambda s=socket: self._on_ready(s))
            socket.disconnected.connect(lambda s=socket: self._forget(s))
            self._on_ready(socket)

    def _forget(self, socket: QLocalSocket) -> None:
        if self._buffers.pop(socket, None) is not None:
            socket.deleteLater()

    def _on_ready(self, socket: QLocalSocket) -> None:
        if socket not in self._buffers:
            return
        self._buffers[socket] += bytes(socket.readAll().data())
        line, end, _ = self._buffers[socket].partition(b"\n")
        if not end:
            if len(line) > _MAX_MESSAGE:
                socket.abort()
            return
        self._buffers[socket] = b""
        socket.write(b"ok\n" if self._take(line) else b"bad\n")
        socket.flush()

    def _take(self, line: bytes) -> bool:
        """中身を読み終えてから返事をする。返事の後は、送った側がファイルを消してよい。"""
        try:
            path = Path(json.loads(line)["add_graph"])
        except (ValueError, KeyError, TypeError):
            return False
        data, _ = read_gra_file(path)
        if data is None:
            return False
        self._waiting.append((without_edit_mark(path.name), data))
        self._timer.start()
        QTimer.singleShot(0, self, self._come_front)
        return True

    def _busy(self) -> bool:
        """知らせや質問が出ている間と、引いている間は、図を変えない。"""
        return (
            QApplication.activeModalWidget() is not None or QApplication.activePopupWidget() is not None
            or QApplication.mouseButtons() != Qt.MouseButton.NoButton
        )

    def _place(self) -> None:
        if not self._waiting:
            self._timer.stop()
            return
        if self._busy():
            return
        items, self._waiting = self._waiting, []
        self._timer.stop()
        if self._window.graph_drop.place_gra_data(items, center_mm=self._free_center()):
            names = "、".join(f"「{Path(name).stem}」" for name, _ in items)
            self._window.show_toast(f"Graphica から{names}を受け取りました")

    def _free_center(self) -> tuple[float, float]:
        """続けて送ったとき、前のグラフの真上に重ねない。"""
        page = self._window.current_page
        w, h, _ = initial_graph_layout(page)
        used = [(i.x, i.y) for i in page.items if isinstance(i, Graph)]
        for step in range(_STEPS):
            x = min(_FIRST_MM + step * _STEP_MM, max(0.0, page.width - w))
            y = min(_FIRST_MM + step * _STEP_MM, max(0.0, page.height - h))
            if all(abs(x - a) > 0.1 or abs(y - b) > 0.1 for a, b in used):
                break
        return x + w / 2, y + h / 2

    def _come_front(self) -> None:
        window = self._window
        if window.isMinimized():
            window.setWindowState(window.windowState() & ~Qt.WindowState.WindowMinimized)
        window.raise_()
        window.activateWindow()
