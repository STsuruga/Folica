"""AlignBar と MainWindow 連動のそろえる操作・基準・予告・FocusPolicy・はみ出しを検証する。"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox, QLineEdit

from folica.model.document import Box, Document, Graph, Page, Project, RichText, Run, Text
from folica.ui.main_window import MainWindow


def _vp_pt(window: MainWindow, x_mm: float, y_mm: float) -> QPoint:
    return window.canvas_view.viewportTransform().map(QPointF(x_mm, y_mm)).toPoint()


def _load_items(window: MainWindow, items: tuple, *, projects: dict | None = None) -> None:
    page = Page(id="p1", name="論文用", width=180.0, height=100.0, kind="paper", items=items)
    window._replace_document(Document(pages=(page,), projects=projects or {}), None)
    window.canvas_view.setFocus()
    QApplication.processEvents()


def _make_window() -> MainWindow:
    window = MainWindow(theme="light")
    window.resize(1280, 720)
    window.show()
    QApplication.processEvents()
    return window


def _hover_button(btn, event_type: QEvent.Type) -> None:
    QApplication.sendEvent(btn, QEvent(event_type))
    QApplication.processEvents()


def test_align_bar_states_checkboxes_layout_and_focus_policy(qapp) -> None:
    window = _make_window()
    bar = window.align_bar
    ov = window.canvas_view.overlay_layer

    # 何も選んでいないときは全 10 ボタンが押せず、TabFocus のみ
    assert len(bar.align_buttons) == 10
    for btn in bar.align_buttons.values():
        assert not btn.isEnabled()
        assert btn.focusPolicy() == Qt.FocusPolicy.TabFocus
    for cb in (bar.to_page_checkbox, bar.use_frames_checkbox):
        assert cb.focusPolicy() == Qt.FocusPolicy.TabFocus
    assert not bar.to_page
    assert bar.use_frames
    assert bar.hint_label.isVisible()
    assert not bar.basis_label.isVisible()
    assert not bar.to_page_checkbox.isVisible()
    assert not bar.use_frames_checkbox.isVisible()

    # グラフ(単独/まとまり内) + 箱 + 長い文字を用意
    proj = Project(id="j1", file_name="a.gra", data=b"g")
    g_solo = Graph(id="g1", name="グラフ A", x=10.0, y=10.0, w=60.0, h=40.0, project="j1")
    g_grp = Graph(id="g2", name="組G", x=80.0, y=10.0, w=40.0, h=30.0, project="j1", group="grp")
    b_grp = Box(id="b0", name="組B", kind="rect", x=130.0, y=10.0, w=20.0, h=20.0, group="grp")
    b1 = Box(id="b1", name="箱1", kind="rect", x=20.0, y=60.0, w=20.0, h=15.0)
    b2 = Box(id="b2", name="箱2", kind="rect", x=60.0, y=60.0, w=20.0, h=15.0)
    long_txt = Text(id="t1", name="長文", x=100.0, y=60.0, text=RichText(((Run("あいうえおかきくけこさしす"),),), "Arial", 8.0, "#111111"))
    _load_items(window, (g_solo, g_grp, b_grp, b1, b2, long_txt), projects={"j1": proj})

    # 単位 1: そろえる 6 個のみ有効、基準はページ、チェックボックスは非表示
    window.canvas_view.set_selected_ids(("b1",))
    for op in ("l", "c", "r", "t", "m", "b"):
        assert bar.align_buttons[op].isEnabled()
    for op in ("dh", "dv", "sw", "sh"):
        assert not bar.align_buttons[op].isEnabled()
    assert bar.basis_label.text() == "基準: シート"
    assert not bar.to_page_checkbox.isVisible()
    assert not bar.use_frames_checkbox.isVisible()
    assert ov.basis_rect is None

    # 単位 2(グラフあり): sw/sh 有効、間隔無効、基準札と橙枠表示、両チェック表示
    window.canvas_view.set_selected_ids(("g1", "b1"))
    assert bar.align_buttons["sw"].isEnabled() and bar.align_buttons["sh"].isEnabled()
    assert not bar.align_buttons["dh"].isEnabled() and not bar.align_buttons["dv"].isEnabled()
    assert bar.basis_label.text() == "基準: グラフ A(動かない)"
    assert ov.basis_rect is not None
    assert bar.to_page_checkbox.isVisible() and bar.use_frames_checkbox.isVisible()

    # 軸枠チェックを外してから、まとまり内グラフだけ選択(非表示)→再表示してもオフを覚えている
    bar.use_frames_checkbox.setChecked(False)
    assert not bar.use_frames
    window.canvas_view.set_selected_ids(("g2", "b0"))
    assert not bar.use_frames_checkbox.isVisible()
    window.canvas_view.set_selected_ids(("g1", "b1"))
    assert bar.use_frames_checkbox.isVisible()
    assert not bar.use_frames

    # ページに合わせるオン → 基準ページ・橙枠非表示
    bar.to_page_checkbox.setChecked(True)
    assert bar.basis_label.text() == "基準: シート"
    assert ov.basis_rect is None
    bar.to_page_checkbox.setChecked(False)

    # 単位 3(最長基準名 + 両チェック表示)でも 1280×720 で横にはみ出さない
    window.canvas_view.set_selected_ids(("t1", "g1", "b1"))
    QApplication.processEvents()
    for op in bar.align_buttons:
        assert bar.align_buttons[op].isEnabled()
    assert bar.basis_label.text().startswith("基準: あ") and "…" in bar.basis_label.text()
    rightmost_items = [*bar.align_buttons.values(), bar.basis_label, bar.to_page_checkbox, bar.use_frames_checkbox]
    for widget in rightmost_items:
        assert widget.isVisible()
        right = widget.mapTo(bar, QPoint(widget.width(), 0)).x()
        assert right <= bar.width(), (
            f"そろえる帯からはみ出しています: {widget.objectName() or type(widget).__name__} ({right} > {bar.width()})"
        )
    assert isinstance(bar.to_page_checkbox, QCheckBox)


def test_click_reselects_basis_ctrl_a_ctrl_d_and_hover_preview(qapp) -> None:
    window = _make_window()
    b1 = Box(id="b1", name="箱1", kind="rect", x=80.0, y=15.0, w=20.0, h=15.0)
    b2 = Box(id="b2", name="箱2", kind="rect", x=20.0, y=30.0, w=20.0, h=15.0)
    b_lock = Box(id="b3", name="固定箱", kind="rect", x=120.0, y=20.0, w=20.0, h=15.0, locked=True)
    _load_items(window, (b1, b2, b_lock))
    vp = window.canvas_view.viewport()
    ov = window.canvas_view.overlay_layer

    # Ctrl+A は左→上順（b2 → b1 → b3）
    QTest.keyClick(window.canvas_view, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    assert window.selected_ids == ("b2", "b1", "b3")
    assert window.align_bar.basis_label.text() == "基準: 箱2(動かない)"

    # 選んだものの 1 つ(ロック要素 b3)を動かさずクリック → b3 が基準になる
    QTest.mouseClick(vp, Qt.MouseButton.LeftButton, pos=_vp_pt(window, 130.0, 27.0))
    assert window.selected_ids == ("b3", "b2", "b1")
    assert window.align_bar.basis_label.text() == "基準: 固定箱(動かない)"
    assert ov.basis_rect is not None and ov.basis_rect.x == pytest.approx(120.0)

    # Shift クリックでは基準が替わらない（解除される）
    QTest.mouseClick(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier, _vp_pt(window, 90.0, 22.0))
    assert window.selected_ids == ("b3", "b2")
    assert window.align_bar.basis_label.text() == "基準: 固定箱(動かない)"

    # 3 px 超ドラッグでは基準が替わらない
    start = _vp_pt(window, 30.0, 37.0)
    end = QPoint(start.x() + 12, start.y())
    QTest.mousePress(vp, Qt.MouseButton.LeftButton, pos=start)
    QApplication.sendEvent(
        vp, QMouseEvent(QEvent.Type.MouseMove, QPointF(end), QPointF(end), QPointF(vp.mapToGlobal(end)),
                        Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier),
    )
    QTest.mouseRelease(vp, Qt.MouseButton.LeftButton, pos=end)
    QApplication.processEvents()
    assert window.selected_ids[0] == "b3"
    window.undo()

    # Ctrl+D 複製後も元の基準順（b3 → b2）が保たれる
    window.canvas_view.set_selected_ids(("b3", "b2"))
    QTest.keyClick(window.canvas_view, Qt.Key.Key_D, Qt.KeyboardModifier.ControlModifier)
    by_id = {i.id: i for i in window.current_page.items}
    assert by_id[window.selected_ids[0]].name == "固定箱"
    assert by_id[window.selected_ids[1]].name == "箱2"
    window.undo()

    # ホバーで予告が出て、離すと消え、document も履歴も変わらない
    window.canvas_view.set_selected_ids(("b1", "b2"))
    doc_before = window.document
    undo_before = window.history.can_undo
    left_btn = window.align_bar.align_buttons["l"]
    _hover_button(left_btn, QEvent.Type.Enter)
    assert ov.preview_targets and ov.preview_line is not None
    assert window.document == doc_before and window.history.can_undo == undo_before
    _hover_button(left_btn, QEvent.Type.Leave)
    assert ov.preview_targets == () and ov.preview_line is None

    # 押せないボタン(間隔 dh は単位 2 では無効)にホバーしても予告が出ない
    _hover_button(window.align_bar.align_buttons["dh"], QEvent.Type.Enter)
    assert ov.preview_targets == () and ov.preview_line is None


def test_align_click_undo_locked_noop_unresizable_toast_and_finish_editing(qapp) -> None:
    window = _make_window()
    b1 = Box(id="b1", name="箱1", kind="rect", x=10.0, y=10.0, w=40.0, h=30.0)
    b2 = Box(id="b2", name="箱2", kind="rect", x=60.0, y=25.0, w=20.0, h=10.0)
    b_lock = Box(id="b3", name="固定", kind="rect", x=90.0, y=50.0, w=20.0, h=10.0, locked=True)
    t1 = Text(id="t1", name="文字1", x=120.0, y=20.0, text=RichText(((Run("ABC"),),), "Arial", 8.0, "#111111"))
    _load_items(window, (b1, b2, b_lock, t1))

    # 選んで押したとき「まだ作っていません」が出ず、Undo 1 回で元に戻る
    doc0 = window.document
    window.canvas_view.set_selected_ids(("b1", "b2"))
    QTest.mouseClick(window.align_bar.align_buttons["l"], Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert not window.toast_label.isVisible()
    assert "まだ作っていません" not in window.status_message_label.text()
    assert window.current_page.items[1].x == pytest.approx(10.0)  # type: ignore[attr-defined]
    assert window.undo() is True
    assert window.document == doc0

    # 基準でない方が locked → 動かず履歴も増えない
    window.canvas_view.set_selected_ids(("b1", "b3"))
    QTest.mouseClick(window.align_bar.align_buttons["l"], Qt.MouseButton.LeftButton)
    assert window.document == doc0
    assert not window.history.can_undo

    # 幅・高さを変えられない相手だけ → 専用案内
    window.canvas_view.set_selected_ids(("b1", "t1"))
    QTest.mouseClick(window.align_bar.align_buttons["sw"], Qt.MouseButton.LeftButton)
    assert "幅を変えられるのは、グラフと四角と丸だけです" in window.toast_label.text()
    QTest.mouseClick(window.align_bar.align_buttons["sh"], Qt.MouseButton.LeftButton)
    assert "高さを変えられるのは、グラフと四角と丸だけです" in window.toast_label.text()

    # 右パネルの幅欄に打ちかけの値を入れたままそろえるボタンを押しても、値が確定して残る
    window.canvas_view.set_selected_ids(("b1", "b2"))
    box_sec = window.inspector._sections["box"]
    item_w = box_sec.findChild(QLineEdit, "itemWInput")
    assert item_w is not None and item_w.isVisible()
    item_w.setFocus()
    item_w.selectAll()
    QTest.keyClicks(item_w, "45")
    assert item_w.isModified()
    QTest.mouseClick(window.align_bar.align_buttons["r"], Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    nb1, nb2 = window.current_page.items[0], window.current_page.items[1]
    assert nb1.w == pytest.approx(45.0) and nb2.w == pytest.approx(45.0)  # type: ignore[attr-defined]
    assert nb2.x == pytest.approx(10.0)  # type: ignore[attr-defined]


def test_basis_mark_follows_drag_and_long_or_markup_name_keeps_window_size(qapp) -> None:
    window = _make_window()
    long_name = "とても長い測定ファイルの名前_" * 4
    b1 = Box(id="b1", name=long_name, kind="rect", x=20.0, y=20.0, w=30.0, h=20.0)
    b2 = Box(id="b2", name="<b>x</b> & y", kind="rect", x=90.0, y=50.0, w=30.0, h=20.0)
    _load_items(window, (b1, b2))
    ov = window.canvas_view.overlay_layer
    vp = window.canvas_view.viewport()

    # 引いている途中も、基準の印が絵に付いてくる。Esc でもとの場所に戻る
    window.canvas_view.set_selected_ids(("b1", "b2"))
    start, end = _vp_pt(window, 25.0, 25.0), _vp_pt(window, 38.0, 33.0)
    QTest.mousePress(vp, Qt.MouseButton.LeftButton, pos=start)
    QApplication.sendEvent(
        vp, QMouseEvent(QEvent.Type.MouseMove, QPointF(end), QPointF(vp.mapToGlobal(end)),
                        Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier),
    )
    shown = window.canvas_view._page.items[0]
    assert shown.x > 25.0
    assert ov.basis_rect is not None and (ov.basis_rect.x, ov.basis_rect.y) == (shown.x, shown.y)
    QTest.keyClick(window.canvas_view, Qt.Key.Key_Escape)
    assert ov.basis_rect is not None and ov.basis_rect.x == pytest.approx(20.0)
    QTest.mouseRelease(vp, Qt.MouseButton.LeftButton, pos=end)

    # 長い名前でも窓が広がらず、全部の名前は乗せると出る。記号の入った名前はそのまま出る
    QApplication.processEvents()
    assert window.minimumSizeHint().width() <= 1120
    assert window.width() == 1280
    assert "…" in window.align_bar.basis_label.text()
    assert long_name in window.align_bar.basis_label.toolTip()
    window.canvas_view.set_selected_ids(("b2", "b1"))
    assert window.align_bar.basis_label.textFormat() == Qt.TextFormat.PlainText
    assert window.align_bar.basis_label.text() == "基準: <b>x</b> & y(動かない)"


def test_align_bar_contents_fit_in_smallest_window(qapp) -> None:
    window = _make_window()
    bar = window.align_bar
    graph = Graph(id="g1", name="2026_測定_試料A_300K_長い名前", x=10.0, y=10.0, w=60.0, h=40.0, project="j1")
    box = Box(id="b1", name="箱1", kind="rect", x=100.0, y=60.0, w=20.0, h=15.0)
    _load_items(window, (graph, box), projects={"j1": Project(id="j1", file_name="a.gra", data=b"g")})
    window.canvas_view.set_selected_ids(("g1", "b1"))
    window.resize(1120, 640)
    QApplication.processEvents()
    assert window.width() == 1120
    for widget in (bar.basis_label, bar.to_page_checkbox, bar.use_frames_checkbox):
        assert widget.isVisible()
        assert widget.width() >= widget.minimumSizeHint().width()
        assert widget.mapTo(bar, QPoint(widget.width(), 0)).x() <= bar.width()
    assert bar.use_frames_checkbox.toolTip()

    # 広げると、もとの文字に戻る
    window.resize(1600, 800)
    QApplication.processEvents()
    assert bar.to_page_checkbox.text() == "シートに合わせる"
    assert bar.use_frames_checkbox.text() == "グラフは軸の枠でそろえる"
