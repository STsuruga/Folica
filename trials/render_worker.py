"""0-B: 裏で動き続ける描く役(Graphica に足す G1 の試し)。1行に1つの JSON でやりとりする。"""
import common
import json
import os
import sys
import time
import warnings

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
warnings.simplefilter('ignore')
from PySide6.QtNetwork import QLocalSocket
from PySide6.QtWidgets import QApplication

started = time.perf_counter()
app = QApplication([])
import graphica.gui.canvas  # noqa: F401  最初の頼みを待たせないように、先に読む


def memory_mb():
    import win32api, win32process
    return win32process.GetProcessMemoryInfo(win32api.GetCurrentProcess())['WorkingSetSize'] / 1e6


socket = QLocalSocket()
socket.connectToServer(sys.argv[1])
if not socket.waitForConnected(5000):
    sys.exit(2)


def send(message):
    socket.write((json.dumps(message) + '\n').encode())
    socket.waitForBytesWritten(5000)


send({'type': 'hello', 'protocol': [1, 0], 'token': os.environ.get('FOLICA_TOKEN', ''), 'startup_s': time.perf_counter() - started})
buffer = b''
while socket.state() == QLocalSocket.LocalSocketState.ConnectedState:
    if not socket.waitForReadyRead(1000):
        continue
    buffer += bytes(socket.readAll())
    *lines, buffer = buffer.split(b'\n')
    for line in lines:
        job = json.loads(line)
        try:
            times, frames = common.render_project(job['project'], job['size_mm'], job['outputs'])
            send({'type': 'rendered', 'id': job['id'], 'frames_mm': frames, 'times': times, 'memory_mb': memory_mb()})
        except Exception as e:
            send({'type': 'error', 'id': job['id'], 'code': 'render_failed', 'message': f'{type(e).__name__}: {e}'})
