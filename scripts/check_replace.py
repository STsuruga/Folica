"""本物の PowerPoint で、スライドのグラフだけを替えて確かめる(手で動かす。pytest には入れない)。

    python scripts/check_replace.py <結果を書くフォルダ>

PowerPoint が既に動いているとき、クリップボードに戻せないものがあるときは、何もせずに終わる。
新しい空の資料だけを使い、終わったら閉じる。グラフは、ここで作る作り物。
"""

import argparse
import io
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace as changed
from pathlib import Path

import win32clipboard
from check_paste import GROUP, borrowed_clipboard, corners, empty_deck, leaves, pump, words
from PIL import Image, ImageChops

from folica.model import document as dm
from folica.model.geometry import PT_TO_MM
from folica.powerpoint import swap as swap_module
from folica.powerpoint.mark import graph_mark
from folica.powerpoint.output import PowerPointError, copy_page
from folica.powerpoint.replace import find_graphs, replace_graphs

BLANK = 7
BOX = dict(fill="#E6EEF0", stroke=dm.Stroke("#0F4C5C", 1))
failures: list[str] = []


def tell(what: str, good: bool, more: object = "") -> None:
    print(f"  {'○' if good else '★'} {what} {more}")
    if not good:
        failures.append(what)


def chart(w: float, h: float, color: str, points: list[int], label: str) -> bytes:
    """白い下地、軸、折れ線、文字だけの、作り物のグラフ。大きさは mm。"""
    w, h = w / PT_TO_MM, h / PT_TO_MM
    line = " L ".join(f"{30 + i * (w - 40) / (len(points) - 1):.2f} {h - 25 - p * (h - 40) / 10:.2f}" for i, p in enumerate(points))
    font = "font-size: 10px; font-family: 'Arial'; text-anchor: middle"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}pt" height="{h}pt" viewBox="0 0 {w} {h}">'
        f'<g id="patch_1"><path d="M 0 0 L {w} 0 L {w} {h} L 0 {h} z" style="fill: #ffffff"/></g>'
        f'<g id="axes"><path d="M 30 10 L 30 {h - 25} L {w - 10} {h - 25}" style="fill: none; stroke: #000000; stroke-width: 1"/></g>'
        f'<g id="line"><path d="M {line}" style="fill: none; stroke: {color}; stroke-width: 2"/></g>'
        f'<g id="text_1"><text style="{font}" x="{w / 2}" y="{h - 8}">{label}</text></g></svg>'
    ).encode()


def picture() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (80, 56), "white").save(out, "PNG")
    return out.getvalue()


def graph(name: str, x: float, w: float = 80, h: float = 56, group: str | None = None) -> dm.Graph:
    return dm.Graph(name, "見せない名前.gra", x, 8, w, h, project="p", group=group)


def page(*items: dm.Item) -> dm.Page:
    return dm.Page("page", "論文用", 200.0, 110.0, items=items)


OLD = {"graph-1": chart(80, 56, "#1f77b4", [1, 4, 2, 8], "old 1"), "graph-2": chart(80, 56, "#2ca02c", [3, 3, 6, 5], "old 2")}
NEW = {"graph-1": chart(80, 56, "#d62728", [9, 2, 7, 1, 5], "new 1"), "graph-2": chart(80, 56, "#9467bd", [2, 8, 2, 8], "new 2")}
BOTH = (
    graph("graph-1", 5),
    dm.Box("b1", "四角", "rect", 20, 70, 30, 12, **BOX),
    graph("graph-2", 95, group="g"),
    dm.Text("t", "文字", 95, 2, words(["(b)"], size=10), group="g"),
    dm.Box("b2", "四角", "rect", 60, 70, 30, 12, **BOX),
    dm.Arrow("a", "矢印", 0, 0, 0, 0, from_id="b1", to_id="b2"),
)
PREVIEWS = {"graph-1": picture(), "graph-2": picture()}


