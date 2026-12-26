"""書き出す画面でシートを選び、まとめて書き出す流れ。"""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtWidgets import QFileDialog

from folica.model.document import Box, Document, Graph, Page, Project
from folica.render.base import GraphRenderer, RenderRequest, SvgResult
from folica.ui import export_controller, export_dialog
from folica.ui.export_controller import numbered_export_paths, resolve_export_pages
from folica.ui.export_dialog import ExportChoice, ExportDialog, format_overwrite_message
from folica.ui.main_window import MainWindow


class _Renderer(GraphRenderer):
    def __init__(self) -> None:
        super().__init__()
        self.pdfs: list[RenderRequest] = []
        self.svgs: list[tuple[RenderRequest, bool]] = []

    def request(self, request: RenderRequest) -> None: ...

    def request_pdf(self, request: RenderRequest) -> None:
        self.pdfs.append(request)

    def request_svg(self, request: RenderRequest, as_shapes: bool) -> None:
        self.svgs.append((request, as_shapes))


class _Progress:
    def __init__(self, done: int, total: int, on_cancel) -> None:
        self.updates, self.cancel, self.finished = [(done, total)], on_cancel, False

    def update_progress(self, done: int, total: int) -> None:
        self.updates.append((done, total))

    def finish(self) -> None:
        self.finished = True


def _graph(item_id: str, name: str, project: str = "j1") -> Graph:
    return Graph(item_id, name, 10.0, 10.0, 40.0, 30.0, project, font_pt=8.0, font="Arial")


def _doc() -> Document:
    """タブ「図」にシート3枚(1と3に同じグラフ、2に別のグラフ)と、別のタブ。"""
    def sheet(i: int, *items: Graph) -> Page:
        return Page(f"p{i}", "図", 100.0, 60.0, items=items, tab="t")

    pages = (
        sheet(1, _graph("g1", "吸収")), sheet(2, _graph("g2", "発光", "j2")), sheet(3, _graph("g3", "吸収の写し")),
        Page("other", "別", 80.0, 80.0),
    )
    return Document(pages, {"j1": Project("j1", "a.gra", b"one"), "j2": Project("j2", "b.gra", b"two")})


@pytest.fixture
def flow(qapp, tmp_path: Path, monkeypatch):
    renderer = _Renderer()
    window = MainWindow(theme="light", renderer=renderer)
    window._replace_document(_doc(), None, ())
    ctrl = window.export_controller
    state = {
        "choice": ExportChoice("pdf", 300, sheets=("p1", "p2", "p3")), "path": tmp_path / "図.pdf", "overwrite": True,
        "errors": [], "asked": [], "progress": [], "written": [], "results": [], "suggested": [],
    }

    def progress(done, total, on_cancel):
        state["progress"].append(_Progress(done, total, on_cancel))
        return state["progress"][-1]

    def path(suggested, _format):
        state["suggested"].append(suggested)
        return state["path"]

    ctrl.choose_format = lambda: state["choice"]
    ctrl.choose_save_path = path
    ctrl.ask_overwrite = lambda paths: (state["asked"].append(tuple(paths)), state["overwrite"])[1]
    ctrl.open_progress = progress
    ctrl.ask_notices = lambda _n: True
    ctrl.show_error = lambda _title, text: state["errors"].append(text)
    ctrl.finished.connect(state["results"].append)
    monkeypatch.setattr(export_controller, "write_pages_pdf",
                        lambda pages, pdfs, target, *, doc: state["written"].append(([p.id for p in pages], pdfs, target)))
    monkeypatch.setattr(export_controller, "write_pages_file",
                        lambda doc, pages, got, targets, choice: (state["written"].append(([p.id for p in pages], got, targets)), ())[1])
    yield window, ctrl, renderer, state
    ctrl.close()
    window.graph_edit.close()
    window.backup.close()
    renderer.close()


# --- 画面 -----------------------------------------------------------------------------------------


def test_dialog_hides_the_choice_for_a_single_sheet(qapp) -> None:
    dialog = ExportDialog(sheets=(Page("p", "図", 100.0, 60.0),), current_id="p")
    assert dialog.scope_card.isHidden() and dialog.choice().sheets == ()
    dialog.deleteLater()


