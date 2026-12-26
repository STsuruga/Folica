"""C3 後半: 拾えなかった Graphica の保存の確認・一覧復旧・片付けを検証する。"""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

import folica.__main__ as folica_main
from folica.model.document import Document, Graph, Page, Project
from folica.model.edit import delete_items
from folica.model.graph_edit import (
    CLEANUP_AGE_SECONDS,
    INFO_FILE_NAME,
    LeftoverEdit,
    create_edit_file,
    data_sha256,
    list_leftover_edits,
    read_edit_info,
)
from folica.model.storage import save_document
from folica.render.base import GraphRenderer, RenderRequest
from folica.ui import graph_drop, graph_edit_dialog, graph_edit_restore
from folica.ui.graph_drop import initial_graph_layout
from folica.ui.graph_edit_dialog import (
    GraphEditRestoreDialog,
    ask_replace_leftover,
    choose_gra_save_path,
)
from folica.ui.graph_edit_restore import (
    CHANGED_NOT_DELETED_TOAST,
    DELETED_TOAST,
    FIX_INPUT_TOAST,
    NO_LEFTOVERS_TOAST,
    PLACED_TOAST,
    READ_ERROR_TOAST,
    REPLACED_TOAST,
    SAVED_COPY_TOAST,
    take_edit_lock,
)
from folica.ui.main_window import MainWindow

BASE_TIME = 1_700_000_000.0


class _StubRenderer(GraphRenderer):
    def __init__(self) -> None:
        super().__init__()
        self.requests: list[RenderRequest] = []

    def request(self, request: RenderRequest) -> None:
        self.requests.append(request)


def _atomic_save(target: Path, data: bytes) -> None:
    tmp = target.parent / f".save-{time.monotonic_ns()}.tmp"
    tmp.write_bytes(data)
    os.replace(tmp, target)


def _wait_until(predicate, *, timeout_s: float = 3.0) -> None:
    deadline = time.monotonic() + timeout_s
    while not predicate():
        assert time.monotonic() < deadline, "条件を満たす前に時間切れになりました"
        QApplication.processEvents()


def _flush_events() -> None:
    done: list[bool] = []
    QTimer.singleShot(0, lambda: done.append(True))
    _wait_until(lambda: bool(done))


def _fid(ch: str) -> str:
    return ch * 32


def _make_leftover(
    base: Path,
    folder_id: str,
    file_name: str,
    project_id: str,
    old_data: bytes,
    new_data: bytes,
    saved_at: float,
) -> Path:
    created = create_edit_file(base, project_id, file_name, old_data, folder_id=folder_id)
    _atomic_save(created.path, new_data)
    os.utime(created.path, (saved_at, saved_at))
    return created.folder


def _sample_doc(
    pid: str = "j1",
    file_name: str = "吸光度.gra",
    data: bytes = b'{"v": 1}',
    *,
    width: float = 180.0,
    height: float = 100.0,
) -> Document:
    proj = Project(id=pid, file_name=file_name, data=data)
    g1 = Graph(id="g1", name="グラフ1", x=10.0, y=10.0, w=60.0, h=40.0, project=pid)
    page = Page(id="p1", name="論文用", width=width, height=height, kind="paper", items=(g1,))
    return Document(pages=(page,), projects={pid: proj})


class _FakeMessageBox:
    """QMessageBox を開かずに文面・ボタン・既定ボタン・押した結果を記録して返す。"""

    Icon = QMessageBox.Icon
    ButtonRole = QMessageBox.ButtonRole
    instances: list[_FakeMessageBox] = []
    click_label: str = ""

    def __init__(self, icon, title: str, text: str, parent=None) -> None:
        self.icon = icon
        self.title = title
        self.text = text
        self.parent = parent
        self.buttons: list[tuple[object, str, object]] = []
        self.default_button: object | None = None
        self.escape_button: object | None = None
        self._clicked: object | None = None
        _FakeMessageBox.instances.append(self)

    def addButton(self, label: str, role):
        btn = object()
        self.buttons.append((btn, label, role))
        return btn

    def setDefaultButton(self, btn) -> None:
        self.default_button = btn

    def setEscapeButton(self, btn) -> None:
        self.escape_button = btn

    def exec(self) -> int:
        self._clicked = next((btn for btn, label, _role in self.buttons if label == self.click_label), None)
        return 0

    def clickedButton(self):
        return self._clicked

    def button_labels(self) -> list[str]:
        return [label for _btn, label, _role in self.buttons]

    def label_of(self, target) -> str | None:
        return next((label for btn, label, _role in self.buttons if btn is target), None)


@pytest.fixture
def make_window(qapp, tmp_path: Path):
    windows: list[MainWindow] = []
    editing_dir = tmp_path / "editing"

    def _make(
        doc: Document | None = None,
        *,
        start: bool = True,
        now: float | None = None,
        ask_replace=None,
    ) -> tuple[MainWindow, list[Path], Path]:
        launched: list[Path] = []
        window = MainWindow(theme="light", renderer=_StubRenderer())
        window.resize(1280, 720)
        if doc is not None:
            window._replace_document(doc, None, is_new=True)
        if ask_replace is not None:
            window.graph_edit.restore.ask_replace = ask_replace
        if start:
            window.graph_edit.start(
                editing_dir,
                launcher=lambda p: (launched.append(p) is None) or True,
                now=(lambda: now) if now is not None else None,
            )
        window.show()
        window.canvas_view.setFocus()
        QApplication.processEvents()
        windows.append(window)
        return window, launched, editing_dir

    yield _make
    for win in windows:
        win.graph_edit.close()
        win.backup.close()


def test_unstarted_window_never_asks_or_touches_editing_folder(make_window, tmp_path: Path) -> None:
    v1, v2 = b'{"v": 1}', b'{"v": 2}'
    doc = _sample_doc(data=v1)
    saved_path = tmp_path / "doc.folica"
    save_document(doc, saved_path)
    window, _launched, editing_dir = make_window(start=False)
    folder = _make_leftover(editing_dir, _fid("1"), "吸光度.gra", "j1", v1, v2, BASE_TIME)

    asked: list[str] = []
    window.graph_edit.restore.ask_replace = lambda _item, name: (asked.append(name), True)[1]
    assert window.open_file(saved_path, prompt_if_dirty=False) is True
    _flush_events()
    assert asked == []
    assert window.document.projects["j1"].data == v1
    assert window.graph_edit.offer_for_document() == 0
    assert window.graph_edit.offer_restore_dialog() is False
    assert folder.exists()


