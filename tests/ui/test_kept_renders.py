"""最後の絵を保存し、Graphica の無い PC でも見えるようにする。"""

from __future__ import annotations

from dataclasses import replace

import pytest
from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QColor, QImage

from folica.model.document import Document, Graph, Page, Project
from folica.model.edit import update_items
from folica.model.storage import load_with_renders
from folica.render.base import GraphRenderer, RenderRequest, RenderResult
from folica.ui.main_window import MainWindow


def _png(color: str) -> bytes:
    image = QImage(8, 8, QImage.Format.Format_ARGB32)
    image.fill(QColor(color))
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


class _Renderer(GraphRenderer):
    def __init__(self, version: str = "2.12.0", works: bool = True) -> None:
        super().__init__()
        self.version, self.works = version, works
        self.asked: list[RenderRequest] = []
        self.pdfs: list[RenderRequest] = []

    def request(self, request: RenderRequest) -> None:
        self.asked.append(request)

    def request_pdf(self, request: RenderRequest) -> None:
        self.pdfs.append(request)

    def answer(self) -> None:
        while self.asked:
            request = self.asked.pop(0)
            if self.works:
                self.rendered.emit(RenderResult(request, _png("#336699"), None, ((5.0, 5.0, 30.0, 20.0),), None, self.version))
            else:
                self.failed.emit(request, "Graphica が見つかりません")
        while self.pdfs:
            self.pdf_ready.emit(self.pdfs.pop(0), b"%PDF")


def _graph(item: str, x: float = 5.0) -> Graph:
    return Graph(id=item, name=item, x=x, y=5.0, w=50.0, h=40.0, project="j", font_pt=8.0)


@pytest.fixture
def drawn(qapp, tmp_path):
    renderer = _Renderer()
    window = MainWindow(renderer=renderer)
    second = Page(id="p2", name="2", width=100.0, height=80.0, items=(_graph("c"),))
    first = Page(id="p1", name="1", width=180.0, height=80.0, items=(_graph("a"), _graph("b", 60.0)))
    window._replace_document(Document(pages=(first, second), projects={"j": Project("j", "a.gra", b"one")}), None)
    renderer.answer()
    path = tmp_path / "a.folica"
    assert window.save_file_as(path)
    return window, renderer, path


def _open(path, **options) -> tuple[MainWindow, _Renderer]:
    renderer = _Renderer(**options)
    window = MainWindow(renderer=renderer)
    assert window.open_file(path)
    return window, renderer


def _resize(window: MainWindow, item: str, width: float) -> None:
    window.apply_document(update_items(window.document, window.current_page_id, {item: {"w": width}}))


def test_saved_pictures_are_shown_without_drawing_again(drawn) -> None:
    window, renderer = _open(drawn[2], works=False)
    assert not renderer.asked, "開いただけでは描き直さない"
    for item in ("a", "b"):
        visual = window.graph_controller.visual_for(item)
        assert visual.image is not None and not visual.pending and visual.error is None
    assert window.graph_controller.frames_for_page(window.current_page)["a"][0].x == 5.0
    window.select_page("p2")
    assert not renderer.asked, "同じ中身と大きさなら、別のページでも同じ絵"
    assert window.graph_controller.visual_for("c").image is not None


def test_pictures_and_pdf_are_in_the_file(drawn) -> None:
    _, renders = load_with_renders(drawn[2])
    assert [r.item for r in renders] == ["a", "b", "c"]
    assert all(r.pdf == b"%PDF" and r.graphica == "2.12.0" for r in renders)


def test_without_graphica_the_last_picture_survives_resizing_and_saving(drawn) -> None:
    window, renderer = _open(drawn[2], works=False)
    _resize(window, "a", 60.0)
    renderer.answer()
    visual = window.graph_controller.visual_for("a")
    assert visual.image is not None and "見つかりません" in visual.error
    assert window.save_file()
    again, second = _open(drawn[2], works=False)
    assert [q.width for q in second.asked] == [60.0]
    assert again.graph_controller.visual_for("a").image is not None, "描き直すまで、最後の絵を見せる"
    second.answer()
    visual = again.graph_controller.visual_for("a")
    assert visual.image is not None and visual.error


def test_a_picture_of_other_data_is_never_used(drawn) -> None:
    window, renderer = _open(drawn[2], works=False)
    doc = window.document
    changed = Document(pages=doc.pages, projects={"j": Project("j", "a.gra", b"two")})
    assert window.graph_controller.kept_for(changed) == ()


def test_unreadable_picture_is_drawn_again(drawn) -> None:
    doc, renders = load_with_renders(drawn[2])
    renderer = _Renderer()
    window = MainWindow(renderer=renderer)
    window._replace_document(doc, None, tuple(replace(r, image=b"broken") for r in renders))
    assert {q.item_id for q in renderer.asked} == {"a", "b"}
    renderer.answer()
    assert window.graph_controller.visual_for("a").error is None


def test_mixed_versions_are_told_once(drawn) -> None:
    window, renderer = _open(drawn[2], version="2.13.0")
    told: list[tuple[str, str]] = []
    window.graph_controller.versions_mixed.connect(lambda *v: told.append(v))
    for width in (60.0, 70.0):
        _resize(window, "a", width)
        renderer.answer()
    assert told == [("2.13.0", "2.12.0")]


def test_old_sizes_do_not_pile_up(drawn) -> None:
    window, renderer, _ = drawn
    for step in range(60):
        _resize(window, "a", 51.0 + step)
        renderer.answer()
    assert len(window.graph_controller._kept) <= 27
    assert len(window.graph_controller.kept_for(window.document)) == 3
