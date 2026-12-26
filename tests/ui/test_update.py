"""新しい版の知らせと「今すぐ更新」。この PC の中に立てた、作り物の GitHub とやりとりする。"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QProgressDialog, QPushButton

from folica.model.edit import add_page
from folica.ui import update_controller
from folica.ui.main_window import MainWindow
from folica.ui.settings import checks_updates, keep_checks_updates, keep_update_checked_on, update_checked_on
from folica.ui.update_dialog import UpdateDialog

SETUP = b"MZ" + bytes(range(256)) * 4000
NAME = "Folica-9.0.0-setup.exe"


class _Site:
    """作り物の GitHub。"""

    def __init__(self) -> None:
        site = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                site.asked.append((self.path, dict(self.headers)))
                status, body, said = site.answers.get(self.path, (404, b"", None))
                self.send_response(status)
                self.send_header("Content-Length", str(len(body) if said is None else said))
                self.end_headers()
                try:
                    self.wfile.write(body)
                    self.wfile.flush()
                    if said is not None:
                        site.hold.wait(20)
                except OSError:
                    pass

            def log_message(self, *_args) -> None:
                pass

        self.asked: list[tuple[str, dict]] = []
        self.hold = threading.Event()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.root = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.file_path = f"/releases/download/v9.0.0/{NAME}"
        self.answers: dict[str, tuple[int, bytes, int | None]] = {self.file_path: (200, SETUP, None)}
        self.publish("v9.0.0")
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()

    def publish(self, tag: str) -> None:
        asset = {"name": NAME, "browser_download_url": self.root + self.file_path, "size": len(SETUP),
                 "digest": f"sha256:{hashlib.sha256(SETUP).hexdigest()}"}
        self.answers["/latest"] = (200, json.dumps({"tag_name": tag, "body": "- 直した", "assets": [asset]}).encode(), None)

    def downloads(self) -> int:
        return sum(path == self.file_path for path, _ in self.asked)


@pytest.fixture
def site():
    made = _Site()
    yield made
    made.hold.set()
    made.server.shutdown()
    made.server.server_close()


@pytest.fixture
def window(qapp, site, tmp_path, monkeypatch):
    window = MainWindow()
    updates = window.updates
    updates.current, updates.installed = "0.1.2", True
    updates.latest_url, updates.repository, updates.folder = f"{site.root}/latest", site.root, tmp_path / "Folica-update"
    updates.count_other_windows = lambda: 0
    updates.started, updates.told, updates.shown = [], [], []
    updates.start_installer = lambda path, reopen: updates.started.append((path, reopen))
    updates.tell = lambda title, message: updates.told.append(message)
    updates.answer = "later"

    def ask(release):
        updates.shown.append(release)
        return updates.answer

    monkeypatch.setattr(updates, "ask", ask)
    window.show()
    # QTest のダブルクリックは「押したまま」の印を残す。前のテストのものが残っていると、知らせがいつまでも待つ
    QTest.mouseRelease(window.windowHandle(), Qt.MouseButton.LeftButton, pos=QPoint(1, 1))
    assert not update_controller.hands_full()
    yield window
    window.confirm_discard_or_save = lambda: True
    window.close()


def _until(condition, seconds: float = 15.0) -> None:
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "待っても、そうならない"
        QApplication.processEvents()
        time.sleep(0.005)


def _update(window) -> None:
    """知らせに「今すぐ更新」と答え、終わるまで待つ。"""
    updates = window.updates
    updates.answer = "update"
    updates.check_now()
    _until(lambda: updates.shown and updates._found is None)


def _dirty(window) -> None:
    page = replace(window.current_page, id="extra", name="足した")
    assert window.apply_document(add_page(window.document, page)) and window.history.is_dirty


def test_updates_and_reopens_the_same_figure(window, site, tmp_path) -> None:
    figure = tmp_path / "図 1.fol"
    assert window.save_file_as(figure)
    _update(window)
    updates = window.updates
    assert not window.isVisible() and updates.started == [], "窓を閉じ終わるまで、インストーラーを動かさない"
    updates.run_installer()
    updates.run_installer()
    assert updates.started == [(updates.folder / NAME, figure)] and updates.told == []
    assert (updates.folder / NAME).read_bytes() == SETUP and list(updates.folder.glob("*.part")) == []


def test_asks_about_unsaved_work_and_stops_if_canceled(window, site) -> None:
    _dirty(window)
    before = window.document
    window._ask_unsaved_choice = lambda: "cancel"
    _update(window)
    assert window.isVisible() and window.document == before and window.history.is_dirty
    window.updates.run_installer()
    assert window.updates.started == [] and window.toast_label.text() == "更新をやめました"
    asked = []
    window._ask_unsaved_choice = lambda: asked.append(1) or "discard"
    window.updates.shown.clear()
    _update(window)
    window.updates.run_installer()
    assert asked == [1] and len(window.updates.started) == 1 and window.updates.started[0][1] is None
    assert site.downloads() == 1, "確かめ終えたものがあれば、落とし直さない"


@pytest.mark.parametrize("body", [SETUP[:-1] + b"x", SETUP[:-1], SETUP + b"x", b""])
def test_a_different_file_is_never_run(window, site, body) -> None:
    site.answers[site.file_path] = (200, body, None)
    _update(window)
    window.updates.run_installer()
    assert window.isVisible() and window.updates.started == [] and len(window.updates.told) == 1
    assert list(window.updates.folder.iterdir()) == []


def test_a_broken_file_left_in_the_folder_is_not_used(window, site) -> None:
    window.updates.folder.mkdir()
    (window.updates.folder / NAME).write_bytes(b"x" * len(SETUP))
    _update(window)
    window.updates.run_installer()
    assert site.downloads() == 1 and window.updates.started[0][0].read_bytes() == SETUP


def test_missing_file_is_told_and_folica_stays(window, site) -> None:
    del site.answers[site.file_path]
    _update(window)
    assert window.isVisible() and "今の Folica は、そのまま使えます" in window.updates.told[0] and window.updates.ready is None


def test_download_can_be_stopped(window, site) -> None:
    site.answers[site.file_path] = (200, SETUP[:1000], len(SETUP))  # 途中で止まる

    def stop() -> None:
        dialog = QApplication.activeModalWidget()
        if isinstance(dialog, QProgressDialog) and site.downloads():
            dialog.findChild(QPushButton).click()
        else:
            QTimer.singleShot(20, stop)

    QTimer.singleShot(20, stop)
    _update(window)
    assert window.isVisible() and window.updates.told == [] and window.toast_label.text() == "更新をやめました"
    assert list(window.updates.folder.iterdir()) == []


def test_waits_for_other_windows(window) -> None:
    counts, asked = [2, 1, 0], []
    window.updates.count_other_windows = lambda: counts.pop(0)
    window.updates.ask_to_close_others = lambda n: asked.append(n) or True
    _update(window)
    assert asked == [2, 1] and window.updates.ready is not None


def test_other_windows_left_open_stop_the_update(window) -> None:
    window.updates.count_other_windows = lambda: 1
    window.updates.ask_to_close_others = lambda n: False
    _update(window)
    assert window.isVisible() and window.updates.ready is None


def test_installer_that_cannot_start_is_told(window) -> None:
    def fail(_path, _reopen) -> None:
        raise OSError("止められました")

    window.updates.start_installer = fail
    _update(window)
    window.updates.run_installer()
    assert str(window.updates.folder / NAME) in window.updates.told[0]


def test_only_the_question_is_sent(window, site) -> None:
    window.updates.check_now()
    _until(lambda: window.updates.shown)
    (path, headers), = site.asked
    assert path == "/latest" and headers["User-Agent"] == "Folica-update-check"
    assert "0.1.2" not in str(headers) and "Cookie" not in headers


def test_result_of_checking_by_hand(window, site) -> None:
    site.publish("v0.1.2")
    window.updates.check_now()
    _until(lambda: "いちばん新しい版" in window.toast_label.text())
    site.answers["/latest"] = (403, b"{}", None)
    window.updates.check_now()
    _until(lambda: "確かめられませんでした" in window.toast_label.text())
    assert window.updates.shown == []


def test_startup_check_is_once_a_day_and_silent(window, site, monkeypatch) -> None:
    monkeypatch.setattr(update_controller, "FIRST_CHECK_MS", 0)
    updates = window.updates
    site.answers["/latest"] = (500, b"", None)
    text = window.toast_label.text()
    updates.start()
    _until(lambda: site.asked and updates._asking is None)
    assert window.toast_label.text() == text and update_checked_on() == "", "聞けなかった日は、次の起動でもう一度"
    site.publish("v0.1.2")
    updates.start()
    _until(lambda: update_checked_on())
    assert window.toast_label.text() == text
    asked = len(site.asked)
    updates.start()
    keep_update_checked_on("")
    keep_checks_updates(False)
    updates.start()
    keep_checks_updates(True)
    updates.installed = False
    updates.start()
    for _ in range(20):
        QApplication.processEvents()
        time.sleep(0.005)
    assert len(site.asked) == asked


def test_does_not_interrupt(window, monkeypatch) -> None:
    updates, busy = window.updates, [True]
    monkeypatch.setattr(update_controller, "hands_full", lambda: busy[0])
    updates.check_now()
    _until(lambda: updates._found is not None)
    updates._show_when_quiet()
    assert updates.shown == []
    busy[0] = False
    _until(lambda: updates.shown)


def test_dialog(window, monkeypatch) -> None:
    updates = window.updates
    monkeypatch.undo()  # 本物の画面を出す
    seen = []

    def look() -> None:
        dialog = QApplication.activeModalWidget()
        if not isinstance(dialog, UpdateDialog):
            QTimer.singleShot(20, look)
            return
        seen.append((dialog.update_button.isVisible(), dialog.later_button.isDefault(), "直した" in dialog.notes.toPlainText()))
        dialog.check.setChecked(False)
        dialog.later_button.click()

    for installed in (True, False):
        updates.installed = installed
        QTimer.singleShot(0, look)
        updates.check_now()
        _until(lambda n=len(seen): len(seen) > n and updates._found is None)
    assert seen == [(True, True, True), (False, True, True)]
    assert not checks_updates() and not window.update_check_action.isChecked()
    window.update_check_action.trigger()
    assert checks_updates()


def test_tidies_only_what_it_left(window) -> None:
    folder = window.updates.folder
    folder.mkdir()
    names = ["Folica-0.1.1-setup.exe", "Folica-0.1.2-setup.exe", NAME, "ほかのもの.txt", f"{NAME}.1.part", f"{NAME}.2.part"]
    for name in names:
        (folder / name).write_bytes(b"x")
    os.utime(folder / f"{NAME}.1.part", (1, 1))
    keep_checks_updates(False)
    window.updates.start()
    assert sorted(p.name for p in folder.iterdir()) == sorted([NAME, "ほかのもの.txt", f"{NAME}.2.part"])


def test_installer_command(monkeypatch, tmp_path) -> None:
    ran = []
    monkeypatch.setattr(update_controller.subprocess, "Popen", lambda command, **_: ran.append(command))
    update_controller.start_installer(tmp_path / NAME, Path("C:/ある 場所/図.fol"))
    update_controller.start_installer(tmp_path / NAME, None)
    assert ran[0][:6] == [str(tmp_path / NAME), "/SILENT", "/NOCANCEL", "/NORESTART", "/UPDATE=1", f"/WAITPID={os.getpid()}"]
    assert ran[0][-1] == f"/OPEN={Path('C:/ある 場所/図.fol')}" and not any(a.startswith("/OPEN") for a in ran[1])
    assert not any("SUPPRESSMSGBOXES" in a for a in ran[0]), "つまずいたときは、黙って壊れたまま終わらず、聞く"
    script = (Path(__file__).parents[2] / "packaging" / "folica.iss").read_text(encoding="utf-8-sig")
    assert all(f"param:{name}" in script for name in ("UPDATE", "WAITPID", "OPEN"))