def test_dialog_picks_sheets_by_number(qapp) -> None:
    sheets = _doc().pages[:3]
    dialog = ExportDialog(sheets=sheets, current_id="p2")
    assert not dialog.scope_card.isHidden() and dialog.sheet_picker.isHidden()
    assert dialog.choice().sheets == ()

    dialog.all_sheets_radio.click()
    assert dialog.choice().sheets == ("p1", "p2", "p3") and dialog.sheet_picker.isHidden()

    dialog.selected_sheets_radio.click()
    assert not dialog.sheet_picker.isHidden()
    assert [dialog.sheet_checks[p.id].text() for p in sheets] == ["1", "2", "3"]
    assert dialog.choice().sheets == ("p2",)  # 初めは、今のシートだけ
    dialog.sheet_checks["p2"].click()
    assert not dialog.export_button.isEnabled()  # 1枚も選んでいない
    dialog.sheet_checks["p3"].click()
    dialog.sheet_checks["p1"].click()
    assert dialog.export_button.isEnabled() and dialog.choice().sheets == ("p1", "p3")

    dialog.current_sheet_radio.click()
    assert dialog.choice().sheets == () and dialog.export_button.isEnabled()
    dialog.deleteLater()


def test_overwrite_message_shortens_a_long_list() -> None:
    paths = [Path(f"図_{i}.png") for i in range(1, 6)]
    assert format_overwrite_message(paths[:2]) == "「図_1.png」、「図_2.png」はすでにあります。置き換えますか？"
    assert format_overwrite_message(paths) == "「図_1.png」、「図_2.png」、「図_3.png」、ほか 2 個はすでにあります。置き換えますか？"


# --- どのシートを、何という名前で --------------------------------------------------------------------


def test_sheets_come_in_tab_order_and_never_from_another_tab() -> None:
    doc = _doc()
    assert [p.id for p in resolve_export_pages(doc, "p2", ())] == ["p2"]
    assert [p.id for p in resolve_export_pages(doc, "p2", ("p3", "other", "p1", "gone"))] == ["p1", "p3"]


def test_number_is_the_place_in_the_tab() -> None:
    doc, target = _doc(), Path("図.png")
    some = resolve_export_pages(doc, "p1", ("p1", "p3"))
    assert [p.name for p in numbered_export_paths(doc, some, target, "raster")] == ["図_1.png", "図_3.png"]
    assert numbered_export_paths(doc, some[:1], target, "svg") == (target,)
    assert numbered_export_paths(doc, some, Path("図.pdf"), "pdf") == (Path("図.pdf"),)


# --- 流れ -----------------------------------------------------------------------------------------


def test_the_same_picture_is_asked_once_and_progress_covers_every_sheet(flow, tmp_path: Path) -> None:
    _window, ctrl, renderer, state = flow
    assert ctrl.export_current_page()
    assert [r.project.id for r in renderer.pdfs] == ["j1", "j2"]
    renderer.pdf_ready.emit(renderer.pdfs[0], b"%PDF-1")
    assert state["written"] == []
    renderer.pdf_ready.emit(renderer.pdfs[1], b"%PDF-2")
    assert state["progress"][0].updates == [(0, 3), (2, 3), (3, 3)] and state["progress"][0].finished
    assert state["written"] == [(["p1", "p2", "p3"], {"g1": b"%PDF-1", "g2": b"%PDF-2", "g3": b"%PDF-1"}, tmp_path / "図.pdf")]
    assert state["results"] == [True] and state["errors"] == []


def test_changes_made_while_waiting_are_not_mixed_in(flow) -> None:
    window, ctrl, renderer, state = flow
    ctrl.export_current_page()
    window.sheets.add()
    for request in list(renderer.pdfs):
        renderer.pdf_ready.emit(request, b"%PDF")
    assert state["written"][0][0] == ["p1", "p2", "p3"]


def test_a_failed_graph_stops_everything_and_names_the_sheet(flow) -> None:
    _window, ctrl, renderer, state = flow
    ctrl.export_current_page()
    renderer.pdf_failed.emit(renderer.pdfs[1], "読めません。")
    assert state["errors"] == ["シート「図 2」の「発光」を描けなかったので、書き出しませんでした。\n読めません。"]
    assert state["written"] == [] and state["results"] == [False] and not ctrl.is_waiting


def test_cancel_stops_everything(flow) -> None:
    _window, ctrl, renderer, state = flow
    ctrl.export_current_page()
    state["progress"][0].cancel()
    for request in list(renderer.pdfs):
        renderer.pdf_ready.emit(request, b"%PDF")
    assert state["written"] == [] and state["results"] == [False] and state["errors"] == []


