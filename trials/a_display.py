"""0-A の1: Graphica の PDF を Qt で表示し、同じ図の PNG と比べる。使い方: a_display.py <分けた番号> <分ける数>"""
import common
import glob
import os
import sys
import warnings

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import numpy as np
from PIL import Image
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtPdf import QPdfDocument
from PySide6.QtWidgets import QApplication

warnings.simplefilter('ignore')
SIZE_MM, DPI = (85.0, 60.0), 300


def pdf_image(path, width, height):
    document = QPdfDocument()
    assert document.load(path) == QPdfDocument.Error.None_
    page = document.render(0, QSize(width, height))
    image = QImage(width, height, QImage.Format.Format_RGB888)
    image.fill(Qt.GlobalColor.white)
    painter = QPainter(image)
    painter.drawImage(0, 0, page)
    painter.end()
    return np.frombuffer(image.constBits(), np.uint8).reshape(height, image.bytesPerLine())[:, :width * 3].reshape(height, width, 3).copy()


if __name__ == '__main__':
    app = QApplication([])
    part, parts = int(sys.argv[1]), int(sys.argv[2])
    for path in sorted(glob.glob(os.path.join(common.SAMPLES, '*.gra')))[part::parts]:
        name = os.path.splitext(os.path.basename(path))[0]
        out = {fmt: os.path.join(common.OUT, f'{name}.{fmt}') for fmt in ('png', 'pdf', 'svg')}
        try:
            times, _frames = common.render_project(path, SIZE_MM, out, DPI)
            reference = np.asarray(Image.open(out['png']).convert('RGB'))
            shown = pdf_image(out['pdf'], reference.shape[1], reference.shape[0])
            different = 100 * (np.abs(shown.astype(int) - reference).max(axis=2) > 96).mean()
            Image.fromarray(np.hstack([reference, shown])).save(os.path.join(common.OUT, f'{name}_pair.png'))
            print(f'{name:18s} 違う画素 {different:5.2f}%  ' + ' '.join(f'{k} {v:.2f}' for k, v in times.items()), flush=True)
        except Exception as e:
            print(f'{name:18s} 失敗 {type(e).__name__}: {e}', flush=True)
