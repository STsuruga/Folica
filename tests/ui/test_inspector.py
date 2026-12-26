"""InspectorPanel と MainWindow 連動の設定欄・寸法線・打ちかけ確定・ロック保護を検証する。"""

from __future__ import annotations

from dataclasses import replace

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QApplication, QComboBox, QLabel, QLineEdit, QPushButton

from folica.model.document import Arrow, Box, Curve, Document, Graph, Page, Project, RichText, Run, Stroke, Text
from folica.ui.inspector.fields import CheckField, ColorField, SectionCard, installed_fonts
from folica.ui.inspector.sections import ItemSection
from folica.ui.main_window import MainWindow


def _make_window(items: tuple, *, projects: dict | None = None) -> MainWindow:
    page = Page(id="p1", name="論文用", width=180.0, height=100.0, kind="paper", items=items)
    window = MainWindow(theme="light")
    window.resize(1280, 720)
    window._replace_document(Document(pages=(page,), projects=projects or {}), None)
    window.show()
    QApplication.processEvents()
    return window


def _by_id(window: MainWindow, item_id: str):
    return next(i for i in window.current_page.items if i.id == item_id)


def _commit_text(edit: QLineEdit, text: str) -> None:
    edit.setFocus()
    edit.selectAll()
    QTest.keyClicks(edit, text)
    QTest.keyClick(edit, Qt.Key.Key_Return)
    QApplication.processEvents()


def _active_sec(window: MainWindow) -> ItemSection:
    sec = window.inspector._sections[window.inspector._active_kind]
    assert isinstance(sec, ItemSection)
    return sec


def _vp_pt(window: MainWindow, x_mm: float, y_mm: float) -> QPoint:
    return window.canvas_view.viewportTransform().map(QPointF(x_mm, y_mm)).toPoint()


def _rich(text: str, size_pt: float = 8.0, font: str = "Arial", color: str = "#111111") -> RichText:
    return RichText(((Run(text),),), font, size_pt, color)


def test_every_font_of_this_pc_can_be_chosen(qapp) -> None:
    everything = installed_fonts()
    assert len(everything) == len(set(everything)) and not [n for n in everything if n.startswith("@")]
    window = _make_window((Text(id="t", name="文字", x=10.0, y=10.0, text=_rich("あ", font=everything[-1])),))
    window.canvas_view.set_selected_ids(("t",))
    combo = next(c for c in window.inspector.findChildren(QComboBox) if c.isVisible() and c.findData(everything[-1]) >= 0)
    names = [combo.itemData(i) for i in range(combo.count()) if combo.itemData(i)]
    assert set(everything) <= set(names) and len(names) == len(set(names))
    assert combo.currentData() == everything[-1] and names.index("Arial") < 12  # よく使うものは上


def test_font_of_all_graphs_on_the_page(qapp) -> None:
    graphs = tuple(
        Graph(id=f"g{i}", name="グラフ", x=10.0 + i * 60, y=10.0, w=50.0, h=40.0, project="j1", font=font, locked=i == 1)
        for i, font in enumerate(("Meiryo", None)))
    note = Text("t", "文字", 5.0, 80.0, _rich("説明"))
    window = _make_window((*graphs, note), projects={"j1": Project(id="j1", file_name="a.gra", data=b"g")})
    combo = window.inspector.findChild(QComboBox, "allGraphsFontCombo")
    assert combo is not None and combo.isEnabled() and combo.currentIndex() == -1  # 違う書体が混ざっている

    window.inspector.width_input.setText("170")  # 打ちかけの値も捨てない
    window.inspector.width_input.setModified(True)
    combo.setCurrentIndex(combo.findData("Arial"))
    assert [_by_id(window, g.id).font for g in graphs] == ["Arial", "Arial"] and window.current_page.width == 170.0
    assert combo.currentData() == "Arial" and _by_id(window, "t") == note
    assert window.undo() and [_by_id(window, g.id).font for g in graphs] == ["Meiryo", None]

    combo.setCurrentIndex(combo.findData(None))
    assert [_by_id(window, g.id).font for g in graphs] == [None, None] and combo.currentText() == "Graphica のまま"
    window._replace_document(Document(pages=(Page(id="p", name="空", width=100.0, height=100.0),)), None)
    assert not combo.isEnabled()


