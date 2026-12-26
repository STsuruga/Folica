"""T10 前半: .gra のドロップ・グラフ道具での配置・読み取り専用検証・異常系・finish_editing を検証する。"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QInputMethodEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QToolButton

from folica.model.document import Box, Curve, Document, Graph, Page, RichText, Run, Text
from folica.model.richtext import plain_text
from folica.model.storage import load_document
from folica.render.base import GraphRenderer, RenderRequest
from folica.ui import graph_drop
from folica.ui.main_window import MainWindow


class _NoopRenderer(GraphRenderer):
    def __init__(self) -> None:
        super().__init__()
        self.requests: list[RenderRequest] = []

    def request(self, request: RenderRequest) -> None:
        self.requests.append(request)


def _vp_point(window: MainWindow, x_mm: float, y_mm: float) -> QPoint:
    return window.canvas_view.viewportTransform().map(QPointF(x_mm, y_mm)).toPoint()


def _make_window(
    items: tuple = (),
    *,
    width: float = 180.0,
    height: float = 100.0,
    kind: str = "paper",
) -> tuple[MainWindow, _NoopRenderer]:
    renderer = _NoopRenderer()
    page = Page(id="p1", name="論文用" if kind == "paper" else "スライド用", width=width, height=height, kind=kind)  # type: ignore[arg-type]
    if items:
        page = Page(id=page.id, name=page.name, width=page.width, height=page.height, kind=page.kind, items=items)
    window = MainWindow(theme="light", renderer=renderer)
    window.resize(1280, 720)
    window._replace_document(Document(pages=(page,)), None)
    window.show()
    window.canvas_view.setFocus()
    QApplication.processEvents()
    return window, renderer


def _drop_on_canvas(window: MainWindow, paths: list[Path], x_mm: float, y_mm: float) -> None:
    vp = window.canvas_view.viewport()
    pos = QPointF(_vp_point(window, x_mm, y_mm))
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
    enter = QDragEnterEvent(pos.toPoint(), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(vp, enter)
    assert enter.isAccepted()
    drop = QDropEvent(pos, Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(vp, drop)
    assert drop.isAccepted()
    QApplication.processEvents()


def _commit_ime(window: MainWindow, text: str) -> None:
    event = QInputMethodEvent()
    event.setCommitString(text)
    QApplication.sendEvent(window.canvas_view, event)
    QApplication.processEvents()


def test_drop_single_multiple_readonly_duplicate_and_roundtrip(qapp, tmp_path: Path) -> None:
    gra1 = tmp_path / "吸光度.gra"
    gra2 = tmp_path / "IV_CURVE.GRA"
    raw1 = b"graphica-sample-data-1"
    raw2 = b"graphica-sample-data-2"
    gra1.write_bytes(raw1)
    gra2.write_bytes(raw2)
    old_mtime_ns = 1_700_000_000_000_000_000
    os.utime(gra1, ns=(old_mtime_ns, old_mtime_ns))

    window, renderer = _make_window()

    # 1) 1 つ落とす: 落とした場所が中心、論文の初期値 80×58 mm・8 pt、名前は .gra 抜き
    _drop_on_canvas(window, [gra1], 90.0, 50.0)
    assert len(window.current_page.items) == 1
    g1 = window.current_page.items[0]
    assert isinstance(g1, Graph)
    assert g1.name == "吸光度"
    assert (g1.w, g1.h, g1.font_pt) == (pytest.approx(80.0), pytest.approx(58.0), 8.0)
    assert (g1.x + g1.w / 2.0, g1.y + g1.h / 2.0) == pytest.approx((90.0, 50.0), abs=0.5)
    assert window.document.projects[g1.project].data == raw1
    assert window.document.projects[g1.project].file_name == "吸光度.gra"
    assert window.selected_ids == (g1.id,)
    assert len(renderer.requests) == 1

    # 元の .gra には一切書き込まない(中身と更新時刻が不変)
    assert gra1.read_bytes() == raw1
    assert gra1.stat().st_mtime_ns == old_mtime_ns

    # 2) 同じファイルと大文字 .GRA を 2 つ同時に落とす → 4 mm ずれ、別の Project、全部で履歴 1 つ
    undo_before = len(window.history._undo_stack)
    _drop_on_canvas(window, [gra1, gra2], 50.0, 35.0)
    assert len(window.history._undo_stack) == undo_before + 1
    assert len(window.current_page.items) == 3
    g1_copy, g2 = window.current_page.items[1], window.current_page.items[2]
    assert isinstance(g1_copy, Graph) and isinstance(g2, Graph)
    assert g1_copy.project != g1.project
    assert g2.name == "IV_CURVE"
    assert (g2.x - g1_copy.x, g2.y - g1_copy.y) == pytest.approx((4.0, 4.0), abs=1e-6)
    assert window.selected_ids == (g1_copy.id, g2.id)

    # 保存して開き直しても同じ中身で戻る
    saved_path = tmp_path / "graphs.folica"
    assert window.save_file_as(saved_path)
    assert load_document(saved_path) == window.document

    # Undo 1 回で 2 つまとめて消える
    assert window.undo()
    assert len(window.current_page.items) == 1
    assert gra1.read_bytes() == raw1
    assert gra1.stat().st_mtime_ns == old_mtime_ns


def test_drop_clamps_inside_page_slide_defaults_and_narrow_paper_shrink(qapp, tmp_path: Path) -> None:
    gra = tmp_path / "spec.gra"
    gra.write_bytes(b"data")

    # 論文ページの端の外へ落としてもページ内に収まる
    win_paper, _ = _make_window(width=180.0, height=100.0, kind="paper")
    _drop_on_canvas(win_paper, [gra], 178.0, 98.0)
    gp = win_paper.current_page.items[0]
    assert isinstance(gp, Graph)
    assert 0.0 <= gp.x and gp.x + gp.w <= 180.0 + 1e-9
    assert 0.0 <= gp.y and gp.y + gp.h <= 100.0 + 1e-9

    # スライド: 150×110 mm・18 pt
    win_slide, _ = _make_window(width=338.7, height=190.5, kind="slide")
    _drop_on_canvas(win_slide, [gra], 160.0, 100.0)
    gs = win_slide.current_page.items[0]
    assert isinstance(gs, Graph)
    assert (gs.w, gs.h, gs.font_pt) == (pytest.approx(150.0), pytest.approx(110.0), 18.0)

    # 狭い論文 1 段ページ(60×50 mm): 幅・高さが入るよう 80:58 の比を保って縮む
    win_narrow, _ = _make_window(width=60.0, height=50.0, kind="paper")
    _drop_on_canvas(win_narrow, [gra], 30.0, 25.0)
    gn = win_narrow.current_page.items[0]
    assert isinstance(gn, Graph)
    assert gn.w <= 60.0 + 1e-9 and gn.h <= 50.0 + 1e-9
    assert gn.w / gn.h == pytest.approx(80.0 / 58.0, rel=1e-6)
    assert gn.font_pt == 8.0


def test_graph_tool_places_at_10mm_returns_to_select_and_handles_cancel(qapp, tmp_path: Path, monkeypatch) -> None:
    gra1 = tmp_path / "first.gra"
    gra2 = tmp_path / "second.gra"
    gra1.write_bytes(b"111")
    gra2.write_bytes(b"222")

    window, _ = _make_window()
    graph_btn = next(b for b in window.tool_rail.findChildren(QToolButton) if b.text() == "グラフ")

    # キャンセルしても何も増えず選択の道具に戻る
    monkeypatch.setattr(graph_drop.QFileDialog, "getOpenFileNames", lambda *_a, **_k: ([], ""))
    QTest.mouseClick(graph_btn, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert window.current_page.items == ()
    assert window.canvas_view.active_tool_name == "select"
    assert not window.toast_label.isVisible()

    # G キーで 2 ファイル選ぶ → (10, 10) と (14, 14) に 1 履歴で置かれ、選択の道具に戻る
    monkeypatch.setattr(graph_drop.QFileDialog, "getOpenFileNames", lambda *_a, **_k: ([str(gra1), str(gra2)], ""))
    QTest.keyClick(window.canvas_view, Qt.Key.Key_G)
    QApplication.processEvents()
    assert window.canvas_view.active_tool_name == "select"
    assert len(window.current_page.items) == 2
    g1, g2 = window.current_page.items
    assert isinstance(g1, Graph) and isinstance(g2, Graph)
    assert (g1.x, g1.y) == pytest.approx((10.0, 10.0))
    assert (g2.x, g2.y) == pytest.approx((14.0, 14.0))
    assert window.selected_ids == (g1.id, g2.id)
    assert window.undo()
    assert window.current_page.items == ()


def test_reject_invalid_folder_empty_over_2gb_and_partial_mixed_drop(qapp, tmp_path: Path, monkeypatch) -> None:
    valid = tmp_path / "ok.gra"
    valid.write_bytes(b"valid-gra")
    non_gra = tmp_path / "memo.txt"
    non_gra.write_text("hello", encoding="utf-8")
    empty_gra = tmp_path / "empty.gra"
    empty_gra.write_bytes(b"")
    folder_gra = tmp_path / "dir.gra"
    folder_gra.mkdir()
    huge_gra = tmp_path / "huge.gra"
    huge_gra.write_bytes(b"small-stub")

    orig_stat = Path.stat

    class _FakeStat:
        def __init__(self, real_stat, size: int) -> None:
            self._real = real_stat
            self.st_mode = real_stat.st_mode
            self.st_size = size

        def __getattr__(self, name: str):
            return getattr(self._real, name)

    def _patched_stat(self: Path, *args, **kwargs):
        real = orig_stat(self, *args, **kwargs)
        if self == huge_gra:
            return _FakeStat(real, graph_drop.MAX_GRA_BYTES + 1)
        return real

    monkeypatch.setattr(Path, "stat", _patched_stat)

    window, _ = _make_window()
    errors: list[tuple[str, str]] = []
    monkeypatch.setattr(window, "_show_error", lambda title, msg: errors.append((title, msg)))

    # 置けないものだけ落とす → 何も置かれず、全部の名前と理由が出る
    _drop_on_canvas(window, [non_gra, empty_gra, folder_gra, huge_gra], 80.0, 50.0)
    assert window.current_page.items == ()
    assert not window.history.can_undo
    assert len(errors) == 1
    msg = errors[0][1]
    assert "memo.txt" in msg and ".gra" in msg
    assert "empty.gra" in msg and "空" in msg
    assert "dir.gra" in msg and "フォルダ" in msg
    assert "huge.gra" in msg and "2 GB" in msg

    # 読めるものと読めないものが混ざる → 読めたものだけ 1 履歴で置き、読めなかった名前と理由を出す
    errors.clear()
    _drop_on_canvas(window, [non_gra, valid, empty_gra], 90.0, 50.0)
    assert len(window.current_page.items) == 1
    assert window.current_page.items[0].name == "ok"
    assert len(errors) == 1
    assert "memo.txt" in errors[0][1] and "empty.gra" in errors[0][1]
    assert "ok.gra" not in errors[0][1]


def test_finish_editing_called_before_placing_gra(qapp, tmp_path: Path) -> None:
    gra = tmp_path / "data.gra"
    gra.write_bytes(b"gra-bytes")
    box = Box(id="b1", name="箱", kind="rect", x=10.0, y=10.0, w=20.0, h=15.0)
    text = Text(id="t1", name="文字", x=10.0, y=50.0, text=RichText(((Run("before"),),), "Arial", 10.0, "#111111"))
    window, _ = _make_window((box, text))

    # 1) 設定の欄の打ちかけ数が確定してから置かれる
    window.canvas_view.set_selected_ids(("b1",))
    width = window.inspector.findChild(QLineEdit, "itemWInput")
    width.setFocus()
    width.selectAll()
    QTest.keyClicks(width, "26")
    _drop_on_canvas(window, [gra], 80.0, 50.0)
    assert next(i for i in window.current_page.items if i.id == "b1").w == pytest.approx(26.0)
    assert any(isinstance(i, Graph) for i in window.current_page.items)

    # 2) 打っている途中の文字(日本語)が確定してから置かれる
    assert window.canvas_view.text_editor.start_existing("t1")
    _commit_ime(window, "残る文字")
    _drop_on_canvas(window, [gra], 90.0, 50.0)
    assert not window.canvas_view.is_editing_text
    saved_text = next(i for i in window.current_page.items if i.id == "t1")
    assert isinstance(saved_text, Text) and plain_text(saved_text.text) == "残る文字"

    # 3) 描きかけの 2 点以上の曲線が確定してから置かれる
    QTest.keyClick(window.canvas_view, Qt.Key.Key_P)
    vp = window.canvas_view.viewport()
    for x, y in ((30.0, 30.0), (60.0, 60.0)):
        pos = _vp_point(window, x, y)
        QTest.mouseClick(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.AltModifier, pos)
        QApplication.processEvents()
    assert len(window.canvas_view.overlay_layer.curve_draft_points) == 2
    _drop_on_canvas(window, [gra], 100.0, 50.0)
    assert any(isinstance(i, Curve) for i in window.current_page.items)
    assert sum(1 for i in window.current_page.items if isinstance(i, Graph)) == 3


def test_drop_never_tells_the_sender_to_delete_the_original(qapp, tmp_path: Path) -> None:
    """Shift を押して落とすと「移動」で来る。そのまま返すと、送り側が元の .gra を消すことがある。"""
    source = tmp_path / "a.gra"
    source.write_bytes(b"graphica-sample-data")
    window, _ = _make_window()
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(source))])
    both = Qt.DropAction.CopyAction | Qt.DropAction.MoveAction
    pos = QPointF(_vp_point(window, 60.0, 50.0))
    vp = window.canvas_view.viewport()
    shift = Qt.KeyboardModifier.ShiftModifier

    enter = QDragEnterEvent(pos.toPoint(), both, mime, Qt.MouseButton.LeftButton, shift)
    QApplication.sendEvent(vp, enter)
    assert enter.isAccepted() and enter.dropAction() == Qt.DropAction.CopyAction

    drop = QDropEvent(pos, both, mime, Qt.MouseButton.LeftButton, shift)
    assert drop.dropAction() == Qt.DropAction.MoveAction
    QApplication.sendEvent(vp, drop)
    assert drop.isAccepted() and drop.dropAction() == Qt.DropAction.CopyAction
    assert window.current_page.items == (), "送り側へ戻る前に読み込むと、その間ずっと相手が固まる"
    QApplication.processEvents()
    assert len(window.current_page.items) == 1

    only_move = QDragEnterEvent(pos.toPoint(), Qt.DropAction.MoveAction, mime, Qt.MouseButton.LeftButton, shift)
    QApplication.sendEvent(vp, only_move)
    assert not only_move.isAccepted()
