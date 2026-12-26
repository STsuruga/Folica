"""「PowerPoint 用にコピー」と「スライドのグラフを入れ替える」の流れ。本物の PowerPoint とクリップボードは使わない。"""

from __future__ import annotations

import threading
import time
from dataclasses import replace

import pytest
from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from folica.model.document import Box, Document, Graph, Page, Project
from folica.model.renders import KeptRender, render_key
from folica.powerpoint.output import Outcome, PowerPointError
from folica.powerpoint.page_shapes import Skipped
from folica.powerpoint.parts import Notice
from folica.powerpoint.replace import Failed, Search, Swapped
from folica.powerpoint.slide_graphs import EDITS_ARE_LOST, Found, Place
from folica.render.base import GraphRenderer, RenderRequest, SvgResult
from folica.ui.main_window import MainWindow
from folica.ui.powerpoint_dialog import CopyWayDialog, ReportDialog, TargetRow, TargetsDialog, WaitDialog


def _png() -> bytes:
    image, out = QImage(4, 4, QImage.Format.Format_RGB32), QBuffer()
    image.fill(0xFFFFFF)
    out.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(out, "PNG")
    return bytes(out.data())


PNG = _png()


class _Renderer(GraphRenderer):
    def __init__(self) -> None:
        super().__init__()
        self.asked: list[tuple[RenderRequest, bool]] = []

    def request(self, request: RenderRequest) -> None:
        pass

    def request_svg(self, request: RenderRequest, as_shapes: bool) -> None:
        self.asked.append((request, as_shapes))

    def answer(self, *, reason: str = "", notice: str | None = None) -> None:
        for request, as_shapes in list(self.asked):
            self.asked.remove((request, as_shapes))
            data = b"" if reason else f"{request.item_id} {as_shapes} {request.width:g}".encode()
            self.svg_done.emit(SvgResult(request, as_shapes, data, reason, notice))


class _Wait:
    def __init__(self, on_cancel) -> None:
        self.on_cancel, self.said, self.open = on_cancel, [], True

    def tell(self, text: str, *, can_cancel: bool) -> None:
        self.said.append((text, can_cancel))

    def finish(self) -> None:
        self.open = False


PROJECT = Project("j", "a.gra", b"data")
A = Graph(id="a", name="吸光度", x=5.0, y=5.0, w=50.0, h=40.0, project="j")
B = Graph(id="b", name="電流", x=70.0, y=5.0, w=60.0, h=40.0, project="j")
BOX = Box(id="x", name="四角", kind="rect", x=5.0, y=60.0, w=10.0, h=10.0)


def _found(item: str, slide: int, *, as_picture: bool = False, blocked: str | None = None, warnings=(EDITS_ARE_LOST,)) -> Found:
    return Found(Place("d", slide, 1), item, "発表.pptx", slide, 1.0, 2.0, 50.0, 40.0, 0.0, as_picture, False, warnings, blocked)


class _Case:
    def __init__(self, items, renders=()) -> None:
        self.renderer = _Renderer()
        self.window = MainWindow(theme="light", renderer=self.renderer)
        page = Page(id="p1", name="論文用", width=180.0, height=100.0, kind="paper", items=items)
        self.window._replace_document(Document(pages=(page,), projects={"j": PROJECT}), None, renders)
        self.ctrl = c = self.window.powerpoint
        self.copied: list[tuple] = []
        self.swapped: list[tuple] = []
        self.reports: list[tuple] = []
        self.errors: list[tuple[str, str]] = []
        self.results: list[bool] = []
        self.waits: list[_Wait] = []
        self.offered: list[tuple] = []
        self.outcome = Outcome(1, (), ())
        self.search: Search | Exception = Search((), ())
        self.pick = lambda rows: tuple(i for i, row in enumerate(rows) if row.checked and row.blocked is None)
        c.finished.connect(self.results.append)
        c.copy_page = self._copy
        c.find_graphs = self._find
        c.replace_graphs = self._replace
        c.show_report = lambda title, summary, details: self.reports.append((summary, tuple(details)))
        c.show_error = lambda title, text: self.errors.append((title, text))
        c.open_wait = self._open_wait
        c.choose_targets = self._choose

    def _open_wait(self, title, text, on_cancel):
        self.waits.append(_Wait(on_cancel))
        return self.waits[-1]

    def _copy(self, page, svgs, ids=None, **options):
        self.copied.append((page, svgs, ids, options, threading.current_thread() is threading.main_thread()))
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome

    def _find(self, page):
        if isinstance(self.search, Exception):
            raise self.search
        return self.search

    def _replace(self, page, svgs, targets, *, previews=None):
        self.swapped.append((page, svgs, tuple(targets), previews))
        return Swapped(tuple(targets), (), ())

    def _choose(self, rows, notices):
        self.offered.append((tuple(rows), tuple(notices)))
        return self.pick(rows)

    def until(self, done) -> None:
        end = time.monotonic() + 10
        while not done():
            assert time.monotonic() < end
            QApplication.processEvents()
            time.sleep(0.002)

    def close(self) -> None:
        self.window.confirm_discard_or_save = lambda: True
        self.window.close()


