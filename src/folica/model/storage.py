"""Folica 文書(.fol)の安全な読み書き(PySide6 に依存しない)。"""

from __future__ import annotations

import json
import math
import os
import re
import tempfile
import zipfile
import zlib
from collections.abc import Sequence
from dataclasses import astuple
from pathlib import Path
from typing import Any

from folica import __version__
from folica.model import document as dm
from folica.model.renders import KeptRender

FORMAT_VERSION = 9  # 2 は、グラフの最後の絵(renders/)が入ったもの。3 は、データを抜いたグラフがあるもの。
# 4 は、同期を切ったグラフがあるもの。5 は、画像があるもの。6 は、シートが2枚以上のタブがあるもの。
# 7 は、図形の細かい見た目、8 は、方向線のある曲線、9 は、余白があるもの。書くときは、要る番号だけを使う
SUFFIX = ".fol"
SUFFIXES = (SUFFIX, ".folica")  # 前の拡張子のファイルも、同じ中身。名前は勝手に変えない
MAX_UNCOMPRESSED_BYTES = 2 * 1024 * 1024 * 1024  # 2 GB
_READ_CHUNK_SIZE = 1024 * 1024
_META_ENTRY, _PROJECTS_PREFIX, _PROJECT_SUFFIX = "folica.json", "projects/", ".gra"
_IMAGE_ENTRY = re.compile(r"images/[0-9]{1,6}")
_RENDER_ENTRY = re.compile(r"renders/[0-9]{1,6}\.(png|pdf)")
_CORRUPT_HINT = "ファイルが壊れていないか確認してください。"


class StorageError(Exception):
    """保存・読み込みに失敗したときの例外(平易な日本語メッセージを持つ)。"""


def _reject_constant(token: str) -> Any:
    raise StorageError(f"ファイル内に不正な数値（{token}）が含まれています。{_CORRUPT_HINT}")


def _require_key(obj: dict[str, Any], key: str, label: str) -> Any:
    if key not in obj:
        raise StorageError(f"ファイル内の{label}に必要な項目「{key}」がありません。{_CORRUPT_HINT}")
    return obj[key]


