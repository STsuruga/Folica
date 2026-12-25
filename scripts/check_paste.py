"""本物の PowerPoint に貼って確かめる(手で動かす。pytest には入れない)。

    python scripts/check_paste.py <SVG と PNG が2組あるフォルダ> <結果を書くフォルダ> [--mesh]

SVG は 80×56 mm で描いたもの。「図」には、文字を形にした「名前_path.svg」があれば、それを使う。
PowerPoint が既に動いているとき、クリップボードに戻せないものがあるときは、何もせずに終わる。
新しい空の資料だけを使い、終わったら閉じる。クリップボードは、覚えておいて最後に戻す(途中で誰かがコピーしたら、そちらを残す)。
--mesh は、2D マップのマスの数ごとに、貼る時間だけを測る。
"""

import argparse
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from statistics import median

import pythoncom
import win32clipboard
import win32com.client

from folica.model import document as dm
from folica.model.geometry import PT_TO_MM
from folica.powerpoint import shapes as shape_module
from folica.powerpoint.mark import graph_mark
from folica.powerpoint.output import copy_page
from folica.powerpoint.page_shapes import build_page

TEXT, BITMAP, REGISTERED = {1, 7, 13, 16}, {2, 8, 17}, 0xC000
GROUP, TITLE_ONLY = 6, 6
sys.stdout.reconfigure(encoding="utf-8")


def _formats() -> list[int]:
    found, kind = [], 0
    while kind := win32clipboard.EnumClipboardFormats(kind):
        found.append(kind)
    return found


@contextmanager
def borrowed_clipboard():
    """中身を覚え、終わったら戻す。中身は、どこにも表示しない。"""
    win32clipboard.OpenClipboard()
    try:
        kept = {}
        for kind in _formats():
            if kind in TEXT | BITMAP:
                kind = 13 if kind in TEXT else 8
            elif kind < REGISTERED or win32clipboard.GetClipboardFormatName(kind) in ("DataObject", "Ole Private Data"):
                raise SystemExit("クリップボードに、覚えて戻せないものが入っています。何もせずに終わります。")
            kept[kind] = win32clipboard.GetClipboardData(kind)
    finally:
        win32clipboard.CloseClipboard()
    ours: list[int] = []
    try:
        yield lambda: ours.append(win32clipboard.GetClipboardSequenceNumber())
    finally:
        if ours and win32clipboard.GetClipboardSequenceNumber() != ours[-1]:
            print("途中でほかのものがコピーされたので、クリップボードはそのままにしました")
        elif ours:
            win32clipboard.OpenClipboard()
            try:
                win32clipboard.EmptyClipboard()
                for kind, data in kept.items():
                    if data is not None:
                        win32clipboard.SetClipboardData(kind, data)
            finally:
                win32clipboard.CloseClipboard()
            print("クリップボードを元に戻しました")


@contextmanager
def empty_deck():
    if "POWERPNT" in subprocess.run(["tasklist"], capture_output=True, text=True, errors="replace").stdout.upper():
        raise SystemExit("PowerPoint が動いています。何もせずに終わります。")
    app = win32com.client.DispatchEx("PowerPoint.Application")
    deck = app.Presentations.Add(True)
    try:
        slide = deck.Slides.AddSlide(1, deck.SlideMaster.CustomLayouts(TITLE_ONLY))
        slide.Shapes(1).TextFrame.TextRange.Text = "前からあった題名"
        app.ActiveWindow.View.GotoSlide(1)
        yield app, deck, slide
    finally:
        deck.Saved = True
        deck.Close()
        if app.Presentations.Count == 0:
            app.Quit()


def pump(seconds: float = 0.5) -> None:
    end = time.time() + seconds
    while time.time() < end:
        pythoncom.PumpWaitingMessages()
        time.sleep(0.02)


def words(*paragraphs, size=9.0, align="left", color="#111111") -> dm.RichText:
    return dm.RichText(tuple(tuple(r if isinstance(r, dm.Run) else dm.Run(r) for r in p) for p in paragraphs), "Arial", size, color, align)


