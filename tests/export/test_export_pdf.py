"""export/pdf.py の重ね順・位置・文字・書体・メタデータ・検証・安全な書き出しを検証する。"""

from __future__ import annotations

import getpass
import io
import os
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter
from PySide6.QtCore import QBuffer, QIODevice, QMarginsF, QPointF, QRectF, QSize, QSizeF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPageLayout, QPageSize, QPainter, QPdfWriter
from PySide6.QtPdf import QPdfDocument

from folica.export import pdf as export_pdf
from folica.export.pdf import ExportError, write_page_pdf
from folica.model.document import Arrow, Box, Curve, Graph, Page, RichText, Run, Stroke, Text
from folica.model.geometry import PT_TO_MM

_MM_TO_PT = 72.0 / 25.4
_PX_PER_MM = 10.0


def _make_graph_pdf(width_mm: float, height_mm: float, fill_color: str, *, label: str = "") -> bytes:
    """QPdfWriter で指定サイズ(mm)のグラフ用 PDF を作る。"""
    buf = QBuffer()
    assert buf.open(QIODevice.OpenModeFlag.WriteOnly)
    writer = QPdfWriter(buf)
    page_size = QPageSize(QSizeF(width_mm, height_mm), QPageSize.Unit.Millimeter, "", QPageSize.SizeMatchPolicy.ExactMatch)
    layout = QPageLayout(page_size, QPageLayout.Orientation.Portrait, QMarginsF(0.0, 0.0, 0.0, 0.0))
    layout.setMode(QPageLayout.Mode.FullPageMode)
    writer.setPageLayout(layout)
    writer.setResolution(1200)
    painter = QPainter()
    assert painter.begin(writer)
    try:
        scale = 1200.0 / 25.4
        painter.scale(scale, scale)
        painter.fillRect(QRectF(0.0, 0.0, width_mm, height_mm), QColor(fill_color))
        if label:
            font = QFont("Arial")
            font.setPixelSize(100)
            font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
            painter.setFont(font)
            painter.setPen(QColor("#111111"))
            text_scale = (9.0 * PT_TO_MM) / 100.0
            painter.translate(2.0, 8.0)
            painter.scale(text_scale, text_scale)
            painter.drawText(QPointF(0.0, 0.0), label)
    finally:
        painter.end()
        del writer
        buf.close()
    return bytes(buf.data())


def _read_pdf(path: Path) -> PdfReader:
    return PdfReader(io.BytesIO(path.read_bytes()))


def _make_blank_pdf_bytes(width_mm: float, height_mm: float, *, pages: int = 1) -> bytes:
    """厳密な mm 寸法の空 PDF バイト列を作る(境界値テスト用)。"""
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=width_mm * _MM_TO_PT, height=height_mm * _MM_TO_PT)
    stream = io.BytesIO()
    writer.write(stream)
    return stream.getvalue()


def _render_pdf(path: Path, page_w_mm: float, page_h_mm: float, *, px_per_mm: float = _PX_PER_MM) -> QImage:
    """QPdfDocument で PDF の 1 ページ目を白背景の QImage に描く。"""
    doc = QPdfDocument()
    try:
        assert doc.load(str(path)) == QPdfDocument.Error.None_
        assert doc.pageCount() == 1
        width_px = round(page_w_mm * px_per_mm)
        height_px = round(page_h_mm * px_per_mm)
        rendered = doc.render(0, QSize(width_px, height_px))
        image = QImage(width_px, height_px, QImage.Format.Format_RGB888)
        image.fill(Qt.GlobalColor.white)
        painter = QPainter(image)
        painter.drawImage(0, 0, rendered)
        painter.end()
        return image
    finally:
        doc.close()


def _color_at_mm(image: QImage, x_mm: float, y_mm: float, *, px_per_mm: float = _PX_PER_MM) -> tuple[int, int, int]:
    px = max(0, min(image.width() - 1, round(x_mm * px_per_mm)))
    py = max(0, min(image.height() - 1, round(y_mm * px_per_mm)))
    color = image.pixelColor(px, py)
    return (color.red(), color.green(), color.blue())