@pytest.fixture
def case(qapp):
    made: list[_Case] = []

    def make(items=(A, B, BOX), renders=()) -> _Case:
        made.append(_Case(items, renders))
        return made[-1]

    yield make
    for one in made:
        one.close()


def _kept(graph: Graph) -> KeptRender:
    return KeptRender(graph.id, render_key(PROJECT, graph.w, graph.h, graph.font_pt, graph.font), "2.12.0", (), None, PNG)


def test_copies_the_whole_page_in_the_background(case) -> None:
    c = case((A, replace(B, hidden=True), BOX))
    c.window.header.copy_clicked.emit()
    assert [(r.item_id, s) for r, s in c.renderer.asked] == [("a", False)] and c.ctrl.is_busy
    c.renderer.answer()
    c.until(lambda: c.results)
    page, svgs, ids, options, on_main = c.copied[0]
    assert svgs == {"a": b"a False 50"} and ids is None and not on_main and page is c.window.current_page
    assert options["as_picture"] is False and options["previews"] is None and options["text_sizes"] == {}
    assert c.results == [True] and not c.ctrl.is_busy and not c.reports
    assert "シート全体" in c.window.toast_label.text() and "Ctrl+V" in c.window.toast_label.text()
    assert not c.waits[0].open and c.waits[0].said[-1][1] is False, "渡し始めたら、やめられない"


def test_copies_only_what_is_selected(case) -> None:
    c = case()
    c.window.canvas_view.set_selected_ids(["b", "x"])
    c.ctrl.copy()
    assert [r.item_id for r, _ in c.renderer.asked] == ["b"]
    c.renderer.answer()
    c.until(lambda: c.results)
    assert set(c.copied[0][2]) == {"b", "x"} and "選んだ 2 個" in c.window.toast_label.text()


def test_page_without_graphs_needs_no_graphica(case) -> None:
    c = case((BOX,))
    c.ctrl.copy()
    c.until(lambda: c.results)
    assert not c.renderer.asked and c.copied[0][1] == {} and c.results == [True]


def test_empty_page_says_what_to_do(case) -> None:
    c = case((replace(BOX, hidden=True),))
    c.ctrl.copy()
    assert "渡すものがありません" in c.errors[0][1] and not c.copied and c.results == [False]


def test_picture_uses_shaped_text_and_the_drawn_image(case) -> None:
    c = case((A,), (_kept(A),))
    asked: list[str] = []
    c.ctrl.choose_way = lambda what: asked.append(what) or True
    c.window.header.copy_way_clicked.emit()
    assert [s for _, s in c.renderer.asked] == [True]
    c.renderer.answer()
    c.until(lambda: c.results)
    assert asked == ["シート全体"] and c.copied[0][3]["as_picture"] is True and c.copied[0][3]["previews"] == {"a": PNG}


def test_choosing_no_way_does_nothing(case) -> None:
    c = case()
    c.ctrl.choose_way = lambda what: None
    c.ctrl.copy_choosing_way()
    assert not c.renderer.asked and not c.ctrl.is_busy


