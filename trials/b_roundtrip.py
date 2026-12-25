"""0-B: 保存に気づいて描き直し、絵を差し替える小さな Folica。使い方: b_roundtrip.py <見本の名前>"""
import common
import hashlib
import json
import os
import secrets
import shutil
import statistics
import sys
import tempfile
import time

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
import numpy as np
from PIL import Image
from PySide6.QtCore import QEventLoop, QFileSystemWatcher, QObject, QProcess, QProcessEnvironment, QSize, QTimer
from PySide6.QtNetwork import QLocalServer
from PySide6.QtPdf import QPdfDocument
from PySide6.QtWidgets import QApplication

SIZE = [85.0, 60.0]
app = QApplication([])
HERE = os.path.dirname(os.path.abspath(__file__))


class MiniFolica(QObject):
    def __init__(self, project):
        super().__init__()
        self.folder = tempfile.mkdtemp(prefix='edit-', dir=common.WORK)
        self.project = os.path.join(self.folder, 'graph.gra')
        shutil.copy2(project, self.project)
        self.token = secrets.token_hex(16)
        self.server = QLocalServer(self)
        self.server.newConnection.connect(self.on_connection)
        self.server.listen('Folica-' + secrets.token_hex(8))
        self.worker = self.socket = None
        self.buffer = b''
        self.seen = self.wanted = self.running = None
        self.shown = None          # (プロジェクトのハッシュ, 絵)
        self.next_id = 0
        self.swaps, self.jobs, self.memory, self.starts = [], [], [], 0
        self.debounce = QTimer(self, singleShot=True, interval=40)
        self.debounce.timeout.connect(self.check_file)
        # 置き換えで保存されるので、ファイルではなくフォルダを見張る
        self.watcher = QFileSystemWatcher([self.folder], self)
        self.watcher.directoryChanged.connect(lambda _path: self.debounce.start())
        self.start_worker()
        self.check_file()

    def start_worker(self):
        self.starts += 1
        self.worker = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert('FOLICA_TOKEN', self.token)
        self.worker.setProcessEnvironment(env)
        self.worker.setProcessChannelMode(QProcess.ProcessChannelMode.ForwardedChannels)
        self.worker.finished.connect(self.on_worker_gone)
        self.worker.start(sys.executable, [os.path.join(HERE, 'render_worker.py'), self.server.serverName()])

    def on_worker_gone(self):
        self.socket, self.running, self.buffer = None, None, b''
        self.start_worker()

    def on_connection(self):
        self.pending = self.server.nextPendingConnection()
        self.pending.readyRead.connect(self.on_ready_read)

    def on_ready_read(self):
        self.buffer += bytes(self.pending.readAll())
        *lines, self.buffer = self.buffer.split(b'\n')
        for line in lines:
            message = json.loads(line)
            if message['type'] == 'hello':
                assert message['token'] == self.token and message['protocol'][0] == 1
                self.socket = self.pending
                self.send_job()
            elif self.running and message['id'] == self.running[0]:
                _id, digest, pdf = self.running
                self.running = None
                if message['type'] == 'rendered':
                    document = QPdfDocument()
                    document.load(pdf)
                    self.shown = (digest, document.render(0, QSize(1004, 709)))
                    document.close()
                    self.swaps.append((digest, time.time()))
                    self.jobs.append(message['times'])
                    self.memory.append(message['memory_mb'])
                else:
                    print('描けなかった:', message)
                self.send_job()

    def check_file(self):
        try:
            with open(self.project, 'rb') as f:
                data = f.read()
            json.loads(data)
        except (OSError, ValueError):
            self.debounce.start()
            return
        digest = hashlib.sha256(data).hexdigest()
        if digest == self.seen:
            return
        self.seen = digest
        copy = os.path.join(self.folder, 'snap', digest[:12] + '.gra')
        os.makedirs(os.path.dirname(copy), exist_ok=True)
        with open(copy, 'wb') as f:
            f.write(data)
        self.wanted = (digest, copy)
        self.send_job()

    def send_job(self):
        """描いている間に来た保存は、最後のものだけを描く。"""
        if self.socket is None or self.running or not self.wanted or (self.shown and self.shown[0] == self.wanted[0]):
            return
        self.next_id += 1
        pdf = os.path.join(self.folder, 'snap', f'r{self.next_id}.pdf')
        self.running = (self.next_id, self.wanted[0], pdf)
        self.socket.write((json.dumps({'type': 'render', 'id': self.next_id, 'project': self.wanted[1], 'size_mm': SIZE,
                                       'outputs': {'pdf': pdf}}) + '\n').encode())
        self.socket.flush()


