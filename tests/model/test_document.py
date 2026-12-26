"""document.py の不変データモデルと validate_document の検証。"""

from __future__ import annotations

import dataclasses

import pytest

from folica.model.document import (
    Arrow,
    Box,
    Curve,
    Document,
    Graph,
    Page,
    Project,
    RichText,
    Run,
    Stroke,
    Text,
    default_document,
    is_safe_project_id,
    is_valid_color,
    validate_document,
)


def _sample_rich_text() -> RichText:
    return RichText(
        paragraphs=((Run("cm"), Run("−1", script="super")),),
        font="Arial",
        size_pt=8.0,
        color="#111111",
        align="left",
    )


def _valid_document() -> Document:
    proj = Project(id="j1", file_name="sample.gra", data=b"gra-bytes")
    box_a = Box(
        id="b1",
        name="箱 A",
        kind="rect",
        x=0.0,
        y=0.0,
        w=20.0,
        h=10.0,
        radius=1.5,
        fill="#E6EEF0",
        stroke=Stroke("#0F4C5C", 1.0, "solid"),
        text=_sample_rich_text(),
    )
    graph = Graph(id="g1", name="グラフ A", x=2.0, y=7.0, w=86.0, h=68.0, project="j1", font_pt=8.0, font="Arial")
    text = Text(id="t1", name="文字", x=3.0, y=2.5, text=_sample_rich_text(), number=False)
    arrow = Arrow(id="a1", name="矢印", x1=20.0, y1=5.0, x2=50.0, y2=5.0, from_id="b1", to_id=None)
    curve = Curve(id="c1", name="曲線", points=((0.0, 0.0), (10.0, 10.0), (20.0, 0.0)))
    page = Page(id="p1", name="論文用", width=180.0, height=100.0, kind="paper", items=(graph, text, box_a, arrow, curve))
    return Document(pages=(page,), projects={"j1": proj})


def test_default_document_is_valid() -> None:
    doc = default_document()
    validate_document(doc)
    assert len(doc.pages) == 1
    page = doc.pages[0]
    assert page.kind == "paper"
    assert page.width == 180.0
    assert page.height == 100.0
    assert page.items == ()
    assert dict(doc.projects) == {}


def test_dataclasses_are_frozen_and_projects_immutable() -> None:
    doc = _valid_document()
    with pytest.raises(dataclasses.FrozenInstanceError):
        doc.pages = ()  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        doc.pages[0].name = "変更"  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        doc.pages[0].items[0].name = "変更"  # type: ignore[misc]
    with pytest.raises(TypeError):
        doc.projects["j2"] = Project(id="j2", file_name="x.gra", data=b"")  # type: ignore[index]

    source_dict = {"j1": doc.projects["j1"]}
    doc_copy = Document(pages=doc.pages, projects=source_dict)
    source_dict["j2"] = Project(id="j2", file_name="y.gra", data=b"")
    assert "j2" not in doc_copy.projects


def test_validate_document_accepts_valid_document() -> None:
    validate_document(_valid_document())


def test_is_valid_color_and_safe_project_id() -> None:
    assert is_valid_color("#000000")
    assert is_valid_color("#a1B2c3")
    assert not is_valid_color("#FFF")
    assert not is_valid_color("000000")
    assert not is_valid_color("#GGGGGG")
    assert not is_valid_color(None)

    assert is_safe_project_id("j1")
    assert is_safe_project_id("proj_01")
    for bad in ("", ".", "..", "a/b", "a\\b", "a:b", "a..b", "a\nb", 123):
        assert not is_safe_project_id(bad)


def test_validate_rejects_empty_pages() -> None:
    with pytest.raises(ValueError, match="シート"):
        validate_document(Document(pages=()))


def test_validate_rejects_duplicate_ids() -> None:
    doc = _valid_document()
    page = doc.pages[0]
    dup_page = Page(id=page.id, name="重複シート", width=180.0, height=100.0)
    with pytest.raises(ValueError, match="シート ID"):
        validate_document(Document(pages=(page, dup_page), projects=doc.projects))

    dup_item = Text(id="t1", name="重複文字", x=0.0, y=0.0, text=_sample_rich_text())
    page_with_dup = dataclasses.replace(page, items=page.items + (dup_item,))
    with pytest.raises(ValueError, match="要素 ID"):
        validate_document(Document(pages=(page_with_dup,), projects=doc.projects))

    second_page = Page(id="p2", name="2枚目", width=180.0, height=100.0, items=(dup_item,))
    with pytest.raises(ValueError, match="要素 ID"):
        validate_document(Document(pages=(page, second_page), projects=doc.projects))


