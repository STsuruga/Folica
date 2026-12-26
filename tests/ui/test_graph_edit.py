"""C3: ダブルクリック・ボタンから Graphica で開き、保存で差し替える一連の動きを検証する。"""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QBuffer, QEvent, QIODevice, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

from folica.model import graph_edit as graph_edit_model
from folica.model.document import Box, Curve, Document, Graph, Page, Project, RichText, Run, Text
from folica.model.edit import delete_items
from folica.model.graph_edit import data_sha256, read_edit_info
from folica.model.storage import load_document, save_document
from folica.render.base import GraphRenderer, RenderRequest, RenderResult
from folica.ui import file_ops, graph_edit_controller
from folica.ui.graph_edit_controller import (
    MISSING_GRAPH_TOAST,
    OPEN_FAILED_TOAST,
    READ_FAILED_TOAST,
    REPLACED_TOAST,
    WORK_FILE_FAILED_TOAST,
    launch_graphica,
)
from folica.ui.graph_edit_restore import take_edit_lock
from folica.ui.main_window import MainWindow


def _png_bytes(color_hex: str = "#2266AA") -> bytes:
    img = QImage(8, 8, QImage.Format.Format_ARGB32)
    img.fill(QColor(color_hex))
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    assert img.save(buf, "PNG")
    buf.close()
    return bytes(buf.data())


class _StubRenderer(GraphRenderer):
    def __init__(self) -> None:
        super().__init__()
        self.requests: list[RenderRequest] = []

    def request(self, request: RenderRequest) -> None:
        self.requests.append(request)

    def deliver(self, request: RenderRequest, color: str = "#2266AA") -> None:
        self.rendered.emit(RenderResult(request=request, image=_png_bytes(color), pdf=None, frames=((10.0, 2.0, 60.0, 40.0),)))


def _vp_point(window: MainWindow, x_mm: float, y_mm: float) -> QPoint:
    return window.canvas_view.viewportTransform().map(QPointF(x_mm, y_mm)).toPoint()


def _send_mouse(
    window: MainWindow,
    event_type: QEvent.Type,
    pos_px: QPoint,
    *,
    button: Qt.MouseButton = Qt.MouseButton.LeftButton,
    buttons: Qt.MouseButton = Qt.MouseButton.LeftButton,
    modifiers: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier,
) -> None:
    vp = window.canvas_view.viewport()
    local_pos = QPointF(pos_px)
    global_pos = QPointF(vp.mapToGlobal(pos_px))
    event = QMouseEvent(event_type, local_pos, local_pos, global_pos, button, buttons, modifiers)
    QApplication.sendEvent(vp, event)
    QApplication.processEvents()


def _double_click_mm(window: MainWindow, x_mm: float, y_mm: float) -> None:
    pos = _vp_point(window, x_mm, y_mm)
    _send_mouse(window, QEvent.Type.MouseButtonPress, pos)
    _send_mouse(window, QEvent.Type.MouseButtonRelease, pos, buttons=Qt.MouseButton.NoButton)
    _send_mouse(window, QEvent.Type.MouseButtonDblClick, pos)
    _send_mouse(window, QEvent.Type.MouseButtonRelease, pos, buttons=Qt.MouseButton.NoButton)


def _atomic_save(target: Path, data: bytes) -> None:
    tmp = target.parent / f".save-{time.monotonic_ns()}.tmp"
    tmp.write_bytes(data)
    os.replace(tmp, target)


def _wait_until(predicate, *, timeout_s: float = 3.0) -> None:
    deadline = time.monotonic() + timeout_s
    while not predicate():
        assert time.monotonic() < deadline, "条件を満たす前に時間切れになりました"
        QApplication.processEvents()


@pytest.fixture
def make_window(qapp, tmp_path: Path):
    windows: list[MainWindow] = []
    editing_dir = tmp_path / "editing"

    def _make(
        items: tuple = (),
        *,
        projects: dict[str, Project] | None = None,
        extra_pages: tuple[Page, ...] = (),
        start: bool = True,
        launch_ok: bool = True,
    ) -> tuple[MainWindow, _StubRenderer, list[Path], Path]:
        renderer = _StubRenderer()
        launched: list[Path] = []
        page = Page(id="p1", name="論文用", width=180.0, height=100.0, kind="paper", items=items)
        window = MainWindow(theme="light", renderer=renderer)
        window.resize(1280, 720)
        window._replace_document(Document(pages=(page, *extra_pages), projects=projects or {}), None)
        if start:
            window.graph_edit.start(editing_dir, launcher=lambda p: (launched.append(p) is None) and launch_ok)
        window.show()
        window.canvas_view.setFocus()
        QApplication.processEvents()
        windows.append(window)
        return window, renderer, launched, editing_dir

    yield _make
    for win in windows:
        win.graph_edit.close()
        win.backup.close()


def _sample_project(pid: str = "j1", name: str = "吸光度.gra", data: bytes = b'{"version": 1}') -> Project:
    return Project(id=pid, file_name=name, data=data)


def test_does_nothing_until_started(make_window) -> None:
    proj = _sample_project()
    g1 = Graph(id="g1", name="グラフ1", x=10.0, y=10.0, w=60.0, h=40.0, project="j1")
    window, _r, _launched, editing_dir = make_window((g1,), projects={"j1": proj}, start=False)

    assert window.graph_edit.open_graph("g1") is False
    window.graph_edit.check()
    window.graph_edit.flush_pending()
    assert window.graph_edit.offer_for_document() == 0
    assert window.graph_edit.offer_restore_dialog() is False
    assert not editing_dir.exists()