def _color_close(actual: tuple[int, int, int], expected_hex: str, *, tol: int = 18) -> bool:
    exp = QColor(expected_hex)
    return (
        abs(actual[0] - exp.red()) <= tol
        and abs(actual[1] - exp.green()) <= tol
        and abs(actual[2] - exp.blue()) <= tol
    )


def _rich(text: str, *, size_pt: float = 10.0, color: str = "#111111", font: str = "Arial") -> RichText:
    return RichText(paragraphs=((Run(text),),), font=font, size_pt=size_pt, color=color)


def test_z_order_shapes_below_between_and_above_graphs(qapp, tmp_path: Path) -> None:
    # 重ね順: 赤い四角(奥) → 青いグラフ1 → 緑の四角(間) → 橙のグラフ2 → 紫の四角(手前)
    box_below = Box(id="b1", name="下四角", kind="rect", x=5.0, y=5.0, w=30.0, h=30.0, fill="#D93025", stroke=None)
    graph1 = Graph(id="g1", name="グラフ1", x=15.0, y=10.0, w=25.4, h=25.4, project="p1")
    box_mid = Box(id="b2", name="間四角", kind="rect", x=28.0, y=15.0, w=25.0, h=20.0, fill="#1E8E3E", stroke=None)
    graph2 = Graph(id="g2", name="グラフ2", x=42.0, y=10.0, w=25.4, h=25.4, project="p2")
    box_top = Box(id="b3", name="上四角", kind="rect", x=55.0, y=15.0, w=20.0, h=15.0, fill="#7B1FA2", stroke=None)
    page = Page(id="pg1", name="重ね順", width=90.0, height=50.0, items=(box_below, graph1, box_mid, graph2, box_top))
    graph_pdfs = {
        "g1": _make_graph_pdf(25.4, 25.4, "#1A73E8"),
        "g2": _make_graph_pdf(25.4, 25.4, "#F57C00"),
    }
    target = tmp_path / "zorder.pdf"
    write_page_pdf(page, graph_pdfs, target)

    img = _render_pdf(target, page.width, page.height)
    assert _color_close(_color_at_mm(img, 10.0, 20.0), "#D93025")  # グラフ1の外に出ている下四角
    assert _color_close(_color_at_mm(img, 20.0, 20.0), "#1A73E8")  # グラフ1が下四角を覆う
    assert _color_close(_color_at_mm(img, 34.0, 24.0), "#1E8E3E")  # 間四角がグラフ1を覆う
    assert _color_close(_color_at_mm(img, 48.0, 24.0), "#F57C00")  # グラフ2が間四角を覆う
    assert _color_close(_color_at_mm(img, 60.0, 22.0), "#7B1FA2")  # 上四角がグラフ2を覆う