def gap(place: tuple, want: tuple, dx: float, dy: float) -> float:
    return max(abs(place[1] - dx - want[1]), abs(place[2] - dy - want[2]), abs(place[3] - want[3]), abs(place[4] - want[4]))


def figure() -> dm.Page:
    """180×100 mm の作り物の図。グラフ2つ、文字、四角、丸、つながった矢印、曲線、まとまり。"""
    sub = dm.Run("2", script="sub")
    inside = words(["測定 H", sub, "O"], ["step 1"], size=10)
    items = (
        dm.Graph("graph-1", "見せない名前.gra", 5, 8, 80, 56, project="p"),
        dm.Graph("graph-2", "見せない名前.gra", 95, 8, 80, 56, project="p", group="g1"),
        dm.Text("t1", "文字", 5, 2, words(["(a) 10", dm.Run("−3", script="super"), " cm"], size=10)),
        dm.Text("t2", "文字", 95, 2, words([dm.Run("(b) ", bold=True), "電流の変化"], size=10), group="g1"),
        dm.Text("t3", "文字", 140, 72, words(["真ん中の段落"], ["H", sub, "O gas"], ["三行目"], align="center", color="#D62728")),
        dm.Arrow("a1", "矢印", 0, 0, 0, 0, from_id="b1", to_id="b2"),
        dm.Box("b1", "四角", "rect", 8, 72, 34, 14, 3, "#E6EEF0", dm.Stroke("#0F4C5C", 1), inside),
        dm.Box("b2", "丸", "ellipse", 62, 82, 30, 16, 0, "#FFF3D6", dm.Stroke("#B8860B", 1.5, "dash"), words(["計算"], size=12)),
        dm.Box("b3", "四角", "rect", 62, 67, 20, 8, stroke=dm.Stroke("#111111", 1, "dot")),
        dm.Arrow("a2", "矢印", 0, 0, 0, 0, from_id="b1", to_id="b3", stroke=dm.Stroke("#D62728", 2.5), head_start=True),
        dm.Box("b4", "四角", "rect", 8, 90, 34, 6, fill="#DDDDFF"),
        dm.Arrow("a3", "矢印", 0, 0, 0, 0, from_id="b1", to_id="b4"),
        dm.Curve("c1", "曲線", ((98, 70), (108, 78), (116, 69), (128, 80), (134, 72))),
        dm.Curve("c2", "曲線", ((112, 84), (124, 84), (124, 94), (110, 95)), True, "#CDE7CD", dm.Stroke("#1F77B4", 1.5, "dash")),
        dm.Box("e1", "四角", "rect", 142, 88, 14, 8, fill="#DDDDFF", group="g2"),
        dm.Box("e2", "丸", "ellipse", 150, 90, 14, 8, fill="#FFDDDD", group="g2"),
        dm.Box("no", "隠した四角", "rect", 0, 0, 180, 100, fill="#FF0000", hidden=True),
    )
    page = dm.Page("page", "論文用", 180.0, 100.0, items=items)
    dm.validate_document(dm.Document((page,), {"p": dm.Project("p", "p.gra", b"")}))
    return page


def leaves(slide) -> list:
    found = []
    for shape in slide.Shapes:
        found += [shape.GroupItems(i + 1) for i in range(shape.GroupItems.Count)] if shape.Type == GROUP else [shape]
    return found


def state(slide) -> list[tuple]:
    return [(s.Name, *(round(v * PT_TO_MM, 2) for v in (s.Left, s.Top, s.Width, s.Height))) for s in slide.Shapes]


