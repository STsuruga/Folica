"""SheetList の表示・縮小絵・選択・ドラッグ並べ替え・自動スクロール・キーボード操作を検証する。"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLineEdit, QScrollArea, QWidget

from folica.model.document import Page
from folica.ui.sheet_list import NUMBER_WIDTH, SHEET_LIST_WIDTH, THUMB_MAX_HEIGHT, THUMB_MIN_HEIGHT, THUMB_WIDTH, SheetCard, SheetList
from folica.ui.theme import get_palette


def _pages(count: int, *, width: float = 180.0, height: float = 100.0) -> tuple[Page, ...]:
    return tuple(Page(id=f"s{i + 1}", name=f"シート{i + 1}", width=width, height=height) for i in range(count))


def _make_list(pages: tuple[Page, ...], current_id: str, *, height: int = 400) -> SheetList:
    widget = SheetList()
    widget.resize(SHEET_LIST_WIDTH, height)
    widget.set_sheets(pages, current_id)
    widget.show()
    QApplication.processEvents()
    return widget


def _send_mouse_move(target: QWidget, pos: QPoint, *, buttons: Qt.MouseButton = Qt.MouseButton.LeftButton) -> None:
    local = QPointF(pos)
    global_pt = QPointF(target.mapToGlobal(pos))
    event = QMouseEvent(
        QEvent.Type.MouseMove,
        local,
        local,
        global_pt,
        Qt.MouseButton.NoButton,
        buttons,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(target, event)
    QApplication.processEvents()


def _solid_image(color: str, width: int = 184, height: int = 102) -> QImage:
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(QColor(color))
    return image


def test_sheet_list_structure_buttons_and_icons(qapp) -> None:
    pages = _pages(2)
    widget = _make_list(pages, "s1")

    assert isinstance(widget, QFrame)
    assert widget.objectName() == "sheetList"
    assert widget.width() == SHEET_LIST_WIDTH
    assert isinstance(widget.scroll_area, QScrollArea)
    assert widget.scroll_area.objectName() == "sheetScroll"

    expected = (
        (widget.add_button, "シートを足す"),
        (widget.duplicate_button, "シートを複製"),
        (widget.delete_button, "シートを消す"),
    )
    for button, tip in expected:
        assert button.property("role") == "icon"
        assert button.width() >= 32 and button.height() >= 32
        assert button.focusPolicy() == Qt.FocusPolicy.TabFocus
        assert button.cursor().shape() == Qt.CursorShape.PointingHandCursor
        assert button.toolTip() == tip
        assert not button.icon().isNull()

    # 下ボタンの押下でそれぞれの合図が出る
    added: list[bool] = []
    duplicated: list[bool] = []
    deleted: list[bool] = []
    widget.add_requested.connect(lambda: added.append(True))
    widget.duplicate_requested.connect(lambda: duplicated.append(True))
    widget.delete_requested.connect(lambda: deleted.append(True))

    QTest.mouseClick(widget.add_button, Qt.MouseButton.LeftButton)
    QTest.mouseClick(widget.duplicate_button, Qt.MouseButton.LeftButton)
    QTest.mouseClick(widget.delete_button, Qt.MouseButton.LeftButton)
    assert added == [True]
    assert duplicated == [True]
    assert deleted == [True]

    # 配色切替でもアイコンが正常に更新される
    widget.update_icons(get_palette("dark"))
    for button, _tip in expected:
        assert not button.icon().isNull()


def test_single_sheet_disables_delete_and_card_dimensions_clamp(qapp) -> None:
    # 1 枚だけのときは消すボタンを押せない
    one = (Page(id="only", name="1枚", width=180.0, height=100.0),)
    widget = _make_list(one, "only")
    assert not widget.delete_button.isEnabled()
    assert widget.add_button.isEnabled()
    assert widget.duplicate_button.isEnabled()

    # 極端に横長・縦長・通常の比率で高さが 24〜160 に収まる
    mixed = (
        Page(id="wide", name="横長", width=500.0, height=20.0),
        Page(id="normal", name="標準", width=180.0, height=100.0),
        Page(id="tall", name="縦長", width=50.0, height=200.0),
    )
    widget.set_sheets(mixed, "normal")
    QApplication.processEvents()
    assert widget.delete_button.isEnabled()

    expected_heights = {
        "wide": THUMB_MIN_HEIGHT,
        "normal": round(THUMB_WIDTH * 100.0 / 180.0),
        "tall": THUMB_MAX_HEIGHT,
    }
    for idx, page in enumerate(mixed):
        card = widget.findChild(SheetCard, f"sheetCard_{page.id}")
        assert card is not None
        assert card.property("role") == "sheetCard"
        assert bool(card.property("active")) is (page.id == "normal")
        assert card.number_label.width() == NUMBER_WIDTH
        assert card.number_label.text() == str(idx + 1)
        assert card.thumb_label.width() == THUMB_WIDTH
        assert card.thumb_label.height() == expected_heights[page.id]
        assert card.height() >= 32


def test_set_sheets_reuses_cards_when_order_and_sizes_match(qapp) -> None:
    pages = _pages(6)
    widget = _make_list(pages, "s1", height=200)
    before_cards = {p.id: widget.card_for(p.id) for p in pages}

    # id の並びと大きさが同じなら作り直さず active だけ替える
    widget.set_sheets(pages, "s3")
    QApplication.processEvents()
    for page in pages:
        card = widget.card_for(page.id)
        assert card is before_cards[page.id]
        assert bool(card.property("active")) is (page.id == "s3")

    # 大きさが変わったら作り直す
    resized = tuple(Page(id=p.id, name=p.name, width=89.0, height=60.0) for p in pages)
    widget.set_sheets(resized, "s3")
    QApplication.processEvents()
    for page in resized:
        card = widget.card_for(page.id)
        assert card is not None
        assert card is not before_cards[page.id]
        assert card.thumb_label.height() == round(THUMB_WIDTH * 60.0 / 89.0)


def test_thumbnail_defaults_to_white_paper_and_replaces_safely(qapp) -> None:
    pages = _pages(2)
    widget = _make_list(pages, "s1")
    card1 = widget.card_for("s1")
    card2 = widget.card_for("s2")
    assert card1 is not None and card2 is not None

    # 絵が来るまでは白い紙
    initial_img = card1.thumb_label.pixmap().toImage()
    assert not initial_img.isNull()
    assert initial_img.pixelColor(initial_img.width() // 2, initial_img.height() // 2) == QColor("#FFFFFF")

    # 無い id は無視する
    widget.set_thumbnail("missing", _solid_image("#2563EB"))
    still_white = card1.thumb_label.pixmap().toImage()
    assert still_white.pixelColor(still_white.width() // 2, still_white.height() // 2) == QColor("#FFFFFF")

    # 差し替え後、対象のカードだけ絵が変わる
    widget.set_thumbnail("s1", _solid_image("#0F4C5C"))
    replaced = card1.thumb_label.pixmap().toImage()
    assert replaced.pixelColor(replaced.width() // 2, replaced.height() // 2) == QColor("#0F4C5C")
    other = card2.thumb_label.pixmap().toImage()
    assert other.pixelColor(other.width() // 2, other.height() // 2) == QColor("#FFFFFF")

    # 空の画像が来たら白い紙に戻る
    widget.set_thumbnail("s1", QImage())
    cleared = card1.thumb_label.pixmap().toImage()
    assert cleared.pixelColor(cleared.width() // 2, cleared.height() // 2) == QColor("#FFFFFF")


def test_auto_scrolls_only_when_selected_sheet_changes(qapp) -> None:
    pages = _pages(12)
    widget = _make_list(pages, "s1", height=220)
    vbar = widget.scroll_area.verticalScrollBar()
    assert vbar.maximum() > 0

    # 選ばれたシートが下のシートへ変わると、見える位置まで自動で送る
    widget.set_sheets(pages, "s12")
    QApplication.processEvents()
    card12 = widget.card_for("s12")
    assert card12 is not None
    vp = widget.scroll_area.viewport()
    top_in_vp = card12.mapTo(vp, QPoint(0, 0)).y()
    bottom_in_vp = card12.mapTo(vp, QPoint(0, card12.height())).y()
    assert top_in_vp >= 0 and bottom_in_vp <= vp.height()

    # 手動で上へ送った後、同じ current_id で set_sheets を呼んでも送った位置を保ったままにする
    vbar.setValue(0)
    QApplication.processEvents()
    widget.set_sheets(pages, "s12")
    QApplication.processEvents()
    assert vbar.value() == 0


def test_click_selects_on_release_and_drag_reorders_without_selecting(qapp) -> None:
    pages = _pages(4)
    widget = _make_list(pages, "s1", height=400)
    selected: list[str] = []
    moved: list[tuple[str, int]] = []
    widget.sheet_selected.connect(selected.append)
    widget.moved.connect(lambda pid, idx: moved.append((pid, idx)))

    card2 = widget.card_for("s2")
    assert card2 is not None
    center = card2.rect().center()

    # 押しただけでは出ず、離したときに sheet_selected が出る
    QTest.mousePress(card2, Qt.MouseButton.LeftButton, pos=center)
    assert selected == []
    QTest.mouseRelease(card2, Qt.MouseButton.LeftButton, pos=center)
    assert selected == ["s2"]
    assert moved == []

    # startDragDistance 以内の動きなら並べ替えにならずクリック扱い
    selected.clear()
    threshold = QApplication.startDragDistance()
    drop_line = widget.findChild(QFrame, "sheetDropLine")
    assert drop_line is not None
    within = QPoint(center.x(), center.y() + threshold)
    QTest.mousePress(card2, Qt.MouseButton.LeftButton, pos=center)
    _send_mouse_move(card2, within)
    assert not drop_line.isVisible()
    QTest.mouseRelease(card2, Qt.MouseButton.LeftButton, pos=within)
    assert selected == ["s2"]
    assert moved == []

    # 並べ替え: s1(0番) を s3 の下まで引いて離すと moved("s1", 2) が出て sheet_selected は出ない
    selected.clear()
    card1 = widget.card_for("s1")
    card3 = widget.card_for("s3")
    assert card1 is not None and card3 is not None
    assert not drop_line.isVisible()

    start = card1.rect().center()
    below_card3_in_card1 = card1.mapFromGlobal(card3.mapToGlobal(QPoint(card3.width() // 2, card3.height() - 2)))
    QTest.mousePress(card1, Qt.MouseButton.LeftButton, pos=start)
    _send_mouse_move(card1, below_card3_in_card1)
    assert drop_line.isVisible()
    QTest.mouseRelease(card1, Qt.MouseButton.LeftButton, pos=below_card3_in_card1)
    QApplication.processEvents()

    assert not drop_line.isVisible()
    assert moved == [("s1", 2)]
    assert selected == []

    # 上向きへの並べ替え: s4(3番) を s1 の上まで引くと moved("s4", 0)
    moved.clear()
    card4 = widget.card_for("s4")
    assert card4 is not None
    start4 = card4.rect().center()
    above_card1_in_card4 = card4.mapFromGlobal(card1.mapToGlobal(QPoint(card1.width() // 2, 2)))
    QTest.mousePress(card4, Qt.MouseButton.LeftButton, pos=start4)
    _send_mouse_move(card4, above_card1_in_card4)
    assert drop_line.isVisible()
    QTest.mouseRelease(card4, Qt.MouseButton.LeftButton, pos=above_card1_in_card4)
    QApplication.processEvents()

    assert moved == [("s4", 0)]
    assert selected == []


def test_drag_same_position_and_escape_cancel_emit_nothing(qapp) -> None:
    # 別の部品にフォーカスがある状態でも Esc でドラッグを取りやめられることを確かめる
    container = QWidget()
    layout = QHBoxLayout(container)
    pages = _pages(4)
    widget = SheetList(container)
    widget.set_sheets(pages, "s1")
    other = QLineEdit(container)
    layout.addWidget(widget)
    layout.addWidget(other)
    container.resize(400, 400)
    container.show()
    other.setFocus()
    QApplication.processEvents()

    selected: list[str] = []
    moved: list[tuple[str, int]] = []
    widget.sheet_selected.connect(selected.append)
    widget.moved.connect(lambda pid, idx: moved.append((pid, idx)))

    card2 = widget.card_for("s2")
    card4 = widget.card_for("s4")
    drop_line = widget.findChild(QFrame, "sheetDropLine")
    assert card2 is not None and card4 is not None and drop_line is not None

    # 動かした後に元の場所へ戻すと、線も消えて離しても moved も sheet_selected も出ない
    start = card2.rect().center()
    far = card2.mapFromGlobal(card4.mapToGlobal(card4.rect().center()))
    QTest.mousePress(card2, Qt.MouseButton.LeftButton, pos=start)
    _send_mouse_move(card2, far)
    assert drop_line.isVisible()
    _send_mouse_move(card2, start)
    assert not drop_line.isVisible()
    QTest.mouseRelease(card2, Qt.MouseButton.LeftButton, pos=start)
    QApplication.processEvents()
    assert moved == []
    assert selected == []

    # ドラッグ中に Esc(別部品にフォーカスあり)で取りやめ、離しても何も出ない
    QTest.mousePress(card2, Qt.MouseButton.LeftButton, pos=start)
    _send_mouse_move(card2, far)
    assert drop_line.isVisible()
    QTest.keyClick(other, Qt.Key.Key_Escape)
    QApplication.processEvents()
    assert not drop_line.isVisible()
    QTest.mouseRelease(card2, Qt.MouseButton.LeftButton, pos=far)
    QApplication.processEvents()
    assert moved == []
    assert selected == []


def test_drag_near_list_edges_scrolls_automatically(qapp) -> None:
    pages = _pages(12)
    widget = _make_list(pages, "s1", height=220)
    vbar = widget.scroll_area.verticalScrollBar()
    vp = widget.scroll_area.viewport()
    assert vbar.maximum() > 0

    # 下端に近づけると下へ送る
    card1 = widget.card_for("s1")
    assert card1 is not None
    start = card1.rect().center()
    near_bottom = card1.mapFromGlobal(vp.mapToGlobal(QPoint(vp.width() // 2, vp.height() - 4)))
    QTest.mousePress(card1, Qt.MouseButton.LeftButton, pos=start)
    _send_mouse_move(card1, near_bottom)
    assert vbar.value() > 0
    QTest.keyClick(widget, Qt.Key.Key_Escape)
    QTest.mouseRelease(card1, Qt.MouseButton.LeftButton, pos=near_bottom)
    QApplication.processEvents()

    # 下へ送った状態から上端に近づけると上へ送る
    vbar.setValue(vbar.maximum())
    QApplication.processEvents()
    before_up = vbar.value()
    card12 = widget.card_for("s12")
    assert card12 is not None
    start12 = card12.rect().center()
    near_top = card12.mapFromGlobal(vp.mapToGlobal(QPoint(vp.width() // 2, 4)))
    QTest.mousePress(card12, Qt.MouseButton.LeftButton, pos=start12)
    _send_mouse_move(card12, near_top)
    assert vbar.value() < before_up
    QTest.keyClick(widget, Qt.Key.Key_Escape)
    QTest.mouseRelease(card12, Qt.MouseButton.LeftButton, pos=near_top)
    QApplication.processEvents()


def test_keyboard_navigation_and_selection_on_focused_cards(qapp) -> None:
    pages = _pages(3)
    widget = _make_list(pages, "s1", height=400)
    selected: list[str] = []
    widget.sheet_selected.connect(selected.append)

    card1 = widget.card_for("s1")
    card2 = widget.card_for("s2")
    card3 = widget.card_for("s3")
    assert card1 is not None and card2 is not None and card3 is not None

    card1.setFocus()
    QApplication.processEvents()

    # 先頭で上を押しても動かない
    QTest.keyClick(card1, Qt.Key.Key_Up)
    assert selected == []
    assert card1.hasFocus()

    # 下で次のシートへ移り、もう一度下で末尾へ
    QTest.keyClick(card1, Qt.Key.Key_Down)
    assert card2.hasFocus()
    assert selected == ["s2"]

    QTest.keyClick(card2, Qt.Key.Key_Down)
    assert card3.hasFocus()
    assert selected == ["s2", "s3"]

    # 末尾で下を押しても動かない
    QTest.keyClick(card3, Qt.Key.Key_Down)
    assert card3.hasFocus()
    assert selected == ["s2", "s3"]

    # 上で前のシートへ戻る
    QTest.keyClick(card3, Qt.Key.Key_Up)
    assert card2.hasFocus()
    assert selected == ["s2", "s3", "s2"]

    # Enter と Space でフォーカス中のシートを選ぶ
    selected.clear()
    QTest.keyClick(card2, Qt.Key.Key_Return)
    QTest.keyClick(card2, Qt.Key.Key_Enter)
    QTest.keyClick(card2, Qt.Key.Key_Space)
    assert selected == ["s2", "s2", "s2"]
