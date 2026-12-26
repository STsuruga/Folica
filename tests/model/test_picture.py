"""画像の要素。中身がはぐれないこと、切り抜き・スケールバー・保存の計算。"""

from __future__ import annotations

import json
import zipfile
from dataclasses import replace
from pathlib import Path

import pytest

from folica.model.align import collect_snap_targets
from folica.model.arrange import apply_arrange, plan_arrange
from folica.model.clip import copy_items, paste_items
from folica.model.document import Document, ImageFile, Page, Picture, ScaleBar, validate_document
from folica.model.edit import add_page, delete_items, duplicate_items, move_items, update_items
from folica.model.geometry import item_bounds
from folica.model.layers import layer_icon_name
from folica.model.picture import bar_fits, bar_length_mm, initial_size, scale_bar_shapes, visible_rect, with_crop
from folica.model.storage import StorageError, load_document, save_document

FILE = ImageFile("像.tif", b"II*\0" + bytes(range(256)) * 20, 400, 300)
BAR = ScaleBar(per_pixel=0.5, length=50.0)
PIC = Picture("i", "像", x=10.0, y=20.0, w=80.0, h=60.0, image=FILE)


def _doc(*items) -> Document:
    return Document((Page("p1", "論文用", 180.0, 100.0, items=items or (PIC,)),))


def _items(doc: Document) -> tuple:
    return tuple(i for p in doc.pages for i in p.items)


def test_picture_keeps_its_contents_through_every_edit() -> None:
    doc = add_page(_doc(), Page("p2", "スライド用", 338.7, 190.5, "slide"))
    doc, _new = duplicate_items(move_items(doc, "p1", ["i"], 1.0, 2.0), "p1", ["i"])
    clip = copy_items(doc, "p1", ["i"])
    doc, _new = paste_items(delete_items(doc, "p1", ["i"]), "p2", clip)
    doc, _new = paste_items(doc, "p1", clip)
    validate_document(doc)
    assert len(_items(doc)) == 3 and all(i.image is FILE for i in _items(doc)), "写しても、画像の中身は増えない"


def test_other_file_can_receive_it() -> None:
    other, (new,) = paste_items(Document((Page("q", "別", 100.0, 100.0),)), "q", copy_items(_doc(), "p1", ["i"]))
    assert other.pages[0].items[0] == replace(PIC, id=new)


def test_position_snapping_and_layer_icon() -> None:
    page = _doc().pages[0]
    assert (item_bounds(PIC).right, item_bounds(PIC).bottom) == (90.0, 80.0) and layer_icon_name(PIC) == "photo"
    assert {10.0, 50.0, 90.0} <= set(collect_snap_targets(page).xs)


def test_matching_the_width_keeps_the_ratio() -> None:
    doc = _doc(PIC, replace(PIC, id="j", w=40.0, h=30.0))
    plan = plan_arrange(doc.pages[0], ["i", "j"], "sw", to_page=False, use_frames=False, graph_frames={})
    changed = apply_arrange(doc, "p1", plan).pages[0].items[1]
    assert (changed.w, changed.h) == (80.0, 60.0) and changed.image is FILE


def test_cropping_does_not_move_what_is_left() -> None:
    cut = with_crop(PIC, (100, 60, 300, 240))
    assert (cut.x, cut.y, cut.w, cut.h) == pytest.approx((30.0, 32.0, 40.0, 36.0)) and cut.image is FILE
    again = with_crop(cut, (0, 0, 400, 300))
    assert again.crop is None and (again.x, again.y, again.w, again.h) == pytest.approx((10.0, 20.0, 80.0, 60.0)), "元の範囲に戻せる"
    for bad in ((-1, 0, 10, 10), (0, 0, 401, 10), (10, 0, 10, 10)):
        with pytest.raises(ValueError):
            with_crop(PIC, bad)


def test_scale_bar_length_stays_true() -> None:
    assert bar_length_mm(PIC, BAR) == pytest.approx(20.0), "50 µm は 100 画素。400 画素が 80 mm"
    assert bar_length_mm(replace(PIC, w=160.0, h=120.0), BAR) == pytest.approx(40.0)
    assert bar_length_mm(with_crop(PIC, (100, 60, 300, 240)), BAR) == pytest.approx(20.0), "切り抜いても、画素の大きさは同じ"
    bar, label = scale_bar_shapes(replace(PIC, bar=BAR))
    assert bar.w == pytest.approx(20.0) and "".join(r.text for r in label.text.paragraphs[0]) == "50 µm"
    assert bar.x + bar.w <= 88.0 + 1e-9 and bar.y + bar.h == pytest.approx(78.0) and label.y + label.h <= bar.y + 1e-9
    assert bar.x + bar.w / 2 == pytest.approx(label.x + label.w / 2)


