"""拾えなかった Graphica の保存の片付け・図を開いたときの確認・一覧からの復旧をつなぐ。"""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QLockFile, QTimer
from PySide6.QtWidgets import QApplication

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

OFFER_RETRY_MS = 50

NO_LEFTOVERS_TOAST = "取り戻すグラフはありません"
PLACED_TOAST = "グラフを置きました"
SAVED_COPY_TOAST = "保存しました"
DELETED_TOAST = "消しました"
CHANGED_NOT_DELETED_TOAST = "Graphica で新しく保存されたので、消しませんでした"
REPLACED_TOAST = "グラフを差し替えました"
READ_ERROR_TOAST = "Graphica で保存したファイルを読めませんでした。もう一度試してください"
FIX_INPUT_TOAST = "グラフを置けませんでした。入れた数を直してから、もう一度試してください"

AskReplaceFn = Callable[[LeftoverEdit, str], bool]
ChooseActionFn = Callable[[tuple[LeftoverEdit, ...]], tuple[RestoreChoice, str]]
ChooseSavePathFn = Callable[[LeftoverEdit], Path | None]


def _noop_release() -> None:
    """すでにこの窓が鍵を持っているフォルダ用のダミー解放関数。"""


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
            else (lambda leftover: choose_gra_save_path(self._window, leftover.shown_name))
        )
        self._scheduled_generation: int | None = None
        self._offer_retry_ms = OFFER_RETRY_MS
        self._offer_timer = QTimer(controller, singleShot=True)
        self._offer_timer.timeout.connect(self._run_scheduled_offer)

    def cleanup_old(self, base_folder: Path) -> tuple[Path, ...]:
        """7 日より長く変わっていない図に取り込み済みの作業用フォルダを片付ける。"""
        return cleanup_old_edit_folders(base_folder, take_lock=self.take_lock, now=self.now)

    def cancel_scheduled_offer(self) -> None:
        """予約中の起動後確認を取り消す。"""
        self._scheduled_generation = None
        self._offer_timer.stop()

    def schedule_offer_for_document(self, expected_generation: int) -> None:
        """図を開いた直後、イベントが 1 周してから拾えなかった保存を聞く。"""
        if self._controller.folder is None or self._controller.is_closed:
            return
        self._scheduled_generation = expected_generation
        self._offer_timer.start(0)

    def _run_scheduled_offer(self, expected_generation: int | None = None) -> None:
        gen = self._scheduled_generation if expected_generation is None else expected_generation
        if gen is None or self._scheduled_generation != gen:
            return
        if self._controller.is_closed or self._controller.folder is None or self._controller.doc_generation != gen:
            self.cancel_scheduled_offer()
            return
        if self._controller.is_paused or QApplication.activeModalWidget() is not None:
            self._offer_timer.start(self._offer_retry_ms)
            return
        self._scheduled_generation = None
        self.offer_for_document()

    def offer_for_document(self, *, ask_replace: AskReplaceFn | None = None) -> int:
        """今の図と一致する拾えなかった保存があれば 1 つずつ聞き、差し替えた件数を返す。"""
        base_folder = self._controller.folder
        if base_folder is None or self._controller.is_closed:
            return 0
        ask = ask_replace if ask_replace is not None else self.ask_replace
        start_gen = self._controller.doc_generation

        leftovers, locks = self._acquire_leftovers(base_folder)
        replaced = 0
        try:
            doc = self._window.document
            matched = self._matching_newest_per_project(leftovers, doc)
            self._release_unused_locks(locks, {item.folder_id for item in matched})

            for candidate in matched:
                if self._controller.is_closed or self._controller.doc_generation != start_gen:
                    break
                doc = self._window.document
                project = doc.projects.get(candidate.project_id)
                if project is None or not _doc_uses_project(doc, candidate.project_id):
                    continue
                if data_sha256(project.data) != candidate.taken_sha256:
                    continue

                display_name = project.file_name or candidate.shown_name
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
        if not self._window.finish_editing():
            self._window.show_toast(FIX_INPUT_TOAST)
            return False
        chooser = choose_action if choose_action is not None else self.choose_action
        save_picker = choose_save_path if choose_save_path is not None else self.choose_save_path

        leftovers, locks = self._acquire_leftovers(base_folder)
        acted = False
        try:
            if not leftovers:
                self._window.show_toast(NO_LEFTOVERS_TOAST)
                return False

            while True:
                self._controller.pause()
                try:
                    choice, folder_id = chooser(leftovers)
                finally:
                    self._controller.resume()
                if choice == "close":
                    return acted
                target = next((item for item in leftovers if item.folder_id == folder_id), None)
                if target is not None:
                    if choice == "place":
                        if self._place_leftover(target):
                            return True
                    elif choice == "save":
                        if self._save_leftover_copy(target, save_picker):
                            acted = True
                    elif choice == "delete":
                        if self._delete_leftover(base_folder, target, locks):
                            acted = True

                leftovers = self._read_locked_leftovers(base_folder, locks)
                self._release_unused_locks(locks, {item.folder_id for item in leftovers})
                if not leftovers:
                    return acted
        finally:
            for release in locks.values():
                release()
        return acted

    def _acquire_leftovers(self, base_folder: Path) -> tuple[tuple[LeftoverEdit, ...], dict[str, LockRelease]]:
        """一覧に出す対象だけ鍵を保持して返し、対象外フォルダの鍵はその場で放す。"""
        locks: dict[str, LockRelease] = {}
        found: list[LeftoverEdit] = []
        try:
            if not base_folder.is_dir():
                return (), locks
            entries = list(base_folder.iterdir())
        except OSError:
            return (), locks
        active_ids = self._controller.active_folder_ids
        owned_ids = self._controller.owned_folder_ids
        try:
            for entry in entries:
                if entry.name in active_ids or not is_owned_edit_folder(base_folder, entry):
                    continue
                if entry.name in owned_ids:
                    leftover = read_leftover_edit(base_folder, entry)
                    if leftover is not None:
                        locks[entry.name] = _noop_release
                        found.append(leftover)
                    continue
                release = self.take_lock(base_folder, entry.name)
                if release is None:
                    continue
                try:
                    leftover = read_leftover_edit(base_folder, entry)
                except Exception:
                    release()
                    raise
                if leftover is None:
                    release()
                else:
                    locks[entry.name] = release
                    found.append(leftover)
        except Exception:
            for release in locks.values():
                release()
            raise
        return tuple(sorted(found, key=lambda item: item.saved_at, reverse=True)), locks

    def _release_unused_locks(self, locks: dict[str, LockRelease], keep_ids: set[str]) -> None:
        for fid in list(locks):
            if fid not in keep_ids:
                locks.pop(fid)()

    def _read_locked_leftovers(self, base_folder: Path, locks: dict[str, LockRelease]) -> tuple[LeftoverEdit, ...]:
        found: list[LeftoverEdit] = []
        for folder_id in list(locks):
            leftover = read_leftover_edit(base_folder, base_folder / folder_id)
            if leftover is not None:
                found.append(leftover)
        return tuple(sorted(found, key=lambda item: item.saved_at, reverse=True))

    def _matching_newest_per_project(
        self,
        leftovers: tuple[LeftoverEdit, ...],
        doc: Document,
    ) -> list[LeftoverEdit]:
        matched: list[LeftoverEdit] = []
        seen_projects: set[Id] = set()
        for item in leftovers:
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
        self._controller.write_info_safely(candidate.folder, candidate.project_id, candidate.file_name, new_sha)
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
        placed_ids = self._window.graph_drop.place_gra_data(
            [(target.shown_name, result.data)],
            center_mm=(page.width / 2.0, page.height / 2.0),
        )
        if not placed_ids:
            return False
        actual_sha = data_sha256(result.data)
        self._controller.write_info_safely(target.folder, target.project_id, target.file_name, actual_sha)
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
        self._controller.write_info_safely(target.folder, target.project_id, target.file_name, data_sha256(result.data))
        self._window.show_toast(SAVED_COPY_TOAST)
        return True

    def _delete_leftover(self, base_folder: Path, target: LeftoverEdit, locks: dict[str, LockRelease]) -> bool:
        was_watched = self._controller.detach_watcher(target.folder)
        removed = remove_edit_folder(base_folder, target.folder, target.file_name, target.current_sha256)
        if not removed:
            if was_watched:
                self._controller.reattach_watcher(target.folder)
            latest = read_stable_gra(target.path)
            changed = latest.status in ("changing", "invalid") or (
                latest.status == "ok"
                and latest.data is not None
                and data_sha256(latest.data) != target.current_sha256
            )
            if changed:
                self._window.show_toast(CHANGED_NOT_DELETED_TOAST)
            else:
                self._window._show_error(
                    "消せませんでした",
                    "ほかのアプリが使っているかもしれません。少し待ってから、やり直してください。",
                )
            return False
        self._controller.release_session(target.folder_id)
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