def test_close_keeps_folder_and_save_after_close_replaces_on_reopen_with_undo(
    make_window,
    tmp_path: Path,
) -> None:
    v1, v2, v3 = b'{"v": 1}', b'{"v": 2, "after_close": true}', b'{"v": 3, "watched": true}'
    doc = _sample_doc(data=v1)
    folica_path = tmp_path / "paper.folica"
    save_document(doc, folica_path)

    # 1) 窓 1 で開いて閉じてもフォルダは残り、鍵は放される
    win1, launched1, editing_dir = make_window(doc)
    assert win1.graph_edit.open_graph("g1") is True
    work_path = launched1[0]
    assert take_edit_lock(editing_dir, work_path.parent.name) is None
    assert win1.close() is True
    assert work_path.is_file()
    rel = take_edit_lock(editing_dir, work_path.parent.name)
    assert rel is not None
    rel()

    # 2) 閉じた後に Graphica が保存
    _atomic_save(work_path, v2)

    # 3) 次に同じ図を開くと差し替えるか聞かれ、差し替えると履歴 1 つ・Ctrl+Z で元と完全一致
    asked: list[tuple[LeftoverEdit, str]] = []
    win2, _launched2, _dir2 = make_window(
        ask_replace=lambda item, name: (asked.append((item, name)), True)[1],
    )
    assert win2.open_file(folica_path, prompt_if_dirty=False) is True
    _wait_until(lambda: win2.document.projects["j1"].data == v2)
    assert len(asked) == 1
    assert asked[0][1] == "吸光度.gra"
    assert win2.toast_label.text() == REPLACED_TOAST
    assert len(win2.history._undo_stack) == 1
    info = read_edit_info(work_path.parent)
    assert info is not None and info.taken_sha256 == data_sha256(v2)

    assert win2.undo() is True
    assert win2.document == doc
    assert not win2.history.can_undo

    # 4) 取り戻したフォルダもそのまま見張り続け、次の保存で差し替える
    _atomic_save(work_path, v3)
    win2.graph_edit.check()
    assert win2.document.projects["j1"].data == v3


def test_open_file_asks_only_newest_matching_and_rereads_before_replace(
    make_window,
    tmp_path: Path,
) -> None:
    v1, v2_old, v2_new, v3 = b'{"v": 1}', b'{"v": "old"}', b'{"v": "new"}', b'{"v": "reread"}'
    doc = _sample_doc(data=v1)
    folica_path = tmp_path / "two.folica"
    save_document(doc, folica_path)
    window, _launched, editing_dir = make_window()

    _make_leftover(editing_dir, _fid("1"), "吸光度.gra", "j1", v1, v2_old, BASE_TIME + 10)
    newer = _make_leftover(editing_dir, _fid("2"), "吸光度.gra", "j1", v1, v2_new, BASE_TIME + 50)

    # 確認している間にファイルが v3 に更新されたら、もう一度読み直した v3 が入る
    asked: list[str] = []

    def _ask_and_update(item: LeftoverEdit, name: str) -> bool:
        asked.append(item.folder_id)
        assert name == "吸光度.gra"
        _atomic_save(item.path, v3)
        return True

    window.graph_edit.restore.ask_replace = _ask_and_update
    assert window.open_file(folica_path, prompt_if_dirty=False) is True
    _wait_until(lambda: len(asked) == 1)
    QApplication.processEvents()

    assert asked == [_fid("2")]
    assert window.document.projects["j1"].data == v3
    assert len(window.history._undo_stack) == 1
    assert window.undo() is True
    assert window.document == doc
    assert read_edit_info(newer) is not None and read_edit_info(newer).taken_sha256 == data_sha256(v3)


def test_open_file_reread_failure_leaves_document_and_taken_sha_unchanged(
    make_window,
    tmp_path: Path,
) -> None:
    v1, v2 = b'{"v": 1}', b'{"v": 2}'
    doc = _sample_doc(data=v1)
    folica_path = tmp_path / "corrupt.folica"
    save_document(doc, folica_path)
    window, _launched, editing_dir = make_window()
    folder = _make_leftover(editing_dir, _fid("1"), "吸光度.gra", "j1", v1, v2, BASE_TIME)

    def _corrupt_and_accept(item: LeftoverEdit, _name: str) -> bool:
        _atomic_save(item.path, b"{broken")
        return True

    window.graph_edit.restore.ask_replace = _corrupt_and_accept
    assert window.open_file(folica_path, prompt_if_dirty=False) is True
    _wait_until(lambda: window.toast_label.text() == READ_ERROR_TOAST)

    assert window.document == doc
    info = read_edit_info(folder)
    assert info is not None and info.taken_sha256 == data_sha256(v1)


def test_does_not_ask_when_taken_sha_differs_or_project_absent_or_new_document(
    make_window,
    tmp_path: Path,
    monkeypatch,
) -> None:
    v1, v2, v_other = b'{"v": 1}', b'{"v": 2}', b'{"v": "other-base"}'
    doc = _sample_doc(data=v_other)
    folica_path = tmp_path / "mismatch.folica"
    save_document(doc, folica_path)
    window, _launched, editing_dir = make_window()
    _make_leftover(editing_dir, _fid("1"), "吸光度.gra", "j1", v1, v2, BASE_TIME)
    _make_leftover(editing_dir, _fid("2"), "別の図.gra", "other_id", v1, v2, BASE_TIME + 10)

    asked: list[str] = []
    window.graph_edit.restore.ask_replace = lambda item, _name: (asked.append(item.folder_id), True)[1]
    assert window.open_file(folica_path, prompt_if_dirty=False) is True
    _flush_events()
    assert asked == []
    assert window.document == doc

    # 一覧からは取り戻せる
    seen_ids: list[str] = []

    def _inspect_and_close(leftovers):
        seen_ids.extend(item.folder_id for item in leftovers)
        return ("close", "")

    assert window.graph_edit.offer_restore_dialog(choose_action=_inspect_and_close) is False
    assert seen_ids == [_fid("2"), _fid("1")]

    # 新規作成では何も聞かず、確認の予約もしない
    scheduled: list[int] = []
    real_schedule = window.graph_edit.restore.schedule_offer_for_document
    monkeypatch.setattr(
        window.graph_edit.restore,
        "schedule_offer_for_document",
        lambda gen: (scheduled.append(gen), real_schedule(gen)),
    )
    assert window.new_document(prompt_if_dirty=False) is True
    _flush_events()
    assert scheduled == []
    assert asked == []