def test_page_graph_and_text_sections(qapp, monkeypatch) -> None:
    monkeypatch.setattr(ColorField, "_pick_color", lambda _self, _init: QColor("#123456"))
    proj = Project(id="j1", file_name="a.gra", data=b"g")
    g1 = Graph(id="g1", name="グラフ1", x=10.0, y=10.0, w=60.0, h=40.0, project="j1", font_pt=8.0, font="MissingFontXYZ")
    g2 = Graph(id="g2", name="グラフ2", x=80.0, y=10.0, w=50.0, h=35.0, project="j1", font_pt=10.0, locked=True)
    g_hid = Graph(id="gh", name="隠G", x=0.0, y=0.0, w=20.0, h=20.0, project="j1", hidden=True)
    t1 = Text(id="t1", name="文字1", x=20.0, y=60.0, text=_rich("hello", 9.0))
    window = _make_window((g1, g2, g_hid, t1), projects={"j1": proj})
    insp = window.inspector

    # 選択なし: 混在で空、一括変更で locked 含む全グラフが 1 履歴で変わる、グラフ全選択(非表示除外)
    all_pt = insp.findChild(QLineEdit, "allGraphsFontPtInput")
    assert all_pt is not None and all_pt.text() == ""
    _commit_text(all_pt, "14")
    assert _by_id(window, "g1").font_pt == 14.0 and _by_id(window, "g2").font_pt == 14.0
    assert window.undo() is True
    assert _by_id(window, "g1").font_pt == 8.0 and _by_id(window, "g2").font_pt == 10.0
    _commit_text(insp.width_input, "5001")
    assert insp.width_input.property("error") is True and window.current_page.width == 180.0
    _commit_text(insp.width_input, "0")
    assert insp.width_input.property("error") is True and window.current_page.width == 180.0
    sel_g = insp.findChild(QPushButton, "selectAllGraphsButton")
    assert sel_g is not None and sel_g.focusPolicy() == Qt.FocusPolicy.TabFocus
    QTest.mouseClick(sel_g, Qt.MouseButton.LeftButton)
    assert set(window.selected_ids) == {"g1", "g2"}

    # グラフ単独: 位置/大きさ別囲み、空=Graphica のまま、未導入書体表記、Graphica で直す
    window.canvas_view.set_selected_ids(("g1",))
    sec_g = _active_sec(window)
    assert sec_g._pos_card is not None and sec_g._size_card is not None and sec_g._pos_card is not sec_g._size_card
    assert isinstance(sec_g._pos_card, SectionCard) and sec_g._pos_card._icon_name == "pos"
    assert sec_g._size_card._icon_name == "size"
    labels = {lbl.text() for lbl in sec_g.findChildren(QLabel)}
    assert {"左から", "上から", "幅", "高さ", "mm"} <= labels
    assert "MissingFontXYZ (この PC に無い)" in sec_g._graph_font.combo.currentText()
    assert _by_id(window, "g1").font == "MissingFontXYZ"
    sec_g._graph_pt.line_edit.setFocus()
    sec_g._graph_pt.line_edit.selectAll()
    QTest.keyClick(sec_g._graph_pt.line_edit, Qt.Key.Key_Backspace)
    QTest.keyClick(sec_g._graph_pt.line_edit, Qt.Key.Key_Return)
    assert _by_id(window, "g1").font_pt is None
    assert sec_g._graph_pt.line_edit.placeholderText() == "Graphica のまま"
    sec_g._graph_font.combo.setCurrentIndex(sec_g._graph_font.combo.findData(None))
    assert _by_id(window, "g1").font is None
    opened: list[str] = []
    monkeypatch.setattr(window.graph_edit, "open_graph", lambda gid: (opened.append(gid), True)[1])
    QTest.mouseClick(sec_g._graphica_btn, Qt.MouseButton.LeftButton)
    assert opened == ["g1"]

    # 文字単独: 大きさ・書体・色・そろえ、全ボタンに ClickFocus 無し
    window.canvas_view.set_selected_ids(("t1",))
    sec_t = _active_sec(window)
    _commit_text(sec_t._text_pt.line_edit, "12")
    sec_t._text_font.combo.setCurrentIndex(sec_t._text_font.combo.findData("Meiryo"))
    QTest.mouseClick(sec_t._text_color.swatch_button, Qt.MouseButton.LeftButton)
    sec_t._text_align.combo.setCurrentIndex(sec_t._text_align.combo.findData("center"))
    nt = _by_id(window, "t1")
    assert isinstance(nt, Text)
    assert (nt.text.size_pt, nt.text.font, nt.text.color, nt.text.align) == (12.0, "Meiryo", "#123456", "center")
    for btn in insp.findChildren(QAbstractButton):
        assert btn.focusPolicy() == Qt.FocusPolicy.TabFocus


