"""storage.py のラウンドトリップ保存・日本語パス・データ保全・不正入力拒否を検証する。"""

from __future__ import annotations

import json
import os
import zipfile
from pathlib import Path

import pytest

from folica.model import storage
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
    default_document,
)
from folica.model.storage import StorageError, load_document, save_document


def _all_types_document() -> Document:
    proj = Project(id="j1", file_name="吸光度データ.gra", data=b"\x00\x01GRA-MOCK-\xff\xfe")
    rich = RichText(
        paragraphs=(
            (Run("cm"), Run("−1", script="super"), Run("・"), Run("C", script="sub")),
            (Run("α ≥ 5 µm", italic=True, bold=True),),
        ),
        font="Arial",
        size_pt=8.0,
        color="#111111",
        align="center",
    )
    items = (
        Graph(id="g1", name="グラフ A", x=2.0, y=7.0, w=86.0, h=68.0, project="j1", font_pt=8.0, font="Arial", keep_ratio=True),
        Text(id="t1", name="文字", x=3.0, y=2.5, text=rich, number=True),
        Box(
            id="b1",
            name="角丸四角",
            kind="rect",
            x=8.0,
            y=82.0,
            w=32.0,
            h=12.0,
            radius=1.5,
            fill="#E6EEF0",
            stroke=Stroke("#0F4C5C", 1.0, "solid"),
            text=rich,
            keep_ratio=False,
        ),
        Box(
            id="b2",
            name="丸",
            kind="ellipse",
            x=52.0,
            y=82.0,
            w=24.0,
            h=14.0,
            radius=0.0,
            fill=None,
            stroke=Stroke("#B93A30", 1.5, "dash"),
            text=None,
            group="grp1",
            locked=True,
            hidden=False,
        ),
        Arrow(
            id="a1",
            name="矢印(接続)",
            x1=40.0,
            y1=88.0,
            x2=52.0,
            y2=88.0,
            from_id="b1",
            to_id="b2",
            stroke=Stroke("#333333", 1.2, "solid"),
            head_start=True,
            head_end=True,
        ),
        Arrow(
            id="a2",
            name="矢印(単独)",
            x1=10.0,
            y1=20.0,
            x2=30.0,
            y2=40.0,
            stroke=Stroke("#555555", 0.8, "dot"),
            head_start=False,
            head_end=True,
            group="grp1",
            hidden=True,
        ),
        Curve(
            id="c1",
            name="開曲線",
            points=((10.0, 10.0), (20.0, 25.0), (35.0, 15.0)),
            closed=False,
            fill=None,
            stroke=Stroke("#1F77B4", 1.5, "solid"),
        ),
        Curve(
            id="c2",
            name="閉曲線",
            points=((60.0, 10.0), (75.0, 25.0), (55.0, 30.0)),
            closed=True,
            fill="#DDE9EC",
            stroke=Stroke("#0F4C5C", 1.0, "dash"),
        ),
    )
    paper = Page(id="p1", name="論文用", width=180.0, height=100.0, kind="paper", items=items)
    slide = Page(id="p2", name="スライド用", width=338.7, height=190.5, kind="slide", items=())
    return Document(pages=(paper, slide), projects={"j1": proj})


def _write_zip(path: Path, entries: dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)


def _valid_meta_dict() -> dict:
    return {
        "format": 1,
        "app": "0.1.0",
        "pages": [{"id": "p1", "name": "論文用", "kind": "paper", "width": 180.0, "height": 100.0, "items": []}],
        "projects": [],
    }


def test_round_trip_all_types_and_japanese_paths(tmp_path: Path) -> None:
    doc = _all_types_document()
    target = tmp_path / "日本語フォルダ" / "図面テスト_第1版.folica"
    target.parent.mkdir()

    save_document(doc, target)
    loaded = load_document(target)
    assert loaded == doc

    with zipfile.ZipFile(target, mode="r") as zf:
        assert set(zf.namelist()) == {"folica.json", "projects/j1.gra"}


