"""テスト用: 図を変えて自動保存させ、閉じずに強制終了する。"""

import os
import sys
import time
from pathlib import Path

from PySide6.QtWidgets import QApplication

from folica.model.document import Box
from folica.model.edit import add_items
from folica.ui.main_window import MainWindow

app = QApplication([])
window = MainWindow()
if sys.argv[2]:
    window.open_file(sys.argv[2])
window.backup.start(Path(sys.argv[1]))
box = Box(id="new", name="落ちる前に足した", kind="rect", x=5.0, y=5.0, w=10.0, h=10.0)
window.apply_document(add_items(window.document, window.current_page_id, (box,)))
window.backup.check()
while not window.backup._writing.done():
    time.sleep(0.01)
os._exit(0 if window.backup._writing.exception() is None else 1)
