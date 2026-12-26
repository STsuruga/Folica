"""T10 後半: 重ね順タブ・200個差分更新・名前変更・D&D・Ctrl+]/[・鍵・隠す・まとまり・明暗配色を検証する。"""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QBuffer, QEvent, QIODevice, QMimeData, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QDragEnterEvent, QDragMoveEvent, QDropEvent, QImage, QInputMethodEvent, QKeyEvent, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QApplication, QPushButton

from folica.model.document import Arrow, Box, Curve, Document, Graph, Page, Project, RichText, Run, Text
from folica.model.edit import move_items, update_item
from folica.model.geometry import curve_segments, eval_cubic
from folica.model.storage import load_document
from folica.render.base import GraphRenderer, RenderRequest, RenderResult
from folica.ui.icons import render_icon_pixmap
from folica.ui.inspector.sections import ItemSection
from folica.ui.layers import LAYER_MIME_TYPE
from folica.ui.main_window import MainWindow

CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
ALT = Qt.KeyboardModifier.AltModifier
NO_MOD = Qt.KeyboardModifier.NoModifier


def _tiny_png(color_hex: str = "#1166AA") -> bytes:
    img = QImage(8, 8, QImage.Format.Format_ARGB32)
    img.fill(QColor(color_hex))
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    assert img.save(buf, "PNG")
    buf.close()
    return bytes(buf.data())


class StubRenderer(GraphRenderer):
    def __init__(self) -> None:
        super().__init__()
        self.requests: list[RenderRequest] = []

    def request(self, request: RenderRequest) -> None:
        self.requests.append(request)

    def deliver(self, request: RenderRequest, *, color: str = "#2266AA") -> None:
        self.rendered.emit(RenderResult(request=request, image=_tiny_png(color), pdf=None, frames=((10.0, 3.0, 40.0, 30.0),)))


