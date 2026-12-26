"""「データを抜いて保存」の流れと、抜いたファイルを開いた後の動き。"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image
from pypdf import PdfReader
from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImage

from folica.model.document import Document, Graph, Page, Project
from folica.model.renders import KeptRender, render_key
from folica.model.storage import load_with_renders, save_document
from folica.render.base import NO_DATA, GraphRenderer
from folica.ui.export_dialog import ExportChoice
from folica.ui.main_window import MainWindow
from folica.ui.share_controller import SAVED_TOAST, ShareDialog

PROJECT = Project("j", "a_secret.gra", b"SECRET")
GRAPH = Graph(id="g", name="a_secret", x=10.0, y=5.0, w=50.0, h=40.0, project="j")


class _Renderer(GraphRenderer):
    def __init__(self) -> None:
        super().__init__()
        self.asked: list = []

    def request(self, request) -> None:
        self.asked.append(request)

    def request_pdf(self, request) -> None:
        self.asked.append(request)

    def request_svg(self, request, as_shapes) -> None:
        self.asked.append(request)


def _png(color: int = 0xFF1A73E8) -> bytes:
    image, out = QImage(100, 80, QImage.Format.Format_ARGB32), QBuffer()
    image.fill(color)
    out.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(out, "PNG")
    return bytes(out.data())


@pytest.fixture
def case(qapp, tmp_path: Path):
    made: list[MainWindow] = []

    def make(graph: Graph = GRAPH, *, drawn: bool = True):
        renderer = _Renderer()
        window = MainWindow(theme="light", renderer=renderer)
        made.append(window)
        doc = Document((Page("p", "論文用", 180.0, 100.0, items=(graph,)),), {"j": PROJECT})
        key = render_key(PROJECT, graph.w, graph.h, graph.font_pt, graph.font)
        renders = (KeptRender("g", key, "2.12.0", (), None, _png(), b"%PDF-1"),) if drawn else ()
        save_document(doc, tmp_path / "元.folica", renders)
        window.open_file(tmp_path / "元.folica")
        errors: list[tuple[str, str]] = []
        window.share.choose_way = lambda: False
        window.share.choose_path = lambda default: default
        window.share.show_error = lambda title, text: errors.append((title, text))
        return window, renderer, errors

    yield make
    for window in made:
        window.confirm_discard_or_save = lambda: True
        window.close()


def test_saves_a_copy_and_leaves_the_open_drawing_alone(case, tmp_path: Path) -> None:
    window, _renderer, errors = case()
    before = (window.document, window.current_file, (tmp_path / "元.folica").read_bytes())
    assert window.share.save_copy() is True and not errors
    assert (window.document, window.current_file, (tmp_path / "元.folica").read_bytes()) == before
    doc, renders = load_with_renders(tmp_path / "元_データなし.folica")
    assert all(p.removed and not p.data for p in doc.projects.values()) and [r.pdf for r in renders] == [None]
    assert window.toast_label.text() == SAVED_TOAST


def test_never_overwrites_the_open_file(case, tmp_path: Path) -> None:
    window, _renderer, errors = case()
    before = (tmp_path / "元.folica").read_bytes()
    window.share.choose_path = lambda _default: tmp_path / "." / "元.FOLICA"
    assert window.share.save_copy() is False
    assert "別の名前" in errors[0][1] and (tmp_path / "元.folica").read_bytes() == before


def test_waits_for_the_picture_and_tells_which_one(case, tmp_path: Path) -> None:
    window, _renderer, errors = case(drawn=False)
    assert window.share.save_copy() is False
    assert "論文用" in errors[0][1] and "a_secret" in errors[0][1]
    assert [p.name for p in tmp_path.iterdir()] == ["元.folica"]
    for give_up in ("choose_way", "choose_path"):
        setattr(window.share, give_up, lambda *_a: None)
        assert window.share.save_copy() is False and len(errors) == 1


def _open_copy(window: MainWindow, tmp_path: Path) -> Graph:
    assert window.share.save_copy()
    assert window.open_file(tmp_path / "元_データなし.folica", prompt_if_dirty=False)
    return window.document.pages[0].items[0]


def test_opened_copy_shows_the_picture_and_explains_what_it_cannot_do(case, tmp_path: Path) -> None:
    window, renderer, _errors = case()
    graph = _open_copy(window, tmp_path)
    renderer.asked.clear()
    visual = window.graph_controller.visual_for("g")
    assert visual.image is not None and not visual.pending and visual.error is None
    assert window.graph_edit.open_graph("g") is False
    page = window.document.pages[0]
    window.apply_document(replace(window.document, pages=(replace(page, items=(replace(graph, w=70.0),)),)))
    visual = window.graph_controller.visual_for("g")
    assert visual.image is not None and not visual.pending and visual.error == NO_DATA
    told: list[str] = []
    window.powerpoint.show_error = lambda _t, text: told.append(text)
    window.powerpoint.copy()
    assert NO_DATA in told[0] and not renderer.asked, "描く役には頼まない"
    window.undo()
    assert window.graph_controller.visual_for("g").error is None


def test_opened_copy_can_still_be_exported_as_pixels(case, tmp_path: Path) -> None:
    window, _renderer, _errors = case()
    _open_copy(window, tmp_path)
    control, told = window.export_controller, []
    control.choose_format = lambda: ExportChoice("pdf")
    control.choose_save_path = lambda _p, _f: tmp_path / "a.pdf"
    control.ask_notices = lambda notices: told.extend(notices) or True
    control.show_error = lambda *said: told.append(said)
    assert control.export_current_page() is True
    assert told[0][0] == "グラフ 1" and "画素" in told[0][1]
    page = PdfReader(tmp_path / "a.pdf").pages[0]
    assert [i.image.size for i in page.images] == [(100, 80)], "画素の数は変えない"
    control.choose_format = lambda: ExportChoice("raster", 254)
    control.choose_save_path = lambda _p, _f: tmp_path / "a.png"
    assert control.export_current_page() is True
    with Image.open(tmp_path / "a.png") as image:  # 1 mm が 10 画素
        for x, y in ((103, 53), (597, 447), (300, 200)):
            assert image.getpixel((x, y)) == (0x1A, 0x73, 0xE8)
        for x, y in ((97, 200), (603, 200), (300, 47), (300, 453)):
            assert image.getpixel((x, y)) == (255, 255, 255)


def test_dialog_starts_with_the_safer_way(qapp) -> None:
    dialog = ShareDialog()
    assert dialog.pixels_radio.isChecked()
    dialog.lines_radio.click()
    assert not dialog.pixels_radio.isChecked()
