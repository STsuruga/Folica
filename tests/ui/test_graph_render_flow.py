"""T10 前半: グラフの非同期描画・キャッシュ・古い返事破棄・途中操作保護・リサイズ枠・失敗表示を検証する。"""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QBuffer, QEvent, QIODevice, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QInputMethodEvent, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from folica.model.document import Box, Curve, Document, Graph, Page, Project, RichText, Run, Text
from folica.model.edit import delete_items, move_items, update_item
from folica.model.geometry import Rect
from folica.model.richtext import plain_text
from folica.model.storage import save_document
from folica.render.base import GraphRenderer, RenderRequest, RenderResult
from folica.ui.inspector.sections import ItemSection
from folica.ui.main_window import MainWindow


def _png_bytes(color_hex: str, size: int = 8) -> bytes:
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(QColor(color_hex))
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    assert img.save(buf, "PNG")
    buf.close()
    return bytes(buf.data())


class StubRenderer(GraphRenderer):
    """テストから好きな順番・回数で返事を出せる作り物の GraphRenderer。"""

    def __init__(self) -> None:
        super().__init__()
        self.requests: list[RenderRequest] = []

    def request(self, request: RenderRequest) -> None:
        self.requests.append(request)

    def deliver(
        self,
        request: RenderRequest,
        *,
        color: str = "#2266AA",
        frames: tuple[tuple[float, float, float, float], ...] = ((14.0, 3.0, 60.0, 45.0),),
        image_bytes: bytes | None = None,
    ) -> RenderResult:
        res = RenderResult(
            request=request,
            image=image_bytes if image_bytes is not None else _png_bytes(color),
            pdf=None,
            frames=frames,
        )
        self.rendered.emit(res)
        return res

    def fail(self, request: RenderRequest, reason: str) -> None:
        self.failed.emit(request, reason)


def _vp_point(window: MainWindow, x_mm: float, y_mm: float) -> QPoint:
    return window.canvas_view.viewportTransform().map(QPointF(x_mm, y_mm)).toPoint()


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


def _click_mm(window: MainWindow, x_mm: float, y_mm: float) -> None:
    pos = _vp_point(window, x_mm, y_mm)
    alt = Qt.KeyboardModifier.AltModifier
    _send_mouse(window, QEvent.Type.MouseButtonPress, pos, modifiers=alt)
    _send_mouse(window, QEvent.Type.MouseButtonRelease, pos, buttons=Qt.MouseButton.NoButton, modifiers=alt)


def _commit_ime(window: MainWindow, text: str) -> None:
    event = QInputMethodEvent()
    event.setCommitString(text)
    QApplication.sendEvent(window.canvas_view, event)
    QApplication.processEvents()


def _make_window(
    items: tuple = (),
    *,
    projects: dict[str, Project] | None = None,
    renderer: StubRenderer | None = None,
) -> tuple[MainWindow, StubRenderer]:
    stub = renderer if renderer is not None else StubRenderer()
    page = Page(id="p1", name="論文用", width=180.0, height=100.0, kind="paper", items=items)
    window = MainWindow(theme="light", renderer=stub)
    window.resize(1280, 720)
    window._replace_document(Document(pages=(page,), projects=projects or {}), None)
    window.show()
    window.canvas_view.setFocus()
    QApplication.processEvents()
    return window, stub


