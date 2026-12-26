"""シートスタイルと余白: 名前、保存、吸い付き、そろえ、並べ方。"""

from __future__ import annotations

import json
import zipfile
from dataclasses import replace

import pytest

from folica.model.align import collect_snap_targets, compute_move_snap
from folica.model.arrange import apply_arrange, plan_arrange
from folica.model.document import NO_MARGINS, Box, Document, Graph, Margins, Page, Project, validate_document
from folica.model.edit import get_page, update_page
from folica.model.geometry import item_bounds, page_area
from folica.model.sheet_style import (
    BUILT_IN,
    WORD_MARGINS,
    SheetStyle,
    find_style,
    style_label,
    style_problem,
    styles_from_text,
    styles_to_text,
)
from folica.model.sheets import add_sheet
from folica.model.storage import StorageError, load_document, save_document
from folica.model.templates import TEMPLATES, apply_template, cell_rects

A4 = Page("p", "A4", 210.0, 297.0, margins=WORD_MARGINS)
BOX = Box("b", "四角", kind="rect", x=50.0, y=60.0, w=20.0, h=10.0)


def test_every_built_in_style_can_be_used() -> None:
    assert len({s.name for s in BUILT_IN}) == len(BUILT_IN) == 10
    for style in BUILT_IN:
        assert style_problem(style) is None
        validate_document(Document((Page("p", style.name, style.width, style.height, style.kind, margins=style.margins),)))


def test_labels_come_from_the_size() -> None:
    assert style_label(A4) == "A4 縦"
    assert style_label(replace(A4, width=297.0, height=210.0)) == "A4 横"
    assert style_label(Page("p", "x", 338.7, 190.5, "slide")) == "スライド 16:9"
    assert style_label(Page("p", "x", 180.0, 101.0)) == "ユーザー設定"
    mine = SheetStyle("ポスター", 300.0, 400.0)
    assert style_label(Page("p", "x", 300.0, 400.0), (mine,)) == "ポスター"
    same_size = SheetStyle("提出用", 210.0, 297.0, margins=Margins(20, 20, 20, 20))
    assert find_style(replace(A4, margins=same_size.margins), (same_size,)) is same_size
    assert find_style(A4, (same_size,)).name == "A4"


def test_own_styles_survive_and_broken_ones_are_dropped() -> None:
    mine = (SheetStyle("ポスター", 300.0, 400.5, margins=Margins(1, 2, 3, 4)), SheetStyle("板書", 100.0, 50.0, "slide"))
    assert styles_from_text(styles_to_text(mine)) == mine
    good = json.loads(styles_to_text(mine[:1]))[0]
    bad = [{}, None, 3, good | {"width": -1}, good | {"margins": [300, 200, 0, 0]}, good | {"kind": "x"}, good | {"name": ""},
           good | {"margins": [1]}, good | {"height": "nan"}]
    assert styles_from_text(json.dumps([*bad, good])) == mine[:1]
    assert styles_from_text("{") == styles_from_text(None) == styles_from_text("3") == ()


def test_margins_are_saved_with_the_number_that_needs_them(tmp_path) -> None:
    path = tmp_path / "a.folica"
    doc, _id = add_sheet(Document((A4,)), "p")
    save_document(doc, path)
    assert load_document(path) == doc
    with zipfile.ZipFile(path) as zf:
        root = json.loads(zf.read("folica.json"))
    assert root["format"] == 9 and root["pages"][0]["margins"] == [35.0, 30.0, 30.0, 30.0]
    save_document(Document((replace(A4, margins=NO_MARGINS),)), path)
    with zipfile.ZipFile(path) as zf:
        root = json.loads(zf.read("folica.json"))
    assert root["format"] == 1 and "margins" not in root["pages"][0]


@pytest.mark.parametrize("bad", [[1, 2, 3], "a", [200, 100, 0, 0], [-1, 0, 0, 0], [0, 0, 0, None]])
def test_a_file_with_broken_margins_is_not_opened(tmp_path, bad) -> None:
    path = tmp_path / "a.folica"
    save_document(Document((A4,)), path)
    with zipfile.ZipFile(path) as zf:
        root = json.loads(zf.read("folica.json"))
    root["pages"][0]["margins"] = bad
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("folica.json", json.dumps(root))
    with pytest.raises(StorageError):
        load_document(path)


def test_changing_the_style_changes_the_whole_tab_and_moves_nothing() -> None:
    doc, second = add_sheet(Document((replace(A4, items=(BOX,)),)), "p")
    made = update_page(doc, "p", width=100.0, height=80.0, margins=Margins(5, 5, 5, 5))
    validate_document(made)
    assert {(p.width, p.height, p.margins) for p in made.pages} == {(100.0, 80.0, Margins(5, 5, 5, 5))}
    assert get_page(made, "p").items == (BOX,)  # はみ出しても、動かさず消さない
    assert update_page(made, second, width=100.0, margins=Margins(5, 5, 5, 5)) is made
    with pytest.raises(ValueError, match="余白が大きすぎます"):
        update_page(doc, "p", width=50.0)


def test_things_snap_to_the_margins() -> None:
    page = replace(A4, items=(BOX,))
    targets = collect_snap_targets(page)
    assert {30.0, 105.0, 180.0, 0.0, 210.0} <= set(targets.xs) and {35.0, 267.0, 0.0, 297.0} <= set(targets.ys)
    snapped = compute_move_snap(page, ("b",), -19.4, -24.5, 1.0)
    assert (snapped.dx, snapped.dy) == pytest.approx((-20.0, -25.0))


def test_aligning_to_the_sheet_uses_the_margins() -> None:
    doc = Document((replace(A4, items=(BOX,)),))
    for op, side, want in (("l", "left", 30.0), ("r", "right", 180.0), ("t", "top", 35.0), ("b", "bottom", 267.0), ("c", "cx", 105.0)):
        plan = plan_arrange(doc.pages[0], ("b",), op, to_page=True, use_frames=False, graph_frames={})
        moved = item_bounds(apply_arrange(doc, "p", plan).pages[0].items[0])
        assert getattr(moved, side) == pytest.approx(want), op
    bare = replace(A4, items=(BOX,), margins=NO_MARGINS)
    plan = plan_arrange(bare, ("b",), "l", to_page=True, use_frames=False, graph_frames={})
    assert plan.moves["b"][0] == pytest.approx(-50.0)


@pytest.mark.parametrize("kind", ["paper", "slide"])
def test_templates_stay_inside_the_margins(kind) -> None:
    page = replace(A4, kind=kind)
    area = page_area(page)
    for template in TEMPLATES:
        cells = cell_rects(template, page)
        assert min(c.left for c in cells) == pytest.approx(area.left)
        assert max(c.right for c in cells) == pytest.approx(area.right)
        assert max(c.bottom for c in cells) == pytest.approx(area.bottom)
        assert min(c.top for c in cells) >= area.top + (4.5 if kind == "paper" else 0)
    graph = Graph("g", "図", x=0.0, y=0.0, w=300.0, h=60.0, project="j")
    doc = Document((replace(page, items=(graph,)),), {"j": Project("j", "a.gra", b"x")})
    placed = item_bounds(apply_template(doc, "p", TEMPLATES[0]).document.pages[0].items[0])
    assert placed.left >= area.left - 1e-6 and placed.right <= area.right + 1e-6
