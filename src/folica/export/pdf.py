"""1 ページを mm どおりの大きさの PDF として書き出す。"""

from __future__ import annotations

import io
import math
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from pypdf import PageObject, PdfReader, PdfWriter, Transformation
from PySide6.QtCore import QBuffer, QIODevice, QMarginsF, QRectF, QSizeF
from PySide6.QtGui import QImage, QPageLayout, QPageSize, QPainter, QPdfWriter
from PySide6.QtWidgets import QStyleOptionGraphicsItem

from folica.model.document import MAX_PAGE_SIZE_MM, Arrow, Box, Curve, Document, Graph, Id, Item, Page, Picture, Text
from folica.model.geometry import PT_TO_MM
from folica.model.image_data import ImageError
from folica.ui.canvas.items import create_item_graphics
from folica.ui.canvas.text_layout import measure_text_size_mm

from .files import ExportError, check_target, label_for_sheet, save_checked, with_sheet_label

_MM_TO_PT = 72.0 / 25.4
_QT_PDF_DPI = 1200
_GRAPH_SIZE_TOLERANCE_MM = 0.1
_PAGE_SIZE_TOLERANCE_MM = 0.01
_PNG_HEAD = b"\x89PNG\r\n"


def _validate_page(page: Page) -> None:
    if not (math.isfinite(page.width) and math.isfinite(page.height) and page.width > 0.0 and page.height > 0.0):
        raise ExportError("シートの大きさが正しくありません。幅と高さを見直してから、もう一度書き出してください。")
    if max(page.width, page.height) > MAX_PAGE_SIZE_MM:
        raise ExportError(f"シートが大きすぎます。{MAX_PAGE_SIZE_MM:g} mm までにしてから、もう一度書き出してください。")


def _picture_page(item: Graph, png: bytes) -> PageObject:
    """線の残っていないグラフ(データを抜いたもの)を、画素の絵のまま 1 ページにする。"""
    image = QImage.fromData(png, "PNG")
    if image.isNull():
        raise ExportError(f"「{item.name}」の絵を読み取れなかったので、書き出しませんでした。")

    def draw(painter: QPainter) -> None:
        painter.setRenderHints(QPainter.RenderHint.SmoothPixmapTransform | QPainter.RenderHint.LosslessImageRendering)
        painter.drawImage(QRectF(0.0, 0.0, item.w, item.h), image)

    page = _draw_pdf_page(item.w, item.h, draw)
    top = float(page.mediabox.top)
    for box in (page.mediabox, page.cropbox):
        box.lower_left = (0.0, top - item.h * _MM_TO_PT)
        box.upper_right = (item.w * _MM_TO_PT, top)
    return page


def _load_graph_page(item: Graph, graph_pdfs: Mapping[Id, bytes]) -> PageObject:
    raw = graph_pdfs.get(item.id)
    if isinstance(raw, bytes) and raw.startswith(_PNG_HEAD):
        return _picture_page(item, raw)
    if not isinstance(raw, (bytes, bytearray)) or len(raw) == 0:
        raise ExportError(f"「{item.name}」を描けなかったので、書き出しませんでした。グラフの PDF がありません。")
    try:
        reader = PdfReader(io.BytesIO(raw))
        if reader.is_encrypted or len(reader.pages) != 1:
            raise ExportError(f"「{item.name}」を描けなかったので、書き出しませんでした。グラフの PDF の形が合いません。")
        graph_page = reader.pages[0]
        if graph_page.rotation % 360 != 0:
            graph_page.transfer_rotation_to_content()
        box = graph_page.mediabox
        graph_page.cropbox = box  # pypdf は cropbox で切り抜く。大きさを調べる枠とそろえる
        pdf_w_mm = float(box.width) * PT_TO_MM
        pdf_h_mm = float(box.height) * PT_TO_MM
    except ExportError:
        raise
    except Exception as exc:
        raise ExportError(f"「{item.name}」を描けなかったので、書き出しませんでした。グラフの PDF を読み取れませんでした。") from exc

    if abs(pdf_w_mm - item.w) > _GRAPH_SIZE_TOLERANCE_MM or abs(pdf_h_mm - item.h) > _GRAPH_SIZE_TOLERANCE_MM:
        raise ExportError(f"「{item.name}」を描けなかったので、書き出しませんでした。グラフの大きさが合いませんでした。")
    return graph_page


