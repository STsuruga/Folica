"""細かい 2D マップを、マップの部分だけ1枚の画像にする。"""

import math
from dataclasses import replace

from PIL import Image, ImageDraw

from folica.powerpoint.geometry import bounds
from folica.powerpoint.images import MAX_SIDE, to_png
from folica.powerpoint.parts import Drawing, ImagePart, Notice, Part, PathPart, Point

MESH_LIMIT = 200  # 貼り付けは、200 個で 0.25 秒、400 個で 0.9 秒、800 個で 3 秒だった(2026-12-26 に測った)
MESH_DPI = 600


def mesh_to_image(drawing: Drawing, limit: int = MESH_LIMIT) -> Drawing:
    """マスが limit 個より多いマップを画像にする。軸・文字・等高線はそのまま残る。"""
    parts: list[Part] = []
    notices: list[Notice] = []
    run: list[PathPart] = []

    def finish() -> None:
        cells = [p for p in run if p.fill]
        if len(cells) > limit and _tiled(cells):
            parts.append(_draw(cells))
            notices.append(Notice("mesh", f"マスが {len(cells)} 個ある 2D マップは、マップの部分だけ画像にしました。軸と文字は直せます。"))
        else:
            parts.extend(run)
        run.clear()

    for part in drawing.parts:
        is_cell = isinstance(part, PathPart) and (_is_cell(part) or (bool(run) and _is_seam(part, run[-1])))
        if run and (not is_cell or part.name != run[-1].name):
            finish()
            is_cell = is_cell and _is_cell(part)
        if is_cell:
            run.append(part)
        else:
            parts.append(part)
    if run:
        finish()
    return replace(drawing, parts=tuple(parts), notices=(*drawing.notices, *notices))


def _is_cell(part: PathPart) -> bool:
    """塗っただけの多角形(同じ色の縁は、すき間を隠すためのもの)。"""
    if not part.fill or len(part.subpaths) != 1 or any(len(s) != 1 for s in part.subpaths[0].segments):
        return False
    return part.stroke is None or part.stroke.paint == part.fill


def _is_seam(part: PathPart, cell: PathPart) -> bool:
    """枠で切れたマスの、縁だけの部分。"""
    paint = cell.fill or (cell.stroke and cell.stroke.paint)
    return part.fill is None and part.stroke is not None and part.stroke.paint == paint and part.name == cell.name


def _corners(cell: PathPart) -> set[Point]:
    return {(round(x, 2), round(y, 2)) for x, y in cell.subpaths[0].points()}


def _tiled(cells: list[PathPart]) -> bool:
    """隣り合うマスが辺を共有しているか。散布図の点などは、辺を共有しない。"""
    corners = [_corners(cell) for cell in cells]
    touching = sum(len(a & b) >= 2 for a, b in zip(corners, corners[1:], strict=False))
    return touching >= len(cells) / 2


def _draw(cells: list[PathPart]) -> ImagePart:
    box = bounds([p for cell in cells for p in cell.subpaths[0].points()])
    width, height = box[2] - box[0], box[3] - box[1]
    dense = min(MESH_DPI / 72, MAX_SIDE / max(width, height))
    size = (max(1, math.ceil(width * dense)), max(1, math.ceil(height * dense)))
    kx, ky = size[0] / width, size[1] / height
    image = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    for cell in cells:
        color = tuple(bytes.fromhex(cell.fill.color[1:])) + (round(cell.fill.opacity * 255),)
        points = [((x - box[0]) * kx, (y - box[1]) * ky) for x, y in cell.subpaths[0].points()]
        draw.polygon(points, fill=color)
    return ImagePart(cells[0].name, box, to_png(image))
