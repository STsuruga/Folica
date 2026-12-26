"""部品を作る・置く・ファイルに入れる。"""

from __future__ import annotations

import io
import json
import zipfile
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image

from folica.model.document import Arrow, Box, Document, Graph, Page, Picture, Project, RichText, Run, Text, validate_document
from folica.model.geometry import item_bounds, selection_bounds
from folica.model.image_data import make_image_file
from folica.model.part_library import OWN_SET, SUFFIX, PartError, PartFolder, export_set, make_part, place_part, read_set
from folica.model.storage import load_document, save_document
from folica.parts import built_in_sets

RICH = RichText(((Run("(a)"),),), "Arial", 10.0, "#000000", "left")
A = Box("a", "左", "rect", 50.0, 40.0, 10.0, 8.0)
B = Box("b", "右", "ellipse", 80.0, 40.0, 10.0, 8.0)
LINK = Arrow("l", "つなぐ", 0.0, 0.0, 1.0, 1.0, from_id="a", to_id="b")


def _doc(*items, kind: str = "paper", **more) -> Document:
    return Document(pages=(Page("p", "ページ", 180.0, 100.0, kind, items),), **more)


def _picture() -> Picture:
    image = Image.new("RGB", (20, 10), "#123456")
    image.paste("#ABCDEF", (5, 0, 15, 10))
    out = io.BytesIO()
    image.save(out, "PNG")
    file, _notes = make_image_file("secretname.png", out.getvalue())
    return Picture("i", "secretname", 0.0, 0.0, 10.0, 10.0, file, crop=(5, 0, 15, 10))


def test_a_part_is_one_group_at_the_corner_and_keeps_its_connections() -> None:
    part = make_part(_doc(A, B, LINK), "p", ("a", "b", "l"), " 装置 ")
    assert part.name == "装置" and (part.width, part.height) == (41.0, 9.0)
    left, right, link = part.items
    assert (left.x, left.y, right.x) == (0.5, 0.5, 30.5)
    assert len({i.group for i in part.items}) == 1 and left.group
    assert (link.from_id, link.to_id) == (left.id, right.id)


def test_a_number_becomes_plain_text_in_a_part() -> None:
    number = Text("t", "番号", 5.0, 5.0, RICH, number=True)
    assert make_part(_doc(number), "p", ("t",), "字").items[0].number is False


def test_graphs_empty_choice_and_empty_name_are_refused() -> None:
    graph = Graph("g", "グラフ", 0.0, 0.0, 50.0, 40.0, "pr")
    doc = _doc(A, graph, projects={"pr": Project("pr", "x.gra", b"data")})
    for ids, name, why in ((("a", "g"), "名", "グラフは部品にできません"), ((), "名", "選んでください"), (("a",), "  ", "名前")):
        with pytest.raises(PartError, match=why):
            make_part(doc, "p", ids, name)


def test_placing_twice_gives_new_ids_and_stays_inside_the_page() -> None:
    part = make_part(_doc(A, B, LINK), "p", ("a", "b", "l"), "装置")
    doc, first = place_part(_doc(), "p", part, (90.0, 50.0))
    doc, second = place_part(doc, "p", part, (500.0, -50.0))
    validate_document(doc)
    items = {i.id: i for i in doc.pages[0].items}
    assert len(items) == 6 and not set(first) & set(second)
    assert items[first[0]].group != items[second[0]].group
    middle = selection_bounds([items[i] for i in first], items_by_id=items)
    assert (middle.cx, middle.cy) == pytest.approx((90.0, 50.0))
    edge = selection_bounds([items[i] for i in second], items_by_id=items)
    assert edge.right <= 180.0 and edge.top >= 0.0


def test_a_part_larger_than_the_page_is_shrunk_with_its_lines() -> None:
    big = make_part(_doc(replace(A, w=400.0, h=100.0, x=0.0, y=0.0, text=RICH)), "p", ("a",), "大きい")
    doc, (made,) = place_part(_doc(), "p", big, (90.0, 50.0))
    box = doc.pages[0].items[0]
    assert made == box.id and box.w < 180.0 and box.w / box.h == pytest.approx(4.0)
    assert box.text.size_pt == pytest.approx(10.0 * box.w / 400.0)