def test_bar_longer_than_the_picture_is_told_not_hidden() -> None:
    long = replace(PIC, bar=replace(BAR, length=300.0))
    assert bar_fits(replace(PIC, bar=BAR)) and not bar_fits(long)
    assert scale_bar_shapes(long)[0].w == pytest.approx(120.0) and visible_rect(long).w > PIC.w


def test_initial_size_fits_in_the_page() -> None:
    assert initial_size(FILE, _doc().pages[0]) == pytest.approx((80.0, 60.0))
    assert initial_size(replace(FILE, px_w=100, px_h=1000), Page("n", "小", 50.0, 40.0)) == pytest.approx((4.0, 40.0))


FULL = replace(
    PIC, crop=(1, 2, 300, 200), brightness=10.0, contrast=-5.0, clear_color="#FFFFFF", clear_range=12.0,
    bar=ScaleBar(2.5, 100.0, "nm", "#000000", 7.0), locked=True, group=None,
)


def test_saved_and_opened_again_with_one_copy_of_the_data(tmp_path: Path) -> None:
    same = replace(FILE, data=bytes(bytearray(FILE.data)))
    doc = _doc(FULL, replace(PIC, id="j", image=same), replace(PIC, id="k", image=replace(FILE, data=b"other")))
    save_document(doc, tmp_path / "a.folica")
    assert load_document(tmp_path / "a.folica") == doc
    with zipfile.ZipFile(tmp_path / "a.folica") as zf:
        assert sorted(n for n in zf.namelist() if n.startswith("images/")) == ["images/0", "images/1"]
        assert zf.read("images/0") == FILE.data and json.loads(zf.read("folica.json"))["format"] == 5


def test_file_without_pictures_is_unchanged(tmp_path: Path) -> None:
    save_document(Document((Page("p1", "論文用", 180.0, 100.0),)), tmp_path / "a.folica")
    root = json.loads(zipfile.ZipFile(tmp_path / "a.folica").read("folica.json"))
    assert root["format"] == 1 and "images" not in root


def _rewrite(path: Path, change) -> None:
    with zipfile.ZipFile(path) as zf:
        parts = {n: zf.read(n) for n in zf.namelist()}
    root = json.loads(parts["folica.json"])
    change(root, parts)
    parts["folica.json"] = json.dumps(root).encode()
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in parts.items():
            zf.writestr(name, data)


@pytest.mark.parametrize("change", [
    lambda _root, parts: parts.pop("images/0"),
    lambda _root, parts: parts.update({"images/7": b"x"}),
    lambda root, _parts: root["pages"][0]["items"][0].update(image=3),
    lambda root, _parts: root["pages"][0]["items"][0].update(crop=[0, 0, 9999, 1]),
    lambda root, _parts: root["images"][0].update(px_w=0),
], ids=["中身が無い", "一覧に無い", "番号が違う", "切り抜きが外", "画素が0"])
def test_broken_file_is_refused_instead_of_losing_the_picture(tmp_path: Path, change) -> None:
    path = tmp_path / "a.folica"
    save_document(_doc(), path)
    _rewrite(path, change)
    with pytest.raises(StorageError):
        load_document(path)


@pytest.mark.parametrize("bad", [
    {"w": 0.0}, {"brightness": 101.0}, {"contrast": float("nan")}, {"clear_color": "white"}, {"clear_range": -1.0},
    {"crop": (0, 0, 500, 10)}, {"crop": (0.0, 0, 5, 5)}, {"bar": replace(BAR, unit="cm")}, {"bar": replace(BAR, per_pixel=0.0)},
    {"image": replace(FILE, data=b"")},
])
def test_bad_values_are_refused(bad) -> None:
    with pytest.raises(ValueError):
        validate_document(_doc(replace(PIC, **bad)))


def test_ratio_cannot_be_turned_off() -> None:
    assert PIC.keep_ratio
    with pytest.raises((TypeError, ValueError, KeyError)):
        update_items(_doc(), "p1", {"i": {"keep_ratio": False}})