def test_request_triggers_cache_undo_and_items_shows_update(qapp) -> None:
    proj = Project(id="j1", file_name="a.gra", data=b"gra-content")
    graph = Graph(id="g1", name="グラフA", x=10.0, y=10.0, w=80.0, h=58.0, project="j1", font_pt=8.0, font="Arial")
    window, stub = _make_window((graph,), projects={"j1": proj})
    view = window.canvas_view

    # 開いた直後に 1 回だけ頼まれ、まだ絵は無い(描いています)
    assert len(stub.requests) == 1
    req1 = stub.requests[0]
    before_gfx = view.item_graphics["g1"]
    assert window.graph_controller.visual_for("g1") is not None
    assert window.graph_controller.visual_for("g1").image is None  # type: ignore[union-attr]
    assert view.graph_frames(window.current_page) == {}

    # 返事が届くと shows() が差分を検知して QGraphicsItem が差し替わる
    stub.deliver(req1, color="#115599", frames=((12.0, 3.0, 62.0, 44.0),))
    after_gfx = view.item_graphics["g1"]
    assert after_gfx is not before_gfx
    vis1 = window.graph_controller.visual_for("g1")
    assert vis1 is not None and vis1.image is not None
    assert view.graph_frames(window.current_page) == {"g1": (Rect(12.0, 3.0, 62.0, 44.0),)}

    # 位置だけ動かしても頼み直さない
    window.apply_document(move_items(window.document, "p1", ("g1",), 15.0, 8.0))
    assert len(stub.requests) == 1

    # 大きさ・文字の大きさ・書体が変わると頼み直す
    window.apply_document(update_item(window.document, "p1", "g1", w=100.0))
    assert len(stub.requests) == 2
    req2 = stub.requests[1]
    assert req2.width == 100.0 and req2.font_pt == 8.0
    stub.deliver(req2, color="#AA2244", frames=((12.0, 3.0, 82.0, 44.0),))
    assert view.item_graphics["g1"] is not after_gfx

    window.apply_document(update_item(window.document, "p1", "g1", font_pt=12.0))
    assert len(stub.requests) == 3
    stub.deliver(stub.requests[2], color="#228844")

    window.apply_document(update_item(window.document, "p1", "g1", font="Meiryo"))
    assert len(stub.requests) == 4
    stub.deliver(stub.requests[3], color="#884422")

    # 元に戻すとキャッシュから即座に絵が出て、追加の依頼は飛ばない
    count_before_undo = len(stub.requests)
    assert window.undo()  # font
    assert window.undo()  # font_pt
    assert window.undo()  # width -> 80.0
    assert len(stub.requests) == count_before_undo
    assert view.graph_frames(window.current_page) == {"g1": (Rect(12.0, 3.0, 62.0, 44.0),)}
    vis_restored = window.graph_controller.visual_for("g1")
    assert vis_restored is not None and vis_restored.token == vis1.token


def test_stale_out_of_order_duplicate_deleted_undone_reopened_and_closed_responses(qapp, tmp_path: Path) -> None:
    proj = Project(id="j1", file_name="a.gra", data=b"gra-1")
    graph = Graph(id="g1", name="G1", x=10.0, y=10.0, w=80.0, h=58.0, project="j1", font_pt=8.0)
    window, stub = _make_window((graph,), projects={"j1": proj})
    req1 = stub.requests[0]

    # 1) 頼んだ後に大きさが変わり、逆順(req2 → req1)で届いても古い req1 を捨てる
    window.apply_document(update_item(window.document, "p1", "g1", w=110.0))
    req2 = stub.requests[1]
    stub.deliver(req2, color="#00AA00", frames=((10.0, 2.0, 90.0, 45.0),))
    vis_after_req2 = window.graph_controller.visual_for("g1")
    assert vis_after_req2 is not None and vis_after_req2.image is not None
    gfx_after_req2 = window.canvas_view.item_graphics["g1"]

    # 古い req1 が後から届く → 無視
    stub.deliver(req1, color="#FF0000", frames=((5.0, 5.0, 40.0, 30.0),))
    assert window.graph_controller.visual_for("g1") == vis_after_req2
    assert window.canvas_view.graph_frames(window.current_page) == {"g1": (Rect(10.0, 2.0, 90.0, 45.0),)}

    # 2) 同じ頼み req2 の返事が 2 回目に来ても無視し、絵を作り直さない
    stub.deliver(req2, color="#FFFF00", frames=((1.0, 1.0, 10.0, 10.0),))
    assert window.graph_controller.visual_for("g1") == vis_after_req2
    assert window.canvas_view.item_graphics["g1"] is gfx_after_req2

    # 3) 頼んだ後に元に戻す → キャッシュから戻り、古い返事は捨てる
    window.apply_document(update_item(window.document, "p1", "g1", w=130.0))
    req3 = stub.requests[2]
    assert window.undo()  # w=110.0 に戻る(キャッシュ済)
    stub.deliver(req3, color="#123456", frames=((2.0, 2.0, 100.0, 40.0),))
    assert window.graph_controller.visual_for("g1") == vis_after_req2

    # 4) 頼んだ後に消した → 返事が来ても落ちず無視
    window.apply_document(update_item(window.document, "p1", "g1", w=140.0))
    req4 = stub.requests[3]
    window.apply_document(delete_items(window.document, "p1", ("g1",)))
    stub.deliver(req4, color="#654321")
    assert window.graph_controller.visual_for("g1") is None

    # 5) 頼んだ後に別の図を開く → 古い図の返事は捨てる
    assert window.undo()  # g1(w=140) を復活させ req5 を飛ばす
    req5 = stub.requests[-1]
    other_path = tmp_path / "other.folica"
    save_document(Document(pages=(Page(id="p_other", name="別図", width=180.0, height=100.0),)), other_path)
    assert window.open_file(other_path, prompt_if_dirty=False)
    stub.deliver(req5, color="#999999")
    assert window.graph_controller.visual_for("g1") is None

    # 6) 頼んだ後に窓を閉じる → 返事や失敗が届いても落ちない
    doc_for_close = Document(pages=(Page(id="p1", name="論文用", width=180.0, height=100.0, items=(graph,)),), projects={"j1": proj})
    window._replace_document(doc_for_close, None)
    req6 = stub.requests[-1]
    assert window.close()
    QApplication.processEvents()
    stub.deliver(req6, color="#0000FF")
    stub.fail(req6, "遅れて失敗")


