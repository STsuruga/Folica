"""1 ページを mm どおりの大きさの PDF として書き出す。"""

from __future__ import annotations

import io
import math
import os
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from pypdf import PageObject, PdfReader, PdfWriter, Transformation
from PySide6.QtCore import QBuffer, QIODevice, QMarginsF, QRectF, QSizeF
from PySide6.QtGui import QPageLayout, QPageSize, QPainter, QPdfWriter
from PySide6.QtWidgets import QStyleOptionGraphicsItem

from folica.model.document import MAX_PAGE_SIZE_MM, Arrow, Box, Curve, Graph, Id, Item, Page, Text
from folica.model.geometry import PT_TO_MM
from folica.ui.canvas.items import create_item_graphics
from folica.ui.canvas.text_layout import measure_text_size_mm

_MM_TO_PT = 72.0 / 25.4
_QT_PDF_DPI = 1200
_GRAPH_SIZE_TOLERANCE_MM = 0.1
_PAGE_SIZE_TOLERANCE_MM = 0.01
_LOCKED_FILE_MESSAGE = "ほかのソフトで開いているかもしれません。閉じてから、もう一度書き出してください。"


class ExportError(Exception):
    """str(exc) は、そのまま画面に出せる日本語。"""


def _validate_page(page: Page) -> None:
    if not (math.isfinite(page.width) and math.isfinite(page.height) and page.width > 0.0 and page.height > 0.0):
        raise ExportError("ページの大きさが正しくありません。幅と高さを見直してから、もう一度書き出してください。")
    if max(page.width, page.height) > MAX_PAGE_SIZE_MM:
        raise ExportError(f"ページが大きすぎます。{MAX_PAGE_SIZE_MM:g} mm までにしてから、もう一度書き出してください。")


def _load_graph_page(item: Graph, graph_pdfs: Mapping[Id, bytes]) -> PageObject:
    raw = graph_pdfs.get(item.id)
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
    # Qt の PDF は 1 pt 単位に丸まるため、ページより少し広く作って正確な mm 範囲で切り抜き、左上でそろえる。
    qt_w_pt = math.ceil(page.width * _MM_TO_PT) + 2
    qt_h_pt = math.ceil(page.height * _MM_TO_PT) + 2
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
        painter.setClipRect(QRectF(0.0, 0.0, page.width, page.height))
        option = QStyleOptionGraphicsItem()
        for item in items:
            text_size = measure_text_size_mm(item.text) if isinstance(item, Text) else None
            # つながった矢印の相手(隠したものを含む)を画面と同じに引くため、ページ全体を渡す。
            gfx = create_item_graphics(item, page, text_size=text_size)
            painter.save()
            gfx.paint(painter, option, None)
            painter.restore()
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


def _verify_written_pdf(path: Path, expected_w_mm: float, expected_h_mm: float) -> None:
    try:
        with path.open("rb") as fh:
            reader = PdfReader(fh)
            if len(reader.pages) != 1:
                raise ExportError("書き出した PDF のページ数が合いませんでした。もう一度書き出してください。")
            box = reader.pages[0].mediabox
            actual_w_mm = float(box.width) * PT_TO_MM
            actual_h_mm = float(box.height) * PT_TO_MM
    except ExportError:
        raise
    except Exception as exc:
        raise ExportError("書き出した PDF を確認できませんでした。もう一度書き出してください。") from exc

    if abs(actual_w_mm - expected_w_mm) > _PAGE_SIZE_TOLERANCE_MM or abs(actual_h_mm - expected_h_mm) > _PAGE_SIZE_TOLERANCE_MM:
        raise ExportError("書き出した PDF の大きさがページと合いませんでした。もう一度書き出してください。")


def _is_locked_error(exc: OSError) -> bool:
    return isinstance(exc, PermissionError) or getattr(exc, "winerror", None) in (5, 32, 33)


def _cleanup_temp(tmp_file: Any, tmp_path: Path | None) -> None:
    if tmp_file is not None:
        try:
            tmp_file.close()
        except OSError:
            pass
    if tmp_path is not None:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass


def write_page_pdf(page: Page, graph_pdfs: Mapping[Id, bytes], target: Path) -> None:
    """page を target に書く。graph_pdfs は、隠していないグラフの item.id ごとの PDF。足りない・大きさが違う・書けないなら ExportError。"""
    _validate_page(page)
    dest = Path(target)
    if not dest.parent.is_dir():
        raise ExportError("書き出し先のフォルダが見つかりません。場所を確認してから、もう一度書き出してください。")
    if dest.is_dir():
        raise ExportError("同じ名前のフォルダがあるため、書き出せませんでした。別の名前を選んでください。")

    visible = [item for item in page.items if not item.hidden]
    loaded_graphs: dict[Id, PageObject] = {}
    for item in visible:
        if isinstance(item, Graph):
            loaded_graphs[item.id] = _load_graph_page(item, graph_pdfs)
        elif not isinstance(item, (Box, Text, Arrow, Curve)):
            raise ExportError(f"「{item.name}」は PDF に書き出せない種類です。")

    page_w_pt = page.width * _MM_TO_PT
    page_h_pt = page.height * _MM_TO_PT
    writer = PdfWriter()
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

    writer.add_metadata({"/Creator": "Folica", "/Producer": "Folica"})
    writer.compress_identical_objects()

    tmp_file = None
    tmp_path: Path | None = None
    try:
        tmp_file = tempfile.NamedTemporaryFile(
            mode="wb", dir=dest.parent, prefix=".folica-pdf-", suffix=".tmp", delete=False
        )
        tmp_path = Path(tmp_file.name)
        writer.write(tmp_file)
        tmp_file.flush()
        os.fsync(tmp_file.fileno())
        tmp_file.close()
        tmp_file = None

        _verify_written_pdf(tmp_path, page.width, page.height)
        try:
            os.replace(tmp_path, dest)
        except OSError as exc:
            if _is_locked_error(exc):
                raise ExportError(_LOCKED_FILE_MESSAGE) from exc
            raise ExportError("PDF を書き出せませんでした。保存先の空き容量や場所を確認してから、もう一度書き出してください。") from exc
        tmp_path = None
    except ExportError:
        raise
    except OSError as exc:
        if _is_locked_error(exc):
            raise ExportError(_LOCKED_FILE_MESSAGE) from exc
        raise ExportError("PDF を書き出せませんでした。保存先の空き容量や場所を確認してから、もう一度書き出してください。") from exc
    except Exception as exc:
        raise ExportError("PDF を書き出せませんでした。もう一度書き出してください。") from exc
    finally:
        _cleanup_temp(tmp_file, tmp_path)
