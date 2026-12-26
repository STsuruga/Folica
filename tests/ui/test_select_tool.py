"""SelectTool と MainWindow 連動の選択・囲み・移動・リサイズ・吸い付き・ショートカットを検証する。"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QBuffer, QEvent, QIODevice, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit

from folica.model.document import Arrow, Box, Document, Graph, Page, Project
from folica.model.geometry import Rect, graph_frame, item_bounds
from folica.render.base import GraphRenderer, RenderRequest, RenderResult
from folica.ui.main_window import MainWindow


def _vp_point(window: MainWindow, x_mm: float, y_mm: float) -> QPoint:
    return window.canvas_view.viewportTransform().map(QPointF(x_mm, y_mm)).toPoint()


def _make_window_with_items(
    items: tuple,
    *,
    projects: dict | None = None,
    renderer: GraphRenderer | None = None,
) -> MainWindow:
    page = Page(id="p1", name="論文用", width=180.0, height=100.0, kind="paper", items=items)
    doc = Document(pages=(page,), projects=projects or {})
    window = MainWindow(theme="light", renderer=renderer)
    window.resize(1280, 720)
    window._replace_document(doc, None)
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
    modifiers: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier,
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
    modifiers: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier,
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


def test_click_shift_hidden_z_order_and_group_selection(qapp) -> None:
    items = (
        Box(id="back", name="奥", kind="rect", x=10.0, y=10.0, w=30.0, h=20.0),
        Box(id="front", name="手前", kind="rect", x=20.0, y=15.0, w=30.0, h=20.0),
        Box(id="hid", name="非表示", kind="rect", x=22.0, y=17.0, w=20.0, h=20.0, hidden=True),
        Box(id="g1", name="組1", kind="rect", x=70.0, y=10.0, w=20.0, h=20.0, group="grp"),
        Box(id="g2", name="組2", kind="rect", x=100.0, y=10.0, w=20.0, h=20.0, group="grp"),
    )
    window = _make_window_with_items(items)
    vp = window.canvas_view.viewport()

    # 重なった位置は手前優先、非表示は当たらない
    QTest.mouseClick(vp, Qt.MouseButton.LeftButton, pos=_vp_point(window, 25.0, 20.0))
    assert window.selected_ids == ("front",)
    assert window.selection_count_label.text() == "1 個を選択"

    # Shift+クリックでまとまり丸ごと追加
    QTest.mouseClick(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier, _vp_point(window, 80.0, 20.0))
    assert set(window.selected_ids) == {"front", "g1", "g2"}
    assert window.selection_count_label.text() == "3 個を選択"

    # Shift+クリックでまとまり丸ごと解除
    QTest.mouseClick(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier, _vp_point(window, 110.0, 20.0))
    assert window.selected_ids == ("front",)


def test_marquee_selects_only_fully_enclosed_items_and_expands_group(qapp) -> None:
    items = (
        Box(id="in", name="完全", kind="rect", x=10.0, y=10.0, w=20.0, h=20.0),
        Box(id="part", name="一部", kind="rect", x=25.0, y=25.0, w=30.0, h=20.0),
        Box(id="g1", name="組1", kind="rect", x=15.0, y=45.0, w=15.0, h=15.0, group="grp"),
        Box(id="g2", name="組2", kind="rect", x=120.0, y=45.0, w=15.0, h=15.0, group="grp"),
    )
    window = _make_window_with_items(items)
    _drag(window, _vp_point(window, 5.0, 5.0), _vp_point(window, 40.0, 70.0))
    assert set(window.selected_ids) == {"in", "g1", "g2"}
    assert "part" not in window.selected_ids


def test_drag_threshold_3px_single_undo_and_dimensions(qapp) -> None:
    b = Box(id="b1", name="箱", kind="rect", x=20.0, y=20.0, w=30.0, h=20.0)
    window = _make_window_with_items((b,))
    orig_doc = window.document
    vp = window.canvas_view.viewport()
    start = _vp_point(window, 35.0, 30.0)

    # 2 px の移動ではドラッグ開始せず、位置も履歴も変わらない
    _drag(window, start, QPoint(start.x() + 2, start.y()), steps=1)
    assert window.document == orig_doc
    assert not window.history.can_undo

    # 途中 move 中は履歴に入らず xy 寸法が出る。離すと 1 回だけ履歴確定して寸法が消える
    end = _vp_point(window, 55.0, 40.0)
    QTest.mousePress(vp, Qt.MouseButton.LeftButton, pos=start)
    mid = QPoint((start.x() + end.x()) // 2, (start.y() + end.y()) // 2)
    QTest.mouseMove(vp, mid)
    QApplication.processEvents()
    assert not window.history.can_undo
    assert window.canvas_view.overlay_layer.dimension_mode == "xy"
    labels = window.canvas_view.overlay_layer.dimension_labels
    assert "x" in labels and "mm" in labels["x"]
    assert "y" in labels and "mm" in labels["y"]

    QTest.mouseMove(vp, end)
    QTest.mouseRelease(vp, Qt.MouseButton.LeftButton, pos=end)
    QApplication.processEvents()
    assert window.canvas_view.overlay_layer.dimension_mode == ""
    assert window.canvas_view.overlay_layer.dimension_labels == {}
    assert window.history.can_undo
    moved_item = window.current_page.items[0]
    assert moved_item != b

    assert window.undo() is True
    assert window.document == orig_doc
    assert not window.history.can_undo


def test_locked_item_is_selectable_but_not_movable_or_resizable(qapp) -> None:
    b = Box(id="b1", name="固定", kind="rect", x=20.0, y=20.0, w=30.0, h=20.0, locked=True)
    window = _make_window_with_items((b,))
    orig_doc = window.document

    _drag(window, _vp_point(window, 35.0, 30.0), _vp_point(window, 60.0, 50.0))
    assert window.selected_ids == ("b1",)
    assert window.canvas_view.overlay_layer.handle_positions == {}
    assert window.document == orig_doc
    assert not window.history.can_undo


def test_resize_handles_shift_and_keep_ratio_with_dimensions_and_undo(qapp) -> None:
    b = Box(id="b1", name="箱", kind="rect", x=20.0, y=20.0, w=40.0, h=20.0)
    window = _make_window_with_items((b,))
    orig_doc = window.document
    window.canvas_view.set_selected_ids(("b1",))

    handles = window.canvas_view.overlay_layer.handle_positions
    assert set(handles) == {"nw", "n", "ne", "e", "se", "s", "sw", "w"}

    # se ハンドルを Shift 押下で引く → 縦横比 2:1 維持・寸法 wh 表示・Undo 1 回で復帰
    se_px = _vp_point(window, *handles["se"])
    target_px = _vp_point(window, 80.0, 45.0)
    _send_mouse(window, QEvent.Type.MouseButtonPress, se_px, modifiers=Qt.KeyboardModifier.ShiftModifier)
    _send_mouse(
        window,
        QEvent.Type.MouseMove,
        target_px,
        button=Qt.MouseButton.NoButton,
        buttons=Qt.MouseButton.LeftButton,
        modifiers=Qt.KeyboardModifier.ShiftModifier,
    )
    assert window.canvas_view.overlay_layer.dimension_mode == "wh"
    labels = window.canvas_view.overlay_layer.dimension_labels
    assert "w" in labels and "mm" in labels["w"]
    assert "h" in labels and "mm" in labels["h"]
    _send_mouse(
        window,
        QEvent.Type.MouseButtonRelease,
        target_px,
        button=Qt.MouseButton.LeftButton,
        buttons=Qt.MouseButton.NoButton,
        modifiers=Qt.KeyboardModifier.ShiftModifier,
    )

    resized = window.current_page.items[0]
    assert isinstance(resized, Box)
    assert resized.w / resized.h == pytest.approx(2.0, rel=1e-2)
    assert resized.w > 40.0
    assert window.canvas_view.overlay_layer.dimension_mode == ""
    assert window.undo() is True
    assert window.document == orig_doc

    # keep_ratio=True の要素は Shift 無しでも比を維持
    b_keep = Box(id="b1", name="比固定", kind="rect", x=20.0, y=20.0, w=40.0, h=20.0, keep_ratio=True)
    window2 = _make_window_with_items((b_keep,))
    window2.canvas_view.set_selected_ids(("b1",))
    se_px2 = _vp_point(window2, *window2.canvas_view.overlay_layer.handle_positions["se"])
    _drag(window2, se_px2, _vp_point(window2, 76.0, 60.0))
    resized2 = window2.current_page.items[0]
    assert isinstance(resized2, Box)
    assert resized2.w / resized2.h == pytest.approx(2.0, rel=1e-2)


@pytest.mark.parametrize("zoom", [0.5, 2.0])
def test_screen_snap_6px_and_alt_disable_and_graph_frame_snap(qapp, zoom: float) -> None:
    # ページ中心(90)や他の端と同距離にならない位置に配置して anchor.left への吸い付きを一意に検証する
    anchor = Box(id="a1", name="基準", kind="rect", x=120.0, y=20.0, w=30.0, h=40.0)
    moving = Box(id="m1", name="移動", kind="rect", x=20.0, y=20.0, w=20.0, h=20.0)
    window = _make_window_with_items((anchor, moving))
    window.canvas_view.set_zoom(zoom)
    QApplication.processEvents()
    px_per_mm = window.canvas_view.px_per_mm
    start_px = _vp_point(window, 30.0, 30.0)

    # 画面距離 5 px 手前 → 吸い付いてガイド線が出る
    near_dx_mm = (120.0 - 40.0) - (5.0 / px_per_mm)
    near_end = _vp_point(window, 30.0 + near_dx_mm, 30.0)
    _send_mouse(window, QEvent.Type.MouseButtonPress, start_px)
    _send_mouse(window, QEvent.Type.MouseMove, near_end, button=Qt.MouseButton.NoButton, buttons=Qt.MouseButton.LeftButton)
    assert any(g.axis == "x" and g.value == pytest.approx(120.0) for g in window.canvas_view.overlay_layer.guides)
    _send_mouse(window, QEvent.Type.MouseButtonRelease, near_end, buttons=Qt.MouseButton.NoButton)
    assert item_bounds(window.current_page.items[1]).right == pytest.approx(120.0, abs=0.2)

    # 元に戻して画面距離 7 px 手前 → 吸い付かない
    window.undo()
    far_dx_mm = (120.0 - 40.0) - (7.0 / px_per_mm)
    far_end = _vp_point(window, 30.0 + far_dx_mm, 30.0)
    _send_mouse(window, QEvent.Type.MouseButtonPress, start_px)
    _send_mouse(window, QEvent.Type.MouseMove, far_end, button=Qt.MouseButton.NoButton, buttons=Qt.MouseButton.LeftButton)
    assert not any(g.axis == "x" and g.value == pytest.approx(120.0) for g in window.canvas_view.overlay_layer.guides)
    _send_mouse(window, QEvent.Type.MouseButtonRelease, far_end, buttons=Qt.MouseButton.NoButton)
    assert item_bounds(window.current_page.items[1]).right < 120.0 - 3.0 / px_per_mm

    # Alt 押下中は 5 px 以内でも吸い付かない
    window.undo()
    _send_mouse(window, QEvent.Type.MouseButtonPress, start_px, modifiers=Qt.KeyboardModifier.AltModifier)
    _send_mouse(
        window,
        QEvent.Type.MouseMove,
        near_end,
        button=Qt.MouseButton.NoButton,
        buttons=Qt.MouseButton.LeftButton,
        modifiers=Qt.KeyboardModifier.AltModifier,
    )
    assert window.canvas_view.overlay_layer.guides == ()
    _send_mouse(
        window,
        QEvent.Type.MouseButtonRelease,
        near_end,
        buttons=Qt.MouseButton.NoButton,
        modifiers=Qt.KeyboardModifier.AltModifier,
    )
    assert item_bounds(window.current_page.items[1]).right < 120.0 - 1.0 / px_per_mm


def _tiny_png_bytes() -> bytes:
    img = QImage(4, 4, QImage.Format.Format_ARGB32)
    img.fill(QColor("#FFFFFF"))
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return bytes(buf.data())


def test_graph_frame_snap_on_canvas_drag(qapp) -> None:
    rel_frame = (14.0, 3.0, 60.0, 45.0)
    png = _tiny_png_bytes()

    class _ImmediateFrameRenderer(GraphRenderer):
        def request(self, request: RenderRequest) -> None:
            self.rendered.emit(RenderResult(request=request, image=png, pdf=None, frames=(rel_frame,)))

    proj = Project(id="j1", file_name="a.gra", data=b"g")
    graph = Graph(id="g1", name="グラフ", x=10.0, y=10.0, w=80.0, h=60.0, project="j1")
    moving = Box(id="m1", name="移動", kind="rect", x=120.0, y=20.0, w=20.0, h=20.0)
    window = _make_window_with_items((graph, moving), projects={"j1": proj}, renderer=_ImmediateFrameRenderer())
    g_frame = graph_frame(graph, (Rect(*rel_frame),))
    assert g_frame is not None
    px_per_mm = window.canvas_view.px_per_mm
    vp = window.canvas_view.viewport()
    start_px = _vp_point(window, 130.0, 30.0)
    end_px = _vp_point(window, g_frame.right + 10.0 + (4.0 / px_per_mm), 30.0)

    QTest.mousePress(vp, Qt.MouseButton.LeftButton, pos=start_px)
    QTest.mouseMove(vp, end_px)
    QApplication.processEvents()
    assert any(g.axis == "x" and g.value == pytest.approx(g_frame.right) for g in window.canvas_view.overlay_layer.guides)
    QTest.mouseRelease(vp, Qt.MouseButton.LeftButton, pos=end_px)
    QApplication.processEvents()
    assert item_bounds(window.current_page.items[1]).left == pytest.approx(g_frame.right, abs=0.2)


def test_escape_cancels_drag_or_clears_selection(qapp) -> None:
    b = Box(id="b1", name="箱", kind="rect", x=20.0, y=20.0, w=30.0, h=20.0)
    window = _make_window_with_items((b,))
    orig_doc = window.document
    vp = window.canvas_view.viewport()
    start_px = _vp_point(window, 35.0, 30.0)

    # ドラッグ中に Esc → 元位置復帰・履歴不変
    QTest.mousePress(vp, Qt.MouseButton.LeftButton, pos=start_px)
    QTest.mouseMove(vp, _vp_point(window, 60.0, 50.0))
    QApplication.processEvents()
    QTest.keyClick(window.canvas_view, Qt.Key.Key_Escape)
    QApplication.processEvents()
    assert window.document == orig_doc
    assert not window.history.can_undo
    assert window.canvas_view.overlay_layer.dimension_mode == ""

    # 非ドラッグ時に Esc → 選択解除
    window.canvas_view.set_selected_ids(("b1",))
    QTest.keyClick(window.canvas_view, Qt.Key.Key_Escape)
    QApplication.processEvents()
    assert window.selected_ids == ()


def test_shortcuts_and_text_input_focus_protection(qapp) -> None:
    b1 = Box(id="b1", name="箱1", kind="rect", x=10.0, y=10.0, w=20.0, h=15.0)
    b2 = Box(id="b2", name="箱2", kind="rect", x=50.0, y=10.0, w=20.0, h=15.0)
    window = _make_window_with_items((b1, b2))
    view = window.canvas_view
    view.setFocus()

    # Ctrl+A で全選択
    QTest.keyClick(view, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    assert set(window.selected_ids) == {"b1", "b2"}
    assert window.selection_count_label.text() == "2 個を選択"

    # 矢印キー 0.5mm / Shift+矢印 5.0mm
    QTest.keyClick(view, Qt.Key.Key_Right)
    assert item_bounds(window.current_page.items[0]).left == pytest.approx(10.5)
    QTest.keyClick(view, Qt.Key.Key_Down, Qt.KeyboardModifier.ShiftModifier)
    assert item_bounds(window.current_page.items[0]).top == pytest.approx(15.0)

    # Ctrl+D で 4mm ずらし複製
    QTest.keyClick(view, Qt.Key.Key_D, Qt.KeyboardModifier.ControlModifier)
    assert len(window.current_page.items) == 4
    copied = [i for i in window.current_page.items if i.id in window.selected_ids]
    assert len(copied) == 2
    assert item_bounds(copied[0]).left == pytest.approx(14.5)
    assert item_bounds(copied[0]).top == pytest.approx(19.0)

    # 入力欄にフォーカスがある間は Delete / V / 矢印キーが図形に作用しない
    doc_before = window.document
    both = window.selected_ids
    view.set_selected_ids((copied[0].id,))
    w_in = window.inspector.findChild(QLineEdit, "itemXInput")
    w_in.setFocus()
    QApplication.processEvents()
    assert window.focusWidget() is w_in
    QTest.keyClick(w_in, Qt.Key.Key_Delete)
    QTest.keyClick(w_in, Qt.Key.Key_V)
    QTest.keyClick(w_in, Qt.Key.Key_Right)
    QApplication.processEvents()
    assert window.document == doc_before

    # キャンバスへフォーカスを戻して Delete で削除
    view.setFocus()
    view.set_selected_ids(both)
    QApplication.processEvents()
    QTest.keyClick(view, Qt.Key.Key_Delete)
    assert len(window.current_page.items) == 2
    assert window.selected_ids == ()


def _press_and_move(window: MainWindow, start: QPoint, end: QPoint) -> None:
    _send_mouse(window, QEvent.Type.MouseButtonPress, start)
    _send_mouse(window, QEvent.Type.MouseMove, end, button=Qt.MouseButton.NoButton)


def _release(window: MainWindow, pos: QPoint) -> None:
    _send_mouse(window, QEvent.Type.MouseButtonRelease, pos, buttons=Qt.MouseButton.NoButton)


def test_delete_or_undo_while_dragging_is_not_reverted_on_release(qapp) -> None:
    b = Box(id="b1", name="箱", kind="rect", x=20.0, y=20.0, w=30.0, h=20.0)
    window = _make_window_with_items((b,))
    start, end = _vp_point(window, 35.0, 30.0), _vp_point(window, 70.0, 55.0)

    _press_and_move(window, start, end)
    QTest.keyClick(window.canvas_view, Qt.Key.Key_Delete)
    _release(window, end)
    assert window.current_page.items == ()

    assert window.undo()
    window.canvas_view.set_selected_ids(("b1",))
    window.nudge_selected(5.0, 0.0)
    start = _vp_point(window, 40.0, 30.0)
    _press_and_move(window, start, end)
    assert window.undo()
    _release(window, end)
    assert window.current_page.items == (b,)
    assert window.history.can_redo


def test_escape_during_marquee_restores_previous_selection(qapp) -> None:
    b1 = Box(id="b1", name="1", kind="rect", x=20.0, y=20.0, w=20.0, h=10.0)
    b2 = Box(id="b2", name="2", kind="rect", x=80.0, y=20.0, w=20.0, h=10.0)
    window = _make_window_with_items((b1, b2))
    window.canvas_view.set_selected_ids(("b1",))
    _press_and_move(window, _vp_point(window, 70.0, 10.0), _vp_point(window, 110.0, 40.0))
    assert window.selected_ids == ("b2",)
    QTest.keyClick(window.canvas_view, Qt.Key.Key_Escape)
    assert window.selected_ids == ("b1",)


def test_small_item_can_still_be_moved_by_its_center(qapp) -> None:
    b = Box(id="b1", name="小", kind="rect", x=50.0, y=50.0, w=4.0, h=4.0)
    window = _make_window_with_items((b,))
    window.canvas_view.set_zoom(0.6)  # 画面で約 9 px
    window.canvas_view.set_selected_ids(("b1",))
    overlay, scale = window.canvas_view.overlay_layer, window.canvas_view.px_per_mm
    assert overlay.hit_test_handle((52.0, 52.0), scale) is None
    assert overlay.hit_test_handle((54.0, 54.0), scale) == "se"


def test_unchanged_items_keep_their_graphics_while_dragging(qapp) -> None:
    b1 = Box(id="b1", name="1", kind="rect", x=20.0, y=20.0, w=20.0, h=10.0)
    b2 = Box(id="b2", name="2", kind="rect", x=80.0, y=20.0, w=20.0, h=10.0)
    arrow = Arrow(id="r1", name="矢印", x1=0.0, y1=0.0, x2=1.0, y2=1.0, from_id="b1", to_id="b2")
    window = _make_window_with_items((b1, b2, arrow))
    before = window.canvas_view.item_graphics
    end = _vp_point(window, 40.0, 60.0)
    _press_and_move(window, _vp_point(window, 30.0, 25.0), end)
    after = window.canvas_view.item_graphics
    assert after["b2"] is before["b2"]
    assert after["b1"] is not before["b1"]
    # つながった矢印は、相手が動くと描き直す
    assert after["r1"].boundingRect() != before["r1"].boundingRect()
    assert {i for i, g in after.items() if g.scene() is not None} == {"b1", "b2", "r1"}
    assert before["b1"].scene() is None and before["r1"].scene() is None
    _release(window, end)