def test_render_failure_keeps_previous_image_shows_badge_and_tooltip(qapp) -> None:
    proj = Project(id="j1", file_name="a.gra", data=b"gra")
    g1 = Graph(id="g1", name="G1", x=10.0, y=10.0, w=80.0, h=58.0, project="j1", font_pt=8.0)
    g2 = Graph(id="g2", name="G2", x=100.0, y=10.0, w=60.0, h=50.0, project="j1", font_pt=8.0)
    window, stub = _make_window((g1, g2), projects={"j1": proj})
    req_g1, req_g2 = stub.requests[0], stub.requests[1]

    # g2 は最初の描画が失敗 → 絵は None のまま、エラーとツールチップが付く
    stub.fail(req_g2, "Graphica が応答しませんでした")
    vis_g2 = window.graph_controller.visual_for("g2")
    assert vis_g2 is not None and vis_g2.image is None and vis_g2.error == "Graphica が応答しませんでした"
    assert window.canvas_view.item_graphics["g2"].toolTip() == "Graphica が応答しませんでした"

    # g1 は一度成功させてから大きさを変えて失敗させる → 前の絵を残しつつ「!」と理由が出る
    stub.deliver(req_g1, color="#1188CC", frames=((12.0, 3.0, 62.0, 44.0),))
    prev_vis = window.graph_controller.visual_for("g1")
    assert prev_vis is not None and prev_vis.image is not None

    window.apply_document(update_item(window.document, "p1", "g1", w=95.0))
    req_g1_resized = stub.requests[-1]
    stub.fail(req_g1_resized, "形式が読めませんでした")
    failed_vis = window.graph_controller.visual_for("g1")
    assert failed_vis is not None
    assert failed_vis.token == prev_vis.token and failed_vis.image is prev_vis.image
    assert failed_vis.error == "形式が読めませんでした"
    assert window.canvas_view.item_graphics["g1"].toolTip() == "形式が読めませんでした"

    # 元に戻すとキャッシュ済みの正常な絵に戻り、エラー表示とツールチップも消える
    assert window.undo()
    recovered = window.graph_controller.visual_for("g1")
    assert recovered is not None and recovered.error is None
    assert window.canvas_view.item_graphics["g1"].toolTip() == ""


