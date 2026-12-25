"""本物の PowerPoint で、直せる図形の見え方と直しやすさを確かめる(手で動かす。pytest には入れない)。

    python scripts/check_powerpoint.py <SVG と、同じ名前の PNG があるフォルダ> <結果を書くフォルダ>

SVG 1つを1ページにした .pptx を作り、読み取り専用・窓なしで開いて画像にし、Graphica の PNG と並べた絵を作る。
開いている資料とクリップボードには触らない。PowerPoint は、自分で起動したときだけ終了する。
"""

import argparse
import sys
import time
from pathlib import Path

import win32com.client
from PIL import Image, ImageChops, ImageDraw
from pptx import Presentation
from pptx.util import Pt

from folica.powerpoint.parts import Drawing
from folica.powerpoint.slide import add_graph
from folica.powerpoint.svg_reader import read_svg

GROUP = 6
sys.stdout.reconfigure(encoding="utf-8")


def make_deck(drawings: dict[str, Drawing], path: Path) -> None:
    deck = Presentation()
    deck.slide_width = Pt(max(d.width for d in drawings.values()))
    deck.slide_height = Pt(max(d.height for d in drawings.values()))
    for name, drawing in drawings.items():
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        for notice in add_graph(slide, drawing, name, 0, 0):
            print(f"  {name}: {notice.message}({notice.count} か所)")
    deck.save(path)


def look(path: Path, names: list[str], out: Path, width: int) -> None:
    """開いて、部品の数と大きさを調べ、画像にする。最後に、文字と線を直してみる(保存しない)。"""
    written = {name: slide.shapes[-1] for name, slide in zip(names, Presentation(path).slides, strict=True)}
    app = win32com.client.DispatchEx("PowerPoint.Application")
    others = app.Presentations.Count
    start = time.perf_counter()
    deck = app.Presentations.Open(str(path), True, False, False)  # 読み取り専用、窓なし
    print(f"PowerPoint {app.Version} で開いた({time.perf_counter() - start:.1f} 秒)")
    try:
        height = round(width * deck.PageSetup.SlideHeight / deck.PageSetup.SlideWidth)
        for index, name in enumerate(names, 1):
            slide = deck.Slides(index)
            shapes, group = slide.Shapes, slide.Shapes(1)
            expected = len(written[name].shapes)
            ok = shapes.Count == 1 and group.Type == GROUP and group.GroupItems.Count == expected
            mark = "" if ok else f"  ★ 部品の数が違う(書いた数 {expected})"
            print(f"  {name}: 部品 {group.GroupItems.Count} 個、{group.Width / 72 * 25.4:.2f}×{group.Height / 72 * 25.4:.2f} mm{mark}")
            slide.Export(str(out / f"{name}_ppt.png"), "PNG", width, height)
        edit(deck, names, out, width, height)
    finally:
        deck.Saved = True
        deck.Close()
        if others == 0 and app.Presentations.Count == 0:
            app.Quit()


def edit(deck, names: list[str], out: Path, width: int, height: int) -> None:
    slide = deck.Slides(1)
    items = [slide.Shapes(1).GroupItems(i + 1) for i in range(slide.Shapes(1).GroupItems.Count)]
    words = [i for i in items if i.HasTextFrame and i.TextFrame.HasText]
    longest = max(words, key=lambda i: len(i.TextFrame.TextRange.Text))
    longest.TextFrame.TextRange.Text = "打ち直した文字 (mV)"
    for item in words:
        item.TextFrame.TextRange.Font.Size = 12
    lines = [i for i in items if i.Line.Visible and i.Line.ForeColor.RGB not in (0, 0xFFFFFF)]
    for item in lines:
        item.Line.ForeColor.RGB = 0x2CA02C
        item.Line.Weight = 3
    slide.Export(str(out / "edited.png"), "PNG", width, height)
    print(f"直してみた: {names[0]} の文字 {len(words)} 個を 12 pt に、線 {len(lines)} 本の色と太さを変えた → edited.png")


def compare(names: list[str], source: Path, out: Path) -> None:
    """左が Graphica、中が PowerPoint、右が違いの大きい所。"""
    for name in names:
        ours = Image.open(out / f"{name}_ppt.png").convert("RGB")
        theirs = Image.open(source / f"{name}.png").convert("RGB").resize(ours.size, Image.Resampling.LANCZOS)
        gap = ImageChops.difference(ours, theirs).convert("L").point(lambda v: 255 if v > 64 else 0)
        share = sum(gap.histogram()[255:]) / (gap.width * gap.height)
        sheet = Image.new("RGB", (ours.width * 3 + 40, ours.height + 40), "white")
        for i, image in enumerate((theirs, ours, ImageChops.invert(gap).convert("RGB"))):
            sheet.paste(image, (i * (ours.width + 20), 40))
        ImageDraw.Draw(sheet).text((10, 10), f"{name}   {share:.2%}", fill="black", font_size=24)
        sheet.save(out / f"{name}_pair.png")
        print(f"  {name}: 大きく違う画素 {share:.2%}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--width", type=int, default=1181, help="比べる絵の幅(画素)")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    drawings = {p.stem: read_svg(p.read_bytes()) for p in sorted(args.source.glob("*.svg")) if p.with_suffix(".png").exists()}
    if not drawings:
        parser.error("SVG と、同じ名前の PNG の組がありません")
    path = out / "check.pptx"
    make_deck(drawings, path)
    look(path, list(drawings), out, args.width)
    compare(list(drawings), args.source, out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