def test_atomic_save_preserves_existing_file_on_zip_write_error(tmp_path: Path, monkeypatch) -> None:
    target = tmp_path / "既存.folica"
    original_bytes = b"ORIGINAL-CONTENT-MUST-STAY-INTACT"
    target.write_bytes(original_bytes)

    orig_writestr = zipfile.ZipFile.writestr

    def failing_writestr(self, zinfo_or_arcname, data, *args, **kwargs):
        if zinfo_or_arcname == "folica.json":
            orig_writestr(self, zinfo_or_arcname, b"partial", *args, **kwargs)
            raise OSError("simulated write failure")
        return orig_writestr(self, zinfo_or_arcname, data, *args, **kwargs)

    monkeypatch.setattr(zipfile.ZipFile, "writestr", failing_writestr)
    with pytest.raises(StorageError):
        save_document(_all_types_document(), target)

    assert target.read_bytes() == original_bytes
    assert list(tmp_path.iterdir()) == [target]


def test_atomic_save_preserves_existing_file_on_verify_mismatch_or_error(tmp_path: Path, monkeypatch) -> None:
    target = tmp_path / "既存.folica"
    original_doc = Document(pages=(Page(id="p0", name="元", width=100.0, height=80.0),))
    save_document(original_doc, target)
    original_bytes = target.read_bytes()

    monkeypatch.setattr(storage, "load_with_renders", lambda _p: (original_doc, ()))
    with pytest.raises(StorageError, match="一致しませんでした"):
        save_document(_all_types_document(), target)
    assert target.read_bytes() == original_bytes
    assert list(tmp_path.iterdir()) == [target]

    def boom(_p):
        raise StorageError("verify failed")

    monkeypatch.setattr(storage, "load_with_renders", boom)
    with pytest.raises(StorageError, match="verify failed"):
        save_document(_all_types_document(), target)
    assert target.read_bytes() == original_bytes
    assert list(tmp_path.iterdir()) == [target]


def test_atomic_save_preserves_existing_file_on_replace_failure(tmp_path: Path, monkeypatch) -> None:
    target = tmp_path / "既存.folica"
    original_doc = Document(pages=(Page(id="p0", name="元", width=100.0, height=80.0),))
    save_document(original_doc, target)
    original_bytes = target.read_bytes()

    def failing_replace(_src, _dst):
        raise OSError("simulated replace failure")

    monkeypatch.setattr(os, "replace", failing_replace)
    with pytest.raises(StorageError, match="保存できませんでした"):
        save_document(_all_types_document(), target)

    assert target.read_bytes() == original_bytes
    assert list(tmp_path.iterdir()) == [target]


def test_rejects_future_format_version(tmp_path: Path) -> None:
    target = tmp_path / "future.folica"
    meta = _valid_meta_dict()
    meta["format"] = storage.FORMAT_VERSION + 1
    _write_zip(target, {"folica.json": json.dumps(meta).encode("utf-8")})
    raw_before = target.read_bytes()

    with pytest.raises(StorageError, match="新しい版の Folica で作られています"):
        load_document(target)
    assert target.read_bytes() == raw_before


@pytest.mark.parametrize("bad_fmt", [0, -1, "1", "2", True, 2.0])
def test_rejects_invalid_format_values(tmp_path: Path, bad_fmt) -> None:
    target = tmp_path / "bad_fmt.folica"
    meta = _valid_meta_dict()
    meta["format"] = bad_fmt
    _write_zip(target, {"folica.json": json.dumps(meta).encode("utf-8")})

    with pytest.raises(StorageError):
        load_document(target)


def test_rejects_broken_zip_and_missing_file(tmp_path: Path) -> None:
    missing = tmp_path / "none.folica"
    with pytest.raises(StorageError, match="見つかりません"):
        load_document(missing)

    broken = tmp_path / "broken.folica"
    broken.write_bytes(b"not a zip file")
    with pytest.raises(StorageError, match="開けませんでした"):
        load_document(broken)
    assert broken.read_bytes() == b"not a zip file"


