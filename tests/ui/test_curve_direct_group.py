"""T9 の曲線描画・ダイレクト選択・点編集・まとめる/ばらす・文字編集中切替を検証する。"""

from __future__ import annotations

import math
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QInputMethodEvent, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox, QGraphicsRectItem, QLineEdit, QPushButton, QToolButton

from folica.model.document import Arrow, Box, Curve, Document, Graph, Page, Project, RichText, Run, Stroke, Text
from folica.model.geometry import curve_has_nonzero_span
from folica.model.richtext import plain_text
from folica.model.storage import load_document
from folica.ui.canvas.items import hit_test_item
from folica.ui.main_window import MainWindow

SHIFT = Qt.KeyboardModifier.ShiftModifier
ALT = Qt.KeyboardModifier.AltModifier
CTRL = Qt.KeyboardModifier.ControlModifier
NO_MOD = Qt.KeyboardModifier.NoModifier


def _vp_point(window: MainWindow, x_mm: float, y_mm: float) -> QPoint:
    return window.canvas_view.viewportTransform().map(QPointF(x_mm, y_mm)).toPoint()


def _make_window(items: tuple = (), *, projects: dict | None = None, extra_pages: tuple[Page, ...] = ()) -> MainWindow:
    page = Page(id="p1", name="論文用", width=180.0, height=100.0, kind="paper", items=items)
    window = MainWindow(theme="light")
    window.resize(1280, 720)
    window._replace_document(Document(pages=(page, *extra_pages), projects=projects or {}), None)
    window.show()
    window.canvas_view.setFocus()
    QApplication.processEvents()
    return window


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


def _click_mm(window: MainWindow, x_mm: float, y_mm: float, *, modifiers: Qt.KeyboardModifier = NO_MOD) -> None:
    pos = _vp_point(window, x_mm, y_mm)
    _send_mouse(window, QEvent.Type.MouseButtonPress, pos, modifiers=modifiers)
    _send_mouse(window, QEvent.Type.MouseButtonRelease, pos, buttons=Qt.MouseButton.NoButton, modifiers=modifiers)


def _drag(
    window: MainWindow,
    start_px: QPoint,
    end_px: QPoint,
    *,
    modifiers: Qt.KeyboardModifier = NO_MOD,
    steps: int = 3,
) -> None:
    _send_mouse(window, QEvent.Type.MouseButtonPress, start_px, modifiers=modifiers)
    for i in range(1, steps + 1):
        mid = QPoint(
            round(start_px.x() + (end_px.x() - start_px.x()) * i / steps),
            round(start_px.y() + (end_px.y() - start_px.y()) * i / steps),
        )
        _send_mouse(
            window,
            QEvent.Type.MouseMove,
            mid,
            button=Qt.MouseButton.NoButton,
            buttons=Qt.MouseButton.LeftButton,
            modifiers=modifiers,
        )
    _send_mouse(
        window,
        QEvent.Type.MouseButtonRelease,
        end_px,
        button=Qt.MouseButton.LeftButton,
        buttons=Qt.MouseButton.NoButton,
        modifiers=modifiers,
    )


def _double_click_mm(window: MainWindow, x_mm: float, y_mm: float, *, modifiers: Qt.KeyboardModifier = NO_MOD) -> None:
    pos = _vp_point(window, x_mm, y_mm)
    _send_mouse(window, QEvent.Type.MouseButtonPress, pos, modifiers=modifiers)
    _send_mouse(window, QEvent.Type.MouseButtonRelease, pos, buttons=Qt.MouseButton.NoButton, modifiers=modifiers)
    _send_mouse(window, QEvent.Type.MouseButtonDblClick, pos, modifiers=modifiers)
    _send_mouse(window, QEvent.Type.MouseButtonRelease, pos, buttons=Qt.MouseButton.NoButton, modifiers=modifiers)


def _commit_ime(window: MainWindow, text: str) -> None:
    event = QInputMethodEvent()
    event.setCommitString(text)
    QApplication.sendEvent(window.canvas_view, event)
    QApplication.processEvents()


def _tool_button(window: MainWindow, label: str) -> QToolButton:
    btn = next((b for b in window.tool_rail.findChildren(QToolButton) if b.text() == label), None)
    assert btn is not None, f"道具ボタン「{label}」が見つかりません"
    return btn


