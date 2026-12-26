"""新しい版を知らせ、頼まれたときだけ、落として入れ替える。

GitHub に最新の版を聞くだけで、図・データ・名前は送らない。聞けないときは、黙って普段どおりに動く。
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QDate, QObject, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest, QSslSocket
from PySide6.QtWidgets import QMessageBox, QProgressDialog

from folica import __version__
from folica.model.update_info import LATEST_URL, REPOSITORY, Installer, Release, installer_name, newer_release, version_numbers
from folica.receive import NAME, open_names
from folica.render.launch import outside

from .receive_controller import hands_full
from .settings import checks_updates, keep_checks_updates, keep_update_checked_on, update_checked_on
from .update_dialog import Choice, UpdateDialog

if TYPE_CHECKING:
    from .main_window import MainWindow

FIRST_CHECK_MS = 3_000
_CHECK_TIMEOUT_MS, _DOWNLOAD_TIMEOUT_MS = 10_000, 30_000
_OLD_PART_S = 24 * 3600


def is_installed() -> bool:
    """インストーラーで入れた Folica か。ほかの形は、自分では入れ替えない。"""
    return bool(getattr(sys, "frozen", False)) and Path(sys.executable).with_name("unins000.exe").is_file()


def other_windows() -> int:
    return sum(name != f"{NAME}{os.getpid()}" for name in open_names())


def start_installer(installer: Path, reopen: Path | None) -> None:
    """インストーラーは、このプロセスが終わるのを待ってから入れ替える(packaging/folica.iss)。

    入れ替えの途中でやめると、部品の欠けた Folica が残るので、「キャンセル」は押せないようにする。
    """
    command = [str(installer), "/SILENT", "/NOCANCEL", "/NORESTART", "/UPDATE=1", f"/WAITPID={os.getpid()}",
               f"/LOG={installer.with_name('Folica-update.log')}"]
    if reopen is not None:
        command.append(f"/OPEN={reopen}")
    with outside():
        subprocess.Popen(command, cwd=installer.parent, close_fds=True)  # noqa: S603


def _sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


class UpdateController(QObject):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self._window = window
        self.current, self.installed = __version__, is_installed()
        self.latest_url, self.repository = LATEST_URL, REPOSITORY
        self.folder = Path(tempfile.gettempdir()) / "Folica-update"
        self.count_other_windows, self.start_installer = other_windows, start_installer
        self.ready: tuple[Path, Path | None] | None = None  # 窓を閉じた後に動かすインストーラーと、開き直す図
        self._network: QNetworkAccessManager | None = None
        self._asking: QNetworkReply | None = None
        self._asked_by_hand = False
        self._found: Release | None = None
        self._quiet = QTimer(self, interval=500)
        self._quiet.timeout.connect(self._show_when_quiet)

    def start(self) -> None:
        if not self.installed:
            return
        self._tidy()
        if checks_updates() and update_checked_on() != self._today():
            QTimer.singleShot(FIRST_CHECK_MS, self, self._check)

    def check_now(self) -> None:
        self._asked_by_hand = True
        self._window.show_toast("新しい版があるか、確かめています")
        self._check()

    def set_checking(self, on: bool) -> None:
        keep_checks_updates(on)
        self._window.update_check_action.setChecked(on)

    @staticmethod
    def _today() -> str:
        return QDate.currentDate().toString(Qt.DateFormat.ISODate)

    def _get(self, url: str, timeout_ms: int) -> QNetworkReply:
        if self._network is None:
            if sys.platform == "win32" and "schannel" in QSslSocket.availableBackends():
                # 何もしないと、PATH にあるほかのソフトの OpenSSL を使うことがある
                QSslSocket.setActiveBackend("schannel")
            self._network = QNetworkAccessManager(self)
        request = QNetworkRequest(QUrl(url))
        request.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, "Folica-update-check")
        request.setTransferTimeout(timeout_ms)
        return self._network.get(request)

    def _check(self) -> None:
        if self._asking is not None or self._found is not None:
            return
        self._asking = self._get(self.latest_url, _CHECK_TIMEOUT_MS)
        self._asking.finished.connect(self._on_answer)

    def _on_answer(self) -> None:
        reply, self._asking = self._asking, None
        by_hand, self._asked_by_hand = self._asked_by_hand, False
        if reply is None:
            return
        reply.deleteLater()
        try:
            if reply.error() != QNetworkReply.NetworkError.NoError:
                raise ValueError(reply.errorString())
            found = newer_release(bytes(reply.readAll().data()), self.current, repository=self.repository)
        except ValueError:
            if by_hand:
                self._window.show_toast("新しい版を確かめられませんでした。ネットにつながっているかを見て、少し待ってから、もう一度試してください")
            return
        keep_update_checked_on(self._today())
        if found is not None:
            self._found = found
            self._quiet.start()
            self._show_when_quiet()
        elif by_hand:
            self._window.show_toast(f"今の Folica {self.current} が、いちばん新しい版です")

    def _show_when_quiet(self) -> None:
        """ほかの質問が出ている間、引いている間、文字を打っている間は待つ。"""
        if self._found is None or not self._window.isVisible():
            self._quiet.stop()
            return
        if hands_full() or self._window.canvas_view.is_editing_text:
            return
        self._quiet.stop()
        release = self._found
        try:
            choice = self.ask(release)
            if choice == "page":
                QDesktopServices.openUrl(QUrl(release.page))
            elif choice == "update" and release.installer is not None:
                self._update(release.installer)
        finally:
            self._found = None

    def ask(self, release: Release) -> Choice:
        can_update = self.installed and release.installer is not None
        dialog = UpdateDialog(release, self.current, can_update=can_update, checking=checks_updates(), parent=self._window)
        dialog.exec()
        self.set_checking(dialog.check.isChecked())
        return dialog.choice

    def _update(self, installer: Installer) -> None:
        try:
            path = self._download(installer)
        except (OSError, ValueError) as e:
            self.tell("更新できませんでした", f"新しい版をダウンロードできませんでした。今の Folica は、そのまま使えます。\n{e}")
            return
        if path is None:
            self._window.show_toast("更新をやめました")
            return
        while (others := self.count_other_windows()) > 0:
            if not self.ask_to_close_others(others):
                self._window.show_toast("更新をやめました")
                return
        if not self._window.close():  # 保存していない図があれば、ここで聞く
            self._window.show_toast("更新をやめました")
            return
        self.ready = path, self._window.current_file

    def run_installer(self) -> None:
        """窓を閉じ終わり、Folica が終わる直前に呼ぶ。"""
        if self.ready is None:
            return
        (path, reopen), self.ready = self.ready, None
        try:
            self.start_installer(path, reopen)
        except OSError as e:
            self.tell("更新できませんでした", f"新しい版を入れられませんでした。次のファイルを開いて、入れてください。\n{path}\n\n{e}")

    def tell(self, title: str, message: str) -> None:
        QMessageBox.warning(self._window if self._window.isVisible() else None, title, message)

    def ask_to_close_others(self, count: int) -> bool:
        message = f"ほかに Folica の窓が {count} つ開いています。\n図を保存して閉じてから、「続ける」を押してください。"
        box = QMessageBox(QMessageBox.Icon.Information, "更新", message, parent=self._window)
        go = box.addButton("続ける", QMessageBox.ButtonRole.AcceptRole)
        stop = box.addButton("更新をやめる", QMessageBox.ButtonRole.RejectRole)
        box.setEscapeButton(stop)
        box.exec()
        return box.clickedButton() is go

    def _download(self, installer: Installer) -> Path | None:
        """落として、公開されているものと同じかを確かめる。やめたら None。"""
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / installer.name
        if path.is_file() and path.stat().st_size == installer.size and _sha256(path) == installer.sha256:
            return path
        part = self.folder / f"{installer.name}.{os.getpid()}.part"
        progress = QProgressDialog("新しい Folica をダウンロードしています", "やめる", 0, 100, self._window)
        progress.setWindowTitle("更新")
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setAutoClose(False)
        progress.setAutoReset(False)
        progress.setMinimumDuration(0)
        digest, received, problem = hashlib.sha256(), 0, ""
        reply = self._get(installer.url, _DOWNLOAD_TIMEOUT_MS)
        try:
            with part.open("wb") as file:

                def keep() -> None:
                    nonlocal received, problem
                    if problem or reply.error() != QNetworkReply.NetworkError.NoError:
                        return
                    block = bytes(reply.readAll().data())
                    received += len(block)
                    try:
                        if received > installer.size:
                            raise ValueError("ファイルの大きさが、公開されているものと違います。")
                        file.write(block)
                    except (OSError, ValueError) as e:  # Qt に呼ばれている間の例外は、外に届かない
                        problem = str(e)
                        reply.abort()
                        return
                    digest.update(block)
                    progress.setValue(received * 100 // installer.size)

                reply.readyRead.connect(keep)
                reply.finished.connect(progress.accept)
                progress.canceled.connect(reply.abort)
                if not reply.isFinished():
                    progress.exec()
                keep()
            if problem:
                raise ValueError(problem)
            if progress.wasCanceled():
                return None
            if reply.error() != QNetworkReply.NetworkError.NoError:
                raise ValueError("ネットにつながっているかを見て、もう一度試してください。")
            if received != installer.size or digest.hexdigest() != installer.sha256:
                raise ValueError("ダウンロードしたファイルが、公開されているものと違います。もう一度試してください。")
            os.replace(part, path)
            return path
        finally:
            progress.deleteLater()
            reply.deleteLater()
            part.unlink(missing_ok=True)

    def _tidy(self) -> None:
        """入れ終わった版のインストーラーと、途中でやめたものを片付ける。"""
        try:
            for path in self.folder.glob("Folica-*-setup.exe*"):
                if path.suffix == ".part":
                    old = time.time() - path.stat().st_mtime > _OLD_PART_S
                else:
                    version = path.name.removeprefix("Folica-").removesuffix("-setup.exe")
                    old = path.name == installer_name(version) and version_numbers(version) <= version_numbers(self.current)
                if old:
                    path.unlink()
        except (OSError, ValueError):
            pass  # まだ使われている。次に起動したときに片付ける