def test_arrival_does_not_dirty_doc_or_interrupt_curve_drag_text_or_inspector(qapp) -> None:
    proj = Project(id="j1", file_name="a.gra", data=b"gra")
    g1 = Graph(id="g1", name="G1", x=10.0, y=10.0, w=50.0, h=40.0, project="j1", font_pt=8.0)
    b1 = Box(id="b1", name="箱", kind="rect", x=100.0, y=20.0, w=30.0, h=20.0)
    t1 = Text(id="t1", name="文字", x=100.0, y=60.0, text=RichText(((Run("old"),),), "Arial", 10.0, "#111111"))
    window, stub = _make_window((g1, b1, t1), projects={"j1": proj})
    view = window.canvas_view

    # 1) 絵が届いただけでは Document・履歴・未保存の印が変わらない
    doc0 = window.document
    assert not window.history.is_dirty
    assert "●" not in window.file_tab_label.text()
    stub.deliver(stub.requests[0], color="#2277BB", frames=((10.0, 2.0, 35.0, 30.0),))
    assert window.document is doc0
    assert not window.history.can_undo
    assert not window.history.is_dirty
    assert "●" not in window.file_tab_label.text()

    # 2) 曲線を描いている途中に絵が届いても、描きかけが消えずそのまま確定できる
    window.apply_document(update_item(window.document, "p1", "g1", w=52.0))
    req_curve = stub.requests[-1]
    QTest.keyClick(view, Qt.Key.Key_P)
    _click_mm(window, 70.0, 20.0)
    _click_mm(window, 85.0, 45.0)
    assert len(view.overlay_layer.curve_draft_points) == 2
    stub.deliver(req_curve, color="#33AA55")
    assert len(view.overlay_layer.curve_draft_points) == 2
    QTest.keyClick(view, Qt.Key.Key_Return)
    assert any(isinstance(i, Curve) for i in window.current_page.items)

    # 3) 箱を引いている途中に絵が届いても、ドラッグが取り消されない
    window.apply_document(update_item(window.document, "p1", "g1", w=54.0))
    req_drag = stub.requests[-1]
    start_px = _vp_point(window, 115.0, 30.0)
    mid_px = _vp_point(window, 130.0, 30.0)
    end_px = _vp_point(window, 145.0, 30.0)
    alt = Qt.KeyboardModifier.AltModifier
    _send_mouse(window, QEvent.Type.MouseButtonPress, start_px, modifiers=alt)
    _send_mouse(window, QEvent.Type.MouseMove, mid_px, button=Qt.MouseButton.NoButton, modifiers=alt)
    stub.deliver(req_drag, color="#AA3377")
    assert view.active_tool.is_dragging  # type: ignore[attr-defined]
    _send_mouse(window, QEvent.Type.MouseMove, end_px, button=Qt.MouseButton.NoButton, modifiers=alt)
    _send_mouse(window, QEvent.Type.MouseButtonRelease, end_px, buttons=Qt.MouseButton.NoButton, modifiers=alt)
    moved_box = next(i for i in window.current_page.items if i.id == "b1")
    assert isinstance(moved_box, Box) and moved_box.x > 120.0

    # 4) 文字を打っている途中(日本語含む)に絵が届いても、編集が消えず残る
    window.apply_document(update_item(window.document, "p1", "g1", w=56.0))
    req_text = stub.requests[-1]
    assert view.text_editor.start_existing("t1")
    _commit_ime(window, "編集中")
    stub.deliver(req_text, color="#CC8800")
    assert view.is_editing_text
    QTest.keyClicks(view, "OK")
    window.finish_editing()
    edited_text = next(i for i in window.current_page.items if i.id == "t1")
    assert isinstance(edited_text, Text) and plain_text(edited_text.text) == "編集中OK"

    # 5) 設定欄に数を打ちかけている途中に絵が届いても、打ちかけの数が消えない
    window.apply_document(update_item(window.document, "p1", "g1", w=58.0))
    req_insp = stub.requests[-1]
    view.set_selected_ids(("b1",))
    sec = window.inspector._sections[window.inspector._active_kind]
    assert isinstance(sec, ItemSection) and sec._w_field is not None
    w_edit = sec._w_field.line_edit
    w_edit.setFocus()
    w_edit.selectAll()
    QTest.keyClicks(w_edit, "47")
    assert w_edit.text() == "47" and w_edit.isModified()
    stub.deliver(req_insp, color="#7755CC")
    assert w_edit.text() == "47" and w_edit.isModified()
    QTest.keyClick(w_edit, Qt.Key.Key_Return)
    assert next(i for i in window.current_page.items if i.id == "b1").w == pytest.approx(47.0)  # type: ignore[attr-defined]


