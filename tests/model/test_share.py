"""人に渡す写しに、研究データが残っていないこと。"""

from __future__ import annotations

import hashlib
import itertools
import json
import zipfile
from dataclasses import replace
from pathlib import Path

import pytest

from folica.model.document import Box, Document, Graph, Page, Project, validate_document
from folica.model.renders import KeptRender, render_key
from folica.model.share import PictureMissing, without_data
from folica.model.storage import StorageError, load_with_renders, save_document

SECRET = b"SECRET-measured-values-0123456789"
A = Project("pa", "秘密の試料_2026.gra", SECRET)
B = Project("pb", "b.gra", b"OTHER-" + SECRET)
UNUSED = Project("pc", "使っていない.gra", b"UNUSED-" + SECRET)
G1 = Graph(id="g1", name="秘密の試料_2026", x=1.0, y=2.0, w=80.0, h=60.0, project="pa", font_pt=8.0)
G2 = Graph(id="g2", name="自分で付けた名前", x=1.0, y=2.0, w=80.0, h=60.0, project="pb", font_pt=8.0)
G3 = replace(G1, id="g3", w=50.0)
BOX = Box(id="x", name="四角", kind="rect", x=1.0, y=1.0, w=5.0, h=5.0)


def _doc(*first, second=()) -> Document:
    pages = (Page("p1", "論文用", 180.0, 100.0, items=first), Page("p2", "スライド", 300.0, 170.0, "slide", items=second))
    return Document(pages, {p.id: p for p in (A, B, UNUSED)})


def _pictures(doc: Document, pdf: bytes | None = b"%PDF-lines") -> dict[str, KeptRender]:
    graphs = [i for p in doc.pages for i in p.items if isinstance(i, Graph)]
    return {
        g.id: KeptRender(g.id, render_key(doc.projects[g.project], g.w, g.h, g.font_pt, g.font), "2.12.0", (), None,
                         b"PNG" + g.id.encode(), pdf)
        for g in graphs
    }


def _contents(path: Path) -> bytes:
    with zipfile.ZipFile(path) as z:
        return b"\n".join(name.encode() + z.read(name) for name in z.namelist())


@pytest.mark.parametrize("keep_lines", [False, True])
def test_nothing_of_the_data_is_left_in_the_file(tmp_path: Path, keep_lines: bool) -> None:
    doc = _doc(G1, BOX, G2, second=(G3,))
    shared = without_data(doc, _pictures(doc), keep_lines=keep_lines)
    path = tmp_path / "a.folica"
    save_document(shared.document, path, shared.renders)
    readable = json.dumps(json.loads(zipfile.ZipFile(path).read("folica.json")), ensure_ascii=False)
    left = _contents(path) + path.read_bytes() + readable.encode()
    for project in (A, B, UNUSED):
        stem = Path(project.file_name).stem if len(project.file_name) > 6 else project.file_name
        fingerprint = hashlib.sha256(project.data).hexdigest()
        for trace in (project.data, *(t.encode() for t in (project.file_name, stem, fingerprint, f'"{project.id}"'))):
            assert trace not in left
    assert (b"%PDF-lines" in left) == keep_lines
    names = zipfile.ZipFile(path).namelist()
    assert not any(n.startswith("projects/") for n in names) and sum(n.endswith(".png") for n in names) == 3
    assert json.loads(zipfile.ZipFile(path).read("folica.json"))["format"] == 3


def test_copy_looks_the_same_and_graphs_stay_apart(tmp_path: Path) -> None:
    doc = _doc(G1, BOX, G2, second=(G3,))
    shared = without_data(doc, _pictures(doc), keep_lines=False)
    save_document(shared.document, tmp_path / "a.folica", shared.renders)
    loaded, renders = load_with_renders(tmp_path / "a.folica")
    first, box, second = loaded.pages[0].items
    assert (first.name, second.name) == ("グラフ 1", "自分で付けた名前") and box == BOX
    assert replace(first, name=G1.name, project=G1.project) == G1 and first.project == loaded.pages[1].items[0].project != second.project
    by_key = {r.key: r.image for r in renders}
    for graph in (first, second, loaded.pages[1].items[0]):
        key = render_key(loaded.projects[graph.project], graph.w, graph.h, graph.font_pt, graph.font)
        assert by_key[key] == b"PNG" + graph.id.encode(), "大きさも同じ2つのグラフの絵が、入れ替わらない"
    assert doc == _doc(G1, BOX, G2, second=(G3,)), "元の図は変わらない"
    again = without_data(loaded, {r.item: r for r in renders}, keep_lines=False)
    assert again.document.pages[0].items[0].name == "グラフ 1" and len(again.renders) == 3, "写しから、また写しを作れる"


def test_missing_pictures() -> None:
    doc = _doc(G1, second=(G3, replace(G2, hidden=True)))
    pictures = _pictures(doc, pdf=None)
    hidden_only = without_data(doc, {k: v for k, v in pictures.items() if k != "g2"}, keep_lines=True)
    assert hidden_only.without_picture == ("自分で付けた名前",) and len(hidden_only.only_pixels) == 2
    with pytest.raises(PictureMissing) as caught:
        without_data(doc, {"g1": pictures["g1"]}, keep_lines=False)
    assert (caught.value.page, caught.value.graph) == ("スライド", "秘密の試料_2026")


def test_marked_as_removed_but_still_holding_data_is_refused(tmp_path: Path) -> None:
    doc = Document((Page("p1", "1", 10.0, 10.0),), {"pa": replace(A, removed=True)})
    with pytest.raises(ValueError):
        validate_document(doc)
    with pytest.raises(StorageError):
        save_document(doc, tmp_path / "a.folica")
    assert not list(tmp_path.iterdir())


def test_ordinary_files_keep_their_old_number(tmp_path: Path) -> None:
    doc, ids = _doc(G1), itertools.count()
    save_document(doc, tmp_path / "a.folica")
    root = json.loads(zipfile.ZipFile(tmp_path / "a.folica").read("folica.json"))
    assert root["format"] == 1 and all("removed" not in p for p in root["projects"])
    assert without_data(doc, _pictures(doc), keep_lines=False, new_id=lambda: f"n{next(ids)}").document.projects.keys() == {"n0"}
