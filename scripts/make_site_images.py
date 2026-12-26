"""サイトと Wiki の画像を docs/site/images/ に作り直す。グラフは、つながっている本物の Graphica が描く。

    python scripts/make_site_images.py [出力先]

データは、ここで計算した作り物だけを使う。設定は一時フォルダに置き、使っている人の設定を読まない。
"""

from __future__ import annotations

import copy
import json
import math
import os
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("QT_SCALE_FACTOR", "1.5")

from PySide6.QtCore import QEvent, QPointF, QRect, QSettings, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from folica.model.document import Arrow, Box, Document, Graph, Page, Project, RichText, Run, Stroke, Text  # noqa: E402
from folica.render.graphica import GraphicaRenderer  # noqa: E402
from folica.render.locate import find_graphica  # noqa: E402
from folica.ui.export_dialog import ExportChoice, ExportDialog  # noqa: E402
from folica.ui.main_window import MainWindow  # noqa: E402
from folica.ui.theme import apply_theme  # noqa: E402

DEEP, FILL = Stroke("#0F4C5C", 1.0), "#E6EEF0"
LEFT, NO_BUTTON = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton


# --- 作り物のグラフ -----------------------------------------------------------------------------


def _project(name: str, series: list[dict], labels: tuple[str, str]) -> Project:
    base = json.loads((ROOT / "samples" / "graphs" / "line.gra").read_text(encoding="utf-8"))
    template = base["datasets"][0]
    base["datasets"] = []
    for number, one in enumerate(series):
        data = one.pop("data")
        made = copy.deepcopy(template) | one | {"dataset_id": f"s{number}"}
        columns, rows = list(data), len(next(iter(data.values())))
        made |= {"x_col_name": columns[0], "y_col_name": columns[1]}
        made["df"] = {
            "columns": columns, "index": list(range(rows)), "index_dtype": "int64", "data": data,
            "dtypes": dict.fromkeys(columns, "float64")}
        base["datasets"].append(made)
    base["all_plot_settings"][0] |= {"title": "", "x_label": labels[0], "y_label": labels[1]}
    return Project(name, f"{name}.gra", json.dumps(base, ensure_ascii=False).encode())


def _spectra() -> Project:
    x = [300.0 + k for k in range(401)]

    def band(centre: float, wide: float, high: float) -> list[float]:
        def at(v: float) -> float:
            return high * (math.exp(-(((v - centre) / wide) ** 2)) + 0.18 * math.exp(-(((v - centre + 70) / 30) ** 2)))

        return [round(at(v), 5) for v in x]

    return _project("spectra", [
        {"name": n, "color": c, "data": {"x": x, "y": band(at, 28, high)}}
        for n, c, at, high in (("0 min", "#0F4C5C", 575, 0.95), ("30 min", "#D1495B", 600, 0.72), ("60 min", "#EDAE49", 622, 0.5))
    ], ("Wavelength (nm)", "Absorbance"))


def _curves() -> Project:
    x = [round(-1 + k * 0.02, 3) for k in range(101)]
    return _project("curves", [
        {"name": n, "color": c, "data": {"x": x, "y": [round(high * math.tanh(3.2 * v), 5) for v in x]}}
        for n, c, high in (("A", "#0F4C5C", 9.0), ("B", "#D1495B", 5.5))
    ], ("Voltage (V)", "Current (mA)"))


def _map() -> Project:
    grid = [(round(-3 + i * 0.2, 2), round(-2 + j * 0.2, 2)) for j in range(21) for i in range(31)]
    z = [round(math.exp(-((x + 0.9) ** 2) - (y - 0.3) ** 2) + 0.7 * math.exp(-((x - 1.2) ** 2) * 1.4 - (y + 0.5) ** 2), 5) for x, y in grid]
    return _project("map", [{
        "name": "map", "data_kind": "2d_grid", "z_col_name": "z",
        "data": {"x": [p[0] for p in grid], "y": [p[1] for p in grid], "z": z}}], ("x (µm)", "y (µm)"))


# --- 図 -----------------------------------------------------------------------------------------