def test_own_parts_survive_reopening_and_can_be_renamed_and_removed(tmp_path: Path) -> None:
    folder = PartFolder(tmp_path / "parts")
    assert folder.load() == ([], [])
    one, two = (make_part(_doc(A, B), "p", ("a", "b"), n) for n in ("一", "二"))
    folder.add(one)
    PartFolder(tmp_path / "parts").add(two)  # 別の窓
    folder.rename(one.id, "いち")
    (own,), failed = folder.load()
    assert not failed and own.is_own and [p.name for p in own.parts] == ["いち", "二"]
    assert own.parts[1] == two
    folder.remove(one.id)
    folder.remove(two.id)
    assert folder.load() == ([], []) and not folder.own_path.exists()


def test_a_broken_own_file_is_never_overwritten(tmp_path: Path) -> None:
    folder = PartFolder(tmp_path)
    folder.own_path.write_bytes(b"broken")
    with pytest.raises(PartError):
        folder.add(make_part(_doc(A), "p", ("a",), "一"))
    assert folder.own_path.read_bytes() == b"broken"
    found, ((name, why),) = folder.load()
    assert not found and name == OWN_SET and why


def test_sharing_a_set_hides_file_names_and_cropped_pixels(tmp_path: Path) -> None:
    part = make_part(_doc(_picture()), "p", ("i",), "写真")
    target = tmp_path / f"渡す{SUFFIX}"
    export_set((part,), target)
    with zipfile.ZipFile(target) as zf:
        assert b"secretname" not in b"".join(zf.read(n) for n in zf.namelist())
        with Image.open(io.BytesIO(zf.read("images/0"))) as image:
            assert image.size == (10, 10) and image.convert("RGB").getpixel((0, 0)) == (0xAB, 0xCD, 0xEF)

    folder = PartFolder(tmp_path / "parts")
    assert [folder.bring_in(target).name for _ in range(2)] == ["渡す", "渡す (2)"]
    found, failed = folder.load()
    assert [s.name for s in found] == ["渡す", "渡す (2)"] and not failed and not any(s.is_own for s in found)
    folder.remove_set(found[0].path)
    assert [s.name for s in folder.load()[0]] == ["渡す (2)"] and target.exists()


def test_a_received_set_never_replaces_own_parts(tmp_path: Path) -> None:
    folder = PartFolder(tmp_path / "parts")
    folder.add(make_part(_doc(A), "p", ("a",), "自分の"))
    given = tmp_path / f"{OWN_SET}{SUFFIX}"
    export_set((make_part(_doc(B), "p", ("b",), "人の"),), given)
    assert folder.bring_in(given).name == f"{OWN_SET} (2)"
    assert [p.name for p in read_set(folder.own_path).parts] == ["自分の"]


def test_files_that_are_not_part_sets_are_refused(tmp_path: Path) -> None:
    graph = Graph("g", "グラフ", 0.0, 0.0, 50.0, 40.0, "pr")
    with_graph, empty, broken = (tmp_path / f"{n}{SUFFIX}" for n in ("graph", "empty", "broken"))
    save_document(_doc(graph, projects={"pr": Project("pr", "x.gra", b"data")}), with_graph)
    save_document(_doc(), empty)
    broken.write_bytes(b"PK")
    folder = PartFolder(tmp_path / "parts")
    for path in (with_graph, empty, broken):
        with pytest.raises(PartError):
            folder.bring_in(path)
    assert folder.load() == ([], [])


def test_built_in_parts_can_be_saved_and_every_name_and_id_is_unique(tmp_path: Path) -> None:
    sets = built_in_sets()
    pages = [p for _name, doc in sets for p in doc.pages]
    assert len(pages) == 60
    assert len({p.name for p in pages}) == len({p.id for p in pages}) == len(pages)
    save_document(Document(pages=tuple(pages)), tmp_path / "all.folica")
    assert load_document(tmp_path / "all.folica").pages == tuple(pages)
    with zipfile.ZipFile(tmp_path / "all.folica") as zf:
        assert json.loads(zf.read("folica.json"))["format"] == 1  # 今までの図と同じ形だけで描いてある
    for page in pages:
        by_id = {i.id: i for i in page.items}
        for item in page.items:
            area = item_bounds(item, items_by_id=by_id)
            assert area.left >= 0.49 and area.top >= 0.49 and area.right <= page.width - 0.49 and area.bottom <= page.height - 0.49
