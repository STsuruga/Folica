"""アプリの印 src/folica/assets/folica.ico を、scripts/app_icon/ の SVG から作り直す。

小さい大きさは、にじまないようにマス目に合わせた別の絵(folica-16.svg など)から描く。
exe、窓、インストーラー、.fol ファイルは、どれもこの ico を使う。
"""

import io
import os
import sys
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

SOURCE = Path(__file__).resolve().parent / "app_icon"
TARGET = Path(__file__).resolve().parents[1] / "src" / "folica" / "assets" / "folica.ico"
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def source_for(size: int) -> Path:
    own = SOURCE / f"folica-{size}.svg"
    return own if own.exists() else SOURCE / "folica.svg"


def draw(size: int) -> Image.Image:
    renderer = QSvgRenderer(str(source_for(size)))
    if not renderer.isValid():
        raise SystemExit(f"SVG を読めません: {source_for(size).name}")
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter)
    painter.end()
    out = QBuffer()
    out.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(out, "PNG")
    return Image.open(io.BytesIO(bytes(out.data()))).convert("RGBA")


def main() -> int:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QGuiApplication(sys.argv)  # noqa: F841
    images = [draw(s) for s in SIZES]
    images[-1].save(TARGET, format="ICO", sizes=[(s, s) for s in SIZES], append_images=images[:-1])
    print(TARGET.name, TARGET.stat().st_size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
