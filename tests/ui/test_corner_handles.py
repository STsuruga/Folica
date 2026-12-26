"""四角の角の丸み印の表示条件・全体変更・単一角変更・上限・Esc・Undo・拡大率非依存性を検証する。"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QGraphicsEllipseItem

from folica.model.document import Arrow, Box, Document, Item, Page, RichText, Run, Text
from folica.model.edit import update_items
from folica.ui.canvas.corner_overlay import CORNER_HANDLE_DIAMETER_PX, CORNER_MIN_INSET_PX
from folica.ui.canvas.overlay import OVERLAY_Z_BASE, SELECTION_COLOR
from folica.ui.main_window import MainWindow


def _make_window(items: tuple[Item, ...]) -> MainWindow:
    page = Page(id="p1", name="論文用", width=180.0, height=100.0, kind="paper", items=items)
    doc = Document(pages=(page,))
    window = MainWindow(theme="light")
    window.resize(1280, 720)
    window._replace_document(doc, None)
    window.show()
    window.canvas_view.setFocus()
    QApplication.processEvents()
    return window


def _vp_pos(window: MainWindow, x_mm: float, y_mm: float) -> QPointF:
    return window.canvas_view.viewportTransform().map(QPointF(x_mm, y_mm))


def _send_mouse(
    window: MainWindow,
    event_type: QEvent.Type,
    pos_px: QPointF,
    *,
    button: Qt.MouseButton = Qt.MouseButton.LeftButton,
    buttons: Qt.MouseButton = Qt.MouseButton.LeftButton,
    modifiers: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier,
) -> None:
    vp = window.canvas_view.viewport()
    global_pos = QPointF(vp.mapToGlobal(pos_px.toPoint()))
    event = QMouseEvent(event_type, pos_px, pos_px, global_pos, button, buttons, modifiers)
    QApplication.sendEvent(vp, event)
    QApplication.processEvents()


def _press(window: MainWindow, pos_px: QPointF) -> None:
    _send_mouse(window, QEvent.Type.MouseButtonPress, pos_px)


def _move(window: MainWindow, pos_px: QPointF) -> None:
    _send_mouse(
        window,
        QEvent.Type.MouseMove,
        pos_px,
        button=Qt.MouseButton.NoButton,
        buttons=Qt.MouseButton.LeftButton,
    )


def _release(window: MainWindow, pos_px: QPointF) -> None:
    _send_mouse(
        window,
        QEvent.Type.MouseButtonRelease,
        pos_px,
        button=Qt.MouseButton.LeftButton,
        buttons=Qt.MouseButton.NoButton,
    )


def _click_mm(window: MainWindow, x_mm: float, y_mm: float, *, jitter_px: float = 0.0) -> None:
    start = _vp_pos(window, x_mm, y_mm)
    end = QPointF(start.x() + jitter_px, start.y())
    _press(window, start)
    if jitter_px != 0.0:
        _move(window, end)
    _release(window, end)


def _drag_mm(
    window: MainWindow,
    start_mm: tuple[float, float],
    end_mm: tuple[float, float],
    *,
    steps: int = 3,
) -> None:
    start = _vp_pos(window, *start_mm)
    end = _vp_pos(window, *end_mm)
    _press(window, start)
    for i in range(1, steps + 1):
        t = i / steps
        _move(window, QPointF(start.x() + (end.x() - start.x()) * t, start.y() + (end.y() - start.y()) * t))
    _release(window, end)


def _corner_ellipses(window: MainWindow) -> list[QGraphicsEllipseItem]:
    """コーナー順(左上・右上・右下・左下)に並べた角の丸み印アイテムを返す。"""
    positions = window.canvas_view.overlay_layer.corner_handle_positions
    found = [
        item
        for item in window.canvas_view.scene().items()
        if isinstance(item, QGraphicsEllipseItem) and abs(item.zValue() - (OVERLAY_Z_BASE + 11.0)) < 1e-6
    ]
    assert len(found) == len(positions)
    ordered: list[QGraphicsEllipseItem] = []
    for hx, hy in positions:
        match = min(found, key=lambda g: abs(g.rect().center().x() - hx) + abs(g.rect().center().y() - hy))
        ordered.append(match)
    return ordered


def test_corner_handles_appear_only_when_conditions_are_met(qapp) -> None:
    window = _make_window(())
    window.canvas_view.set_zoom(1.0)
    scale = window.canvas_view.px_per_mm
    small_h = 39.0 / scale
    ok_h = 41.0 / scale

    items: tuple[Item, ...] = (
        Box(id="rect_ok", name="四角", kind="rect", x=10.0, y=10.0, w=40.0, h=30.0, radius=0.0),
        Box(id="rect_r8", name="丸四角", kind="rect", x=60.0, y=10.0, w=40.0, h=30.0, radius=8.0),
        Box(id="rect_lock", name="鍵", kind="rect", x=110.0, y=10.0, w=30.0, h=20.0, locked=True),
        Box(id="rect_hid", name="隠す", kind="rect", x=10.0, y=50.0, w=30.0, h=20.0, hidden=True),
        Box(id="rect_small", name="小", kind="rect", x=50.0, y=50.0, w=30.0, h=small_h),
        Box(id="rect_edge", name="境界", kind="rect", x=90.0, y=50.0, w=30.0, h=ok_h),
        Box(id="ell", name="丸", kind="ellipse", x=130.0, y=50.0, w=30.0, h=20.0),
        Box(id="poly", name="多角形", kind="polygon", x=10.0, y=75.0, w=20.0, h=20.0),
        Box(id="grp1", name="組1", kind="rect", x=40.0, y=75.0, w=25.0, h=20.0, group="g1"),
        Box(id="grp2", name="組2", kind="rect", x=70.0, y=75.0, w=25.0, h=20.0, group="g1"),
        Box(id="gh1", name="片隠組1", kind="rect", x=100.0, y=75.0, w=25.0, h=20.0, group="g2"),
        Box(id="gh2", name="片隠組2", kind="rect", x=130.0, y=75.0, w=25.0, h=20.0, group="g2", hidden=True),
        Arrow(id="arr", name="矢印", x1=5.0, y1=5.0, x2=25.0, y2=5.0),
        Text(id="txt", name="文字", x=5.0, y=95.0, text=RichText(((Run("A"),),), "Arial", 10.0, "#111111")),
    )
    window = _make_window(items)
    window.canvas_view.set_zoom(1.0)
    overlay = window.canvas_view.overlay_layer
    scale = window.canvas_view.px_per_mm
    min_inset_mm = CORNER_MIN_INSET_PX / scale

    # 未選択では出ない
    assert overlay.corner_handle_positions == ()

    # 条件を満たす四角 1 つ(radius=0) → 角から 12 px 内側に 4 つ出る(白塗り・選択色枠)
    window.canvas_view.set_selected_ids(("rect_ok",))
    pts = overlay.corner_handle_positions
    assert len(pts) == 4
    assert pts[0] == pytest.approx((10.0 + min_inset_mm, 10.0 + min_inset_mm))
    assert pts[1] == pytest.approx((50.0 - min_inset_mm, 10.0 + min_inset_mm))
    assert pts[2] == pytest.approx((50.0 - min_inset_mm, 40.0 - min_inset_mm))
    assert pts[3] == pytest.approx((10.0 + min_inset_mm, 40.0 - min_inset_mm))
    circles = _corner_ellipses(window)
    assert all(c.brush().color().name().lower() == "#ffffff" for c in circles)
    assert all(c.pen().color().name().lower() == SELECTION_COLOR.lower() for c in circles)

    # 丸みが 12 px より大きいとき → 角から丸み(8.0 mm)だけ内側(丸みの中心)に出る
    window.canvas_view.set_selected_ids(("rect_r8",))
    pts_r8 = overlay.corner_handle_positions
    assert pts_r8[0] == pytest.approx((68.0, 18.0))
    assert pts_r8[1] == pytest.approx((92.0, 18.0))
    assert pts_r8[2] == pytest.approx((92.0, 32.0))
    assert pts_r8[3] == pytest.approx((68.0, 32.0))

    # 短い辺 41 px では出るが、39 px(< 40 px)では出ない
    window.canvas_view.set_selected_ids(("rect_edge",))
    assert len(overlay.corner_handle_positions) == 4
    window.canvas_view.set_selected_ids(("rect_small",))
    assert overlay.corner_handle_positions == ()

    # 複数選択・鍵あり・隠れている・丸・多角形・まとまり選択・矢印・文字では出ない
    for sel in (
        ("rect_ok", "rect_r8"),
        ("rect_lock",),
        ("rect_hid",),
        ("ell",),
        ("poly",),
        ("grp1", "grp2"),
        ("gh1",),
        ("arr",),
        ("txt",),
    ):
        window.canvas_view.set_selected_ids(sel)
        assert overlay.corner_handle_positions == ()


def test_locked_box_has_no_corner_handles_and_cannot_be_rounded(qapp) -> None:
    locked = Box(id="b1", name="鍵", kind="rect", x=20.0, y=20.0, w=50.0, h=40.0, radius=2.0, locked=True)
    window = _make_window((locked,))
    orig_doc = window.document
    window.canvas_view.set_selected_ids(("b1",))
    assert window.canvas_view.overlay_layer.corner_handle_positions == ()

    scale = window.canvas_view.px_per_mm
    inset = CORNER_MIN_INSET_PX / scale
    _drag_mm(window, (20.0 + inset, 20.0 + inset), (30.0, 30.0))
    assert window.document == orig_doc
    assert not window.history.can_undo


def test_drag_changes_all_four_corners_shows_badge_and_undoes_in_one_step(qapp) -> None:
    box = Box(id="b1", name="四角", kind="rect", x=20.0, y=20.0, w=50.0, h=40.0, radius=0.0)
    window = _make_window((box,))
    orig_doc = window.document
    overlay = window.canvas_view.overlay_layer
    window.canvas_view.set_selected_ids(("b1",))

    hx, hy = overlay.corner_handle_positions[0]
    start = _vp_pos(window, hx, hy)
    mid = _vp_pos(window, hx + 1.8, hy + 1.8)
    end = _vp_pos(window, hx + 3.2, hy + 3.2)

    # 引いている途中は履歴を積まず、「3.2 mm」のような表示が出る
    _press(window, start)
    _move(window, mid)
    assert not window.history.can_undo
    assert overlay.dimension_labels.get("r") == "1.8 mm"
    _move(window, end)
    assert overlay.dimension_labels.get("r") == "3.2 mm"

    # 離すと表示が消え、1 回の元に戻す記録になる
    _release(window, end)
    assert overlay.dimension_labels == {}
    updated = window.current_page.items[0]
    assert isinstance(updated, Box)
    assert updated.radius == pytest.approx(3.2, abs=1e-2)
    assert updated.corners is None
    assert window.history.can_undo

    # 1 回の undo で引く前に戻る
    assert window.undo() is True
    assert window.document == orig_doc
    assert not window.history.can_undo

    # 横だけに (+6.0, 0.0) 引くと対角線に沿った丸み増分は 3.0 mm
    hx0, hy0 = overlay.corner_handle_positions[0]
    _drag_mm(window, (hx0, hy0), (hx0 + 6.0, hy0))
    updated2 = window.current_page.items[0]
    assert isinstance(updated2, Box)
    assert updated2.radius == pytest.approx(3.0, abs=1e-2)
    assert updated2.corners is None
    assert window.undo() is True

    # 0 mm の状態からさらに角の外側へ引いて何も変わらなければ履歴を増やさない
    hx0, hy0 = overlay.corner_handle_positions[0]
    _drag_mm(window, (hx0, hy0), (hx0 - 8.0, hy0 - 8.0))
    assert window.document == orig_doc
    assert not window.history.can_undo


def test_radius_clamps_between_zero_and_half_short_side(qapp) -> None:
    box = Box(id="b1", name="長方形", kind="rect", x=20.0, y=20.0, w=60.0, h=30.0, radius=5.0)
    window = _make_window((box,))
    overlay = window.canvas_view.overlay_layer
    window.canvas_view.set_selected_ids(("b1",))

    # 右下の印(index=2)を中心を越えて大きく内側へ引く → 短い辺の半分(15.0 mm)で止まる
    hx, hy = overlay.corner_handle_positions[2]
    _drag_mm(window, (hx, hy), (hx - 40.0, hy - 40.0))
    at_max = window.current_page.items[0]
    assert isinstance(at_max, Box)
    assert at_max.radius == pytest.approx(15.0, abs=1e-2)
    assert at_max.corners is None

    # 続けて角の外側へ大きく引く → 0.0 mm で止まる
    hx2, hy2 = overlay.corner_handle_positions[2]
    _drag_mm(window, (hx2, hy2), (hx2 + 40.0, hy2 + 40.0))
    at_min = window.current_page.items[0]
    assert isinstance(at_min, Box)
    assert at_min.radius == pytest.approx(0.0, abs=1e-2)
    assert at_min.corners is None


def test_single_corner_select_drag_unify_toggle_and_unselected_drag(qapp) -> None:
    box = Box(id="b1", name="四角", kind="rect", x=20.0, y=20.0, w=50.0, h=40.0, radius=2.0)
    window = _make_window((box,))
    overlay = window.canvas_view.overlay_layer
    window.canvas_view.set_selected_ids(("b1",))

    # 右上の印(index=1)を 3 px 未満(2 px)の動きで押して離す → その印だけが濃くなる
    hx1, hy1 = overlay.corner_handle_positions[1]
    _click_mm(window, hx1, hy1, jitter_px=2.0)
    assert overlay.selected_corner == 1
    assert not window.history.can_undo
    brushes = [c.brush().color().name().lower() for c in _corner_ellipses(window)]
    assert brushes == ["#ffffff", SELECTION_COLOR.lower(), "#ffffff", "#ffffff"]

    # 選んだ右上(index=1)を内側(-5, +5)へ引く → 右上だけ 7.0 になり、radius は最大値 7.0
    _drag_mm(window, (hx1, hy1), (hx1 - 5.0, hy1 + 5.0))
    item1 = window.current_page.items[0]
    assert isinstance(item1, Box)
    assert item1.corners == pytest.approx((2.0, 7.0, 2.0, 2.0), abs=1e-2)
    assert item1.radius == pytest.approx(7.0, abs=1e-2)
    # 同じ図形で丸みだけが変わったので角の選びは残る
    assert overlay.selected_corner == 1

    # 左下(index=3)をクリックして切り替え、内側(+2, -2)へ引く → 左下が 4.0、radius は最大 7.0 のまま
    hx3, hy3 = overlay.corner_handle_positions[3]
    _click_mm(window, hx3, hy3)
    assert overlay.selected_corner == 3
    _drag_mm(window, (hx3, hy3), (hx3 + 2.0, hy3 - 2.0))
    item2 = window.current_page.items[0]
    assert isinstance(item2, Box)
    assert item2.corners == pytest.approx((2.0, 7.0, 2.0, 4.0), abs=1e-2)
    assert item2.radius == pytest.approx(7.0, abs=1e-2)

    # 左下を元に戻す(1 つ前の (2, 7, 2, 2)) → 丸みだけの変化なので選びは残る
    assert window.undo() is True
    assert overlay.selected_corner == 3

    # 右上(index=1)をクリックして選び、角側(+5, -5)へ引いて 2.0 にそろえる → corners は None に戻る
    hx1_b, hy1_b = overlay.corner_handle_positions[1]
    _click_mm(window, hx1_b, hy1_b)
    assert overlay.selected_corner == 1
    _drag_mm(window, (hx1_b, hy1_b), (hx1_b + 5.0, hy1_b - 5.0))
    unified = window.current_page.items[0]
    assert isinstance(unified, Box)
    assert unified.corners is None
    assert unified.radius == pytest.approx(2.0, abs=1e-2)
    assert overlay.selected_corner == 1

    # 同じ印(index=1)をもう一度押して離すと、選びを外す(文字編集にも入らない)
    hx1_c, hy1_c = overlay.corner_handle_positions[1]
    _click_mm(window, hx1_c, hy1_c)
    assert overlay.selected_corner is None
    assert not window.canvas_view.is_editing_text
    assert all(c.brush().color().name().lower() == "#ffffff" for c in _corner_ellipses(window))

    # 左上(index=0)を選んだ状態で、選ばれていない右下(index=2)を引く → 選びを外して 4 つとも変える
    hx0, hy0 = overlay.corner_handle_positions[0]
    _click_mm(window, hx0, hy0)
    assert overlay.selected_corner == 0
    hx2, hy2 = overlay.corner_handle_positions[2]
    _drag_mm(window, (hx2, hy2), (hx2 - 4.0, hy2 - 4.0))
    assert overlay.selected_corner is None
    all_four = window.current_page.items[0]
    assert isinstance(all_four, Box)
    assert all_four.corners is None
    assert all_four.radius == pytest.approx(6.0, abs=1e-2)


def test_selected_corner_resets_on_selection_tool_or_shape_change_but_keeps_on_radius_edit(qapp) -> None:
    b1 = Box(id="b1", name="1", kind="rect", x=20.0, y=20.0, w=40.0, h=30.0, radius=2.0)
    b2 = Box(id="b2", name="2", kind="rect", x=80.0, y=20.0, w=40.0, h=30.0, radius=2.0)
    window = _make_window((b1, b2))
    overlay = window.canvas_view.overlay_layer

    # 同じ図形で丸みだけが変わったときは選びを残す
    window.canvas_view.set_selected_ids(("b1",))
    _click_mm(window, *overlay.corner_handle_positions[0])
    assert overlay.selected_corner == 0
    window.apply_document(update_items(window.document, "p1", {"b1": {"radius": 5.0}}))
    assert overlay.selected_corner == 0

    # 図形の選択が変わる(別図形・選択解除)と外れる
    window.canvas_view.set_selected_ids(("b2",))
    assert overlay.selected_corner is None
    window.canvas_view.set_selected_ids(("b1",))
    assert overlay.selected_corner is None

    _click_mm(window, *overlay.corner_handle_positions[2])
    assert overlay.selected_corner == 2
    window.canvas_view.clear_selection()
    assert overlay.selected_corner is None

    # 道具が変わると外れる
    window.canvas_view.set_selected_ids(("b1",))
    _click_mm(window, *overlay.corner_handle_positions[1])
    assert overlay.selected_corner == 1
    window.set_active_tool("rect")
    assert overlay.selected_corner is None
    window.set_active_tool("select")
    _click_mm(window, *overlay.corner_handle_positions[1])
    assert overlay.selected_corner == 1
    window.set_active_tool("direct")
    assert overlay.selected_corner is None and overlay.corner_handle_positions == ()
    window.set_active_tool("select")

    # 移動や、元に戻すで位置・大きさが変わったら外れる
    window.canvas_view.set_selected_ids(("b1",))
    window.nudge_selected(5.0, 0.0)
    _click_mm(window, *overlay.corner_handle_positions[0])
    assert overlay.selected_corner == 0
    assert window.undo() is True
    assert overlay.selected_corner is None


def test_escape_cancels_corner_drag_and_resize_handles_take_priority(qapp) -> None:
    box = Box(id="b1", name="四角", kind="rect", x=20.0, y=20.0, w=50.0, h=40.0, radius=3.0)
    window = _make_window((box,))
    orig_doc = window.document
    overlay = window.canvas_view.overlay_layer
    window.canvas_view.set_selected_ids(("b1",))

    # 左上(0)を選んでおき、右下(2)を引き始めて途中で Esc → 丸みも角の選びも引く前に戻り履歴も増えない
    _click_mm(window, *overlay.corner_handle_positions[0])
    assert overlay.selected_corner == 0
    hx2, hy2 = overlay.corner_handle_positions[2]
    start = _vp_pos(window, hx2, hy2)
    dragged = _vp_pos(window, hx2 - 6.0, hy2 - 6.0)
    _press(window, start)
    _move(window, dragged)
    assert overlay.dimension_labels.get("r") == "9.0 mm"
    assert overlay.selected_corner is None

    QTest.keyClick(window.canvas_view, Qt.Key.Key_Escape)
    QApplication.processEvents()
    _release(window, dragged)
    assert window.document == orig_doc
    assert overlay.dimension_labels == {}
    assert overlay.selected_corner == 0
    assert not window.history.can_undo

    # 四隅・辺の大きさを変える印の方が先に当たり、サイズ変更として動く
    nw = overlay.handle_positions["nw"]
    _drag_mm(window, nw, (15.0, 15.0))
    resized = window.current_page.items[0]
    assert isinstance(resized, Box)
    assert resized.w == pytest.approx(55.0, abs=0.5)
    assert resized.h == pytest.approx(45.0, abs=0.5)
    assert resized.radius == pytest.approx(3.0)


@pytest.mark.parametrize("zoom", [0.5, 1.0, 2.0, 4.0])
def test_corner_handle_diameter_stays_8px_across_zooms(qapp, zoom: float) -> None:
    box = Box(id="b1", name="四角", kind="rect", x=20.0, y=20.0, w=60.0, h=40.0, radius=0.0)
    window = _make_window((box,))
    window.canvas_view.set_selected_ids(("b1",))
    window.canvas_view.set_zoom(zoom)
    QApplication.processEvents()

    circles = _corner_ellipses(window)
    assert len(circles) == 4
    transform = window.canvas_view.viewportTransform()
    for circle in circles:
        px_rect = transform.mapRect(circle.rect())
        assert px_rect.width() == pytest.approx(CORNER_HANDLE_DIAMETER_PX, abs=1e-3)
        assert px_rect.height() == pytest.approx(CORNER_HANDLE_DIAMETER_PX, abs=1e-3)

    # radius=0 の印の中心は、どの拡大率でも角から画面で 12 px 内側
    hx0, hy0 = window.canvas_view.overlay_layer.corner_handle_positions[0]
    corner_px = _vp_pos(window, 20.0, 20.0)
    handle_px = _vp_pos(window, hx0, hy0)
    assert handle_px.x() - corner_px.x() == pytest.approx(CORNER_MIN_INSET_PX, abs=1e-3)
    assert handle_px.y() - corner_px.y() == pytest.approx(CORNER_MIN_INSET_PX, abs=1e-3)
