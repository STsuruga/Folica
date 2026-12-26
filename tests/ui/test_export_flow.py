"""C4: PDF 書き出しの画面・流れ・待ち・中断・失敗・お知らせを検証する。"""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

import pytest
from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QLabel

from folica.model.document import Box, Document, Graph, Id, Page, Project, RichText, Run, Text
from folica.model.edit import add_items, update_item
from folica.model.renders import KeptRender, render_key
from folica.model.richtext import plain_text
from folica.model.storage import save_document
from folica.render.base import GraphRenderer, RenderRequest, RenderResult, SvgResult
from folica.render.graphica import GraphicaRenderer
from folica.render.locate import GraphicaUnavailable
from folica.ui import export_controller, export_dialog
from folica.ui.export_controller import (
    EXPORTED_TOAST,
    INVALID_EDIT_TOAST,
    LOCKED_FILE_MESSAGE,
    default_export_name,
    default_export_path,
)
from folica.ui.export_dialog import (
    VECTOR_DATA_NOTE,
    ExportChoice,
    ExportDialog,
    ExportNoticeDialog,
    ExportWaitDialog,
    choose_export_path,
    format_progress_text,
)
from folica.ui.main_window import MainWindow

WORKER = str(Path(__file__).resolve().parents[1] / "render" / "pretend_worker.py")


class ExportError(Exception):
    """A 班の folica.export.pdf.ExportError を模した例外。"""


def _png_bytes(color_hex: str = "#2266AA") -> bytes:
    img = QImage(8, 8, QImage.Format.Format_ARGB32)
    img.fill(QColor(color_hex))
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    assert img.save(buf, "PNG")
    buf.close()
    return bytes(buf.data())


class _StubRenderer(GraphRenderer):
    """PNG と PDF の返事をテストから自在に制御できる作り物の描く役。"""

    def __init__(self) -> None:
        super().__init__()
        self.png_requests: list[RenderRequest] = []
        self.pdf_requests: list[RenderRequest] = []

    def request(self, request: RenderRequest) -> None:
        self.png_requests.append(request)

    def request_pdf(self, request: RenderRequest) -> None:
        self.pdf_requests.append(request)

    def deliver_png(
        self,
        request: RenderRequest,
        *,
        pdf: bytes | None = None,
        notice: str | None = None,
    ) -> None:
        self.rendered.emit(
            RenderResult(request=request, image=_png_bytes(), pdf=pdf, frames=((5.0, 5.0, 30.0, 20.0),), notice=notice),
        )

    def deliver_pdf(self, request: RenderRequest, data: bytes) -> None:
        self.pdf_ready.emit(request, data)

    def fail_pdf(self, request: RenderRequest, reason: str) -> None:
        self.pdf_failed.emit(request, reason)


class _FakeProgress:
    """本物の待ち画面を開かずに進み具合と中断を記録する差し替え。"""

    def __init__(self, done: int, total: int, on_cancel: Callable[[], None]) -> None:
        self.updates: list[tuple[int, int]] = [(done, total)]
        self.on_cancel = on_cancel
        self.finished = False

    def update_progress(self, done: int, total: int) -> None:
        self.updates.append((done, total))

    def finish(self) -> None:
        self.finished = True

    def cancel(self) -> None:
        self.on_cancel()


def _wait_until(app: QApplication, predicate: Callable[[], bool], seconds: float = 15.0) -> None:
    deadline = time.monotonic() + seconds
    while not predicate():
        assert time.monotonic() < deadline, "条件を満たす前に時間切れになりました"
        app.processEvents()
        time.sleep(0.005)


def _atomic_save(target: Path, data: bytes) -> None:
    tmp = target.parent / f".save-{time.monotonic_ns()}.tmp"
    tmp.write_bytes(data)
    os.replace(tmp, target)


def _graph(
    item_id: str,
    name: str,
    project: str = "j1",
    *,
    w: float = 80.0,
    h: float = 60.0,
    font_pt: float | None = 8.0,
    font: str | None = "Arial",
    hidden: bool = False,
) -> Graph:
    return Graph(
        id=item_id, name=name, x=10.0, y=10.0, w=w, h=h, project=project, font_pt=font_pt, font=font, hidden=hidden,
    )


def _kept_render(
    graph: Graph,
    project: Project,
    *,
    pdf: bytes | None = b"%PDF-ok",
    notice: str | None = None,
    w: float | None = None,
    h: float | None = None,
    font_pt: float | None = ...,  # type: ignore[assignment]
    font: str | None = ...,  # type: ignore[assignment]
) -> KeptRender:
    key = render_key(
        project,
        graph.w if w is None else w,
        graph.h if h is None else h,
        graph.font_pt if font_pt is ... else font_pt,
        graph.font if font is ... else font,
    )
    return KeptRender(
        item=graph.id,
        key=key,
        graphica="2.12.0",
        frames=((5.0, 5.0, 30.0, 20.0),),
        notice=notice,
        image=_png_bytes(),
        pdf=pdf,
    )


