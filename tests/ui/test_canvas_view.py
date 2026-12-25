"""PageCanvasView の mm 座標系・アンカーズーム・fit_page・スライド目安・パンを検証する。"""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QFont, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QGraphicsSimpleTextItem

from folica.model.document import Document, Page
from folica.model.storage import load_document, save_document
from folica.ui.canvas import MM_TO_PX_BASE, PageCanvasView
from folica.ui.main_window import MainWindow
from folica.ui.theme import get_palette


def _make_view(page: Page) -> PageCanvasView:
    view = PageCanvasView()
    view.resize(800, 560)
    view.apply_palette(get_palette("light"))
    view.set_page(page, fit=True)
    view.show()
    QApplication.processEvents()
    return view


def _send_wheel(view: PageCanvasView, pos: QPointF, delta_y: int, modifiers: Qt.KeyboardModifier) -> None:
    vp = view.viewport()
    global_pos = QPointF(vp.mapToGlobal(pos.toPoint()))
    event = QWheelEvent(
        pos,
        global_pos,
        QPoint(0, 0),
        QPoint(0, delta_y),
        Qt.MouseButton.NoButton,
        modifiers,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(vp, event)
    QApplication.processEvents()


def test_scene_uses_mm_page_rect(qapp) -> None:
    page = Page(id="p1", name="論文用", width=180.0, height=100.0, kind="paper")
    view = _make_view(page)

    assert view.page_rect_item.rect() == QRectF(0.0, 0.0, 180.0, 100.0)
    assert view.px_per_mm == pytest.approx(view.zoom_factor * MM_TO_PX_BASE)


@pytest.mark.parametrize("anchor", [QPointF(160.0, 120.0), QPointF(640.0, 420.0)])
def test_zoom_at_keeps_anchor_scene_point_fixed(qapp, anchor: QPointF) -> None:
    page = Page(id="p1", name="論文用", width=180.0, height=100.0, kind="paper")
    view = _make_view(page)

    before_mm = view.scene_pos_from_viewport(anchor)
    before_zoom = view.zoom_factor

    # 拡大
    new_zoom = view.zoom_at(1.5, anchor)
    QApplication.processEvents()
    assert new_zoom > before_zoom
    after_in_px = view.viewportTransform().map(before_mm)
    assert abs(after_in_px.x() - anchor.x()) <= 1.0
    assert abs(after_in_px.y() - anchor.y()) <= 1.0

    # 縮小
    shrunk_zoom = view.zoom_at(0.5, anchor)
    QApplication.processEvents()
    assert shrunk_zoom < new_zoom
    after_out_px = view.viewportTransform().map(before_mm)
    assert abs(after_out_px.x() - anchor.x()) <= 1.0
    assert abs(after_out_px.y() - anchor.y()) <= 1.0


@pytest.mark.parametrize("anchor", [QPointF(180.0, 140.0), QPointF(620.0, 400.0)])
def test_ctrl_wheel_zooms_around_cursor_and_plain_wheel_does_not(qapp, anchor: QPointF) -> None:
    page = Page(id="p1", name="論文用", width=180.0, height=100.0, kind="paper")
    view = _make_view(page)
    base_zoom = view.zoom_factor

    # Ctrl なしホイールではズームが変わらない（通常スクロールになる）
    _send_wheel(view, anchor, 120, Qt.KeyboardModifier.NoModifier)
    assert view.zoom_factor == pytest.approx(base_zoom)

    # Ctrl+ホイールでカーソル位置中心に拡大（スクロール後の直前座標を基準にする）
    before_mm = view.scene_pos_from_viewport(anchor)
    _send_wheel(view, anchor, 240, Qt.KeyboardModifier.ControlModifier)
    assert view.zoom_factor > base_zoom
    after_in_px = view.viewportTransform().map(before_mm)
    assert abs(after_in_px.x() - anchor.x()) <= 1.0
    assert abs(after_in_px.y() - anchor.y()) <= 1.0

    # Ctrl+ホイールでカーソル位置中心に縮小
    zoomed_in = view.zoom_factor
    _send_wheel(view, anchor, -120, Qt.KeyboardModifier.ControlModifier)
    assert view.zoom_factor < zoomed_in
    after_out_px = view.viewportTransform().map(before_mm)
    assert abs(after_out_px.x() - anchor.x()) <= 1.0
    assert abs(after_out_px.y() - anchor.y()) <= 1.0


def test_fit_page_and_ctrl_zero_sync_zoom_label(qapp) -> None:
    window = MainWindow(theme="light")
    window.resize(1280, 720)
    window.show()
    QApplication.processEvents()

    view = window.canvas_view
    page = window.current_page
    vp = view.viewport()

    view.set_zoom(4.0)
    QApplication.processEvents()
    assert window.zoom_label.text() == "400%"

    # fit_page() でページ全体が収まりラベルが同期する
    fit_zoom = view.fit_page()
    QApplication.processEvents()
    top_left = view.viewportTransform().map(QPointF(0.0, 0.0))
    bottom_right = view.viewportTransform().map(QPointF(page.width, page.height))
    assert top_left.x() >= 0.0 and top_left.y() >= 0.0
    assert bottom_right.x() <= vp.width() and bottom_right.y() <= vp.height()
    assert window.zoom_label.text() == f"{round(fit_zoom * 100)}%"

    # Ctrl+0 でも同じくページ全体表示に戻る
    view.set_zoom(3.0)
    QApplication.processEvents()
    assert window.zoom_label.text() == "300%"
    QTest.keyClick(window, Qt.Key.Key_0, Qt.KeyboardModifier.ControlModifier)
    QApplication.processEvents()
    assert view.zoom_factor == pytest.approx(fit_zoom, rel=1e-3)
    assert window.zoom_label.text() == f"{round(view.zoom_factor * 100)}%"


def test_slide_title_guide_visibility_font_and_not_saved(qapp, tmp_path: Path) -> None:
    slide = Page(id="ps", name="スライド用", width=338.7, height=190.5, kind="slide")
    paper = Page(id="pp", name="論文用", width=180.0, height=100.0, kind="paper")
    view = _make_view(paper)

    guide = view.slide_guide_group
    assert guide is not None
    assert not guide.isVisible()

    view.set_page(slide, fit=True)
    QApplication.processEvents()
    assert guide.isVisible()

    text_items = [item for item in guide.childItems() if isinstance(item, QGraphicsSimpleTextItem)]
    assert len(text_items) == 1
    font = text_items[0].font()
    assert font.pixelSize() == 100
    assert font.hintingPreference() == QFont.HintingPreference.PreferNoHinting
    assert text_items[0].scale() < 0.2

    # 論文ページに戻すと非表示になる
    view.set_page(paper, fit=True)
    assert not guide.isVisible()

    # 保存して読み直しても Page.items に目安が混入しない
    doc = Document(pages=(slide, paper))
    target = tmp_path / "slide_guide.folica"
    save_document(doc, target)
    loaded = load_document(target)
    assert loaded == doc
    assert loaded.pages[0].items == ()
    assert loaded.pages[1].items == ()


def test_space_drag_pans_canvas(qapp) -> None:
    page = Page(id="p1", name="論文用", width=180.0, height=100.0, kind="paper")
    view = _make_view(page)
    view.set_zoom(2.0)
    view.setFocus()
    QApplication.processEvents()

    hbar = view.horizontalScrollBar()
    vbar = view.verticalScrollBar()
    start_h, start_v = hbar.value(), vbar.value()

    vp = view.viewport()
    QTest.keyPress(view, Qt.Key.Key_Space)
    QTest.mousePress(vp, Qt.MouseButton.LeftButton, pos=QPoint(400, 300))
    QTest.mouseMove(vp, QPoint(320, 240))
    QTest.mouseRelease(vp, Qt.MouseButton.LeftButton, pos=QPoint(320, 240))
    QTest.keyRelease(view, Qt.Key.Key_Space)
    QApplication.processEvents()

    assert hbar.value() == start_h + 80
    assert vbar.value() == start_v + 60


def test_page_fits_window_until_user_zooms(qapp) -> None:
    window = MainWindow()
    window.resize(1280, 720)
    window.show()
    QApplication.processEvents()
    view = window.canvas_view
    opened = view.zoom_factor
    assert view.fit_page() == pytest.approx(opened)

    window.resize(1600, 900)
    QApplication.processEvents()
    assert view.zoom_factor > opened

    view.set_zoom(2.0)
    window.resize(1280, 720)
    QApplication.processEvents()
    assert view.zoom_factor == pytest.approx(2.0)