def test_later_leaves_everything_unchanged_and_asks_again(make_window, tmp_path: Path) -> None:
    v1, v2 = b'{"v": 1}', b'{"v": 2}'
    doc = _sample_doc(data=v1)
    folica_path = tmp_path / "later.folica"
    save_document(doc, folica_path)
    window, _launched, editing_dir = make_window()
    folder = _make_leftover(editing_dir, _fid("1"), "吸光度.gra", "j1", v1, v2, BASE_TIME)

    asked: list[str] = []
    window.graph_edit.restore.ask_replace = lambda item, _name: (asked.append(item.folder_id), False)[1]
    assert window.open_file(folica_path, prompt_if_dirty=False) is True
    _wait_until(lambda: len(asked) == 1)

    assert window.document == doc
    assert not window.history.can_undo
    assert folder.name not in window.graph_edit.active_folder_ids
    info = read_edit_info(folder)
    assert info is not None and info.taken_sha256 == data_sha256(v1)
    rel = take_edit_lock(editing_dir, folder.name)
    assert rel is not None
    rel()

    # 次も同じ図を開くと、また聞かれる
    assert window.open_file(folica_path, prompt_if_dirty=False) is True
    _wait_until(lambda: len(asked) == 2)
    assert asked == [_fid("1"), _fid("1")]


def test_start_cleans_only_old_matching_unlocked_owned_folders(make_window, tmp_path: Path) -> None:
    editing_dir = tmp_path / "editing"
    old_ts = BASE_TIME - CLEANUP_AGE_SECONDS - 10.0
    new_ts = BASE_TIME - CLEANUP_AGE_SECONDS + 3600.0
    v1, v2 = b'{"v": 1}', b'{"v": 2}'

    removable = create_edit_file(editing_dir, "j1", "old.gra", v1, folder_id=_fid("1"))
    os.utime(removable.path, (old_ts, old_ts))
    os.utime(removable.folder / INFO_FILE_NAME, (old_ts, old_ts))

    fresh = create_edit_file(editing_dir, "j2", "fresh.gra", v1, folder_id=_fid("2"))
    os.utime(fresh.path, (new_ts, new_ts))
    os.utime(fresh.folder / INFO_FILE_NAME, (new_ts, new_ts))

    unsaved = _make_leftover(editing_dir, _fid("3"), "unsaved.gra", "j3", v1, v2, old_ts)
    os.utime(unsaved / INFO_FILE_NAME, (old_ts, old_ts))

    locked = create_edit_file(editing_dir, "j4", "locked.gra", v1, folder_id=_fid("4"))
    os.utime(locked.path, (old_ts, old_ts))
    os.utime(locked.folder / INFO_FILE_NAME, (old_ts, old_ts))
    release = take_edit_lock(editing_dir, _fid("4"))
    assert release is not None

    non_uuid = editing_dir / "custom-folder"
    non_uuid.mkdir(parents=True)
    (non_uuid / "x.gra").write_bytes(v1)
    (non_uuid / INFO_FILE_NAME).write_text(
        f'{{"project_id": "jx", "file_name": "x.gra", "taken_sha256": "{data_sha256(v1)}"}}',
        encoding="utf-8",
    )
    os.utime(non_uuid / "x.gra", (old_ts, old_ts))
    os.utime(non_uuid / INFO_FILE_NAME, (old_ts, old_ts))

    try:
        make_window(now=BASE_TIME)
    finally:
        release()

    assert not removable.folder.exists()
    for kept in (fresh.folder, unsaved, locked.folder, non_uuid):
        assert kept.exists()


def test_folder_locked_by_another_window_is_not_offered(make_window, tmp_path: Path) -> None:
    v1, v2 = b'{"v": 1}', b'{"v": 2}'
    doc = _sample_doc(data=v1)
    folica_path = tmp_path / "shared.folica"
    save_document(doc, folica_path)

    win1, launched1, _editing_dir = make_window(doc)
    assert win1.graph_edit.open_graph("g1") is True
    win1.graph_edit.pause()
    _atomic_save(launched1[0], v2)

    win2, _launched2, _editing_dir2 = make_window(
        ask_replace=lambda _item, _name: pytest.fail("ほかの窓が使っているフォルダを聞いてはいけない"),
    )
    assert win2.open_file(folica_path, prompt_if_dirty=False) is True
    _flush_events()
    assert win2.graph_edit.offer_restore_dialog() is False
    assert win2.toast_label.text() == NO_LEFTOVERS_TOAST


def test_menu_placement_and_empty_restore_toast(make_window) -> None:
    window, _launched, _dir = make_window(_sample_doc())
    labels = [action.text() for action in window._menu.actions() if not action.isSeparator()]
    backup_idx = labels.index("保存していない図を戻す...")
    assert labels[backup_idx + 1] == "Graphica で直したグラフを取り戻す..."

    restore_action = next(a for a in window._menu.actions() if a.text() == "Graphica で直したグラフを取り戻す...")
    restore_action.trigger()
    QApplication.processEvents()
    assert window.toast_label.text() == NO_LEFTOVERS_TOAST


