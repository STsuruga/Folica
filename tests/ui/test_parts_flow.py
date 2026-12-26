"""部品集の一覧から置く・登録する・受け渡す。まとまりの大きさを引いて変える。"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from folica.model.document import Box, Curve, Graph, Page, Project, RichText, Run, Stroke, Text
from folica.model.geometry import selection_bounds
from folica.model.numbering import number_page_graphs
from folica.model.part_library import OWN_SET, SUFFIX
from folica.powerpoint.page_shapes import build_page
from folica.render.fake import FakeRenderer
from folica.ui.main_window import MainWindow
from folica.ui.parts_panel import EMPTY_OWN, draw_part


@pytest.fixture
def window(qapp, tmp_path: Path):
    made = MainWindow(theme="light", renderer=FakeRenderer())
    made.resize(1300, 1000)
    made.show()
    made.errors = []
    made._show_error = lambda title, text: made.errors.append((title, text))
    made.parts.start(tmp_path / "parts")
    made.parts.ask_name = lambda title, first: "装置"
    made.parts.ask_yes = lambda text, yes: True
    yield made
    made.confirm_discard_or_save = lambda: True
    made.close()


def _open(window) -> None:
    button = next(b for tid, b, _i in window.tool_rail._icon_buttons if tid == "parts")
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)


def _choose(window, name: str) -> None:
    box = window.parts_panel.set_box
    box.setCurrentIndex(box.findText(name))
    box.activated.emit(box.currentIndex())


def _names(window) -> list[str]:
    return [window.parts_panel.list.item(i).text() for i in range(window.parts_panel.list.count())]


def _click_part(window, index: int = 0) -> None:
    items = window.parts_panel.list
    window.repaint()
    QTest.mouseClick(items.viewport(), Qt.MouseButton.LeftButton, pos=items.visualItemRect(items.item(index)).center())


def _bounds(window):
    items = {i.id: i for i in window.current_page.items}
    return selection_bounds([items[i] for i in window.selected_ids], items_by_id=items)


def test_the_button_opens_and_closes_the_list(window) -> None:
    assert window.parts_panel.isHidden()
    _open(window)
    assert not window.parts_panel.isHidden() and "ビーカー" in _names(window)
    assert window.tool_rail.active_tool_id == "select"
    _open(window)
    assert window.parts_panel.isHidden()


def test_a_click_places_a_part_and_undo_takes_it_back(window) -> None:
    _open(window)
    _click_part(window)
    items = window.current_page.items
    assert items and set(window.selected_ids) == {i.id for i in items} and len({i.group for i in items}) == 1
    assert (_bounds(window).cx, _bounds(window).cy) == pytest.approx((90.0, 50.0), abs=1.0)
    first = _bounds(window)
    _click_part(window)  # ダブルクリックの2回目
    assert window.current_page.items == items
    window.parts.place(window.parts.current_set.parts[0].id)
    assert _bounds(window).x == pytest.approx(first.x + 4.0)
    window.undo()
    window.undo()
    assert not window.current_page.items


def test_parts_are_twice_as_large_on_a_slide(window) -> None:
    window.apply_document(replace(window.document, pages=(Page("s", "スライド用", 338.7, 190.5, "slide"),)))
    window.parts.reload()
    part = window.parts.current_set.parts[0]
    window.parts.place(part.id)
    assert _bounds(window).w == pytest.approx((part.width - 1.0) * 2)
    curve = next(i for i in window.current_page.items if isinstance(i, Curve) and i.name == "ガラス")
    assert curve.stroke.width_pt == pytest.approx(1.6)


def test_register_reuse_rename_and_remove(window) -> None:
    _open(window)
    _choose(window, OWN_SET)
    assert _names(window) == [] and window.parts_panel.hint.text() == EMPTY_OWN
    page = replace(window.current_page, items=(
        Box("a", "左", "rect", 10.0, 10.0, 20.0, 10.0, stroke=Stroke("#000000", 1.0)), Box("b", "右", "rect", 40.0, 10.0, 20.0, 10.0)))
    window.apply_document(replace(window.document, pages=(page,)))
    window.canvas_view.set_selected_ids(("a", "b"))
    window.parts_panel.register_button.click()
    assert _names(window) == ["装置"] and not window.errors
    window.parts.place(window.parts.current_set.parts[0].id)
    assert len(window.current_page.items) == 4 and _bounds(window).w == pytest.approx(50.0)

    part_id = window.parts.current_set.parts[0].id
    window.parts.ask_name = lambda title, first: first + "2"
    window.parts_panel.part_menu(part_id).actions()[0].trigger()
    assert _names(window) == ["装置2"]
    window.parts_panel.part_menu(part_id).actions()[1].trigger()
    assert _names(window) == [] and len(window.current_page.items) == 4


def test_a_graph_cannot_be_registered_and_says_why(window) -> None:
    graph = Graph("g", "グラフ", 10.0, 10.0, 50.0, 40.0, "pr")
    page = replace(window.current_page, items=(graph,))
    window.apply_document(replace(window.document, pages=(page,), projects={"pr": Project("pr", "x.gra", b"data")}))
    window.canvas_view.set_selected_ids(("g",))
    window.parts.ask_name = lambda *_: pytest.fail("名前を聞く前に断る")
    assert not window.parts.register()
    assert "グラフは部品にできません" in window.toast_label.text()


def test_hand_over_and_receive(window, tmp_path: Path) -> None:
    window.parts.reload()
    window.parts.place(window.parts.current_set.parts[0].id)
    window.parts.register()
    target = tmp_path / f"研究室{SUFFIX}"
    window.parts.choose_export = lambda name: target
    window.parts.choose_import = lambda: target
    assert window.parts.export() and window.parts.bring_in()
    assert window.parts.current_set.name == "研究室" and _names(window) == ["装置"]
    assert window.parts_panel.part_menu(window.parts.current_set.parts[0].id) is None  # もらった部品は、1つずつは変えない
    assert window.parts.remove_set() and window.parts_panel.set_box.findText("研究室") == -1 and target.exists()
    target.write_bytes(b"broken")
    assert not window.parts.bring_in() and window.errors[-1][0] == "部品集を読み込めませんでした"


def test_every_built_in_part_draws_and_goes_to_powerpoint(window) -> None:
    window.parts.reload()
    for shown in window.parts._sets[:4]:
        for part in shown.parts:
            image = draw_part(part, 72).toImage()
            colors = {image.pixel(x, y) for x in range(0, 72, 2) for y in range(0, 72, 2)}
            assert len(colors) > 2, part.name
            made = build_page(part, {})
            assert not made.skipped, part.name


def _drag(window, start: tuple[float, float], end: tuple[float, float]) -> None:
    vp = window.canvas_view.viewport()
    points = [window.canvas_view.mapFromScene(QPointF(*p)) for p in (start, end)]
    points.insert(1, points[0] + QPoint(6, 6))
    kinds = (QEvent.Type.MouseButtonPress, QEvent.Type.MouseMove, QEvent.Type.MouseMove, QEvent.Type.MouseButtonRelease)
    for kind, at in zip(kinds, (*points, points[-1]), strict=True):
        held = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseButtonRelease else Qt.MouseButton.LeftButton
        button = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseMove else Qt.MouseButton.LeftButton
        event = QMouseEvent(kind, QPointF(at), QPointF(vp.mapToGlobal(at)), button, held, Qt.KeyboardModifier.AltModifier)
        QApplication.sendEvent(vp, event)


def test_a_group_is_resized_by_its_corner_in_one_step(window) -> None:
    window.parts.reload()
    window.parts.place(window.parts.current_set.parts[0].id)
    before, items = _bounds(window), window.current_page.items
    _drag(window, (before.right, before.bottom), (before.right + before.w, before.bottom + before.h))
    after = _bounds(window)
    assert after.w == pytest.approx(before.w * 2, rel=0.03) and after.w / after.h == pytest.approx(before.w / before.h)
    assert (after.x, after.y) == pytest.approx((before.x, before.y))
    assert [i.stroke for i in window.current_page.items] == [i.stroke for i in items]
    window.undo()
    assert window.current_page.items == items


def test_no_handles_for_a_group_in_the_direct_tool(window) -> None:
    window.parts.reload()
    ids = window.parts.place(window.parts.current_set.parts[0].id)
    assert len(window.canvas_view.overlay_layer.handle_positions) == 8
    window.set_active_tool("direct")
    window.canvas_view.set_selected_ids(ids)
    assert not window.canvas_view.overlay_layer.handle_positions


def test_numbering_after_placing_a_registered_number_keeps_the_part(window) -> None:
    rich = RichText(((Run("(a)"),),), "Arial", 10.0, "#000000", "left")
    page = replace(window.current_page, items=(Text("t", "番号", 5.0, 5.0, rich, number=True),))
    window.apply_document(replace(window.document, pages=(page,)))
    window.canvas_view.set_selected_ids(("t",))
    window.parts.register()
    window.parts.place(window.parts.current_set.parts[0].id)
    placed = window.current_page.items[-1]
    graph = Graph("g", "グラフ", 60.0, 40.0, 50.0, 40.0, "pr")
    doc = replace(window.document, pages=(replace(window.current_page, items=(*window.current_page.items, graph)),),
                  projects={"pr": Project("pr", "x.gra", b"data")})
    assert placed in number_page_graphs(doc, page.id).pages[0].items