@pytest.fixture
def harness(qapp, tmp_path: Path):
    windows: list[MainWindow] = []
    renderers: list[GraphRenderer] = []

    def make(
        items: tuple = (),
        *,
        projects: dict[str, Project] | None = None,
        extra_pages: tuple[Page, ...] = (),
        current_file: Path | None = None,
        renders: tuple[KeptRender, ...] = (),
        renderer: GraphRenderer | None = None,
        page_name: str = "論文用",
    ):
        rend = renderer if renderer is not None else _StubRenderer()
        renderers.append(rend)
        window = MainWindow(theme="light", renderer=rend)
        page = Page(id="p1", name=page_name, width=180.0, height=100.0, kind="paper", items=items)
        doc = Document(pages=(page, *extra_pages), projects=projects or {})
        window._replace_document(doc, current_file, renders)

        written: list[tuple[Page, dict[Id, bytes], Path]] = []
        errors: list[tuple[str, str]] = []
        noticed: list[tuple[tuple[str, str], ...]] = []
        progresses: list[_FakeProgress] = []
        suggested_paths: list[Path] = []
        results: list[bool] = []
        state = {"format": "pdf", "save_path": tmp_path / "out.pdf", "notice_ok": True}

        def choose_fmt() -> ExportChoice | None:
            return ExportChoice(state["format"], 300) if state["format"] else None

        def choose_path(default_p: Path, _format: str) -> Path | None:
            suggested_paths.append(default_p)
            return state["save_path"]  # type: ignore[return-value]

        def open_prog(done: int, total: int, on_cancel: Callable[[], None]) -> _FakeProgress:
            prog = _FakeProgress(done, total, on_cancel)
            progresses.append(prog)
            return prog

        def ask_notice(items_n: Sequence[tuple[str, str]]) -> bool:
            noticed.append(tuple(items_n))
            return bool(state["notice_ok"])

        def show_err(title: str, msg: str) -> None:
            errors.append((title, msg))

        def fake_write(pg: Page, pdfs: Mapping[Id, bytes], target: Path) -> None:
            written.append((pg, dict(pdfs), target))

        ctrl = window.export_controller
        ctrl.choose_format = choose_fmt
        ctrl.choose_save_path = choose_path
        ctrl.open_progress = open_prog
        ctrl.ask_notices = ask_notice
        ctrl.show_error = show_err
        ctrl.write_pdf = fake_write
        ctrl.finished.connect(results.append)
        windows.append(window)
        return {
            "window": window,
            "renderer": rend,
            "ctrl": ctrl,
            "written": written,
            "errors": errors,
            "noticed": noticed,
            "progresses": progresses,
            "suggested_paths": suggested_paths,
            "results": results,
            "state": state,
        }

    yield make
    for win in windows:
        win.export_controller.close()
        win.graph_edit.close()
        win.backup.close()
    for rend in renderers:
        rend.close()


def test_export_dialog_offers_every_format(qapp) -> None:
    dlg = ExportDialog()
    assert dlg.windowTitle() == "書き出す"
    assert dlg.pdf_radio.isEnabled() and dlg.pdf_radio.isChecked()
    assert dlg.pdf_radio.text() == "PDF"
    assert dlg.selected_format() == "pdf"

    for radio, title in (
        (dlg.raster_radio, "TIFF / PNG"),
        (dlg.svg_radio, "SVG"),
        (dlg.pptx_radio, "PowerPoint"),
    ):
        assert radio.text() == title
        assert radio.isEnabled() and not radio.isChecked()

    assert not dlg.dpi_combo.isEnabled()
    assert [dlg.dpi_combo.itemText(i) for i in range(dlg.dpi_combo.count())] == ["300 dpi", "600 dpi", "1200 dpi"]
    assert dlg.dpi_combo.currentText() == "600 dpi"

    label_texts = [lbl.text() for lbl in dlg.findChildren(QLabel)]
    assert not any("まだ作っていません" in text for text in label_texts)
    assert VECTOR_DATA_NOTE in label_texts
    assert dlg.cancel_button.text() == "やめる"
    assert dlg.export_button.text() == "書き出す"
    dlg.raster_radio.click()
    assert dlg.dpi_combo.isEnabled() and not dlg.pdf_radio.isChecked()
    dlg.dpi_combo.setCurrentText("1200 dpi")
    assert dlg.choice() == ExportChoice("raster", 1200)
    dlg.svg_radio.click()
    assert not dlg.dpi_combo.isEnabled() and dlg.choice() == ExportChoice("svg", 1200, False)
    dlg.shapes_check.click()
    assert dlg.choice().text_as_shapes is True
    dlg.deleteLater()


