"""0-B: 本物の Graphica の窓を、画面に出さずに動かす。設定は試し用のフォルダに分け、利用者の Graphica には触らない。

標準入力の命令: save <色> <点を増やす数> / export <PNG の書き出し先> <幅mm> <高さmm> / quit
"""
import common
import json
import os
import sys
import tempfile
import threading
import time
import warnings

private = tempfile.mkdtemp(prefix='graphica-', dir=common.WORK)
os.environ.update(QT_QPA_PLATFORM='offscreen', LOCALAPPDATA=private, XDG_DATA_HOME=private, GRAPHICA_CONFIRM_UNSAVED_CHANGES='0')
warnings.simplefilter('ignore')
from PySide6 import QtCore
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

RealSettings = QtCore.QSettings


class PrivateSettings(RealSettings):
    def __init__(self, *_args, **_kwargs):
        super().__init__(os.path.join(private, 'settings.ini'), RealSettings.Format.IniFormat)


QtCore.QSettings = PrivateSettings
app = QApplication([])
from graphica.gui import app_settings
from graphica.gui.main_app_window import MainAppWindow

assert app_settings.open_settings().fileName().endswith('settings.ini')


class Commands(QObject):
    received = Signal(str)


def reply(**message):
    print('@' + json.dumps(message), flush=True)


window = MainAppWindow()
window.open_files([sys.argv[1]])
tab = window.tab_widget.currentWidget()


def handle(line):
    command, *args = line.split('\t')
    if command == 'save':
        for ds in tab.project.datasets:
            ds.color = args[0]
            ds.vmin = -1 - int(args[1]) / 100
        tab._save_project_to_path(sys.argv[1])
        reply(saved=args[0], at=time.time(), n=int(args[1]))
    elif command == 'export':
        data = tab.export_preview_panel._render_full_figure_bytes(
            float(args[1]) / 25.4, float(args[2]) / 25.4, 300, 'png', False, full_resolution=True)
        with open(args[0], 'wb') as f:
            f.write(data)
        reply(exported=True)
    else:
        app.quit()


commands = Commands()
commands.received.connect(handle)


def read_commands():
    for line in sys.stdin:
        commands.received.emit(line.rstrip('\n'))
    commands.received.emit('quit')


threading.Thread(target=read_commands, daemon=True).start()
reply(ready=True)
app.exec()
os._exit(0)
