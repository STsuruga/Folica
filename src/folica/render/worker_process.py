"""描く役を1回起動して、終わるまでのつなぎ。起動し直すときは、新しく作る。"""

from __future__ import annotations

import hmac
import secrets
from collections.abc import Sequence

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimerEvent, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from folica.render.launch import outside
from folica.render.protocol import PROTOCOL_MAJOR, TOKEN_ENV, WORKER_FLAG, Hello, ProtocolError, parse_line

MAX_LINE_BYTES = 1024 * 1024

NOT_STARTED = "Graphica を起動できませんでした。Graphica が入っているか確かめてください。"
NOT_ANSWERED = "Graphica から返事がありません。Graphica が古いと、つながりません。新しくしてください。"
GRAPHICA_OLD = "Graphica が古いので、つなげません。Graphica を新しくしてください。"
FOLICA_OLD = "Folica が古いので、つなげません。Folica を新しくしてください。"
STOPPED = "Graphica が途中で止まりました。"
BAD_ANSWER = "Graphica の返事を読めませんでした。"


class WorkerProcess(QObject):
    """合言葉の合った相手とだけ話す。だめになったら gone を1回だけ送る。"""

    ready = Signal(object)  # Hello
    message = Signal(object)  # Rendered / WorkerError
    gone = Signal(str)  # 理由

    def __init__(self, command: Sequence[str], *, start_timeout_ms: int, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._command = tuple(command)
        self._token = secrets.token_hex(16)
        self._buffers: dict[QLocalSocket, bytes] = {}
        self._socket: QLocalSocket | None = None
        self._ended = False
        self._timer = self.startTimer(start_timeout_ms)
        self._server = QLocalServer(self)
        self._server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self._server.newConnection.connect(self._on_connection)
        self._process = QProcess(self)
        with outside():
            env = QProcessEnvironment.systemEnvironment()
        env.insert(TOKEN_ENV, self._token)
        self._process.setProcessEnvironment(env)
        # 読まずにためると、相手が書けなくなって止まる
        self._process.setStandardOutputFile(QProcess.nullDevice())
        self._process.setStandardErrorFile(QProcess.nullDevice())
        self._process.errorOccurred.connect(self._on_process_error)
        self._process.finished.connect(lambda *_: self._end(STOPPED if self._socket else NOT_ANSWERED))

    def start(self) -> None:
        if not self._command or not self._server.listen("Folica-" + secrets.token_hex(8)):
            self._end(NOT_STARTED)
            return
        with outside():
            self._process.start(self._command[0], [*self._command[1:], WORKER_FLAG, self._server.serverName()])

    def process_id(self) -> int:
        return int(self._process.processId())

    def send(self, line: bytes) -> None:
        if self._socket is not None:
            self._socket.write(line)
            self._socket.flush()

    def stop(self) -> None:
        """何も知らせずに終わらせる。止めるのは、自分で起動したものだけ。"""
        self._ended = True
        self._stop_timer()
        self._process.blockSignals(True)
        self._server.close()
        for socket in list(self._buffers):
            socket.blockSignals(True)
            socket.abort()
        self._buffers.clear()
        self._socket = None
        if self._process.state() != QProcess.ProcessState.NotRunning:
            self._process.kill()
            self._process.waitForFinished(2000)

    def _end(self, reason: str) -> None:
        if self._ended:
            return
        self.stop()
        self.gone.emit(reason)

    def _stop_timer(self) -> None:
        if self._timer:
            self.killTimer(self._timer)
            self._timer = 0

    def timerEvent(self, event: QTimerEvent) -> None:
        if event.timerId() == self._timer:
            self._end(NOT_ANSWERED)

    def _on_process_error(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self._end(NOT_STARTED)

    def _on_connection(self) -> None:
        while not self._ended and (socket := self._server.nextPendingConnection()) is not None:
            self._buffers[socket] = b""
            socket.readyRead.connect(lambda s=socket: self._on_ready_read(s))
            socket.disconnected.connect(lambda s=socket: self._on_disconnected(s))
            self._on_ready_read(socket)

    def _on_disconnected(self, socket: QLocalSocket) -> None:
        if socket is self._socket:
            self._end(STOPPED)
        else:
            self._drop(socket)

    def _drop(self, socket: QLocalSocket) -> None:
        if self._buffers.pop(socket, None) is not None:
            socket.blockSignals(True)
            socket.abort()
            socket.deleteLater()

    def _on_ready_read(self, socket: QLocalSocket) -> None:
        if socket not in self._buffers:
            return
        *lines, rest = (self._buffers[socket] + bytes(socket.readAll())).split(b"\n")
        self._buffers[socket] = rest
        if len(rest) > MAX_LINE_BYTES:
            lines.append(b"")  # 改行の無いまま続く相手。下で断る
        for line in lines:
            if self._ended or socket not in self._buffers:
                return
            try:
                parsed = parse_line(line)
            except ProtocolError:
                parsed = None
                if socket is self._socket:
                    self._end(BAD_ANSWER)
                    return
            if socket is self._socket:
                if parsed is not None and not isinstance(parsed, Hello):
                    self.message.emit(parsed)
            else:
                self._greet(socket, parsed)

    def _greet(self, socket: QLocalSocket, hello: object) -> None:
        if self._socket is not None or not isinstance(hello, Hello) or not hmac.compare_digest(hello.token.encode(), self._token.encode()):
            self._drop(socket)
            return
        if hello.major != PROTOCOL_MAJOR:
            self._end(GRAPHICA_OLD if hello.major < PROTOCOL_MAJOR else FOLICA_OLD)
            return
        self._socket = socket
        self._stop_timer()
        self._server.close()
        self.ready.emit(hello)