def test_dialog_place_adds_centered_graph_with_undo_and_updates_taken_sha(make_window) -> None:
    v1, v2 = b'{"v": 1}', b'{"v": 2, "placed": true}'
    doc = _sample_doc(data=v1, width=180.0, height=100.0)
    window, _launched, editing_dir = make_window(doc)
    folder = _make_leftover(editing_dir, _fid("1"), "置いたグラフ.gra", "j1", v1, v2, BASE_TIME)

    doc_before = window.document
    undo_before = len(window.history._undo_stack)
    assert window.graph_edit.offer_restore_dialog(
        choose_action=lambda items: ("place", items[0].folder_id),
    ) is True

    assert window.toast_label.text() == PLACED_TOAST
    assert len(window.history._undo_stack) == undo_before + 1
    assert len(window.current_page.items) == 2
    placed = window.current_page.items[-1]
    assert isinstance(placed, Graph)
    exp_w, exp_h, exp_pt = initial_graph_layout(window.current_page)
    assert (placed.w, placed.h, placed.font_pt) == pytest.approx((exp_w, exp_h, exp_pt))
    assert (placed.x + placed.w / 2.0, placed.y + placed.h / 2.0) == pytest.approx((90.0, 50.0))
    assert window.document.projects[placed.project].data == v2
    # 作業用ファイルの印は、図の中の名前に移らない
    assert (placed.name, window.document.projects[placed.project].file_name) == ("置いたグラフ", "置いたグラフ.gra")

    # Ctrl+Z で Document 全体が完全に元に戻る
    assert window.undo() is True
    assert window.document == doc_before

    # taken_sha256 が更新されたので一覧にはもう出ず、フォルダ自体は残る
    assert folder.exists()
    info = read_edit_info(folder)
    assert info is not None and info.taken_sha256 == data_sha256(v2)
    assert list_leftover_edits(editing_dir) == ()
    assert window.graph_edit.offer_restore_dialog() is False
    assert window.toast_label.text() == NO_LEFTOVERS_TOAST


def test_dialog_place_failure_keeps_taken_sha_unchanged(make_window, monkeypatch) -> None:
    v1, v2 = b'{"v": 1}', b'{"v": 2}'
    doc = _sample_doc(data=v1)
    window, _launched, editing_dir = make_window(doc)
    folder = _make_leftover(editing_dir, _fid("1"), "置けない.gra", "j1", v1, v2, BASE_TIME)
    errors: list[str] = []
    monkeypatch.setattr(window, "_show_error", lambda title, _msg: errors.append(title))

    # 1) finish_editing() が False
    with monkeypatch.context() as mp:
        mp.setattr(window, "finish_editing", lambda: False)
        choices = iter([("place", _fid("1")), ("close", "")])
        assert window.graph_edit.offer_restore_dialog(choose_action=lambda _items: next(choices)) is False
        assert window.toast_label.text() == FIX_INPUT_TOAST
        assert read_edit_info(folder).taken_sha256 == data_sha256(v1)

    # 2) place_gra_data が空を返す(配置に失敗)
    monkeypatch.setattr(window.graph_drop, "place_gra_data", lambda _items, center_mm=None: ())
    choices2 = iter([("place", _fid("1")), ("close", "")])
    assert window.graph_edit.offer_restore_dialog(choose_action=lambda _items: next(choices2)) is False
    assert read_edit_info(folder).taken_sha256 == data_sha256(v1)

    # 3) 選ぶ直後にファイルが壊れて読めなくなる
    def _corrupt_and_place(items):
        _atomic_save(items[0].path, b"{broken")
        return ("place", items[0].folder_id)

    assert window.graph_edit.offer_restore_dialog(choose_action=_corrupt_and_place) is False
    assert errors == ["グラフを置けませんでした"]
    assert read_edit_info(folder).taken_sha256 == data_sha256(v1)


def test_dialog_save_copy_updates_taken_sha_and_failure_keeps_it(
    make_window,
    tmp_path: Path,
    monkeypatch,
) -> None:
    v1, v2 = b'{"v": 1}', b'{"v": 2, "exported": true}'
    window, _launched, editing_dir = make_window(_sample_doc(data=v1))
    folder = _make_leftover(editing_dir, _fid("1"), "保存対象.gra", "j1", v1, v2, BASE_TIME)
    errors: list[str] = []
    monkeypatch.setattr(window, "_show_error", lambda title, _msg: errors.append(title))
    dest = tmp_path / "out" / "saved.gra"

    # 1) 保存先キャンセル → taken_sha256 は変わらない
    c1 = iter([("save", _fid("1")), ("close", "")])
    assert window.graph_edit.offer_restore_dialog(
        choose_action=lambda _items: next(c1),
        choose_save_path=lambda _item: None,
    ) is False
    assert read_edit_info(folder).taken_sha256 == data_sha256(v1)

    # 2) 書き込み失敗 → taken_sha256 は変わらない
    real_write = graph_edit_restore.write_gra_atomic

    def _fail_write(_target: Path, _data: bytes) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(graph_edit_restore, "write_gra_atomic", _fail_write)
    c2 = iter([("save", _fid("1")), ("close", "")])
    assert window.graph_edit.offer_restore_dialog(
        choose_action=lambda _items: next(c2),
        choose_save_path=lambda _item: dest,
    ) is False
    assert errors == ["保存できませんでした"]
    assert read_edit_info(folder).taken_sha256 == data_sha256(v1)

    # 3) 成功 → 書かれて taken_sha256 更新、一覧から外れ、フォルダ自体は残る
    monkeypatch.setattr(graph_edit_restore, "write_gra_atomic", real_write)
    assert window.graph_edit.offer_restore_dialog(
        choose_action=lambda items: ("save", items[0].folder_id),
        choose_save_path=lambda _item: dest,
    ) is True
    assert dest.read_bytes() == v2
    assert window.toast_label.text() == SAVED_COPY_TOAST
    assert folder.exists()
    assert read_edit_info(folder).taken_sha256 == data_sha256(v2)
    assert list_leftover_edits(editing_dir) == ()


