"""scripts/make_sample.py が決まった見本 Document を安全に生成・保存できることを検証する。"""

from __future__ import annotations

import importlib.util
from pathlib import Path

from folica.model.document import Arrow, Box, Curve, Graph, Text, validate_document
from folica.model.richtext import plain_text
from folica.model.storage import load_document

ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = ROOT / "scripts" / "make_sample.py"


def _load_script_module():
    spec = importlib.util.spec_from_file_location("folica_make_sample", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_make_sample_document_contents_determinism_and_roundtrip(tmp_path: Path) -> None:
    mod = _load_script_module()
    doc1 = mod.build_sample_document()
    doc2 = mod.build_sample_document()
    assert doc1 == doc2
    validate_document(doc1)
    graphs = [path.read_bytes() for path in (ROOT / "samples" / "graphs").glob("*.gra")]

    # 論文用(180×100 mm)とスライド用の 2 ページ
    assert len(doc1.pages) == 2
    paper, slide = doc1.pages
    assert paper.kind == "paper" and (paper.width, paper.height) == (180.0, 100.0)
    assert slide.kind == "slide" and slide.width > 200.0

    # 論文用: グラフ 2 つ、(a)(b)、箱とつながった矢印の流れ図、曲線、上付き・下付き文字
    paper_graphs = [i for i in paper.items if isinstance(i, Graph)]
    paper_nums = [i for i in paper.items if isinstance(i, Text) and i.number]
    paper_boxes = [i for i in paper.items if isinstance(i, Box)]
    paper_connected_arrows = [i for i in paper.items if isinstance(i, Arrow) and i.from_id and i.to_id]
    paper_curves = [i for i in paper.items if isinstance(i, Curve)]
    paper_scripts = {
        run.script
        for i in paper.items
        if isinstance(i, Text)
        for para in i.text.paragraphs
        for run in para
    }
    assert len(paper_graphs) == 2
    assert [plain_text(n.text) for n in paper_nums] == ["(a)", "(b)"]
    assert len(paper_boxes) >= 3
    assert len(paper_connected_arrows) >= 2
    assert len(paper_curves) >= 1
    assert {"super", "sub"} <= paper_scripts

    # スライド用: グラフとバンド図(まとまりの曲線＋下付き文字)
    slide_graphs = [i for i in slide.items if isinstance(i, Graph)]
    slide_curves = [i for i in slide.items if isinstance(i, Curve)]
    slide_sub_texts = [
        i for i in slide.items
        if isinstance(i, Text) and any(r.script == "sub" for p in i.text.paragraphs for r in p)
    ]
    assert len(slide_graphs) >= 1
    assert len(slide_curves) >= 2
    assert len(slide_sub_texts) >= 2
    assert len({i.group for i in slide_curves if i.group is not None}) == 1

    # グラフ中身は作り物の短いバイト列、PC のパスは含まない
    assert doc1.projects
    for proj in doc1.projects.values():
        assert proj.data in graphs, "計算で作ったグラフだけを使う"
    script_text = SCRIPT_PATH.read_text(encoding="utf-8")
    assert "C:\\" not in script_text and "D:\\" not in script_text and "Users" not in script_text

    # 一時フォルダへ保存し、load_document で完全に一致して読み直せる(samples/first.folica には触らない)
    out = tmp_path / "first.folica"
    saved = mod.make_sample(out)
    assert saved == out and out.is_file()
    assert load_document(out) == doc1