def test_graph_that_cannot_be_drawn_stops_the_copy(case) -> None:
    c = case((A,))
    c.ctrl.copy()
    c.renderer.answer(reason="小さすぎます。")
    assert "吸光度" in c.errors[0][1] and "小さすぎます。" in c.errors[0][1]
    assert not c.copied and c.results == [False] and not c.ctrl.is_busy and not c.waits[0].open


def test_everything_that_changed_is_shown_and_font_notice_only_once(case) -> None:
    c = case((A,))
    c.outcome = Outcome(1, (Skipped("b", "電流", "絵がありません。"),), (
        Notice("font", "書体を替えました。"), Notice("clip", "切りました。", 3),
    ))
    for _ in range(2):
        c.ctrl.copy()
        c.renderer.answer(notice="□になった文字があります")
        c.until(lambda: not c.ctrl.is_busy)
    first, second = c.reports
    assert first[1] == (
        "「電流」は入れられませんでした。絵がありません。", "「吸光度」: □になった文字があります", "書体を替えました。",
        "切りました。(3 か所)",
    )
    assert "入れられなかったもの" in first[0] and "書体を替えました。" not in second[1] and len(second[1]) == 3


def test_reason_from_powerpoint_is_shown_as_is(case) -> None:
    c = case((BOX,))
    c.outcome = PowerPointError("ほかのアプリが使っています。")
    c.ctrl.copy()
    c.until(lambda: c.results)
    assert c.errors == [("PowerPoint 用にコピー", "ほかのアプリが使っています。")] and c.results == [False]


def test_cancel_and_opening_another_drawing_stop_waiting(case) -> None:
    c = case((A,))
    c.ctrl.copy()
    c.waits[0].on_cancel()
    assert c.results == [False] and not c.ctrl.is_busy
    c.ctrl.copy()
    c.window.new_document(prompt_if_dirty=False)
    c.renderer.answer()
    assert c.results == [False, False] and not c.copied and not c.waits[1].open


def test_second_press_while_working_is_ignored(case) -> None:
    c = case((A,))
    c.ctrl.copy()
    c.ctrl.copy()
    c.ctrl.swap()
    assert len(c.renderer.asked) == 1 and len(c.waits) == 1


def test_swap_offers_rows_and_replaces_shapes_and_pictures_apart(case) -> None:
    c = case(renders=(_kept(A),))
    c.search = Search((
        _found("a", 3), _found("a", 4, as_picture=True), _found("b", 5, blocked="ばらばらです。"),
        _found("b", 6, warnings=(EDITS_ARE_LOST, "比が違います。")),
    ), ("コピーしたものは消えます。",))
    c.window.header.swap_clicked.emit()
    c.until(lambda: c.offered)
    rows, notices = c.offered[0]
    assert [r.title for r in rows] == ["スライド 3 ・ 吸光度", "スライド 4 ・ 吸光度", "スライド 5 ・ 電流", "スライド 6 ・ 電流"]
    assert rows[2].blocked == "ばらばらです。" and rows[3].details[1:] == ("比が違います。",) and len(rows[0].details) == 1
    assert notices[0] == EDITS_ARE_LOST and "コピーしたものは消えます。" in notices and "元に戻す" in notices[-1]
    assert sorted((r.item_id, s) for r, s in c.renderer.asked) == [("a", False), ("a", True), ("b", False)]
    c.renderer.answer()
    c.until(lambda: c.results)
    shapes, pictures = c.swapped
    assert shapes[1] == {"a": b"a False 50", "b": b"b False 60"} and [t.slide_number for t in shapes[2]] == [3, 6]
    assert pictures[1] == {"a": b"a True 50"} and [t.slide_number for t in pictures[2]] == [4] and pictures[3]["a"] == PNG
    assert "3 個" in c.reports[0][0] and "元に戻す" in c.reports[0][0] and c.results == [True]


def test_selected_graphs_are_checked_first(case) -> None:
    c = case()
    c.search = Search((_found("a", 1), _found("b", 2)), ())
    c.window.canvas_view.set_selected_ids(["b"])
    c.pick = lambda rows: None
    c.ctrl.swap()
    c.until(lambda: c.results)
    assert [r.checked for r in c.offered[0][0]] == [False, True] and not c.renderer.asked and c.results == [False]