def _render_items_layer_pdf(page: Page, items: Sequence[Item]) -> PageObject:
    """続いた図形と文字を、画面と同じ描き方で 1 枚の PDF ページにする。"""

    def draw(painter: QPainter) -> None:
        option = QStyleOptionGraphicsItem()
        for item in items:
            text_size = measure_text_size_mm(item.text) if isinstance(item, Text) else None
            # つながった矢印の相手(隠したものを含む)を画面と同じに引くため、ページ全体を渡す。
            gfx = create_item_graphics(item, page, text_size=text_size)
            painter.save()
            try:
                gfx.paint(painter, option, None)
            except ImageError as exc:
                raise ExportError(f"「{item.name}」: {exc}") from exc
            finally:
                painter.restore()

    return _draw_pdf_page(page.width, page.height, draw)


def _draw_pdf_page(width: float, height: float, draw: Callable[[QPainter], None]) -> PageObject:
    """draw が mm で描いたものを、1 ページの PDF にする。絵は左上にそろう。"""
    # Qt の PDF は 1 pt 単位に丸まるため、ページより少し広く作って正確な mm 範囲で切り抜き、左上でそろえる。
    qt_w_pt = math.ceil(width * _MM_TO_PT) + 2
    qt_h_pt = math.ceil(height * _MM_TO_PT) + 2
    buf = QBuffer()
    if not buf.open(QIODevice.OpenModeFlag.WriteOnly):
        raise ExportError("図形と文字を PDF に描けませんでした。もう一度書き出してください。")
    writer = QPdfWriter(buf)
    page_size = QPageSize(QSizeF(qt_w_pt, qt_h_pt), QPageSize.Unit.Point, "", QPageSize.SizeMatchPolicy.ExactMatch)
    layout = QPageLayout(page_size, QPageLayout.Orientation.Portrait, QMarginsF(0.0, 0.0, 0.0, 0.0))
    layout.setMode(QPageLayout.Mode.FullPageMode)
    writer.setPageLayout(layout)
    writer.setResolution(_QT_PDF_DPI)
    writer.setCreator("Folica")
    writer.setTitle("")

    painter = QPainter()
    if not painter.begin(writer):
        del writer
        buf.close()
        raise ExportError("図形と文字を PDF に描けませんでした。もう一度書き出してください。")
    try:
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        scale = _QT_PDF_DPI / 25.4
        painter.scale(scale, scale)
        painter.setClipRect(QRectF(0.0, 0.0, width, height))
        draw(painter)
    finally:
        painter.end()
        del writer
        buf.close()

    try:
        reader = PdfReader(io.BytesIO(bytes(buf.data())))
        if len(reader.pages) != 1:
            raise ExportError("図形と文字を PDF に描けませんでした。もう一度書き出してください。")
        return reader.pages[0]
    except ExportError:
        raise
    except Exception as exc:
        raise ExportError("図形と文字を PDF に描けませんでした。もう一度書き出してください。") from exc


def _merge_layer_at_top_left(out_page: PageObject, layer_page: PageObject, page_height_pt: float) -> None:
    box = layer_page.mediabox
    tx = -float(box.left)
    ty = page_height_pt - float(box.top)
    out_page.merge_transformed_page(layer_page, Transformation().translate(tx, ty))


def _merge_graph_page(out_page: PageObject, graph_page: PageObject, item: Graph, page_height_pt: float) -> None:
    box = graph_page.mediabox
    tx = item.x * _MM_TO_PT - float(box.left)
    ty = (page_height_pt - item.y * _MM_TO_PT) - float(box.top)
    out_page.merge_transformed_page(graph_page, Transformation().translate(tx, ty))


