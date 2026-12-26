"""Graphica でグラフを開いて直し、保存されたら図へ差し替えるコントローラ。"""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

from PySide6.QtCore import QFileSystemWatcher, QObject, QProcess, QStandardPaths, Qt, QTimer
from PySide6.QtWidgets import QApplication

from folica.model.document import Document, Graph, Id
from folica.model.edit import replace_project_data
from folica.model.graph_edit import (
    Clock,
    FileSignature,
    LeftoverEdit,
    LockAcquirer,
    LockRelease,
    create_edit_file,
    data_sha256,
    edit_file_names,
    file_matches_bytes,
    file_signature,
    read_stable_gra,
    write_edit_info,
)
from folica.model.sheets import sheet_label
from folica.model.sync import pages_using, project_to_update, sync_key
from folica.render.base import NO_DATA
from folica.render.launch import outside
from folica.render.locate import editor_command

from .graph_edit_restore import (
    AskReplaceFn,
    ChooseActionFn,
    ChooseSavePathFn,
    GraphEditRestore,
)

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
    with outside():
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
        with outside():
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
    lock_release: LockRelease | None = None
    graph_id: Id | None = None  # 開いたグラフと、そのときの同期の番号。取り戻したものには無い
    key: Id | None = None
    debounce_pending: bool = False
    bad_reads: int = 0
    bad_sig: FileSignature | None = None
    warned_bad: bool = False
    warned_missing_proj: bool = False
    pending_retry: bool = False


