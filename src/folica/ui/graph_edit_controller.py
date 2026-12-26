"""Graphica でグラフを開いて直し、保存されたら図へ差し替えるコントローラ。"""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QFileSystemWatcher, QObject, QProcess, QStandardPaths, Qt, QTimer
from PySide6.QtWidgets import QApplication

from folica.model.document import Document, Graph, Id
from folica.model.edit import replace_project_data
from folica.model.graph_edit import (
    FileSignature,
    create_edit_file,
    data_sha256,
    file_matches_bytes,
    file_signature,
    read_stable_gra,
    remove_edit_folder_if_clean,
    write_edit_info,
)
from folica.render.locate import editor_command

if TYPE_CHECKING:
    from .main_window import MainWindow

POLL_INTERVAL_MS = 2000
DEBOUNCE_MS = 150
MAX_BAD_READS = 5

OPEN_FAILED_TOAST = "Graphica を開けませんでした。Graphica が入っているか確かめてください"
WORK_FILE_FAILED_TOAST = "Graphica に渡す作業用ファイルを作れませんでした。ディスクの空きを確かめてください"
READ_FAILED_TOAST = "Graphica で保存したファイルを読めませんでした。もう一度保存してください"
REPLACED_TOAST = "グラフを差し替えました"
MISSING_GRAPH_TOAST = "直したグラフは、今の図にありません"

Launcher = Callable[[Path], bool]


def default_editing_folder() -> Path:
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
    return Path(base) / "Folica" / "editing"


def _start_detached(program: str, args: list[str]) -> bool:
    started = QProcess.startDetached(program, args)
    return bool(started[0] if isinstance(started, tuple) else started)


def launch_graphica(path: Path) -> bool:
    """Graphica を独立したプロセスで開く。開けたら True。"""
    cmd = editor_command(path)
    if cmd is not None:
        program, *args = cmd
        return _start_detached(program, list(args))
    startfile = getattr(os, "startfile", None)
    if startfile is None:
        return False
    try:
        startfile(str(path))
    except OSError:
        return False
    return True


def _norm_path(path: Path | str) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def _find_graph(doc: Document, page_id: Id, graph_id: Id) -> Graph | None:
    current = next((p for p in doc.pages if p.id == page_id), None)
    if current is not None:
        for item in current.items:
            if item.id == graph_id and isinstance(item, Graph):
                return item
    for page in doc.pages:
        for item in page.items:
            if item.id == graph_id and isinstance(item, Graph):
                return item
    return None


def _doc_uses_project(doc: Document, project_id: Id) -> bool:
    return any(isinstance(item, Graph) and item.project == project_id for page in doc.pages for item in page.items)


def _is_pointer_busy(window: MainWindow) -> bool:
    """マウスのボタンが押されている間や、キャンバスで引いている途中か調べる。"""
    if QApplication.mouseButtons() != Qt.MouseButton.NoButton:
        return True
    view = window.canvas_view
    if getattr(view, "_panning", False):
        return True
    tool = view.active_tool
    if getattr(tool, "is_dragging", False):
        return True
    if getattr(tool, "_mode", "idle") != "idle":
        return True
    if getattr(tool, "_pt_mode", "idle") != "idle":
        return True
    arrow_drag = getattr(tool, "_arrow_drag", None)
    return bool(arrow_drag is not None and getattr(arrow_drag, "is_active", False))


@dataclass
class _EditSession:
    folder: Path
    path: Path
    project_id: Id
    file_name: str
    doc_generation: int
    taken_sha256: str
    last_sig: FileSignature | None
    debounce_pending: bool = False
    bad_reads: int = 0
    bad_sig: FileSignature | None = None
    warned_bad: bool = False
    warned_missing_proj: bool = False
    pending_retry: bool = False


