"""拾えなかった Graphica の保存の片付け・図を開いたときの確認・一覧からの復旧をつなぐ。"""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QLockFile, QTimer

from folica.model.document import Document, Graph, Id
from folica.model.edit import replace_project_data
from folica.model.graph_edit import (
    Clock,
    LeftoverEdit,
    LockAcquirer,
    LockRelease,
    cleanup_old_edit_folders,
    data_sha256,
    is_owned_edit_folder,
    read_leftover_edit,
    read_stable_gra,
    remove_edit_folder,
    write_edit_info,
    write_gra_atomic,
)

from .graph_edit_dialog import (
    GraphEditRestoreDialog,
    RestoreChoice,
    ask_replace_leftover,
    choose_gra_save_path,
)

if TYPE_CHECKING:
    from .graph_edit_controller import GraphEditController
    from .main_window import MainWindow

NO_LEFTOVERS_TOAST = "取り戻すグラフはありません"
PLACED_TOAST = "グラフを置きました"
SAVED_COPY_TOAST = "保存しました"
DELETED_TOAST = "消しました"
REPLACED_TOAST = "グラフを差し替えました"
READ_ERROR_TOAST = "Graphica で保存したファイルを読めませんでした。もう一度試してください"
FIX_INPUT_TOAST = "グラフを置けませんでした。入れた数を直してから、もう一度試してください"

AskReplaceFn = Callable[[LeftoverEdit, str], bool]
ChooseActionFn = Callable[[tuple[LeftoverEdit, ...]], tuple[RestoreChoice, str]]
ChooseSavePathFn = Callable[[LeftoverEdit], Path | None]


def take_edit_lock(base_folder: Path, folder_id: str) -> LockRelease | None:
    """ほかの Folica が使っている作業用フォルダは None。落ちた Folica の鍵は Qt が見分けて外す。"""
    try:
        base_folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        return None
    lock = QLockFile(str(base_folder / f"{folder_id}.lock"))
    lock.setStaleLockTime(0)  # 時間では外さない。長く開いたままのグラフを横取りしないため
    if not lock.tryLock(0):
        return None
    released = False

    def _release() -> None:
        nonlocal released
        if not released:
            released = True
            lock.unlock()

    return _release


def _doc_uses_project(doc: Document, project_id: Id) -> bool:
    return any(isinstance(item, Graph) and item.project == project_id for page in doc.pages for item in page.items)


