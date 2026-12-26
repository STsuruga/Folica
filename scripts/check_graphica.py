"""本物の Graphica とつないで、約束の見本のとおりに描けるかを確かめる。

使い方: 環境変数 FOLICA_GRAPHICA に、Graphica のソースの Graphica_project フォルダを入れて動かす。
見本は Graphica 側の docs/render_protocol/ にあるものを、そのまま使う。
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from folica.model.document import Project
from folica.render.base import RenderRequest
from folica.render.graphica import TOO_SMALL, GraphicaRenderer, render_dpi
from folica.render.locate import SOURCE_ENV, find_graphica
from folica.render.protocol import reason_for

LIMIT_S = 100


def main() -> int:
    source = os.environ.get(SOURCE_ENV)
    if not source:
        print(f"{SOURCE_ENV} に Graphica_project フォルダを入れてください。")
        return 2
    folder = Path(source) / "docs" / "render_protocol"
    examples = {e["name"]: e for e in json.loads((folder / "examples.json").read_text(encoding="utf-8"))}
    app = QApplication([])
    renderer = GraphicaRenderer(find_graphica)
    answers: dict[str, object] = {}
    renderer.rendered.connect(lambda r: answers.setdefault(r.request.item_id, r))
    renderer.failed.connect(lambda q, why: answers.setdefault(q.item_id, why))
    for name, example in examples.items():
        path = folder / example["project"]
        data = path.read_bytes() if path.is_file() else b"x"  # 無いファイルは Folica からは頼めない。壊れたものとして頼む
        wanted = example["request"]
        width, height = wanted["size_mm"]
        renderer.request(RenderRequest(name, Project(name, path.name, data), width, height, wanted.get("font_pt"), wanted.get("font")))
    end = time.monotonic() + LIMIT_S
    while len(answers) < len(examples) and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    renderer.close()

    bad = 0
    for name, example in examples.items():
        expected, answer = example["expected"], answers.get(name)
        if "error" in expected or expected.get("grows"):
            reason = TOO_SMALL if expected.get("grows") else reason_for(expected["error"])
            ok = answer == reason
        elif answer is None or isinstance(answer, str):
            ok = False
        else:
            width, height = example["request"]["size_mm"]
            image, px = QImage.fromData(answer.image), render_dpi(width, height) / 25.4
            right_size = abs(image.width() - width * px) <= 1 and abs(image.height() - height * px) <= 1
            ok = right_size and len(answer.frames) == expected["frames"] and answer.notice is None
        bad += not ok
        print("OK  " if ok else "だめ", name, "" if ok else repr(answer)[:200])
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
