"""0-C の3: 書き出したグラフを、本物の PowerPoint の中で直せるか(文字の打ち直し・大きさ・線の色・グループの拡大)。"""
import common
import os

import win32com.client

src = os.path.join(common.OUT, 'native1.pptx')
app = win32com.client.DispatchEx('PowerPoint.Application')
others = app.Presentations.Count
deck = app.Presentations.Open(src, ReadOnly=True, WithWindow=False)
try:
    group = deck.Slides(1).Shapes('01_line')
    items = list(group.GroupItems)
    texts = [i for i in items if i.HasTextFrame and i.TextFrame.HasText]
    print('文字', [(t.TextFrame.TextRange.Text, t.TextFrame.TextRange.Font.Size, t.TextFrame.TextRange.Font.Name) for t in texts])
    label = next(t for t in texts if t.TextFrame.TextRange.Text == 'Time (s)')
    label.TextFrame.TextRange.Text = 'Delay time (ms)'
    for t in texts:
        t.TextFrame.TextRange.Font.Size = 12
    for i in items:
        if not i.HasTextFrame or not i.TextFrame.HasText:
            if i.Line.Visible and i.Line.ForeColor.RGB == 0x2827D6:  # d62728
                i.Line.ForeColor.RGB = 0x00A000
                i.Line.Weight = 4
    deck.Slides(1).Export(os.path.join(common.OUT, 'edited.png'), 'PNG', 1333, 750)
    saved = os.path.join(common.OUT, 'edited.pptx')
    deck.SaveCopyAs(saved)
    print('保存できた', os.path.getsize(saved) // 1024, 'KB')
finally:
    deck.Saved = True
    deck.Close()
    if app.Presentations.Count == 0 and others == 0:
        app.Quit()
