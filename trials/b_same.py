"""0-B: 描く役の絵が、Graphica の窓から書き出した絵と同じか。使い方: b_same.py <見本の名前>"""
import common
import json
import os
import shutil
import subprocess
import sys
import tempfile
import warnings

warnings.simplefilter('ignore')
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
import numpy as np
from PIL import Image
from PySide6.QtWidgets import QApplication

app = QApplication([])
name = sys.argv[1]
path = os.path.join(tempfile.mkdtemp(prefix='same-', dir=common.WORK), 'graph.gra')
shutil.copy2(os.path.join(common.SAMPLES, name + '.gra'), path)
theirs, ours = (os.path.join(common.OUT, f'same_{name}_{w}.png') for w in ('graphica', 'worker'))
editor = subprocess.Popen([sys.executable, 'editor.py', path], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, text=True, encoding='utf-8')


def answer():
    while not (line := editor.stdout.readline()).startswith('@'):
        assert line, 'Graphica が終わった'
    return json.loads(line[1:])


answer()
for command in ('save\t#8020c0\t1', f'export\t{theirs}\t85\t60'):
    editor.stdin.write(command + '\n')
    editor.stdin.flush()
    answer()
editor.kill()
common.render_project(path, (85.0, 60.0), {'png': ours}, dpi=300)
a, b = (np.asarray(Image.open(p).convert('RGB')).astype(int) for p in (ours, theirs))
print(name, '同じ絵:', a.shape == b.shape and bool((a == b).all()), a.shape == b.shape and f'違う画素 {100 * (np.abs(a - b).max(axis=2) > 0).mean():.3f}%')