def _as_dict(value: object, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise StorageError(f"ファイル内の{label}の形が不正です。{_CORRUPT_HINT}")
    return value


def _as_list(value: object, label: str) -> list[Any]:
    if not isinstance(value, list):
        raise StorageError(f"ファイル内の{label}の一覧が不正です。{_CORRUPT_HINT}")
    return value


def _as_str(value: object, label: str) -> str:
    if not isinstance(value, str):
        raise StorageError(f"ファイル内の{label}が文字ではありません。{_CORRUPT_HINT}")
    return value


def _as_float(value: object, label: str) -> float:
    if not isinstance(value, bool) and isinstance(value, (int, float)):
        try:
            number = float(value)
        except OverflowError:
            number = math.inf
        if math.isfinite(number):
            return number
    raise StorageError(f"ファイル内の{label}が有効な数値ではありません。{_CORRUPT_HINT}")


def _as_bool(value: object, label: str) -> bool:
    if not isinstance(value, bool):
        raise StorageError(f"ファイル内の{label}がはい・いいえの値ではありません。{_CORRUPT_HINT}")
    return value


def _as_int(value: object, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise StorageError(f"ファイル内の{label}が整数ではありません。{_CORRUPT_HINT}")
    return value


def _req_str(obj: dict[str, Any], key: str, label: str, desc: str) -> str:
    return _as_str(_require_key(obj, key, label), f"{label}の{desc}")


def _req_opt_str(obj: dict[str, Any], key: str, label: str, desc: str) -> str | None:
    raw = _require_key(obj, key, label)
    return None if raw is None else _as_str(raw, f"{label}の{desc}")


def _req_bool(obj: dict[str, Any], key: str, label: str, desc: str) -> bool:
    return _as_bool(_require_key(obj, key, label), f"{label}の{desc}")


def _req_float(obj: dict[str, Any], key: str, label: str, desc: str) -> float:
    return _as_float(_require_key(obj, key, label), f"{label}の{desc}")


def _req_opt_float(obj: dict[str, Any], key: str, label: str, desc: str) -> float | None:
    raw = _require_key(obj, key, label)
    return None if raw is None else _as_float(raw, f"{label}の{desc}")


def _stroke_to_dict(stroke: dm.Stroke) -> dict[str, Any]:
    return {"color": stroke.color, "width_pt": stroke.width_pt, "dash": stroke.dash}


def _text_to_dict(text: dm.RichText) -> dict[str, Any]:
    paragraphs = [
        [{"text": run.text, "script": run.script, "italic": run.italic, "bold": run.bold} for run in para]
        for para in text.paragraphs
    ]
    return {"font": text.font, "size_pt": text.size_pt, "color": text.color, "align": text.align, "paragraphs": paragraphs}


def _image_files(doc: dm.Document) -> dict[dm.ImageFile, int]:
    """使っている画像と、ファイルの中での番号。同じ画像は1つにまとめる。"""
    used = dict.fromkeys(i.image for p in doc.pages for i in p.items if isinstance(i, dm.Picture))
    return {image: index for index, image in enumerate(used)}


def _picture_to_dict(item: dm.Picture, images: dict[dm.ImageFile, int]) -> dict[str, Any]:
    bar = item.bar
    return {
        "type": "picture", "x": item.x, "y": item.y, "w": item.w, "h": item.h, "image": images[item.image],
        "crop": list(item.crop) if item.crop is not None else None, "brightness": item.brightness, "contrast": item.contrast,
        "clear_color": item.clear_color, "clear_range": item.clear_range,
        "bar": None if bar is None else {
            "per_pixel": bar.per_pixel, "length": bar.length, "unit": bar.unit, "color": bar.color, "font_pt": bar.font_pt},
    }


def _looks_to_dict(item: dm.Box | dm.Arrow | dm.Curve) -> dict[str, Any]:
    """形 7 で増えた見た目。最初の値のものは書かない(書かなければ、前の版でも開ける)。"""
    plain = dm.Head()
    found: dict[str, Any] = {}
    if not isinstance(item, dm.Arrow) and item.opacity != 1.0:
        found["opacity"] = item.opacity
    if isinstance(item, dm.Box):
        if item.corners is not None:
            found["corners"] = list(item.corners)
        if item.kind == "polygon" or item.sides != dm.Box.sides:
            found["sides"] = item.sides
        return found
    for key, head in (("start_head", item.start_head), ("end_head", item.end_head)):
        if head != plain:
            found[key] = {"shape": head.shape, "size": head.size}
    if isinstance(item, dm.Curve) and (item.head_start or item.head_end):
        found.update(head_start=item.head_start, head_end=item.head_end)
    if isinstance(item, dm.Curve) and item.handles is not None:
        found["handles"] = [list(h) for h in item.handles]
    return found


def _item_to_dict(item: dm.Item, images: dict[dm.ImageFile, int]) -> dict[str, Any]:
    base: dict[str, Any] = {"id": item.id, "name": item.name, "group": item.group, "locked": item.locked, "hidden": item.hidden}
    if isinstance(item, dm.Graph):
        base.update(type="graph", x=item.x, y=item.y, w=item.w, h=item.h, project=item.project,
                    font_pt=item.font_pt, font=item.font, keep_ratio=item.keep_ratio)
        if item.apart_from is not None:
            base["apart_from"] = item.apart_from
    elif isinstance(item, dm.Picture):
        base.update(_picture_to_dict(item, images))
    elif isinstance(item, dm.Text):
        base.update(type="text", x=item.x, y=item.y, number=item.number, text=_text_to_dict(item.text))
    elif isinstance(item, dm.Box):
        base.update(type="box", kind=item.kind, x=item.x, y=item.y, w=item.w, h=item.h, radius=item.radius, fill=item.fill,
                    stroke=_stroke_to_dict(item.stroke) if item.stroke is not None else None,
                    text=_text_to_dict(item.text) if item.text is not None else None, keep_ratio=item.keep_ratio)
        base.update(_looks_to_dict(item))
    elif isinstance(item, dm.Arrow):
        base.update(type="arrow", x1=item.x1, y1=item.y1, x2=item.x2, y2=item.y2, from_id=item.from_id, to_id=item.to_id,
                    stroke=_stroke_to_dict(item.stroke), head_start=item.head_start, head_end=item.head_end)
        base.update(_looks_to_dict(item))
    elif isinstance(item, dm.Curve):
        base.update(type="curve", points=[[px, py] for px, py in item.points], closed=item.closed,
                    fill=item.fill, stroke=_stroke_to_dict(item.stroke) if item.stroke is not None else None)
        base.update(_looks_to_dict(item))
    else:
        raise StorageError(f"要素「{item.name}」({item.id})は保存に対応していない種類です。")
    return base


def _document_to_dict(doc: dm.Document, renders: Sequence[KeptRender], images: dict[dm.ImageFile, int]) -> dict[str, Any]:
    pages = [
        {"id": p.id, "name": p.name, "kind": p.kind, "width": p.width, "height": p.height,
         "items": [_item_to_dict(i, images) for i in p.items]} | ({} if p.tab is None else {"tab": p.tab})
        | ({} if p.margins == dm.NO_MARGINS else {"margins": list(astuple(p.margins))})
        for p in doc.pages
    ]
    projects = [
        {"id": pr.id, "file_name": pr.file_name, "removed": True} if pr.removed
        else {"id": pr.id, "file": f"{_PROJECTS_PREFIX}{pr.id}{_PROJECT_SUFFIX}", "file_name": pr.file_name}
        for pr in doc.projects.values()
    ]
    root: dict[str, Any] = {"format": 1, "app": __version__, "pages": pages, "projects": projects}
    if renders:
        root["format"] = 2
        root["renders"] = [render.to_dict() for render in renders]
    if any(pr.removed for pr in doc.projects.values()):
        root["format"] = 3
    if any(isinstance(i, dm.Graph) and i.apart_from is not None for p in doc.pages for i in p.items):
        root["format"] = 4
    if images:
        root["format"] = 5
        root["images"] = [{"file_name": i.file_name, "px_w": i.px_w, "px_h": i.px_h} for i in images]
    if any(p.tab is not None for p in doc.pages):
        root["format"] = 6
    if any(_looks_to_dict(i) for p in doc.pages for i in p.items if isinstance(i, (dm.Box, dm.Arrow, dm.Curve))):
        root["format"] = 7
    if any(isinstance(i, dm.Curve) and (i.handles is not None or i.stroke is None) for p in doc.pages for i in p.items):
        root["format"] = 8
    if any(p.margins != dm.NO_MARGINS for p in doc.pages):
        root["format"] = 9
    return root


def _renders_that_fit(doc: dm.Document, renders: Sequence[KeptRender]) -> tuple[KeptRender, ...]:
    """絵を入れたせいで大きすぎて保存できない、ということが無いように、入る分だけ入れる。"""
    room = MAX_UNCOMPRESSED_BYTES * 9 // 10 - sum(len(p.data) for p in doc.projects.values()) - sum(len(i.data) for i in _image_files(doc))
    fitting: list[KeptRender] = []
    for render in renders:
        room -= len(render.image) + len(render.pdf or b"")
        if room < 0:
            break
        fitting.append(render)
    return tuple(fitting)


def _parse_stroke(raw: object, label: str) -> dm.Stroke:
    s_label = f"{label}の線"
    obj = _as_dict(raw, s_label)
    dash = _as_str(obj["dash"], f"{s_label}の種類") if "dash" in obj else "solid"
    return dm.Stroke(color=_req_str(obj, "color", s_label, "色"), width_pt=_req_float(obj, "width_pt", s_label, "太さ"),
                     dash=dash)  # type: ignore[arg-type]


def _parse_text(raw: object, label: str) -> dm.RichText:
    t_label = f"{label}の文字"
    obj = _as_dict(raw, t_label)
    align = _as_str(obj["align"], f"{t_label}のそろえ方") if "align" in obj else "left"
    paragraphs: list[tuple[dm.Run, ...]] = []
    for p_idx, raw_para in enumerate(_as_list(_require_key(obj, "paragraphs", t_label), f"{label}の段落")):
        runs: list[dm.Run] = []
        for r_idx, raw_run in enumerate(_as_list(raw_para, f"{label}の段落 {p_idx + 1}")):
            r_obj = _as_dict(raw_run, f"{label}の文字片({p_idx + 1}-{r_idx + 1})")
            script = _as_str(r_obj["script"], f"{label}の上付き・下付き") if "script" in r_obj else "normal"
            italic = _as_bool(r_obj["italic"], f"{label}の斜体") if "italic" in r_obj else False
            bold = _as_bool(r_obj["bold"], f"{label}の太字") if "bold" in r_obj else False
            run_text = _req_str(r_obj, "text", f"{label}の文字片", "内容")
            runs.append(dm.Run(text=run_text, script=script, italic=italic, bold=bold))  # type: ignore[arg-type]
        paragraphs.append(tuple(runs))
    return dm.RichText(
        paragraphs=tuple(paragraphs), font=_req_str(obj, "font", t_label, "書体名"),
        size_pt=_req_float(obj, "size_pt", t_label, "大きさ"), color=_req_str(obj, "color", t_label, "色"),
        align=align,  # type: ignore[arg-type]
    )


def _parse_picture(obj: dict[str, Any], common: dict[str, Any], label: str, images: Sequence[dm.ImageFile]) -> dm.Picture:
    index = _as_int(_require_key(obj, "image", label), f"{label}の画像の番号")
    if not 0 <= index < len(images):
        raise StorageError(f"ファイル内の{label}の画像が見つかりません。{_CORRUPT_HINT}")
    raw_crop, raw_bar = _require_key(obj, "crop", label), _require_key(obj, "bar", label)
    crop = None if raw_crop is None else tuple(_as_int(n, f"{label}の切り抜き") for n in _as_list(raw_crop, f"{label}の切り抜き"))
    bar = None
    if raw_bar is not None:
        b_label = f"{label}のスケールバー"
        b = _as_dict(raw_bar, b_label)
        bar = dm.ScaleBar(
            per_pixel=_req_float(b, "per_pixel", b_label, "1画素の長さ"), length=_req_float(b, "length", b_label, "長さ"),
            unit=_req_str(b, "unit", b_label, "単位"), color=_req_str(b, "color", b_label, "色"),  # type: ignore[arg-type]
            font_pt=_req_float(b, "font_pt", b_label, "文字の大きさ"),
        )
    return dm.Picture(
        **common, x=_req_float(obj, "x", label, "左位置"), y=_req_float(obj, "y", label, "上位置"),
        w=_req_float(obj, "w", label, "幅"), h=_req_float(obj, "h", label, "高さ"), image=images[index],
        crop=crop,  # type: ignore[arg-type]
        brightness=_req_float(obj, "brightness", label, "明るさ"), contrast=_req_float(obj, "contrast", label, "コントラスト"),
        clear_color=_req_opt_str(obj, "clear_color", label, "消す色"),
        clear_range=_req_float(obj, "clear_range", label, "消す範囲"), bar=bar,
    )


def _parse_looks(obj: dict[str, Any], label: str) -> dict[str, Any]:
    found: dict[str, Any] = {}
    if "opacity" in obj:
        found["opacity"] = _req_float(obj, "opacity", label, "塗りの濃さ")
    if "corners" in obj:
        found["corners"] = tuple(_as_float(v, f"{label}の角の丸み") for v in _as_list(obj["corners"], f"{label}の角の丸み"))
    if "sides" in obj:
        found["sides"] = _as_int(obj["sides"], f"{label}の角の数")
    if "handles" in obj:
        what = f"{label}の方向線"
        found["handles"] = tuple(tuple(_as_float(v, what) for v in _as_list(h, what)) for h in _as_list(obj["handles"], what))
    for key in ("start_head", "end_head"):
        if key in obj:
            raw = _as_dict(obj[key], f"{label}の矢じり")
            found[key] = dm.Head(_req_str(raw, "shape", label, "矢じりの形"), _req_str(raw, "size", label, "矢じりの大きさ"))  # type: ignore[arg-type]
    for key in ("head_start", "head_end"):
        if key in obj:
            found[key] = _req_bool(obj, key, label, "矢じり")
    return found


def _parse_margins(raw: object, label: str) -> dm.Margins:
    values = [_as_float(v, f"{label}の余白") for v in _as_list(raw, f"{label}の余白")]
    if len(values) != 4:
        raise StorageError(f"ファイル内の{label}の余白が不正です。{_CORRUPT_HINT}")
    return dm.Margins(*values)


def _parse_item(raw: object, page_label: str, idx: int, images: Sequence[dm.ImageFile]) -> dm.Item:
    label = f"{page_label}の要素 {idx + 1}"
    obj = _as_dict(raw, label)
    item_type = _req_str(obj, "type", label, "種類")
    common = {
        "id": _req_str(obj, "id", label, "ID"), "name": _req_str(obj, "name", label, "名前"),
        "group": _req_opt_str(obj, "group", label, "まとまり"),
        "locked": _req_bool(obj, "locked", label, "ロック"), "hidden": _req_bool(obj, "hidden", label, "非表示"),
    }
    if item_type == "graph":
        return dm.Graph(
            **common, x=_req_float(obj, "x", label, "左位置"), y=_req_float(obj, "y", label, "上位置"),
            w=_req_float(obj, "w", label, "幅"), h=_req_float(obj, "h", label, "高さ"),
            project=_req_str(obj, "project", label, "グラフデータ ID"), font_pt=_req_opt_float(obj, "font_pt", label, "文字の大きさ"),
            font=_req_opt_str(obj, "font", label, "書体名"), keep_ratio=_req_bool(obj, "keep_ratio", label, "縦横比"),
            apart_from=_req_opt_str(obj, "apart_from", label, "同期の相手") if "apart_from" in obj else None,
        )
    if item_type == "picture":
        return _parse_picture(obj, common, label, images)
    if item_type == "text":
        return dm.Text(
            **common, x=_req_float(obj, "x", label, "左位置"), y=_req_float(obj, "y", label, "上位置"),
            number=_req_bool(obj, "number", label, "番号"), text=_parse_text(_require_key(obj, "text", label), label),
        )
    if item_type == "box":
        raw_stroke, raw_text = _require_key(obj, "stroke", label), _require_key(obj, "text", label)
        return dm.Box(
            **common, kind=_req_str(obj, "kind", label, "図形の種類"),  # type: ignore[arg-type]
            x=_req_float(obj, "x", label, "左位置"), y=_req_float(obj, "y", label, "上位置"),
            w=_req_float(obj, "w", label, "幅"), h=_req_float(obj, "h", label, "高さ"),
            radius=_req_float(obj, "radius", label, "角の丸み"), fill=_req_opt_str(obj, "fill", label, "塗り色"),
            stroke=None if raw_stroke is None else _parse_stroke(raw_stroke, label),
            text=None if raw_text is None else _parse_text(raw_text, label), keep_ratio=_req_bool(obj, "keep_ratio", label, "縦横比"),
            **_parse_looks(obj, label),
        )
    if item_type == "arrow":
        return dm.Arrow(
            **common, x1=_req_float(obj, "x1", label, "始点の横位置"), y1=_req_float(obj, "y1", label, "始点の縦位置"),
            x2=_req_float(obj, "x2", label, "終点の横位置"), y2=_req_float(obj, "y2", label, "終点の縦位置"),
            from_id=_req_opt_str(obj, "from_id", label, "接続元"), to_id=_req_opt_str(obj, "to_id", label, "接続先"),
            stroke=_parse_stroke(_require_key(obj, "stroke", label), label),
            head_start=_req_bool(obj, "head_start", label, "始点矢じり"), head_end=_req_bool(obj, "head_end", label, "終点矢じり"),
            **_parse_looks({k: v for k, v in obj.items() if k not in ("head_start", "head_end")}, label),
        )
    if item_type == "curve":
        points: list[tuple[float, float]] = []
        for p_idx, raw_pt in enumerate(_as_list(_require_key(obj, "points", label), f"{label}の点")):
            pair = _as_list(raw_pt, f"{label}の点 {p_idx + 1}")
            if len(pair) != 2:
                raise StorageError(f"ファイル内の{label}の点 {p_idx + 1} の座標が 2 つになっていません。")
            px = _as_float(pair[0], f"{label}の点 {p_idx + 1} の横位置")
            py = _as_float(pair[1], f"{label}の点 {p_idx + 1} の縦位置")
            points.append((px, py))
        return dm.Curve(
            **common, points=tuple(points), closed=_req_bool(obj, "closed", label, "閉じる指定"),
            fill=_req_opt_str(obj, "fill", label, "塗り色"),
            stroke=None if _require_key(obj, "stroke", label) is None else _parse_stroke(obj["stroke"], label),
            **_parse_looks(obj, label),
        )
    raise StorageError(f"ファイル内の{label}に未知の種類「{item_type}」が含まれています。新しい版の Folica が必要かもしれません。")


def _validate_entry_name(name: str) -> None:
    if not name or name.startswith("/") or name.endswith("/") or "\\" in name or ":" in name or ".." in name:
        raise StorageError(f"ファイル内に許可されていないパス（{name}）が含まれています。安全のため開けませんでした。")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in name):
        raise StorageError("ファイル内に不正な文字を含む名前があります。安全のため開けませんでした。")
    if name == _META_ENTRY or _RENDER_ENTRY.fullmatch(name) or _IMAGE_ENTRY.fullmatch(name):
        return
    if name.startswith(_PROJECTS_PREFIX) and name.endswith(_PROJECT_SUFFIX):
        proj_id = name[len(_PROJECTS_PREFIX) : -len(_PROJECT_SUFFIX)]
        if dm.is_safe_project_id(proj_id):
            return
    raise StorageError(f"ファイル内に想定外のデータ（{name}）が含まれています。安全のため開けませんでした。")


def _validate_and_index_zip(zf: zipfile.ZipFile) -> tuple[zipfile.ZipInfo, dict[str, zipfile.ZipInfo]]:
    infos: dict[str, zipfile.ZipInfo] = {}
    total_declared = 0
    for info in zf.infolist():
        _validate_entry_name(info.filename)
        if info.filename in infos:
            raise StorageError(f"ファイル内に同じ名前のデータ（{info.filename}）が重複しています。ファイルが壊れている可能性があります。")
        if info.file_size < 0:
            raise StorageError("ファイル内のデータサイズが不正です。ファイルが壊れていないか確認してください。")
        total_declared += info.file_size
        if total_declared > MAX_UNCOMPRESSED_BYTES:
            raise StorageError("ファイルの中身が大きすぎるため（2 GB 超）、安全のため開けませんでした。")
        infos[info.filename] = info
    meta_info = infos.pop(_META_ENTRY, None)
    if meta_info is None:
        raise StorageError(f"ファイル内に必要な情報（{_META_ENTRY}）が見つかりません。Folica のファイルか確認してください。")
    return meta_info, infos


def _read_entry_bytes(zf: zipfile.ZipFile, info: zipfile.ZipInfo, consumed: list[int]) -> bytes:
    chunks: list[bytes] = []
    try:
        with zf.open(info, mode="r") as stream:
            while True:
                chunk = stream.read(_READ_CHUNK_SIZE)
                if not chunk:
                    break
                consumed[0] += len(chunk)
                if consumed[0] > MAX_UNCOMPRESSED_BYTES:
                    raise StorageError("ファイルの中身が大きすぎるため（2 GB 超）、安全のため開けませんでした。")
                chunks.append(chunk)
    except StorageError:
        raise
    except (zipfile.BadZipFile, zipfile.LargeZipFile, zlib.error, RuntimeError, EOFError, OSError) as exc:
        raise StorageError("ファイルの中身を読み取れませんでした。ファイルが壊れていないか確認してください。") from exc
    return b"".join(chunks)


def _cleanup_temp(tmp_file: Any, tmp_path: Path | None) -> None:
    if tmp_file is not None:
        try:
            tmp_file.close()
        except OSError:
            pass
    if tmp_path is not None:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass


def save_document(doc: dm.Document, path: Path | str, renders: Sequence[KeptRender] = ()) -> None:
    """Document を一時ファイルへ保存・検証してから対象ファイルと安全に置き換える。"""
    try:
        dm.validate_document(doc)
    except ValueError as exc:
        raise StorageError(f"保存できない内容があります: {exc}") from exc
    target = Path(path)
    if not target.parent.is_dir():
        raise StorageError("保存先のフォルダが見つかりません。保存先を確認してからやり直してください。")
    tmp_path: Path | None = None
    tmp_file = None
    try:
        # 片割れの文字(貼り付けで紛れ込む)が 1 つあるだけで保存できなくならないよう、ASCII で書く。
        renders = _renders_that_fit(doc, renders)
        images = _image_files(doc)
        payload = json.dumps(_document_to_dict(doc, renders, images), ensure_ascii=True, allow_nan=False).encode("ascii")
        tmp_file = tempfile.NamedTemporaryFile(mode="wb", dir=target.parent, prefix=".folica-tmp-", suffix=".tmp", delete=False)
        tmp_path = Path(tmp_file.name)
        with zipfile.ZipFile(tmp_file, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(_META_ENTRY, payload)
            for proj in (p for p in doc.projects.values() if not p.removed):
                zf.writestr(f"{_PROJECTS_PREFIX}{proj.id}{_PROJECT_SUFFIX}", proj.data)
            for image, index in images.items():
                zf.writestr(f"images/{index}", image.data)
            for index, render in enumerate(renders):
                zf.writestr(f"renders/{index}.png", render.image, compress_type=zipfile.ZIP_STORED)
                if render.pdf is not None:
                    zf.writestr(f"renders/{index}.pdf", render.pdf, compress_type=zipfile.ZIP_STORED)
        tmp_file.flush()
        os.fsync(tmp_file.fileno())
        tmp_file.close()
        tmp_file = None
        if load_with_renders(tmp_path) != (doc, renders):
            raise StorageError("保存後の確認で元のデータと一致しませんでした。元のファイルは変更していません。")
        os.replace(tmp_path, target)
        tmp_path = None
    except StorageError:
        raise
    except OSError as exc:
        raise StorageError(f"ファイルを保存できませんでした（{exc}）。保存先の空き容量や権限を確認してください。") from exc
    except Exception as exc:
        raise StorageError(f"保存中に予期しない問題が起きました（{exc}）。元のファイルは変更していません。") from exc
    finally:
        _cleanup_temp(tmp_file, tmp_path)


def load_document(path: Path | str) -> dm.Document:
    """Folica ファイル(.fol)を検証しながら読み込み、Document を返す。失敗は必ず StorageError になる。"""
    return load_with_renders(path)[0]


def load_with_renders(path: Path | str) -> tuple[dm.Document, tuple[KeptRender, ...]]:
    """load_document に、グラフの最後の絵も付けて返す。壊れた絵は、無いものとして扱う。"""
    try:
        return _load_document(Path(path))
    except StorageError:
        raise
    except Exception as exc:
        raise StorageError(f"ファイルを読み取れませんでした。{_CORRUPT_HINT}") from exc


def _read_renders(zf: zipfile.ZipFile, raw: Any, infos: dict[str, zipfile.ZipInfo], consumed: list[int]) -> tuple[KeptRender, ...]:
    found: list[KeptRender] = []
    for index, entry in enumerate(raw if isinstance(raw, list) else ()):
        image_info, pdf_info = infos.get(f"renders/{index}.png"), infos.get(f"renders/{index}.pdf")
        if image_info is None:
            continue
        try:
            image = _read_entry_bytes(zf, image_info, consumed)
            pdf = _read_entry_bytes(zf, pdf_info, consumed) if pdf_info is not None else None
        except StorageError:
            continue
        if (render := KeptRender.from_dict(entry, image, pdf)) is not None:
            found.append(render)
    return tuple(found)


def _read_images(zf: zipfile.ZipFile, raw: Any, infos: dict[str, zipfile.ZipInfo], consumed: list[int]) -> tuple[dm.ImageFile, ...]:
    """画像は元の中身なので、1つでも欠けていたら開かない(黙って落とすと、上書きで無くなる)。"""
    found: list[dm.ImageFile] = []
    for index, entry in enumerate(_as_list(raw, "画像")):
        label = f"画像 {index + 1}"
        obj, info = _as_dict(entry, label), infos.get(f"images/{index}")
        if info is None:
            raise StorageError(f"ファイル内の{label}の中身が見つかりません。{_CORRUPT_HINT}")
        found.append(dm.ImageFile(
            _req_str(obj, "file_name", label, "元ファイル名"), _read_entry_bytes(zf, info, consumed),
            _as_int(_require_key(obj, "px_w", label), f"{label}の幅"), _as_int(_require_key(obj, "px_h", label), f"{label}の高さ"),
        ))
    if len(found) != sum(name.startswith("images/") for name in infos):
        raise StorageError("ファイル内に一覧にない画像が含まれています。安全のため開けませんでした。")
    return tuple(found)


def _load_document(target: Path) -> tuple[dm.Document, tuple[KeptRender, ...]]:
    if not target.is_file():
        raise StorageError("指定されたファイルが見つかりません。ファイルの場所を確認してください。")
    try:
        zf = zipfile.ZipFile(target, mode="r")
    except (zipfile.BadZipFile, zipfile.LargeZipFile, OSError) as exc:
        raise StorageError("ファイルを開けませんでした。壊れているか、Folica の形式ではない可能性があります。") from exc
    with zf:
        meta_info, infos = _validate_and_index_zip(zf)
        project_infos = {name: info for name, info in infos.items() if name.startswith(_PROJECTS_PREFIX)}
        consumed = [0]
        raw_meta = _read_entry_bytes(zf, meta_info, consumed)
        try:
            meta_text = raw_meta.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise StorageError("ファイル内の文字の形式が正しくありません。Folica のファイルか確認してください。") from exc
        try:
            data = json.loads(meta_text, parse_constant=_reject_constant)
        except StorageError:
            raise
        except (json.JSONDecodeError, ValueError, RecursionError) as exc:
            raise StorageError(f"ファイル内のデータ形式を読み取れませんでした。{_CORRUPT_HINT}") from exc
        root = _as_dict(data, "文書データ")
        fmt = _as_int(_require_key(root, "format", "文書データ"), "形式番号")
        if fmt > FORMAT_VERSION:
            raise StorageError(
                f"このファイルは新しい版の Folica で作られています（形式番号 {fmt}）。Folica を更新してから開いてください。"
            )
        if fmt < 1:
            raise StorageError(f"ファイルの形式番号が不正です。{_CORRUPT_HINT}")
        projects: dict[dm.Id, dm.Project] = {}
        referenced_files: set[str] = set()
        for p_idx, raw_proj in enumerate(_as_list(_require_key(root, "projects", "文書データ"), "グラフデータ")):
            p_label = f"グラフデータ {p_idx + 1}"
            p_obj = _as_dict(raw_proj, p_label)
            proj_id = _req_str(p_obj, "id", p_label, "ID")
            if not dm.is_safe_project_id(proj_id):
                raise StorageError(f"ファイル内のグラフデータ ID「{proj_id}」が不正です。安全のため開けませんでした。")
            if proj_id in projects:
                raise StorageError(f"ファイル内のグラフデータ ID「{proj_id}」が重複しています。")
            if "removed" in p_obj and _req_bool(p_obj, "removed", p_label, "データを抜いた印"):
                projects[proj_id] = dm.Project(proj_id, _req_str(p_obj, "file_name", p_label, "元ファイル名"), b"", removed=True)
                continue
            file_entry = _req_str(p_obj, "file", p_label, "ファイル名")
            expected_entry = f"{_PROJECTS_PREFIX}{proj_id}{_PROJECT_SUFFIX}"
            if file_entry != expected_entry or file_entry not in project_infos:
                raise StorageError(f"グラフデータ「{proj_id}」の本体が見つからないか、場所が不正です。")
            file_name = _req_str(p_obj, "file_name", p_label, "元ファイル名")
            referenced_files.add(file_entry)
            proj_data = _read_entry_bytes(zf, project_infos[file_entry], consumed)
            projects[proj_id] = dm.Project(id=proj_id, file_name=file_name, data=proj_data)
        if referenced_files != set(project_infos):
            raise StorageError("ファイル内に一覧にないグラフデータが含まれています。安全のため開けませんでした。")
        images = _read_images(zf, root.get("images", []), infos, consumed)
        pages: list[dm.Page] = []
        for page_idx, raw_page in enumerate(_as_list(_require_key(root, "pages", "文書データ"), "シート")):
            pg_label = f"シート {page_idx + 1}"
            pg_obj = _as_dict(raw_page, pg_label)
            raw_items = _as_list(_require_key(pg_obj, "items", pg_label), f"{pg_label}の要素")
            items = tuple(_parse_item(raw_item, pg_label, i, images) for i, raw_item in enumerate(raw_items))
            pages.append(dm.Page(
                id=_req_str(pg_obj, "id", pg_label, "ID"), name=_req_str(pg_obj, "name", pg_label, "名前"),
                width=_req_float(pg_obj, "width", pg_label, "幅"), height=_req_float(pg_obj, "height", pg_label, "高さ"),
                kind=_req_str(pg_obj, "kind", pg_label, "種類"), items=items,  # type: ignore[arg-type]
                tab=_req_opt_str(pg_obj, "tab", pg_label, "タブ") if "tab" in pg_obj else None,
                margins=_parse_margins(pg_obj["margins"], pg_label) if "margins" in pg_obj else dm.NO_MARGINS,
            ))
        renders = _read_renders(zf, root.get("renders"), infos, consumed)
    doc = dm.Document(pages=tuple(pages), projects=projects)
    try:
        dm.validate_document(doc)
    except ValueError as exc:
        raise StorageError(f"ファイルの内容に不備があるため開けませんでした: {exc}") from exc
    return doc, renders
