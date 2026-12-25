"""0-C: 本物の PowerPoint で開き、部品の一覧と絵を取る。使い方: c_check.py <pptx> [convert]。convert なら1つ目の図を「図形に変換」する。"""
import common
import os
import sys
import time

import pythoncom
import win32com.client

path = os.path.abspath(sys.argv[1])
base = os.path.splitext(path)[0]
app = win32com.client.DispatchEx('PowerPoint.Application')
others = app.Presentations.Count
convert = 'convert' in sys.argv
deck = app.Presentations.Open(path, ReadOnly=True, Untitled=False, WithWindow=convert)
try:
    print('版', app.Version, app.Build, '/ 開けた:', deck.Name, 'ページ', deck.Slides.Count)
    slide = deck.Slides(1)

    def listing(shapes, indent=''):
        for shape in shapes:
            text = shape.TextFrame.TextRange.Text if shape.HasTextFrame else ''
            print(f'{indent}{shape.Name} 種類{shape.Type} {shape.Left / 72 * 25.4:.2f},{shape.Top / 72 * 25.4:.2f} '
                  f'{shape.Width / 72 * 25.4:.2f}x{shape.Height / 72 * 25.4:.2f}mm {text!r}')
    listing(slide.Shapes)
    slide.Export(base + '_ppt.png', 'PNG', 2667, 1500)
    if convert:
        window = deck.Windows(1)
        for name in sys.argv[3:]:
            window.View.GotoSlide(1)
            slide.Shapes(name).Select()
            pythoncom.PumpWaitingMessages()
            for command in ('SVGConvertToShape', 'GraphicsConvertToShape', 'PictureConvertToShape', 'ObjectsUngroup'):
                try:
                    if app.CommandBars.GetEnabledMso(command):
                        app.CommandBars.ExecuteMso(command)
                        for _ in range(40):
                            pythoncom.PumpWaitingMessages()
                            time.sleep(.1)
                        print(name, command, '実行した')
                        break
                except pythoncom.com_error as e:
                    print(name, command, 'は使えない', e.args[0])
        for shape in slide.Shapes:
            if shape.Type == 6:
                kinds = {}
                for item in shape.GroupItems:
                    kinds[item.Type] = kinds.get(item.Type, 0) + 1
                print('まとまり', shape.Name, '部品', shape.GroupItems.Count, '種類ごと', kinds,
                      [i.TextFrame.TextRange.Text for i in shape.GroupItems if i.HasTextFrame and i.TextFrame.HasText][:12])
        slide.Export(base + '_converted.png', 'PNG', 2667, 1500)
finally:
    deck.Saved = True
    deck.Close()
    if app.Presentations.Count == 0 and others == 0:
        app.Quit()
