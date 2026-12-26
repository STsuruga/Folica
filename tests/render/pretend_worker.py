"""テスト用の、描く役のまね。グラフの中身に書いた言葉のとおりに動く。"""

import json
import os
import sys
import time

from PySide6.QtCore import QCoreApplication
from PySide6.QtNetwork import QLocalSocket

mode, log_path, flag, server = sys.argv[1:5]
assert flag == "--render-worker"
app = QCoreApplication([])


def log(text: str) -> None:
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(text + "\n")


log("start")
if mode == "silent":
    time.sleep(30)
if mode == "quit":
    sys.exit(3)
socket = QLocalSocket()
socket.connectToServer(server)
assert socket.waitForConnected(5000)


def send(raw: bytes) -> None:
    socket.write(raw + b"\n")
    socket.waitForBytesWritten(5000)


token = "ちがう合言葉" if mode == "stranger" else os.environ["GRAPHICA_RENDER_TOKEN"]
features = ["render.png", "frames"] + (["render.font"] if mode == "font" else [])
major = {"old": 0, "new": 2}.get(mode, 1)
send(json.dumps({"type": "hello", "protocol": [major, 7], "token": token, "features": features, "extra": 1}).encode())
buffer = b""
while socket.state() == QLocalSocket.LocalSocketState.ConnectedState:
    # 返事を書いている間に届いた分は、待っても知らせが来ない。先に、届いていないかを見る
    if not socket.bytesAvailable() and not socket.waitForReadyRead(200):
        continue
    *lines, buffer = (buffer + bytes(socket.readAll())).split(b"\n")
    for line in lines:
        job = json.loads(line)
        with open(job["project"], "rb") as f:
            order = f.read().decode()
        log(f"job {order} {job['size_mm']} {job['dpi']} {job.get('font_pt')} {job.get('font')}")
        if order == "crash" or (order == "crash-once" and not os.path.exists(log_path + ".crashed")):
            open(log_path + ".crashed", "w").close()
            os._exit(1)
        if order == "hang":
            time.sleep(30)
        if order == "slow":
            time.sleep(0.4)
        if order == "garbage":
            send(b"{not json")
            continue
        if order.startswith("error:"):
            send(json.dumps({"type": "error", "id": job["id"], "code": order[6:], "message": "x"}).encode())
            continue
        (output, target), = job["outputs"].items()
        if order != "no-image":
            with open(target, "wb") as f:
                f.write(b"PNG " + order.encode())
        send(b'{"type": "news", "from": "newer version"}')
        size = [job["size_mm"][0] + (5 if order == "big" else 0), job["size_mm"][1]]
        answer = {"type": "rendered", "id": job["id"], "output": output, "size_mm": size, "frames_mm": [[1, 2, 30, 20.5]]}
        if order == "warn":
            answer["warnings"] = [{"code": "glyph_missing", "message": "x"}]
        send(json.dumps(answer).encode())
log("end")