def test_dialog_delete_removes_only_selected_folder(make_window) -> None:
    v1, v2, v3 = b'{"v": 1}', b'{"v": 2}', b'{"v": 3}'
    window, _launched, editing_dir = make_window(_sample_doc(data=v1))
    f_old = _make_leftover(editing_dir, _fid("1"), "残す.gra", "j1", v1, v2, BASE_TIME + 10)
    f_new = _make_leftover(editing_dir, _fid("2"), "消す.gra", "j2", v1, v3, BASE_TIME + 50)

    seen_lists: list[list[str]] = []
    answers = iter([("delete", _fid("2")), ("close", "")])

    def _choose(items):
        seen_lists.append([item.folder_id for item in items])
        return next(answers)

    assert window.graph_edit.offer_restore_dialog(choose_action=_choose) is True
    assert seen_lists == [[_fid("2"), _fid("1")], [_fid("1")]]
    assert not f_new.exists()
    assert f_old.exists()
    assert window.toast_label.text() == DELETED_TOAST


def test_offer_for_document_when_finish_editing_fails_keeps_state(make_window, monkeypatch) -> None:
    v1, v2 = b'{"v": 1}', b'{"v": 2}'
    doc = _sample_doc(data=v1)
    window, _launched, editing_dir = make_window(doc)
    folder = _make_leftover(editing_dir, _fid("1"), "吸光度.gra", "j1", v1, v2, BASE_TIME)
    monkeypatch.setattr(window, "finish_editing", lambda: False)

    assert window.graph_edit.offer_for_document(ask_replace=lambda _item, _name: True) == 0
    assert window.document == doc
    assert folder.name not in window.graph_edit.active_folder_ids
    assert read_edit_info(folder).taken_sha256 == data_sha256(v1)
    rel = take_edit_lock(editing_dir, folder.name)
    assert rel is not None
    rel()


def test_restore_dialog_widget_confirm_delete_ask_replace_and_save_path(
    qapp,
    tmp_path: Path,
    monkeypatch,
) -> None:
    base = tmp_path / "editing"
    _make_leftover(base, _fid("1"), "古い.gra", "j1", b'{"v": 1}', b'{"v": 2}', BASE_TIME + 10)
    _make_leftover(base, _fid("2"), "新しい.gra", "j2", b'{"v": 1}', b'{"v": 3}', BASE_TIME + 100)
    leftovers = list_leftover_edits(base)

    dialog = GraphEditRestoreDialog(leftovers)
    assert all("[Folica]" not in dialog.list.item(row).text() for row in range(2))  # 作業用の印は見せない
    assert "新しい.gra" in dialog.list.item(0).text()
    assert "古い.gra" in dialog.list.item(1).text()
    assert dialog.selected_id == _fid("2")
    assert dialog.place_button.text() == "今の図に置く"
    assert dialog.save_button.text() == "別の場所に保存..."
    assert dialog.delete_button.text() == "消す"
    assert dialog.close_button.text() == "閉じる"

    # 消す確認で「やめる」なら消さない
    monkeypatch.setattr(dialog, "confirm_delete", lambda: False)
    dialog.delete_button.click()
    assert dialog.choice == "close"

    # 「消す」を選べば delete になる
    monkeypatch.setattr(dialog, "confirm_delete", lambda: True)
    dialog.delete_button.click()
    assert dialog.choice == "delete" and dialog.selected_id == _fid("2")

    # 保存・置くボタン
    d_save = GraphEditRestoreDialog(leftovers)
    d_save.save_button.click()
    assert d_save.choice == "save"

    d_place = GraphEditRestoreDialog(leftovers)
    d_place.place_button.click()
    assert d_place.choice == "place"

    # confirm_delete / ask_replace_leftover の文面とボタン(QMessageBox を置き換え)
    _FakeMessageBox.instances.clear()
    monkeypatch.setattr(graph_edit_dialog, "QMessageBox", _FakeMessageBox)

    _FakeMessageBox.click_label = "やめる"
    assert GraphEditRestoreDialog(leftovers).confirm_delete() is False
    box_del = _FakeMessageBox.instances[-1]
    assert "消すと戻せません" in box_del.text
    assert box_del.button_labels() == ["消す", "やめる"]
    assert box_del.label_of(box_del.default_button) == "やめる"

    _FakeMessageBox.click_label = "消す"
    assert GraphEditRestoreDialog(leftovers).confirm_delete() is True

    _FakeMessageBox.click_label = "あとで"
    assert ask_replace_leftover(None, "吸光度.gra") is False
    box_rep = _FakeMessageBox.instances[-1]
    assert box_rep.text == "Graphica で直した「吸光度.gra」が、この図に入っていません。差し替えますか?"
    assert box_rep.button_labels() == ["差し替える", "あとで"]

    _FakeMessageBox.click_label = "差し替える"
    assert ask_replace_leftover(None, "吸光度.gra") is True

    # choose_gra_save_path: 拡張子補完と上書き確認
    existing = tmp_path / "dup.gra"
    existing.write_bytes(b"{}")

    monkeypatch.setattr(graph_edit_dialog.QFileDialog, "getSaveFileName", lambda *_a: ("", ""))
    assert choose_gra_save_path(None, "a.gra") is None

    direct = tmp_path / "direct.gra"
    monkeypatch.setattr(graph_edit_dialog.QFileDialog, "getSaveFileName", lambda *_a: (str(direct), ""))
    assert choose_gra_save_path(None, "a.gra") == direct

    no_ext = tmp_path / "added"
    monkeypatch.setattr(graph_edit_dialog.QFileDialog, "getSaveFileName", lambda *_a: (str(no_ext), ""))
    assert choose_gra_save_path(None, "a.gra") == tmp_path / "added.gra"

    monkeypatch.setattr(graph_edit_dialog.QFileDialog, "getSaveFileName", lambda *_a: (str(tmp_path / "dup"), ""))
    monkeypatch.setattr(graph_edit_dialog, "ask_overwrite", lambda _p, _t: False)
    assert choose_gra_save_path(None, "a.gra") is None

    monkeypatch.setattr(graph_edit_dialog, "ask_overwrite", lambda _p, _t: True)
    assert choose_gra_save_path(None, "a.gra") == existing
    QApplication.processEvents()


