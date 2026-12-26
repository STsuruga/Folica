"""紹介の一枚絵 docs/site/images/poster.png を作り直す。中の2つの図は、Folica で書き出した本物。

    python scripts/make_poster.py [出力先のフォルダ]
"""

from __future__ import annotations

import tempfile
from dataclasses import replace
from pathlib import Path

import make_site_images as site
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtSvg import QSvgRenderer

from folica.model.document import Arrow, Document, Graph, Page, Stroke, Text
from folica.model.part_library import place_part
from folica.parts import built_in_sets
from folica.ui.main_window import MainWindow

WIDTH, HEIGHT, SCALE = 1200, 675, 2
GROUND, DEEP, WHITE, SOFT = QColor("#0F4C5C"), QColor("#0B3945"), QColor("#FFFFFF"), QColor("#BFD6DC")
AMBER, BLUE = QColor("#F2B134"), QColor("#3B82F6")
STEPS = (
    ("Mixing", "ビーカー", 22.0), ("Coating", "スピンコート", 63.0), ("Annealing", "管状炉", 110.0), ("Measurement", "測定用のセル", 158.0))
ARROWS = ((34.0, 50.0), (75.0, 83.0), (137.0, 149.0))


def _page(page: Page, scale: float, size: float, top: float) -> tuple[Page, Document]:
    figure = site._figure(page.id, page, scale, size)
    kept = [i for i in figure.items if isinstance(i, (Graph, Text))]
    items = [replace(i, y=i.y + top) for i in kept]
    for number, (label, _part, x) in enumerate(STEPS):
        text = site._words(label, size)
        wide = len(label) * size * 0.19
        items.append(Text(f"{page.id}t{number}", label, x * scale - wide / 2, 96.5 * scale + top, text))
    items += [
        Arrow(f"{page.id}a{k}", "矢印", a * scale, 83.0 * scale + top, b * scale, 83.0 * scale + top, stroke=Stroke("#333333", 1.0 * scale))
        for k, (a, b) in enumerate(ARROWS)]
    made = replace(page, items=tuple(items))
    doc = Document((made,))
    parts = {p.name: p for _name, group in built_in_sets() for p in group.pages}
    for _label, name, x in STEPS:
        doc, _ids = place_part(doc, page.id, parts[name], (x * scale, 83.0 * scale + top), scale=scale)
    return doc.pages[0], doc


def figures() -> Document:
    paper, _ = _page(Page("paper", "論文用", 180.0, 106.0), 1.0, 7.0, 0.0)
    slide, _ = _page(Page("slide", "スライド用", 338.7, 190.5, kind="slide"), 1.78, 18.0, 1.0)
    projects = {p.id: p for p in (site._spectra(), site._curves(), site._map())}
    return Document((paper, slide), projects=projects)


def _font(size: float, weight: QFont.Weight = QFont.Weight.Normal, family: str = "Yu Gothic UI") -> QFont:
    font = QFont(family)
    font.setPixelSize(round(size))
    font.setWeight(weight)
    return font


def _sheet(p: QPainter, picture: QImage, area: QRectF, label: str) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(2, 16, 21, 9))
    for k in range(1, 17):
        p.drawRoundedRect(area.adjusted(-k, 6 - k, k, 6 + k), k, k)
    p.setFont(_font(16, QFont.Weight.DemiBold))
    wide = p.fontMetrics().horizontalAdvance(label) + 28
    tab = QPainterPath()
    tab.addRoundedRect(QRectF(area.left(), area.top() - 32, wide, 44), 8, 8)
    p.fillPath(tab, QColor("#DCE8EB"))
    p.setPen(DEEP)
    p.drawText(QRectF(area.left(), area.top() - 32, wide, 32), Qt.AlignmentFlag.AlignCenter, label)
    p.fillRect(area, WHITE)
    p.drawImage(area, picture)


def _selection(p: QPainter, area: QRectF) -> None:
    p.setPen(QPen(BLUE, 1.6))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRect(area)
    p.setBrush(WHITE)
    for x in (area.left(), area.center().x(), area.right()):
        for y in (area.top(), area.center().y(), area.bottom()):
            if QPointF(x, y) != area.center():
                p.drawRect(QRectF(x - 4, y - 4, 8, 8))
    tip = area.bottomRight() + QPointF(1, 1)
    arrow = [(0, 0), (0, 25), (6, 19.5), (10, 28.5), (14.5, 26.5), (10.6, 17.8), (18.5, 17.5)]
    p.setPen(QPen(WHITE, 1.6))
    p.setBrush(QColor("#111111"))
    p.drawPolygon(QPolygonF([tip + QPointF(*a) for a in arrow]))


def poster(paper: QImage, slide: QImage) -> QImage:
    image = QImage(WIDTH * SCALE, HEIGHT * SCALE, QImage.Format.Format_RGB32)
    image.fill(DEEP)
    p = QPainter(image)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform | QPainter.RenderHint.TextAntialiasing)
    p.scale(SCALE, SCALE)
    p.fillRect(QRectF(0, 420, WIDTH, HEIGHT - 420), GROUND)

    QSvgRenderer(str(site.ROOT / "scripts" / "app_icon" / "folica.svg")).render(p, QRectF(48, 42, 92, 92))
    p.setPen(WHITE)
    p.setFont(_font(88, QFont.Weight.DemiBold, "Segoe UI"))
    p.drawText(QPointF(160, 120), "Folica")
    p.setFont(_font(36, QFont.Weight.Bold))
    p.drawText(QPointF(462, 82), "グラフを、論文とスライドの図に。")
    p.setPen(SOFT)
    p.setFont(_font(21, QFont.Weight.DemiBold))
    p.drawText(QPointF(464, 120), "Graphica のグラフを並べて仕上げる、無料の Windows アプリ")

    back = QRectF(620, 200, 540, 540 * 190.5 / 338.7)
    front = QRectF(48, 240, 662, 662 * 106 / 180)
    _sheet(p, slide, back, "スライド用")
    _sheet(p, paper, front, "論文用")
    mm = front.width() / 180.0
    _selection(p, QRectF(front.left() + 62 * mm, front.top() + 9 * mm, 55 * mm, 50 * mm))

    p.setFont(_font(23, QFont.Weight.Bold))
    for row, text in enumerate(("大きさを変えても、文字はそのまま", "ダブルクリックで、グラフを直せる", "PowerPoint に貼った後も直せる")):
        y = 553 + row * 34
        p.fillRect(QRectF(742, y - 15, 11, 11), AMBER)
        p.setPen(WHITE)
        p.drawText(QPointF(766, y), text)
    p.end()
    return image


def take(window: MainWindow, folder: Path) -> None:
    cam = site.Camera(window, folder)
    window._replace_document(figures(), None)
    made = {}
    with tempfile.TemporaryDirectory() as kept:
        for page, dpi in (("paper", 300), ("slide", 150)):
            window.select_page(page)
            cam.graphs_ready()
            target = Path(kept) / f"{page}.png"
            site.export(window, cam, target, dpi)
            made[page] = QImage(str(target))
    if not poster(made["paper"], made["slide"]).save(str(folder / "poster.png")):
        raise SystemExit("poster.png を書けませんでした。")


if __name__ == "__main__":
    raise SystemExit(site.main(take))