def test_positions_accurate_within_0_2mm_on_fractional_page(qapp, tmp_path: Path) -> None:
    # 1 pt 単位に割り切れないページ寸法で、Qt レイヤーの左上合わせとグラフ配置を 0.2 mm 以内で確認する
    graph = Graph(id="g1", name="グラフA", x=12.0, y=10.0, w=25.4, h=25.4, project="p1")
    box = Box(id="b1", name="四角", kind="rect", x=50.0, y=18.0, w=24.0, h=16.0, fill="#00897B", stroke=None)
    curve = Curve(
        id="c1",
        name="閉曲線",
        points=((12.0, 45.0), (36.0, 45.0), (36.0, 61.0), (12.0, 61.0)),
        closed=True,
        fill="#E91E63",
        stroke=Stroke(color="#E91E63", width_pt=0.5),
    )
    page = Page(id="pg1", name="位置", width=100.0, height=75.5, items=(graph, box, curve))
    target = tmp_path / "positions.pdf"
    write_page_pdf(page, {"g1": _make_graph_pdf(25.4, 25.4, "#1565C0")}, target)

    img = _render_pdf(target, page.width, page.height)
    # グラフの 4 辺を ±0.2 mm で確認
    assert _color_close(_color_at_mm(img, 12.2, 22.0), "#1565C0")
    assert _color_close(_color_at_mm(img, 11.8, 22.0), "#FFFFFF")
    assert _color_close(_color_at_mm(img, 37.2, 22.0), "#1565C0")
    assert _color_close(_color_at_mm(img, 37.6, 22.0), "#FFFFFF")
    assert _color_close(_color_at_mm(img, 24.0, 10.2), "#1565C0")
    assert _color_close(_color_at_mm(img, 24.0, 9.8), "#FFFFFF")
    assert _color_close(_color_at_mm(img, 24.0, 35.2), "#1565C0")
    assert _color_close(_color_at_mm(img, 24.0, 35.6), "#FFFFFF")

    # 四角の 4 辺を ±0.2 mm で確認
    assert _color_close(_color_at_mm(img, 50.2, 26.0), "#00897B")
    assert _color_close(_color_at_mm(img, 49.8, 26.0), "#FFFFFF")
    assert _color_close(_color_at_mm(img, 73.8, 26.0), "#00897B")
    assert _color_close(_color_at_mm(img, 74.2, 26.0), "#FFFFFF")
    assert _color_close(_color_at_mm(img, 62.0, 18.2), "#00897B")
    assert _color_close(_color_at_mm(img, 62.0, 17.8), "#FFFFFF")
    assert _color_close(_color_at_mm(img, 62.0, 33.8), "#00897B")
    assert _color_close(_color_at_mm(img, 62.0, 34.2), "#FFFFFF")

    # 閉曲線の中央が塗られている
    assert _color_close(_color_at_mm(img, 24.0, 53.0), "#E91E63")


def test_connected_arrow_to_hidden_box_matches_screen(qapp, tmp_path: Path) -> None:
    box1 = Box(id="b1", name="箱1", kind="rect", x=10.0, y=20.0, w=20.0, h=10.0, fill="#1976D2", stroke=None)
    box2_hidden = Box(id="b2", name="隠した箱2", kind="rect", x=50.0, y=20.0, w=20.0, h=10.0, fill="#D32F2F", stroke=None, hidden=True)
    # 接続先を引けないと (1, 1)-(2, 2) に描かれてしまい、(30, 25)-(50, 25) に線が出ない
    arrow = Arrow(
        id="a1",
        name="つながる矢印",
        x1=1.0,
        y1=1.0,
        x2=2.0,
        y2=2.0,
        from_id="b1",
        to_id="b2",
        stroke=Stroke(color="#000000", width_pt=3.0),
        head_start=False,
        head_end=True,
    )
    page = Page(id="pg1", name="接続", width=80.0, height=50.0, items=(box1, box2_hidden, arrow))
    target = tmp_path / "connected_arrow.pdf"
    write_page_pdf(page, {}, target)

    img = _render_pdf(target, page.width, page.height)
    assert _color_close(_color_at_mm(img, 20.0, 25.0), "#1976D2")  # 箱1は出る
    assert _color_close(_color_at_mm(img, 60.0, 25.0), "#FFFFFF")  # 隠した箱2は出ない
    assert _color_close(_color_at_mm(img, 40.0, 25.0), "#000000")  # 矢印は箱1〜隠した箱2の縁の間に出る
    assert _color_close(_color_at_mm(img, 1.5, 1.5), "#FFFFFF")  # 元の仮座標には描かれない


def test_consecutive_non_graph_items_batched_into_single_qt_layer(qapp, tmp_path: Path, monkeypatch) -> None:
    calls: list[list[str]] = []
    orig_render = export_pdf._render_items_layer_pdf

    def spy_render(page: Page, items):
        calls.append([it.id for it in items])
        return orig_render(page, items)

    monkeypatch.setattr(export_pdf, "_render_items_layer_pdf", spy_render)
    page = Page(
        id="pg1",
        name="まとめ描き",
        width=100.0,
        height=60.0,
        items=(
            Box(id="b1", name="箱1", kind="rect", x=5.0, y=5.0, w=20.0, h=15.0, fill="#D32F2F", stroke=None),
            Box(id="b2", name="箱2", kind="rect", x=10.0, y=10.0, w=20.0, h=15.0, fill="#2E7D32", stroke=None),
            Graph(id="g1", name="グラフ1", x=40.0, y=5.0, w=25.4, h=25.4, project="p1"),
            Text(id="t1", name="文字1", x=5.0, y=40.0, text=_rich("L1")),
            Text(id="t2", name="文字2", x=30.0, y=40.0, text=_rich("L2")),
        ),
    )
    target = tmp_path / "batched.pdf"
    write_page_pdf(page, {"g1": _make_graph_pdf(25.4, 25.4, "#1976D2")}, target)

    assert calls == [["b1", "b2"], ["t1", "t2"]]
    img = _render_pdf(target, page.width, page.height)
    assert _color_close(_color_at_mm(img, 15.0, 15.0), "#2E7D32")  # 同じ束の中でも後ろの箱2が手前


