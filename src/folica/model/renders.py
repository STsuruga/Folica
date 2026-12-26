"""グラフの最後の絵。.folica に入れて、Graphica の無い PC でも見えるようにする(PySide6 に依存しない)。"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from typing import Any
from weakref import WeakKeyDictionary

from folica.model.document import Id, Project

RenderKey = tuple[str, float, float, float | None, str | None]
Frame = tuple[float, float, float, float]

# 中身の指紋。1つ動かすたびに全部のグラフの中身を読み直すと、大きなファイルで画面が止まる
# グラフが要らなくなれば、覚えた分も自動で消える
_DIGESTS: WeakKeyDictionary[Project, str] = WeakKeyDictionary()


def project_digest(project: Project) -> str:
    if project.removed:
        return f"removed:{project.id}"  # 中身が無いので、ほかのグラフと区別できるように
    digest = _DIGESTS.get(project)
    if digest is None:
        digest = _DIGESTS[project] = hashlib.sha256(project.data).hexdigest()
    return digest


def render_key(project: Project, width: float, height: float, font_pt: float | None, font: str | None) -> RenderKey:
    """同じなら、同じ絵になるもの全部。"""
    return (project_digest(project), float(width), float(height), None if font_pt is None else float(font_pt), font)


@dataclass(frozen=True)
class KeptRender:
    """item のグラフの、最後に描けた絵。key が今のグラフと違えば、古い絵。"""

    item: Id
    key: RenderKey
    graphica: str
    frames: tuple[Frame, ...]
    notice: str | None
    image: bytes
    pdf: bytes | None = None

    def to_dict(self) -> dict[str, Any]:
        digest, width, height, font_pt, font = self.key
        return {"item": self.item, "project_sha256": digest, "width": width, "height": height, "font_pt": font_pt, "font": font,
                "graphica": self.graphica, "frames": [list(f) for f in self.frames], "notice": self.notice}

    @staticmethod
    def from_dict(raw: Any, image: bytes, pdf: bytes | None) -> KeptRender | None:
        """形が違えば None。絵はまた描けるので、図を開くのは止めない。"""
        try:
            numbers = [raw["width"], raw["height"], *(v for frame in raw["frames"] for v in frame)]
            if raw["font_pt"] is not None:
                numbers.append(raw["font_pt"])
            texts = [raw["item"], raw["project_sha256"], raw["graphica"], *(v for v in (raw["font"], raw["notice"]) if v is not None)]
            if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in numbers):
                return None
            if not all(isinstance(v, str) for v in texts) or any(len(f) != 4 for f in raw["frames"]):
                return None
            font_pt = None if raw["font_pt"] is None else float(raw["font_pt"])
            key = (raw["project_sha256"], float(raw["width"]), float(raw["height"]), font_pt, raw["font"])
            frames = tuple(tuple(float(v) for v in f) for f in raw["frames"])
            return KeptRender(raw["item"], key, raw["graphica"], frames, raw["notice"], image, pdf)  # type: ignore[arg-type]
        except (KeyError, TypeError, OverflowError):
            return None
