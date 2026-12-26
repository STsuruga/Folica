"""Graphica の「Folica に送る」を受け取る。"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from uuid import uuid4

import pytest
from PySide6.QtNetwork import QLocalSocket
from PySide6.QtWidgets import QApplication, QDialog

from folica import __main__ as entry
from folica import receive
from folica.render.fake import FakeRenderer
from folica.ui.main_window import MainWindow


@pytest.fixture
def prefix() -> str:
    return f"Folica-Test-{uuid4().hex}-"  # 使っている Folica には渡さない


@pytest.fixture
def window(qapp, monkeypatch):
    made = MainWindow(theme="light", renderer=FakeRenderer())
    monkeypatch.setattr(made, "activateWindow", lambda: None)  # テスト中に、使っている窓の前に出ない
    made.show()
    yield made
    made.confirm_discard_or_save = lambda: True
    made.close()


@pytest.fixture
def graph(tmp_path):
    path = tmp_path / "吸光度 A.gra"
    path.write_bytes(b"graph data")
    return path


def _until(done, limit: float = 10.0) -> None:
    end = time.monotonic() + limit
    while not done():
        assert time.monotonic() < end, "時間切れ"
        QApplication.processEvents()
        time.sleep(0.005)


MESSENGER = """
import sys
from pathlib import Path
from folica import receive
path, prefix, mark, wait = sys.argv[1:]
def start():
    if not mark:
        raise OSError("起動できない")
    Path(mark).open("a").write("x")
sys.exit(receive.send(Path(path), prefix=prefix, start=start, wait_s=float(wait)))
"""


def _messenger(path, prefix: str, mark="", wait_s: float = 10.0) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-c", MESSENGER, str(path), prefix, str(mark), str(wait_s)])


def _send(path, prefix: str, mark="", wait_s: float = 10.0) -> int:
    process = _messenger(path, prefix, mark, wait_s)
    try:
        _until(lambda: process.poll() is not None)
    finally:
        process.kill()
    return process.returncode


def test_the_graph_is_placed_and_one_undo_removes_it(window, prefix, graph) -> None:
    assert window.receive.start(prefix)
    before = window.document
    assert _send(graph, prefix) == receive.RECEIVED
    graph.unlink()  # 返事の後は、送った側が消してよい
    _until(lambda: window.current_page.items)
    (item,) = window.current_page.items
    assert item.name == "吸光度 A" and window.document.projects[item.project].data == b"graph data"
    assert window.selected_ids == (item.id,) and "吸光度 A" in window.toast_label.text()
    window.undo()
    assert window.document == before


def test_a_graph_sent_back_from_a_work_file_keeps_its_own_name(window, prefix, graph) -> None:
    """Folica から開いたグラフを、Graphica で「Folica に送る」。"""
    window.receive.start(prefix)
    assert _send(graph.rename(graph.with_name("[Folica] 吸光度 A.gra")), prefix) == receive.RECEIVED
    _until(lambda: window.current_page.items)
    (item,) = window.current_page.items
    assert (item.name, window.document.projects[item.project].file_name) == ("吸光度 A", "吸光度 A.gra")
    assert "[Folica]" not in window.toast_label.text()


def test_graphs_sent_one_after_another_do_not_hide_each_other(window, prefix, graph) -> None:
    window.receive.start(prefix)
    for count in (1, 2, 3):
        assert _send(graph, prefix) == receive.RECEIVED
        _until(lambda n=count: len(window.current_page.items) == n)
    items = window.current_page.items
    assert len({(i.x, i.y) for i in items}) == 3
    # 同じファイルから送っても、中身は1つずつ別。片方を直しても、ほかは替わらない
    assert [i.name for i in items] == ["吸光度 A", "吸光度 A (2つ目)", "吸光度 A (3つ目)"]
    assert len({i.project for i in items}) == 3 and all(i.apart_from is None for i in items)


def test_it_waits_while_a_question_is_open(window, prefix, graph) -> None:
    window.receive.start(prefix)
    question = QDialog(window)
    question.setModal(True)
    question.show()
    assert _send(graph, prefix) == receive.RECEIVED
    end = time.monotonic() + 0.6
    _until(lambda: time.monotonic() > end)
    assert not window.current_page.items
    question.close()
    _until(lambda: window.current_page.items)


def test_folica_is_started_only_once_when_none_is_open(window, prefix, graph, tmp_path) -> None:
    mark = tmp_path / "起動した"
    first, second = _messenger(graph, prefix, mark), _messenger(graph, prefix, mark)  # 続けて2回押した
    try:
        _until(mark.exists)
        window.receive.start(prefix)
        _until(lambda: first.poll() is not None and second.poll() is not None)
    finally:
        first.kill()
        second.kill()
    assert (first.returncode, second.returncode) == (receive.RECEIVED, receive.RECEIVED)
    assert mark.read_text() == "x"
    _until(lambda: len(window.current_page.items) == 2)


def test_wrong_files_and_no_answer_are_told_apart(window, prefix, graph, tmp_path) -> None:
    empty, other = tmp_path / "空.gra", tmp_path / "表.csv"
    empty.write_bytes(b"")
    other.write_bytes(b"1,2")
    for path in (empty, other, tmp_path / "無い.gra"):
        assert _send(path, prefix) == receive.BAD_FILE
    assert _send(graph, prefix) == receive.NO_ANSWER  # 起動できない
    assert _send(graph, prefix, mark=tmp_path / "印", wait_s=0.3) == receive.NO_ANSWER  # 起動したが答えない
    assert receive.run([]) == receive.BAD_FILE


def test_a_broken_message_changes_nothing(window, prefix) -> None:
    window.receive.start(prefix)
    socket = QLocalSocket()
    socket.connectToServer(f"{prefix}{os.getpid()}")
    answers = []
    for message in (b"xxx\n", b"[]\n", b'{"add_graph": 3}\n', b'{"add_graph": "C:/none.gra"}\n'):
        socket.write(message)
        _until(lambda: socket.canReadLine())
        answers.append(bytes(socket.readLine().data()))
    assert answers == [b"bad\n"] * 4 and not window.document.projects
    socket.abort()


def test_the_flag_goes_to_the_messenger_without_a_window(monkeypatch) -> None:
    got: list[list[str]] = []
    monkeypatch.setattr(receive, "run", lambda args: got.append(args) or 3)
    monkeypatch.setattr(entry, "MainWindow", None)
    assert entry.main(["Folica.exe", receive.FLAG, "図.gra"]) == 3 and got == [["図.gra"]]