class GraphEditController(QObject):
    """start を呼ぶまで何もしない(テストの窓が本物の Graphica や利用者フォルダを触らないように)。"""

    def __init__(
        self,
        window: MainWindow,
        *,
        launcher: Launcher | None = None,
        take_lock: LockAcquirer | None = None,
        now: Clock | None = None,
        ask_replace: AskReplaceFn | None = None,
        choose_action: ChooseActionFn | None = None,
        choose_save_path: ChooseSavePathFn | None = None,
    ) -> None:
        super().__init__(window)
        self._window = window
        self._launcher: Launcher = launcher if launcher is not None else launch_graphica
        self._folder: Path | None = None
        self._closed = False
        self._pause_count = 0
        self._doc_generation = 0
        self._sessions: list[_EditSession] = []
        self._debounce_ms = DEBOUNCE_MS
        self.restore = GraphEditRestore(
            window,
            self,
            take_lock=take_lock,
            now=now,
            ask_replace=ask_replace,
            choose_action=choose_action,
            choose_save_path=choose_save_path,
        )
        self._watcher = QFileSystemWatcher(self)
        self._watcher.directoryChanged.connect(self._on_directory_changed)
        self._poll_timer = QTimer(self, interval=POLL_INTERVAL_MS)
        self._poll_timer.timeout.connect(self._on_poll_timeout)
        self._debounce_timer = QTimer(self, singleShot=True, interval=DEBOUNCE_MS)
        self._debounce_timer.timeout.connect(self._on_debounce_timeout)
        window.document_changed.connect(self._on_document_changed)

    @property
    def folder(self) -> Path | None:
        return self._folder

    @property
    def is_closed(self) -> bool:
        return self._closed

    @property
    def is_paused(self) -> bool:
        return self._pause_count > 0

    @property
    def doc_generation(self) -> int:
        return self._doc_generation

    @property
    def active_folder_ids(self) -> frozenset[str]:
        """今の図で実際に使っているグラフにひも付く作業用フォルダ ID 群。"""
        self._retarget()
        doc = self._window.document
        return frozenset(
            session.folder.name
            for session in self._sessions
            if session.doc_generation == self._doc_generation
            and session.project_id in doc.projects
            and _doc_uses_project(doc, session.project_id)
        )

    @property
    def owned_folder_ids(self) -> frozenset[str]:
        """この窓がすでに鍵を持っている作業用フォルダ ID 群(前の図・削除済みグラフ分を含む)。"""
        return frozenset(session.folder.name for session in self._sessions if session.lock_release is not None)

    def pause(self) -> None:
        """差し替えを一時停止する(未保存確認中など)。"""
        self._pause_count += 1

    def resume(self) -> None:
        """差し替えの一時停止を戻す。"""
        if self._pause_count > 0:
            self._pause_count -= 1
        if self._pause_count == 0 and not self._closed and self._folder is not None:
            if any(s.debounce_pending or s.pending_retry for s in self._sessions):
                for s in self._sessions:
                    if s.pending_retry:
                        s.debounce_pending = True
                self._debounce_timer.start(self._debounce_ms)

    def start(
        self,
        folder: Path,
        *,
        launcher: Launcher | None = None,
        take_lock: LockAcquirer | None = None,
        now: Clock | None = None,
    ) -> None:
        """作業用フォルダを決めて古い作業用フォルダを片付け、見張りを始める。"""
        self._folder = folder
        if launcher is not None:
            self._launcher = launcher
        if take_lock is not None:
            self.restore.take_lock = take_lock
        if now is not None:
            self.restore.now = now
        self._closed = False
        self.restore.cleanup_old(folder)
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
        if project.removed:
            self._window.show_toast(NO_DATA)
            return False
        self._retarget()
        session = self._find_reusable_session(project.id, project.data)
        if session is None:
            folder_id = uuid4().hex
            lock_release = self.restore.take_lock(self._folder, folder_id)
            if lock_release is None:
                self._window.show_toast(WORK_FILE_FAILED_TOAST)
                return False
            try:
                created = create_edit_file(
                    self._folder,
                    project.id,
                    self._name_for(project.id),
                    project.data,
                    folder_id=folder_id,
                )
            except OSError:
                lock_release()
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
                lock_release=lock_release,
            )
            self._sessions.append(session)
            self._watcher.addPath(str(session.folder))
        session.graph_id, session.key = graph.id, sync_key(graph)
        if not self._invoke_launcher(session.path):
            self._window.show_toast(OPEN_FAILED_TOAST)
            return False
        return True

    def watch_existing(
        self,
        leftover: LeftoverEdit,
        taken_sha256: str,
        signature: FileSignature | None,
        lock_release: LockRelease | None,
    ) -> None:
        """取り戻した作業用フォルダを、この窓の見張りに加える。同じフォルダの古い見張りは外して鍵を引き継ぐ。"""
        inherited_lock: LockRelease | None = None
        target_norm = _norm_path(leftover.folder)
        remaining: list[_EditSession] = []
        for old in self._sessions:
            if _norm_path(old.folder) == target_norm:
                if old.lock_release is not None:
                    if inherited_lock is None:
                        inherited_lock = old.lock_release
                    else:
                        old.lock_release()
                    old.lock_release = None
            else:
                remaining.append(old)
        self._sessions = remaining

        if inherited_lock is not None:
            if lock_release is not None and lock_release is not inherited_lock:
                lock_release()
            final_lock: LockRelease | None = inherited_lock
        else:
            final_lock = lock_release

        session = _EditSession(
            folder=leftover.folder,
            path=leftover.path,
            project_id=leftover.project_id,
            file_name=leftover.file_name,
            doc_generation=self._doc_generation,
            taken_sha256=taken_sha256,
            last_sig=signature,
            lock_release=final_lock,
        )
        self._sessions.append(session)
        self.reattach_watcher(leftover.folder)

    def detach_watcher(self, folder: Path) -> bool:
        """指定フォルダの監視を一時的に外す。外したら True。"""
        target_norm = _norm_path(folder)
        matched = next((p for p in self._watcher.directories() if _norm_path(p) == target_norm), None)
        if matched is None:
            return False
        self._watcher.removePath(matched)
        return True

    def reattach_watcher(self, folder: Path) -> None:
        """指定フォルダが未監視なら監視に加える。"""
        if self._closed or not folder.is_dir():
            return
        target_norm = _norm_path(folder)
        if not any(_norm_path(p) == target_norm for p in self._watcher.directories()):
            self._watcher.addPath(str(folder))

    def release_session(self, folder_id: str) -> None:
        """削除された作業用フォルダの古い見張りを外し、持っている鍵を放す。"""
        remaining: list[_EditSession] = []
        for session in self._sessions:
            if session.folder.name == folder_id:
                self.detach_watcher(session.folder)
                if session.lock_release is not None:
                    session.lock_release()
                    session.lock_release = None
            else:
                remaining.append(session)
        self._sessions = remaining

    def write_info_safely(
        self,
        folder: Path,
        project_id: Id,
        file_name: str,
        taken_sha256: str,
    ) -> None:
        """監視の空回りを防ぎながら info.json を更新し、同じフォルダの見張り状態も合わせる。"""
        was_watched = self.detach_watcher(folder)
        try:
            write_edit_info(folder, project_id, file_name, taken_sha256)
        except OSError:
            pass
        else:
            target_norm = _norm_path(folder)
            for session in self._sessions:
                if _norm_path(session.folder) == target_norm:
                    session.taken_sha256 = taken_sha256
        finally:
            if was_watched:
                self.reattach_watcher(folder)

    def offer_restore_dialog(
        self,
        *,
        choose_action: ChooseActionFn | None = None,
        choose_save_path: ChooseSavePathFn | None = None,
    ) -> bool:
        """拾えなかった保存の一覧画面を開く。"""
        return self.restore.open_dialog(choose_action=choose_action, choose_save_path=choose_save_path)

    def offer_for_document(self, *, ask_replace: AskReplaceFn | None = None) -> int:
        """今の図と一致する拾えなかった保存があれば聞く。"""
        return self.restore.offer_for_document(ask_replace=ask_replace)

    def check(self) -> None:
        """見張っている作業用ファイルの変化を確かめ、必要なら図へ差し替える。"""
        if self._folder is None or self._closed or self.is_paused:
            return
        self._check_sessions(
            only_debounced=False,
            force=False,
            allow_schedule=True,
            current_doc_only=False,
            skip_debounced=False,
        )

    def flush_pending(self) -> None:
        """閉じるとき・別の図に替える前に、まだ読んでいない保存があれば今の図へ差し替える。"""
        if self._folder is None or self._closed or self.is_paused:
            return
        self._check_sessions(
            only_debounced=False,
            force=True,
            allow_schedule=False,
            current_doc_only=True,
            skip_debounced=False,
        )

    def document_replaced(self, *, is_new: bool = False) -> None:
        """別の図を開いた・新規作成した後に呼ぶ。それまでの作業用ファイルは前の図のものになる。"""
        self._doc_generation += 1
        self.restore.cancel_scheduled_offer()
        for session in self._sessions:
            session.pending_retry = False
            session.debounce_pending = False
            session.bad_reads = 0
            session.bad_sig = None
            session.warned_bad = False
            session.last_sig = file_signature(session.path)
        if not is_new and self._folder is not None and not self._closed:
            self.restore.schedule_offer_for_document(self._doc_generation)

    def close(self) -> None:
        """監視を止めて鍵を放す(開いている Graphica が後から保存できるよう、フォルダは消さない)。"""
        self._poll_timer.stop()
        self._debounce_timer.stop()
        self.restore.cancel_scheduled_offer()
        self._closed = True
        watched = self._watcher.directories()
        if watched:
            self._watcher.removePaths(watched)
        for session in self._sessions:
            if session.lock_release is not None:
                session.lock_release()
                session.lock_release = None

    def _retarget(self) -> None:
        """Graphica で開いている間に同期を切り替えたときは、開いたグラフの方に付いていく。"""
        doc = self._window.document
        for session in self._sessions:
            if session.doc_generation != self._doc_generation:
                continue
            target = project_to_update(doc, session.graph_id, session.key, session.project_id)
            if target != session.project_id:
                session.project_id = target
                self._update_info(session)

    def _on_document_changed(self, _doc: object) -> None:
        # 同期を切った直後にグラフが消えても、付いていく先を取り違えないように、変わるたびに決め直す
        self._retarget()
        doc = self._window.document
        for session in self._sessions:
            if session.doc_generation != self._doc_generation or not session.warned_missing_proj:
                continue
            if _doc_uses_project(doc, session.project_id):
                # 消えていた間に Graphica で保存した分を、元に戻したグラフに入れる
                session.warned_missing_proj, session.pending_retry = False, True

    def _name_for(self, project_id: Id) -> str:
        opened = {s.project_id: s.file_name for s in self._sessions if s.doc_generation == self._doc_generation}
        return edit_file_names(self._window.document, opened)[project_id]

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
        if self.is_paused:
            session.pending_retry = True
            return
        self._debounce_timer.start(self._debounce_ms)

    def _on_poll_timeout(self) -> None:
        if self._folder is None or self._closed or self.is_paused:
            return
        self._check_sessions(
            only_debounced=False,
            force=False,
            allow_schedule=True,
            current_doc_only=False,
            skip_debounced=True,
        )

    def _on_debounce_timeout(self) -> None:
        if self._folder is None or self._closed or self.is_paused:
            return
        self._check_sessions(
            only_debounced=True,
            force=False,
            allow_schedule=True,
            current_doc_only=False,
            skip_debounced=False,
        )

    def _check_sessions(
        self,
        *,
        only_debounced: bool,
        force: bool,
        allow_schedule: bool,
        current_doc_only: bool,
        skip_debounced: bool,
    ) -> None:
        need_debounce = False
        self._retarget()
        for session in list(self._sessions):
            if current_doc_only and session.doc_generation != self._doc_generation:
                continue
            if only_debounced and not session.debounce_pending:
                continue
            if skip_debounced and session.debounce_pending and self._debounce_timer.isActive():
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

        if not force and _is_pointer_busy(self._window):
            session.pending_retry = True
            return False

        finished = self._window.finish_editing()
        if not force and not finished:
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
            others = [p for p in pages_using(new_doc, session.project_id) if p.id != self._window.current_page_id]
            where = f"「{sheet_label(new_doc, others[0])}」" if len(others) == 1 else f"ほかの {len(others)} 枚のシート"
            self._window.show_toast(f"{REPLACED_TOAST}。{where}の同じグラフも替わりました" if others else REPLACED_TOAST)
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
        was_watched = self.detach_watcher(session.folder)
        try:
            write_edit_info(session.folder, session.project_id, session.file_name, session.taken_sha256)
        except OSError:
            pass
        finally:
            if was_watched:
                self.reattach_watcher(session.folder)