class Editor(QObject):
    def __init__(self, project):
        super().__init__()
        self.messages = []
        self.process = QProcess(self)
        self.process.readyReadStandardOutput.connect(self.read)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.ForwardedErrorChannel)
        self.process.start(sys.executable, [os.path.join(HERE, 'editor.py'), project])

    def read(self):
        while self.process.canReadLine():
            line = bytes(self.process.readLine()).decode('utf-8', 'replace').strip()
            if line.startswith('@'):
                self.messages.append(json.loads(line[1:]))

    def ask(self, *parts):
        count = len(self.messages)
        self.process.write(('\t'.join(map(str, parts)) + '\n').encode('utf-8'))
        wait(lambda: len(self.messages) > count, 20)
        return self.messages[-1]


def wait(condition, seconds):
    loop, end = QEventLoop(), time.time() + seconds
    while not condition():
        if time.time() > end:
            raise TimeoutError
        loop.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 5)
        time.sleep(0.001)


def pause(seconds):
    end = time.time() + seconds
    wait(lambda: time.time() > end, seconds + 5)


def file_digest(path):
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


name = sys.argv[1]
begin = time.time()
folica = MiniFolica(os.path.join(common.SAMPLES, name + '.gra'))
wait(lambda: folica.shown, 60)
print(f'描く役の起動から最初の絵まで {time.time() - begin:.1f} 秒')
t = time.time()
editor = Editor(folica.project)
wait(lambda: editor.messages, 60)
print(f'Graphica の起動 {time.time() - t:.1f} 秒')

delays, missed = [], 0
for n in range(20):
    saved = editor.ask('save', f'#{(n * 11 + 20):02x}40{(250 - n * 9):02x}', n)
    digest = file_digest(folica.project)
    try:
        wait(lambda: folica.shown[0] == digest, 10)
        delays.append(folica.swaps[-1][1] - saved['at'])
    except TimeoutError:
        missed += 1
    pause(0.1)
print(f'{name}: 保存 20 回、見落とし {missed}、差し替えまで まん中 {statistics.median(delays):.2f} 秒 最短 {min(delays):.2f} 最長 {max(delays):.2f}')
jobs = folica.jobs[1:]
print('  内訳(まん中): ' + ' '.join(f'{k} {statistics.median(j[k] for j in jobs):.2f}' for k in jobs[0]))

before = len(folica.swaps)
for n in range(5):
    editor.ask('save', f'#ff{n * 40:02x}00', 50 + n)
digest = file_digest(folica.project)
wait(lambda: folica.shown[0] == digest, 15)
pause(1.5)
print(f'続けて5回保存: 描いたのは {len(folica.swaps) - before} 回、最後の保存の絵で止まった: {folica.shown[0] == digest}')

old = folica.shown[0]
editor.ask('save', '#008000', 60)
wait(lambda: folica.running, 5)
folica.worker.kill()
pause(0.3)
kept = folica.shown[0] == old and folica.shown[1] is not None
t = time.time()
digest = file_digest(folica.project)
wait(lambda: folica.shown[0] == digest, 60)
print(f'描いている途中で描く役を止めた: 前の絵が残った {kept}、自動で起動し直して差し替わるまで {time.time() - t:.1f} 秒(起動 {folica.starts} 回)')

ours, theirs = (os.path.join(common.OUT, f'same_{name}_{who}.png') for who in ('worker', 'graphica'))
editor.ask('export', theirs, *SIZE)
common_job = {'type': 'render', 'id': 9999, 'project': folica.project, 'size_mm': SIZE, 'outputs': {'png': ours}}
if os.path.exists(ours):
    os.remove(ours)
folica.socket.write((json.dumps(common_job) + '\n').encode())
wait(lambda: os.path.exists(ours) and os.path.getsize(ours) > 0, 20)
pause(0.5)
a, b = (np.asarray(Image.open(p).convert('RGB')).astype(int) for p in (ours, theirs))
print('Graphica の書き出しと同じ絵:', a.shape == b.shape and bool((a == b).all()),
      '' if a.shape != b.shape else f'(違う画素 {100 * (np.abs(a - b).max(axis=2) > 0).mean():.3f}%)')
print(f'描く役のメモリ {folica.memory[0]:.0f} → {folica.memory[-6]:.0f} MB({len(folica.memory)} 回描いた)、全体 {time.time() - begin:.0f} 秒')
folica.worker.finished.disconnect()
folica.worker.kill()
editor.process.kill()
folica.worker.waitForFinished(3000)
editor.process.waitForFinished(3000)