def expected(page: dm.Page, graphs: dict[str, bytes]) -> list[tuple]:
    """外側の図形の名前と、あるべき位置と大きさ(mm)。"""
    from pptx.oxml import parse_xml

    from folica.powerpoint.xml_parts import EMU_PER_PT, NS_A, NS_P, NS_R

    result = []
    root = parse_xml(f'<x xmlns:p="{NS_P}" xmlns:a="{NS_A}" xmlns:r="{NS_R}">{"".join(build_page(page, graphs).shapes)}</x>')
    for shape in root:
        frame = shape.xpath("./p:spPr/a:xfrm|./p:grpSpPr/a:xfrm")[0]
        off, ext = frame.find(f"{{{NS_A}}}off"), frame.find(f"{{{NS_A}}}ext")
        emu = (off.get("x"), off.get("y"), ext.get("cx"), ext.get("cy"))
        result.append((shape.xpath("./*/p:cNvPr/@name")[0], *(int(v) / EMU_PER_PT * PT_TO_MM for v in emu)))
    return result


def check_paste(folder: Path, out: Path) -> None:
    page = figure()
    names = sorted(p.stem for p in folder.glob("*.svg") if not p.stem.endswith("_path"))[:2]
    graphs = {key: (folder / f"{name}.svg").read_bytes() for key, name in zip(("graph-1", "graph-2"), names, strict=True)}
    previews = {key: (folder / f"{name}.png").read_bytes() for key, name in zip(("graph-1", "graph-2"), names, strict=True)}
    outlines = {key: folder / f"{name}_path.svg" for key, name in zip(graphs, names, strict=True)}
    drawn = {key: path.read_bytes() if path.exists() else graphs[key] for key, path in outlines.items()}
    marks = [graph_mark(key) for key in graphs]
    with borrowed_clipboard() as used, empty_deck() as (app, deck, slide):
        before = state(slide)
        start = time.perf_counter()
        outcome = copy_page(page, graphs)
        used()
        print(f"コピー {time.perf_counter() - start:.2f} 秒、{outcome.count} 個、入れられなかったもの {len(outcome.skipped)}")
        app.StartNewUndoEntry()
        start = time.perf_counter()
        app.CommandBars.ExecuteMso("Paste")  # Ctrl+V と同じ
        while slide.Shapes.Count == len(before) and time.perf_counter() - start < 20:
            pump(0.02)
        print(f"貼り付け {time.perf_counter() - start:.2f} 秒")
        pump()
        pasted = state(slide)[len(before):]
        want = expected(page, graphs)
        dx, dy = (pasted[0][i] - want[0][i] for i in (1, 2))
        gaps = [gap(p, w, dx, dy) for p, w in zip(pasted, want, strict=False)]
        same = [p[0] for p in pasted] == [w[0] for w in want]
        print(f"外側の図形 {len(pasted)} 個(書いた数 {len(want)})、名前と重ね順が同じ {same}、位置と大きさのずれは最大 {max(gaps):.3f} mm")
        print(f"ページの左上は、スライドの ({dx:.1f}, {dy:.1f}) mm に来た。題名はそのまま {state(slide)[:1] == before}")
        inner = [sum(m in s.Name for s in leaves(slide)) for m in marks]
        print("外側の名前にある目印", [sum(m in p[0] for p in pasted) for m in marks], "部品の名前にある目印", inner)
        slide.Export(str(out / "paste.png"), "PNG", 2400, 1350)
        deck.SaveCopyAs(str(out / "pasted.pptx"))
        edit(slide, out)
        for count in range(1, 40):
            if state(slide) == before:
                print(f"直した後、元に戻す {count - 1} 回で、貼る前に戻った")
                break
            app.CommandBars.ExecuteMso("Undo")
            pump(0.15)
        else:
            print("★ 貼る前に戻らなかった")
        slide.Shapes.Paste()
        pump()
        app.CommandBars.ExecuteMso("Undo")
        pump()
        print("貼ってすぐ、元に戻す 1 回で、貼る前に戻った", state(slide) == before)
        copy_page(page, drawn, as_picture=True, previews=previews)
        used()
        slide.Shapes.Paste()
        pump()
        kinds = [(s.Name, s.Type) for s in leaves(slide) if any(m in s.Name for m in marks)]
        print("図として貼った(種類 28 は SVG の図、13 はただの画像):", kinds)
        slide.Export(str(out / "picture.png"), "PNG", 2400, 1350)
        reopened = app.Presentations.Open(str(out / "pasted.pptx"), True, False, False)
        again = state(reopened.Slides(1))[len(before):]
        print("保存して開き直しても、同じ", again == pasted, "目印", [sum(m in p[0] for p in again) for m in marks])
        reopened.Close()