def test_dialog_delete_keeps_newly_saved_file_toasts_and_reloads_list(make_window) -> None:
    v1, v2, v3 = b'{"v": 1}', b'{"v": 2}', b'{"v": 3, "saved_during_confirm": true}'
    window, _launched, editing_dir = make_window(_sample_doc(data=v1))
    folder = _make_leftover(editing_dir, _fid("1"), "編集中.gra", "j1", v1, v2, BASE_TIME + 10)
    seen_shas: list[str] = []

    def _choose(items: tuple[LeftoverEdit, ...]):
        seen_shas.append(items[0].current_sha256)
        if len(seen_shas) == 1:
            # 一覧や確認が出ている間に Graphica が新しい内容を保存する
            _atomic_save(items[0].path, v3)
            return ("delete", items[0].folder_id)
        assert window.toast_label.text() == CHANGED_NOT_DELETED_TOAST
        assert folder.exists() and (folder / "[Folica] 編集中.gra").read_bytes() == v3
        return ("delete", items[0].folder_id)

    assert window.graph_edit.offer_restore_dialog(choose_action=_choose) is True
    assert seen_shas == [data_sha256(v2), data_sha256(v3)]
    assert not folder.exists()
    assert window.toast_label.text() == DELETED_TOAST


def test_switched_doc_and_deleted_graph_folders_restorable_and_watch_existing_inherits_lock(
    make_window,
    tmp_path: Path,
) -> None:
    v1 = b'{"v": 1}'
    v2 = b'{"v": 2, "step": "two"}'
    v3 = b'{"v": 3, "step": "three-next"}'
    v4 = b'{"v": 4, "step": "four-delete-case"}'
    doc_a = _sample_doc(data=v1)
    doc_b = Document(pages=(Page(id="pb", name="別図", width=180.0, height=100.0),))
    path_a = tmp_path / "doc_a.folica"
    path_b = tmp_path / "doc_b.folica"
    save_document(doc_a, path_a)
    save_document(doc_b, path_b)

    # 1) 別の図に替えた後は使用中から外れ、一覧にも出せて、元の図を開き直すと取り戻せて鍵も引き継ぐ
    asked: list[str] = []
    win, launched, editing_dir = make_window(
        ask_replace=lambda item, _name: (asked.append(item.folder_id), True)[1],
    )
    assert win.open_file(path_a, prompt_if_dirty=False) is True
    assert win.graph_edit.open_graph("g1") is True
    work_path = launched[0]
    fid = work_path.parent.name
    assert fid in win.graph_edit.active_folder_ids

    assert win.open_file(path_b, prompt_if_dirty=False) is True
    assert fid not in win.graph_edit.active_folder_ids
    assert fid in win.graph_edit.owned_folder_ids
    _atomic_save(work_path, v2)

    listed_on_b: list[str] = []
    assert win.graph_edit.offer_restore_dialog(
        choose_action=lambda items: (listed_on_b.extend(i.folder_id for i in items), ("close", ""))[1],
    ) is False
    assert listed_on_b == [fid]
    assert take_edit_lock(editing_dir, fid) is None

    assert win.open_file(path_a, prompt_if_dirty=False) is True
    _wait_until(lambda: win.document.projects["j1"].data == v2)
    assert asked == [fid]
    assert len(win.history._undo_stack) == 1
    assert win.undo() is True and win.document == doc_a
    assert win.redo() is True and win.document.projects["j1"].data == v2

    # 二重に見張っていないこと
    assert sum(1 for s in win.graph_edit._sessions if s.folder.name == fid) == 1
    norm_dirs = [os.path.normcase(os.path.normpath(d)) for d in win.graph_edit._watcher.directories()]
    assert norm_dirs.count(os.path.normcase(os.path.normpath(str(work_path.parent)))) == 1
    assert fid in win.graph_edit.active_folder_ids

    _atomic_save(work_path, v3)
    win.graph_edit.check()
    assert win.document.projects["j1"].data == v3

    # 閉じると引き継いだ鍵が確実に放される
    win.graph_edit.close()
    rel = take_edit_lock(editing_dir, fid)
    assert rel is not None
    rel()

    # 2) グラフを消した後は一覧から取り戻せ、Ctrl+Z で戻したら前と同じように差し替わる
    win2, launched2, editing_dir2 = make_window(doc_a)
    assert win2.graph_edit.open_graph("g1") is True
    work_path2 = launched2[0]
    fid2 = work_path2.parent.name
    assert fid2 in win2.graph_edit.active_folder_ids

    win2.apply_document(delete_items(win2.document, "p1", ("g1",)))
    assert fid2 not in win2.graph_edit.active_folder_ids
    _atomic_save(work_path2, v2)
    win2.graph_edit.check()

    listed_after_del: list[str] = []
    assert win2.graph_edit.offer_restore_dialog(
        choose_action=lambda items: (listed_after_del.extend(i.folder_id for i in items), ("close", ""))[1],
    ) is False
    assert listed_after_del == [fid2]

    assert win2.undo() is True
    assert fid2 in win2.graph_edit.active_folder_ids
    _atomic_save(work_path2, v3)
    win2.graph_edit.check()
    assert win2.document.projects["j1"].data == v3

    # 3) グラフを消した後に一覧から削除すると、古い見張りと鍵も外れる
    win2.apply_document(delete_items(win2.document, "p1", ("g1",)))
    _atomic_save(work_path2, v4)
    assert win2.graph_edit.offer_restore_dialog(choose_action=lambda items: ("delete", items[0].folder_id)) is True
    assert not work_path2.parent.exists()
    assert fid2 not in win2.graph_edit.owned_folder_ids
    rel2 = take_edit_lock(editing_dir2, fid2)
    assert rel2 is not None
    rel2()