def _make_window(
    items: tuple = (),
    *,
    projects: dict[str, Project] | None = None,
    extra_pages: tuple[Page, ...] = (),
    theme: str = "light",
    open_layers_tab: bool = True,
) -> tuple[MainWindow, StubRenderer]:
    stub = StubRenderer()
    page = Page(id="p1", name="論文用", width=180.0, height=100.0, kind="paper", items=items)
    window = MainWindow(theme=theme, renderer=stub)  # type: ignore[arg-type]
    window.resize(1280, 720)
    window._replace_document(Document(pages=(page, *extra_pages), projects=projects or {}), None)
    window.show()
    if open_layers_tab:
        tab = window.inspector.findChild(QPushButton, "inspectorTabLayers")
        assert tab is not None
        QTest.mouseClick(tab, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    return window, stub


def _by_id(window: MainWindow, item_id: str):
    return next(i for i in window.current_page.items if i.id == item_id)


def _vp_point(window: MainWindow, x_mm: float, y_mm: float) -> QPoint:
    return window.canvas_view.viewportTransform().map(QPointF(x_mm, y_mm)).toPoint()


def _send_mouse(
    window: MainWindow,
    event_type: QEvent.Type,
    pos_px: QPoint,
    *,
    button: Qt.MouseButton = Qt.MouseButton.LeftButton,
    buttons: Qt.MouseButton = Qt.MouseButton.LeftButton,
    modifiers: Qt.KeyboardModifier = NO_MOD,
) -> None:
    vp = window.canvas_view.viewport()
    local_pos = QPointF(pos_px)
    global_pos = QPointF(vp.mapToGlobal(pos_px))
    event = QMouseEvent(event_type, local_pos, local_pos, global_pos, button, buttons, modifiers)
    QApplication.sendEvent(vp, event)
    QApplication.processEvents()


def _drag_canvas(window: MainWindow, start_px: QPoint, end_px: QPoint, *, modifiers: Qt.KeyboardModifier = ALT) -> None:
    _send_mouse(window, QEvent.Type.MouseButtonPress, start_px, modifiers=modifiers)
    mid = QPoint((start_px.x() + end_px.x()) // 2, (start_px.y() + end_px.y()) // 2)
    _send_mouse(window, QEvent.Type.MouseMove, mid, button=Qt.MouseButton.NoButton, modifiers=modifiers)
    _send_mouse(window, QEvent.Type.MouseMove, end_px, button=Qt.MouseButton.NoButton, modifiers=modifiers)
    _send_mouse(window, QEvent.Type.MouseButtonRelease, end_px, buttons=Qt.MouseButton.NoButton, modifiers=modifiers)


def _drop_layer(window: MainWindow, dragged_id: str, y_px: float) -> None:
    lw = window.inspector.layers_panel.list_widget
    pos = QPointF(20.0, y_px)
    mime = QMimeData()
    mime.setData(LAYER_MIME_TYPE, dragged_id.encode("utf-8"))
    enter = QDragEnterEvent(pos.toPoint(), Qt.DropAction.MoveAction, mime, Qt.MouseButton.LeftButton, NO_MOD)
    QApplication.sendEvent(lw, enter)
    assert enter.isAccepted()
    drop = QDropEvent(pos, Qt.DropAction.MoveAction, mime, Qt.MouseButton.LeftButton, NO_MOD)
    QApplication.sendEvent(lw, drop)
    assert drop.isAccepted()
    QApplication.processEvents()


def _commit_ime(widget, text: str) -> None:
    ev = QInputMethodEvent()
    ev.setCommitString(text)
    QApplication.sendEvent(widget, ev)
    QApplication.processEvents()


def test_200_items_incremental_update_preserves_scroll_and_active_rename(qapp) -> None:
    proj = Project(id="j1", file_name="s.gra", data=b"g")
    items = [Box(id=f"b{i}", name=f"箱{i}", kind="rect", x=(i % 10) * 15.0, y=(i // 10) * 4.0, w=10.0, h=3.0) for i in range(199)]
    items.append(Graph(id="g_last", name="グラフ", x=10.0, y=10.0, w=50.0, h=40.0, project="j1"))
    window, stub = _make_window(tuple(items), projects={"j1": proj})
    panel = window.inspector.layers_panel

    assert len(panel.ordered_ids()) == 200
    assert panel.ordered_ids()[0] == "g_last"  # 最前面が一番上
    assert panel.ordered_ids()[-1] == "b0"

    # スクロール位置を途中へ動かして、b50 の行オブジェクトを覚えておく
    vbar = panel.scroll_area.verticalScrollBar()
    vbar.setValue(min(vbar.maximum(), 600))
    QApplication.processEvents()
    saved_scroll = vbar.value()
    assert saved_scroll > 0
    row50 = panel.row_for("b50")
    assert row50 is not None

    # 1 つ動かしても変更行は 0 件・行インスタンスもスクロール位置も維持される
    window.apply_document(move_items(window.document, "p1", ("b10",), 5.0, 2.0))
    assert panel.last_updated_count == 0
    assert panel.row_for("b50") is row50
    assert vbar.value() == saved_scroll

    # 1 つだけ隠すと変わった 1 行だけ更新され、スクロール位置も保たれる
    window.apply_document(update_item(window.document, "p1", "b10", hidden=True))
    assert panel.last_updated_count == 1
    assert panel.row_for("b50") is row50
    assert vbar.value() == saved_scroll

    # 名前編集中にグラフの絵が非同期で届いたり他要素が変わっても、入力欄が消えない
    assert panel.start_rename("b50")
    assert row50.rename_edit is not None
    QTest.keyClicks(row50.rename_edit, "typing")
    stub.deliver(stub.requests[0])
    window.apply_document(move_items(window.document, "p1", ("b10",), 2.0, 0.0))
    QApplication.processEvents()
    assert row50.is_renaming and row50.rename_edit is not None
    assert row50.rename_edit.text() == "typing"


def test_inline_rename_enter_esc_empty_ime_text_blocked_and_finish_editing(qapp, tmp_path: Path, monkeypatch) -> None:
    b1 = Box(id="b1", name="箱A", kind="rect", x=10.0, y=10.0, w=20.0, h=15.0)
    t1 = Text(id="t1", name="文字", x=50.0, y=10.0, text=RichText(((Run("hello"),),), "Arial", 8.0, "#111111"))
    p2 = Page(id="p2", name="2枚目", width=180.0, height=100.0)
    window, _ = _make_window((b1, t1), extra_pages=(p2,))
    panel = window.inspector.layers_panel

    # 文字の行はダブルクリックでも名前変更にならない
    row_t = panel.row_for("t1")
    assert row_t is not None and row_t.name_label.text() == "hello"
    QTest.mouseDClick(row_t, Qt.MouseButton.LeftButton, pos=QPoint(40, 16))
    QApplication.processEvents()
    assert not row_t.is_renaming

    # 箱の行をダブルクリックして Enter で確定 → 履歴 +1、Undo で完全復帰
    row_b = panel.row_for("b1")
    assert row_b is not None
    doc0 = window.document
    QTest.mouseDClick(row_b, Qt.MouseButton.LeftButton, pos=QPoint(40, 16))
    QApplication.processEvents()
    assert row_b.is_renaming and row_b.rename_edit is not None
    QTest.keyClicks(row_b.rename_edit, "Box1")
    QTest.keyClick(row_b.rename_edit, Qt.Key.Key_Return)
    QApplication.processEvents()
    assert not row_b.is_renaming
    assert _by_id(window, "b1").name == "Box1"
    assert len(window.history._undo_stack) == 1
    assert window.undo() and window.document == doc0

    # Esc はやめる(変更なし・履歴不増)
    assert panel.start_rename("b1") and row_b.rename_edit is not None
    QTest.keyClicks(row_b.rename_edit, "CancelMe")
    QTest.keyClick(row_b.rename_edit, Qt.Key.Key_Escape)
    QApplication.processEvents()
    assert not row_b.is_renaming and window.document == doc0 and not window.history.can_undo

    # 空の名前は元に戻す(変更なし・履歴不増)
    assert panel.start_rename("b1") and row_b.rename_edit is not None
    QTest.keyClicks(row_b.rename_edit, "   ")
    QTest.keyClick(row_b.rename_edit, Qt.Key.Key_Return)
    QApplication.processEvents()
    assert _by_id(window, "b1").name == "箱A" and window.document == doc0 and not window.history.can_undo

    # 日本語変換中の Enter では確定せず、変換確定後の Enter で確定する
    assert panel.start_rename("b1") and row_b.rename_edit is not None
    edit = row_b.rename_edit
    QApplication.sendEvent(edit, QInputMethodEvent("かな", []))
    QApplication.processEvents()
    QTest.keyClick(edit, Qt.Key.Key_Return)
    QApplication.processEvents()
    assert row_b.is_renaming  # 変換中なので確定していない
    _commit_ime(edit, "試料箱")
    QTest.keyClick(edit, Qt.Key.Key_Return)
    QApplication.processEvents()
    assert not row_b.is_renaming and _by_id(window, "b1").name == "試料箱"

    # finish_editing() が保存・閉じる・ページ替え・元に戻すの前に確定する
    assert panel.start_rename("b1") and row_b.rename_edit is not None
    _commit_ime(row_b.rename_edit, "保存名")
    save_path = tmp_path / "renamed.folica"
    assert window.save_file_as(save_path)
    assert load_document(save_path).pages[0].items[0].name == "保存名"

    asked: list[str] = []
    monkeypatch.setattr(window, "_ask_unsaved_choice", lambda: (asked.append("asked") or "cancel"))
    assert panel.start_rename("b1") and row_b.rename_edit is not None
    _commit_ime(row_b.rename_edit, "閉じ名")
    assert window.confirm_discard_or_save() is False
    assert asked == ["asked"] and _by_id(window, "b1").name == "閉じ名"

    assert panel.start_rename("b1") and row_b.rename_edit is not None
    _commit_ime(row_b.rename_edit, "頁替名")
    assert window.select_page("p2")
    assert window.document.pages[0].items[0].name == "頁替名"

    assert window.select_page("p1")
    row_b = panel.row_for("b1")
    assert row_b is not None and panel.start_rename("b1") and row_b.rename_edit is not None
    _commit_ime(row_b.rename_edit, "戻す前名")
    assert window.undo()  # 先に "戻す前名" が確定し、直後の undo で "頁替名" へ戻り、redo で "戻す前名" が戻る
    assert _by_id(window, "b1").name == "頁替名"
    assert window.redo()
    assert _by_id(window, "b1").name == "戻す前名"


def test_drag_drop_ctrl_brackets_jis_and_preserve_selection_arrows_and_graph(qapp) -> None:
    proj = Project(id="j1", file_name="s.gra", data=b"g")
    g1 = Graph(id="g1", name="グラフ", x=10.0, y=10.0, w=50.0, h=40.0, project="j1")
    b1 = Box(id="b1", name="組1", kind="rect", x=70.0, y=10.0, w=20.0, h=15.0, group="G")
    b2 = Box(id="b2", name="組2", kind="rect", x=100.0, y=10.0, w=20.0, h=15.0, group="G")
    ar = Arrow(id="a1", name="矢印", x1=90.0, y1=17.5, x2=100.0, y2=17.5, from_id="b1", to_id="b2")
    hid = Box(id="h1", name="隠箱", kind="rect", x=10.0, y=70.0, w=20.0, h=10.0, hidden=True)
    # 奥→手前: g1, b1(G), b2(G), a1, h1
    # UI 上→下: h1, a1, b2, b1, g1
    window, stub = _make_window((g1, b1, b2, ar, hid), projects={"j1": proj})
    stub.deliver(stub.requests[0])
    req_count_after_render = len(stub.requests)
    panel = window.inspector.layers_panel

    window.canvas_view.set_selected_ids(("g1",))
    doc0 = window.document

    # 1) D&D: b1(まとまり G)を最前面(y=2)へドロップ → まとまり全体が中の順(b1 奥, b2 手前)のまま動く
    _drop_layer(window, "b1", 2.0)
    assert [i.id for i in window.current_page.items] == ["g1", "a1", "h1", "b1", "b2"]
    assert window.selected_ids == ("g1",)
    assert len(stub.requests) == req_count_after_render  # 絵を頼み直さない
    a1_after = _by_id(window, "a1")
    assert isinstance(a1_after, Arrow) and (a1_after.from_id, a1_after.to_id) == ("b1", "b2")
    assert len(window.history._undo_stack) == 1
    assert window.undo() and window.document == doc0

    # 2) D&D: a1 を b2 と b1 の間へ落としても G の間に割り込まない
    row_b2 = panel.row_for("b2")
    row_b1 = panel.row_for("b1")
    assert row_b2 is not None and row_b1 is not None
    between_y = (row_b2.geometry().bottom() + row_b1.geometry().top()) / 2.0
    _drop_layer(window, "a1", between_y)
    order_no_split = [i.id for i in window.current_page.items]
    assert abs(order_no_split.index("b1") - order_no_split.index("b2")) == 1
    assert window.undo() and window.document == doc0

    # 3) 元と同じ場所へドロップしても履歴を増やさない
    row_h1 = panel.row_for("h1")
    assert row_h1 is not None
    _drop_layer(window, "h1", float(row_h1.geometry().top()))
    assert window.document == doc0 and not window.history.can_undo

    # 4) Ctrl+] / Ctrl+[ (通常キーと JIS の nativeVirtualKey / 「」 の両方) + 端での no-op とボタン無効
    window.canvas_view.set_selected_ids(("g1",))
    assert panel.forward_button.isEnabled() and not panel.backward_button.isEnabled()
    # 最背面で Ctrl+[ → 何もしない・履歴不増
    QTest.keyClick(window.canvas_view, Qt.Key.Key_BracketLeft, CTRL)
    assert window.document == doc0 and not window.history.can_undo

    # Ctrl+] でまとまり G を丸ごと 1 歩で飛び越える
    QTest.keyClick(window.canvas_view, Qt.Key.Key_BracketRight, CTRL)
    assert [i.id for i in window.current_page.items] == ["b1", "b2", "g1", "a1", "h1"]
    assert len(stub.requests) == req_count_after_render

    # JIS 相当のキーイベント(text="」", VK_OEM_6=0xDD / text="「", VK_OEM_4=0xDB)でも動く
    jis_fwd = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_unknown, CTRL, 0, 0xDD, 0, "」")
    QApplication.sendEvent(window.canvas_view, jis_fwd)
    QApplication.processEvents()
    assert [i.id for i in window.current_page.items] == ["b1", "b2", "a1", "g1", "h1"]

    jis_bwd = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_unknown, CTRL, 0, 0xDB, 0, "「")
    QApplication.sendEvent(window.canvas_view, jis_bwd)
    QApplication.processEvents()
    assert [i.id for i in window.current_page.items] == ["b1", "b2", "g1", "a1", "h1"]

    # 最前面まで進めると forward_button が無効になり、Ctrl+] も履歴を増やさない
    QTest.keyClick(window.canvas_view, Qt.Key.Key_BracketRight, CTRL)
    QTest.keyClick(window.canvas_view, Qt.Key.Key_BracketRight, CTRL)
    assert [i.id for i in window.current_page.items][-1] == "g1"
    assert not panel.forward_button.isEnabled() and panel.backward_button.isEnabled()
    undo_at_top = len(window.history._undo_stack)
    QTest.keyClick(window.canvas_view, Qt.Key.Key_BracketRight, CTRL)
    assert len(window.history._undo_stack) == undo_at_top


def test_bidirectional_selection_group_direct_basis_ctrl_shift_and_hidden_row(qapp) -> None:
    b1 = Box(id="b1", name="箱1", kind="rect", x=10.0, y=10.0, w=20.0, h=15.0, group="G")
    b2 = Box(id="b2", name="箱2", kind="rect", x=40.0, y=10.0, w=20.0, h=15.0, group="G")
    b3 = Box(id="b3", name="箱3", kind="rect", x=80.0, y=10.0, w=20.0, h=15.0)
    hid = Box(id="bh", name="隠箱", kind="rect", x=120.0, y=10.0, w=20.0, h=15.0, hidden=True)
    window, _ = _make_window((b1, b2, b3, hid))
    panel = window.inspector.layers_panel

    # 選択道具でまとまりの 1 行を押すとまとまり全体が選ばれる
    row_b1, row_b2, row_b3, row_bh = (panel.row_for(k) for k in ("b1", "b2", "b3", "bh"))
    assert row_b1 and row_b2 and row_b3 and row_bh
    QTest.mouseClick(row_b1, Qt.MouseButton.LeftButton, pos=QPoint(40, 16))
    assert set(window.selected_ids) == {"b1", "b2"}
    assert row_b1.property("selected") is True and row_b2.property("selected") is True

    # Ctrl+クリックで b3 を足し、b3 をもう一度押すと b3 が基準(先頭)になる
    QTest.mouseClick(row_b3, Qt.MouseButton.LeftButton, CTRL, QPoint(40, 16))
    assert window.selected_ids == ("b1", "b2", "b3")
    QTest.mouseClick(row_b3, Qt.MouseButton.LeftButton, NO_MOD, QPoint(40, 16))
    assert window.selected_ids[0] == "b3"
    assert window.align_bar.basis_label.text() == "基準: 箱3(動かない)"

    # ダイレクト選択ではまとまりを広げず 1 つだけ選ばれる
    window.canvas_view.clear_selection()
    window.set_active_tool("direct")
    QTest.mouseClick(row_b2, Qt.MouseButton.LeftButton, NO_MOD, QPoint(40, 16))
    assert window.selected_ids == ("b2",)

    # Shift+クリックで範囲選択(隠した行はキャンバス選択に入らない)
    QTest.mouseClick(row_b3, Qt.MouseButton.LeftButton, SHIFT, QPoint(40, 16))
    assert set(window.selected_ids) == {"b2", "b3"}

    # 隠した行を押してもキャンバスでは選ばれない
    QTest.mouseClick(row_bh, Qt.MouseButton.LeftButton, NO_MOD, QPoint(40, 16))
    assert window.selected_ids == ()
    assert row_bh.property("selected") is True

    # ページ側で選ぶと一覧の行も選ばれる
    window.set_active_tool("select")
    window.canvas_view.set_selected_ids(("b3",))
    assert row_b3.property("selected") is True and row_bh.property("selected") is False


def test_lock_blocks_all_editing_allows_duplicate_unlocked_and_always_unlockable(qapp) -> None:
    b_lock = Box(id="bl", name="鍵箱", kind="rect", x=20.0, y=20.0, w=30.0, h=20.0, locked=True)
    b_free = Box(id="bf", name="自由箱", kind="rect", x=80.0, y=20.0, w=20.0, h=15.0)
    ar_lock = Arrow(id="al", name="鍵矢印", x1=20.0, y1=55.0, x2=60.0, y2=55.0, locked=True)
    cv_lock = Curve(id="cl", name="鍵曲線", points=((90.0, 50.0), (115.0, 75.0), (140.0, 50.0)), locked=True)
    tx_lock = Text(id="tl", name="文字", x=20.0, y=75.0, text=RichText(((Run("ABC"),),), "Arial", 10.0, "#111111"), locked=True)
    g1 = Box(id="g1", name="組1", kind="rect", x=120.0, y=15.0, w=18.0, h=12.0, group="G")
    g2 = Box(id="g2", name="組2", kind="rect", x=145.0, y=15.0, w=18.0, h=12.0, group="G", locked=True)
    window, _ = _make_window((b_lock, b_free, ar_lock, cv_lock, tx_lock, g1, g2))
    view = window.canvas_view
    panel = window.inspector.layers_panel

    # 1) 鍵付き箱: 引く・矢印キー・リサイズハンドルなし・設定欄の位置大きさ無効・文字編集不可
    doc0 = window.document
    view.set_selected_ids(("bl",))
    assert view.overlay_layer.handle_positions == {}
    _drag_canvas(window, _vp_point(window, 35.0, 30.0), _vp_point(window, 60.0, 40.0))
    QTest.keyClick(view, Qt.Key.Key_Right)
    assert window.document == doc0 and not window.history.can_undo

    props_tab = window.inspector.findChild(QPushButton, "inspectorTabProps")
    layers_tab = window.inspector.findChild(QPushButton, "inspectorTabLayers")
    assert props_tab and layers_tab
    QTest.mouseClick(props_tab, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    sec = window.inspector._sections[window.inspector._active_kind]
    assert isinstance(sec, ItemSection) and sec._pos_card and sec._size_card
    assert not sec._pos_card.isEnabled() and not sec._size_card.isEnabled()

    # 2) 鍵付き矢印: 端点ハンドルなし・ドラッグ不可
    view.set_selected_ids(("al",))
    assert view.overlay_layer.arrow_handle_positions == {}
    _drag_canvas(window, _vp_point(window, 60.0, 55.0), _vp_point(window, 75.0, 70.0))
    assert window.document == doc0

    # 3) 鍵付き曲線(ダイレクト選択): 点ハンドルなし・点移動/追加/削除すべて不可
    window.set_active_tool("direct")
    view.set_selected_ids(("cl",))
    assert view.overlay_layer.curve_point_positions == ()
    _drag_canvas(window, _vp_point(window, 115.0, 75.0), _vp_point(window, 115.0, 90.0))
    on_curve = eval_cubic(*curve_segments(cv_lock.points, False)[0], 0.5)
    QTest.mouseDClick(view.viewport(), Qt.MouseButton.LeftButton, pos=_vp_point(window, *on_curve))
    assert view.selected_ids == ("cl",), "線の上を押していないと、足せないことの確かめにならない"
    QTest.keyClick(view, Qt.Key.Key_Delete)
    assert window.document == doc0
    assert "動かないようにしたものは消していません" in window.toast_label.text()

    # 4) 鍵付き文字: ダブルクリックもそのまま文字キー入力も編集に入らない
    window.set_active_tool("select")
    view.set_selected_ids(("tl",))
    QTest.mouseDClick(view.viewport(), Qt.MouseButton.LeftButton, pos=_vp_point(window, 24.0, 78.0))
    QTest.keyClicks(view, "xyz")
    assert not view.is_editing_text
    assert window.document == doc0

    # 5) まとまりの 1 つに鍵がある G: まとまり全体が動かない・そろえるも動かない
    view.set_selected_ids(("g1", "g2"))
    _drag_canvas(window, _vp_point(window, 129.0, 21.0), _vp_point(window, 129.0, 45.0))
    QTest.keyClick(view, Qt.Key.Key_Down)
    assert window.document == doc0
    view.set_selected_ids(("bf", "g1", "g2"))
    assert not window.arrange.run("l")
    assert window.document == doc0

    # 6) Delete: 自由箱だけ消え、鍵付き箱は残り、案内が出る(履歴 +1、Undo で完全復帰)
    view.set_selected_ids(("bf", "bl"))
    QTest.keyClick(view, Qt.Key.Key_Delete)
    assert all(i.id != "bf" for i in window.current_page.items)
    assert any(i.id == "bl" for i in window.current_page.items)
    assert "動かないようにしたものは消していません" in window.toast_label.text()
    assert len(window.history._undo_stack) == 1
    assert window.undo() and window.document == doc0

    # 7) 複製(Ctrl+D)は鍵付きでもでき、複製には鍵が掛からない
    view.set_selected_ids(("bl",))
    QTest.keyClick(view, Qt.Key.Key_D, CTRL)
    assert len(window.selected_ids) == 1
    copied = _by_id(window, window.selected_ids[0])
    assert copied.id != "bl" and copied.locked is False
    assert window.undo() and window.document == doc0

    # 8) 重ね順の鍵ボタンはいつでも押せて、まとまり全体の鍵を外せる(設定欄も連動)
    QTest.mouseClick(layers_tab, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    row_g1 = panel.row_for("g1")
    assert row_g1 is not None and row_g1.lock_button.isEnabled()
    assert row_g1.lock_button.property("iconName") == "lock"
    QTest.mouseClick(row_g1.lock_button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert _by_id(window, "g1").locked is False and _by_id(window, "g2").locked is False
    assert row_g1.lock_button.property("iconName") == "lock-open"
    assert window.undo() and window.document == doc0


def test_hidden_group_move_graph_unhide_arrow_delete_and_hide_all(qapp) -> None:
    proj = Project(id="j1", file_name="s.gra", data=b"g")
    g1 = Graph(id="g1", name="グラフ", x=10.0, y=10.0, w=45.0, h=35.0, project="j1")
    m1 = Box(id="m1", name="組見", kind="rect", x=70.0, y=20.0, w=20.0, h=15.0, group="G")
    m2 = Box(id="m2", name="組隠", kind="rect", x=100.0, y=30.0, w=20.0, h=15.0, group="G")
    ar = Arrow(id="a1", name="接続矢印", x1=90.0, y1=27.5, x2=100.0, y2=37.5, from_id="m1", to_id="m2")
    window, stub = _make_window((g1, m1, m2, ar), projects={"j1": proj})
    panel = window.inspector.layers_panel
    view = window.canvas_view
    stub.deliver(stub.requests[0])

    # 1) m2 を目で隠す → 選択から外れ、接続矢印があっても落ちず、Undo 1 回で戻る
    view.set_selected_ids(("m1", "m2"))
    doc_before_hide = window.document
    row_m2 = panel.row_for("m2")
    assert row_m2 is not None
    QTest.mouseClick(row_m2.eye_button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert _by_id(window, "m2").hidden is True
    assert window.selected_ids == ("m1",)
    assert row_m2.eye_button.property("iconName") == "eye-off"
    assert window.undo() and window.document == doc_before_hide
    assert window.redo()

    # 2) まとまりをドラッグ・矢印キーで動かすと隠れた m2 も同じだけ動き、Undo 1 回で両方戻る
    doc_hid = window.document
    view.set_selected_ids(("m1",))
    _drag_canvas(window, _vp_point(window, 80.0, 27.0), _vp_point(window, 95.0, 37.0))
    dx = _by_id(window, "m1").x - 70.0
    dy = _by_id(window, "m1").y - 20.0
    assert dx > 5.0 and dy > 3.0
    assert _by_id(window, "m2").x == pytest.approx(100.0 + dx, abs=1e-6)
    assert _by_id(window, "m2").y == pytest.approx(30.0 + dy, abs=1e-6)
    assert window.undo() and window.document == doc_hid

    QTest.keyClick(view, Qt.Key.Key_Right, SHIFT)
    assert _by_id(window, "m1").x == pytest.approx(75.0)
    assert _by_id(window, "m2").x == pytest.approx(105.0)
    assert window.undo() and window.document == doc_hid

    # 3) 複製と Delete は見えている m1 だけ。隠れた m2 は残り、1 つになったまとまりは解消される
    view.set_selected_ids(("m1",))
    QTest.keyClick(view, Qt.Key.Key_D, CTRL)
    assert len(window.selected_ids) == 1
    assert _by_id(window, window.selected_ids[0]).group is None
    assert window.undo() and window.document == doc_hid

    view.set_selected_ids(("m1",))
    QTest.keyClick(view, Qt.Key.Key_Delete)
    assert all(i.id != "m1" for i in window.current_page.items)
    assert _by_id(window, "m2").hidden is True and _by_id(window, "m2").group is None
    assert window.undo() and window.document == doc_hid

    # 4) グラフを隠して戻すとキャッシュから即復活(追加依頼 0)。キャッシュが空でも、保存用の絵から出す。それも無ければ頼み直す
    row_g1 = panel.row_for("g1")
    assert row_g1 is not None
    req_before = len(stub.requests)
    QTest.mouseClick(row_g1.eye_button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert _by_id(window, "g1").hidden is True
    QTest.mouseClick(row_g1.eye_button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert _by_id(window, "g1").hidden is False
    assert len(stub.requests) == req_before
    vis = window.graph_controller.visual_for("g1")
    assert vis is not None and vis.image is not None

    # キャッシュを空にして隠し→表示すると頼み直す
    QTest.mouseClick(row_g1.eye_button, Qt.MouseButton.LeftButton)
    window.graph_controller.cache.clear()
    window.graph_controller._kept.clear()
    QTest.mouseClick(row_g1.eye_button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert len(stub.requests) == req_before + 1
    stub.deliver(stub.requests[-1])
    vis2 = window.graph_controller.visual_for("g1")
    assert vis2 is not None and vis2.image is not None

    # 5) ページの全部を隠しても落ちない(設定欄・そろえる帯も整合)
    for iid in ("g1", "m1", "a1"):
        row = panel.row_for(iid)
        assert row is not None
        QTest.mouseClick(row.eye_button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert all(i.hidden for i in window.current_page.items)
    assert window.selected_ids == ()
    assert window.inspector._active_kind == "page"
    assert window.align_bar.hint_label.isVisible()


def test_eye_lock_shapes_differ_and_themes_and_focus_policy(qapp) -> None:
    # 色が同じでも目(eye vs eye-off)・鍵(lock vs lock-open)の形が違うことを画素で確認
    assert render_icon_pixmap("eye", 16, "#111111", 1.0).toImage() != render_icon_pixmap("eye-off", 16, "#111111", 1.0).toImage()
    assert render_icon_pixmap("lock", 16, "#111111", 1.0).toImage() != render_icon_pixmap("lock-open", 16, "#111111", 1.0).toImage()

    b1 = Box(id="b1", name="箱1", kind="rect", x=10.0, y=10.0, w=20.0, h=15.0)
    b2 = Box(id="b2", name="箱2", kind="rect", x=40.0, y=10.0, w=20.0, h=15.0, locked=True, hidden=True)
    window, _ = _make_window((b1, b2), theme="light")
    for btn in window.inspector.findChildren(QAbstractButton):
        assert btn.focusPolicy() == Qt.FocusPolicy.TabFocus

    # 暗い配色と明るい配色の両方でエラーなく切り替わる
    window.set_theme("dark")
    QApplication.processEvents()
    window.set_theme("light")
    QApplication.processEvents()
    assert window.inspector.layers_panel.row_for("b1") is not None


def test_dragging_a_row_to_the_edge_scrolls_a_long_list(qapp) -> None:
    items = tuple(Box(id=f"b{i}", name=f"箱{i}", kind="rect", x=1.0 * i, y=5.0, w=5.0, h=5.0) for i in range(60))
    window, _ = _make_window(items)
    panel = window.inspector.layers_panel
    bar, lw = panel.scroll_area.verticalScrollBar(), panel.list_widget
    assert bar.value() == 0 and bar.maximum() > 0

    mime = QMimeData()
    mime.setData(LAYER_MIME_TYPE, b"b59")
    move, left = Qt.DropAction.MoveAction, Qt.MouseButton.LeftButton
    QApplication.sendEvent(lw, QDragEnterEvent(QPoint(50, 10), move, mime, left, NO_MOD))
    for _ in range(3):
        before = bar.value()
        bottom = bar.value() + panel.scroll_area.viewport().height() - 4
        QApplication.sendEvent(lw, QDragMoveEvent(QPoint(50, bottom), move, mime, left, NO_MOD))
        assert bar.value() > before
    assert window.current_page.items == items
