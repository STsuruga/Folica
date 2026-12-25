"""T8 の四角・丸・矢印の描画、つながる矢印、端点ハンドル、移動、保存、文字編集中の道具切替を検証する。"""

from __future__ import annotations

import math
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QInputMethodEvent, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QGraphicsEllipseItem, QToolButton

from folica.model.document import Arrow, Box, Document, Graph, Page, Project, RichText, Run, Stroke, Text
from folica.model.geometry import arrow_endpoints
from folica.model.richtext import plain_text
from folica.model.storage import load_document
from folica.ui.canvas.arrow_overlay import ARROW_HANDLE_DIAMETER_PX
from folica.ui.canvas.overlay import SELECTION_COLOR
from folica.ui.main_window import MainWindow

SHIFT = Qt.KeyboardModifier.ShiftModifier
ALT = Qt.KeyboardModifier.AltModifier
NO_MOD = Qt.KeyboardModifier.NoModifier


def _vp_point(window: MainWindow, x_mm: float, y_mm: float) -> QPoint:
    return window.canvas_view.viewportTransform().map(QPointF(x_mm, y_mm)).toPoint()


def _make_window(items: tuple = (), *, projects: dict | None = None) -> MainWindow:
    page = Page(id="p1", name="論文用", width=180.0, height=100.0, kind="paper", items=items)
    window = MainWindow(theme="light")
    window.resize(1280, 720)
    window._replace_document(Document(pages=(page,), projects=projects or {}), None)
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


def _commit_ime(window: MainWindow, text: str) -> None:
    # QTest.keyClicks は日本語を渡すとプロセスごと落ちるので、日本語入力の確定と同じ知らせを送る
    event = QInputMethodEvent()
    event.setCommitString(text)
    QApplication.sendEvent(window.canvas_view, event)
    QApplication.processEvents()


def _tool_button(window: MainWindow, label: str) -> QToolButton:
    btn = next((b for b in window.tool_rail.findChildren(QToolButton) if b.text() == label), None)
    assert btn is not None, f"道具ボタン「{label}」が見つかりません"
    return btn