def test_scheduled_offer_waits_for_modal_and_pause_and_stops_on_change_or_close(
    make_window,
    tmp_path: Path,
    monkeypatch,
) -> None:
    v1, v2 = b'{"v": 1}', b'{"v": 2}'
    doc = _sample_doc(data=v1)
    folica_path = tmp_path / "startup.folica"
    save_document(doc, folica_path)

    # 1) activeModalWidget がある間は聞かず、閉じた後に聞く
    asked: list[str] = []
    win, _launched, editing_dir = make_window(
        ask_replace=lambda item, _name: (asked.append(item.folder_id), True)[1],
    )
    win.graph_edit.restore._offer_retry_ms = 15
    _make_leftover(editing_dir, _fid("1"), "吸光度.gra", "j1", v1, v2, BASE_TIME)

    modal_box: dict[str, object | None] = {"widget": object()}

    class _ModalApp:
        @staticmethod
        def activeModalWidget():
            return modal_box["widget"]

    monkeypatch.setattr(graph_edit_restore, "QApplication", _ModalApp)
    assert win.open_file(folica_path, prompt_if_dirty=False) is True
    _flush_events()
    assert asked == []
    assert win.graph_edit.restore._offer_timer.isActive()

    modal_box["widget"] = None
    _wait_until(lambda: win.document.projects["j1"].data == v2)
    assert asked == [_fid("1")]

    # 2) pause 中に図が替わったら、古い確認は続けない
    asked2: list[str] = []
    win2, _l2, _dir2 = make_window(
        ask_replace=lambda item, _name: (asked2.append(item.folder_id), True)[1],
    )
    win2.graph_edit.restore._offer_retry_ms = 15
    _make_leftover(editing_dir, _fid("2"), "吸光度.gra", "j1", v1, v2, BASE_TIME + 10)
    win2.graph_edit.pause()
    assert win2.open_file(folica_path, prompt_if_dirty=False) is True
    _flush_events()
    assert asked2 == [] and win2.graph_edit.restore._offer_timer.isActive()
    assert win2.new_document(prompt_if_dirty=False) is True
    assert not win2.graph_edit.restore._offer_timer.isActive()
    win2.graph_edit.resume()
    _flush_events()
    assert asked2 == []

    # 3) pause 中に閉じたら、確認は続けない
    asked3: list[str] = []
    win3, _l3, _dir3 = make_window(
        ask_replace=lambda item, _name: (asked3.append(item.folder_id), True)[1],
    )
    win3.graph_edit.restore._offer_retry_ms = 15
    win3.graph_edit.pause()
    assert win3.open_file(folica_path, prompt_if_dirty=False) is True
    _flush_events()
    assert asked3 == [] and win3.graph_edit.restore._offer_timer.isActive()
    win3.graph_edit.close()
    assert not win3.graph_edit.restore._offer_timer.isActive()
    win3.graph_edit.resume()
    _flush_events()
    assert asked3 == []

    # 4) __main__ は backup.offer の予約を open_file より先に行う
    events: list[str] = []

    class _Signal:
        def connect(self, _cb) -> None:
            pass

    class _FakeRenderer:
        def __init__(self, _find) -> None:
            self.unavailable = _Signal()

    class _FakeBackup:
        def start(self, _folder: Path) -> None:
            events.append("backup_start")

        def offer(self) -> None:
            events.append("backup_offer_run")

    class _FakeGraphEdit:
        def start(self, _folder: Path) -> None:
            events.append("graph_edit_start")

    class _FakeGraphController:
        versions_mixed = _Signal()

    class _FakeParts:
        def start(self, folder: Path) -> None:
            assert folder == tmp_path / "parts"
            events.append("parts")

    class _FakeReceive:
        def start(self) -> None:
            assert events[-1] == "show"  # 窓が出てから受け取る

    class _FakeUpdates:
        def start(self) -> None:
            events.append("updates")

        def run_installer(self) -> None:
            assert events[-1] == "exec"  # 窓を閉じ終わってから入れ替える
            events.append("installer")

    class _FakeWindow:
        def __init__(self, renderer=None) -> None:
            self.updates = _FakeUpdates()
            self.backup = _FakeBackup()
            self.graph_edit = _FakeGraphEdit()
            self.graph_controller = _FakeGraphController()
            self.parts = _FakeParts()
            self.receive = _FakeReceive()

        def show_toast(self, _msg: str) -> None:
            pass

        def open_file(self, path, *, prompt_if_dirty: bool = True) -> bool:
            assert Path(path) == folica_path and prompt_if_dirty is False
            events.append("open_file")
            return True

        def show(self) -> None:
            events.append("show")

    created_window: list[_FakeWindow] = []

    def _make_fake_window(renderer=None) -> _FakeWindow:
        w = _FakeWindow(renderer=renderer)
        created_window.append(w)
        return w

    class _FakeApp:
        def __init__(self, _args) -> None:
            pass

        def setWindowIcon(self, _icon) -> None:
            pass

        def setApplicationName(self, _name: str) -> None:
            pass

        def exec(self) -> int:
            events.append("exec")
            return 0

    class _FakeTimer:
        @staticmethod
        def singleShot(ms: int, cb) -> None:
            assert ms == 0 and cb == created_window[0].backup.offer
            events.append("schedule_backup_offer")

    class _FakeGuiApp:
        @staticmethod
        def setHighDpiScaleFactorRoundingPolicy(_policy) -> None:
            pass

    monkeypatch.setattr(folica_main, "QGuiApplication", _FakeGuiApp)
    monkeypatch.setattr(folica_main, "QApplication", _FakeApp)
    monkeypatch.setattr(folica_main, "apply_theme", lambda _app, _theme: None)
    monkeypatch.setattr(folica_main, "GraphicaRenderer", _FakeRenderer)
    monkeypatch.setattr(folica_main, "MainWindow", _make_fake_window)
    monkeypatch.setattr(folica_main, "QTimer", _FakeTimer)
    monkeypatch.setattr(folica_main, "default_backup_folder", lambda: tmp_path / "backup")
    monkeypatch.setattr(folica_main, "default_editing_folder", lambda: tmp_path / "editing")
    monkeypatch.setattr(folica_main, "default_parts_folder", lambda: tmp_path / "parts")

    assert folica_main.main(["folica", str(folica_path)]) == 0
    assert events.index("schedule_backup_offer") < events.index("open_file")
    assert events[-3:] == ["updates", "exec", "installer"]


