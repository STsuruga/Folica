"""0-D: PowerPoint が図形をコピーしたとき、クリップボードに何をどんな形で置くか。"""
import common
import io
import os
import zipfile

import win32clipboard as cb
import win32com.client

app = win32com.client.DispatchEx('PowerPoint.Application')
deck = app.Presentations.Open(os.path.join(common.OUT, 'native1.pptx'), ReadOnly=True, WithWindow=False)
try:
    deck.Slides(1).Shapes('01_line').Copy()
    cb.OpenClipboard()
    try:
        fmt = 0
        while fmt := cb.EnumClipboardFormats(fmt):
            try:
                name = cb.GetClipboardFormatName(fmt)
            except Exception:
                name = f'標準 {fmt}'
            size = '-'
            if name == 'Art::GVML ClipFormat':
                data = cb.GetClipboardData(fmt)
                size = len(data)
                open(os.path.join(common.OUT, 'ppt_clip.zip'), 'wb').write(data)
            print(name, size)
    finally:
        cb.CloseClipboard()
finally:
    deck.Saved = True
    deck.Close()
    if app.Presentations.Count == 0:
        app.Quit()
with zipfile.ZipFile(os.path.join(common.OUT, 'ppt_clip.zip')) as z:
    for i in z.infolist():
        print(i.filename, i.file_size)
    for n in ('[Content_Types].xml', '_rels/.rels'):
        print(n, z.read(n).decode()[:900])
    main = next(n for n in z.namelist() if 'drawing' in n and n.endswith('.xml') and 'rels' not in n)
    print(main, z.read(main).decode()[:2500])
    for n in z.namelist():
        if n.endswith('.rels') and n != '_rels/.rels':
            print(n, z.read(n).decode()[:600])
