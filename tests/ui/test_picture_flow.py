"""画像を置く・直す・書き出す。"""

from __future__ import annotations

import base64
import io
import zipfile
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image
from pypdf import PdfReader
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest

from folica.export.files import ExportError
from folica.export.pdf import write_page_pdf
from folica.export.svg import build_page_svg
from folica.model.document import ImageFile, Page, Picture, ScaleBar
from folica.model.image_data import DEEP_NOTE, make_image_file
from folica.model.picture import CHANGED_NOTE
from folica.model.share import without_data
from folica.model.storage import load_document
from folica.powerpoint.page_shapes import build_page
from folica.render.fake import FakeRenderer
from folica.ui.export_dialog import ExportChoice
from folica.ui.image_view import CropArea, CropDialog, PickColorDialog
from folica.ui.inspector.picture_cards import HAS_BAR, NO_BAR, TOO_LONG
from folica.ui.main_window import MainWindow

KIND_SUFFIX = {"pdf": "pdf", "svg": "svg", "raster": "png"}
SECRET = (1, 2, 3)  # 切り抜いた外側にだけある色


def _sample() -> Image.Image:
    image = Image.new("RGB", (40, 30), SECRET)
    inside = Image.new("RGB", (30, 20))
    inside.putdata([(60 + x * 5, 60 + y * 9, 60 + (x * y * 7) % 190) for y in range(20) for x in range(30)])
    image.paste(inside, (5, 5))
    return image


