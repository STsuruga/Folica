"""段階0の試しで共有するもの。段階1では使い回さない。"""
import io
import os
import sys

sys.stdout.reconfigure(encoding='utf-8', errors='replace', line_buffering=True)
sys.stdin.reconfigure(encoding='utf-8')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, '.trial-work')
SAMPLES = os.path.join(WORK, 'samples')
OUT = os.path.join(WORK, 'out')
sys.path.insert(0, os.path.join(WORK, 'graphica', 'Graphica_project'))
for folder in (SAMPLES, OUT):
    os.makedirs(folder, exist_ok=True)

MM_PER_INCH = 25.4


def render_project(path, size_mm, outputs, dpi=300, svg_text_as_path=True):
    """画面を出さずに .gra を描く。outputs は {形式: 書き出し先}。返り値は {形式: 秒} と、枠の位置(mm、左上から)。"""
    import time
    import matplotlib as mpl
    from graphica.gui.canvas import _HeadlessRenderCanvas
    from graphica.gui.export_settings import save_figure
    from graphica.models.project import ProjectModel

    times = {}
    t = time.perf_counter()
    project = ProjectModel()
    project.load_project(path)
    times['load'] = time.perf_counter() - t
    t = time.perf_counter()
    width, height = (side / MM_PER_INCH for side in size_mm)
    canvas = _HeadlessRenderCanvas(width=width, height=height, dpi=dpi)  # 余白は描く解像度で決まる
    canvas.dark_mode = False
    canvas.redraw_all(
        project.datasets, project.layout_rows, project.layout_cols, project.all_plot_settings,
        layout_mode=project.layout_mode, panel_labels_enabled=project.panel_labels_enabled,
        share_x_axis=project.share_x_axis, share_y_axis=project.share_y_axis, full_resolution=True)
    times['draw'] = time.perf_counter() - t
    for fmt, target in outputs.items():
        t = time.perf_counter()
        buffer = io.BytesIO()
        save_figure(canvas.fig, buffer, fmt, dpi=dpi, transparent=False, svg_text_as_path=svg_text_as_path, crop_outside_frame=fmt == 'svg')
        with open(target, 'wb') as f:
            f.write(buffer.getvalue())
        times[fmt] = time.perf_counter() - t
    frames = []
    for ax in canvas.all_axes:
        box = ax.get_position()
        frames.append([round(v, 3) for v in (box.x0 * size_mm[0], (1 - box.y1) * size_mm[1],
                                             box.width * size_mm[0], box.height * size_mm[1])])
    return times, frames
