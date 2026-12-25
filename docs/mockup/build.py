"""画面の見本 index.html を作る。使い方: python build.py <Tabler のアイコンのフォルダ>"""
import json
import pathlib
import re
import sys

here = pathlib.Path(__file__).parent
names = ('menu-2 plus arrow-back-up arrow-forward-up device-floppy refresh copy file-export pointer chart-line typography puzzle chevron-down').split()
icons = {n: re.sub(r'\s+', ' ', re.search(r'<svg.*?>(.*)</svg>', (pathlib.Path(sys.argv[1]) / f'{n}.svg').read_text('utf-8'), re.S)[1]).strip() for n in names}
line = lambda *d: ''.join(f'<path d="{x}"/>' for x in d)
bar = lambda x, y, w, h: f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="1"/>'
icons |= {  # ここから下は自分で描いたもの
    'pointer2': line('M7 3l11 10h-6.2l3 6.3l-2.4 1.2l-3-6.4l-2.4 3.4z').replace('/>', ' fill="none"/>'),
    'arrow': line('M5 19L19 5', 'M11 5h8v8'), 'rect': bar(4, 5, 16, 14), 'circle': '<circle cx="12" cy="12" r="8"/>',
    'curve': line('M4 17C8 3 14 21 20 7') + '<circle cx="4" cy="17" r="1.6"/><circle cx="20" cy="7" r="1.6"/>',
    'photo': bar(4, 5, 16, 14) + line('M4 16l5-5l4 4l2-2l5 5') + '<circle cx="15" cy="9" r="1"/>', 'crop': line('M8 3v13h13', 'M3 8h13v13'),
    'pos': line('M12 3v18', 'M3 12h18', 'M9 6l3-3l3 3', 'M9 18l3 3l3-3', 'M6 9l-3 3l3 3', 'M18 9l3 3l-3 3'), 'size': line('M4 9v-5h5', 'M20 15v5h-5', 'M4 4l16 16'),
    'al': line('M4 3v18') + bar(7, 6, 13, 4) + bar(7, 14, 8, 4), 'ac': line('M12 3v18') + bar(5, 6, 14, 4) + bar(8, 14, 8, 4),
    'ar': line('M20 3v18') + bar(4, 6, 13, 4) + bar(9, 14, 8, 4), 'at': line('M3 4h18') + bar(6, 7, 4, 13) + bar(14, 7, 4, 8),
    'am': line('M3 12h18') + bar(6, 5, 4, 14) + bar(14, 8, 4, 8), 'ab': line('M3 20h18') + bar(6, 4, 4, 13) + bar(14, 9, 4, 8),
    'dh': line('M3 4v16', 'M21 4v16') + bar(9, 7, 6, 10), 'dv': line('M4 3h16', 'M4 21h16') + bar(7, 9, 10, 6),
    'sw': line('M4 12h16', 'M7 9l-3 3l3 3', 'M17 9l3 3l-3 3', 'M4 4v3', 'M20 4v3', 'M4 17v3', 'M20 17v3'),
    'sh': line('M12 4v16', 'M9 7l3-3l3 3', 'M9 17l3 3l3-3', 'M4 4h3', 'M4 20h3', 'M17 4h3', 'M17 20h3')}
html = (here / 'template.html').read_text('utf-8').replace('/*ICONS*/{}', json.dumps(icons, ensure_ascii=False))
(here / 'index.html').write_text(html, 'utf-8', newline='\n')
print(len(html) // 1024, 'KB')