@pytest.mark.parametrize("bad_entry", ["../x", "/etc/x", "C:/x", "projects\\j1.gra", "extra.txt", "renders/a.png"])
def test_rejects_disallowed_zip_entries(tmp_path: Path, bad_entry: str) -> None:
    target = tmp_path / "bad_entry.folica"
    _write_zip(target, {"folica.json": json.dumps(_valid_meta_dict()).encode("utf-8"), bad_entry: b"x"})

    with pytest.raises(StorageError):
        load_document(target)


@pytest.mark.parametrize(
    "raw_width",
    ["NaN", "Infinity", "-Infinity", "true", "false"],
)
def test_rejects_nan_inf_and_bool_in_json(tmp_path: Path, raw_width: str) -> None:
    target = tmp_path / "bad_num.folica"
    payload = (
        '{"format": 1, "app": "0.1.0", '
        f'"pages": [{{"id": "p1", "name": "論文", "kind": "paper", "width": {raw_width}, "height": 100.0, "items": []}}], '
        '"projects": []}'
    )
    _write_zip(target, {"folica.json": payload.encode("utf-8")})

    with pytest.raises(StorageError):
        load_document(target)


def test_rejects_duplicate_ids_and_dangling_references(tmp_path: Path) -> None:
    # ページ ID 重複
    dup_page = _valid_meta_dict()
    dup_page["pages"].append(dict(dup_page["pages"][0]))
    p_path = tmp_path / "dup_page.folica"
    _write_zip(p_path, {"folica.json": json.dumps(dup_page).encode("utf-8")})
    with pytest.raises(StorageError, match="重複"):
        load_document(p_path)

    # アイテム ID 重複
    dup_item = _valid_meta_dict()
    item = {"type": "curve", "id": "c1", "name": "線", "group": None, "locked": False, "hidden": False,
            "points": [[0, 0], [10, 10]], "closed": False, "fill": None, "stroke": {"color": "#111111", "width_pt": 1.0}}
    dup_item["pages"][0]["items"] = [item, dict(item)]
    i_path = tmp_path / "dup_item.folica"
    _write_zip(i_path, {"folica.json": json.dumps(dup_item).encode("utf-8")})
    with pytest.raises(StorageError, match="重複"):
        load_document(i_path)

    # プロジェクト ID 重複
    dup_proj = _valid_meta_dict()
    dup_proj["projects"] = [
        {"id": "j1", "file": "projects/j1.gra", "file_name": "a.gra"},
        {"id": "j1", "file": "projects/j1.gra", "file_name": "b.gra"},
    ]
    j_path = tmp_path / "dup_proj.folica"
    _write_zip(j_path, {"folica.json": json.dumps(dup_proj).encode("utf-8"), "projects/j1.gra": b"x"})
    with pytest.raises(StorageError, match="重複"):
        load_document(j_path)

    # 存在しない project を指す Graph
    bad_graph = _valid_meta_dict()
    bad_graph["pages"][0]["items"] = [{
        "type": "graph", "id": "g1", "name": "G", "group": None, "locked": False, "hidden": False,
        "x": 0.0, "y": 0.0, "w": 40.0, "h": 30.0, "project": "missing", "font_pt": None, "font": None, "keep_ratio": False,
    }]
    g_path = tmp_path / "bad_graph.folica"
    _write_zip(g_path, {"folica.json": json.dumps(bad_graph).encode("utf-8")})
    with pytest.raises(StorageError, match="グラフデータ"):
        load_document(g_path)

    # 存在しない from_id / to_id を指す Arrow
    bad_arrow = _valid_meta_dict()
    bad_arrow["pages"][0]["items"] = [{
        "type": "arrow", "id": "a1", "name": "A", "group": None, "locked": False, "hidden": False,
        "x1": 0.0, "y1": 0.0, "x2": 10.0, "y2": 0.0, "from_id": "missing", "to_id": "missing2",
        "stroke": {"color": "#111111", "width_pt": 1.0}, "head_start": False, "head_end": True,
    }]
    a_path = tmp_path / "bad_arrow.folica"
    _write_zip(a_path, {"folica.json": json.dumps(bad_arrow).encode("utf-8")})
    with pytest.raises(StorageError, match="見つかりません"):
        load_document(a_path)