def test_graph_saved_while_choosing_is_the_one_sent(case) -> None:
    c = case((A,))
    c.search = Search((_found("a", 1),), ())

    def pick(rows):
        doc = c.window.document
        wide = replace(doc.pages[0], items=(replace(A, w=55.0),))
        c.window.apply_document(replace(doc, pages=(wide,)))
        return (0,)

    c.pick = pick
    c.ctrl.swap()
    c.until(lambda: c.renderer.asked)
    c.renderer.answer()
    c.until(lambda: c.results)
    assert c.swapped[0][1] == {"a": b"a False 55"} and c.swapped[0][0].items[0].w == 55.0


def test_failed_swaps_are_listed(case) -> None:
    c = case((A,))
    c.search = Search((_found("a", 7),), ())
    failed = "もう一度探してください。"
    c.ctrl.replace_graphs = lambda page, svgs, targets, previews=None: Swapped((), (Failed(targets[0], failed),), ())
    c.ctrl.swap()
    c.until(lambda: c.renderer.asked)
    c.renderer.answer()
    c.until(lambda: c.results)
    assert c.reports == [("グラフを入れ替えられませんでした。", ("スライド 7(発表.pptx): もう一度探してください。",))]
    assert c.results == [False]


def test_powerpoint_not_running_is_told(case) -> None:
    c = case((A,))
    c.search = PowerPointError("PowerPoint が動いていません。")
    c.ctrl.swap()
    c.until(lambda: c.results)
    assert c.errors == [("スライドのグラフを入れ替える", "PowerPoint が動いていません。")] and not c.offered


def test_closing_waits_until_the_slide_is_finished(case) -> None:
    c = case((BOX,))
    ended: list[bool] = []

    def slow(*_args, **_options):
        time.sleep(0.3)
        ended.append(True)
        return Outcome(1, (), ())

    c.ctrl.copy_page = slow
    c.ctrl.copy()
    c.ctrl.close()
    assert ended == [True] and not c.waits[0].open
    c.ctrl.copy()
    assert not c.ctrl.is_busy, "閉じた後は始めない"


def test_dialogs(qapp) -> None:
    way = CopyWayDialog("シート全体")
    assert way.shapes_radio.isChecked()
    way.picture_radio.click()
    assert way.picture_radio.isChecked() and not way.shapes_radio.isChecked()
    way.picture_radio.click()
    assert way.picture_radio.isChecked(), "もう一度押しても外れない"

    rows = (TargetRow("スライド 1 ・ A&B", ("x",), None, True), TargetRow("スライド 2", (), "だめです。", True))
    targets = TargetsDialog(rows, ("n",))
    assert targets.chosen() == (0,) and targets.ok_button.isEnabled() and not targets.boxes[1].isEnabled()
    targets.boxes[0].setChecked(False)
    assert not targets.ok_button.isEnabled()

    said: list[bool] = []
    wait = WaitDialog("t", "描いています", lambda: said.append(True))
    wait.tell("渡しています", can_cancel=False)
    wait.reject()
    assert not said, "渡している間は、Esc でも閉じない"
    wait.tell("描いています", can_cancel=True)
    wait.reject()
    wait.finish()
    assert said == [True]
    assert ReportDialog("t", "s", ("a", "b")).details.toPlainText() == "a\n\nb"


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_report_can_be_read_in_both_themes(qapp, theme) -> None:
    window = MainWindow(theme=theme, renderer=_Renderer())
    dialog = ReportDialog("t", "s", ("替えられませんでした。",), window)
    dialog.show()
    QApplication.processEvents()
    image = dialog.details.viewport().grab().toImage()
    light = [image.pixelColor(x, y).lightness() for x in range(image.width()) for y in range(min(30, image.height()))]
    dialog.close()
    assert max(light) - min(light) > 120, "字と地の明るさが、はっきり違う"
    assert (light[-1] > 128) == (theme == "light")
