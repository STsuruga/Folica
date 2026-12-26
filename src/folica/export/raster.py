"""1 ページを PNG か TIFF にする。PDF と見た目がずれないよう、書き出しと同じ PDF から描く。"""

from __future__ import annotations

import io
import warnings
from collections.abc import Mapping, Sequence
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QSize
from PySide6.QtGui import QImage, QPainter
from PySide6.QtPdf import QPdfDocument

from folica.model.document import Document, Id, Page

from .files import ExportError, PreparedFile, check_target, label_for_sheet, save_all_checked, with_sheet_label
from .pdf import build_page_pdf

MAX_PIXELS = 150_000_000  # 180×240 mm を 1200 dpi で約 9600 万。これより大きいと、メモリが足りなくなりうる
KINDS = {".png": "PNG", ".tif": "TIFF", ".tiff": "TIFF"}


def pixel_size(page: Page, dpi: int) -> tuple[int, int]:
    return max(1, round(page.width / 25.4 * dpi)), max(1, round(page.height / 25.4 * dpi))


def prepare_page_image(
    page: Page,
    graph_pdfs: Mapping[Id, bytes],
    target: Path,
    dpi: int,
    *,
    sheet: str = "",
) -> PreparedFile:
    dest = Path(target)
    kind = KINDS.get(dest.suffix.lower())
    if kind is None:
        raise ExportError("ファイルの名前の終わりを .png か .tif にしてください。")
    check_target(dest)
    size = pixel_size(page, dpi)
    if size[0] * size[1] > MAX_PIXELS:
        raise ExportError(f"{dpi} dpi では絵が大きすぎます。解像度を下げてから、もう一度書き出してください。")
    try:
        image = _draw(build_page_pdf(page, graph_pdfs), size)
    except ExportError as exc:
        raise with_sheet_label(exc, sheet) from exc
    out = io.BytesIO()
    options = {"compression": "tiff_lzw"} if kind == "TIFF" else {}
    image.save(out, kind, dpi=(dpi, dpi), **options)
    return PreparedFile(dest, out.getvalue(), lambda path, k=kind, s=size: _verify(path, k, s), kind)


def write_page_image(page: Page, graph_pdfs: Mapping[Id, bytes], target: Path, dpi: int) -> None:
    """拡張子で PNG か TIFF を選ぶ。背景は白。できなければ ExportError。"""
    save_all_checked((prepare_page_image(page, graph_pdfs, target, dpi),))


def write_pages_image(
    pages: Sequence[Page],
    graph_pdfs: Mapping[Id, bytes],
    targets: Sequence[Path],
    dpi: int,
    *,
    doc: Document | None = None,
) -> None:
    """全部のシートの画像を先に作ってから置く。どれか 1 枚でも作れなければ 1 つも書かない。"""
    if not pages or len(pages) != len(targets):
        raise ExportError("書き出すシートと保存先の数が合いません。")
    prepared = [
        prepare_page_image(
            page,
            graph_pdfs,
            target,
            dpi,
            sheet=label_for_sheet(doc, page) if doc is not None or len(pages) > 1 else "",
        )
        for page, target in zip(pages, targets, strict=True)
    ]
    save_all_checked(prepared)


def _draw(pdf: bytes, size: tuple[int, int]) -> Image.Image:
    source, document = QBuffer(), QPdfDocument()
    source.setData(QByteArray(pdf))
    source.open(QIODevice.OpenModeFlag.ReadOnly)
    try:
        document.load(source)
        if document.status() != QPdfDocument.Status.Ready or document.pageCount() != 1:
            raise ExportError("シートを描けませんでした。もう一度書き出してください。")
        drawn = document.render(0, QSize(*size))
        page = QImage(*size, QImage.Format.Format_RGB888)
        if drawn.isNull() or page.isNull():
            raise ExportError("メモリが足りず、描けませんでした。解像度を下げてから、もう一度書き出してください。")
        page.fill(0xFFFFFFFF)
        painter = QPainter(page)
        painter.drawImage(0, 0, drawn)
        painter.end()
    finally:
        document.close()
        source.close()
    return Image.frombytes("RGB", size, bytes(page.constBits()), "raw", "RGB", page.bytesPerLine())


def _verify(path: Path, kind: str, size: tuple[int, int]) -> None:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)  # 大きさは、上で確かめた
            with Image.open(path) as image:
                same = (image.format, image.size) == (kind, size)
                image.load()
    except Exception as exc:
        raise ExportError(f"書き出した {kind} を確認できませんでした。もう一度書き出してください。") from exc
    if not same:
        raise ExportError(f"書き出した {kind} の大きさがシートと合いませんでした。もう一度書き出してください。")
