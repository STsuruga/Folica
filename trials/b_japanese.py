"""0-B: 日本語の図で、PDF が遅い理由と、PNG・SVG を先に見せたときの速さ。"""
import common
import cProfile
import os
import pstats
import statistics
import warnings

warnings.simplefilter('ignore')
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
from PySide6.QtWidgets import QApplication

app = QApplication([])
path = os.path.join(common.SAMPLES, '19_japanese_math.gra')
for fmt in ('png', 'svg', 'pdf'):
    rows = [common.render_project(path, (85, 60), {fmt: os.path.join(common.OUT, 'jp.' + fmt)})[0] for _ in range(9)][1:]
    print(fmt, 'まん中', round(statistics.median(sum(r.values()) for r in rows), 2), '秒(読む・描く・書くの合計)')
profile = cProfile.Profile()
profile.runcall(common.render_project, path, (85, 60), {'pdf': os.path.join(common.OUT, 'jp.pdf')})
stats = pstats.Stats(profile)
total = stats.total_tt
for (file, _line, func), row in sorted(stats.stats.items(), key=lambda i: -i[1][3]):
    if func in ('get_glyphs_subset', 'subset', '_embedTeXFont', 'embedTTF', 'fontTools', 'save_figure', 'TTFont', 'load_font'):
        print(f'{func} {os.path.basename(file)} {row[3]:.2f} / {total:.2f} 秒')