class GraphEditRestore:
    """拾えなかった Graphica の保存の片付け・起動後の確認・メニューからの復旧を担当する。"""

    def __init__(
        self,
        window: MainWindow,
        controller: GraphEditController,
        *,
        take_lock: LockAcquirer | None = None,
        now: Clock | None = None,
        ask_replace: AskReplaceFn | None = None,
        choose_action: ChooseActionFn | None = None,
        choose_save_path: ChooseSavePathFn | None = None,
    ) -> None:
        self._window = window
        self._controller = controller
        self.take_lock: LockAcquirer = take_lock if take_lock is not None else take_edit_lock
        self.now: Clock = now if now is not None else time.time
        self.ask_replace: AskReplaceFn = (
            ask_replace if ask_replace is not None else (lambda _leftover, name: ask_replace_leftover(self._window, name))
        )
        self.choose_action: ChooseActionFn = choose_action if choose_action is not None else self._ask_dialog
        self.choose_save_path: ChooseSavePathFn = (
            choose_save_path
            if choose_save_path is not None
            else (lambda leftover: choose_gra_save_path(self._window, leftover.file_name))
        )
        self._scheduled_generation: int | None = None

    def cleanup_old(self, base_folder: Path) -> tuple[Path, ...]:
        """7 日より長く変わっていない図に取り込み済みの作業用フォルダを片付ける。"""
        return cleanup_old_edit_folders(base_folder, take_lock=self.take_lock, now=self.now)

    def schedule_offer_for_document(self, expected_generation: int) -> None:
        """図を開いた直後、イベントが 1 周してから拾えなかった保存を聞く。"""
        if self._controller.folder is None or self._controller.is_closed:
            return
        self._scheduled_generation = expected_generation
        QTimer.singleShot(0, self._controller, lambda gen=expected_generation: self._run_scheduled_offer(gen))

    def _run_scheduled_offer(self, expected_generation: int) -> None:
        if self._scheduled_generation != expected_generation:
            return
        if self._controller.is_closed or self._controller.folder is None:
            return
        if self._controller.doc_generation != expected_generation:
            return
        self.offer_for_document()

    def offer_for_document(self, *, ask_replace: AskReplaceFn | None = None) -> int:
        """今の図と一致する拾えなかった保存があれば 1 つずつ聞き、差し替えた件数を返す。"""
        base_folder = self._controller.folder
        if base_folder is None or self._controller.is_closed:
            return 0
        ask = ask_replace if ask_replace is not None else self.ask_replace
        start_gen = self._controller.doc_generation

        locks = self._lock_unwatched_folders(base_folder)
        replaced = 0
        try:
            doc = self._window.document
            matched = self._matching_newest_per_project(base_folder, locks, doc)
            keep_ids = {item.folder_id for item in matched}
            for fid in list(locks):
                if fid not in keep_ids:
                    locks.pop(fid)()

            for candidate in matched:
                if self._controller.is_closed or self._controller.doc_generation != start_gen:
                    break
                doc = self._window.document
                project = doc.projects.get(candidate.project_id)
                if project is None or not _doc_uses_project(doc, candidate.project_id):
                    continue
                if data_sha256(project.data) != candidate.taken_sha256:
                    continue

                display_name = project.file_name or candidate.file_name
                self._controller.pause()
                try:
                    accepted = bool(ask(candidate, display_name))
                finally:
                    self._controller.resume()
                if not accepted:
                    continue

                if self._apply_leftover_replacement(candidate, start_gen, locks):
                    replaced += 1
        finally:
            for release in locks.values():
                release()
        return replaced

    def open_dialog(
        self,
        *,
        choose_action: ChooseActionFn | None = None,
        choose_save_path: ChooseSavePathFn | None = None,
    ) -> bool:
        """拾えなかった保存の一覧を出し、配置・別名保存・削除を行う。1 件以上処理したら True。"""
        base_folder = self._controller.folder
        if base_folder is None or self._controller.is_closed:
            return False
        chooser = choose_action if choose_action is not None else self.choose_action
        save_picker = choose_save_path if choose_save_path is not None else self.choose_save_path

        locks = self._lock_unwatched_folders(base_folder)
        acted = False
        try:
            leftovers = self._read_locked_leftovers(base_folder, locks)
            if not leftovers:
                self._window.show_toast(NO_LEFTOVERS_TOAST)
                return False

            while leftovers := self._read_locked_leftovers(base_folder, locks):
                self._controller.pause()
                try:
                    choice, folder_id = chooser(leftovers)
                finally:
                    self._controller.resume()
                if choice == "close":
                    return acted
                target = next((item for item in leftovers if item.folder_id == folder_id), None)
                if target is None:
                    continue

                if choice == "place":
                    if self._place_leftover(target):
                        return True
                elif choice == "save":
                    if self._save_leftover_copy(target, save_picker):
                        acted = True
                elif choice == "delete":
                    if self._delete_leftover(base_folder, target, locks):
                        acted = True
        finally:
            for release in locks.values():
                release()
        return acted

    def _lock_unwatched_folders(self, base_folder: Path) -> dict[str, LockRelease]:
        locks: dict[str, LockRelease] = {}
        try:
            if not base_folder.is_dir():
                return locks
            entries = list(base_folder.iterdir())
        except OSError:
            return locks
        active_ids = self._controller.active_folder_ids
        for entry in entries:
            if entry.name in active_ids or not is_owned_edit_folder(base_folder, entry):
                continue
            release = self.take_lock(base_folder, entry.name)
            if release is not None:
                locks[entry.name] = release
        return locks

    def _read_locked_leftovers(self, base_folder: Path, locks: dict[str, LockRelease]) -> tuple[LeftoverEdit, ...]:
        found: list[LeftoverEdit] = []
        for folder_id in list(locks):
            leftover = read_leftover_edit(base_folder, base_folder / folder_id)
            if leftover is not None:
                found.append(leftover)
        return tuple(sorted(found, key=lambda item: item.saved_at, reverse=True))

    def _matching_newest_per_project(
        self,
        base_folder: Path,
        locks: dict[str, LockRelease],
        doc: Document,
    ) -> list[LeftoverEdit]:
        matched: list[LeftoverEdit] = []
        seen_projects: set[Id] = set()
        for item in self._read_locked_leftovers(base_folder, locks):
            if item.project_id in seen_projects:
                continue
            project = doc.projects.get(item.project_id)
            if project is None or not _doc_uses_project(doc, item.project_id):
                continue
            if data_sha256(project.data) != item.taken_sha256:
                continue
            seen_projects.add(item.project_id)
            matched.append(item)
        return matched

    def _apply_leftover_replacement(
        self,
        candidate: LeftoverEdit,
        expected_generation: int,
        locks: dict[str, LockRelease],
    ) -> bool:
        result = read_stable_gra(candidate.path)
        if result.status != "ok" or result.data is None:
            self._window.show_toast(READ_ERROR_TOAST)
            return False
        if not self._window.finish_editing():
            return False
        if self._controller.is_closed or self._controller.doc_generation != expected_generation:
            return False
        doc = self._window.document
        project = doc.projects.get(candidate.project_id)
        if project is None or not _doc_uses_project(doc, candidate.project_id):
            return False
        if data_sha256(project.data) != candidate.taken_sha256:
            return False

        new_sha = data_sha256(result.data)
        applied = False
        if project.data != result.data:
            new_doc = replace_project_data(doc, candidate.project_id, result.data)
            applied = self._window.apply_document(new_doc, fit=False)

        # 監視を始める前に info.json を更新し、書き換えで空回りしないようにする
        try:
            write_edit_info(candidate.folder, candidate.project_id, candidate.file_name, new_sha)
        except OSError:
            pass
        lock_release = locks.pop(candidate.folder_id, None)
        self._controller.watch_existing(candidate, new_sha, result.signature, lock_release)
        if applied:
            self._window.show_toast(REPLACED_TOAST)
        return applied

    def _place_leftover(self, target: LeftoverEdit) -> bool:
        result = read_stable_gra(target.path)
        if result.status != "ok" or result.data is None:
            self._window._show_error(
                "グラフを置けませんでした",
                "ファイルを読めませんでした。少し待ってから、もう一度試してください。",
            )
            return False
        if not self._window.finish_editing():
            self._window.show_toast(FIX_INPUT_TOAST)
            return False
        page = self._window.current_page
        placed_ids = self._window.graph_drop.place_paths(
            [target.path],
            center_mm=(page.width / 2.0, page.height / 2.0),
        )
        if not placed_ids:
            return False
        actual_sha = data_sha256(result.data)
        placed_graph = next((item for item in self._window.current_page.items if item.id == placed_ids[0]), None)
        if isinstance(placed_graph, Graph):
            placed_project = self._window.document.projects.get(placed_graph.project)
            if placed_project is not None:
                actual_sha = data_sha256(placed_project.data)
        try:
            write_edit_info(target.folder, target.project_id, target.file_name, actual_sha)
        except OSError:
            pass
        self._window.show_toast(PLACED_TOAST)
        return True

    def _save_leftover_copy(self, target: LeftoverEdit, save_picker: ChooseSavePathFn) -> bool:
        result = read_stable_gra(target.path)
        if result.status != "ok" or result.data is None:
            self._window._show_error(
                "保存できませんでした",
                "ファイルを読めませんでした。少し待ってから、もう一度試してください。",
            )
            return False
        self._controller.pause()
        try:
            dest = save_picker(target)
        finally:
            self._controller.resume()
        if dest is None:
            return False
        try:
            write_gra_atomic(dest, result.data)
        except OSError as exc:
            self._window._show_error(
                "保存できませんでした",
                f"ファイルを書き込めませんでした（{exc}）。保存先やディスクの空きを確かめてください。",
            )
            return False
        try:
            write_edit_info(target.folder, target.project_id, target.file_name, data_sha256(result.data))
        except OSError:
            pass
        self._window.show_toast(SAVED_COPY_TOAST)
        return True

    def _delete_leftover(self, base_folder: Path, target: LeftoverEdit, locks: dict[str, LockRelease]) -> bool:
        if not remove_edit_folder(base_folder, target.folder, target.file_name):
            self._window._show_error(
                "消せませんでした",
                "ほかのアプリが使っているかもしれません。少し待ってから、やり直してください。",
            )
            return False
        release = locks.pop(target.folder_id, None)
        if release is not None:
            release()
        self._window.show_toast(DELETED_TOAST)
        return True

    def _ask_dialog(self, leftovers: tuple[LeftoverEdit, ...]) -> tuple[RestoreChoice, str]:
        dialog = GraphEditRestoreDialog(leftovers, self._window)
        dialog.exec()
        result = (dialog.choice, dialog.selected_id if dialog.choice != "close" else "")
        dialog.deleteLater()
        return result