def test_draw_rect_and_ellipse_defaults_shift_min_size_threshold_and_esc(qapp) -> None:
    window = _make_window()
    view = window.canvas_view
    ov = view.overlay_layer

    # R キーで四角の道具へ。3 px 未満のクリックでは何も作らず道具もそのまま
    QTest.keyClick(view, Qt.Key.Key_R)
    assert view.active_tool_name == "rect"
    start = _vp_point(window, 20.0, 20.0)
    _drag(window, start, QPoint(start.x() + 2, start.y()), steps=1)
    assert window.current_page.items == ()
    assert view.active_tool_name == "rect"

    # 引いている間は寸法 wh が出て、Esc で途中をやめられる
    _send_mouse(window, QEvent.Type.MouseButtonPress, _vp_point(window, 20.0, 20.0))
    _send_mouse(
        window,
        QEvent.Type.MouseMove,
        _vp_point(window, 60.0, 45.0),
        button=Qt.MouseButton.NoButton,
        buttons=Qt.MouseButton.LeftButton,
    )
    assert ov.dimension_mode == "wh"
    assert "w" in ov.dimension_labels and "h" in ov.dimension_labels
    QTest.keyClick(view, Qt.Key.Key_Escape)
    assert window.current_page.items == ()
    assert ov.dimension_mode == ""
    assert not window.history.can_undo

    # 引いて四角を描く → 最初の値・選択状態・選択の道具に戻る・1 Undo で消える
    _drag(window, _vp_point(window, 20.0, 20.0), _vp_point(window, 50.0, 35.0), modifiers=ALT)
    assert view.active_tool_name == "select"
    assert len(window.current_page.items) == 1
    rect_item = window.current_page.items[0]
    assert isinstance(rect_item, Box)
    assert rect_item.kind == "rect" and rect_item.name == "四角"
    assert rect_item.fill == "#E6EEF0"
    assert rect_item.stroke == Stroke("#0F4C5C", 1.0, "solid")
    assert rect_item.radius == pytest.approx(1.5)
    assert (rect_item.w, rect_item.h) == pytest.approx((30.0, 15.0), abs=0.6)
    assert window.selected_ids == (rect_item.id,)

    # O キー + Shift で正円を描く
    QTest.keyClick(view, Qt.Key.Key_O)
    assert view.active_tool_name == "ellipse"
    _drag(window, _vp_point(window, 100.0, 30.0), _vp_point(window, 130.0, 42.0), modifiers=SHIFT | ALT)
    assert view.active_tool_name == "select"
    circle = window.current_page.items[1]
    assert isinstance(circle, Box)
    assert circle.kind == "ellipse" and circle.name == "丸"
    assert circle.radius == 0.0
    assert circle.fill == "#E6EEF0"
    assert circle.stroke == Stroke("#0F4C5C", 1.0, "solid")
    assert circle.w == pytest.approx(circle.h, abs=1e-6)
    assert circle.w >= 4.0

    # 3 px 以上だが 4 mm 未満に小さく引いても 4 mm 以上になる
    window.canvas_view.set_zoom(4.0)
    QTest.keyClick(view, Qt.Key.Key_R)
    p0 = _vp_point(window, 90.0, 50.0)
    _drag(window, p0, QPoint(p0.x() + 10, p0.y() + 10), modifiers=ALT)
    tiny = window.current_page.items[2]
    assert isinstance(tiny, Box)
    assert tiny.w >= 4.0 and tiny.h >= 4.0

    # 描いた四角はダブルクリックで中の文字を打てる
    window.canvas_view.fit_page()
    QApplication.processEvents()
    QTest.mouseDClick(view.viewport(), Qt.MouseButton.LeftButton, pos=_vp_point(window, 35.0, 27.5))
    QApplication.processEvents()
    assert view.is_editing_text
    _commit_ime(window, "試料")
    window.finish_editing()
    updated_rect = next(i for i in window.current_page.items if i.id == rect_item.id)
    assert isinstance(updated_rect, Box) and updated_rect.text is not None
    assert plain_text(updated_rect.text) == "試料"


def test_shape_snap_start_and_end_with_alt_override(qapp) -> None:
    anchor = Box(id="a1", name="基準", kind="rect", x=100.0, y=20.0, w=20.0, h=40.0)
    window = _make_window((anchor,))
    view = window.canvas_view
    px_per_mm = view.px_per_mm

    # 始まりも終わりも 6 px 以内で吸い付く
    QTest.keyClick(view, Qt.Key.Key_R)
    start_near = _vp_point(window, 100.0 - 4.0 / px_per_mm, 20.0 + 3.0 / px_per_mm)
    end_near = _vp_point(window, 120.0 + 4.0 / px_per_mm, 60.0 - 3.0 / px_per_mm)
    _send_mouse(window, QEvent.Type.MouseButtonPress, start_near)
    _send_mouse(window, QEvent.Type.MouseMove, end_near, button=Qt.MouseButton.NoButton, buttons=Qt.MouseButton.LeftButton)
    assert any(g.axis == "x" and g.value == pytest.approx(120.0) for g in view.overlay_layer.guides)
    _send_mouse(window, QEvent.Type.MouseButtonRelease, end_near, buttons=Qt.MouseButton.NoButton)

    drawn = window.current_page.items[1]
    assert isinstance(drawn, Box)
    assert (drawn.x, drawn.y, drawn.w, drawn.h) == pytest.approx((100.0, 20.0, 20.0, 40.0), abs=0.2)

    # Alt で吸い付きを切る
    window.undo()
    QTest.keyClick(view, Qt.Key.Key_R)
    _drag(window, start_near, end_near, modifiers=ALT)
    drawn_alt = window.current_page.items[1]
    assert isinstance(drawn_alt, Box)
    assert drawn_alt.x < 100.0 - 2.0 / px_per_mm


