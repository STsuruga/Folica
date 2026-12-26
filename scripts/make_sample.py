"""見本ファイル samples/first.folica を生成するスクリプト。

論文用(180×100 mm)とスライド用(338.7×190.5 mm)の 2 ページを作り、
model.storage.save_document で安全に保存する。
"""

from __future__ import annotations

from pathlib import Path

from folica.model.document import (
    Arrow,
    Box,
    Curve,
    Document,
    Graph,
    Page,
    Project,
    RichText,
    Run,
    Stroke,
    Text,
    validate_document,
)
from folica.model.storage import save_document

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "samples" / "first.folica"
GRAPHS = ROOT / "samples" / "graphs"  # 計算で作った、作り物のグラフ(Graphica の見本と同じもの)

_BOX_FILL = "#E6EEF0"
_BOX_STROKE = Stroke(color="#0F4C5C", width_pt=1.0, dash="solid")
_ARROW_STROKE = Stroke(color="#333333", width_pt=1.2, dash="solid")


def _plain_text(content: str, size_pt: float, *, bold: bool = False, align: str = "left") -> RichText:
    return RichText(
        paragraphs=((Run(text=content, bold=bold),),),
        font="Arial",
        size_pt=size_pt,
        color="#111111",
        align=align,  # type: ignore[arg-type]
    )


def _flow_box(item_id: str, x: float, label: str) -> Box:
    return Box(
        id=item_id,
        name=f"箱 {label}",
        kind="rect",
        x=x,
        y=82.0,
        w=32.0,
        h=12.0,
        radius=1.5,
        fill=_BOX_FILL,
        stroke=_BOX_STROKE,
        text=_plain_text(label, 8.0, align="center"),
    )


def _sub_label(item_id: str, x: float, y: float, base: str, sub: str, size_pt: float, *, group: str | None = None) -> Text:
    return Text(
        id=item_id,
        name="文字",
        x=x,
        y=y,
        text=RichText(
            paragraphs=((Run(text=base), Run(text=sub, script="sub")),),
            font="Arial",
            size_pt=size_pt,
            color="#111111",
            align="left",
        ),
        group=group,
    )


def build_sample_document() -> Document:
    """何度呼び出しても完全に同じ内容・同じ ID の見本 Document を返す。"""
    projects = {
        "proj_a": Project(id="proj_a", file_name="吸光度.gra", data=(GRAPHS / "japanese_math.gra").read_bytes()),
        "proj_b": Project(id="proj_b", file_name="電流電圧.gra", data=(GRAPHS / "line.gra").read_bytes()),
    }

    paper_items = (
        Graph(id="g_paper_a", name="吸光度", x=2.0, y=7.0, w=86.0, h=68.0, project="proj_a", font_pt=8.0, font="Arial"),
        Graph(id="g_paper_b", name="電流電圧", x=94.0, y=10.0, w=82.0, h=65.0, project="proj_b", font_pt=8.0, font="Arial"),
        _flow_box("b_flow_1", 8.0, "試料"),
        _flow_box("b_flow_2", 52.0, "加熱"),
        _flow_box("b_flow_3", 96.0, "測定"),
        _flow_box("b_flow_4", 140.0, "解析"),
        Arrow(
            id="ar_flow_1", name="矢印", x1=40.0, y1=88.0, x2=52.0, y2=88.0,
            from_id="b_flow_1", to_id="b_flow_2", stroke=_ARROW_STROKE,
        ),
        Arrow(
            id="ar_flow_2", name="矢印", x1=84.0, y1=88.0, x2=96.0, y2=88.0,
            from_id="b_flow_2", to_id="b_flow_3", stroke=_ARROW_STROKE,
        ),
        Arrow(
            id="ar_flow_3", name="矢印", x1=128.0, y1=88.0, x2=140.0, y2=88.0,
            from_id="b_flow_3", to_id="b_flow_4", stroke=_ARROW_STROKE,
        ),
        Curve(
            id="c_paper_env",
            name="包絡曲線",
            points=((24.0, 56.0), (42.0, 22.0), (64.0, 50.0)),
            closed=False,
            fill=None,
            stroke=Stroke(color="#D62728", width_pt=1.2, dash="dash"),
        ),
        Text(
            id="t_paper_peak",
            name="文字",
            x=56.0,
            y=13.0,
            text=RichText(
                paragraphs=((
                    Run(text="λ"),
                    Run(text="max", script="sub"),
                    Run(text=" (cm"),
                    Run(text="−1", script="super"),
                    Run(text=")"),
                ),),
                font="Arial",
                size_pt=8.0,
                color="#111111",
                align="left",
            ),
        ),
        Arrow(
            id="ar_paper_peak",
            name="矢印",
            x1=55.0,
            y1=16.0,
            x2=44.0,
            y2=22.0,
            stroke=Stroke(color="#333333", width_pt=1.0, dash="solid"),
        ),
        Text(id="n_paper_a", name="番号", x=3.0, y=2.5, text=_plain_text("(a)", 10.0, bold=True), number=True),
        Text(id="n_paper_b", name="番号", x=95.0, y=5.5, text=_plain_text("(b)", 10.0, bold=True), number=True),
    )

    band_group = "grp_band"
    slide_items = (
        Graph(id="g_slide_a", name="吸光度", x=14.0, y=48.0, w=180.0, h=126.0, project="proj_a", font_pt=18.0, font="Arial"),
        Curve(
            id="c_band_cb",
            name="伝導帯",
            points=((212.0, 96.0), (236.0, 96.0), (256.0, 82.0), (276.0, 103.0), (304.0, 102.0)),
            closed=False,
            fill=None,
            stroke=Stroke(color="#1F77B4", width_pt=1.5, dash="solid"),
            group=band_group,
        ),
        Curve(
            id="c_band_vb",
            name="価電子帯",
            points=((212.0, 140.0), (236.0, 140.0), (256.0, 126.0), (276.0, 148.0), (304.0, 147.0)),
            closed=False,
            fill=None,
            stroke=Stroke(color="#D62728", width_pt=1.5, dash="solid"),
            group=band_group,
        ),
        Curve(
            id="c_band_ef",
            name="フェルミ準位",
            points=((212.0, 118.0), (304.0, 118.0)),
            closed=False,
            fill=None,
            stroke=Stroke(color="#555555", width_pt=1.0, dash="dash"),
            group=band_group,
        ),
        _sub_label("t_band_ec", 306.0, 97.0, "E", "C", 18.0, group=band_group),
        _sub_label("t_band_ef", 306.0, 114.0, "E", "F", 18.0, group=band_group),
        _sub_label("t_band_ev", 306.0, 142.0, "E", "V", 18.0, group=band_group),
    )

    pages = (
        Page(id="page_paper", name="論文用", width=180.0, height=100.0, kind="paper", items=paper_items),
        Page(id="page_slide", name="スライド用", width=338.7, height=190.5, kind="slide", items=slide_items),
    )
    doc = Document(pages=pages, projects=projects)
    validate_document(doc)
    return doc


def make_sample(output: Path | None = None) -> Path:
    """見本 Document を指定パス(既定は samples/first.folica)へ保存してそのパスを返す。"""
    target = DEFAULT_OUTPUT if output is None else Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    save_document(build_sample_document(), target)
    return target


def main() -> int:
    saved = make_sample()
    print(f"見本ファイルを作成しました: {saved.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
