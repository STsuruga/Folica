"""アプリの印 src/folica/assets/folica.ico を作る。画面の左上の「F」と同じ形と色。"""

import io
import sys
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPainterPath

TARGET = Path(__file__).resolve().parents[1] / "src" / "folica" / "assets" / "folica.ico"
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def draw(size: int) -> Image.Image:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#0F4C5C"))
    painter.drawRoundedRect(QRectF(0, 0, size, size), size * 6 / 26, size * 6 / 26)
    font = QFont("Segoe UI")
    font.setBold(True)
    font.setPixelSize(100)
    path = QPainterPath()
    path.addText(QPointF(0, 0), font, "F")
    box, scale = path.boundingRect(), size * 0.56 / path.boundingRect().height()
    painter.translate(size / 2, size / 2)
    painter.scale(scale, scale)
    painter.translate(-box.center())
    painter.fillPath(path, QColor("#FFFFFF"))
    painter.end()
    out = QBuffer()
    out.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(out, "PNG")
    return Image.open(io.BytesIO(bytes(out.data()))).convert("RGBA")


def main() -> int:
    app = QGuiApplication(sys.argv)  # noqa: F841
    images = [draw(s) for s in SIZES]
    images[-1].save(TARGET, format="ICO", sizes=[(s, s) for s in SIZES], append_images=images[:-1])
    print(TARGET.name, TARGET.stat().st_size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