def others(slide, mark: str) -> list[tuple]:
    """目印のグラフの部品を除いた、全部の部品の、名前・位置・向き。替えるグラフの部品は、同じ所に1つの印だけを残す。"""
    result: list[tuple] = []
    for shape in slide.Shapes:
        inside = [shape.GroupItems(i + 1) for i in range(shape.GroupItems.Count)] if shape.Type == GROUP else [shape]
        if mark in shape.Name:
            result.append(("グラフ",))
            continue
        for leaf in inside:
            own = leaf.Name.startswith(("patch", "axes", "line", "text", "graph"))
            if mark in leaf.Name:
                result.append(("グラフ",))
            elif not (own and result and result[-1] == ("グラフ",)):
                ends = (leaf.ConnectorFormat.BeginConnected, leaf.ConnectorFormat.EndConnected) if leaf.Connector else ()
                result.append((leaf.Name, *(round(v, 1) for v in corners(leaf)), round(leaf.Rotation, 1), *ends))
    return result


def whole(slide) -> list[tuple]:
    return [(s.Id, s.Name, *(round(v, 2) for v in corners(s)), round(s.Rotation, 2)) for s in slide.Shapes] + [
        (e.Id, e.Name, *(round(v, 2) for v in corners(e))) for e in leaves(slide)
    ]


def moves(slide) -> list[tuple]:
    line = slide.TimeLine.MainSequence
    effects = [line(i + 1) for i in range(line.Count)]
    return [(e.Shape.Name, e.EffectType, e.Exit, e.Timing.TriggerType, round(e.Timing.Duration, 2)) for e in effects]


def texts(slide) -> str:
    return " ".join(s.TextFrame.TextRange.Text for s in leaves(slide) if s.HasTextFrame and s.TextFrame.HasText)


class Bench:
    def __init__(self, app, deck, used, out: Path):
        self.app, self.deck, self.used, self.out = app, deck, used, out

    def slide(self, *items: dm.Item, as_picture: bool = False):
        copy_page(page(*items), OLD, as_picture=as_picture, previews=PREVIEWS)
        self.used()
        slide = self.deck.Slides.AddSlide(self.deck.Slides.Count + 1, self.deck.SlideMaster.CustomLayouts(BLANK))
        slide.Shapes.Paste()
        self.app.ActiveWindow.View.GotoSlide(slide.SlideIndex)
        pump(0.2)
        return slide

    def shot(self, slide, name: str) -> None:
        slide.Export(str(self.out / f"{name}.png"), "PNG", 1600, 900)

    def swap(self, slide, name: str, items=BOTH, drawn=NEW, expect: int = 1, choose=None):
        """slide にある name のグラフを替え、ほかが変わっていないことを見る。"""
        mark = graph_mark(name)
        start = time.perf_counter()
        found = find_graphs(page(*items), {name}).found
        looked = time.perf_counter() - start
        targets = choose(found) if choose else [f for f in found if f.place.slide_id == slide.SlideID]
        before, order, old_moves = others(slide, mark), [s.Name for s in slide.Shapes], moves(slide)
        start = time.perf_counter()
        result = replace_graphs(page(*items), drawn, targets, previews=PREVIEWS)
        self.used()
        print(f"  探す {looked:.2f} 秒、替える {time.perf_counter() - start:.2f} 秒", [n.message for n in result.notices])
        tell(f"{expect} 個を替えた", len(result.done) == expect and not result.failed, [f.reason for f in result.failed])
        tell("周りの名前・位置・重ね順・つながり", others(slide, mark) == before)
        now = [s.Name for s in slide.Shapes]
        tell("外側の名前と順", now == order, "" if now == order else (order, now))
        tell("動き", moves(slide) == old_moves, moves(slide) or "")
        return targets, result

    def undo(self, slide, before: list[tuple], what: str = "元に戻す1回で、替える前に戻る") -> None:
        self.app.CommandBars.ExecuteMso("Undo")
        pump(0.5)
        tell(what, whole(slide) == before)