def test_box_arrow_curve_multi_and_locked_sections(qapp, monkeypatch) -> None:
    monkeypatch.setattr(ColorField, "_pick_color", lambda _self, _init: QColor("#AA2244"))
    b1 = Box(id="b1", name="四角1", kind="rect", x=10.0, y=10.0, w=40.0, h=20.0, radius=2.0,
             fill="#E6EEF0", stroke=Stroke("#0F4C5C", 1.0, "solid"), text=_rich("A", 8.0))
    b2 = Box(id="b2", name="丸1", kind="ellipse", x=60.0, y=10.0, w=20.0, h=20.0,
             fill="#DDE9EC", stroke=Stroke("#111111", 2.0, "dash"), text=None)
    b3 = Box(id="b3", name="無文字", kind="rect", x=90.0, y=10.0, w=20.0, h=20.0, radius=1.0, fill=None, stroke=None, text=None)
    b_lock = Box(id="bl", name="固定", kind="rect", x=10.0, y=50.0, w=20.0, h=10.0, fill="#FFFFFF", locked=True)
    ar = Arrow(id="a1", name="矢印", x1=10.0, y1=80.0, x2=40.0, y2=80.0, stroke=Stroke("#333333", 1.2, "solid"))
    cv = Curve(id="c1", name="曲線", points=((50.0, 70.0), (80.0, 85.0)), closed=False, stroke=Stroke("#1F77B4", 1.5, "solid"))
    b_grp = Box(id="bg", name="組", kind="rect", x=120.0, y=50.0, w=15.0, h=15.0, group="g1")
    window = _make_window((b1, b2, b3, b_lock, ar, cv, b_grp))

    # 四角単独: keep_ratio、範囲外エラー、角丸(短い辺半分超でも書き換えない)、塗り・線
    window.canvas_view.set_selected_ids(("b1",))
    sec_b = _active_sec(window)
    assert isinstance(sec_b._ratio_check, CheckField)
    QTest.mouseClick(sec_b._ratio_check, Qt.MouseButton.LeftButton, pos=QPoint(8, 7))
    assert _by_id(window, "b1").keep_ratio is True
    assert (_by_id(window, "b1").w, _by_id(window, "b1").h) == (40.0, 20.0)
    _commit_text(sec_b._w_field.line_edit, "60")
    assert (_by_id(window, "b1").w, _by_id(window, "b1").h) == (pytest.approx(60.0), pytest.approx(30.0))
    _commit_text(sec_b._w_field.line_edit, "5")  # 高さ 2.5 < 4 mm でエラー復帰
    assert sec_b._w_field.has_error and _by_id(window, "b1").w == pytest.approx(60.0)
    _commit_text(sec_b._radius_field.line_edit, "100")
    assert _by_id(window, "b1").radius == 100.0
    _commit_text(sec_b._stroke_width.line_edit, "0.05")
    assert sec_b._stroke_width.has_error and _by_id(window, "b1").stroke.width_pt == 1.0
    QTest.mouseClick(sec_b._fill_color.swatch_button, Qt.MouseButton.LeftButton)
    assert _by_id(window, "b1").fill == "#AA2244"

    # 四角+丸混在: 位置・角丸非表示、文字大きさは文字入りだけ変わる、違う値の欄を触らず離れても不変
    window.canvas_view.set_selected_ids(("b1", "b2"))
    assert not sec_b._pos_card.isVisible() and not sec_b._radius_field.isVisible()
    assert sec_b._box_text_pt.isVisible() and sec_b._w_field.line_edit.text() == ""
    doc_before = window.document
    sec_b._w_field.line_edit.setFocus()
    sec_b._h_field.line_edit.setFocus()
    QApplication.processEvents()
    assert window.document == doc_before
    _commit_text(sec_b._box_text_pt.line_edit, "11")
    assert _by_id(window, "b1").text.size_pt == 11.0 and _by_id(window, "b2").text is None
    _commit_text(sec_b._stroke_width.line_edit, "3")
    assert _by_id(window, "b1").stroke.width_pt == 3.0 and _by_id(window, "b2").stroke.width_pt == 3.0

    # 文字なし箱だけ → 文字大きさ非表示
    window.canvas_view.set_selected_ids(("b2", "b3"))
    assert not sec_b._box_text_pt.isVisible()

    # 矢印・曲線・混在/まとまり・locked 保護
    window.canvas_view.set_selected_ids(("a1",))
    sec_a = _active_sec(window)
    QTest.mouseClick(sec_a._head_start, Qt.MouseButton.LeftButton, pos=QPoint(8, 7))
    assert _by_id(window, "a1").head_start is True

    window.canvas_view.set_selected_ids(("c1",))
    sec_c = _active_sec(window)
    assert not sec_c._fill_check.isVisible()
    QTest.mouseClick(sec_c._closed_check, Qt.MouseButton.LeftButton, pos=QPoint(8, 7))
    assert sec_c._fill_check.isVisible() and _by_id(window, "c1").closed is True

    window.canvas_view.set_selected_ids(("bg",))
    grp_btn = window.inspector.findChild(QPushButton, "groupButton")
    ungrp_btn = window.inspector.findChild(QPushButton, "ungroupButton")
    assert grp_btn is not None and ungrp_btn is not None
    assert not grp_btn.isEnabled() and ungrp_btn.isEnabled()
    QTest.mouseClick(ungrp_btn, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert _by_id(window, "bg").group is None
    assert "まだ作っていません" not in window.toast_label.text()

    window.canvas_view.set_selected_ids(("bl",))
    assert not sec_b._pos_card.isEnabled() and not sec_b._size_card.isEnabled()
    assert not sec_b._ratio_check.isEnabled() and sec_b._locked_note.isVisible()
    QTest.mouseClick(sec_b._fill_color.swatch_button, Qt.MouseButton.LeftButton)
    assert _by_id(window, "bl").fill == "#AA2244"
    assert isinstance(sec_b._stroke_dash.combo, QComboBox)


def test_same_doc_as_drag_delete_guard_rounding_pending_dims_and_preview(qapp) -> None:
    b1 = Box(id="b1", name="箱1", kind="rect", x=20.0, y=20.0, w=30.0, h=20.0)
    b2 = Box(id="b2", name="箱2", kind="rect", x=90.0, y=20.0, w=30.0, h=20.0)
    b_prec = Box(id="bp", name="精密", kind="rect", x=10.123456, y=60.0, w=20.0, h=15.0)
    window = _make_window((b1, b2, b_prec))
    vp, ov = window.canvas_view.viewport(), window.canvas_view.overlay_layer

    # 欄から変えた結果とキャンバス上で引いて変えた結果(b2 左端 90 へスナップ)が完全に同じ Document（Undo 1 回）
    window.canvas_view.set_selected_ids(("b1",))
    sec = _active_sec(window)
    _commit_text(sec._x_field.line_edit, "60")
    doc_from_field = window.document
    assert window.undo() is True
    start, end = _vp_pt(window, 35.0, 30.0), _vp_pt(window, 75.0, 30.0)
    QTest.mousePress(vp, Qt.MouseButton.LeftButton, pos=start)
    QApplication.sendEvent(
        vp, QMouseEvent(QEvent.Type.MouseMove, QPointF(end), QPointF(end), QPointF(vp.mapToGlobal(end)),
                        Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier),
    )
    # ドラッグ中も設定欄がリアルタイム追従する
    assert float(sec._x_field.line_edit.text()) == pytest.approx(60.0)
    QTest.mouseRelease(vp, Qt.MouseButton.LeftButton, pos=end)
    QApplication.processEvents()
    drag_b1 = _by_id(window, "b1")
    field_b1 = doc_from_field.pages[0].items[0]
    assert isinstance(drag_b1, Box) and isinstance(field_b1, Box)
    assert drag_b1.x == pytest.approx(field_b1.x, abs=1e-12)
    assert replace(drag_b1, x=field_b1.x) == field_b1
    assert window.current_page.items[1:] == doc_from_field.pages[0].items[1:]
    assert window.undo() is True

    # 数値欄フォーカス中に Delete を押しても図が消えない
    sec._x_field.line_edit.setFocus()
    QTest.keyClick(sec._x_field.line_edit, Qt.Key.Key_Delete)
    assert len(window.current_page.items) == 3

    # フォーカス中の 1 本寸法線 (x / y / w / h) が切り替わり、離れると消える
    for axis, field in (("x", sec._x_field), ("y", sec._y_field), ("w", sec._w_field), ("h", sec._h_field)):
        field.line_edit.setFocus()
        QApplication.processEvents()
        assert ov.dimension_mode == axis and set(ov.dimension_labels) == {axis}
    window.canvas_view.setFocus()
    QApplication.processEvents()
    assert ov.dimension_mode == "" and ov.dimension_labels == {}

    # 小数 4 桁以上を触らずにフォーカス移動しても丸め値で書き戻されない
    window.canvas_view.set_selected_ids(("bp",))
    doc_prec = window.document
    sec._x_field.line_edit.setFocus()
    sec._y_field.line_edit.setFocus()
    QApplication.processEvents()
    assert _by_id(window, "bp").x == 10.123456 and window.document == doc_prec

    # 打ちかけのまま別要素を選ぶ（set_selected_ids とキャンバスクリックの両方）→ 前だけ変わり新は不変
    window.canvas_view.set_selected_ids(("b1",))
    sec._x_field.line_edit.setFocus()
    sec._x_field.line_edit.selectAll()
    QTest.keyClicks(sec._x_field.line_edit, "33")
    window.canvas_view.set_selected_ids(("b2",))
    assert _by_id(window, "b1").x == 33.0 and _by_id(window, "b2").x == 90.0

    sec._x_field.line_edit.setFocus()
    sec._x_field.line_edit.selectAll()
    QTest.keyClicks(sec._x_field.line_edit, "95")
    QTest.mouseClick(vp, Qt.MouseButton.LeftButton, pos=_vp_pt(window, 48.0, 30.0))
    QApplication.processEvents()
    assert _by_id(window, "b2").x == 95.0 and _by_id(window, "b1").x == 33.0

    # 設定タブの欄に打ちかけたまま「重ね順」タブへ切り替えても確定して残る
    layers_tab = window.inspector.findChild(QPushButton, "inspectorTabLayers")
    props_tab = window.inspector.findChild(QPushButton, "inspectorTabProps")
    assert layers_tab is not None and props_tab is not None
    sec._x_field.line_edit.setFocus()
    sec._x_field.line_edit.selectAll()
    QTest.keyClicks(sec._x_field.line_edit, "42")
    QTest.mouseClick(layers_tab, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert window.inspector.stack.currentIndex() == 1
    assert _by_id(window, "b1").x == 42.0

    # 「重ね順」タブ表示中に打ちかけが残っている状態で finish_editing() を呼んでも確定する
    sec._x_field.restore_pending("52")
    assert window.finish_editing() is True
    assert _by_id(window, "b1").x == 52.0
    QTest.mouseClick(props_tab, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert window.inspector.stack.currentIndex() == 0
    assert sec._x_field.line_edit.text() == "52"