def test_rejects_uncompressed_size_limit_header_and_stream(tmp_path: Path, monkeypatch) -> None:
    target = tmp_path / "large.folica"
    _write_zip(target, {"folica.json": json.dumps(_valid_meta_dict()).encode("utf-8")})

    # 1. ヘッダーの宣言サイズ超過
    monkeypatch.setattr(storage, "MAX_UNCOMPRESSED_BYTES", 10)
    with pytest.raises(StorageError, match="大きすぎる"):
        load_document(target)

    # 2. ヘッダーの file_size を小さく偽装した zip も拒否する
    orig_infolist = zipfile.ZipFile.infolist

    def forged_infolist(self):
        infos = orig_infolist(self)
        for info in infos:
            info.file_size = 1
        return infos

    monkeypatch.setattr(zipfile.ZipFile, "infolist", forged_infolist)
    with pytest.raises(StorageError):
        load_document(target)

    # 3. ヘッダー検査を通過した場合でも、実展開バイト数の累積超過をチャンク読み込みで拒否する
    monkeypatch.setattr(zipfile.ZipFile, "infolist", orig_infolist)
    orig_validate = storage._validate_and_index_zip

    def pass_header_then_shrink_limit(zf: zipfile.ZipFile):
        monkeypatch.setattr(storage, "MAX_UNCOMPRESSED_BYTES", 10**6)
        result = orig_validate(zf)
        monkeypatch.setattr(storage, "MAX_UNCOMPRESSED_BYTES", 10)
        return result

    monkeypatch.setattr(storage, "_validate_and_index_zip", pass_header_then_shrink_limit)
    monkeypatch.setattr(storage, "_READ_CHUNK_SIZE", 4)
    with pytest.raises(StorageError, match="大きすぎる"):
        load_document(target)


def _write_with_width(path: Path, width: str) -> None:
    save_document(default_document(), path)
    with zipfile.ZipFile(path) as zf:
        text = zf.read("folica.json").decode("utf-8")
    assert '"width": 180.0' in text
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("folica.json", text.replace('"width": 180.0', f'"width": {width}'))


@pytest.mark.parametrize("width", ["1" + "0" * 400, "1e999", "1e300", "5000.5"])
def test_rejects_too_large_numbers_with_reason(tmp_path: Path, width: str) -> None:
    path = tmp_path / "big.folica"
    _write_with_width(path, width)
    with pytest.raises(StorageError):
        load_document(path)


def test_any_damaged_byte_is_a_storage_error_not_a_crash(tmp_path: Path) -> None:
    path, damaged = tmp_path / "ok.folica", tmp_path / "damaged.folica"
    save_document(default_document(), path)
    raw = path.read_bytes()
    for pos in range(len(raw)):
        for value in (0x00, 0xFF, raw[pos] ^ 0x40):
            damaged.write_bytes(raw[:pos] + bytes([value]) + raw[pos + 1 :])
            try:
                load_document(damaged)
            except StorageError:
                pass


def test_text_with_half_of_a_character_pair_can_be_saved(tmp_path: Path) -> None:
    rich = RichText(paragraphs=((Run("a\ud83d b 😀 ħ"),),), font="Arial", size_pt=8.0, color="#111111")
    page = Page(id="p1", name="図", width=180.0, height=100.0, items=(Text(id="t1", name="文字", x=0.0, y=0.0, text=rich),))
    doc = Document(pages=(page,))
    path = tmp_path / "half.folica"
    save_document(doc, path)
    assert load_document(path) == doc
