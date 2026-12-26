"""配布用にまとめた Folica が、部品の欠けなく動くかを確かめる(`Folica.exe --self-check 出力先 [図のファイル]`)。

画面には出さない使い方。作る人と自動テストのためのもの。結果は、出力先の result.json に書く。
"""

from __future__ import annotations

import json
import sys
import time
import traceback
from collections.abc import Callable
from pathlib import Path

from PySide6.QtWidgets import QApplication

FLAG = "--self-check"
GRAPH_WAIT_S = 60


def run(app: QApplication, args: list[str]) -> int:
    out = Path(args[0])
    out.mkdir(parents=True, exist_ok=True)
    checks: list[tuple[str, Callable[[], object]]] = [
        ("画面の部品", _icons), ("保存と読み込み", lambda: _save(out)), ("書き出し", lambda: _export(out)),
        ("画像", lambda: _pictures(out)), ("部品集", _parts), ("Windows の部品", _windows),
    ]
    if len(args) > 1:
        checks.append(("図を開いて描く", lambda: _draw(app, Path(args[1]), out)))
    result: dict[str, object] = {"frozen": bool(getattr(sys, "frozen", False)), "python": sys.version.split()[0]}
    failed = False
    for name, check in checks:
        try:
            result[name] = {"ok": True, "detail": check()}
        except Exception:
            failed = True
            result[name] = {"ok": False, "detail": traceback.format_exc()}
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return 1 if failed else 0


def _page():
    from folica.model.document import Box, Page, RichText, Run, Stroke, Text

    words = RichText(((Run("試料 A "), Run("λ", italic=True), Run("max", script="sub")),), "Arial", 10.0, "#333333")
    box = Box(id="b", name="箱", kind="rect", x=5.0, y=5.0, w=40.0, h=15.0, stroke=Stroke("#0F4C5C", 1.0, "solid"), fill="#E6EEF0")
    return Page("p", "確認", 80.0, 40.0, items=(box, Text(id="t", name="文字", x=8.0, y=25.0, text=words)))


def _icons() -> int:
    from folica.ui.icons import available_icons, render_icon_pixmap

    names = available_icons()
    if len(names) < 30 or any(render_icon_pixmap(n).isNull() for n in names):
        raise RuntimeError(f"絵が足りません: {len(names)}")
    return len(names)


def _save(out: Path) -> str:
    from folica.model.document import Document
    from folica.model.storage import load_document, save_document

    doc = Document((_page(),), {})
    save_document(doc, out / "check.folica")
    if load_document(out / "check.folica") != doc:
        raise RuntimeError("読み直した図が違います")
    return "同じ"


def _pictures(out: Path) -> str:
    """PNG・JPEG・TIFF を読み、色の規格を合わせ、PDF に書けるか。"""
    import io

    from PIL import Image, ImageCms

    from folica.export.pdf import write_page_pdf
    from folica.model.document import Page, Picture
    from folica.model.image_data import FORMATS, make_image_file

    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    items = []
    for index, kind in enumerate(FORMATS):
        data = io.BytesIO()
        Image.new("RGB", (30, 20), "#1F77B4").save(data, kind, icc_profile=profile)
        file, _notes = make_image_file(f"{kind}.img", data.getvalue())
        items.append(Picture(f"i{index}", kind, 25.0 * index, 5.0, 24.0, 16.0, file))
    write_page_pdf(Page("p", "画像", 80.0, 40.0, items=tuple(items)), {}, out / "pictures.pdf")
    return "・".join(FORMATS)


def _parts() -> int:
    from folica.parts import built_in_sets
    from folica.ui.parts_panel import draw_part

    found = [part for _name, doc in built_in_sets() for part in doc.pages]
    if any(draw_part(part, 32).isNull() for part in found):
        raise RuntimeError("部品の見本を描けません")
    return len(found)


def _export(out: Path) -> dict[str, int]:
    from folica.export.pdf import write_page_pdf
    from folica.ui.export_controller import write_page_file
    from folica.ui.export_dialog import ExportChoice

    page = _page()
    write_page_pdf(page, {}, out / "check.pdf")
    for name, choice in (
        ("check.png", ExportChoice("raster", 300)), ("check.tif", ExportChoice("raster", 300)), ("check.svg", ExportChoice("svg")),
        ("check_shapes.svg", ExportChoice("svg", text_as_shapes=True)), ("check.pptx", ExportChoice("pptx")),
    ):
        write_page_file(page, {}, out / name, choice)
    return {p.name: p.stat().st_size for p in sorted(out.glob("check*.*"))}


def _windows() -> str:
    import pythoncom  # noqa: F401
    import pywintypes  # noqa: F401
    import win32clipboard  # noqa: F401
    from win32com.client import dynamic  # noqa: F401

    return "読み込めた"


def _draw(app: QApplication, file: Path, out: Path) -> dict[str, object]:
    """本物の Graphica で描く。自動保存の場所には触らない。"""
    from folica.render.graphica import GraphicaRenderer
    from folica.render.locate import find_graphica
    from folica.ui.main_window import MainWindow

    renderer, told = GraphicaRenderer(find_graphica), []
    renderer.unavailable.connect(told.append)
    window = MainWindow(renderer=renderer)
    try:
        window.resize(1400, 900)
        window.show()
        if not window.open_file(file, prompt_if_dirty=False):
            raise RuntimeError("開けません")
        page, graphs = window.current_page, window.graph_controller
        ids = [i.id for i in page.items if hasattr(i, "project")]
        started, end = time.monotonic(), time.monotonic() + GRAPH_WAIT_S
        while time.monotonic() < end and not told and any((v := graphs.visual_for(i)) is None or v.pending for i in ids):
            app.processEvents()
            time.sleep(0.01)
        app.processEvents()
        window.grab().save(str(out / "window.png"))
        errors = [v.error for i in ids if (v := graphs.visual_for(i)) is not None and v.error]
        missing = [i for i in ids if (v := graphs.visual_for(i)) is None or v.image is None or v.pending]
        if told or errors or missing or not ids:
            raise RuntimeError(f"描けません: {told} {errors} 残り {len(missing)}/{len(ids)}")
        return {"graphs": len(ids), "seconds": round(time.monotonic() - started, 1)}
    finally:
        renderer.close()
        window.confirm_discard_or_save = lambda: True
        window.close()