def _verify_written_pages_pdf(path: Path, expected_sizes_mm: Sequence[tuple[float, float]]) -> None:
    try:
        with path.open("rb") as fh:
            reader = PdfReader(fh)
            if len(reader.pages) != len(expected_sizes_mm):
                raise ExportError("書き出した PDF のページ数が合いませんでした。もう一度書き出してください。")
            actual_sizes = [
                (float(p.mediabox.width) * PT_TO_MM, float(p.mediabox.height) * PT_TO_MM)
                for p in reader.pages
            ]
    except ExportError:
        raise
    except Exception as exc:
        raise ExportError("書き出した PDF を確認できませんでした。もう一度書き出してください。") from exc

    for (actual_w, actual_h), (exp_w, exp_h) in zip(actual_sizes, expected_sizes_mm, strict=True):
        if abs(actual_w - exp_w) > _PAGE_SIZE_TOLERANCE_MM or abs(actual_h - exp_h) > _PAGE_SIZE_TOLERANCE_MM:
            raise ExportError("書き出した PDF の大きさがシートと合いませんでした。もう一度書き出してください。")


def _verify_written_pdf(path: Path, expected_w_mm: float, expected_h_mm: float) -> None:
    _verify_written_pages_pdf(path, ((expected_w_mm, expected_h_mm),))


def _append_page_pdf(writer: PdfWriter, page: Page, graph_pdfs: Mapping[Id, bytes]) -> None:
    _validate_page(page)
    visible = [item for item in page.items if not item.hidden]
    loaded_graphs: dict[Id, PageObject] = {}
    for item in visible:
        if isinstance(item, Graph):
            loaded_graphs[item.id] = _load_graph_page(item, graph_pdfs)
        elif not isinstance(item, (Box, Text, Arrow, Curve, Picture)):
            raise ExportError(f"「{item.name}」は PDF に書き出せない種類です。")

    page_w_pt = page.width * _MM_TO_PT
    page_h_pt = page.height * _MM_TO_PT
    out_page = writer.add_blank_page(width=page_w_pt, height=page_h_pt)

    batch: list[Item] = []
    for item in visible:
        if isinstance(item, Graph):
            if batch:
                _merge_layer_at_top_left(out_page, _render_items_layer_pdf(page, batch), page_h_pt)
                batch.clear()
            _merge_graph_page(out_page, loaded_graphs[item.id], item, page_h_pt)
        else:
            batch.append(item)
    if batch:
        _merge_layer_at_top_left(out_page, _render_items_layer_pdf(page, batch), page_h_pt)


def write_page_pdf(page: Page, graph_pdfs: Mapping[Id, bytes], target: Path) -> None:
    """page を target に書く。graph_pdfs は、隠していないグラフの item.id ごとの PDF。足りない・大きさが違う・書けないなら ExportError。"""
    dest = Path(target)
    check_target(dest)
    data = build_page_pdf(page, graph_pdfs)
    save_checked(dest, data, lambda path: _verify_written_pdf(path, page.width, page.height), "PDF")


def write_pages_pdf(
    pages: Sequence[Page],
    graph_pdfs: Mapping[Id, bytes],
    target: Path,
    *,
    doc: Document | None = None,
) -> None:
    """複数のシートを、シートの順で 1 つの PDF に書く。どれか 1 枚でも作れなければ書かない。"""
    if not pages:
        raise ExportError("書き出すシートがありません。")
    dest = Path(target)
    check_target(dest)
    data = build_pages_pdf(pages, graph_pdfs, doc=doc)
    expected = tuple((p.width, p.height) for p in pages)
    save_checked(dest, data, lambda path: _verify_written_pages_pdf(path, expected), "PDF")


def build_page_pdf(page: Page, graph_pdfs: Mapping[Id, bytes]) -> bytes:
    """write_page_pdf の中身。画素で書き出すときの元にもなる。"""
    writer = PdfWriter()
    _append_page_pdf(writer, page, graph_pdfs)
    writer.add_metadata({"/Creator": "Folica", "/Producer": "Folica"})
    writer.compress_identical_objects()

    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def build_pages_pdf(
    pages: Sequence[Page],
    graph_pdfs: Mapping[Id, bytes],
    *,
    doc: Document | None = None,
) -> bytes:
    if not pages:
        raise ExportError("書き出すシートがありません。")
    writer = PdfWriter()
    for page in pages:
        label = label_for_sheet(doc, page) if doc is not None or len(pages) > 1 else ""
        try:
            _append_page_pdf(writer, page, graph_pdfs)
        except ExportError as exc:
            raise with_sheet_label(exc, label) from exc
    writer.add_metadata({"/Creator": "Folica", "/Producer": "Folica"})
    writer.compress_identical_objects()

    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()