def test_draw_arrow_defaults_45_deg_threshold_and_esc(qapp) -> None:
    window = _make_window()
    view = window.canvas_view

    # L キーで矢印。3 px 未満では何も作らず道具もそのまま
    QTest.keyClick(view, Qt.Key.Key_L)
    assert view.active_tool_name == "arrow"
    p0 = _vp_point(window, 20.0, 30.0)
    _drag(window, p0, QPoint(p0.x() + 2, p0.y()), steps=1)
    assert window.current_page.items == ()
    assert view.active_tool_name == "arrow"

    # Esc で途中キャンセル
    _send_mouse(window, QEvent.Type.MouseButtonPress, _vp_point(window, 20.0, 30.0))
    _send_mouse(
        window,
        QEvent.Type.MouseMove,
        _vp_point(window, 70.0, 50.0),
        button=Qt.MouseButton.NoButton,
        buttons=Qt.MouseButton.LeftButton,
    )
    assert view.overlay_layer.dimension_mode == "wh"
    QTest.keyClick(view, Qt.Key.Key_Escape)
    assert window.current_page.items == ()
    assert view.overlay_layer.dimension_mode == ""

    # Shift で 45 度刻み(水平)に描く
    _drag(window, _vp_point(window, 20.0, 30.0), _vp_point(window, 60.0, 33.0), modifiers=SHIFT | ALT)
    assert view.active_tool_name == "select"
    assert len(window.current_page.items) == 1
    arrow = window.current_page.items[0]
    assert isinstance(arrow, Arrow)
    assert arrow.name == "矢印"
    assert arrow.stroke == Stroke("#333333", 1.2, "solid")
    assert arrow.head_start is False and arrow.head_end is True
    assert arrow.from_id is None and arrow.to_id is None
    assert arrow.y2 == pytest.approx(arrow.y1, abs=1e-6)
    assert window.selected_ids == (arrow.id,)


@pytest.mark.parametrize(
    ("start", "end", "end_px"),
    [
        ((100.0, 20.0), (100.0, 20.0), (3, -3)),  # 始まりも終わりも同じ角に吸い付く
        ((105.0, 30.0), (110.0, 40.0), (2, 1)),  # 四角の中から、その四角の中心へ
        ((110.0, 40.0), (120.0, 40.0), (4, 2)),  # 四角の中から、その四角の右の縁へ
    ],
)
def test_snapping_never_leaves_an_invisible_arrow(qapp, start, end, end_px) -> None:
    window = _make_window((Box(id="b1", name="箱", kind="rect", x=100.0, y=20.0, w=20.0, h=40.0),))
    view = window.canvas_view
    QTest.keyClick(view, Qt.Key.Key_L)
    p0 = _vp_point(window, *start) + (QPoint(-3, -3) if start == (100.0, 20.0) else QPoint())
    _drag(window, p0, _vp_point(window, *end) + QPoint(*end_px))
    by_id = {i.id: i for i in window.current_page.items}
    for arrow in (i for i in by_id.values() if isinstance(i, Arrow)):
        assert math.dist(*arrow_endpoints(arrow, by_id)) >= 0.1


def test_handle_dropped_on_other_end_keeps_the_arrow_visible(qapp) -> None:
    window = _make_window((Arrow(id="a1", name="矢印", x1=40.0, y1=30.0, x2=90.0, y2=60.0),))
    view = window.canvas_view
    view.set_selected_ids(("a1",))
    _drag(window, _vp_point(window, 90.0, 60.0), _vp_point(window, 40.0, 30.0))
    arrow = window.current_page.items[0]
    assert isinstance(arrow, Arrow)
    assert math.dist((arrow.x1, arrow.y1), (arrow.x2, arrow.y2)) >= 0.1