def test_wait_dialog_and_notice_dialog_widgets(qapp) -> None:
    cancelled: list[bool] = []
    wait_dlg = ExportWaitDialog(0, 5, lambda: cancelled.append(True))
    assert wait_dlg.status_label.text() == format_progress_text(0, 5) == "グラフを描いています(0/5)"
    wait_dlg.update_progress(2, 5)
    assert wait_dlg.status_label.text() == "グラフを描いています(2/5)"
    assert wait_dlg.cancel_button.text() == "やめる"
    wait_dlg.cancel_button.click()
    assert cancelled == [True]

    cancelled2: list[bool] = []
    wait_dlg2 = ExportWaitDialog(1, 2, lambda: cancelled2.append(True))
    wait_dlg2.finish()
    assert cancelled2 == []

    notice_dlg = ExportNoticeDialog([("グラフ A", "書体に無い文字があり、□ で出ています。")])
    assert notice_dlg.windowTitle() == "気をつけること"
    assert "グラフ A" in notice_dlg.details.toPlainText()
    assert "□" in notice_dlg.details.toPlainText()
    assert notice_dlg.export_button.text() == "書き出す"
    assert notice_dlg.cancel_button.text() == "やめる"
    notice_dlg.deleteLater()


def test_default_pdf_name_sanitizes_invalid_chars_and_save_chooser(qapp, tmp_path: Path, monkeypatch) -> None:
    assert default_export_name(tmp_path / "実験A.folica", "論文用", ".pdf") == "実験A_論文用.pdf"
    assert default_export_name(None, "スライド 16:9", ".pdf") == "無題_スライド 16_9.pdf"
    assert default_export_name(tmp_path / "fig.folica", 'a<b>c:d"e/f\\g|h?i*', ".pdf") == "fig_a_b_c_d_e_f_g_h_i_.pdf"
    assert default_export_name(tmp_path / "CON.folica", "", ".pdf") == "_CON.pdf"
    assert default_export_path(tmp_path / "実験A.folica", "論文用", ".pdf") == tmp_path / "実験A_論文用.pdf"
    assert default_export_path(None, "論文用", ".pdf") == Path("無題_論文用.pdf")

    # 拡張子 .pdf が無ければ補い、既存ファイルがあれば上書きを確認する
    existing = tmp_path / "already.pdf"
    existing.write_bytes(b"old")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_a: (str(tmp_path / "already"), ""))
    asked: list[Path] = []
    monkeypatch.setattr(export_dialog, "ask_overwrite", lambda _p, path: (asked.append(path), False)[1])
    assert choose_export_path(None, tmp_path / "x.pdf", "pdf") is None
    assert asked == [existing]

    monkeypatch.setattr(export_dialog, "ask_overwrite", lambda _p, path: True)
    assert choose_export_path(None, tmp_path / "x.pdf", "pdf") == existing