def test_hidden_items_excluded_and_hidden_graph_needs_no_pdf(qapp, tmp_path: Path) -> None:
    hidden_graph = Graph(id="gh", name="隠しグラフ", x=10.0, y=10.0, w=25.4, h=25.4, project="p1", hidden=True)
    hidden_box = Box(id="bh", name="隠し四角", kind="rect", x=45.0, y=10.0, w=20.0, h=20.0, fill="#C62828", stroke=None, hidden=True)
    hidden_text = Text(id="th", name="隠し文字", x=45.0, y=35.0, text=_rich("HIDDEN_SECRET"), hidden=True)
    visible_box = Box(id="bv", name="見える四角", kind="rect", x=10.0, y=45.0, w=20.0, h=15.0, fill="#2E7D32", stroke=None)
    page = Page(id="pg1", name="非表示", width=80.0, height=70.0, items=(hidden_graph, hidden_box, hidden_text, visible_box))
    target = tmp_path / "hidden.pdf"

    # 隠しグラフの PDF を渡さなくても書き出せる
    write_page_pdf(page, {}, target)

    reader = _read_pdf(target)
    assert "HIDDEN_SECRET" not in (reader.pages[0].extract_text() or "")
    img = _render_pdf(target, page.width, page.height)
    assert _color_close(_color_at_mm(img, 20.0, 20.0), "#FFFFFF")
    assert _color_close(_color_at_mm(img, 55.0, 20.0), "#FFFFFF")
    assert _color_close(_color_at_mm(img, 20.0, 52.0), "#2E7D32")


def test_slide_page_contains_no_title_guide_or_ui_decorations(qapp, tmp_path: Path) -> None:
    page = Page(id="pg1", name="スライド", width=254.0, height=142.875, kind="slide", items=())
    target = tmp_path / "slide.pdf"
    write_page_pdf(page, {}, target)

    reader = _read_pdf(target)
    assert len(reader.pages) == 1
    assert (reader.pages[0].extract_text() or "").strip() == ""
    img = _render_pdf(target, page.width, page.height, px_per_mm=4.0)
    # 題名の目安(x=14..240, y=10..40)の枠や文字が一切描かれていないこと
    for x_mm in (14.0, 30.0, 127.0, 240.0):
        for y_mm in (10.0, 25.0, 40.0):
            assert _color_close(_color_at_mm(img, x_mm, y_mm, px_per_mm=4.0), "#FFFFFF")


@pytest.mark.parametrize(
    ("width_mm", "height_mm"),
    [(180.0, 100.0), (89.0, 120.5), (210.0, 297.0), (338.7, 190.5)],
)
def test_page_size_within_0_01mm(qapp, tmp_path: Path, width_mm: float, height_mm: float) -> None:
    box = Box(id="b1", name="四角", kind="rect", x=5.0, y=5.0, w=20.0, h=10.0, fill="#111111", stroke=None)
    page = Page(id="pg1", name="寸法", width=width_mm, height=height_mm, items=(box,))
    target = tmp_path / f"size_{width_mm}x{height_mm}.pdf"
    write_page_pdf(page, {}, target)

    reader = _read_pdf(target)
    assert len(reader.pages) == 1
    mediabox = reader.pages[0].mediabox
    assert abs(float(mediabox.width) * PT_TO_MM - width_mm) <= 0.01
    assert abs(float(mediabox.height) * PT_TO_MM - height_mm) <= 0.01


