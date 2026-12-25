"""0-D: 入れ替えで困りそうな場面。アニメーションの付いたグラフ、矢印とまとめたグラフ、別のソフトとしてつなぐこと。"""
import common
import os

import win32com.client

import d_clip

data = d_clip.package('01_line', os.path.join(common.SAMPLES, '01_line.gra'), 'F7K2Q9')
app = win32com.client.DispatchEx('PowerPoint.Application')
assert app.Presentations.Count == 0, 'ほかの資料が開いているので中止'
deck = app.Presentations.Add(True)
try:
    slide = deck.Slides.AddSlide(1, deck.SlideMaster.CustomLayouts(7))
    d_clip.put(data)
    old = slide.Shapes.Paste()(1)
    other = win32com.client.GetActiveObject('PowerPoint.Application')
    print('開いている PowerPoint につなげた:', other.ActivePresentation.Slides(1).Shapes(1).Name)
    slide.TimeLine.MainSequence.AddEffect(old, 10)  # フェード
    print('動きの数', slide.TimeLine.MainSequence.Count)
    new = slide.Shapes.Paste()(1)
    old.PickupAnimation()
    new.ApplyAnimation()
    old.Delete()
    seq = slide.TimeLine.MainSequence
    print('写してから消した後', [(e.Shape.Name, e.EffectType) for e in seq])
    line = slide.Shapes.AddLine(50, 50, 100, 100)
    line.Name = '矢印'
    slide.Shapes.Range([new.Name, '矢印']).Group()
    print('矢印とまとめた後、外から見える名前', [s.Name for s in slide.Shapes],
          '中に目印', any('F7K2Q9' in i.Name for i in slide.Shapes(1).GroupItems))
    outer = slide.Shapes(1)
    parts = outer.Ungroup()
    print('外側だけ解除すると', [p.Name for p in parts])
finally:
    deck.Saved = True
    deck.Close()
    if app.Presentations.Count == 0:
        app.Quit()