def test_header_button_wiring_and_cancel_dialogs(harness, tmp_path: Path) -> None:
    h = harness(current_file=tmp_path / "図1.folica", page_name="論文用")
    window = h["window"]
    window.show()
    QApplication.processEvents()

    # 形を選ぶ画面で「やめる」→ 保存先も聞かず書かない
    h["state"]["format"] = None
    QTest.mouseClick(window.header.export_button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert h["suggested_paths"] == [] and h["written"] == [] and h["results"] == [False]

    # 保存先で「やめる」→ 初期名は正しく渡り、書かない
    h["state"]["format"] = "pdf"
    h["state"]["save_path"] = None
    QTest.mouseClick(window.header.export_button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert h["suggested_paths"] == [tmp_path / "図1_論文用.pdf"]
    assert h["written"] == [] and h["results"] == [False, False]

    # グラフの無いページは待ち画面を出さずに書き出して「書き出しました」
    target = tmp_path / "図1_論文用.pdf"
    h["state"]["save_path"] = target
    QTest.mouseClick(window.header.export_button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert h["progresses"] == []
    assert len(h["written"]) == 1 and h["written"][0][2] == target
    assert window.toast_label.text() == EXPORTED_TOAST


def test_finish_editing_blocks_invalid_and_commits_text_and_flushes_graph_edit(harness, tmp_path: Path) -> None:
    proj = Project("j1", "a.gra", b'{"v": 1}')
    g1 = _graph("g1", "グラフA", "j1")
    t1 = Text(id="t1", name="文字", x=5.0, y=5.0, text=RichText(((Run("old"),),), "Arial", 10.0, "#111111"))
    h = harness((g1, t1), projects={"j1": proj}, renders=(_kept_render(g1, proj, pdf=b"%PDF-v1"),))
    window, renderer = h["window"], h["renderer"]
    window.show()
    QApplication.processEvents()

    # 1) 設定欄に不正な数がある → finish_editing() が False → 書き出さない
    window.inspector.all_graphs_input.setFocus()
    window.inspector.all_graphs_input.selectAll()
    QTest.keyClicks(window.inspector.all_graphs_input, "0")
    assert h["ctrl"].export_current_page() is False
    assert h["suggested_paths"] == [] and h["written"] == []
    assert window.toast_label.text() == INVALID_EDIT_TOAST

    # 有効な数に直す
    window.inspector.all_graphs_input.setFocus()
    window.inspector.all_graphs_input.selectAll()
    QTest.keyClicks(window.inspector.all_graphs_input, "18")
    window.finish_editing()

    # 2) 打ちかけの文字と、未反映の Graphica 保存が先頭で確定・反映される
    launched: list[Path] = []
    window.graph_edit.start(tmp_path / "editing", launcher=lambda p: (launched.append(p) is None) and True)
    assert window.graph_edit.open_graph("g1")
    v2 = b'{"v": 2, "updated": true}'
    _atomic_save(launched[0], v2)

    assert window.canvas_view.text_editor.start_existing("t1")
    window.canvas_view.text_editor.insert("NEW")

    assert h["ctrl"].export_current_page() is True
    assert not window.canvas_view.is_editing_text
    assert window.document.projects["j1"].data == v2
    # 古い v1 の PDF は使わず、新しい v2 の PDF を頼む
    assert len(renderer.pdf_requests) == 1 and renderer.pdf_requests[0].project.data == v2
    renderer.deliver_pdf(renderer.pdf_requests[0], b"%PDF-v2")
    assert len(h["written"]) == 1
    exported_page, exported_pdfs, _ = h["written"][0]
    exported_text = next(i for i in exported_page.items if i.id == "t1")
    assert isinstance(exported_text, Text) and "NEW" in plain_text(exported_text.text)
    assert exported_pdfs == {"g1": b"%PDF-v2"}


def test_exact_render_key_and_same_project_different_sizes_never_mix(harness) -> None:
    proj = Project("j1", "a.gra", b"same-data")
    g_cached = _graph("g1", "グラフ大", "j1", w=80.0, h=60.0, font_pt=8.0, font="Arial")
    g_other_size = _graph("g2", "グラフ小", "j1", w=50.0, h=40.0, font_pt=8.0, font="Arial")
    g_other_pt = _graph("g3", "グラフ文字違い", "j1", w=80.0, h=60.0, font_pt=12.0, font="Arial")
    g_other_font = _graph("g4", "グラフ書体違い", "j1", w=80.0, h=60.0, font_pt=8.0, font="Meiryo")
    g_hidden = _graph("g_hide", "隠したグラフ", "j1", w=30.0, h=20.0, hidden=True)

    # g1 にだけ合う PDF があり、g2 には昔の 40x30 の PDF しか無い
    renders = (
        _kept_render(g_cached, proj, pdf=b"%PDF-80x60-8-Arial"),
        _kept_render(g_other_size, proj, pdf=b"%PDF-OLD-40x30", w=40.0, h=30.0),
    )
    h = harness((g_cached, g_other_size, g_other_pt, g_other_font, g_hidden), projects={"j1": proj}, renders=renders)
    renderer = h["renderer"]

    assert h["ctrl"].export_current_page() is True
    assert h["ctrl"].is_waiting
    # 隠したグラフと合う PDF がある g1 は頼まない。合わない 3 つだけ頼む
    assert [r.item_id for r in renderer.pdf_requests] == ["g2", "g3", "g4"]
    assert h["progresses"][0].updates == [(1, 4)]

    # 違う大きさ(80x60 や 40x30)の返事や古い失敗が届いても取り違えない
    wrong_size_req = RenderRequest("g2", proj, 40.0, 30.0, 8.0, "Arial")
    renderer.deliver_pdf(wrong_size_req, b"%PDF-WRONG")
    renderer.fail_pdf(wrong_size_req, "古い頼みの失敗")
    assert h["ctrl"].is_waiting and h["errors"] == [] and h["written"] == []

    # 正しい 3 つを逆順で返す
    req_g2, req_g3, req_g4 = renderer.pdf_requests
    renderer.deliver_pdf(req_g4, b"%PDF-Meiryo")
    renderer.deliver_pdf(req_g2, b"%PDF-50x40")
    renderer.deliver_pdf(req_g3, b"%PDF-12pt")

    assert not h["ctrl"].is_waiting
    assert h["progresses"][0].updates == [(1, 4), (2, 4), (3, 4), (4, 4)]
    assert h["progresses"][0].finished
    assert len(h["written"]) == 1
    _page, pdfs, _target = h["written"][0]
    assert pdfs == {
        "g1": b"%PDF-80x60-8-Arial",
        "g2": b"%PDF-50x40",
        "g3": b"%PDF-12pt",
        "g4": b"%PDF-Meiryo",
    }
    assert "g_hide" not in pdfs


def test_document_changes_mid_export_do_not_mix_into_snapshot(harness) -> None:
    proj = Project("j1", "a.gra", b"data")
    g1 = _graph("g1", "グラフA", "j1")
    p2 = Page(id="p2", name="2枚目", width=120.0, height=80.0)
    h = harness((g1,), projects={"j1": proj}, extra_pages=(p2,))
    window, renderer = h["window"], h["renderer"]
    original_page = window.current_page

    assert h["ctrl"].export_current_page() is True
    assert h["ctrl"].is_waiting

    # 待っている間に箱を足し、別のページへ切り替える
    window.apply_document(add_items(window.document, "p1", (Box(id="b_late", name="後足し", kind="rect", x=2.0, y=2.0, w=10.0, h=10.0),)))
    window.select_page("p2")

    renderer.deliver_pdf(renderer.pdf_requests[0], b"%PDF-snap")
    assert len(h["written"]) == 1
    assert h["written"][0][0] == original_page
    assert all(item.id != "b_late" for item in h["written"][0][0].items)


def test_cancel_while_waiting_ignores_late_replies_and_writes_nothing(harness) -> None:
    proj = Project("j1", "a.gra", b"data")
    g1 = _graph("g1", "グラフ1", "j1", w=60.0, h=40.0)
    g2 = _graph("g2", "グラフ2", "j1", w=70.0, h=50.0)
    h = harness((g1, g2), projects={"j1": proj})
    renderer = h["renderer"]

    assert h["ctrl"].export_current_page() is True
    prog = h["progresses"][0]
    assert prog.updates == [(0, 2)]
    renderer.deliver_pdf(renderer.pdf_requests[0], b"%PDF-1")
    assert prog.updates == [(0, 2), (1, 2)]

    # 途中で [やめる]
    prog.cancel()
    assert not h["ctrl"].is_waiting and prog.finished and h["results"] == [False]

    # 後から残りの返事や失敗が来ても何も書かず、エラーも出さない
    renderer.deliver_pdf(renderer.pdf_requests[1], b"%PDF-2")
    renderer.fail_pdf(renderer.pdf_requests[1], "遅れた失敗")
    assert h["written"] == [] and h["errors"] == [] and h["noticed"] == []


def test_single_graph_failure_writes_nothing_and_shows_name_and_reason(harness) -> None:
    proj = Project("j1", "a.gra", b"data")
    g1 = _graph("g1", "吸光度", "j1", w=60.0, h=40.0)
    g2 = _graph("g2", "電流電圧", "j1", w=70.0, h=50.0)
    h = harness((g1, g2), projects={"j1": proj})
    renderer = h["renderer"]

    assert h["ctrl"].export_current_page() is True
    renderer.fail_pdf(renderer.pdf_requests[0], "プラグインが入っていません。")
    assert not h["ctrl"].is_waiting
    assert h["progresses"][0].finished
    assert h["written"] == []
    assert len(h["errors"]) == 1
    assert "「吸光度」を描けなかったので、書き出しませんでした" in h["errors"][0][1]
    assert "プラグインが入っていません。" in h["errors"][0][1]

    # もう 1 つのグラフが後から届いても書かない
    renderer.deliver_pdf(renderer.pdf_requests[1], b"%PDF-2")
    assert h["written"] == [] and len(h["errors"]) == 1


def test_graph_notices_ask_before_writing_and_respect_choice(harness) -> None:
    proj = Project("j1", "a.gra", b"data")
    g1 = _graph("g1", "グラフA", "j1", w=80.0, h=60.0)
    g_hide = _graph("g2", "隠したグラフ", "j1", w=50.0, h=40.0, hidden=True)
    renders = (
        _kept_render(g1, proj, pdf=b"%PDF-A", notice="書体に無い文字があり、□ で出ています。"),
        _kept_render(g_hide, proj, pdf=b"%PDF-H", notice="隠しているので出ない"),
    )
    h = harness((g1, g_hide), projects={"j1": proj}, renders=renders)

    # [やめる] を選ぶ → 書かない
    h["state"]["notice_ok"] = False
    assert h["ctrl"].export_current_page() is False
    assert h["noticed"] == [(("グラフA", "書体に無い文字があり、□ で出ています。"),)]
    assert h["written"] == [] and h["window"].toast_label.text() != EXPORTED_TOAST

    # [書き出す] を選ぶ → 書く
    h["state"]["notice_ok"] = True
    assert h["ctrl"].export_current_page() is True
    assert len(h["written"]) == 1 and h["window"].toast_label.text() == EXPORTED_TOAST


def test_exports_from_folica_renders_without_graphica_installed(harness, tmp_path: Path) -> None:
    proj = Project("j1", "a.gra", b"data")
    g1 = _graph("g1", "グラフA", "j1")
    folica_path = tmp_path / "saved.folica"
    doc = Document(pages=(Page(id="p1", name="論文用", width=180.0, height=100.0, items=(g1,)),), projects={"j1": proj})
    save_document(doc, folica_path, (_kept_render(g1, proj, pdf=b"%PDF-from-folica"),))

    def no_graphica():
        raise GraphicaUnavailable("Graphica が見つかりません")

    renderer = GraphicaRenderer(no_graphica)
    h = harness(renderer=renderer)
    window = h["window"]
    assert window.open_file(folica_path, prompt_if_dirty=False)

    assert h["ctrl"].export_current_page() is True
    assert not h["ctrl"].is_waiting
    assert h["progresses"] == [] and h["errors"] == []
    assert len(h["written"]) == 1 and h["written"][0][1] == {"g1": b"%PDF-from-folica"}


def test_write_errors_and_locked_file_show_message_without_toast(harness, monkeypatch) -> None:
    h = harness()
    window = h["window"]
    h["ctrl"].write_pdf = None  # モジュールの write_page_pdf 経路を使う

    def raise_export_error(_page, _pdfs, _target) -> None:
        raise ExportError("ほかのソフトで開いているかもしれません。閉じてから、もう一度書き出してください")

    monkeypatch.setattr(export_controller, "write_page_pdf", raise_export_error)
    assert h["ctrl"].export_current_page() is False
    assert len(h["errors"]) == 1 and LOCKED_FILE_MESSAGE in h["errors"][0][1]
    assert window.toast_label.text() != EXPORTED_TOAST

    def raise_perm(_page, _pdfs, _target) -> None:
        raise PermissionError("locked")

    monkeypatch.setattr(export_controller, "write_page_pdf", raise_perm)
    assert h["ctrl"].export_current_page() is False
    assert len(h["errors"]) == 2 and h["errors"][1][1] == LOCKED_FILE_MESSAGE


def test_export_does_not_modify_history_or_dirty_flag(harness, tmp_path: Path) -> None:
    h = harness(current_file=tmp_path / "doc.folica")
    window = h["window"]
    assert not window.history.is_dirty and not window.history.can_undo and "●" not in window.file_tab_label.text()
    before_doc = window.document

    assert h["ctrl"].export_current_page() is True
    assert window.document is before_doc
    assert not window.history.is_dirty and not window.history.can_undo and "●" not in window.file_tab_label.text()

    # 未保存の図でも、書き出し後に未保存の印や履歴が変わらない
    window.apply_document(add_items(window.document, "p1", (Box(id="b1", name="箱", kind="rect", x=5.0, y=5.0, w=10.0, h=10.0),)))
    undo_depth = len(window.history._undo_stack)
    assert window.history.is_dirty and "●" in window.file_tab_label.text()
    assert h["ctrl"].export_current_page() is True
    assert window.history.is_dirty and len(window.history._undo_stack) == undo_depth and "●" in window.file_tab_label.text()


def test_window_close_cancels_waiting_export(harness) -> None:
    proj = Project("j1", "a.gra", b"data")
    g1 = _graph("g1", "グラフA", "j1")
    h = harness((g1,), projects={"j1": proj})
    window, renderer = h["window"], h["renderer"]
    window.show()
    QApplication.processEvents()

    assert h["ctrl"].export_current_page() is True
    assert h["ctrl"].is_waiting
    assert window.close()
    assert not h["ctrl"].is_waiting and h["progresses"][0].finished

    renderer.deliver_pdf(renderer.pdf_requests[0], b"%PDF-late")
    assert h["written"] == [] and h["errors"] == []


@pytest.mark.parametrize("scenario", ["replaced_pdf", "png_interrupt", "crash", "unavailable"])
def test_export_never_hangs_with_graphica_renderer_interrupts_and_failures(
    qapp, harness, tmp_path: Path, scenario: str,
) -> None:
    log_path = tmp_path / f"{scenario}.log"
    if scenario == "unavailable":
        def find_cmd():
            raise GraphicaUnavailable("Graphica がありません")
    else:
        def find_cmd():
            return [sys.executable, WORKER, "ok", str(log_path)]

    renderer = GraphicaRenderer(find_cmd)
    order = "crash" if scenario == "crash" else "hang"
    proj = Project("j1", "a.gra", order.encode())
    g1 = _graph("g1", "グラフA", "j1", font_pt=None, font=None)
    # 画面用の PNG だけ入れておき、PDF は無い状態から書き出す
    h = harness((g1,), projects={"j1": proj}, renders=(_kept_render(g1, proj, pdf=None),), renderer=renderer)
    window = h["window"]

    h["ctrl"].export_current_page()
    if scenario in ("replaced_pdf", "png_interrupt"):
        _wait_until(qapp, lambda: log_path.exists() and "job hang " in log_path.read_text(encoding="utf-8"))
        if scenario == "replaced_pdf":
            renderer.request_pdf(RenderRequest("g1", Project("j1", "a.gra", b"ok"), 90.0, 60.0, None, None))
        else:
            # 編集中にグラフの大きさが変わり PNG 描画が割り込む
            window.apply_document(update_item(window.document, "p1", "g1", w=95.0))

    _wait_until(qapp, lambda: not h["ctrl"].is_waiting and len(h["results"]) >= 1)
    assert h["results"][0] is False
    assert h["written"] == []
    assert len(h["errors"]) == 1
    assert "「グラフA」を描けなかったので、書き出しませんでした" in h["errors"][0][1]


def test_change_while_choosing_where_to_save_is_exported(harness, tmp_path: Path) -> None:
    """保存先を選んでいる間に図が替わったら、替わった後の図を書く。画面と違う古い図を渡さないため。"""
    h = harness((Box(id="b", name="箱", kind="rect", x=2.0, y=2.0, w=10.0, h=10.0),))
    window = h["window"]
    late = Box(id="late", name="後足し", kind="rect", x=20.0, y=2.0, w=10.0, h=10.0)

    def choose(_default: Path, _format: str) -> Path:
        window.apply_document(add_items(window.document, "p1", (late,)))
        return tmp_path / "out.pdf"

    h["ctrl"].choose_save_path = choose
    assert h["ctrl"].export_current_page() is True
    assert [item.id for item in h["written"][0][0].items] == ["b", "late"]


def test_warning_found_while_making_the_pdf_is_asked(harness) -> None:
    """絵を描いたのとは別の PC で PDF だけを作ると、□になる文字が、そこで初めて見つかる。"""
    h = harness((_graph("g1", "吸光度", "j1"),), projects={"j1": Project("j1", "a.gra", b"data")})
    h["state"]["notice_ok"] = False
    h["ctrl"].export_current_page()
    request = h["renderer"].pdf_requests[-1]
    h["renderer"].pdf_notice.emit(request, "□になった文字があります")
    h["renderer"].deliver_pdf(request, b"%PDF-x")
    assert h["noticed"] == [(("吸光度", "□になった文字があります"),)]
    assert not h["written"] and h["results"] == [False]


def test_opening_another_drawing_stops_the_waiting_export(harness) -> None:
    h = harness((_graph("g1", "吸光度", "j1"),), projects={"j1": Project("j1", "a.gra", b"data")})
    h["ctrl"].export_current_page()
    request = h["renderer"].pdf_requests[-1]
    h["window"].new_document(prompt_if_dirty=False)
    assert not h["ctrl"].is_waiting and h["progresses"][-1].finished
    h["renderer"].deliver_pdf(request, b"%PDF-x")
    assert not h["written"] and not h["errors"]


def test_renderer_without_pdf_never_keeps_the_user_waiting(harness) -> None:
    from folica.render.fake import FakeRenderer

    h = harness((_graph("g1", "吸光度", "j1"),), projects={"j1": Project("j1", "a.gra", b"data")}, renderer=FakeRenderer())
    h["ctrl"].export_current_page()
    assert not h["ctrl"].is_waiting and not h["written"] and "吸光度" in h["errors"][0][1]


def test_real_writer_from_button_to_file_with_japanese_text(harness, tmp_path: Path) -> None:
    from pypdf import PdfReader

    from folica.model.document import RichText, Run, Text

    rich = RichText(paragraphs=((Run("試料の測定"),),), font="Yu Gothic", size_pt=10.0, color="#111111")
    text = Text(id="t", name="t", x=5.0, y=5.0, text=rich)
    h = harness((text,))
    h["ctrl"].write_pdf = None
    assert h["ctrl"].export_current_page() is True and not h["errors"]
    page = PdfReader(tmp_path / "out.pdf").pages[0]
    assert "試料の測定" in page.extract_text()
    fonts = [f.get_object()["/DescendantFonts"][0].get_object()["/FontDescriptor"] for f in page["/Resources"]["/Font"].values()]
    assert fonts and all("/FontFile2" in f or "/FontFile3" in f for f in fonts)


@pytest.mark.parametrize(("typed", "kind", "saved"), [
    ("a.png", "PNG", "a.png"), ("a.png", "TIFF", "a.tif"),
    ("a.tiff", "PNG", "a.tiff"), ("a", "TIFF", "a.tif"), ("図 1.5", "PNG", "図 1.5.png"),
])
def test_picture_kind_follows_the_choice(qapp, tmp_path: Path, monkeypatch, typed, kind, saved) -> None:
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName",
        lambda _p, _t, _d, kinds: (str(tmp_path / typed), next(k for k in kinds.split(";;") if k.startswith(kind))),
    )
    assert choose_export_path(None, tmp_path / "a.png", "raster") == tmp_path / saved


def test_picture_is_written_from_the_graph_pdfs(harness, tmp_path: Path) -> None:
    project = Project("j1", "a.gra", b"data")
    graph = _graph("g1", "吸光度", "j1")
    h = harness((graph,), projects={"j1": project}, renders=(_kept_render(graph, project),))
    h["state"].update(format="raster", save_path=tmp_path / "a.png")
    sent: list[tuple] = []
    h["ctrl"].write_file = lambda page, graphs, target, choice: sent.append((graphs, target, choice)) or ()
    assert h["ctrl"].export_current_page() is True
    assert sent == [({"g1": b"%PDF-ok"}, tmp_path / "a.png", ExportChoice("raster", 300))]
    assert h["suggested_paths"][0].suffix == ".png" and not h["written"]


def _svg_harness(harness, tmp_path: Path, export_format: str):
    h = harness((_graph("g1", "吸光度", "j1"),), projects={"j1": Project("j1", "a.gra", b"data")})
    h["state"].update(format=export_format, save_path=tmp_path / f"a.{export_format}")
    h["asked"], h["sent"], h["notes"] = [], [], []
    h["renderer"].request_svg = lambda request, as_shapes: h["asked"].append((request, as_shapes))
    h["ctrl"].write_file = lambda page, graphs, target, choice: h["sent"].append((graphs, target, choice.format)) or h["lines"]
    h["ctrl"].show_notes = lambda summary, lines: h["notes"].append(tuple(lines))
    h["lines"] = ()
    return h


@pytest.mark.parametrize("export_format", ["svg", "pptx"])
def test_svg_and_powerpoint_file_wait_for_the_graph_svgs(harness, tmp_path: Path, export_format: str) -> None:
    h = _svg_harness(harness, tmp_path, export_format)
    h["lines"] = ("書体を替えました。",)
    assert h["ctrl"].export_current_page() is True and h["ctrl"].is_waiting
    (request, as_shapes), = h["asked"]
    assert as_shapes is False
    h["renderer"].svg_done.emit(SvgResult(request, False, b"<svg/>", "", "□になった文字があります"))
    assert h["sent"] == [({"g1": b"<svg/>"}, tmp_path / f"a.{export_format}", export_format)]
    assert h["noticed"] == [(("吸光度", "□になった文字があります"),)] and h["notes"] == [("書体を替えました。",)]
    assert h["results"] == [True] and h["progresses"][0].finished and not h["ctrl"].is_waiting
    h["ctrl"].export_current_page()
    assert len(h["asked"]) == 1 and h["results"] == [True, True], "2回目は、覚えている絵を使う"


def test_svg_failure_and_cancel(harness, tmp_path: Path) -> None:
    h = _svg_harness(harness, tmp_path, "svg")
    h["ctrl"].export_current_page()
    h["renderer"].svg_done.emit(SvgResult(h["asked"][0][0], False, b"", "小さすぎます。"))
    assert "吸光度" in h["errors"][0][1] and "小さすぎます。" in h["errors"][0][1] and h["results"] == [False]
    h["ctrl"].export_current_page()
    h["progresses"][-1].cancel()
    h["renderer"].svg_done.emit(SvgResult(h["asked"][1][0], False, b"<svg/>"))
    assert h["results"] == [False, False] and not h["sent"]


@pytest.mark.parametrize(("export_format", "suffix"), [("raster", ".png"), ("raster", ".tif"), ("svg", ".svg"), ("pptx", ".pptx")])
def test_real_files_from_the_button(harness, tmp_path: Path, export_format: str, suffix: str) -> None:
    h = harness((Box(id="x", name="四角", kind="rect", x=5.0, y=5.0, w=20.0, h=10.0, fill="#1A73E8"),))
    target = tmp_path / f"out{suffix}"
    h["state"].update(format=export_format, save_path=target)
    h["ctrl"].show_notes = lambda *said: h["errors"].append(said)
    assert h["ctrl"].export_current_page() is True and not h["errors"]
    assert target.stat().st_size > 100 and [p.name for p in tmp_path.iterdir()] == [target.name]


def test_text_as_shapes_reaches_graphs_and_words(harness, tmp_path: Path) -> None:
    h = _svg_harness(harness, tmp_path, "svg")
    h["ctrl"].choose_format = lambda: ExportChoice("svg", text_as_shapes=True)
    chosen: list[ExportChoice] = []
    h["ctrl"].write_file = lambda _page, _graphs, _target, choice: chosen.append(choice) or ()
    h["ctrl"].export_current_page()
    request, as_shapes = h["asked"][0]
    assert as_shapes is True
    h["renderer"].svg_done.emit(SvgResult(request, True, b"<svg/>"))
    assert chosen[0].text_as_shapes and h["results"] == [True]