def plain(b: Bench) -> None:
    print("外側のグラフ(大きさと位置を変え、代替テキストと動きを付け、手前に丸を置いた)")
    slide = b.slide(*BOTH)
    old = next(s for s in slide.Shapes if graph_mark("graph-1") in s.Name)
    old.LockAspectRatio = 0
    old.Left, old.Top, old.Width, old.Height = 30, 200, 80 * 3.5, 56 * 3.5
    old.AlternativeText, old.Rotation = "説明の文", 15
    dot = slide.Shapes.AddShape(9, 100, 250, 40, 40)
    dot.Name = "手前の丸"
    line = slide.TimeLine.MainSequence
    line.AddEffect(dot, 10, 0, 1)
    line.AddEffect(old, 2, 0, 2).Timing.Duration = 1.25
    line.AddEffect(slide.Shapes("四角"), 10, 0, 1)
    line.AddEffect(old, 10, 0, 3).Exit = True
    before, frame = whole(slide), (*corners(old), old.Rotation)
    b.shot(slide, "plain_before")
    b.swap(slide, "graph-1")
    b.shot(slide, "plain_after")
    new = next(s for s in slide.Shapes if graph_mark("graph-1") in s.Name)
    gap = max(abs(x - y) for x, y in zip(frame, (*corners(new), new.Rotation), strict=True))
    tell("位置・大きさ・向き", gap < 0.05, f"ずれ {gap * PT_TO_MM:.3f} mm")
    tell("代替テキストと中身", new.AlternativeText == "説明の文" and "new 1" in texts(slide) and "old 2" in texts(slide))
    b.undo(slide, before)


def other_shape(b: Bench) -> None:
    print("縦横の比が違うグラフ、回して裏返したもの、図形を押すと始まる動き")
    slide = b.slide(*BOTH)
    old = next(s for s in slide.Shapes if graph_mark("graph-1") in s.Name)
    old.Flip(0)
    left, top, width, _ = corners(old)
    press = slide.TimeLine.InteractiveSequences.Add()
    press.AddTriggerEffect(old, 10, 4, slide.Shapes("四角"))
    items = (changed(BOTH[0], w=100, h=40), *BOTH[1:])
    drawn = {**NEW, "graph-1": chart(100, 40, "#d62728", [1, 9, 3], "wide")}
    targets, result = b.swap(slide, "graph-1", items, drawn)
    print("  替える前の知らせ", targets[0].warnings)
    new = next(s for s in slide.Shapes if graph_mark("graph-1") in s.Name)
    good = max(abs(x - y) for x, y in zip(corners(new), (left, top, width, width * 0.4), strict=True)) < 0.1
    tell("左上と幅が同じで、ゆがまない。裏返しも同じ", good and bool(new.HorizontalFlip))
    tell("動きが増えていない", slide.TimeLine.MainSequence.Count == 0)


def grouped(b: Bench) -> None:
    print("まとまりの中(Folica のまとまりを、手でもう1段まとめ、外から矢印をつなぎ、動きを付けた)")
    slide = b.slide(*BOTH)
    for name in ("札", "外の箱"):
        slide.Shapes.AddShape(1, 400 if name == "札" else 100, 420, 60, 30).Name = name
    inner = next(s for s in slide.Shapes if s.Name == "まとまり")
    inner.AlternativeText = "中のまとまり"
    outer = slide.Shapes.Range(["まとまり", "札"]).Group()
    outer.Name, outer.AlternativeText = "外のまとまり", "外の説明"
    outer.ZOrder(1)  # いちばん奥へ
    joint = slide.Shapes.AddConnector(1, 0, 0, 5, 5)
    joint.Name = "外からの矢印"
    joint.ConnectorFormat.BeginConnect(slide.Shapes("外の箱"), 1)
    joint.ConnectorFormat.EndConnect(next(e for e in leaves(slide) if e.Name == "札"), 2)
    slide.TimeLine.MainSequence.AddEffect(outer, 10)
    outer.Width, outer.Left = outer.Width * 1.1, 50
    before = whole(slide)
    b.shot(slide, "group_before")
    b.swap(slide, "graph-2")
    b.shot(slide, "group_after")
    tell("代替テキストと中身", slide.Shapes("外のまとまり").AlternativeText == "外の説明" and "new 2" in texts(slide))
    b.undo(slide, before)
    outer = slide.Shapes("外のまとまり")
    outer.Rotation = 10
    before = whole(slide)
    found = [f for f in find_graphs(page(*BOTH), {"graph-2"}).found if f.place.slide_id == slide.SlideID]
    result = replace_graphs(page(*BOTH), NEW, found, previews=PREVIEWS)
    b.used()
    reasons = [f.reason for f in result.failed]
    tell("回したまとまりは、理由を返して何も変えない", not result.done and whole(slide) == before, reasons)