def _by_id(window: MainWindow, item_id: str):
    return next(i for i in window.current_page.items if i.id == item_id)


def test_curve_draw_enter_double_click_close_backspace_esc_and_defaults(qapp) -> None:
    existing = Box(id="b1", name="背景箱", kind="rect", x=140.0, y=70.0, w=20.0, h=15.0)
    window = _make_window((existing,))
    view = window.canvas_view
    ov = view.overlay_layer
    view.set_selected_ids(("b1",))

    # P キーで曲線の道具。1 点だけで Enter しても何も作らず道具もそのまま
    QTest.keyClick(view, Qt.Key.Key_P)
    assert view.active_tool_name == "curve"
    assert view.viewport().cursor().shape() == Qt.CursorShape.CrossCursor
    _click_mm(window, 20.0, 20.0, modifiers=ALT)
    assert len(ov.curve_draft_points) == 1
    QTest.keyClick(view, Qt.Key.Key_Return)
    assert len(window.current_page.items) == 1
    assert view.active_tool_name == "curve"
    assert not window.history.can_undo

    # 3 点クリック→ Backspace は 1 つ前の点に戻す(背景で選ばれていた b1 は消さない!)
    _click_mm(window, 20.0, 20.0, modifiers=ALT)
    _click_mm(window, 50.0, 50.0, modifiers=ALT)
    _click_mm(window, 80.0, 20.0, modifiers=ALT)
    assert len(ov.curve_draft_points) == 3
    QTest.keyClick(view, Qt.Key.Key_Backspace)
    assert len(ov.curve_draft_points) == 2
    assert any(i.id == "b1" for i in window.current_page.items)

    # 3 点目を置き直して Enter で確定 → 初期値・選択状態・選択道具へ復帰・1 Undo
    _click_mm(window, 90.0, 30.0, modifiers=ALT)
    QTest.keyClick(view, Qt.Key.Key_Return)
    assert view.active_tool_name == "select"
    assert ov.curve_draft_points == ()
    assert len(window.current_page.items) == 2
    curve = window.current_page.items[1]
    assert isinstance(curve, Curve)
    assert curve.name == "曲線" and curve.closed is False and curve.fill is None
    assert curve.stroke == Stroke("#1F77B4", 1.5, "solid")
    assert len(curve.points) == 3
    assert window.selected_ids == (curve.id,)
    assert window.undo() is True
    assert len(window.current_page.items) == 1

    # ダブルクリックは 2 回目の押しで点を重ねずに確定する
    QTest.keyClick(view, Qt.Key.Key_P)
    _click_mm(window, 20.0, 60.0, modifiers=ALT)
    _click_mm(window, 50.0, 80.0, modifiers=ALT)
    _double_click_mm(window, 80.0, 60.0, modifiers=ALT)
    assert view.active_tool_name == "select"
    curve_dbl = window.current_page.items[-1]
    assert isinstance(curve_dbl, Curve) and len(curve_dbl.points) == 3 and not curve_dbl.closed

    # 3 点以上置いた後に最初の点から 8 px 以内を押すと閉じる(最初の点は重ねない、塗りなし)
    QTest.keyClick(view, Qt.Key.Key_P)
    _click_mm(window, 20.0, 20.0, modifiers=ALT)
    _click_mm(window, 50.0, 50.0, modifiers=ALT)
    _click_mm(window, 80.0, 20.0, modifiers=ALT)
    near_start_px = _vp_point(window, 20.0, 20.0) + QPoint(4, 3)  # 距離 5 px <= 8 px
    _send_mouse(
        window,
        QEvent.Type.MouseMove,
        near_start_px,
        button=Qt.MouseButton.NoButton,
        buttons=Qt.MouseButton.NoButton,
        modifiers=ALT,
    )
    assert ov.curve_draft_close_hint is True
    assert ov.guides == ()
    _send_mouse(window, QEvent.Type.MouseButtonPress, near_start_px, modifiers=ALT)
    _send_mouse(window, QEvent.Type.MouseButtonRelease, near_start_px, buttons=Qt.MouseButton.NoButton, modifiers=ALT)
    assert view.active_tool_name == "select"
    closed_curve = window.current_page.items[-1]
    assert isinstance(closed_curve, Curve)
    assert closed_curve.closed is True and closed_curve.fill is None and len(closed_curve.points) == 3

    # Esc は描きかけを全部やめる
    count_before = len(window.current_page.items)
    QTest.keyClick(view, Qt.Key.Key_P)
    _click_mm(window, 10.0, 10.0, modifiers=ALT)
    _click_mm(window, 40.0, 30.0, modifiers=ALT)
    QTest.keyClick(view, Qt.Key.Key_Escape)
    assert ov.curve_draft_points == ()
    assert len(window.current_page.items) == count_before