class GraphEditController(QObject):
    """start を呼ぶまで何もしない(テストの窓が本物の Graphica や利用者フォルダを触らないように)。"""

    def __init__(self, window: MainWindow, *, launcher: Launcher | None = None) -> None:
        super().__init__(window)
        self._window = window
        self._launcher: Launcher = launcher if launcher is not None else launch_graphica
        self._folder: Path | None = None
        self._closed = False
        self._doc_generation = 0
        self._sessions: list[_EditSession] = []
        self._created_folders: set[Path] = set()
        self._debounce_ms = DEBOUNCE_MS
        self._watcher = QFileSystemWatcher(self)
        self._watcher.directoryChanged.connect(self._on_directory_changed)
        self._poll_timer = QTimer(self, interval=POLL_INTERVAL_MS)
        self._poll_timer.timeout.connect(self.check)
        self._debounce_timer = QTimer(self, singleShot=True, interval=DEBOUNCE_MS)
        self._debounce_timer.timeout.connect(self._on_debounce_timeout)

    def start(self, folder: Path, *, launcher: Launcher | None = None) -> None:
        """作業用フォルダを決めて見張りを始める。"""
        self._folder = folder
        if launcher is not None:
            self._launcher = launcher
        self._closed = False
        self._poll_timer.start()

    def open_graph(self, graph_id: Id) -> bool:
        """指定したグラフを作業用ファイルに書き出して Graphica で開く。"""
        if self._folder is None or self._closed:
            return False
        if not self._window.finish_editing():
            return False
        graph = _find_graph(self._window.document, self._window.current_page_id, graph_id)
        if graph is None:
            return False
        project = self._window.document.projects.get(graph.project)
        if project is None:
            return False
        session = self._find_reusable_session(project.id, project.data)
        if session is None:
            try:
                created = create_edit_file(self._folder, project.id, project.file_name, project.data)
            except OSError:
                self._window.show_toast(WORK_FILE_FAILED_TOAST)
                return False
            session = _EditSession(
                folder=created.folder,
                path=created.path,
                project_id=created.project_id,
                file_name=created.file_name,
                doc_generation=self._doc_generation,
                taken_sha256=created.taken_sha256,
                last_sig=created.signature,
            )
            self._sessions.append(session)
            self._created_folders.add(session.folder)
            self._watcher.addPath(str(session.folder))
        if not self._invoke_launcher(session.path):
            self._window.show_toast(OPEN_FAILED_TOAST)
            return False
        return True

    def check(self) -> None:
        """見張っている作業用ファイルの変化を確かめ、必要なら図へ差し替える。"""
        if self._folder is None or self._closed:
            return
        self._check_sessions(only_debounced=False, force=False, allow_schedule=True, current_doc_only=False)

    def flush_pending(self) -> None:
        """閉じるとき・別の図に替える前に、まだ読んでいない保存があれば今の図へ差し替える。"""
        if self._folder is None or self._closed:
            return
        self._check_sessions(only_debounced=False, force=True, allow_schedule=False, current_doc_only=True)

    def document_replaced(self) -> None:
        """別の図を開いた・新規作成した後に呼ぶ。それまでの作業用ファイルは前の図のものになる。"""
        self._doc_generation += 1
        for session in self._sessions:
            session.pending_retry = False

    def close(self) -> None:
        """監視を止め、図に入ったまま変わっていない作業用フォルダだけを消す。"""
        self._poll_timer.stop()
        self._debounce_timer.stop()
        self._closed = True
        watched = self._watcher.directories()
        if watched:
            self._watcher.removePaths(watched)
        if self._folder is None:
            return
        for session in self._sessions:
            if session.folder in self._created_folders:
                remove_edit_folder_if_clean(self._folder, session.folder, session.file_name, session.taken_sha256)

    def _find_reusable_session(self, project_id: Id, data: bytes) -> _EditSession | None:
        for session in reversed(self._sessions):
            if session.doc_generation == self._doc_generation and session.project_id == project_id:
                if file_matches_bytes(session.path, data):
                    return session
        return None

    def _invoke_launcher(self, path: Path) -> bool:
        try:
            return bool(self._launcher(path))
        except OSError:
            return False

    def _on_directory_changed(self, dir_path: str) -> None:
        if self._folder is None or self._closed:
            return
        norm = _norm_path(dir_path)
        session = next((s for s in self._sessions if _norm_path(s.folder) == norm), None)
        if session is None:
            return
        sig = file_signature(session.path)
        if sig is None:
            session.debounce_pending = False
            return
        if sig == session.last_sig and not session.pending_retry:
            return
        if sig != session.bad_sig:
            session.bad_reads = 0
            session.warned_bad = False
            session.bad_sig = None
        session.debounce_pending = True
        self._debounce_timer.start(self._debounce_ms)

    def _on_debounce_timeout(self) -> None:
        if self._folder is None or self._closed:
            return
        self._check_sessions(only_debounced=True, force=False, allow_schedule=True, current_doc_only=False)

    def _check_sessions(
        self,
        *,
        only_debounced: bool,
        force: bool,
        allow_schedule: bool,
        current_doc_only: bool,
    ) -> None:
        need_debounce = False
        for session in list(self._sessions):
            if current_doc_only and session.doc_generation != self._doc_generation:
                continue
            if only_debounced and not session.debounce_pending:
                continue
            if self._check_session(session, force=force, allow_schedule=allow_schedule):
                need_debounce = True
        if need_debounce and allow_schedule and not self._closed:
            self._debounce_timer.start(self._debounce_ms)

    def _check_session(self, session: _EditSession, *, force: bool, allow_schedule: bool) -> bool:
        sig = file_signature(session.path)
        if sig is None:
            session.debounce_pending = False
            session.pending_retry = False
            return False
        if sig != session.bad_sig:
            session.bad_reads = 0
            session.warned_bad = False
            session.bad_sig = None
        if session.warned_bad and sig == session.bad_sig:
            session.debounce_pending = False
            return False
        if (
            not force
            and sig == session.last_sig
            and not session.debounce_pending
            and not session.pending_retry
            and session.bad_reads == 0
        ):
            return False

        result = read_stable_gra(session.path)
        if result.status == "missing":
            session.debounce_pending = False
            session.pending_retry = False
            return False
        if result.status == "changing":
            session.debounce_pending = True
            return allow_schedule
        if result.status == "invalid":
            return self._handle_invalid_read(session, result.signature or sig, allow_schedule=allow_schedule)

        assert result.data is not None
        data = result.data
        final_sig = result.signature or sig
        session.bad_reads = 0
        session.warned_bad = False
        session.bad_sig = None
        session.debounce_pending = False

        new_sha = data_sha256(data)
        # すでに図へ取り込んだ中身と同じで更新も無いなら、Ctrl+Z 後の閉じ際などで勝手に戻さない
        if force and final_sig == session.last_sig and new_sha == session.taken_sha256 and not session.pending_retry:
            return False

        if session.doc_generation != self._doc_generation:
            self._mark_missing_project(session, final_sig, new_sha)
            return False

        doc = self._window.document
        if session.project_id not in doc.projects or not _doc_uses_project(doc, session.project_id):
            self._mark_missing_project(session, final_sig, new_sha)
            return False

        if doc.projects[session.project_id].data == data:
            session.last_sig = final_sig
            session.pending_retry = False
            if session.taken_sha256 != new_sha:
                session.taken_sha256 = new_sha
                self._update_info(session)
            return False

        if _is_pointer_busy(self._window):
            session.pending_retry = True
            return False

        if not self._window.finish_editing():
            session.pending_retry = True
            return False

        doc = self._window.document
        if session.doc_generation != self._doc_generation or session.project_id not in doc.projects or not _doc_uses_project(
            doc, session.project_id
        ):
            self._mark_missing_project(session, final_sig, new_sha)
            return False

        new_doc = replace_project_data(doc, session.project_id, data)
        applied = self._window.apply_document(new_doc, fit=False)
        session.last_sig = final_sig
        session.pending_retry = False
        session.warned_missing_proj = False
        if session.taken_sha256 != new_sha:
            session.taken_sha256 = new_sha
            self._update_info(session)
        if applied:
            self._window.show_toast(REPLACED_TOAST)
        return False

    def _handle_invalid_read(self, session: _EditSession, sig: FileSignature, *, allow_schedule: bool) -> bool:
        session.bad_reads += 1
        session.bad_sig = sig
        if session.bad_reads < MAX_BAD_READS:
            session.debounce_pending = True
            return allow_schedule
        session.debounce_pending = False
        session.last_sig = sig
        if not session.warned_bad:
            session.warned_bad = True
            self._window.show_toast(READ_FAILED_TOAST)
        return False

    def _mark_missing_project(self, session: _EditSession, sig: FileSignature, new_sha: str) -> None:
        session.last_sig = sig
        session.pending_retry = False
        if new_sha != session.taken_sha256 and not session.warned_missing_proj:
            session.warned_missing_proj = True
            self._window.show_toast(MISSING_GRAPH_TOAST)

    def _update_info(self, session: _EditSession) -> None:
        folder_str = str(session.folder)
        target_norm = _norm_path(folder_str)
        watched_match = next((p for p in self._watcher.directories() if _norm_path(p) == target_norm), None)
        if watched_match is not None:
            self._watcher.removePath(watched_match)
        try:
            write_edit_info(session.folder, session.project_id, session.file_name, session.taken_sha256)
        except OSError:
            pass
        finally:
            if watched_match is not None and not self._closed and session.folder.is_dir():
                self._watcher.addPath(folder_str)