def pictures(b: Bench) -> None:
    print("「図」で貼ったもの(矢印をつなぎ、リンクを付けた。まとまりの中のものも)")
    slide = b.slide(*BOTH, as_picture=True)
    old = next(s for s in slide.Shapes if graph_mark("graph-1") in s.Name)
    old.ActionSettings(1).Hyperlink.Address = "https://example.com/a"
    joint = slide.Shapes.AddConnector(1, 0, 0, 5, 5)
    joint.Name = "図への矢印"
    joint.ConnectorFormat.BeginConnect(slide.Shapes("四角"), 1)
    joint.ConnectorFormat.EndConnect(old, 3)
    before = whole(slide)
    b.swap(slide, "graph-1")
    new = next(s for s in slide.Shapes if graph_mark("graph-1") in s.Name)
    linked = new.ActionSettings(1).Hyperlink.Address
    joined = joint.ConnectorFormat.EndConnectedShape.Id == new.Id
    tell("SVG の図のまま。リンクとつながりが残る", new.Type == 28 and "example" in linked and joined)
    b.undo(slide, before)
    b.swap(slide, "graph-2")
    b.shot(slide, "picture_after")
    tell("まとまりの中でも図のまま", [e.Type for e in leaves(slide) if graph_mark("graph-2") in e.Name] == [28])


def twins(b: Bench) -> None:
    print("同じ目印が2枚のスライドにある(スライドを写した)")
    first = b.slide(*BOTH)
    second = first.Duplicate()(1)
    ids = (first.SlideID, second.SlideID)
    before = whole(first), whole(second)
    b.swap(second, "graph-1")
    tell("選んでいないスライドは、そのまま", whole(first) == before[0])
    b.app.ActiveWindow.View.GotoSlide(second.SlideIndex)
    b.undo(second, before[1])
    b.swap(second, "graph-1", expect=2, choose=lambda found: [f for f in found if f.place.slide_id in ids])
    b.app.CommandBars.ExecuteMso("Undo")
    pump(0.5)
    tell("2枚とも替えても、元に戻す1回で戻る", (whole(first), whole(second)) == before)


def failing(b: Bench) -> None:
    print("途中の、どこで失敗しても元のまま")
    slide = b.slide(*BOTH)
    outer = next(s for s in slide.Shapes if s.Name == "まとまり")
    slide.TimeLine.MainSequence.AddEffect(outer, 10)
    before, old_moves = whole(slide), moves(slide)
    steps = ["_settle", "_put_above", "_copy_moves", "_rejoin", "_rebuild", "_paste"]
    for name in ("graph-1", "graph-2"):
        targets = [f for f in find_graphs(page(*BOTH), {name}).found if f.place.slide_id == slide.SlideID]
        for step in steps:
            real = getattr(swap_module._Swap, step)

            def broken(self, *args, real=real):
                real(self, *args)
                raise PowerPointError("わざと失敗")

            setattr(swap_module._Swap, step, broken)
            try:
                result = replace_graphs(page(*BOTH), NEW, targets)
            finally:
                setattr(swap_module._Swap, step, real)
            b.used()
            reached = bool(result.failed)
            same = whole(slide) == before and moves(slide) == old_moves
            if reached:
                tell(f"{name} {step} の後で失敗", same, result.failed[0].reason)
            else:
                b.app.CommandBars.ExecuteMso("Undo")
                pump(0.4)
                tell(f"{name} は {step} を通らない。元に戻した", whole(slide) == before)