def test_text_remains_extractable_and_fonts_are_embedded(qapp, tmp_path: Path) -> None:
    rich = RichText(
        paragraphs=((Run("Absorbance "), Run("cm"), Run("-1", script="super")),),
        font="Arial",
        size_pt=10.0,
        color="#111111",
    )
    text_item = Text(id="t1", name="説明", x=10.0, y=10.0, text=rich)
    box_item = Box(
        id="b1",
        name="ラベル箱",
        kind="rect",
        x=10.0,
        y=25.0,
        w=40.0,
        h=12.0,
        fill="#FFFFFF",
        stroke=Stroke(color="#111111", width_pt=0.8),
        text=_rich("SampleBox"),
    )
    graph_item = Graph(id="g1", name="グラフ", x=60.0, y=10.0, w=50.8, h=25.4, project="p1")
    page = Page(id="pg1", name="文字", width=120.0, height=50.0, items=(text_item, box_item, graph_item))
    target = tmp_path / "text_fonts.pdf"
    write_page_pdf(page, {"g1": _make_graph_pdf(50.8, 25.4, "#FFFFFF", label="GraphAxis")}, target)

    reader = _read_pdf(target)
    pdf_page = reader.pages[0]
    extracted = pdf_page.extract_text() or ""
    assert "Absorbance" in extracted
    assert "cm" in extracted
    assert "-1" in extracted
    assert "SampleBox" in extracted
    assert "GraphAxis" in extracted

    fonts = pdf_page["/Resources"]["/Font"]
    assert len(fonts) > 0
    for key in fonts:
        font_obj = fonts[key].get_object()
        inner = font_obj["/DescendantFonts"][0].get_object() if "/DescendantFonts" in font_obj else font_obj
        raw_descriptor = inner.get("/FontDescriptor")
        assert raw_descriptor is not None
        descriptor = raw_descriptor.get_object()
        assert any(k.startswith("/FontFile") for k in descriptor)


def test_pdf_metadata_has_folica_and_excludes_private_info(qapp, tmp_path: Path) -> None:
    folder = tmp_path / "private_lab_folder"
    folder.mkdir()
    target = folder / "secret_figure_name.pdf"
    page = Page(
        id="pg1",
        name="SecretPageTitle",
        width=80.0,
        height=60.0,
        items=(Text(id="t1", name="文字", x=5.0, y=5.0, text=_rich("Fig1")),),
    )
    write_page_pdf(page, {}, target)

    reader = _read_pdf(target)
    meta = reader.metadata
    assert meta is not None
    assert meta.get("/Creator") == "Folica"
    assert meta.get("/Producer") == "Folica"
    assert meta.get("/Author") is None
    assert meta.get("/Title") is None

    user = getpass.getuser().lower()
    for value in meta.values():
        lowered = str(value).lower()
        assert "private_lab_folder" not in lowered
        assert "secret_figure_name" not in lowered
        assert "secretpagetitle" not in lowered
        if len(user) >= 3:
            assert user not in lowered


def test_overflowing_items_clipped_to_page_bounds(qapp, tmp_path: Path) -> None:
    box_left = Box(id="b1", name="左はみ出し", kind="rect", x=-10.0, y=10.0, w=25.0, h=20.0, fill="#D32F2F", stroke=None)
    graph_right = Graph(id="g1", name="右はみ出し", x=50.0, y=10.0, w=25.4, h=25.4, project="p1")
    page = Page(id="pg1", name="はみ出し", width=60.0, height=50.0, items=(box_left, graph_right))
    target = tmp_path / "clipped.pdf"
    write_page_pdf(page, {"g1": _make_graph_pdf(25.4, 25.4, "#1976D2")}, target)

    reader = _read_pdf(target)
    box = reader.pages[0].mediabox
    assert abs(float(box.width) * PT_TO_MM - 60.0) <= 0.01
    assert abs(float(box.height) * PT_TO_MM - 50.0) <= 0.01

    img = _render_pdf(target, page.width, page.height)
    assert _color_close(_color_at_mm(img, 0.5, 20.0), "#D32F2F")
    assert _color_close(_color_at_mm(img, 14.5, 20.0), "#D32F2F")
    assert _color_close(_color_at_mm(img, 15.5, 20.0), "#FFFFFF")
    assert _color_close(_color_at_mm(img, 55.0, 20.0), "#1976D2")