def test_double_click_select_direct_button_locked_and_other_items(make_window) -> None:
    proj = _sample_project()
    g1 = Graph(id="g1", name="グラフ1", x=10.0, y=10.0, w=50.0, h=35.0, project="j1", font_pt=8.0, font="Arial")
    g_lock = Graph(id="gl", name="固定G", x=10.0, y=55.0, w=50.0, h=35.0, project="j1", font_pt=9.0, locked=True)
    t1 = Text(id="t1", name="文字", x=80.0, y=15.0, text=RichText(((Run("hello"),),), "Arial", 10.0, "#111111"))
    b1 = Box(id="b1", name="箱", kind="rect", x=80.0, y=40.0, w=30.0, h=18.0)
    c1 = Curve(id="c1", name="曲線", points=((115.0, 20.0), (145.0, 50.0), (175.0, 20.0)), closed=False)
    window, _r, launched, editing_dir = make_window((g1, g_lock, t1, b1, c1), projects={"j1": proj})
    view = window.canvas_view

    # 選択の道具でグラフをダブルクリック → 正しいファイルで 1 回起動
    _double_click_mm(window, 30.0, 25.0)
    assert len(launched) == 1
    first_path = launched[0]
    assert first_path.parent.parent == editing_dir
    assert first_path.name == "[Folica] 吸光度.gra"  # Graphica のタブで、元のファイルと見分ける
    assert window.document.projects["j1"].file_name == "吸光度.gra" and g1.name == window.current_page.items[0].name
    assert first_path.read_bytes() == proj.data

    # ダイレクト選択でダブルクリック → 中身が同じなので同じファイルをもう一度開く
    window.set_active_tool("direct")
    _double_click_mm(window, 30.0, 25.0)
    assert len(launched) == 2 and launched[1] == first_path

    # 設定欄の「Graphica で直す」ボタンからも 1 回起動
    window.set_active_tool("select")
    view.set_selected_ids(("g1",))
    open_btn = window.inspector.findChild(QPushButton, "openGraphicaButton")
    assert open_btn is not None and open_btn.isVisible()
    QTest.mouseClick(open_btn, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert len(launched) == 3 and launched[2] == first_path

    # 鍵の掛かったグラフも開けて差し替えられる(位置・大きさ・文字の大きさ・鍵は不変)
    _double_click_mm(window, 30.0, 70.0)
    assert len(launched) == 4 and launched[3] == first_path
    updated_data = b'{"version": 2, "title": "updated"}'
    _atomic_save(first_path, updated_data)
    window.graph_edit.check()
    gl_after = next(i for i in window.current_page.items if i.id == "gl")
    assert isinstance(gl_after, Graph)
    assert (gl_after.x, gl_after.y, gl_after.w, gl_after.h, gl_after.font_pt, gl_after.locked) == (10.0, 55.0, 50.0, 35.0, 9.0, True)
    assert window.document.projects["j1"].data == updated_data

    # グラフ以外のダブルクリックは今までどおり(文字・箱・曲線)
    before_calls = len(launched)
    _double_click_mm(window, 83.0, 17.0)
    assert view.is_editing_text and len(launched) == before_calls
    window.finish_editing()

    _double_click_mm(window, 95.0, 49.0)
    assert view.is_editing_text and len(launched) == before_calls
    window.finish_editing()

    window.set_active_tool("direct")
    view.set_selected_ids(("c1",))
    _double_click_mm(window, 128.125, 36.875)
    c_after = next(i for i in window.current_page.items if i.id == "c1")
    assert isinstance(c_after, Curve) and len(c_after.points) == 4
    assert len(launched) == before_calls


def test_open_calls_finish_editing_and_reports_launch_failure(make_window) -> None:
    proj = _sample_project()
    g1 = Graph(id="g1", name="グラフ1", x=10.0, y=10.0, w=60.0, h=40.0, project="j1")
    window, _r, launched, _dir = make_window((g1,), projects={"j1": proj})

    # 無効な数が欄にあると finish_editing() が False → 開かない
    window.inspector.all_graphs_input.setFocus()
    window.inspector.all_graphs_input.selectAll()
    QTest.keyClicks(window.inspector.all_graphs_input, "0")
    assert window.graph_edit.open_graph("g1") is False
    assert launched == []

    # 有効な数に直して開くと、先に確定してから開く
    window.inspector.all_graphs_input.setFocus()
    window.inspector.all_graphs_input.selectAll()
    QTest.keyClicks(window.inspector.all_graphs_input, "17")
    assert window.graph_edit.open_graph("g1") is True
    assert window.current_page.items[0].font_pt == pytest.approx(17.0)
    assert len(launched) == 1

    # 起動に失敗したら決められた文を出し、作業用ファイルは残す
    window_fail, _r2, launched_fail, _dir2 = make_window((g1,), projects={"j1": proj}, launch_ok=False)
    assert window_fail.graph_edit.open_graph("g1") is False
    assert len(launched_fail) == 1 and launched_fail[0].is_file()
    assert window_fail.toast_label.text() == OPEN_FAILED_TOAST


def test_atomic_replace_via_watcher_updates_render_and_avoids_info_spin(make_window, monkeypatch) -> None:
    proj = _sample_project(data=b'{"v": 1}')
    g1 = Graph(id="g1", name="グラフ1", x=12.0, y=14.0, w=70.0, h=50.0, project="j1", font_pt=8.5, font="Arial")
    p2 = Page(id="p2", name="2枚目", width=180.0, height=100.0)
    window, renderer, launched, _dir = make_window((g1,), projects={"j1": proj}, extra_pages=(p2,))
    renderer.deliver(renderer.requests[0], "#115599")
    prev_vis = window.graph_controller.visual_for("g1")
    assert prev_vis is not None and prev_vis.image is not None

    window.canvas_view.set_selected_ids(("g1",))
    window.canvas_view.set_zoom(1.25)
    zoom_before = window.canvas_view.zoom_factor
    window.graph_edit._debounce_ms = 20

    assert window.graph_edit.open_graph("g1")
    work_path = launched[0]
    new_data = b'{"v": 2, "curve": [1, 2, 3]}'
    req_count_before = len(renderer.requests)

    # 別名で書いて os.replace(Graphica の保存と同じ) → フォルダ監視で見つけて差し替え
    _atomic_save(work_path, new_data)
    _wait_until(lambda: window.document.projects["j1"].data == new_data)

    g_after = window.current_page.items[0]
    assert isinstance(g_after, Graph)
    assert (g_after.x, g_after.y, g_after.w, g_after.h, g_after.font_pt, g_after.font) == (12.0, 14.0, 70.0, 50.0, 8.5, "Arial")
    assert window.selected_ids == ("g1",)
    assert window.current_page_id == "p1"
    assert window.canvas_view.zoom_factor == pytest.approx(zoom_before)
    assert window.toast_label.text() == REPLACED_TOAST

    # GraphController が頼み直し、描けるまで前の絵を残す
    assert len(renderer.requests) == req_count_before + 1
    assert renderer.requests[-1].project.data == new_data
    during_vis = window.graph_controller.visual_for("g1")
    assert during_vis is not None and during_vis.image is prev_vis.image and during_vis.pending is True

    # info.json の taken_sha256 が更新され、再通知が来ても空回りしない
    info = read_edit_info(work_path.parent)
    assert info is not None and info.taken_sha256 == data_sha256(new_data)
    reads: list[Path] = []
    real_read = graph_edit_controller.read_stable_gra
    monkeypatch.setattr(graph_edit_controller, "read_stable_gra", lambda p: (reads.append(p), real_read(p))[1])
    window.graph_edit._on_directory_changed(str(work_path.parent))
    assert not window.graph_edit._debounce_timer.isActive()
    window.graph_edit.check()
    assert reads == []


def test_single_undo_noop_same_bytes_and_duplicates_all_replace(make_window) -> None:
    proj = _sample_project(data=b'{"v": 1}')
    g1 = Graph(id="g1", name="G1", x=10.0, y=10.0, w=50.0, h=40.0, project="j1")
    g2 = Graph(id="g2", name="G1コピー", x=80.0, y=10.0, w=50.0, h=40.0, project="j1")
    p2 = Page(id="p2", name="2枚目", width=180.0, height=100.0, items=(
        Graph(id="g3", name="別シート", x=10.0, y=10.0, w=50.0, h=40.0, project="j1"),
    ))
    window, renderer, launched, _dir = make_window((g1, g2), projects={"j1": proj}, extra_pages=(p2,))
    for req in list(renderer.requests):
        renderer.deliver(req)

    assert window.graph_edit.open_graph("g1")
    work_path = launched[0]
    doc_before = window.document
    undo_before = len(window.history._undo_stack)
    req_before = len(renderer.requests)

    v2 = b'{"v": 2, "points": [10, 20]}'
    _atomic_save(work_path, v2)
    window.graph_edit.check()

    assert window.document.projects["j1"].data == v2
    assert len(window.history._undo_stack) == undo_before + 1
    assert {r.item_id for r in renderer.requests[req_before:]} == {"g1", "g2"}

    # 別ページの複製したグラフも同じ新データで描き直され、位置と大きさは変わらない
    req_before_p2 = len(renderer.requests)
    assert window.select_page("p2")
    p2_reqs = [r for r in renderer.requests[req_before_p2:] if r.item_id == "g3"]
    assert len(p2_reqs) == 1 and p2_reqs[0].project.data == v2
    g3_after = window.current_page.items[0]
    assert isinstance(g3_after, Graph) and (g3_after.x, g3_after.y, g3_after.w, g3_after.h) == (10.0, 10.0, 50.0, 40.0)
    assert window.select_page("p1")

    # 同じ中身で保存し直しても履歴は増えずトーストも出ない
    window.toast_label.hide()
    _atomic_save(work_path, v2)
    window.graph_edit.check()
    assert len(window.history._undo_stack) == undo_before + 1
    assert not window.toast_label.isVisible()

    # Ctrl+Z 1 回で Document 全体がまったく同じに戻る
    assert window.undo() is True
    assert window.document == doc_before
    assert not window.history.can_undo


def test_reopen_after_undo_keeps_old_file_and_keeps_watching_both(make_window) -> None:
    proj = _sample_project(data=b'{"step": 1}')
    g1 = Graph(id="g1", name="G1", x=10.0, y=10.0, w=60.0, h=40.0, project="j1")
    window, _r, launched, _dir = make_window((g1,), projects={"j1": proj})

    assert window.graph_edit.open_graph("g1")
    first_path = launched[0]
    v2 = b'{"step": 2, "edited": true}'
    _atomic_save(first_path, v2)
    window.graph_edit.check()
    assert window.document.projects["j1"].data == v2

    # Ctrl+Z で戻した後に開き直す → 前のファイルは上書きせず、新しいフォルダに書く
    assert window.undo() is True
    assert window.document.projects["j1"].data == b'{"step": 1}'
    assert window.graph_edit.open_graph("g1")
    second_path = launched[1]
    assert second_path != first_path and second_path.parent != first_path.parent
    assert first_path.read_bytes() == v2
    assert second_path.read_bytes() == b'{"step": 1}'

    # 前に開いたファイルも見張り続けている
    v3 = b'{"step": 3, "from_first": true}'
    _atomic_save(first_path, v3)
    window.graph_edit.check()
    assert window.document.projects["j1"].data == v3


def test_changing_file_corrupt_json_retries_and_deleted_file(make_window, monkeypatch) -> None:
    proj = _sample_project(data=b'{"v": 1}')
    g1 = Graph(id="g1", name="G1", x=10.0, y=10.0, w=60.0, h=40.0, project="j1")
    window, _r, launched, _dir = make_window((g1,), projects={"j1": proj})
    toasts: list[str] = []
    monkeypatch.setattr(window, "show_toast", toasts.append)

    assert window.graph_edit.open_graph("g1")
    work_path = launched[0]
    doc_before = window.document

    # 1) 読む前後でスタンプが変わる(書きかけ) → 読まずに待ち、安定してから読む
    v2 = b'{"v": 2, "stable": true}'
    _atomic_save(work_path, v2)
    real_stamp = graph_edit_model.file_stamp
    ticks = iter([(1, 10), (2, 20)])
    monkeypatch.setattr(graph_edit_model, "file_stamp", lambda p: next(ticks))
    window.graph_edit.check()
    assert window.document == doc_before and toasts == []
    monkeypatch.setattr(graph_edit_model, "file_stamp", real_stamp)
    window.graph_edit.check()
    assert window.document.projects["j1"].data == v2
    assert toasts == [REPLACED_TOAST]

    # 2) 壊れた JSON → 図は変えず、5 回続けてだめなら 1 回だけ知らせ、6 回目は繰り返さない
    toasts.clear()
    doc_v2 = window.document
    _atomic_save(work_path, b"{broken json")
    for _ in range(4):
        window.graph_edit.check()
        assert window.document == doc_v2 and toasts == []
    window.graph_edit.check()
    assert window.document == doc_v2 and toasts == [READ_FAILED_TOAST]
    window.graph_edit.check()
    assert toasts == [READ_FAILED_TOAST]

    # 次に正しい JSON で保存されたら、また読んで差し替える
    v3 = b'{"v": 3, "recovered": true}'
    _atomic_save(work_path, v3)
    window.graph_edit.check()
    assert window.document.projects["j1"].data == v3
    assert toasts[-1] == REPLACED_TOAST

    # 3) ファイルが消えていても落ちず、また作られれば読む
    work_path.unlink()
    window.graph_edit.check()
    assert window.document.projects["j1"].data == v3
    v4 = b'{"v": 4, "recreated": true}'
    _atomic_save(work_path, v4)
    window.graph_edit.check()
    assert window.document.projects["j1"].data == v4


def test_missing_project_and_other_document_with_same_project_id(make_window, monkeypatch) -> None:
    proj = _sample_project(pid="j1", data=b'{"origin": "first"}')
    g1 = Graph(id="g1", name="G1", x=10.0, y=10.0, w=60.0, h=40.0, project="j1")
    window, _r, launched, _dir = make_window((g1,), projects={"j1": proj})
    toasts: list[str] = []
    monkeypatch.setattr(window, "show_toast", toasts.append)

    assert window.graph_edit.open_graph("g1")
    path_deleted = launched[0]

    # グラフを消した後に保存 → 図は変えず 1 回知らせ、作業用ファイルは消さない
    window.apply_document(delete_items(window.document, "p1", ("g1",)))
    doc_after_del = window.document
    _atomic_save(path_deleted, b'{"origin": "edited-after-delete"}')
    window.graph_edit.check()
    assert window.document == doc_after_del
    assert toasts == [MISSING_GRAPH_TOAST]
    _atomic_save(path_deleted, b'{"origin": "edited-twice"}')
    window.graph_edit.check()
    assert toasts == [MISSING_GRAPH_TOAST]

    # 別の図を開いて、たまたま同じ project_id ("j1") があっても、前の図の作業用ファイルで絶対に差し替えない
    toasts.clear()
    window.undo()  # g1 を戻して別の作業用ファイルを開く
    assert window.graph_edit.open_graph("g1")
    path_old_doc = launched[-1]
    other_proj = _sample_project(pid="j1", name="別の.gra", data=b'{"origin": "second-doc"}')
    other_page = Page(id="p_new", name="別の図", width=180.0, height=100.0, items=(
        Graph(id="g_new", name="別G", x=10.0, y=10.0, w=60.0, h=40.0, project="j1"),
    ))
    window._replace_document(Document(pages=(other_page,), projects={"j1": other_proj}), None)

    _atomic_save(path_old_doc, b'{"origin": "must-not-overwrite-second"}')
    window.graph_edit.check()
    assert window.document.projects["j1"].data == b'{"origin": "second-doc"}'
    assert toasts == [MISSING_GRAPH_TOAST]

    # 閉じても、図に入らなかった作業用ファイルは残る
    window.graph_edit.close()
    assert path_deleted.is_file()
    assert path_old_doc.is_file()


def test_saved_while_its_sheet_was_deleted_comes_in_after_undo(make_window) -> None:
    graph = Graph(id="g1", name="G1", x=10.0, y=10.0, w=60.0, h=40.0, project="j1")
    window, _r, launched, _dir = make_window((graph,), projects={"j1": _sample_project(data=b'{"v": 1}')})
    window.sheets.add()
    window.select_page("p1")
    assert window.graph_edit.open_graph("g1")
    window.sheets.delete()
    _atomic_save(launched[0], b'{"v": 2}')
    window.graph_edit.check()
    window.undo()
    window.graph_edit.check()
    assert window.document.projects["j1"].data == b'{"v": 2}'


def test_waits_while_dragging_and_while_finish_editing_fails(make_window) -> None:
    proj = _sample_project(data=b'{"v": 1}')
    g1 = Graph(id="g1", name="G1", x=10.0, y=10.0, w=50.0, h=40.0, project="j1")
    b1 = Box(id="b1", name="箱", kind="rect", x=90.0, y=20.0, w=30.0, h=20.0)
    window, _r, launched, _dir = make_window((g1, b1), projects={"j1": proj})
    assert window.graph_edit.open_graph("g1")
    work_path = launched[0]

    # 箱を引いている途中は差し替えずに待ち、ドラッグを壊さない
    start_px = _vp_point(window, 105.0, 30.0)
    mid_px = _vp_point(window, 125.0, 30.0)
    alt = Qt.KeyboardModifier.AltModifier
    _send_mouse(window, QEvent.Type.MouseButtonPress, start_px, modifiers=alt)
    _send_mouse(window, QEvent.Type.MouseMove, mid_px, button=Qt.MouseButton.NoButton, modifiers=alt)
    assert window.canvas_view.active_tool.is_dragging  # type: ignore[attr-defined]

    v2 = b'{"v": 2, "during_drag": true}'
    _atomic_save(work_path, v2)
    window.graph_edit.check()
    assert window.document.projects["j1"].data == b'{"v": 1}'
    assert window.canvas_view.active_tool.is_dragging  # type: ignore[attr-defined]

    # 離した後の見回りで差し替わり、箱の移動もグラフの更新も両方残る
    _send_mouse(window, QEvent.Type.MouseButtonRelease, mid_px, buttons=Qt.MouseButton.NoButton, modifiers=alt)
    moved_box = next(i for i in window.current_page.items if i.id == "b1")
    assert isinstance(moved_box, Box) and moved_box.x > 100.0
    window.graph_edit.check()
    assert window.document.projects["j1"].data == v2

    # finish_editing() が False の間も差し替えずに待ち、直したら差し替える
    window.canvas_view.clear_selection()
    window.inspector.all_graphs_input.setFocus()
    window.inspector.all_graphs_input.selectAll()
    QTest.keyClicks(window.inspector.all_graphs_input, "0")
    v3 = b'{"v": 3, "after_fix": true}'
    _atomic_save(work_path, v3)
    window.graph_edit.check()
    assert window.document.projects["j1"].data == v2

    window.inspector.all_graphs_input.setFocus()
    window.inspector.all_graphs_input.selectAll()
    QTest.keyClicks(window.inspector.all_graphs_input, "18")
    window.graph_edit.check()
    assert window.document.projects["j1"].data == v3


def test_flush_before_close_keeps_folders_and_releases_locks(make_window, tmp_path: Path, monkeypatch) -> None:
    # 1) 保存に気づく前に閉じても、先に図へ入って未保存確認が出る → 保存すればファイルに残り、フォルダは残しつつ鍵を放す
    proj = _sample_project(data=b'{"v": 1}')
    g1 = Graph(id="g1", name="G1", x=10.0, y=10.0, w=60.0, h=40.0, project="j1")
    window, _r, launched, editing_dir = make_window((g1,), projects={"j1": proj})
    target_folica = tmp_path / "saved.folica"
    window.current_file = target_folica
    assert window.graph_edit.open_graph("g1")
    work_path = launched[0]
    assert not window.history.is_dirty
    # 開いている間は鍵が掛かっている
    assert take_edit_lock(editing_dir, work_path.parent.name) is None

    v2 = b'{"v": 2, "just_saved": true}'
    _atomic_save(work_path, v2)
    asked: list[str] = []
    monkeypatch.setattr(window, "_ask_unsaved_choice", lambda: (asked.append("asked"), "cancel")[1])
    assert window.close() is False
    assert asked == ["asked"]
    assert window.document.projects["j1"].data == v2

    monkeypatch.setattr(window, "_ask_unsaved_choice", lambda: "save")
    assert window.close() is True
    assert load_document(target_folica).projects["j1"].data == v2
    assert work_path.is_file()
    info = read_edit_info(work_path.parent)
    assert info is not None and info.taken_sha256 == data_sha256(v2)
    rel = take_edit_lock(editing_dir, work_path.parent.name)
    assert rel is not None
    rel()

    # 2) Ctrl+Z で戻した後に閉じるとき、前の保存を勝手に戻さない(フォルダは残し鍵は放す)
    window2, _r2, launched2, editing_dir2 = make_window((g1,), projects={"j1": proj})
    assert window2.graph_edit.open_graph("g1")
    work_path2 = launched2[0]
    _atomic_save(work_path2, v2)
    window2.graph_edit.check()
    assert window2.undo() is True
    assert not window2.history.is_dirty
    monkeypatch.setattr(window2, "_ask_unsaved_choice", lambda: pytest.fail("戻しただけなので未保存確認は出ない"))
    assert window2.close() is True
    assert window2.document.projects["j1"].data == b'{"v": 1}'
    assert work_path2.is_file()
    rel2 = take_edit_lock(editing_dir2, work_path2.parent.name)
    assert rel2 is not None
    rel2()

    # 3) 壊れたファイルのまま閉じたら、図には入らずフォルダが残り鍵は放される
    window3, _r3, launched3, editing_dir3 = make_window((g1,), projects={"j1": proj})
    assert window3.graph_edit.open_graph("g1")
    work_path3 = launched3[0]
    _atomic_save(work_path3, b"{not-valid-yet")
    assert window3.close() is True
    assert work_path3.is_file()
    rel3 = take_edit_lock(editing_dir3, work_path3.parent.name)
    assert rel3 is not None
    rel3()


def test_save_file_as_flushes_changes_made_while_choosing_path(make_window, tmp_path: Path, monkeypatch) -> None:
    proj = _sample_project(data=b'{"v": 1}')
    g1 = Graph(id="g1", name="G1", x=10.0, y=10.0, w=60.0, h=40.0, project="j1")
    window, _r, launched, _dir = make_window((g1,), projects={"j1": proj})
    assert window.graph_edit.open_graph("g1")
    work_path = launched[0]
    target = tmp_path / "latest.folica"
    v2 = b'{"v": 2, "during_save_dialog": true}'

    # 保存先を選んでいる間に Graphica が保存しても、新しい図を書いて保存済みにする
    def _fake_choose(_parent, _current):
        _atomic_save(work_path, v2)
        return target

    monkeypatch.setattr(file_ops, "choose_save_path", _fake_choose)
    assert window.save_file_as() is True
    assert window.document.projects["j1"].data == v2
    assert load_document(target) == window.document
    assert not window.history.is_dirty

    # 保存先を選んでいる間にすでに差し替わっていた場合も、書いた図と保存済みの図が一致する
    target2 = tmp_path / "latest2.folica"
    v3 = b'{"v": 3, "applied_mid_dialog": true}'

    def _fake_choose_applied(_parent, _current):
        _atomic_save(work_path, v3)
        window.graph_edit.check()
        return target2

    monkeypatch.setattr(file_ops, "choose_save_path", _fake_choose_applied)
    assert window.save_file_as() is True
    assert window.document.projects["j1"].data == v3
    assert load_document(target2) == window.document
    assert not window.history.is_dirty


def test_open_file_chooses_path_before_unsaved_check_and_flushes(make_window, tmp_path: Path, monkeypatch) -> None:
    proj = _sample_project(data=b'{"v": 1}')
    g1 = Graph(id="g1", name="G1", x=10.0, y=10.0, w=60.0, h=40.0, project="j1")
    window, _r, launched, _dir = make_window((g1,), projects={"j1": proj})
    other_path = tmp_path / "other.folica"
    other_doc = Document(pages=(Page(id="p_other", name="別図", width=120.0, height=80.0),))
    save_document(other_doc, other_path)

    # 1) 変更があっても、ファイル選択をやめたら未保存確認を聞かない
    assert window.graph_edit.open_graph("g1")
    work_path = launched[0]
    _atomic_save(work_path, b'{"v": 2}')
    window.graph_edit.check()
    assert window.history.is_dirty
    monkeypatch.setattr(file_ops, "choose_open_path", lambda _p: None)
    monkeypatch.setattr(window, "_ask_unsaved_choice", lambda: pytest.fail("キャンセル時に聞いてはいけない"))
    assert window.open_file() is False

    # 2) 未変更の状態で開くファイルを選んでいる間に Graphica が保存 → 未保存確認が出て、やめるなら捨てない
    saved_here = tmp_path / "here.folica"
    assert window.save_file_as(saved_here) is True
    assert not window.history.is_dirty
    v3 = b'{"v": 3, "saved_during_open_picker": true}'

    def _pick_other(_parent):
        _atomic_save(work_path, v3)
        return other_path

    asked: list[str] = []
    monkeypatch.setattr(file_ops, "choose_open_path", _pick_other)
    monkeypatch.setattr(window, "_ask_unsaved_choice", lambda: (asked.append("asked"), "cancel")[1])
    assert window.open_file() is False
    assert asked == ["asked"]
    assert window.document.projects["j1"].data == v3

    # 3) 今度は「保存する」を選ぶと、v3 が保存されてから別図が開く
    monkeypatch.setattr(file_ops, "choose_open_path", lambda _p: other_path)
    monkeypatch.setattr(window, "_ask_unsaved_choice", lambda: "save")
    assert window.open_file() is True
    assert load_document(saved_here).projects["j1"].data == v3
    assert window.current_file == other_path
    assert window.document == other_doc


def test_confirm_discard_or_save_pauses_and_reasks_unless_cancelled(make_window, monkeypatch) -> None:
    proj = _sample_project(data=b'{"v": 1}')
    g1 = Graph(id="g1", name="G1", x=10.0, y=10.0, w=60.0, h=40.0, project="j1")
    window, _r, launched, _dir = make_window((g1,), projects={"j1": proj})
    assert window.graph_edit.open_graph("g1")
    work_path = launched[0]
    v2 = b'{"v": 2}'
    v3 = b'{"v": 3}'
    v4 = b'{"v": 4}'
    _atomic_save(work_path, v2)
    window.graph_edit.check()

    # 1) 聞いている間は差し替えが止まり、「保存しない」の後に変わっていれば聞き直す
    seen_data: list[bytes] = []

    def _ask_discard():
        seen_data.append(window.document.projects["j1"].data)
        if len(seen_data) == 1:
            _atomic_save(work_path, v3)
            window.graph_edit.check()
            assert window.document.projects["j1"].data == v2, "確認中は差し替えない"
        return "discard"

    monkeypatch.setattr(window, "_ask_unsaved_choice", _ask_discard)
    assert window.confirm_discard_or_save() is True
    assert seen_data == [v2, v3]

    # 2) 「やめる」のときは、聞いている間に変わっていても聞き直さない
    cancel_calls: list[bytes] = []

    def _ask_cancel():
        cancel_calls.append(window.document.projects["j1"].data)
        _atomic_save(work_path, v4)
        window.graph_edit.check()
        assert window.document.projects["j1"].data == v3
        return "cancel"

    monkeypatch.setattr(window, "_ask_unsaved_choice", _ask_cancel)
    assert window.confirm_discard_or_save() is False
    assert cancel_calls == [v3]
    # 戻った後は通常の見回りで v4 が入る
    window.graph_edit.check()
    assert window.document.projects["j1"].data == v4


def test_flush_pending_ignores_pointer_busy_and_new_open_flush_before_prompt(make_window, tmp_path: Path, monkeypatch) -> None:
    proj = _sample_project(data=b'{"v": 1}')
    g1 = Graph(id="g1", name="G1", x=10.0, y=10.0, w=60.0, h=40.0, project="j1")
    window, _r, launched, _dir = make_window((g1,), projects={"j1": proj})
    assert window.graph_edit.open_graph("g1")
    work_path = launched[0]

    # マウス押下中でも flush_pending は差し替える
    monkeypatch.setattr(graph_edit_controller, "_is_pointer_busy", lambda _w: True)
    v2 = b'{"v": 2, "busy_flush": true}'
    _atomic_save(work_path, v2)
    window.graph_edit.check()
    assert window.document.projects["j1"].data == b'{"v": 1}'
    window.graph_edit.flush_pending()
    assert window.document.projects["j1"].data == v2
    monkeypatch.setattr(graph_edit_controller, "_is_pointer_busy", lambda _w: False)

    # 新規・開くの前に、まだ読んでいない保存が入ってから未保存確認が出る
    saved_path = tmp_path / "base.folica"
    assert window.save_file_as(saved_path) is True
    other_path = tmp_path / "another.folica"
    save_document(Document(pages=(Page(id="p_a", name="別", width=100.0, height=80.0),)), other_path)

    v3 = b'{"v": 3, "before_new": true}'
    _atomic_save(work_path, v3)
    asked_new: list[bool] = []
    monkeypatch.setattr(window, "_ask_unsaved_choice", lambda: (asked_new.append(True), "cancel")[1])
    assert window.new_document() is False
    assert asked_new == [True] and window.document.projects["j1"].data == v3

    assert window.save_file_as(saved_path) is True
    v4 = b'{"v": 4, "before_open": true}'
    _atomic_save(work_path, v4)
    asked_open: list[bool] = []
    monkeypatch.setattr(window, "_ask_unsaved_choice", lambda: (asked_open.append(True), "cancel")[1])
    assert window.open_file(other_path) is False
    assert asked_open == [True] and window.document.projects["j1"].data == v4


def test_switching_document_while_waiting_does_not_toast_missing_graph(make_window, monkeypatch) -> None:
    proj = _sample_project(data=b'{"v": 1}')
    g1 = Graph(id="g1", name="G1", x=10.0, y=10.0, w=50.0, h=40.0, project="j1")
    b1 = Box(id="b1", name="箱", kind="rect", x=90.0, y=20.0, w=30.0, h=20.0)
    window, _r, launched, _dir = make_window((g1, b1), projects={"j1": proj})
    toasts: list[str] = []
    monkeypatch.setattr(window, "show_toast", toasts.append)

    assert window.graph_edit.open_graph("g1")
    work_path = launched[0]
    window.graph_edit._debounce_ms = 20

    # 引いている途中に保存されて待ち状態になったまま別の図へ替える
    start_px = _vp_point(window, 105.0, 30.0)
    mid_px = _vp_point(window, 120.0, 30.0)
    alt = Qt.KeyboardModifier.AltModifier
    _send_mouse(window, QEvent.Type.MouseButtonPress, start_px, modifiers=alt)
    _send_mouse(window, QEvent.Type.MouseMove, mid_px, button=Qt.MouseButton.NoButton, modifiers=alt)
    _atomic_save(work_path, b'{"v": 2, "waiting": true}')
    window.graph_edit.check()
    assert window.document.projects["j1"].data == b'{"v": 1}'

    other_doc = Document(pages=(Page(id="p_other", name="別図", width=180.0, height=100.0),))
    window._replace_document(other_doc, None)
    _send_mouse(window, QEvent.Type.MouseButtonRelease, mid_px, buttons=Qt.MouseButton.NoButton, modifiers=alt)

    # 別の図に替えた後に保存していなければ「今の図にありません」は出ない
    window.graph_edit._on_debounce_timeout()
    window.graph_edit.check()
    assert toasts == []

    # 替えた後に新しく保存されたら 1 回だけ知らせる
    _atomic_save(work_path, b'{"v": 3, "after_switch": true}')
    window.graph_edit.check()
    assert toasts == [MISSING_GRAPH_TOAST]


def test_poll_skips_debouncing_and_timers_drive_retries_and_polling(make_window, monkeypatch) -> None:
    proj = _sample_project(data=b'{"v": 1}')
    g1 = Graph(id="g1", name="G1", x=10.0, y=10.0, w=60.0, h=40.0, project="j1")
    window, _r, launched, _dir = make_window((g1,), projects={"j1": proj})
    toasts: list[str] = []
    monkeypatch.setattr(window, "show_toast", toasts.append)

    assert window.graph_edit.open_graph("g1")
    work_path = launched[0]

    # 1) 150 ms 待ちの途中は 2 秒見回りが読まず、待ちタイマーに任せる
    window.graph_edit._debounce_ms = 120
    v2 = b'{"v": 2, "debounced": true}'
    _atomic_save(work_path, v2)
    window.graph_edit._on_directory_changed(str(work_path.parent))
    assert window.graph_edit._debounce_timer.isActive()

    reads: list[Path] = []
    real_read = graph_edit_controller.read_stable_gra
    monkeypatch.setattr(graph_edit_controller, "read_stable_gra", lambda p: (reads.append(p), real_read(p))[1])
    window.graph_edit._on_poll_timeout()
    assert reads == [] and window.document.projects["j1"].data == b'{"v": 1}'
    _wait_until(lambda: window.document.projects["j1"].data == v2)
    assert len(reads) >= 1
    monkeypatch.setattr(graph_edit_controller, "read_stable_gra", real_read)

    # 2) 書きかけの読み直しがタイマーで本当に動く
    window.graph_edit._debounce_ms = 20
    v3 = b'{"v": 3, "timer_changing": true}'
    real_stamp = graph_edit_model.file_stamp
    changing_once = iter([(1, 10), (2, 20)])

    def _stamp_changing_once(p: Path):
        if p == work_path:
            val = next(changing_once, None)
            if val is not None:
                return val
        return real_stamp(p)

    monkeypatch.setattr(graph_edit_model, "file_stamp", _stamp_changing_once)
    _atomic_save(work_path, v3)
    window.graph_edit._on_directory_changed(str(work_path.parent))
    _wait_until(lambda: window.document.projects["j1"].data == v3)
    assert next(changing_once, None) is None
    monkeypatch.setattr(graph_edit_model, "file_stamp", real_stamp)

    # 3) 壊れたファイルの読み直しがタイマーで 5 回動き、1 回だけ知らせる
    toasts.clear()
    _atomic_save(work_path, b"{corrupt-timer")
    window.graph_edit._on_directory_changed(str(work_path.parent))
    _wait_until(lambda: READ_FAILED_TOAST in toasts)
    assert toasts == [READ_FAILED_TOAST]

    # 4) フォルダ監視を外しても、見回りタイマーで変化を拾う + 使えない値を直した後に差し替わる
    watched = window.graph_edit._watcher.directories()
    if watched:
        window.graph_edit._watcher.removePaths(watched)

    window.canvas_view.clear_selection()
    window.inspector.all_graphs_input.setFocus()
    window.inspector.all_graphs_input.selectAll()
    QTest.keyClicks(window.inspector.all_graphs_input, "0")
    v4 = b'{"v": 4, "polled_after_fix": true}'
    _atomic_save(work_path, v4)
    window.graph_edit._on_poll_timeout()
    assert window.document.projects["j1"].data == v3

    window.inspector.all_graphs_input.setFocus()
    window.inspector.all_graphs_input.selectAll()
    QTest.keyClicks(window.inspector.all_graphs_input, "17.5")
    window.graph_edit._poll_timer.start(25)
    _wait_until(lambda: window.document.projects["j1"].data == v4)
    assert next(i for i in window.current_page.items if i.id == "g1").font_pt == pytest.approx(17.5)


def test_launch_graphica_uses_qprocess_or_startfile_without_real_process(tmp_path: Path, monkeypatch) -> None:
    target = tmp_path / "a.gra"
    target.write_bytes(b"{}")

    detached_calls: list[tuple[str, list[str]]] = []
    monkeypatch.setattr(graph_edit_controller, "editor_command", lambda p: ("C:/fake/Graphica.exe", str(p)))
    monkeypatch.setattr(
        graph_edit_controller,
        "_start_detached",
        lambda prog, args: (detached_calls.append((prog, list(args))), True)[1],
    )
    assert launch_graphica(target) is True
    assert detached_calls == [("C:/fake/Graphica.exe", [str(target)])]

    monkeypatch.setattr(graph_edit_controller, "_start_detached", lambda _prog, _args: False)
    assert launch_graphica(target) is False

    started_files: list[str] = []
    monkeypatch.setattr(graph_edit_controller, "editor_command", lambda _p: None)
    monkeypatch.setattr(os, "startfile", lambda s: started_files.append(s), raising=False)
    assert launch_graphica(target) is True
    assert started_files == [str(target)]

    def _fail_startfile(_s: str) -> None:
        raise OSError("no association")

    monkeypatch.setattr(os, "startfile", _fail_startfile, raising=False)
    assert launch_graphica(target) is False


def test_flush_pending_applies_even_when_finish_editing_fails(make_window, monkeypatch) -> None:
    proj = _sample_project(data=b'{"v": 1}')
    g1 = Graph(id="g1", name="G1", x=10.0, y=10.0, w=60.0, h=40.0, project="j1")
    window, _r, launched, _dir = make_window((g1,), projects={"j1": proj})
    assert window.graph_edit.open_graph("g1") is True
    work_path = launched[0]

    # 使えない数がある間は通常見回りでは待つが、flush_pending(force) では入れる(使えない数は使われない)
    window.canvas_view.clear_selection()
    window.inspector.all_graphs_input.setFocus()
    window.inspector.all_graphs_input.selectAll()
    QTest.keyClicks(window.inspector.all_graphs_input, "0")
    v2 = b'{"v": 2, "flushed_with_bad_input": true}'
    _atomic_save(work_path, v2)
    window.graph_edit.check()
    assert window.document.projects["j1"].data == b'{"v": 1}'

    window.graph_edit.flush_pending()
    assert window.document.projects["j1"].data == v2
    assert window.current_page.items[0].font_pt is None

    # 閉じる前も使えない数があっても先に図へ入れて未保存確認を出す
    window.history.mark_saved()
    window.inspector.all_graphs_input.setFocus()
    window.inspector.all_graphs_input.selectAll()
    QTest.keyClicks(window.inspector.all_graphs_input, "0")
    v3 = b'{"v": 3, "close_with_bad_input": true}'
    _atomic_save(work_path, v3)
    asked: list[str] = []
    monkeypatch.setattr(window, "_ask_unsaved_choice", lambda: (asked.append("asked"), "cancel")[1])
    assert window.close() is False
    assert asked == ["asked"]
    assert window.document.projects["j1"].data == v3
    assert window.current_page.items[0].font_pt is None


def test_open_graph_fails_without_creating_work_file_when_lock_unavailable(make_window) -> None:
    proj = _sample_project(data=b'{"v": 1}')
    g1 = Graph(id="g1", name="G1", x=10.0, y=10.0, w=60.0, h=40.0, project="j1")
    window, _r, launched, editing_dir = make_window((g1,), projects={"j1": proj})
    window.graph_edit.restore.take_lock = lambda _base, _fid: None

    assert window.graph_edit.open_graph("g1") is False
    assert launched == []
    assert window.toast_label.text() == WORK_FILE_FAILED_TOAST
    assert window.graph_edit._sessions == []
    assert not editing_dir.exists() or list(editing_dir.iterdir()) == []