def reopened(b: Bench) -> None:
    print("保存して開き直した資料、読み取り専用、保護された表示")
    path = b.out / "again.pptx"
    b.deck.SaveCopyAs(str(path))
    deck = b.app.Presentations.Open(str(path), False, False, True)
    slide = deck.Slides(2)
    try:
        b.app.ActiveWindow.View.GotoSlide(2)
        for name in ("graph-1", "graph-2"):
            mark = graph_mark(name)
            before = others(slide, mark)
            found = [f for f in find_graphs(page(*BOTH), {name}).found if f.deck_name == "again.pptx" and f.slide_number == 2]
            result = replace_graphs(page(*BOTH), NEW, found, previews=PREVIEWS)
            b.used()
            tell(f"{name} を替えた", len(result.done) == 1 and others(slide, mark) == before, [f.reason for f in result.failed])
        tell("保存はしていない", not deck.Saved)
    finally:
        deck.Saved = True
        deck.Close()
    deck = b.app.Presentations.Open(str(path), True, False, False)
    try:
        found = [f for f in find_graphs(page(*BOTH)).found if f.deck_name == "again.pptx"]
        tell("読み取り専用は、理由が付く", bool(found) and all(f.blocked for f in found), found[0].blocked)
    finally:
        deck.Close()
    guarded = b.app.ProtectedViewWindows.Open(str(path))
    pump(1)
    tell("保護された表示は、知らせが出る", any("保護" in n for n in find_graphs(page(*BOTH)).notices))
    guarded.Close()


def spilling(b: Bench) -> None:
    print("下地が無く、文字が枠の外へ出るグラフを、3回続けて替える(少しずつずれないか)")
    label = b">a very long label that goes far out of the graph on both sides<"
    bare = OLD["graph-1"].replace(b"fill: #ffffff", b"fill: none").replace(b">old 1<", label)
    drawn = dict.fromkeys(NEW, bare)
    copy_page(page(*BOTH), drawn)
    b.used()
    slide = b.deck.Slides.AddSlide(b.deck.Slides.Count + 1, b.deck.SlideMaster.CustomLayouts(BLANK))
    slide.Shapes.Paste()
    turned = next(s for s in slide.Shapes if graph_mark("graph-1") in s.Name)
    turned.Rotation, turned.LockAspectRatio = 20, True
    turned.Width = turned.Width * 1.2
    turned.Flip(1)
    first = others(slide, "無い")
    for name in ("graph-1", "graph-2"):
        for _ in range(3):
            targets, result = b.swap(slide, name, drawn=drawn)
            print("  縦横の比の知らせ", [n.message for n in result.notices if "比" in n.message])
    gaps = [abs(x - y) for p, q in zip(first, others(slide, "無い"), strict=True) for x, y in zip(p[1:5], q[1:5], strict=True)]
    tell("3回替えても、部品の位置が同じ", max(gaps) < 0.3, f"ずれ {max(gaps) * PT_TO_MM:.2f} mm")


def same_picture(b: Bench) -> None:
    print("同じ絵に替えると、画面が変わらないか(影・グラデーション・画像・飾った文字を、一緒にまとめた)")
    slide = b.slide(*BOTH)
    fancy = slide.Shapes.AddShape(5, 330, 330, 90, 50)
    fancy.Name = "飾った箱"
    fancy.Fill.TwoColorGradient(1, 1)
    fancy.Shadow.Visible = True
    fancy.TextFrame.TextRange.Text = "太字と下線\n二行目"
    fancy.TextFrame.TextRange.Characters(1, 2).Font.Bold = True
    fancy.TextFrame.TextRange.Paragraphs(2).ParagraphFormat.Bullet.Visible = True
    fancy.TextFrame.TextRange.Characters(4, 2).ActionSettings(1).Hyperlink.Address = "https://example.com/b"
    path = b.out / "tile.png"
    Image.linear_gradient("L").save(path)
    slide.Shapes.AddPicture(str(path), False, True, 430, 330, 50, 40).Name = "画像"
    soft = slide.Shapes.AddShape(9, 490, 330, 50, 40)
    soft.Rotation = 25  # 名前は、PowerPoint が付けたまま
    soft.SoftEdge.Type = 3
    group = slide.Shapes.Range(["まとまり", "飾った箱", "画像", soft.Name]).Group()
    group.LockAspectRatio = True
    group.Width = group.Width * 1.15
    turned = next(s for s in slide.Shapes if graph_mark("graph-1") in s.Name)
    turned.Rotation = 33
    turned.Flip(1)
    b.shot(slide, "same_before")
    for name in ("graph-1", "graph-2"):
        b.swap(slide, name, drawn=OLD)
    b.shot(slide, "same_after")
    pictures_ = [Image.open(b.out / f"same_{when}.png").convert("L") for when in ("before", "after")]
    worst = ImageChops.difference(*pictures_).getextrema()[1]
    tell("画面が同じ", worst <= 2, f"いちばん違う点の差 {worst}/255")
    link = next(e for e in leaves(slide) if e.Name == "飾った箱").TextFrame.TextRange.Characters(4, 2).ActionSettings(1).Hyperlink.Address
    tell("まとまりの中の、文字のリンクが残る", "example" in link)