def test_curve_never_creates_zero_span_and_snap_guides_match_position(qapp) -> None:
    anchor = Box(id="a1", name="基準", kind="rect", x=100.0, y=20.0, w=20.0, h=40.0)
    window = _make_window((anchor,))
    view = window.canvas_view
    ov = view.overlay_layer
    px_per_mm = view.px_per_mm

    # 同じ場所を 2 回押しても 1 点しか積まれず、Enter でも見えない曲線は作られない
    QTest.keyClick(view, Qt.Key.Key_P)
    _click_mm(window, 30.0, 30.0, modifiers=ALT)
    _click_mm(window, 30.0, 30.0, modifiers=ALT)
    assert len(ov.curve_draft_points) == 1
    QTest.keyClick(view, Qt.Key.Key_Return)
    assert len(window.current_page.items) == 1

    # 吸い付いた先が前の点 (100, 20) と重なるときは吸い付かず、合っていない線も出さない
    start_near = _vp_point(window, 100.0 - 3.0 / px_per_mm, 20.0 + 2.0 / px_per_mm)
    _send_mouse(window, QEvent.Type.MouseButtonPress, start_near)
    _send_mouse(window, QEvent.Type.MouseButtonRelease, start_near, buttons=Qt.MouseButton.NoButton)
    assert ov.curve_draft_points[0] == pytest.approx((100.0, 20.0), abs=1e-6)

    # 前の点 (100, 20) から 3 px 横は吸い付くと同一点に戻るため、吸い付きを切って線も出さない
    tiny_move = _vp_point(window, 100.0, 20.0) + QPoint(3, 0)
    _send_mouse(
        window, QEvent.Type.MouseMove, tiny_move, button=Qt.MouseButton.NoButton, buttons=Qt.MouseButton.NoButton
    )
    assert ov.guides == ()
    assert ov.curve_draft_cursor is not None
    assert math.dist(ov.curve_draft_cursor, ov.curve_draft_points[0]) >= 0.1

    # 別の辺 x=120 へ近づくと本当に x=120 へ吸い付き、線も一致する
    snap_edge = _vp_point(window, 120.0 - 3.0 / px_per_mm, 50.0)
    _send_mouse(
        window, QEvent.Type.MouseMove, snap_edge, button=Qt.MouseButton.NoButton, buttons=Qt.MouseButton.NoButton
    )
    assert any(g.axis == "x" and g.value == pytest.approx(120.0) for g in ov.guides)
    assert ov.curve_draft_cursor is not None and ov.curve_draft_cursor[0] == pytest.approx(120.0)
    _send_mouse(window, QEvent.Type.MouseButtonPress, snap_edge)
    _send_mouse(window, QEvent.Type.MouseButtonRelease, snap_edge, buttons=Qt.MouseButton.NoButton)
    QTest.keyClick(view, Qt.Key.Key_Return)
    drawn = window.current_page.items[-1]
    assert isinstance(drawn, Curve)
    assert curve_has_nonzero_span(drawn.points)
    assert drawn.points[0] == pytest.approx((100.0, 20.0), abs=1e-6)
    assert drawn.points[1][0] == pytest.approx(120.0, abs=1e-6)