def test_missing_or_corrupt_graph_pdf_writes_no_file(qapp, tmp_path: Path) -> None:
    g1 = Graph(id="g1", name="吸光度グラフ", x=5.0, y=5.0, w=25.4, h=25.4, project="p1")
    g2 = Graph(id="g2", name="発光グラフ", x=40.0, y=5.0, w=25.4, h=25.4, project="p2")
    page = Page(id="pg1", name="不足", width=80.0, height=50.0, items=(g1, g2))
    valid_pdf = _make_graph_pdf(25.4, 25.4, "#1976D2")

    # 1つ欠けていればファイルを作らない
    target1 = tmp_path / "missing.pdf"
    with pytest.raises(ExportError, match="発光グラフ"):
        write_page_pdf(page, {"g1": valid_pdf}, target1)
    assert not target1.exists()
    assert list(tmp_path.iterdir()) == []

    # 壊れたバイト列でもファイルを作らない
    target2 = tmp_path / "corrupt.pdf"
    with pytest.raises(ExportError, match="発光グラフ"):
        write_page_pdf(page, {"g1": valid_pdf, "g2": b"not a pdf"}, target2)
    assert not target2.exists()
    assert list(tmp_path.iterdir()) == []

    # 2ページあるグラフ PDF も断る
    target3 = tmp_path / "two_pages.pdf"
    with pytest.raises(ExportError, match="発光グラフ"):
        write_page_pdf(page, {"g1": valid_pdf, "g2": _make_blank_pdf_bytes(25.4, 25.4, pages=2)}, target3)
    assert not target3.exists()
    assert list(tmp_path.iterdir()) == []


def test_graph_pdf_size_tolerance_0_1mm(qapp, tmp_path: Path) -> None:
    graph = Graph(id="g1", name="寸法グラフ", x=5.0, y=5.0, w=50.8, h=25.4, project="p1")
    page = Page(id="pg1", name="寸法確認", width=80.0, height=50.0, items=(graph,))

    # 幅が 0.12 mm 違う -> 拒否、ファイルを作らない
    bad_w = tmp_path / "bad_w.pdf"
    with pytest.raises(ExportError, match="寸法グラフ"):
        write_page_pdf(page, {"g1": _make_blank_pdf_bytes(50.92, 25.4)}, bad_w)
    assert not bad_w.exists()

    # 高さが 0.12 mm 違う -> 拒否、ファイルを作らない
    bad_h = tmp_path / "bad_h.pdf"
    with pytest.raises(ExportError, match="寸法グラフ"):
        write_page_pdf(page, {"g1": _make_blank_pdf_bytes(50.8, 25.28)}, bad_h)
    assert not bad_h.exists()

    # 0.08 mm 以内なら受け入れる
    ok_path = tmp_path / "ok.pdf"
    write_page_pdf(page, {"g1": _make_blank_pdf_bytes(50.88, 25.32)}, ok_path)
    assert ok_path.is_file()


def test_atomic_write_preserves_existing_file_and_cleans_temp(qapp, tmp_path: Path, monkeypatch) -> None:
    page = Page(
        id="pg1",
        name="安全",
        width=80.0,
        height=60.0,
        items=(Box(id="b1", name="四角", kind="rect", x=5.0, y=5.0, w=20.0, h=10.0, fill="#111111", stroke=None),),
    )
    target = tmp_path / "existing.pdf"
    original = b"%PDF-ORIGINAL-KEEP-INTACT"
    target.write_bytes(original)

    # 1. 検証で失敗しても既存ファイルは残り、一時ファイルは消える
    def fail_verify(_path: Path, _w: float, _h: float) -> None:
        raise ExportError("検証失敗")

    monkeypatch.setattr(export_pdf, "_verify_written_pdf", fail_verify)
    with pytest.raises(ExportError, match="検証失敗"):
        write_page_pdf(page, {}, target)
    assert target.read_bytes() == original
    assert list(tmp_path.iterdir()) == [target]

    # 2. os.replace が一般の OSError で失敗しても既存ファイルは残り、一時ファイルは消える
    monkeypatch.undo()

    def fail_replace(_src, _dst) -> None:
        raise OSError("disk failure")

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(ExportError, match="書き出せませんでした"):
        write_page_pdf(page, {}, target)
    assert target.read_bytes() == original
    assert list(tmp_path.iterdir()) == [target]