def heavy(b: Bench) -> None:
    print("部品が多いグラフと、スライドの多い資料")
    dot = b'<g id="line_%d"><path d="M %d %d h 3 v 3 h -3 z" style="fill: #1f77b4"/></g>'
    dots = b"".join(dot % (i, 32 + i % 30 * 6, 12 + i // 30 * 6) for i in range(500))
    drawn = {name: data.replace(b"</svg>", dots + b"</svg>") for name, data in NEW.items()}
    slide = b.slide(*BOTH)
    for name in ("graph-1", "graph-2"):
        for _ in range(2):  # 2回目は、多いものから多いものへ
            b.swap(slide, name, drawn=drawn)
    for i in range(30):
        more = b.deck.Slides.AddSlide(b.deck.Slides.Count + 1, b.deck.SlideMaster.CustomLayouts(BLANK))
        for k in range(20):
            more.Shapes.AddShape(1, 10 + 20 * k, 10 + i, 10, 10)
    start = time.perf_counter()
    count = len(find_graphs(page(*BOTH)).found)
    print(f"  スライド {b.deck.Slides.Count} 枚から {count} 個を探した: {time.perf_counter() - start:.2f} 秒")


def from_behind(b: Bench) -> None:
    print("裏のスレッドから呼ぶ。スライドショーの途中")
    slide = b.slide(*BOTH)
    mark = graph_mark("graph-1")
    before, slide_id = others(slide, mark), slide.SlideID

    def work():
        found = [f for f in find_graphs(page(*BOTH), {"graph-1"}).found if f.place.slide_id == slide_id]
        return replace_graphs(page(*BOTH), NEW, found)

    with ThreadPoolExecutor(1) as pool:
        waiting = pool.submit(work)
        while not waiting.done():
            pump(0.05)
    b.used()
    tell("替えられた", len(waiting.result().done) == 1 and others(slide, mark) == before, waiting.result().failed)
    win32clipboard.OpenClipboard()
    win32clipboard.EmptyClipboard()
    win32clipboard.SetClipboardData(13, "前にコピーした文字")
    win32clipboard.CloseClipboard()
    result = work()
    win32clipboard.OpenClipboard()
    text = win32clipboard.GetClipboardData(13)
    win32clipboard.CloseClipboard()
    b.used()
    tell("前にコピーした文字が戻る", len(result.done) == 1 and text == "前にコピーした文字" and not result.notices)
    found = find_graphs(page(*BOTH)).found
    settings = b.deck.SlideShowSettings
    settings.ShowType = 2  # 窓の中で
    show = settings.Run()
    pump(1)
    now = whole(slide)
    result = replace_graphs(page(*BOTH), NEW, found, previews=PREVIEWS)
    b.used()
    blocked = all(f.blocked for f in find_graphs(page(*BOTH)).found)
    show.View.Exit()
    pump(0.5)
    tell("スライドショーの途中は、理由を返して何も変えない", blocked and not result.done and whole(slide) == now, result.failed[0].reason)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("out", type=Path)
    parser.add_argument("only", nargs="*")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    try:
        find_graphs(page(*BOTH))
    except PowerPointError as e:
        print("動いていないとき:", e)
    every = (plain, other_shape, grouped, pictures, twins, failing, reopened, spilling, same_picture, heavy, from_behind)
    checks = {f.__name__: f for f in every}
    with borrowed_clipboard() as used, empty_deck() as (app, deck, _slide):
        for name in args.only or checks:
            start = time.perf_counter()
            checks[name](Bench(app, deck, used, out))
            print(f"  ({time.perf_counter() - start:.0f} 秒)")
    print("だめだったもの:", failures or "なし")
    return bool(failures)


if __name__ == "__main__":
    sys.exit(main())