def test_in_progress_curve_is_preserved_on_save_close_page_and_tool_switch(qapp, tmp_path: Path, monkeypatch) -> None:
    p2 = Page(id="p2", name="2枚目", width=180.0, height=100.0, kind="paper")
    window = _make_window((), extra_pages=(p2,))
    view = window.canvas_view

    # 1) 保存(save_file_as)で 2 点以上の描きかけ曲線が確定して保存される
    QTest.keyClick(view, Qt.Key.Key_P)
    _click_mm(window, 20.0, 20.0, modifiers=ALT)
    _click_mm(window, 70.0, 40.0, modifiers=ALT)
    path = tmp_path / "draft_curve.folica"
    assert window.save_file_as(path)
    loaded = load_document(path)
    assert len(loaded.pages[0].items) == 1 and isinstance(loaded.pages[0].items[0], Curve)

    # 2) 閉じる確認(confirm_discard_or_save)でも 2 点以上の描きかけ曲線が確定し未保存確認が出る
    asked: list[str] = []
    monkeypatch.setattr(window, "_ask_unsaved_choice", lambda: (asked.append("asked") or "cancel"))
    QTest.keyClick(view, Qt.Key.Key_P)
    _click_mm(window, 30.0, 60.0, modifiers=ALT)
    _click_mm(window, 90.0, 70.0, modifiers=ALT)
    assert window.confirm_discard_or_save() is False
    assert asked == ["asked"]
    assert len(window.current_page.items) == 2

    # 3) ページ切替でも 2 点以上の描きかけ曲線が元のページに残る
    QTest.keyClick(view, Qt.Key.Key_P)
    _click_mm(window, 100.0, 20.0, modifiers=ALT)
    _click_mm(window, 130.0, 50.0, modifiers=ALT)
    assert window.select_page("p2")
    assert len(window.document.pages[0].items) == 3

    # 4) 道具切替(キー・ボタン)でも 2 点以上の描きかけ曲線が確定して残る
    assert window.select_page("p1")
    QTest.keyClick(view, Qt.Key.Key_P)
    _click_mm(window, 110.0, 60.0, modifiers=ALT)
    _click_mm(window, 150.0, 80.0, modifiers=ALT)
    QTest.mouseClick(_tool_button(window, "ダイレクト"), Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert view.active_tool_name == "direct"
    assert len(window.current_page.items) == 4

    # 1 点だけの描きかけで道具を替えても何も作らない
    QTest.keyClick(view, Qt.Key.Key_P)
    _click_mm(window, 15.0, 85.0, modifiers=ALT)
    QTest.keyClick(view, Qt.Key.Key_V)
    assert view.active_tool_name == "select"
    assert len(window.current_page.items) == 4


def _start_draft(window: MainWindow) -> None:
    window.canvas_view.set_selected_ids(("b1",))
    QTest.keyClick(window.canvas_view, Qt.Key.Key_P)
    for x, y in ((60.0, 20.0), (90.0, 50.0), (120.0, 20.0)):
        _click_mm(window, x, y, modifiers=ALT)


@pytest.mark.parametrize("how", ["finish", "enter", "click_canvas", "checkbox"])
def test_changing_settings_while_drawing_keeps_the_draft_curve(qapp, how: str) -> None:
    window = _make_window((Box(id="b1", name="四角", kind="rect", x=10.0, y=10.0, w=30.0, h=20.0),))
    view = window.canvas_view
    _start_draft(window)
    draft = view.overlay_layer.curve_draft_points
    assert len(draft) == 3

    section = window.inspector._section_stack.currentWidget()
    expected_points = 3
    if how == "checkbox":
        box = next(c for c in section.findChildren(QCheckBox) if c.text() == "塗る")
        QTest.mouseClick(box, Qt.MouseButton.LeftButton, pos=QPoint(8, box.height() // 2))
    else:
        edit = next(e for e in section.findChildren(QLineEdit) if e.isVisible() and e.text().startswith("30"))
        edit.setFocus()
        edit.selectAll()
        QTest.keyClicks(edit, "44")
        if how == "enter":
            QTest.keyClick(edit, Qt.Key.Key_Return)
        elif how == "click_canvas":
            view.setFocus()
            _click_mm(window, 150.0, 60.0, modifiers=ALT)
            expected_points = 4
    if how != "finish":
        # 描きかけは見えたままで、続きを描ける
        assert view.overlay_layer.curve_draft_points[:3] == draft
    assert window.finish_editing()

    curve = next(i for i in window.current_page.items if isinstance(i, Curve))
    assert len(curve.points) == expected_points and curve.points[:3] == draft
    changed = _by_id(window, "b1")
    if how == "checkbox":
        assert changed.fill is not None  # 最初は塗りなし
    else:
        assert changed.w == pytest.approx(44.0)


def test_direct_click_picks_one_out_of_a_group_selected_with_the_select_tool(qapp) -> None:
    a, b = (Box(id=i, name=i, kind="rect", x=x, y=10.0, w=20.0, h=15.0, fill="#E6EEF0", group="g") for i, x in (("a", 10.0), ("b", 40.0)))
    window = _make_window((a, b))
    view = window.canvas_view
    _click_mm(window, 20.0, 17.0)
    assert set(window.selected_ids) == {"a", "b"}
    QTest.keyClick(view, Qt.Key.Key_A)
    _drag(window, _vp_point(window, 50.0, 17.0), _vp_point(window, 50.0, 57.0), modifiers=ALT)
    assert window.selected_ids == ("b",)
    assert _by_id(window, "a") == a and _by_id(window, "b").y == pytest.approx(50.0, abs=0.6)

    # ダイレクトで自分で2つ選んだときは、押したものが基準になり、選択は減らない
    _click_mm(window, 20.0, 17.0, modifiers=Qt.KeyboardModifier.ShiftModifier)
    assert window.selected_ids == ("b", "a")
    _click_mm(window, 20.0, 17.0)
    assert window.selected_ids == ("a", "b")


def test_undo_does_not_leave_another_point_selected(qapp) -> None:
    points = ((20.0, 20.0), (50.0, 60.0), (80.0, 20.0), (110.0, 60.0))
    window = _make_window((Curve(id="c1", name="曲線", points=points, closed=False),))
    view = window.canvas_view
    QTest.keyClick(view, Qt.Key.Key_A)
    view.set_selected_ids(("c1",))
    _click_mm(window, 50.0, 60.0, modifiers=ALT)
    QTest.keyClick(view, Qt.Key.Key_Delete)
    _click_mm(window, 80.0, 20.0, modifiers=ALT)
    assert view.overlay_layer.selected_curve_point == 1
    # 戻すと点が1つ増え、1 番は消していた別の点になる。選んだままだと、次の Delete で違う点が消える
    window.undo()
    assert _by_id(window, "c1").points == points
    assert view.overlay_layer.selected_curve_point is None


def test_direct_tool_group_single_move_align_marquee_graph_and_return_to_select(qapp) -> None:
    proj = Project(id="j1", file_name="s.gra", data=b"g")
    b1 = Box(id="b1", name="組箱1", kind="rect", x=20.0, y=20.0, w=20.0, h=15.0, group="grp1")
    b2 = Box(id="b2", name="組箱2", kind="rect", x=70.0, y=40.0, w=20.0, h=15.0, group="grp1")
    g1 = Graph(id="g1", name="グラフ", x=120.0, y=15.0, w=45.0, h=35.0, project="j1")
    window = _make_window((b1, b2, g1), projects={"j1": proj})
    view = window.canvas_view
    ov = view.overlay_layer

    # A キーでダイレクト選択。まとまりの中の 1 つだけを選べる
    QTest.keyClick(view, Qt.Key.Key_A)
    assert view.active_tool_name == "direct"
    _click_mm(window, 30.0, 27.0)
    assert window.selected_ids == ("b1",)
    # ダイレクト選択ではまとまり内の 1 つでも箱の設定欄が開く
    assert window.inspector._active_kind == "box"

    # b1 だけをドラッグしても b2 は動かない(Undo 1 回で戻る)
    _drag(window, _vp_point(window, 30.0, 27.0), _vp_point(window, 30.0, 52.0), modifiers=ALT)
    assert _by_id(window, "b1").y > 40.0
    assert (_by_id(window, "b2").x, _by_id(window, "b2").y) == (70.0, 40.0)
    assert window.undo() is True
    assert (_by_id(window, "b1").x, _by_id(window, "b1").y) == (20.0, 20.0)

    # Shift で b2 を足すと、選択枠はまとまり枠 1 つではなく 2 つ別々に出る。そろえるも 1 つずつ
    _click_mm(window, 80.0, 47.0, modifiers=SHIFT)
    assert window.selected_ids == ("b1", "b2")
    sel_rects = [g for g in ov._gfx_items if isinstance(g, QGraphicsRectItem) and g.zValue() == 1000.0]
    assert len(sel_rects) == 2
    assert window.align_bar.basis_label.text() == "基準: 組箱1(動かない)"
    QTest.mouseClick(window.align_bar.align_buttons["t"], Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert _by_id(window, "b1").y == pytest.approx(20.0)
    assert _by_id(window, "b2").y == pytest.approx(20.0)
    window.undo()

    # 囲み選択もまとまりを広げず、囲まれた 1 つだけを選ぶ
    _drag(window, _vp_point(window, 15.0, 15.0), _vp_point(window, 45.0, 40.0))
    assert window.selected_ids == ("b1",)

    # 選択の道具(V)に戻ると、選んでいたもののまとまり全体を選ぶ
    QTest.keyClick(view, Qt.Key.Key_V)
    assert view.active_tool_name == "select"
    assert set(window.selected_ids) == {"b1", "b2"}

    # グラフはダイレクト選択でも丸ごとしか選べない(中の線や文字は選べない)
    QTest.keyClick(view, Qt.Key.Key_A)
    _click_mm(window, 140.0, 30.0)
    assert window.selected_ids == ("g1",)


def test_direct_tool_curve_point_drag_add_delete_undo_and_arrow_handles(qapp) -> None:
    open_c = Curve(id="c1", name="開曲線", points=((20.0, 20.0), (50.0, 50.0), (80.0, 20.0)), closed=False)
    closed_c = Curve(id="c2", name="閉曲線", points=((110.0, 20.0), (140.0, 50.0), (170.0, 20.0)), closed=True)
    locked_c = Curve(id="cl", name="固定曲線", points=((20.0, 85.0), (60.0, 85.0)), locked=True)
    box = Box(id="b1", name="箱", kind="rect", x=120.0, y=70.0, w=20.0, h=15.0, group="g_ar")
    arrow = Arrow(id="a1", name="矢印", x1=20.0, y1=70.0, x2=70.0, y2=70.0, group="g_ar")
    window = _make_window((open_c, closed_c, locked_c, box, arrow))
    view = window.canvas_view
    ov = view.overlay_layer

    # ダイレクト選択で開いた曲線を選ぶと全部の点に四角い印が出る
    QTest.keyClick(view, Qt.Key.Key_A)
    view.set_selected_ids(("c1",))
    assert ov.curve_point_positions == open_c.points

    # 点 1 を引いて動かし、Undo 1 回で戻る。items.py の絵も新しくなる
    before_gfx = view.item_graphics["c1"]
    _drag(window, _vp_point(window, 50.0, 50.0), _vp_point(window, 50.0, 70.0), modifiers=ALT)
    moved_c = _by_id(window, "c1")
    assert isinstance(moved_c, Curve)
    assert moved_c.points[1][1] == pytest.approx(70.0, abs=0.8)
    assert view.item_graphics["c1"] is not before_gfx
    assert window.undo() is True
    assert _by_id(window, "c1").points == open_c.points  # type: ignore[attr-defined]

    # 線の上(区間0 t=0.5: (33.125, 36.875))をダブルクリックして点を足す
    # (20,20),(50,50),(80,20) は (0,0)(30,30)(60,0) を +(20,20) した形なので t=0.5 は (33.125, 36.875)
    _double_click_mm(window, 33.125, 36.875)
    added_c = _by_id(window, "c1")
    assert isinstance(added_c, Curve) and len(added_c.points) == 4
    assert added_c.points[1] == pytest.approx((33.125, 36.875), abs=0.8)
    assert ov.selected_curve_point == 1

    # 既存の点の真上をダブルクリックしても重複点は足さない
    _double_click_mm(window, 20.0, 20.0)
    assert len(_by_id(window, "c1").points) == 4  # type: ignore[attr-defined]

    # 点を選んだ状態で Delete → 曲線ではなく選んだ点だけ消す(Undo で戻る)
    _click_mm(window, *added_c.points[1])
    assert ov.selected_curve_point == 1
    QTest.keyClick(view, Qt.Key.Key_Delete)
    assert len(_by_id(window, "c1").points) == 3  # type: ignore[attr-defined]
    assert window.undo() is True
    assert len(_by_id(window, "c1").points) == 4  # type: ignore[attr-defined]
    assert window.redo() is True
    assert len(_by_id(window, "c1").points) == 3  # type: ignore[attr-defined]

    # 開いた曲線は 2 点を残す(2 点のときに点を選んで Delete しても消えない)
    _click_mm(window, 50.0, 50.0)
    QTest.keyClick(view, Qt.Key.Key_Delete)
    assert len(_by_id(window, "c1").points) == 2  # type: ignore[attr-defined]
    _click_mm(window, 20.0, 20.0)
    assert ov.selected_curve_point == 0
    QTest.keyClick(view, Qt.Key.Key_Delete)
    assert len(_by_id(window, "c1").points) == 2  # type: ignore[attr-defined]

    # 点を選んでいないときの Delete は曲線ごと消す
    QTest.keyClick(view, Qt.Key.Key_Escape)  # 点の選択を外す
    assert ov.selected_curve_point is None
    QTest.keyClick(view, Qt.Key.Key_Delete)
    assert all(i.id != "c1" for i in window.current_page.items)

    # 閉じた曲線は 3 点を残す。閉じる区間(ふくらみ (140, 16.25))も当たり判定・点追加できる
    # (110,20)(140,50)(170,20) は (0,0)(30,30)(60,0) を +(110,20) した形 → 区間2 t=0.5 は (140, 16.25)
    assert hit_test_item(window.current_page, (140.0, 16.25), 1.0) == closed_c
    view.set_selected_ids(("c2",))
    _click_mm(window, 110.0, 20.0)
    QTest.keyClick(view, Qt.Key.Key_Delete)
    assert len(_by_id(window, "c2").points) == 3  # type: ignore[attr-defined]
    _double_click_mm(window, 140.0, 16.25)
    assert len(_by_id(window, "c2").points) == 4  # type: ignore[attr-defined]

    # ロックした曲線には点ハンドルを出さない
    view.set_selected_ids(("cl",))
    assert ov.curve_point_positions == ()

    # ダイレクト選択でも矢印の端ハンドル(ArrowEndpointSession 共有)で箱につなぎ直せる
    view.set_selected_ids(("a1",))
    assert set(ov.arrow_handle_positions) == {"start", "end"}
    _drag(window, _vp_point(window, 70.0, 70.0), _vp_point(window, 130.0, 77.0), modifiers=ALT)
    reconn = _by_id(window, "a1")
    assert isinstance(reconn, Arrow) and reconn.to_id == "b1"


def test_direct_tool_double_click_edits_grouped_text_and_box_inline(qapp) -> None:
    t1 = Text(id="t1", name="文字", x=20.0, y=20.0, text=RichText(((Run("old"),),), "Arial", 10.0, "#111111"), group="g1")
    b1 = Box(id="b1", name="箱", kind="rect", x=80.0, y=20.0, w=30.0, h=18.0, group="g1")
    window = _make_window((t1, b1))
    view = window.canvas_view

    QTest.keyClick(view, Qt.Key.Key_A)
    _double_click_mm(window, 23.0, 22.0)
    assert view.is_editing_text
    assert window.selected_ids == ("t1",)
    _commit_ime(window, "直接入力")
    window.finish_editing()
    assert plain_text(_by_id(window, "t1").text) == "直接入力"  # type: ignore[attr-defined]

    _double_click_mm(window, 95.0, 29.0)
    assert view.is_editing_text
    assert window.selected_ids == ("b1",)
    QTest.keyClicks(view, "box-ok")
    window.finish_editing()
    assert plain_text(_by_id(window, "b1").text) == "box-ok"  # type: ignore[attr-defined]


def test_group_ungroup_shortcuts_inspector_buttons_z_order_and_duplicate(qapp) -> None:
    b1 = Box(id="b1", name="箱1", kind="rect", x=10.0, y=10.0, w=20.0, h=15.0)
    c1 = Curve(id="c1", name="間曲線", points=((40.0, 10.0), (60.0, 30.0)))
    t1 = Text(id="t1", name="文字1", x=80.0, y=10.0, text=RichText(((Run("ABC"),),), "Arial", 10.0, "#111111"))
    window = _make_window((b1, c1, t1))
    view = window.canvas_view

    # 異種 2 つを選択 → 設定欄の「まとめる」が有効、「ばらす」が無効
    view.set_selected_ids(("b1", "t1"))
    grp_btn = window.inspector.findChild(QPushButton, "groupButton")
    ungrp_btn = window.inspector.findChild(QPushButton, "ungroupButton")
    assert grp_btn is not None and ungrp_btn is not None
    assert grp_btn.isEnabled() and not ungrp_btn.isEnabled()

    # Ctrl+G でまとめる → 重ね順不変、同じまとまり ID、1 Undo
    QTest.keyClick(view, Qt.Key.Key_G, CTRL)
    assert [i.id for i in window.current_page.items] == ["b1", "c1", "t1"]
    gid = _by_id(window, "b1").group
    assert gid is not None and _by_id(window, "t1").group == gid and _by_id(window, "c1").group is None
    assert not grp_btn.isEnabled() and ungrp_btn.isEnabled()

    # 1 つのまとまりだけを選んで再度 Ctrl+G しても何も変わらず履歴も増えない
    doc_before = window.document
    undo_before = len(window.history._undo_stack)
    QTest.keyClick(view, Qt.Key.Key_G, CTRL)
    assert window.document == doc_before
    assert len(window.history._undo_stack) == undo_before

    # Ctrl+D で複製すると新しいまとまり ID になる
    QTest.keyClick(view, Qt.Key.Key_D, CTRL)
    dup_groups = {_by_id(window, i).group for i in window.selected_ids}
    assert len(dup_groups) == 1
    dup_gid = next(iter(dup_groups))
    assert dup_gid is not None and dup_gid != gid
    window.undo()

    # Ctrl+Shift+G でばらす
    view.set_selected_ids(("b1", "t1"))
    QTest.keyClick(view, Qt.Key.Key_G, CTRL | SHIFT)
    assert _by_id(window, "b1").group is None and _by_id(window, "t1").group is None
    assert grp_btn.isEnabled() and not ungrp_btn.isEnabled()

    # 設定欄のボタンでもまとめる・ばらすが動く
    QTest.mouseClick(grp_btn, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert _by_id(window, "b1").group is not None and _by_id(window, "b1").group == _by_id(window, "t1").group
    QTest.mouseClick(ungrp_btn, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert _by_id(window, "b1").group is None and _by_id(window, "t1").group is None


@pytest.mark.parametrize(("tool_label", "tool_id"), [("ダイレクト", "direct"), ("曲線", "curve")])
def test_switching_to_direct_or_curve_tool_while_typing_keeps_text(qapp, tool_label: str, tool_id: str) -> None:
    existing = Text(id="t1", name="文字", x=20.0, y=20.0, text=RichText(((Run("old"),),), "Arial", 8.0, "#111111"))
    box = Box(id="b1", name="四角", kind="rect", x=100.0, y=20.0, w=30.0, h=15.0)
    window = _make_window((existing, box))
    view = window.canvas_view

    # 既存の文字を打ち直している途中で道具ボタンをクリックしても、打った文字が残る
    assert view.text_editor.start_existing("t1")
    QTest.keyClicks(view, "keep-t9")
    QTest.mouseClick(_tool_button(window, tool_label), Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert not view.is_editing_text
    assert view.active_tool_name == tool_id
    saved = _by_id(window, "t1")
    assert isinstance(saved, Text) and plain_text(saved.text) == "keep-t9"

    # 四角の中の文字を日本語入力で打っている途中で道具を替えても残る
    assert view.text_editor.start_existing("b1")
    _commit_ime(window, "箱の中")
    QTest.mouseClick(_tool_button(window, tool_label), Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert not view.is_editing_text
    assert view.active_tool_name == tool_id
    saved_box = _by_id(window, "b1")
    assert isinstance(saved_box, Box) and saved_box.text is not None and plain_text(saved_box.text) == "箱の中"

    # 新しく文字を打っている途中で道具を替えても残る
    QTest.mouseClick(_tool_button(window, "文字"), Qt.MouseButton.LeftButton)
    _click_mm(window, 60.0, 55.0)
    assert view.is_editing_text
    QTest.keyClicks(view, "fresh-t9")
    QTest.mouseClick(_tool_button(window, tool_label), Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert not view.is_editing_text
    assert view.active_tool_name == tool_id
    texts = [plain_text(i.text) for i in window.current_page.items if isinstance(i, Text)]
    assert "fresh-t9" in texts