def test_connected_arrow_boxes_only_highlight_follow_undo_and_save(qapp, tmp_path: Path) -> None:
    proj = Project(id="j1", file_name="s.gra", data=b"g")
    b1 = Box(id="b1", name="箱1", kind="rect", x=0.0, y=0.0, w=20.0, h=10.0)
    b2 = Box(id="b2", name="箱2", kind="rect", x=40.0, y=0.0, w=20.0, h=10.0)
    b_hid = Box(id="bh", name="隠", kind="rect", x=40.0, y=0.0, w=20.0, h=10.0, hidden=True)
    b_grp = Box(id="bg", name="組箱", kind="ellipse", x=80.0, y=20.0, w=20.0, h=20.0, group="g1")
    g1 = Graph(id="g1", name="グラフ", x=120.0, y=10.0, w=40.0, h=30.0, project="j1")
    t1 = Text(id="t1", name="文字", x=120.0, y=60.0, text=RichText(((Run("ABC"),),), "Arial", 10.0, "#111111"))
    window = _make_window((b1, b2, b_hid, b_grp, g1, t1), projects={"j1": proj})
    view = window.canvas_view
    ov = view.overlay_layer

    # L キーで b1 → b2 をつなぐ。途中で b2 が青い枠で示される
    QTest.keyClick(view, Qt.Key.Key_L)
    _send_mouse(window, QEvent.Type.MouseButtonPress, _vp_point(window, 10.0, 5.0))
    _send_mouse(
        window,
        QEvent.Type.MouseMove,
        _vp_point(window, 50.0, 5.0),
        button=Qt.MouseButton.NoButton,
        buttons=Qt.MouseButton.LeftButton,
    )
    assert set(ov.connect_target_ids) == {"b1", "b2"}
    _send_mouse(window, QEvent.Type.MouseButtonRelease, _vp_point(window, 50.0, 5.0), buttons=Qt.MouseButton.NoButton)
    assert ov.connect_target_ids == ()

    arrow = next(i for i in window.current_page.items if isinstance(i, Arrow))
    assert (arrow.from_id, arrow.to_id) == ("b1", "b2")
    by_id = {i.id: i for i in window.current_page.items}
    assert arrow_endpoints(arrow, by_id) == (pytest.approx((20.0, 5.0)), pytest.approx((40.0, 5.0)))

    # 相手 b2 を (40, 40) へ動かすと矢印が付いてきて、元に戻す 1 回で戻る
    _drag(window, _vp_point(window, 50.0, 5.0), _vp_point(window, 50.0, 45.0), modifiers=ALT)
    by_id_after = {i.id: i for i in window.current_page.items}
    b2_after = by_id_after["b2"]
    assert isinstance(b2_after, Box) and b2_after.y == pytest.approx(40.0, abs=0.6)
    p1_after, p2_after = arrow_endpoints(by_id_after[arrow.id], by_id_after)
    assert p1_after[1] == pytest.approx(10.0, abs=0.5)
    assert p2_after[1] == pytest.approx(b2_after.y, abs=0.5)

    # つながりごと保存して開き直せる
    path = tmp_path / "arrow_conn.folica"
    assert window.save_file_as(path)
    loaded = load_document(path)
    loaded_arrow = next(i for i in loaded.pages[0].items if i.id == arrow.id)
    assert isinstance(loaded_arrow, Arrow) and (loaded_arrow.from_id, loaded_arrow.to_id) == ("b1", "b2")

    # 元に戻す 1 回で b2 と矢印が元の位置へ戻る
    assert window.undo() is True
    by_id_undo = {i.id: i for i in window.current_page.items}
    assert arrow_endpoints(by_id_undo[arrow.id], by_id_undo) == (pytest.approx((20.0, 5.0)), pytest.approx((40.0, 5.0)))

    # グラフ・文字にはつながらない。まとまりの中の丸にはつながる。同じ箱同士にはつながらない
    QTest.keyClick(view, Qt.Key.Key_L)
    _drag(window, _vp_point(window, 140.0, 25.0), _vp_point(window, 125.0, 62.0), modifiers=ALT)
    ar_gt = window.current_page.items[-1]
    assert isinstance(ar_gt, Arrow) and ar_gt.from_id is None and ar_gt.to_id is None

    QTest.keyClick(view, Qt.Key.Key_L)
    _drag(window, _vp_point(window, 10.0, 5.0), _vp_point(window, 90.0, 30.0), modifiers=ALT)
    ar_grp = window.current_page.items[-1]
    assert isinstance(ar_grp, Arrow) and (ar_grp.from_id, ar_grp.to_id) == ("b1", "bg")

    QTest.keyClick(view, Qt.Key.Key_L)
    _drag(window, _vp_point(window, 5.0, 5.0), _vp_point(window, 15.0, 5.0), modifiers=ALT)
    ar_same = window.current_page.items[-1]
    assert isinstance(ar_same, Arrow) and ar_same.from_id == "b1" and ar_same.to_id is None


