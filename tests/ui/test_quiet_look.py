"""図より目立たない印、折りたためるシート一覧、道具の絵と名前。"""

from __future__ import annotations

import re

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractGraphicsShapeItem, QGraphicsLineItem, QGraphicsScene, QWidget

from folica.model.align import SnapGuide
from folica.model.document import Box, Page, Stroke
from folica.model.geometry import Rect
from folica.ui.canvas.marks import BASIS_LINE_PX, SELECTION_COLOR, CrispLineItem, CrispRectItem
from folica.ui.canvas.overlay import CanvasOverlay
from folica.ui.icons import ICONS_DIR
from folica.ui.main_window import MainWindow
from folica.ui.sheet_list import FOLDED_WIDTH, SHEET_LIST_WIDTH, SheetList
from folica.ui.tool_rail import ToolRail


def _pages(count: int) -> tuple[Page, ...]:
    return tuple(Page(id=f"s{i}", name="図", width=180, height=100) for i in range(count))


def test_marks_are_thin(qapp) -> None:
    scene = QGraphicsScene()
    overlay = CanvasOverlay(scene)
    box = Box("b", "四角", kind="rect", x=10, y=10, w=60, h=40, fill="#FFFFFF", stroke=Stroke("#000000", 1))
    overlay.set_selection(Page("p", "図", 180, 100, items=(box,)), (box,))
    overlay.set_guides((SnapGuide("x", 10.0),))
    overlay.set_basis_rect(Rect(10, 10, 60, 40))
    marks = [i for i in scene.items() if isinstance(i, QAbstractGraphicsShapeItem | QGraphicsLineItem)]
    assert len(marks) > 9
    assert max(m.pen().widthF() for m in marks) == BASIS_LINE_PX <= 1.5
    outline = [m for m in marks if isinstance(m, CrispRectItem) and m.rect().width() == 60 and m.pen().widthF() == 1.0]
    assert [m.pen().color().name().upper() for m in outline] == [SELECTION_COLOR]
    assert any(isinstance(m, CrispLineItem) for m in marks)


def test_the_two_select_tools_share_one_arrow() -> None:
    filled, hollow = ((ICONS_DIR / f"{n}.svg").read_text(encoding="utf-8") for n in ("pointer", "pointer2"))
    assert re.findall(r' d="([^"]+)"', filled) == re.findall(r' d="([^"]+)"', hollow)
    assert '<path d="' in filled and 'fill="currentColor"' in filled and 'fill="currentColor"' not in hollow


def test_tool_tips_are_only_the_name_and_key(qapp) -> None:
    tips = {tid: b.toolTip() for tid, b, _icon in ToolRail()._icon_buttons}
    assert tips["select"] == "選択 (V)" and tips["direct"] == "ダイレクト選択 (A)" and tips["parts"] == "部品集"
    assert not any("\n" in t for t in tips.values())


def test_folded_list_keeps_numbers_that_still_open_sheets(qapp) -> None:
    host = QWidget()
    host.resize(300, 400)
    sheets = SheetList(host)
    sheets.resize(SHEET_LIST_WIDTH, 400)
    sheets.set_sheets(_pages(3), "s0")
    host.show()
    sheets.fold_button.click()
    qapp.processEvents()
    assert sheets.is_folded and sheets.width() == FOLDED_WIDTH
    card = sheets.card_for("s2")
    assert card.number_label.isVisible() and not card.thumb_label.isVisible()
    assert sheets.add_button.isVisible() and not sheets.delete_button.isVisible()
    asked: list[str] = []
    sheets.sheet_selected.connect(asked.append)
    QTest.mouseClick(card, Qt.MouseButton.LeftButton)
    assert asked == ["s2"]
    sheets.set_sheets(_pages(4), "s3")  # たたんだまま足したシートも、番号だけ
    qapp.processEvents()
    assert sheets.card_for("s3").number_label.isVisibleTo(host) and not sheets.card_for("s3").thumb_label.isVisibleTo(host)
    assert SheetList().is_folded  # 次に開いた窓でも、そのまま
    sheets.fold_button.click()
    assert sheets.width() == SHEET_LIST_WIDTH and sheets.card_for("s3").thumb_label.isVisible()


def test_folding_gives_the_room_to_the_canvas(qapp) -> None:
    window = MainWindow()
    window.show()
    qapp.processEvents()
    before = window.canvas_view.width()
    window.sheet_list.fold_button.click()
    qapp.processEvents()
    assert window.canvas_view.width() == before + SHEET_LIST_WIDTH - FOLDED_WIDTH
    window.close()