def _words(text: str, size: float, **more: object) -> RichText:
    return RichText(((Run(text, **more),),), "Arial", size, "#111111")  # type: ignore[arg-type]


def _figure(prefix: str, page: Page, scale: float, size: float) -> Page:
    """同じ中身を、論文とスライドの大きさで並べる。"""
    def at(v: float) -> float:
        return v * scale

    places = (("spectra", "吸収スペクトル", 4.0, 57.0), ("curves", "電流と電圧", 62.0, 55.0), ("map", "分布", 119.0, 59.0))
    graphs = [
        Graph(f"{prefix}{key}", name, at(x), at(9.0), at(w), at(50.0), project=key, font_pt=size, font="Arial")
        for key, name, x, w in places]
    numbers = [
        Text(f"{prefix}n{k}", f"({c})", at(x), at(3.5), _words(f"({c})", size * 1.25, bold=True))
        for k, (c, x) in enumerate((("a", 4.0), ("b", 62.0), ("c", 119.0)))]
    steps = [
        Box(f"{prefix}b{k}", label, "rect", at(12.0 + k * 42.0), at(68.0), at(30.0), at(13.0), radius=at(2.0), fill=FILL, stroke=DEEP,
            text=replace(_words(label, size), align="center"))
        for k, label in enumerate(("Mixing", "Coating", "Annealing", "Measurement"))]
    arrows = [
        Arrow(
            f"{prefix}a{k}", "矢印", 0.0, 0.0, 0.0, 0.0, from_id=f"{prefix}b{k}", to_id=f"{prefix}b{k + 1}", stroke=Stroke("#333333", 1.2))
        for k in range(3)]
    return replace(page, items=(*graphs, *numbers, *steps, *arrows))


def demo() -> Document:
    projects = {p.id: p for p in (_spectra(), _curves(), _map())}
    paper = _figure("p", Page("paper", "論文用", 180.0, 88.0), 1.0, 7.0)
    slide = _figure("s", Page("slide", "スライド用", 338.7, 190.5, kind="slide"), 1.86, 14.0)
    down = tuple(i if isinstance(i, Arrow) else replace(i, y=i.y + 32.0) for i in slide.items)
    return Document((paper, replace(slide, items=down)), projects=projects)


# --- 写す ---------------------------------------------------------------------------------------


class Camera:
    def __init__(self, window: MainWindow, folder: Path) -> None:
        self.window, self.folder = window, folder

    def wait(self, done: Callable[[], bool] = lambda: False, seconds: float = 0.3) -> bool:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            QApplication.processEvents()
            if done():
                return True
            time.sleep(0.01)
        return False

    def graphs_ready(self) -> None:
        def ready() -> bool:
            page, view = self.window.current_page, self.window.canvas_view
            seen = [view._graph_visual_provider(i.id) for i in page.items if isinstance(i, Graph)]
            return all(v is not None and v.image is not None and not v.pending for v in seen)

        if not self.wait(ready, 60.0):
            raise SystemExit("グラフを描き終わりませんでした。")
        self.wait()

    def save(self, name: str, widget: QWidget | None = None, area: QRect | None = None) -> None:
        self.wait()
        source = widget or self.window
        shot: QPixmap = source.grab() if area is None else source.grab(area)
        if not shot.save(str(self.folder / name)):
            raise SystemExit(f"{name} を書けませんでした。")
        print(name, shot.width(), shot.height(), flush=True)

    def canvas(self, name: str, left: float, top: float, right: float, bottom: float) -> None:
        """シートの一部(mm)。"""
        view = self.window.canvas_view
        a, b = (view.viewportTransform().map(QPointF(*p)).toPoint() for p in ((left, top), (right, bottom)))
        self.save(name, view.viewport(), QRect(a, b))

    def mouse(self, kind: QEvent.Type, x: float, y: float, held: Qt.MouseButton = LEFT, mods=Qt.KeyboardModifier.NoModifier) -> None:
        view = self.window.canvas_view
        at = QPointF(view.viewportTransform().map(QPointF(x, y)).toPoint())
        button = NO_BUTTON if kind == QEvent.Type.MouseMove else LEFT
        QApplication.sendEvent(view.viewport(), QMouseEvent(kind, at, view.viewport().mapToGlobal(at), button, held, mods))

    def drag(self, start: tuple[float, float], end: tuple[float, float]) -> None:
        """引いて、離す前で止める。"""
        self.mouse(QEvent.Type.MouseButtonPress, *start)
        self.mouse(QEvent.Type.MouseMove, (start[0] + end[0]) / 2, (start[1] + end[1]) / 2)
        self.mouse(QEvent.Type.MouseMove, *end)

    def let_go(self, end: tuple[float, float]) -> None:
        self.mouse(QEvent.Type.MouseButtonRelease, *end, held=NO_BUTTON)