def test_resize_drag_keeps_margins_delays_request_and_keeps_font_pt(qapp) -> None:
    proj = Project(id="j1", file_name="a.gra", data=b"gra")
    g1 = Graph(id="g1", name="G1", x=10.0, y=10.0, w=80.0, h=60.0, project="j1", font_pt=9.5)
    window, stub = _make_window((g1,), projects={"j1": proj})
    view = window.canvas_view

    # 最初の枠: 左余白 14, 上余白 3, 右余白 6 (80-14-60), 下余白 12 (60-3-45)
    stub.deliver(stub.requests[0], color="#114488", frames=((14.0, 3.0, 60.0, 45.0),))
    view.set_selected_ids(("g1",))
    se_pos = _vp_point(window, *view.overlay_layer.handle_positions["se"])
    target_px = _vp_point(window, 110.0, 85.0)  # w≈100, h≈75

    # 引いている途中は頼み直さず、余白(14, 3, 6, 12)一定で枠を計算する
    _send_mouse(window, QEvent.Type.MouseButtonPress, se_pos, modifiers=Qt.KeyboardModifier.AltModifier)
    _send_mouse(
        window, QEvent.Type.MouseMove, target_px, button=Qt.MouseButton.NoButton, modifiers=Qt.KeyboardModifier.AltModifier
    )
    assert len(stub.requests) == 1
    assert view.page is not None
    preview_g = view.page.items[0]
    assert isinstance(preview_g, Graph)
    mid_frames = view.graph_frames(view.page)["g1"]
    assert len(mid_frames) == 1
    assert mid_frames[0] == pytest.approx(Rect(14.0, 3.0, preview_g.w - 20.0, preview_g.h - 15.0), abs=1e-6)

    # 離したときに初めて頼み直し、font_pt は変わらない
    _send_mouse(
        window, QEvent.Type.MouseButtonRelease, target_px, buttons=Qt.MouseButton.NoButton, modifiers=Qt.KeyboardModifier.AltModifier
    )
    assert len(stub.requests) == 2
    resized_g = window.current_page.items[0]
    assert isinstance(resized_g, Graph) and resized_g.font_pt == 9.5
    assert stub.requests[1].font_pt == 9.5

    # 届いた新しい枠に切り替わる
    stub.deliver(stub.requests[1], color="#22AA88", frames=((16.0, 4.0, resized_g.w - 22.0, resized_g.h - 18.0),))
    assert view.graph_frames(window.current_page)["g1"] == (Rect(16.0, 4.0, resized_g.w - 22.0, resized_g.h - 18.0),)


def test_frameless_graph_aligns_by_outer_then_updates_basis_and_aligns_by_frame(qapp) -> None:
    proj = Project(id="j1", file_name="a.gra", data=b"gra")
    g1 = Graph(id="g1", name="グラフ1", x=20.0, y=10.0, w=80.0, h=60.0, project="j1", font_pt=8.0)
    b1 = Box(id="b1", name="箱", kind="rect", x=120.0, y=10.0, w=20.0, h=20.0)
    window, stub = _make_window((g1, b1), projects={"j1": proj})
    view = window.canvas_view

    # 絵が届く前は枠が無いため、基準枠もそろえる結果もグラフ外側(x=20)になる
    view.set_selected_ids(("g1", "b1"))
    assert view.overlay_layer.basis_rect == Rect(20.0, 10.0, 80.0, 60.0)
    assert window.arrange.run("l")
    assert next(i for i in window.current_page.items if i.id == "b1").x == pytest.approx(20.0)  # type: ignore[attr-defined]
    assert window.undo()

    # 絵と軸枠が届くと、基準枠が軸枠(左 20+14=34)へ更新され、左ぞろえも 34 にそろう
    stub.deliver(stub.requests[0], color="#336699", frames=((14.0, 3.0, 60.0, 45.0),))
    assert view.overlay_layer.basis_rect == Rect(34.0, 13.0, 60.0, 45.0)
    assert window.arrange.run("l")
    assert next(i for i in window.current_page.items if i.id == "b1").x == pytest.approx(34.0)  # type: ignore[attr-defined]


def test_double_click_graph_in_select_and_direct_requests_graph_edit(qapp, monkeypatch) -> None:
    proj = Project(id="j1", file_name="a.gra", data=b"gra")
    g1 = Graph(id="g1", name="グラフ1", x=20.0, y=15.0, w=80.0, h=58.0, project="j1", font_pt=8.0)
    window, stub = _make_window((g1,), projects={"j1": proj})
    stub.deliver(stub.requests[0])
    pos = _vp_point(window, 60.0, 40.0)
    opened: list[str] = []
    monkeypatch.setattr(window.graph_edit, "open_graph", lambda gid: (opened.append(gid), True)[1])

    for tool_id in ("select", "direct"):
        window.set_active_tool(tool_id)
        _send_mouse(window, QEvent.Type.MouseButtonDblClick, pos)
    assert opened == ["g1", "g1"]
