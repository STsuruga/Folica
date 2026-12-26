"""RulerFrame と tick_steps の目盛り間隔・位置・再描画・カーソル線・配色切替を検証する。"""

from __future__ import annotations

import math

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QSize, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFrame

from folica.model.document import Box, Document, Page
from folica.ui.canvas.view import MM_TO_PX_BASE, PageCanvasView
from folica.ui.rulers import RULER_SIZE, RulerFrame, format_tick_label, tick_steps
from folica.ui.theme import DARK_PALETTE, LIGHT_PALETTE, get_palette


def _make_ruler_frame(page: Page | None = None, *, size: tuple[int, int] = (640, 420)) -> RulerFrame:
    view = PageCanvasView()
    view.apply_palette(get_palette("light"))
    frame = RulerFrame(view)
    frame.resize(*size)
    if page is not None:
        view.set_page(page, fit=True)
    frame.show()
    QApplication.processEvents()
    return frame


def _render_widget(widget) -> QImage:
    image = QImage(widget.size(), QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    widget.render(image)
    return image


def _has_color(image: QImage, color_hex: str) -> bool:
    target = QColor(color_hex).rgb()
    for y in range(image.height()):
        for x in range(image.width()):
            if image.pixel(x, y) == target:
                return True
    return False


@pytest.mark.parametrize(
    ("px_per_mm", "expected_major"),
    [
        (100.0, 1.0),
        (46.0, 1.0),
        (45.9, 2.0),
        (23.0, 2.0),
        (22.9, 5.0),
        (10.0, 5.0),
        (4.6, 10.0),
        (MM_TO_PX_BASE, 20.0),
        (1.0, 50.0),
        (0.5, 100.0),
        (0.37795, 200.0),
        (0.1, 500.0),
        (0.04, 2000.0),
    ],
)
def test_tick_steps_picks_smallest_125_step_at_least_46px(px_per_mm: float, expected_major: float) -> None:
    major, minor = tick_steps(px_per_mm)
    assert major == pytest.approx(expected_major)
    assert minor == pytest.approx(expected_major / 5.0)
    assert major * px_per_mm >= 46.0


@pytest.mark.parametrize("bad", [0.0, -5.0, math.nan, math.inf, -math.inf])
def test_tick_steps_rejects_non_positive_or_non_finite(bad: float) -> None:
    with pytest.raises(ValueError):
        tick_steps(bad)


def test_format_tick_label_strips_trailing_zeros() -> None:
    assert format_tick_label(0.0) == "0"
    assert format_tick_label(-0.0) == "0"
    assert format_tick_label(20.0) == "20"
    assert format_tick_label(-50.0) == "-50"
    assert format_tick_label(2.5000) == "2.5"
    assert format_tick_label(1.250) == "1.25"


def test_ruler_frame_layout_sizes_and_zero_margins(qapp) -> None:
    page = Page(id="p1", name="論文用", width=180.0, height=100.0, kind="paper")
    frame = _make_ruler_frame(page, size=(640, 420))

    assert isinstance(frame, QFrame)
    assert frame.objectName() == "rulerFrame"
    layout = frame.layout()
    assert layout is not None
    margins = layout.contentsMargins()
    assert (margins.left(), margins.top(), margins.right(), margins.bottom()) == (0, 0, 0, 0)
    assert layout.spacing() == 0

    assert frame.corner.size() == QSize(RULER_SIZE, RULER_SIZE)
    assert frame.top_ruler.height() == RULER_SIZE
    assert frame.left_ruler.width() == RULER_SIZE
    assert frame.view.geometry().topLeft() == QPoint(RULER_SIZE, RULER_SIZE)
    assert frame.view.width() == frame.width() - RULER_SIZE
    assert frame.view.height() == frame.height() - RULER_SIZE

    corner_img = _render_widget(frame.corner)
    assert _has_color(corner_img, LIGHT_PALETTE.surface)
    assert _has_color(corner_img, LIGHT_PALETTE.border)


def test_rulers_align_zero_to_paper_origin_include_negative_and_track_transform(qapp) -> None:
    page = Page(id="p1", name="論文用", width=180.0, height=100.0, kind="paper")
    frame = _make_ruler_frame(page, size=(700, 460))
    view = frame.view

    # 0 は紙の左上と一致し、負の側と正の側の両方に目盛りがある
    origin_vp = view.viewportTransform().map(QPointF(0.0, 0.0))
    top_ticks = frame.top_ruler.current_ticks()
    left_ticks = frame.left_ruler.current_ticks()

    top_zero = [pos for pos, mm, is_major in top_ticks if is_major and mm == 0.0]
    left_zero = [pos for pos, mm, is_major in left_ticks if is_major and mm == 0.0]
    assert len(top_zero) == 1 and top_zero[0] == pytest.approx(origin_vp.x(), abs=1.0)
    assert len(left_zero) == 1 and left_zero[0] == pytest.approx(origin_vp.y(), abs=1.0)
    assert any(mm < 0.0 for _pos, mm, _major in top_ticks)
    assert any(mm > 0.0 for _pos, mm, _major in top_ticks)
    assert any(mm < 0.0 for _pos, mm, _major in left_ticks)
    assert any(mm > 0.0 for _pos, mm, _major in left_ticks)

    # 左の目盛りの数字(0 の上側に下から上へ描かれる)と目盛り線が描画される
    left_img = _render_widget(frame.left_ruler)
    assert _has_color(left_img, LIGHT_PALETTE.muted)
    assert _has_color(left_img, LIGHT_PALETTE.border)

    # 倍率とスクロールを変えると、毎回 viewportTransform() から新しい位置を求める
    before_top_img = _render_widget(frame.top_ruler)
    view.set_zoom(2.5)
    view.horizontalScrollBar().setValue(view.horizontalScrollBar().value() + 60)
    view.verticalScrollBar().setValue(view.verticalScrollBar().value() + 40)
    QApplication.processEvents()

    origin_after = view.viewportTransform().map(QPointF(0.0, 0.0))
    top_zero_after = [pos for pos, mm, is_major in frame.top_ruler.current_ticks() if is_major and mm == 0.0]
    left_zero_after = [pos for pos, mm, is_major in frame.left_ruler.current_ticks() if is_major and mm == 0.0]
    if top_zero_after:
        assert top_zero_after[0] == pytest.approx(origin_after.x(), abs=1.0)
    if left_zero_after:
        assert left_zero_after[0] == pytest.approx(origin_after.y(), abs=1.0)
    assert _render_widget(frame.top_ruler) != before_top_img


def test_rulers_redraw_on_zoom_scroll_range_and_viewport_resize(qapp) -> None:
    page = Page(id="p1", name="論文用", width=180.0, height=100.0, kind="paper")
    frame = _make_ruler_frame(page, size=(640, 420))
    view = frame.view

    top_updates = 0
    left_updates = 0
    orig_top_update = frame.top_ruler.update
    orig_left_update = frame.left_ruler.update

    def count_top(*args, **kwargs):
        nonlocal top_updates
        top_updates += 1
        return orig_top_update(*args, **kwargs)

    def count_left(*args, **kwargs):
        nonlocal left_updates
        left_updates += 1
        return orig_left_update(*args, **kwargs)

    frame.top_ruler.update = count_top  # type: ignore[method-assign]
    frame.left_ruler.update = count_left  # type: ignore[method-assign]

    def reset_counts() -> None:
        nonlocal top_updates, left_updates
        top_updates = 0
        left_updates = 0

    # zoom_changed
    reset_counts()
    view.set_zoom(2.0)
    assert top_updates >= 1 and left_updates >= 1

    # horizontalScrollBar.valueChanged
    reset_counts()
    hbar = view.horizontalScrollBar()
    hbar.setValue(hbar.value() + 15)
    assert top_updates >= 1 and left_updates >= 1

    # verticalScrollBar.valueChanged
    reset_counts()
    vbar = view.verticalScrollBar()
    vbar.setValue(vbar.value() + 15)
    assert top_updates >= 1 and left_updates >= 1

    # horizontalScrollBar / verticalScrollBar rangeChanged
    reset_counts()
    hbar.rangeChanged.emit(hbar.minimum(), hbar.maximum())
    assert top_updates >= 1 and left_updates >= 1

    reset_counts()
    vbar.rangeChanged.emit(vbar.minimum(), vbar.maximum())
    assert top_updates >= 1 and left_updates >= 1

    # viewport の大きさの変化
    reset_counts()
    frame.resize(760, 500)
    QApplication.processEvents()
    assert top_updates >= 1 and left_updates >= 1


def test_cursor_indicator_tracks_viewport_clears_on_leave_and_never_intercepts(qapp) -> None:
    box = Box(id="b1", name="箱1", kind="rect", x=20.0, y=20.0, w=50.0, h=40.0)
    page = Page(id="p1", name="論文用", width=180.0, height=100.0, kind="paper", items=(box,))
    frame = _make_ruler_frame(size=(640, 420))
    view = frame.view
    view.set_document_page(Document(pages=(page,)), "p1", fit=True)
    QApplication.processEvents()
    vp = view.viewport()

    # 初期状態はカーソル線なし
    assert frame.top_ruler.cursor_pos is None
    assert frame.left_ruler.cursor_pos is None
    assert not _has_color(_render_widget(frame.top_ruler), LIGHT_PALETTE.selection)
    assert not _has_color(_render_widget(frame.left_ruler), LIGHT_PALETTE.selection)

    # ビューポート上でカーソルを動かすと両方の目盛りに細い線が出る
    move_pt = QPoint(140, 95)
    move_event = QMouseEvent(
        QEvent.Type.MouseMove,
        QPointF(move_pt),
        QPointF(vp.mapToGlobal(move_pt)),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(vp, move_event)
    assert frame.top_ruler.cursor_pos == pytest.approx(140.0)
    assert frame.left_ruler.cursor_pos == pytest.approx(95.0)
    assert _has_color(_render_widget(frame.top_ruler), LIGHT_PALETTE.selection)
    assert _has_color(_render_widget(frame.left_ruler), LIGHT_PALETTE.selection)

    # 離れたら消える
    leave_event = QEvent(QEvent.Type.Leave)
    QApplication.sendEvent(vp, leave_event)
    assert frame.top_ruler.cursor_pos is None
    assert frame.left_ruler.cursor_pos is None
    assert not _has_color(_render_widget(frame.top_ruler), LIGHT_PALETTE.selection)
    assert not _has_color(_render_widget(frame.left_ruler), LIGHT_PALETTE.selection)

    # イベントフィルタは必ず False を返し、キャンバス上のクリック選択もそのまま効く
    assert frame.eventFilter(vp, move_event) is False
    assert frame.eventFilter(vp, leave_event) is False
    box_center = view.viewportTransform().map(QPointF(45.0, 40.0)).toPoint()
    QTest.mouseClick(vp, Qt.MouseButton.LeftButton, pos=box_center)
    QApplication.processEvents()
    assert view.selected_ids == ("b1",)


def test_update_icons_switches_ruler_colors_from_palette(qapp) -> None:
    page = Page(id="p1", name="論文用", width=180.0, height=100.0, kind="paper")
    frame = _make_ruler_frame(page)

    assert _has_color(_render_widget(frame.top_ruler), LIGHT_PALETTE.surface)
    assert _has_color(_render_widget(frame.corner), LIGHT_PALETTE.surface)

    frame.update_icons(DARK_PALETTE)
    QApplication.processEvents()

    for widget in (frame.top_ruler, frame.left_ruler, frame.corner):
        img = _render_widget(widget)
        assert _has_color(img, DARK_PALETTE.surface)
        assert not _has_color(img, LIGHT_PALETTE.surface)