@pytest.mark.parametrize("export_format", ["svg", "pptx"])
def test_svg_formats_collect_every_sheet(flow, tmp_path: Path, export_format: str) -> None:
    _window, ctrl, renderer, state = flow
    state["choice"] = ExportChoice(export_format, sheets=("p1", "p2", "p3"))
    state["path"] = tmp_path / f"図.{export_format}"
    ctrl.export_current_page()
    assert len(renderer.svgs) == 2
    for request, shapes in list(renderer.svgs):
        renderer.svg_done.emit(SvgResult(request, shapes, request.project.data))
    ids, got, targets = state["written"][0]
    assert ids == ["p1", "p2", "p3"] and got == {"g1": b"one", "g2": b"two", "g3": b"one"}
    names = ["図_1.svg", "図_2.svg", "図_3.svg"] if export_format == "svg" else ["図.pptx"]
    assert [t.name for t in targets] == names


@pytest.mark.parametrize("export_format", ["svg", "pptx"])
def test_svg_failure_names_the_sheet(flow, tmp_path: Path, export_format: str) -> None:
    _window, ctrl, renderer, state = flow
    state["choice"] = ExportChoice(export_format, sheets=("p1", "p2", "p3"))
    state["path"] = tmp_path / f"図.{export_format}"
    ctrl.export_current_page()
    failing = next(r for r in renderer.svgs if r[0].project.id == "j2")
    renderer.svg_done.emit(SvgResult(*failing, b"", "小さすぎます。"))
    assert len(state["errors"]) == 1 and state["errors"][0].startswith("シート「図 2」の「発光」")
    assert "小さすぎます。" in state["errors"][0] and state["written"] == [] and state["results"] == [False]


def test_overwrite_is_asked_once_for_all_numbered_files(flow, tmp_path: Path) -> None:
    _window, ctrl, renderer, state = flow
    state["choice"] = ExportChoice("raster", 300, sheets=("p1", "p2", "p3"))
    state["path"] = tmp_path / "図.png"
    (tmp_path / "図_1.png").write_bytes(b"old")
    (tmp_path / "図_3.png").write_bytes(b"old")
    state["overwrite"] = False
    assert ctrl.export_current_page() is False
    assert state["asked"] == [(tmp_path / "図_1.png", tmp_path / "図_3.png")]
    assert renderer.pdfs == [] and state["results"] == [False]


def test_the_builtin_chooser_does_not_ask_about_the_unnumbered_name(flow, tmp_path: Path, monkeypatch) -> None:
    """「図.png」は書かないので、それがあっても聞かない。"""
    _window, ctrl, _renderer, state = flow
    state["choice"] = ExportChoice("raster", 300, sheets=("p1", "p2"))
    (tmp_path / "図.png").write_bytes(b"other")
    ctrl.choose_save_path = ctrl._builtin_save_chooser
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_a: (str(tmp_path / "図.png"), "PNG (*.png)"))
    monkeypatch.setattr(export_dialog, "ask_overwrite", lambda *_a: pytest.fail("聞かなくてよい"))
    assert ctrl.export_current_page() is True
    assert state["asked"] == []


@pytest.mark.parametrize(
    ("export_format", "name", "made"),
    [
        ("pdf", "図.pdf", ["図.pdf"]), ("pptx", "図.pptx", ["図.pptx"]),
        ("raster", "図.png", ["図_1.png", "図_3.png"]), ("svg", "図.svg", ["図_1.svg", "図_3.svg"]),
    ],
)
def test_real_files_are_made(qapp, tmp_path: Path, export_format: str, name: str, made: list[str]) -> None:
    pages = tuple(Page(f"p{i}", "図", 40.0, 30.0, items=(Box(f"b{i}", "四角", "rect", 5.0, 5.0, 20.0, 10.0),), tab="t") for i in (1, 2, 3))
    window = MainWindow(theme="light", renderer=_Renderer())
    window._replace_document(Document(pages), None, ())
    ctrl, errors = window.export_controller, []
    ctrl.choose_format = lambda: ExportChoice(export_format, 300, sheets=("p1", "p3"))
    ctrl.choose_save_path = lambda _p, _f: tmp_path / name
    ctrl.ask_notices = lambda _n: True
    ctrl.show_error = lambda _title, text: errors.append(text)
    assert ctrl.export_current_page() is True and errors == []
    assert sorted(p.name for p in tmp_path.iterdir()) == made
    ctrl.close()
    window.graph_edit.close()
    window.backup.close()