def test_locked_target_shows_friendly_message_and_preserves_file(qapp, tmp_path: Path, monkeypatch) -> None:
    page = Page(id="pg1", name="ロック", width=80.0, height=60.0)
    target = tmp_path / "opened.pdf"
    original = b"%PDF-LOCKED-BY-OTHER-APP"
    target.write_bytes(original)

    def locked_replace(_src, _dst) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(os, "replace", locked_replace)
    with pytest.raises(ExportError, match="ほかのソフトで開いているかもしれません。閉じてから、もう一度書き出してください"):
        write_page_pdf(page, {}, target)
    assert target.read_bytes() == original
    assert list(tmp_path.iterdir()) == [target]


def test_verify_written_pdf_rejects_wrong_page_count_or_size(tmp_path: Path) -> None:
    two_pages = tmp_path / "two.pdf"
    two_pages.write_bytes(_make_blank_pdf_bytes(80.0, 60.0, pages=2))
    with pytest.raises(ExportError, match="ページ数"):
        export_pdf._verify_written_pdf(two_pages, 80.0, 60.0)

    wrong_size = tmp_path / "wrong_size.pdf"
    wrong_size.write_bytes(_make_blank_pdf_bytes(80.5, 60.0, pages=1))
    with pytest.raises(ExportError, match="大きさ"):
        export_pdf._verify_written_pdf(wrong_size, 80.0, 60.0)


def test_japanese_path_and_missing_parent_dir(qapp, tmp_path: Path) -> None:
    page = Page(
        id="pg1",
        name="論文用",
        width=80.0,
        height=60.0,
        items=(Text(id="t1", name="文字", x=5.0, y=5.0, text=_rich("FigA")),),
    )
    jp_dir = tmp_path / "日本語フォルダ"
    jp_dir.mkdir()
    target = jp_dir / "吸光度_論文用.pdf"
    write_page_pdf(page, {}, target)
    assert target.is_file()
    assert "FigA" in (_read_pdf(target).pages[0].extract_text() or "")

    with pytest.raises(ExportError, match="フォルダが見つかりません"):
        write_page_pdf(page, {}, tmp_path / "missing_dir" / "out.pdf")


def test_drawing_outside_the_graph_frame_never_covers_other_items(qapp, tmp_path: Path) -> None:
    raw = PdfReader(io.BytesIO(_make_graph_pdf(60.0, 40.0, "#1A73E8")))
    page = raw.pages[0]
    small = PdfWriter()
    small.add_page(page)
    out = small.pages[0]
    for box in (out.mediabox, out.cropbox):  # 60x40 の塗りのうち、左上の 25.4x25.4 だけがグラフ
        box.lower_left = (0.0, float(page.mediabox.top) - 72.0)
        box.upper_right = (72.0, float(page.mediabox.top))
    stream = io.BytesIO()
    small.write(stream)
    graph = Graph(id="g", name="g", x=10.0, y=5.0, w=25.4, h=25.4, project="p")
    target = tmp_path / "a.pdf"
    write_page_pdf(Page(id="p", name="1", width=90.0, height=50.0, items=(graph,)), {"g": stream.getvalue()}, target)
    image = _render_pdf(target, 90.0, 50.0)
    assert _color_close(_color_at_mm(image, 20.0, 15.0), "#1A73E8")
    for x, y in ((37.0, 15.0), (20.0, 32.0), (50.0, 40.0)):
        assert _color_at_mm(image, x, y) == (255, 255, 255)