@pytest.mark.parametrize("bad_value", [float("nan"), float("inf"), float("-inf"), True, False, "10"])
def test_validate_rejects_non_finite_or_bool_numbers(bad_value) -> None:
    page = Page(id="p1", name="論文用", width=bad_value, height=100.0)
    with pytest.raises(ValueError):
        validate_document(Document(pages=(page,)))

    box = Box(id="b1", name="箱", kind="rect", x=bad_value, y=0.0, w=10.0, h=10.0)
    with pytest.raises(ValueError):
        validate_document(Document(pages=(Page(id="p1", name="論文用", width=180.0, height=100.0, items=(box,)),)))


@pytest.mark.parametrize(("w", "h"), [(0.0, 10.0), (-5.0, 10.0), (10.0, 0.0), (10.0, -1.0)])
def test_validate_rejects_non_positive_sizes(w: float, h: float) -> None:
    box = Box(id="b1", name="箱", kind="rect", x=0.0, y=0.0, w=w, h=h)
    page = Page(id="p1", name="論文用", width=180.0, height=100.0, items=(box,))
    with pytest.raises(ValueError, match="0 より大きい"):
        validate_document(Document(pages=(page,)))

    bad_page = Page(id="p1", name="論文用", width=w, height=h)
    with pytest.raises(ValueError, match="0 より大きい"):
        validate_document(Document(pages=(bad_page,)))


def test_validate_rejects_negative_radius() -> None:
    box = Box(id="b1", name="箱", kind="rect", x=0.0, y=0.0, w=10.0, h=10.0, radius=-0.1)
    page = Page(id="p1", name="論文用", width=180.0, height=100.0, items=(box,))
    with pytest.raises(ValueError, match="0 以上"):
        validate_document(Document(pages=(page,)))


@pytest.mark.parametrize("bad_color", ["#FFF", "red", "#12345G", "123456", ""])
def test_validate_rejects_invalid_colors(bad_color: str) -> None:
    box = Box(id="b1", name="箱", kind="rect", x=0.0, y=0.0, w=10.0, h=10.0, fill=bad_color)
    page = Page(id="p1", name="論文用", width=180.0, height=100.0, items=(box,))
    with pytest.raises(ValueError, match="#RRGGBB"):
        validate_document(Document(pages=(page,)))

    stroke_box = Box(id="b2", name="箱2", kind="rect", x=0.0, y=0.0, w=10.0, h=10.0, stroke=Stroke(bad_color, 1.0))
    page2 = Page(id="p1", name="論文用", width=180.0, height=100.0, items=(stroke_box,))
    with pytest.raises(ValueError, match="#RRGGBB"):
        validate_document(Document(pages=(page2,)))


@pytest.mark.parametrize("pts", [(), ((0.0, 0.0),)])
def test_validate_rejects_curve_with_fewer_than_two_points(pts) -> None:
    curve = Curve(id="c1", name="曲線", points=pts)
    page = Page(id="p1", name="論文用", width=180.0, height=100.0, items=(curve,))
    with pytest.raises(ValueError, match="2 点以上"):
        validate_document(Document(pages=(page,)))


def test_validate_rejects_missing_project_and_invalid_arrow_refs() -> None:
    graph = Graph(id="g1", name="グラフ", x=0.0, y=0.0, w=50.0, h=40.0, project="missing")
    page = Page(id="p1", name="論文用", width=180.0, height=100.0, items=(graph,))
    with pytest.raises(ValueError, match="グラフデータ"):
        validate_document(Document(pages=(page,)))

    missing_arrow = Arrow(id="a1", name="矢印", x1=0.0, y1=0.0, x2=10.0, y2=0.0, from_id="nope")
    with pytest.raises(ValueError, match="見つかりません"):
        validate_document(Document(pages=(Page(id="p1", name="論文用", width=180.0, height=100.0, items=(missing_arrow,)),)))

    self_arrow = Arrow(id="a1", name="矢印", x1=0.0, y1=0.0, x2=10.0, y2=0.0, to_id="a1")
    with pytest.raises(ValueError, match="自分自身"):
        validate_document(Document(pages=(Page(id="p1", name="論文用", width=180.0, height=100.0, items=(self_arrow,)),)))


@pytest.mark.parametrize("bad_id", ["../x", "a/b", "a\\b", "c:d", "", "."])
def test_validate_rejects_unsafe_project_id(bad_id: str) -> None:
    proj = Project(id=bad_id, file_name="x.gra", data=b"data")
    page = Page(id="p1", name="論文用", width=180.0, height=100.0)
    with pytest.raises(ValueError, match="グラフデータ ID"):
        validate_document(Document(pages=(page,), projects={bad_id: proj}))


def test_validate_rejects_mismatched_project_key() -> None:
    proj = Project(id="j1", file_name="x.gra", data=b"data")
    page = Page(id="p1", name="論文用", width=180.0, height=100.0)
    with pytest.raises(ValueError, match="一致していません"):
        validate_document(Document(pages=(page,), projects={"j2": proj}))