def test_dialog_place_uses_verified_bytes_and_place_paths_delegates(
    make_window,
    tmp_path: Path,
    monkeypatch,
) -> None:
    v1, v2, mutated = b'{"v": 1}', b'{"v": 2, "verified": true}', b'{"v": "mutated-after-read"}'
    window, _launched, editing_dir = make_window(_sample_doc(data=v1))
    folder = _make_leftover(editing_dir, _fid("1"), "置いたグラフ.gra", "j1", v1, v2, BASE_TIME)
    doc_before = window.document

    # 1) read_stable_gra で確かめた直後にファイルが変わっても、読み直さず確かめた中身を使う
    real_read_stable = graph_edit_restore.read_stable_gra

    def _read_then_mutate(path: Path):
        res = real_read_stable(path)
        if path == folder / "置いたグラフ.gra" and res.status == "ok":
            _atomic_save(path, mutated)
        return res

    with monkeypatch.context() as mp:
        mp.setattr(graph_edit_restore, "read_stable_gra", _read_then_mutate)
        mp.setattr(graph_drop, "read_gra_file", lambda _p: pytest.fail("取り戻しで再読み込みしてはいけない"))
        assert window.graph_edit.offer_restore_dialog(
            choose_action=lambda items: ("place", items[0].folder_id),
        ) is True

    placed = window.current_page.items[-1]
    assert isinstance(placed, Graph)
    assert window.document.projects[placed.project].data == v2
    assert read_edit_info(folder).taken_sha256 == data_sha256(v2)
    assert window.undo() is True and window.document == doc_before

    # 2) place_paths も place_gra_data を通して配置する(履歴 1 つ、元に戻すと完全一致)
    gra_path = tmp_path / "drop.gra"
    gra_path.write_bytes(v2)
    calls: list[list[tuple[str | Path, bytes]]] = []
    real_place_data = window.graph_drop.place_gra_data

    def _spy_place_data(items, *, center_mm=None):
        calls.append(list(items))
        return real_place_data(items, center_mm=center_mm)

    monkeypatch.setattr(window.graph_drop, "place_gra_data", _spy_place_data)
    doc_before_drop = window.document
    undo_before = len(window.history._undo_stack)
    placed_ids = window.graph_drop.place_paths([gra_path], center_mm=(50.0, 50.0))
    assert len(placed_ids) == 1
    assert calls == [[(gra_path, v2)]]
    assert len(window.history._undo_stack) == undo_before + 1
    assert window.undo() is True and window.document == doc_before_drop


def test_open_dialog_releases_non_leftover_locks_immediately(make_window, tmp_path: Path) -> None:
    v1, v2, v3 = b'{"v": 1}', b'{"v": 2}', b'{"v": 3}'
    window, _launched, editing_dir = make_window(_sample_doc(data=v1))
    create_edit_file(editing_dir, "j_clean", "clean.gra", v1, folder_id=_fid("1"))
    _make_leftover(editing_dir, _fid("2"), "corrupt.gra", "j_bad", v1, b"{broken", BASE_TIME)
    _make_leftover(editing_dir, _fid("3"), "keep.gra", "j3", v1, v2, BASE_TIME + 10)
    _make_leftover(editing_dir, _fid("4"), "save_me.gra", "j4", v1, v3, BASE_TIME + 50)
    dest = tmp_path / "saved.gra"

    step = 0

    def _choose(items: tuple[LeftoverEdit, ...]):
        nonlocal step
        step += 1
        if step == 1:
            assert [item.folder_id for item in items] == [_fid("4"), _fid("3")]
            # 一覧に出ないフォルダの鍵は、一覧を開いた時点ですでに放されている
            for released_id in (_fid("1"), _fid("2")):
                rel = take_edit_lock(editing_dir, released_id)
                assert rel is not None, f"{released_id} の鍵が放されていない"
                rel()
            # 一覧に出ているフォルダの鍵は保持している
            assert take_edit_lock(editing_dir, _fid("3")) is None
            assert take_edit_lock(editing_dir, _fid("4")) is None
            return ("save", _fid("4"))
        assert [item.folder_id for item in items] == [_fid("3")]
        # 保存済みになり一覧から外れたフォルダの鍵もすぐ放される
        rel4 = take_edit_lock(editing_dir, _fid("4"))
        assert rel4 is not None
        rel4()
        assert take_edit_lock(editing_dir, _fid("3")) is None
        return ("close", "")

    assert window.graph_edit.offer_restore_dialog(
        choose_action=_choose,
        choose_save_path=lambda _item: dest,
    ) is True
    assert dest.read_bytes() == v3
    rel3 = take_edit_lock(editing_dir, _fid("3"))
    assert rel3 is not None
    rel3()


def test_open_dialog_calls_finish_editing_and_aborts_on_invalid_input(make_window) -> None:
    v1, v2 = b'{"v": 1}', b'{"v": 2}'
    window, _launched, editing_dir = make_window(_sample_doc(data=v1))
    _make_leftover(editing_dir, _fid("1"), "対象.gra", "j1", v1, v2, BASE_TIME)

    # 使えない数があるときは FIX_INPUT_TOAST を出して一覧を開かない
    window.canvas_view.clear_selection()
    window.inspector.all_graphs_input.setFocus()
    window.inspector.all_graphs_input.selectAll()
    QTest.keyClicks(window.inspector.all_graphs_input, "0")

    assert window.graph_edit.offer_restore_dialog(
        choose_action=lambda _items: pytest.fail("一覧を開いてはいけない"),
    ) is False
    assert window.toast_label.text() == FIX_INPUT_TOAST
    rel = take_edit_lock(editing_dir, _fid("1"))
    assert rel is not None
    rel()

    # 有効な数に直して開くと、先に確定してから一覧を開く
    window.inspector.all_graphs_input.setFocus()
    window.inspector.all_graphs_input.selectAll()
    QTest.keyClicks(window.inspector.all_graphs_input, "16.5")
    opened_pt: list[float | None] = []

    def _check_committed(_items):
        opened_pt.append(window.current_page.items[0].font_pt)
        return ("close", "")

    assert window.graph_edit.offer_restore_dialog(choose_action=_check_committed) is False
    assert opened_pt == [pytest.approx(16.5)]
