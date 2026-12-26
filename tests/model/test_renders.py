"""グラフの最後の絵を .folica に入れて、取り出す。"""

from __future__ import annotations

import json
import zipfile
from dataclasses import replace
from pathlib import Path

import pytest

from folica.model import storage
from folica.model.document import Document, Graph, Page, Project
from folica.model.renders import KeptRender, render_key
from folica.model.storage import load_document, load_with_renders, save_document

PROJECT = Project(id="j", file_name="a.gra", data=b"data")


def _doc() -> Document:
    graph = Graph(id="g", name="g", x=1.0, y=1.0, w=50.0, h=40.0, project="j", font_pt=8.0)
    return Document(pages=(Page(id="p", name="1", width=100.0, height=80.0, items=(graph,)),), projects={"j": PROJECT})


def _render(**changes) -> KeptRender:
    key = render_key(PROJECT, 50.0, 40.0, 8.0, None)
    return replace(KeptRender("g", key, "2.12.0", ((1.0, 2.0, 30.0, 20.0),), None, b"PNG", b"PDF"), **changes)


def _rewrite(path: Path, change) -> None:
    with zipfile.ZipFile(path) as zf:
        entries = {i.filename: zf.read(i) for i in zf.infolist()}
    change(entries)
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)


def test_pictures_come_back_and_files_without_them_stay_format_1(tmp_path) -> None:
    path = tmp_path / "a.folica"
    renders = (_render(), _render(item="g2", pdf=None, notice="□", key=render_key(PROJECT, 9.0, 9.0, None, "Arial")))
    save_document(_doc(), path, renders)
    assert load_with_renders(path) == (_doc(), renders) and load_document(path) == _doc()
    with zipfile.ZipFile(path) as zf:
        assert json.loads(zf.read("folica.json"))["format"] == 2
    save_document(_doc(), path)
    with zipfile.ZipFile(path) as zf:
        assert json.loads(zf.read("folica.json"))["format"] == 1
    assert load_with_renders(path) == (_doc(), ())


@pytest.mark.parametrize("break_it", [
    lambda e: e.pop("renders/0.png"),
    lambda e: e.update({"folica.json": e["folica.json"].replace(b'"width": 50.0', b'"width": "x"')}),
    lambda e: e.update({"folica.json": e["folica.json"].replace(b'"graphica": "2.12.0", ', b"")}),
    lambda e: e.update({"folica.json": e["folica.json"].replace(b'"renders": [', b'"renders": 3, "old": [')}),
])
def test_a_broken_picture_never_stops_the_drawing_from_opening(tmp_path, break_it) -> None:
    path = tmp_path / "a.folica"
    save_document(_doc(), path, (_render(),))
    _rewrite(path, break_it)
    assert load_with_renders(path) == (_doc(), ())


def test_other_names_are_still_refused(tmp_path) -> None:
    path = tmp_path / "a.folica"
    save_document(_doc(), path, (_render(),))
    _rewrite(path, lambda e: e.update({"renders/x.exe": b""}))
    with pytest.raises(storage.StorageError):
        load_document(path)


def test_pictures_never_make_a_drawing_too_big_to_save(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(storage, "MAX_UNCOMPRESSED_BYTES", 4000)
    small, big = _render(), _render(item="g2", image=b"x" * 5000)
    save_document(_doc(), tmp_path / "a.folica", (small, big))
    assert load_with_renders(tmp_path / "a.folica") == (_doc(), (small,))