def _png(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


@pytest.fixture
def window(qapp, tmp_path: Path):
    made = MainWindow(theme="light", renderer=FakeRenderer())
    made.resize(1300, 1000)
    made.show()
    made.errors = []
    made._show_error = lambda title, text: made.errors.append((title, text))
    (tmp_path / "secretname.png").write_bytes(_png(_sample()))
    yield made
    made.confirm_discard_or_save = lambda: True
    made.close()


@pytest.fixture
def placed(window, tmp_path: Path):
    window.pictures.choose_files = lambda: [tmp_path / "secretname.png"]
    window.set_active_tool("image")
    return window


def _cards(window):
    return window.inspector._get_section("picture").picture_cards


def _picture(window) -> Picture:
    return next(i for i in window.current_page.items if isinstance(i, Picture))


def test_tool_places_and_one_undo_removes(placed) -> None:
    item = _picture(placed)
    assert (item.name, item.w, item.h) == ("secretname", 80.0, 60.0) and placed.canvas_view.selected_ids == (item.id,)
    assert placed.canvas_view.active_tool_name == "select" and _cards(placed).brightness.isVisible()
    placed.undo()
    assert not placed.current_page.items


def test_dropping_a_graph_and_a_picture_is_one_step(window, tmp_path: Path) -> None:
    (tmp_path / "a.gra").write_bytes(b"{}")
    (tmp_path / "broken.png").write_bytes(b"x")
    paths = [tmp_path / n for n in ("a.gra", "secretname.png", "broken.png")]
    assert len(window.graph_drop.place_paths(paths, center_mm=(90.0, 50.0))) == 2
    assert len(window.errors) == 1 and "broken.png" in window.errors[0][1]
    window.undo()
    assert not window.current_page.items and not window.document.projects


def test_deep_image_tells_what_was_done(window, tmp_path: Path) -> None:
    Image.new("I;16", (4, 4), 700).save(tmp_path / "deep.tif")
    window.graph_drop.place_paths([tmp_path / "deep.tif"], center_mm=None)
    assert window.errors and DEEP_NOTE in window.errors[0][1]


def test_slider_shows_while_moving_and_makes_one_step(placed) -> None:
    before, slider = placed.document, _cards(placed).brightness.slider
    slider.setSliderDown(True)
    for value in (5, 15, 25):
        slider.setValue(value)
    assert placed.document is before and placed.canvas_view.page.items[0].brightness == 25.0
    slider.setSliderDown(False)
    assert _picture(placed).brightness == 25.0
    placed.undo()
    assert placed.document == before and slider.value() == 0


def test_slider_released_where_it_started_leaves_no_trace(placed) -> None:
    before, slider = placed.document, _cards(placed).brightness.slider
    slider.setSliderDown(True)
    slider.setValue(30)
    slider.setValue(0)
    slider.setSliderDown(False)
    assert placed.document is before and placed.canvas_view.page is placed.current_page


@pytest.mark.parametrize(("typed", "value"), [("37", 37.0), ("-12", -12.0), ("25", 25.0), ("900", 100.0), ("10%", 10.0)])
def test_the_number_beside_the_slider_can_be_typed(placed, typed: str, value: float) -> None:
    before, field = placed.document, _cards(placed).brightness
    field.number.setText(typed)
    QTest.keyClick(field.number, Qt.Key.Key_Return)
    assert _picture(placed).brightness == value == field.slider.value() and field.number.text() == str(round(value))
    placed.undo()
    assert placed.document == before and field.number.text() == "0"


def test_a_typed_number_is_kept_before_saving_and_words_are_refused(placed) -> None:
    field = _cards(placed).contrast
    field.number.setText("44")
    assert placed.finish_editing() and _picture(placed).contrast == 44.0
    before = placed.document
    field.number.setText("明るく")
    assert placed.finish_editing() and placed.document is before and field.number.text() == "44"


def test_brightness_can_be_put_back(placed) -> None:
    cards = _cards(placed)
    assert not cards.plain_btn.isVisible()
    cards.contrast.slider.setValue(40)
    assert _picture(placed).contrast == 40.0
    cards.plain_btn.click()
    assert _picture(placed).contrast == 0.0


def test_scale_bar_appears_only_when_the_pixel_length_is_known(placed) -> None:
    cards = _cards(placed)
    assert _picture(placed).bar is None and cards.bar_note.text() == NO_BAR and not cards.length.isVisible()
    cards.unit.combo.setCurrentIndex(cards.unit.combo.findData("nm"))
    cards.per_pixel.line_edit.setText("2.5")
    assert placed.finish_editing()
    assert _picture(placed).bar == ScaleBar(2.5, 20.0, "nm") and cards.bar_note.text() == HAS_BAR
    cards.length.line_edit.setText("500")
    cards.length.commit()
    assert cards.bar_note.text() == TOO_LONG
    cards.per_pixel.line_edit.setText("")
    cards.per_pixel.commit()
    assert _picture(placed).bar is None


def test_crop_and_back(placed) -> None:
    before = _picture(placed)
    for answer in (None, (0, 0, 40, 30)):
        placed.pictures.ask_crop = lambda _p, a=answer: a
        _cards(placed).crop_btn.click()
        assert _picture(placed) == before, "やめたとき・変えなかったときは、何もしない"
    placed.pictures.ask_crop = lambda _p: (10, 0, 40, 30)
    _cards(placed).crop_btn.click()
    assert (_picture(placed).crop, _picture(placed).x, _picture(placed).w) == ((10, 0, 40, 30), 30.0, 60.0)
    placed.undo()
    assert _picture(placed) == before


def test_background_starts_from_the_corner_and_can_be_chosen(placed) -> None:
    cards = _cards(placed)
    cards.clear_check.click()
    assert _picture(placed).clear_color == "#010203" and cards.clear_note.isVisible()
    placed.pictures.ask_color = lambda _p: "#FFFFFF"
    cards.pick_btn.click()
    assert _picture(placed).clear_color == "#FFFFFF"
    cards.clear_check.click()
    assert _picture(placed).clear_color is None and not cards.pick_btn.isVisible()


def test_locked_picture_cannot_be_changed(placed) -> None:
    placed.apply_document(replace(placed.document, pages=(replace(placed.current_page, items=(replace(_picture(placed), locked=True),)),)))
    cards = _cards(placed)
    assert not cards.brightness.isEnabled() and not cards.crop_btn.isEnabled() and not cards.per_pixel.isEnabled()
    placed.pictures.ask_crop = lambda _p: pytest.fail("開かない")
    assert not placed.pictures.crop()


def test_corner_drag_keeps_the_ratio(placed) -> None:
    view, item = placed.canvas_view, _picture(placed)
    start, end = (view.viewportTransform().map(QPointF(*p)).toPoint() for p in ((item.x + item.w, item.y + item.h), (62.0, 80.0)))
    QTest.mousePress(view.viewport(), Qt.MouseButton.LeftButton, pos=start)
    for pos in ((start + end) / 2, end):
        move = QMouseEvent(
            QEvent.Type.MouseMove, QPointF(pos), QPointF(view.viewport().mapToGlobal(pos)), Qt.MouseButton.NoButton,
            Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        view.viewport().event(move)
        view.mouseMoveEvent(move)
    QTest.mouseRelease(view.viewport(), Qt.MouseButton.LeftButton, pos=end)
    changed = _picture(placed)
    assert changed.w != item.w and changed.w / changed.h == pytest.approx(80 / 60)


def test_saved_file_opens_without_the_original(placed, tmp_path: Path) -> None:
    assert placed.save_file_as(tmp_path / "a.folica")
    (tmp_path / "secretname.png").unlink()
    assert load_document(tmp_path / "a.folica") == placed.document


def _drag(area: CropArea, start: tuple[float, float], end: tuple[float, float]) -> None:
    QTest.mousePress(area, Qt.MouseButton.LeftButton, pos=area.to_view(*start).toPoint())
    QTest.mouseMove(area, area.to_view(*end).toPoint())
    QTest.mouseRelease(area, Qt.MouseButton.LeftButton, pos=area.to_view(*end).toPoint())


def test_crop_frame_by_hand(qapp) -> None:
    file, _notes = make_image_file("a.png", _png(_sample().resize((400, 300))))
    dialog = CropDialog(Picture("i", "a", 0.0, 0.0, 40.0, 30.0, file))
    dialog.show()
    area = dialog.area
    _drag(area, (400, 300), (300, 200))
    assert area.crop == pytest.approx((0, 0, 300, 200), abs=1)
    _drag(area, (0, 100), (50, 100))
    assert area.crop == pytest.approx((50, 0, 300, 200), abs=1)
    _drag(area, (150, 100), (900, 900))
    assert area.crop[2:] == (400, 300), "中を引くと、画像の中で動く"
    _drag(area, (area.crop[0], 200), (900, 200))
    assert area.crop[0] == 399, "裏返らない"
    dialog.whole_button.click()
    assert area.crop == (0, 0, 400, 300) and "400 × 300" in dialog.size_label.text()


def test_color_is_picked_from_the_original(qapp) -> None:
    file, _notes = make_image_file("a.png", _png(_sample()))
    dialog = PickColorDialog(Picture("i", "a", 0.0, 0.0, 40.0, 30.0, file, brightness=50.0))
    dialog.show()
    assert dialog.color is None and not dialog.ok_button.isEnabled()
    QTest.mouseClick(dialog.area, Qt.MouseButton.LeftButton, pos=QPoint(2, 2))
    assert dialog.color is None, "画像の外"
    QTest.mouseClick(dialog.area, Qt.MouseButton.LeftButton, pos=dialog.area.to_view(1.5, 1.5).toPoint())
    assert dialog.color == "#010203" and dialog.ok_button.isEnabled()


# --- 渡す ---

CROP = (5, 5, 35, 25)


def _page(**values) -> Page:
    file, _notes = make_image_file("secretname.png", _png(_sample()))
    return Page("p", "論文用", 100.0, 80.0, items=(Picture("i", "secretname", 10.0, 10.0, 60.0, 40.0, file, crop=CROP, **values),))


def _expected() -> bytes:
    return _sample().crop(CROP).tobytes()


def test_pdf_keeps_every_pixel_and_not_the_hidden_part(qapp, tmp_path: Path) -> None:
    write_page_pdf(_page(), {}, tmp_path / "a.pdf")
    images = PdfReader(tmp_path / "a.pdf").pages[0].images
    assert len(images) == 1 and images[0].image.size == (30, 20)
    assert images[0].image.convert("RGB").tobytes() == _expected()


def test_svg_keeps_every_pixel_and_not_the_hidden_part(qapp) -> None:
    svg = build_page_svg(_page(), {}).decode()
    body = svg.split("base64,", 1)[1].split('"', 1)[0]
    image = Image.open(io.BytesIO(base64.b64decode("".join(body.split()))))
    assert image.size == (30, 20) and image.convert("RGB").tobytes() == _expected()
    assert "secretname" not in svg


def test_powerpoint_gets_the_pixels_and_an_editable_bar(qapp) -> None:
    shapes = build_page(_page(bar=ScaleBar(0.5, 5.0)), {})
    assert shapes.count == 1 and not shapes.skipped and len(shapes.shapes) == 1
    xml = shapes.shapes[0]
    assert xml.count("<p:pic>") == 1 and xml.count("<p:sp>") == 2 and "5 µm" in xml and "secretname" not in xml
    assert Image.open(io.BytesIO(shapes.media[0].data)).convert("RGB").tobytes() == _expected()
    assert not shapes.notices and build_page(_page(clear_color="#FFFFFF"), {}).notices[0].message == CHANGED_NOTE


def test_unreadable_picture_stops_the_export(qapp, tmp_path: Path) -> None:
    page = _page()
    broken = replace(page, items=(replace(page.items[0], image=ImageFile("a.png", b"broken", 40, 30)),))
    for write in (lambda: write_page_pdf(broken, {}, tmp_path / "a.pdf"), lambda: build_page_svg(broken, {})):
        with pytest.raises(ExportError, match="secretname"):
            write()
    assert not (tmp_path / "a.pdf").exists() and build_page(broken, {}).skipped


def test_unreadable_picture_is_told_on_screen(window) -> None:
    page = _page()
    broken = replace(page.items[0], image=ImageFile("a.png", b"broken", 40, 30))
    window.apply_document(replace(window.document, pages=(replace(page, id=window.current_page_id, items=(broken,)),)))
    assert not window.grab().isNull()


@pytest.mark.parametrize("kind", ["pdf", "svg", "raster"])
def test_export_asks_when_the_background_was_removed(placed, tmp_path: Path, kind: str) -> None:
    placed.pictures.set_clear(True)
    asked: list = []
    exporter = placed.export_controller
    exporter.ask_notices = lambda notices: asked.append(notices) or False
    exporter.choose_format = lambda: ExportChoice(kind)
    exporter.choose_save_path = lambda _path, _format: tmp_path / f"a.{KIND_SUFFIX[kind]}"
    exporter.export_current_page()
    assert asked == [(("secretname", CHANGED_NOTE),)] and not (tmp_path / f"a.{KIND_SUFFIX[kind]}").exists()


def test_shared_copy_has_only_what_is_seen(placed, tmp_path: Path) -> None:
    placed.pictures.ask_crop = lambda _p: CROP
    placed.pictures.crop()
    shared = without_data(placed.document, {}, keep_lines=False).document
    item = shared.pages[0].items[0]
    assert item.name == "画像 1" and item.image.file_name == "" and item.crop is None and (item.image.px_w, item.image.px_h) == (30, 20)
    assert Image.open(io.BytesIO(item.image.data)).convert("RGB").tobytes() == _expected()
    placed._replace_document(shared, None)
    placed.save_file_as(tmp_path / "b.folica")
    with zipfile.ZipFile(tmp_path / "b.folica") as zf:
        assert all(b"secretname" not in zf.read(n) for n in zf.namelist())
