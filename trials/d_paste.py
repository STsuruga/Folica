"""0-D: 開いているスライドに貼る → 直す → グラフだけ入れ替える → 元に戻す、を本物の PowerPoint で確かめる。"""
import common
import os
import tempfile
import time

import pythoncom
import win32com.client

import d_clip

OLD, NEW = 'F7K2Q9', 'F7K2Q9'  # 入れ替えても目印は同じ
out = lambda n: os.path.join(common.OUT, n)
folder = tempfile.mkdtemp(prefix='paste-', dir=common.WORK)
source = os.path.join(common.SAMPLES, '01_line.gra')
text = open(source, encoding='utf-8').read()
assert '#d62728' in text
changed = os.path.join(folder, 'changed.gra')
open(changed, 'w', encoding='utf-8').write(text.replace('#d62728', '#2ca02c'))
t = time.perf_counter()
old, new = d_clip.package('01_line', source, OLD), d_clip.package('01_line', changed, NEW)
heat = d_clip.package('13_heatmap', os.path.join(common.SAMPLES, '13_heatmap.gra'), 'H00001')
image = d_clip.package('07_gradient_fill', os.path.join(common.SAMPLES, '07_gradient_fill.gra'), 'H00002')
png = open(os.path.join(common.OUT, 'native1_ppt.png'), 'rb').read()
print(f'4つを貼れる形にするのに {time.perf_counter() - t:.1f} 秒')

app = win32com.client.DispatchEx('PowerPoint.Application')
assert app.Presentations.Count == 0, 'ほかの資料が開いているので中止'
deck = app.Presentations.Add(True)


def pump(seconds=.6):
    end = time.time() + seconds
    while time.time() < end:
        pythoncom.PumpWaitingMessages()
        time.sleep(.05)


def state(slide):
    return [(s.Name, s.ZOrderPosition, round(s.Left, 1), round(s.Top, 1), round(s.Width, 1), round(s.Height, 1)) for s in slide.Shapes]


def texts(group):
    return {i.TextFrame.TextRange.Text: i.TextFrame.TextRange.Font.Size for i in group.GroupItems if i.HasTextFrame and i.TextFrame.HasText}


def color_of(group):
    return sorted({hex(i.Line.ForeColor.RGB) for i in group.GroupItems if i.Line.Visible})


def find(slide, mark):
    return [s for s in slide.Shapes if s.Name.endswith(f'[{mark}]')]


def replace(slide, mark, data):
    """目印の付いたグラフだけを入れ替える。位置・大きさ・向き・重ね順は、今スライドにあるものに合わせる。"""
    app.StartNewUndoEntry()
    d_clip.put(data)
    for before in find(slide, mark):
        after = slide.Shapes.Paste()(1)
        after.LockAspectRatio = 0
        after.Width, after.Height, after.Rotation = before.Width, before.Height, before.Rotation
        after.Left, after.Top = before.Left, before.Top
        while after.ZOrderPosition > before.ZOrderPosition:
            z = after.ZOrderPosition
            after.ZOrder(3)
            if after.ZOrderPosition == z:
                break
        before.Delete()


try:
    slide = deck.Slides.AddSlide(1, deck.SlideMaster.CustomLayouts(6))
    slide.Shapes(1).TextFrame.TextRange.Text = '自分で書いた題名'
    app.ActiveWindow.View.GotoSlide(1)
    # 1. 人が Ctrl+V を押したのと同じ動き。PNG も一緒に置いて、図形の方が選ばれるか見る
    d_clip.put(old, png)
    t = time.perf_counter()
    app.CommandBars.ExecuteMso('Paste')
    pump()
    group = slide.Shapes(slide.Shapes.Count)
    print('貼れた:', group.Name, '種類', group.Type, f'{group.Width / 72 * 25.4:.2f}x{group.Height / 72 * 25.4:.2f} mm', '文字', texts(group))
    slide.Export(out('paste1.png'), 'PNG', 1600, 900)
    # 2. 動かし、文字を直し、上に矢印を足す
    group.Left, group.Top = 60, 130
    label = next(i for i in group.GroupItems if i.HasTextFrame and i.TextFrame.TextRange.Text == 'Time (s)')
    label.TextFrame.TextRange.Text = '直した名前'
    arrow = slide.Shapes.AddLine(260, 160, 200, 220)
    arrow.Name = '自分で足した矢印'
    arrow.Line.EndArrowheadStyle = 2
    arrow.Shadow.Visible = -1
    for data in (heat, image):
        d_clip.put(data)
        t = time.perf_counter()
        extra = slide.Shapes.Paste()(1)
        print('貼った', extra.Name, '部品', extra.GroupItems.Count, f'{time.perf_counter() - t:.2f} 秒')
        extra.Left, extra.Top = (420 if data is heat else 700), 130
    slide.Export(out('paste2.png'), 'PNG', 1600, 900)
    before, colors = state(slide), color_of(group)
    # 3. グラフだけ入れ替える
    t = time.perf_counter()
    replace(slide, OLD, new)
    print(f'入れ替え {time.perf_counter() - t:.2f} 秒')
    pump()
    slide.Export(out('paste3.png'), 'PNG', 1600, 900)
    group = find(slide, NEW)[0]
    print('並び・位置・大きさが同じ:', state(slide) == before, '色', colors, '→', color_of(group), '題名', slide.Shapes(1).TextFrame.TextRange.Text,
          '矢印の影', bool(slide.Shapes('自分で足した矢印').Shadow.Visible))
    if state(slide) != before:
        print(before, state(slide), sep='\n')
    # 4. 元に戻す。何回で戻るか
    for n in range(1, 13):
        app.CommandBars.ExecuteMso('Undo')
        pump(.3)
        g = find(slide, OLD)
        if len(g) == 1 and color_of(g[0]) == colors and '直した名前' in texts(g[0]) and state(slide) == before:
            print('元に戻す', n, '回で、直した文字も含めて戻った')
            break
    else:
        print('戻らなかった', state(slide))
    # 5. 大きさを変え、スライドごと複製しても、目印で見つけて入れ替えられるか
    find(slide, OLD)[0].LockAspectRatio = 0
    find(slide, OLD)[0].Width *= 1.3
    slide.Duplicate()
    deck.SaveCopyAs(out('pasted.pptx'))
    print('複製したスライドにも目印', len(find(deck.Slides(2), OLD)))
    before = state(deck.Slides(2))
    replace(deck.Slides(2), OLD, new)
    print('大きさを変えた後も同じ:', state(deck.Slides(2)) == before)
    # 6. まとまりを解除したら
    find(slide, OLD)[0].Ungroup()
    print('解除した後の目印', len(find(slide, OLD)))
finally:
    deck.Saved = True
    deck.Close()
    if app.Presentations.Count == 0:
        app.Quit()
# 7. 保存したものを開き直しても目印が残るか
from pptx import Presentation
print('保存した中の目印', [s.name for s in Presentation(out('pasted.pptx')).slides[0].shapes])