def _plain(window: MainWindow, *items: object) -> None:
    window._replace_document(Document((Page("x", "論文用", 120.0, 60.0, items=items),)), None)  # type: ignore[arg-type]


def export(window: MainWindow, cam: Camera, target: Path, dpi: int) -> None:
    """今のシートを、画面の「書き出す」と同じ道で PNG にする。"""
    ended: list[bool] = []
    controller = window.export_controller
    controller.finished.connect(ended.append)
    controller.choose_format = lambda: ExportChoice("raster", dpi=dpi)
    controller.choose_save_path = lambda *_a: target
    controller.show_error = lambda *a: print("書き出しの失敗", *a, flush=True)
    controller.export_current_page()
    cam.wait(lambda: bool(ended), 60.0)
    controller.finished.disconnect(ended.append)
    if ended != [True]:
        raise SystemExit(f"{target.name} を書き出せませんでした。")
    print(target.name, flush=True)


def take(window: MainWindow, folder: Path) -> None:
    cam, view = Camera(window, folder), window.canvas_view
    doc = demo()
    window._replace_document(doc, None)
    cam.graphs_ready()
    view.set_selected_ids(("pcurves",))
    cam.save("main_window.png")

    view.set_selected_ids(("pspectra", "pcurves", "pmap"))
    cam.canvas("align.png", -3.0, -5.0, 183.0, 64.0)
    view.clear_selection()

    window.parts.toggle()
    cam.save("parts.png")
    window.parts.toggle()

    window.select_page("slide")
    cam.graphs_ready()
    cam.save("slide.png")

    for scope, name, dpi in (("paper", "figure_paper.png", 300), ("slide", "figure_slide.png", 150)):
        window.select_page(scope)
        cam.graphs_ready()
        export(window, cam, folder / name, dpi)
    window.select_page("paper")

    dialog = ExportDialog(window)
    dialog.show()
    cam.save("export.png", dialog)
    dialog.close()

    line = Arrow("a", "線", 12.0, 44.0, 52.0, 16.0, stroke=Stroke("#0F4C5C", 1.5), head_end=False)
    other = Arrow("b", "線", 70.0, 20.0, 108.0, 42.0, stroke=Stroke("#D1495B", 1.5), head_end=False)
    _plain(window, line, other)
    cam.drag((89.0, 31.0), (32.4, 30.3))
    cam.canvas("snap_point.png", 2.0, 7.0, 80.0, 46.0)
    cam.let_go((32.4, 30.3))
    boxes = (("a", 8.0), ("b", 40.0), ("c", 84.0))
    _plain(window, *(Box(n, n, "rect", x, 20.0, 22.0, 18.0, radius=2.0, fill=FILL, stroke=DEEP) for n, x in boxes))
    cam.drag((88.0, 24.0), (76.5, 24.0))
    cam.canvas("snap_gap.png", 2.0, 3.0, 106.0, 55.0)
    cam.let_go((76.5, 24.0))
    window.history.mark_saved()


def main(work: Callable[[MainWindow, Path], None] = take) -> int:
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "site" / "images"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as kept:
        QSettings.setDefaultFormat(QSettings.Format.IniFormat)
        QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, kept)
        app = QApplication(sys.argv[:1])
        apply_theme(app, "light")
        window = MainWindow(renderer=GraphicaRenderer(find_graphica))
        window.resize(1360, 800)
        window.show()
        try:
            work(window, folder)
        finally:
            window.history.mark_saved()
            window.close()
            app.processEvents()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
