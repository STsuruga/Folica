"""自動保存と復旧を窓とつなぐ。控えは専用のフォルダに置き、保存するか、捨てると決めたら消す。"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

from PySide6.QtCore import QLockFile, QObject, QStandardPaths, QTimer

from folica.model.backup import Backup, Origin, clean_leftovers, list_backups, remove_backup, write_backup
from folica.model.document import Document, default_document
from folica.model.edit import replace_page
from folica.model.storage import StorageError, load_document, load_with_renders
from folica.ui.backup_dialog import BackupDialog, Choice

if TYPE_CHECKING:
    from .main_window import MainWindow

INTERVAL_MS = 5000


def default_backup_folder() -> Path:
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
    return Path(base) / "Folica" / "backup"


def _take_lock(folder: Path, backup_id: str) -> QLockFile | None:
    """使っている Folica がある控えは None。落ちた Folica の鍵は、Qt が見分けて外す。"""
    lock = QLockFile(str(folder / f"{backup_id}.lock"))
    lock.setStaleLockTime(0)  # 時間では外さない。長く開いたままの図を横取りしないため
    return lock if lock.tryLock(0) else None


class BackupController(QObject):
    """start を呼ぶまで何もしない(テストの窓が、使っている人の控えを触らないように)。"""

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self._window = window
        self._folder: Path | None = None
        self._id = uuid4().hex
        self._lock: QLockFile | None = None
        self._origin: Origin | None = None
        self._kept: Document | None = None  # 控えにある(書いている)図
        self._writing: Future[None] | None = None
        self._on_disk = False
        self._warned = False
        # 書く・消すを1本の列にして、順番が入れ替わらないようにする
        self._line: ThreadPoolExecutor | None = None
        self._timer = QTimer(self, interval=INTERVAL_MS)
        self._timer.timeout.connect(self.check)

    def start(self, folder: Path) -> None:
        self._folder = folder
        self._line = ThreadPoolExecutor(max_workers=1, thread_name_prefix="folica-backup")
        self._line.submit(clean_leftovers, folder)
        self.file_changed()
        self._timer.start()

    def file_changed(self) -> None:
        """開いた・保存した・新しくした後に呼ぶ。"""
        self._origin = Origin.of(self._window.current_file)
        self.check()

    def check(self) -> None:
        if self._folder is None or self._line is None:
            return
        self._collect()
        window = self._window
        settled = window.document
        shown = replace_page(settled, window.shown_page)
        if not window.history.is_dirty and shown == settled:
            self._discard()
            return
        if self._writing is not None or shown == self._kept:
            return
        if self._lock is None:
            self._lock = self._make_lock()
        self._kept, self._on_disk = shown, True
        candidates = (shown,) if shown == settled else (shown, settled)
        self._writing = self._line.submit(write_backup, self._folder, self._id, candidates, self._origin)

    def _make_lock(self) -> QLockFile | None:
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            return None  # 書くときに同じ理由で失敗し、そこで知らせる
        return _take_lock(self._folder, self._id)

    def _collect(self) -> None:
        if self._writing is None or not self._writing.done():
            return
        error, self._writing = self._writing.exception(), None
        if error is None:
            self._warned = False
            return
        self._kept = None  # 次の回に、もう一度書く
        if not self._warned:
            self._warned = True
            self._window.show_toast("自動保存ができていません。ディスクの空きを確かめて、Ctrl+S で保存してください")

    def _discard(self) -> None:
        if not self._on_disk:
            return
        self._kept, self._writing, self._on_disk = None, None, False
        self._line.submit(remove_backup, self._folder, self._id)

    def close(self) -> None:
        """保存した、または保存しないと決めて閉じるときに呼ぶ。"""
        self._timer.stop()
        if self._line is None:
            return
        self._line.submit(remove_backup, self._folder, self._id)
        self._line.shutdown(wait=True)
        self._line = None
        self._release()

    def _release(self) -> None:
        if self._lock is not None:
            self._lock.unlock()
            self._lock = None

    def offer(self, choose: Callable[[tuple[Backup, ...]], tuple[Choice, str]] | None = None, *, tell_if_none: bool = False) -> bool:
        """残っている控えがあれば聞く。戻したら True。"""
        if self._folder is None:
            return False
        choose = choose or self._ask
        locks: dict[str, QLockFile] = {}
        for backup in list_backups(self._folder):
            if backup.id != self._id and (lock := _take_lock(self._folder, backup.id)) is not None:
                locks[backup.id] = lock
        try:
            while backups := tuple(b for b in list_backups(self._folder) if b.id in locks):
                choice, chosen = choose(backups)
                if choice == "later":
                    return False
                if choice == "delete":
                    self._delete(chosen)
                    locks.pop(chosen).unlock()
                elif self._restore(next(b for b in backups if b.id == chosen), locks):
                    return True
                else:
                    return False
        finally:
            for lock in locks.values():
                lock.unlock()
        if tell_if_none:
            self._window.show_toast("保存していない図は残っていません")
        return False

    def _delete(self, backup_id: str) -> None:
        try:
            remove_backup(self._folder, backup_id)
        except OSError:
            self._window._show_error("消せませんでした", "ほかのアプリが使っているかもしれません。少し待ってから、やり直してください。")

    def _ask(self, backups: tuple[Backup, ...]) -> tuple[Choice, str]:
        dialog = BackupDialog(backups, self._window)
        dialog.exec()
        result = (dialog.choice, dialog.selected_id if dialog.choice != "later" else "")
        dialog.deleteLater()
        return result

    def _restore(self, backup: Backup, locks: dict[str, QLockFile]) -> bool:
        window = self._window
        if not window.confirm_discard_or_save():
            return False
        try:
            restored = load_document(backup.path)
        except StorageError as exc:
            window._show_error("図を戻せません", str(exc))
            return False
        base, path, renders = default_document(), None, ()
        origin = backup.origin
        if origin is not None and origin.is_unchanged():
            try:
                (base, renders), path = load_with_renders(origin.path), origin.path
            except StorageError:
                pass
        window._replace_document(base, path, renders)
        # 戻した控えを、この窓のものとして引き継ぐ。書き直すまでの間に落ちても、また戻せる
        self._line.submit(remove_backup, self._folder, self._id)
        self._release()
        self._id, self._lock = backup.id, locks.pop(backup.id)
        self._writing, self._kept, self._on_disk = None, restored, True
        if not window.apply_document(restored, fit=True):
            window.show_toast("保存したものと同じでした。戻すものはありません")
        elif origin is not None and path is None:
            window.show_toast("戻しました。元のファイルは後で変わったか、見つかりません。別の名前で保存してください")
        else:
            window.show_toast("戻しました。まだ保存していません")
        self.check()
        return True