def test_arrow_handles_9px_filled_hollow_reconnect_detach_and_body_move(qapp) -> None:
    b1 = Box(id="b1", name="箱1", kind="rect", x=10.0, y=20.0, w=20.0, h=20.0)
    b2 = Box(id="b2", name="箱2", kind="rect", x=70.0, y=20.0, w=20.0, h=20.0)
    ar = Arrow(id="a1", name="矢印", x1=30.0, y1=30.0, x2=55.0, y2=30.0, from_id="b1", to_id=None)
    ar_lock = Arrow(id="al", name="固定矢印", x1=10.0, y1=80.0, x2=50.0, y2=80.0, locked=True)
    window = _make_window((b1, b2, ar, ar_lock))
    view = window.canvas_view
    ov = view.overlay_layer

    # ロックした矢印には端点ハンドルを出さない
    view.set_selected_ids(("al",))
    assert ov.arrow_handle_positions == {}

    # 片方つながった矢印を選ぶと、両端に直径 9 px の丸い印(接続=塗りつぶし、未接続=白)
    view.set_selected_ids(("a1",))
    for zoom in (0.5, 2.0):
        view.set_zoom(zoom)
        QApplication.processEvents()
        assert ov.arrow_handle_connected == {"start": True, "end": False}
        ellipses = [g for g in ov._gfx_items if isinstance(g, QGraphicsEllipseItem)]
        assert len(ellipses) == 2
        for circle in ellipses:
            assert circle.rect().width() * view.px_per_mm == pytest.approx(ARROW_HANDLE_DIAMETER_PX, abs=1e-6)
        fills = [c.brush().color().name().upper() for c in ellipses]
        assert fills == [QColor(SELECTION_COLOR).name().upper(), "#FFFFFF"]

    # 終点ハンドルを b2 の上へ引くとつながる(1 Undo)
    view.fit_page()
    end_pos = _vp_point(window, *ov.arrow_handle_positions["end"])
    _drag(window, end_pos, _vp_point(window, 80.0, 30.0), modifiers=ALT)
    a1_conn = next(i for i in window.current_page.items if i.id == "a1")
    assert isinstance(a1_conn, Arrow) and (a1_conn.from_id, a1_conn.to_id) == ("b1", "b2")
    assert ov.arrow_handle_connected == {"start": True, "end": True}

    # 両方つながった矢印そのものを引いても・矢印キーでも動かず、履歴も増えない
    undo_before = len(window.history._undo_stack)
    doc_before = window.document
    _drag(window, _vp_point(window, 50.0, 30.0), _vp_point(window, 50.0, 60.0), modifiers=ALT)
    QTest.keyClick(view, Qt.Key.Key_Right)
    assert window.document == doc_before
    assert len(window.history._undo_stack) == undo_before

    # 終点ハンドルを引いている途中で Esc すると元に戻る
    end_pos2 = _vp_point(window, *ov.arrow_handle_positions["end"])
    _send_mouse(window, QEvent.Type.MouseButtonPress, end_pos2, modifiers=ALT)
    _send_mouse(
        window,
        QEvent.Type.MouseMove,
        _vp_point(window, 110.0, 70.0),
        button=Qt.MouseButton.NoButton,
        buttons=Qt.MouseButton.LeftButton,
        modifiers=ALT,
    )
    QTest.keyClick(view, Qt.Key.Key_Escape)
    _send_mouse(window, QEvent.Type.MouseButtonRelease, _vp_point(window, 110.0, 70.0), buttons=Qt.MouseButton.NoButton)
    assert window.document == doc_before

    # 終点ハンドルを箱の外へ引くと外れる
    end_pos3 = _vp_point(window, *ov.arrow_handle_positions["end"])
    _drag(window, end_pos3, _vp_point(window, 110.0, 70.0), modifiers=ALT)
    a1_det = next(i for i in window.current_page.items if i.id == "a1")
    assert isinstance(a1_det, Arrow) and a1_det.from_id == "b1" and a1_det.to_id is None
    assert ov.arrow_handle_connected == {"start": True, "end": False}

    # 片方つながった矢印の本体を引くと、つながっていない端だけが動く
    by_id = {i.id: i for i in window.current_page.items}
    mid_p1, mid_p2 = arrow_endpoints(a1_det, by_id)
    mid_pt = _vp_point(window, (mid_p1[0] + mid_p2[0]) / 2.0, (mid_p1[1] + mid_p2[1]) / 2.0)
    _drag(window, mid_pt, QPoint(mid_pt.x() + 30, mid_pt.y()), modifiers=ALT)
    a1_moved = next(i for i in window.current_page.items if i.id == "a1")
    assert isinstance(a1_moved, Arrow) and a1_moved.from_id == "b1" and a1_moved.to_id is None
    assert a1_moved.x2 > a1_det.x2 + 2.0

    # つながっている相手 b1 を消すと、矢印は今の位置に残ってつながりだけ外れる
    by_id_before_del = {i.id: i for i in window.current_page.items}
    visible_before_del = arrow_endpoints(a1_moved, by_id_before_del)
    view.set_selected_ids(("b1",))
    QTest.keyClick(view, Qt.Key.Key_Delete)
    a1_after_del = next(i for i in window.current_page.items if i.id == "a1")
    assert isinstance(a1_after_del, Arrow) and a1_after_del.from_id is None and a1_after_del.to_id is None
    assert ((a1_after_del.x1, a1_after_del.y1), (a1_after_del.x2, a1_after_del.y2)) == (
        pytest.approx(visible_before_del[0]),
        pytest.approx(visible_before_del[1]),
    )


