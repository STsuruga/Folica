"""描く役(Graphica)との約束。1行に1つの JSON。ここでは Qt を使わない。"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

PROTOCOL_MAJOR = 1
WORKER_FLAG = "--render-worker"
TOKEN_ENV = "GRAPHICA_RENDER_TOKEN"
FEATURE_FONT = "render.font"  # 文字の大きさと書体を指定して描ける
SIZE_TOLERANCE_MM = 0.1

Frame = tuple[float, float, float, float]


class ProtocolError(ValueError):
    """約束と違う返事。"""


@dataclass(frozen=True)
class Hello:
    major: int
    token: str
    features: frozenset[str]
    graphica: str = ""


@dataclass(frozen=True)
class Rendered:
    id: int
    output: str
    size_mm: tuple[float, float]
    frames_mm: tuple[Frame, ...]
    warnings: tuple[str, ...] = ()  # code だけ


@dataclass(frozen=True)
class WorkerError:
    id: int
    code: str


Message = Hello | Rendered | WorkerError


def render_line(
    job_id: int, project: str, size_mm: tuple[float, float], outputs: Mapping[str, str], *,
    dpi: int, font_pt: float | None, font: str | None, svg_as_shapes: bool = False,
) -> bytes:
    job: dict[str, Any] = {
        "type": "render", "id": job_id, "project": project, "size_mm": list(size_mm), "dpi": dpi,
        "outputs": dict(outputs), "transparent": True,
    }
    if font_pt is not None:
        job["font_pt"] = font_pt
    if font is not None:
        job["font"] = font
    if "svg" in outputs:
        # 枠の外は Folica が切る。Graphica に切らせると、端の点が欠け、点の多い図で遅くなる
        job["svg_text_as_path"], job["crop_outside_frame"] = svg_as_shapes, False
    return (json.dumps(job, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")


def _whole(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ProtocolError(f"{name} が整数ではありません")
    return value


def _numbers(value: Any, count: int, name: str) -> tuple[float, ...]:
    if not isinstance(value, list) or len(value) != count:
        raise ProtocolError(f"{name} の数が違います")
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in value):
        raise ProtocolError(f"{name} に数でないものがあります")
    return tuple(float(v) for v in value)


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str):
        raise ProtocolError(f"{name} が文字ではありません")
    return value


def parse_line(line: bytes) -> Message | None:
    """1行を読む。知らない種類は None(約束の小さい番号が新しい相手でも、つなげるように)。"""
    try:
        raw = json.loads(line)
    except (ValueError, RecursionError) as exc:
        raise ProtocolError("JSON として読めません") from exc
    if not isinstance(raw, dict):
        raise ProtocolError("形が違います")
    kind = raw.get("type")
    if kind == "hello":
        version = raw.get("protocol")
        if not isinstance(version, list) or not version:
            raise ProtocolError("約束の番号がありません")
        features = raw.get("features", [])
        if not isinstance(features, list):
            raise ProtocolError("features の形が違います")
        names = frozenset(f for f in features if isinstance(f, str))
        return Hello(_whole(version[0], "protocol"), _text(raw.get("token"), "token"), names, _text(raw.get("graphica", ""), "graphica"))
    if kind == "rendered":
        frames = raw.get("frames_mm")
        if not isinstance(frames, list):
            raise ProtocolError("frames_mm がありません")
        width, height = _numbers(raw.get("size_mm"), 2, "size_mm")
        parsed = tuple(_numbers(f, 4, "frames_mm") for f in frames)
        warnings = raw.get("warnings", [])
        if not isinstance(warnings, list):
            raise ProtocolError("warnings の形が違います")
        codes = tuple(w["code"] for w in warnings if isinstance(w, dict) and isinstance(w.get("code"), str))
        job_id, output = _whole(raw.get("id"), "id"), _text(raw.get("output"), "output")
        return Rendered(job_id, output, (width, height), parsed, codes)  # type: ignore[arg-type]
    if kind == "error":
        return WorkerError(_whole(raw.get("id"), "id"), _text(raw.get("code"), "code"))
    return None


_REASONS = {
    "project_too_new": "このグラフは、今の Graphica より新しい版で作られています。Graphica を新しくしてください。",
    "project_broken": "グラフのファイルを読めませんでした。Graphica で開けるか確かめてください。",
    "plugin_missing": "このグラフに要るプラグインが、Graphica に入っていません。Graphica にプラグインを入れてください。",
    "font_missing": "選んだ書体が、この PC にありません。別の書体を選んでください。",
}

_NOTICES = {
    "layout_not_fitted": "グラフが小さいので、文字が重なったり切れたりしているかもしれません。",
    "glyph_missing": "書体に無い文字があり、□ で出ています。",
    "annotation_not_drawn": "描けなかった注釈があります。Graphica で確かめてください。",
    "map_without_data": "2D マップにするデータがありません。Graphica で確かめてください。",
    "single_color": "値で色分けできず、1色で描いています。Graphica で確かめてください。",
    "not_smoothed": "なめらかな線にできず、点を直線で結んでいます。Graphica で確かめてください。",
}


def reason_for(code: str) -> str:
    return _REASONS.get(code, "Graphica がグラフを描けませんでした。Graphica で開けるか確かめてください。")


def notice_for(codes: tuple[str, ...]) -> str | None:
    """絵は出たが、知らせること。知らない種類も、黙って捨てない。"""
    unknown = "Graphica から知らせがあります。Graphica で開いて確かめてください。"
    return "\n".join(dict.fromkeys(_NOTICES.get(code, unknown) for code in codes)) or None