def corners(shape) -> tuple[float, ...]:
    return shape.Left, shape.Top, shape.Width, shape.Height


def edit(slide, out: Path) -> None:
    """貼った後に、文字・色・線を直す。箱を動かして、矢印が付いてくるかも見る。"""
    arrows = [s for s in slide.Shapes if s.Connector]
    joined = [(bool(a.ConnectorFormat.BeginConnected), bool(a.ConnectorFormat.EndConnected)) for a in arrows]
    print("矢印のつながり(始め, 終わり)", joined)
    text = next(s for s in leaves(slide) if s.HasTextFrame and s.TextFrame.HasText and s.TextFrame.TextRange.Text.startswith("(a)"))
    text.TextFrame.TextRange.Characters(1, 3).Text = "(直した)"
    box = next(s for s in slide.Shapes if s.HasTextFrame and "測定" in s.TextFrame.TextRange.Text)
    box.Fill.ForeColor.RGB = 0x66CCFF
    box.Line.Weight = 4
    curve = next(s for s in slide.Shapes if s.Name == "曲線")
    curve.Line.ForeColor.RGB = 0x0000FF
    inside = next(s for s in slide.Shapes if s.Type == GROUP).GroupItems
    label = next(inside(i + 1) for i in range(inside.Count) if inside(i + 1).HasTextFrame and inside(i + 1).TextFrame.HasText)
    label.TextFrame.TextRange.Text = "グラフの中も直した"
    places = [corners(a) for a in arrows]
    box.Top -= 12
    pump()
    moved = [any(abs(x - y) > 0.1 for x, y in zip(p, corners(a), strict=True)) for p, a in zip(places, arrows, strict=True)]
    print("箱を動かしたとき、付いてきた矢印", moved)
    slide.Export(str(out / "edited.png"), "PNG", 2400, 1350)


def mesh_svg(columns: int, rows: int) -> bytes:
    w, h = 80 / PT_TO_MM, 56 / PT_TO_MM
    cells = []
    for i in range(columns * rows):
        x, y = i % columns * w / columns, i // columns * h / rows
        color = f"#{(i * 97) % 256:02x}{(i * 57) % 256:02x}80"
        cells.append(f'<path d="M {x} {y} h {w / columns} v {h / rows} h {-w / columns} z" style="fill: {color}"/>')
    head = f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}pt" height="{h}pt" viewBox="0 0 {w} {h}">'
    return f'{head}<g id="mesh">{"".join(cells)}</g></svg>'.encode()


def check_mesh() -> None:
    shape_module.mesh_to_image = lambda drawing: drawing  # 画像にする決まりを外して、図形のまま貼る
    sizes = [(1, 10, 10), (1, 20, 10), (2, 20, 10), (1, 20, 20), (1, 40, 20)]
    with borrowed_clipboard() as used, empty_deck() as (_app, _deck, slide):
        for count, columns, rows in sizes:
            items = tuple(dm.Graph(f"graph-{i}", "g", 5 + 90 * i, 8, 80, 56, project="p") for i in range(count))
            copy_page(dm.Page("page", "p", 180.0, 100.0, items=items), {item.id: mesh_svg(columns, rows) for item in items})
            used()
            times = []
            for _ in range(4):
                start = time.perf_counter()
                pasted = slide.Shapes.Paste()
                times.append(time.perf_counter() - start)
                pump(0.1)
                pasted.Delete()
            print(f"{columns * rows} マスのグラフ {count} つ: 貼り付け {median(times[1:]):.2f} 秒(1回目 {times[0]:.2f})")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--mesh", action="store_true")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if args.mesh:
        check_mesh()
    else:
        check_paste(args.source, out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