@pytest.mark.parametrize(("tool_label", "tool_id"), [("四角", "rect"), ("丸", "ellipse"), ("矢印", "arrow")])
def test_switching_to_shape_or_arrow_tool_while_typing_keeps_text(qapp, tool_label: str, tool_id: str) -> None:
    existing = Text(id="t1", name="文字", x=20.0, y=20.0, text=RichText(((Run("old"),),), "Arial", 8.0, "#111111"))
    box = Box(id="b1", name="四角", kind="rect", x=100.0, y=20.0, w=30.0, h=15.0)
    window = _make_window((existing, box))
    view = window.canvas_view

    # 既存の文字を打ち直している途中で道具ボタンをクリックしても、打った文字が残る
    assert view.text_editor.start_existing("t1")
    QTest.keyClicks(view, "keep-me")
    QTest.mouseClick(_tool_button(window, tool_label), Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert not view.is_editing_text
    assert view.active_tool_name == tool_id
    saved = next(i for i in window.current_page.items if i.id == "t1")
    assert isinstance(saved, Text) and plain_text(saved.text) == "keep-me"

    # 四角の中の文字を打っている途中で道具を替えても、打った文字が残る
    assert view.text_editor.start_existing("b1")
    QTest.keyClicks(view, "in-box")
    QTest.mouseClick(_tool_button(window, tool_label), Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert not view.is_editing_text
    assert view.active_tool_name == tool_id
    saved_box = next(i for i in window.current_page.items if i.id == "b1")
    assert isinstance(saved_box, Box) and saved_box.text is not None and plain_text(saved_box.text) == "in-box"

    # 新しく文字を打っている途中で道具を替えても、打った文字が残る
    QTest.mouseClick(_tool_button(window, "文字"), Qt.MouseButton.LeftButton)
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=_vp_point(window, 60.0, 50.0))
    assert view.is_editing_text
    QTest.keyClicks(view, "new-text")
    QTest.mouseClick(_tool_button(window, tool_label), Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert not view.is_editing_text
    assert view.active_tool_name == tool_id
    texts = [plain_text(i.text) for i in window.current_page.items if isinstance(i, Text)]
    assert "new-text" in texts
