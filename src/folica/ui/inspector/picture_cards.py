"""画像の設定。明るさ、切り抜き、背景を消す、スケールバー。"""

from __future__ import annotations

import unicodedata
from collections.abc import Callable
from dataclasses import replace
from typing import TYPE_CHECKING

from PySide6.QtCore import QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtGui import QFocusEvent, QWheelEvent
from PySide6.QtWidgets import QLabel, QLineEdit, QSlider, QWidget

from folica.model.document import Id, Item, Page, Picture, ScaleBar
from folica.model.picture import CHANGED_NOTE, bar_fits, crop_of

from .fields import CheckField, ChoiceField, _row_with_label

if TYPE_CHECKING:
    from .sections import ItemSection

UNITS = (("nm", "nm"), ("µm", "µm"), ("mm", "mm"))
BAR_COLORS = (("#FFFFFF", "白"), ("#000000", "黒"))
NO_BAR = "1画素の長さを入れると、棒が出ます。"
HAS_BAR = "1画素の長さは、元の画像の値です。画像の大きさを変えても、棒は合ったままです。"
TOO_LONG = "棒が画像より長くなっています。棒の長さと、1画素の長さを確かめてください。"


class _Slider(QSlider):
    def wheelEvent(self, event: QWheelEvent) -> None:
        event.ignore()  # 欄を下へ送るつもりで、値を変えてしまわないように


class _SliderNumber(QLineEdit):
    """見た目は字だけ。押すと、打てる欄になる。"""

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        QTimer.singleShot(0, self, self.selectAll)


class SliderField(QWidget):
    previewed = Signal(float)  # 動かしている間
    value_committed = Signal(float)  # 離したとき、キーで動かしたとき

    def __init__(self, label: str, low: int, high: int, object_name: str) -> None:
        super().__init__()
        layout = _row_with_label(self, label)
        self.slider = _Slider(Qt.Orientation.Horizontal, objectName=object_name)
        self.slider.setRange(low, high)
        self.slider.setPageStep(10)
        self.number = _SliderNumber("0", objectName=object_name.replace("Slider", "Input"))
        self.number.setProperty("role", "sliderNumber")
        self.number.setFixedWidth(44)
        self.number.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.number.setToolTip("押すと、数を打って決められます")
        self.number.editingFinished.connect(self.commit)
        self._shown = "0"
        # 下の3つは NumberField と同じ形。保存やシートの切り替えの前に、打ちかけの数もまとめて決まる
        self.line_edit, self._error_label = self.number, None
        self.before_commit: Callable[[], None] = lambda: None
        layout.addWidget(self.slider, stretch=1)
        layout.addWidget(self.number)
        self.slider.valueChanged.connect(self._changed)
        self.slider.sliderReleased.connect(lambda: self.value_committed.emit(float(self.slider.value())))

    def has_pending(self) -> bool:
        return self.number.text() != self._shown

    def restore_pending(self, raw: str) -> None:
        self.number.setText(raw)

    def set_error(self, _has_error: bool, _message: str = "") -> None:
        """数でないものは元に戻すので、間違いの印は要らない。"""

    def commit(self) -> bool:
        """打った数を決める。範囲を外れたら近い方に、数でなければ元に戻す。"""
        if not self.has_pending():
            return True
        try:
            typed = float(unicodedata.normalize("NFKC", self.number.text()).strip().rstrip("%"))
            value = round(max(self.slider.minimum(), min(self.slider.maximum(), typed)))
        except (ValueError, OverflowError):
            self._show(self._shown)
            return True
        self._show(str(value))
        with QSignalBlocker(self.slider):
            self.slider.setValue(value)
        self.before_commit()
        self.value_committed.emit(float(value))
        return True

    def _show(self, text: str) -> None:
        self._shown = text
        self.number.setText(text)

    def _changed(self, value: int) -> None:
        self._show(str(value))
        (self.previewed if self.slider.isSliderDown() else self.value_committed).emit(float(value))

    def set_value(self, value: float | None) -> None:
        """None は、選んだものの値が違うとき。"""
        if self.slider.isSliderDown():
            return
        with QSignalBlocker(self.slider):
            self.slider.setValue(round(value or 0))
        self._show("—" if value is None else str(round(value)))


class PictureCards:
    def __init__(self, section: ItemSection) -> None:
        from .sections import action_button, error_label

        self._section = section
        look = section._card("画像")
        self.brightness = self._slider(look, "明るさ", "brightness", -100, 100)
        self.contrast = self._slider(look, "強弱", "contrast", -100, 100)
        self.contrast.setToolTip("明るい所と暗い所の差(コントラスト)")
        self.plain_btn = action_button("元の明るさに戻す", "pictureResetButton")
        self.crop_btn = action_button("切り抜く", "cropButton")
        self.plain_btn.clicked.connect(lambda _c=False: self._change(brightness=0.0, contrast=0.0))
        self.crop_btn.clicked.connect(lambda _c=False: section.feature_requested.emit("crop"))
        look.body_layout.addWidget(self.plain_btn)
        look.body_layout.addWidget(self.crop_btn)

        clear = section._card("背景を消す")
        self.clear_check = CheckField("選んだ色を透明にする", object_name="clearCheck")
        section._connect_choice(
            self.clear_check.value_committed, lambda on: section.feature_requested.emit("clear_on" if on else "clear_off"))
        clear.body_layout.addWidget(self.clear_check)
        self.pick_btn = action_button("画像から色を選ぶ", "pickClearButton")
        self.pick_btn.clicked.connect(lambda _c=False: section.feature_requested.emit("pick_clear"))
        clear.body_layout.addWidget(self.pick_btn)
        self.reach = self._slider(clear, "範囲", "clear_range", 0, 150)
        self.reach.setToolTip("大きくするほど、少し違う色も消えます")
        self.clear_note = self._note(clear, CHANGED_NOTE)

        bar, err = section._card("スケールバー"), error_label()
        self.per_pixel = section._num(
            bar, "1画素", "", 0.0, 1e9, exclusive_min=True, allow_empty=True, placeholder="未入力",
            object_name="perPixelInput", error_label=err)
        self.unit = ChoiceField("単位", UNITS, object_name="barUnitCombo")
        bar.body_layout.addWidget(self.unit)
        self.length = section._num(bar, "棒の長さ", "", 0.0, 1e9, exclusive_min=True, object_name="barLengthInput", error_label=err)
        self.pt = section._num(bar, "文字", "pt", 1.0, 500.0, object_name="barFontInput", error_label=err)
        self.color = ChoiceField("色", BAR_COLORS, object_name="barColorCombo")
        bar.body_layout.addWidget(self.color)
        bar.body_layout.addWidget(err)
        self.bar_note = self._note(bar, NO_BAR)
        self.per_pixel.committed.connect(self._set_per_pixel)
        self.length.committed.connect(lambda v: self._change_bar(length=v))
        self.pt.committed.connect(lambda v: self._change_bar(font_pt=v))
        section._connect_choice(self.unit.choice_committed, lambda v: self._change_bar(unit=v))
        section._connect_choice(self.color.choice_committed, lambda v: self._change_bar(color=v))

    @staticmethod
    def _note(card, text: str) -> QLabel:
        note = QLabel(text, objectName="inspectorHint", textFormat=Qt.TextFormat.PlainText)
        note.setWordWrap(True)
        card.body_layout.addWidget(note)
        return note

    def _slider(self, card, label: str, key: str, low: int, high: int) -> SliderField:
        field = SliderField(label, low, high, f"{key}Slider")
        field.before_commit = lambda: self._section.before_change()
        self._section._number_fields.append(field)
        card.body_layout.addWidget(field)
        field.previewed.connect(lambda v: self._section.items_preview_requested.emit({i.id: {key: v} for i in self._pictures()}))
        self._section._connect_choice(field.value_committed, lambda v: self._change(**{key: v}))
        return field

    def _pictures(self) -> list[Picture]:
        return [i for i in self._section._items if isinstance(i, Picture)]

    def _change(self, **values: object) -> None:
        self._section._emit_if_any({i.id: dict(values) for i in self._pictures()})

    def _change_bar(self, **values: object) -> None:
        self._section._emit_if_any({i.id: {"bar": replace(i.bar, **values)} for i in self._pictures() if i.bar is not None})

    def _set_per_pixel(self, value: float | None) -> None:
        """空にしたら棒を消す。1画素の長さが分からないまま、棒を出すことはしない。"""
        changes: dict[Id, dict[str, object]] = {}
        page = self._section._page
        for item in self._pictures():
            if value is None:
                changes[item.id] = {"bar": None}
            elif item.bar is not None:
                changes[item.id] = {"bar": replace(item.bar, per_pixel=value)}
            else:
                changes[item.id] = {"bar": first_bar(item, value, self.unit.combo.currentData() or "µm", page)}
        self._section._emit_if_any(changes)

    def bind(self, items: tuple[Item, ...], common: Callable[[list], tuple[object, bool]]) -> None:
        pictures = [i for i in items if isinstance(i, Picture)]
        locked, one = any(i.locked for i in pictures), len(pictures) == 1
        for field, values in (
            (self.brightness, [i.brightness for i in pictures]), (self.contrast, [i.contrast for i in pictures]),
            (self.reach, [i.clear_range for i in pictures]),
        ):
            field.set_value(common(values)[0])
            field.setEnabled(not locked)
        self.plain_btn.setVisible(any(i.brightness or i.contrast for i in pictures))
        self.crop_btn.setVisible(one)
        for button in (self.plain_btn, self.crop_btn, self.pick_btn, self.clear_check):
            button.setEnabled(not locked)
        cleared = [i.clear_color is not None for i in pictures]
        self.clear_check.set_state(None if len(set(cleared)) > 1 else cleared[0])
        self.pick_btn.setVisible(one and all(cleared))
        self.reach.setVisible(any(cleared))
        self.clear_note.setVisible(any(cleared))
        self._bind_bar(pictures, common, locked)

    def _bind_bar(self, pictures: list[Picture], common: Callable[[list], tuple[object, bool]], locked: bool) -> None:
        bars = [i.bar for i in pictures if i.bar is not None]
        value, mixed = common([i.bar.per_pixel if i.bar else None for i in pictures])
        self.per_pixel.set_value(value, mixed=mixed)
        if bars:
            for field, name in ((self.length, "length"), (self.pt, "font_pt"), (self.unit, "unit"), (self.color, "color")):
                value, mixed = common([getattr(b, name) for b in bars])
                field.set_value(value, mixed=mixed)
        elif self.unit.combo.currentData() is None:
            self.unit.set_value("µm")
        for field in (self.length, self.pt, self.color):
            field.setVisible(bool(bars))
        for field in (self.per_pixel, self.length, self.pt, self.color, self.unit):
            field.setEnabled(not locked)
        self.bar_note.setText(NO_BAR if not bars else HAS_BAR if all(bar_fits(i) for i in pictures) else TOO_LONG)


def first_bar(picture: Picture, per_pixel: float, unit: str, page: Page | None) -> ScaleBar:
    """画像の幅の4分の1くらいの、切りのよい長さから始める。"""
    left, _top, right, _bottom = crop_of(picture)
    wanted = (right - left) * per_pixel / 4
    digit = 10.0 ** len(str(int(wanted))) / 10 if wanted >= 1 else 1.0
    while digit > wanted:
        digit /= 10
    length = float(f"{max(n for n in (1, 2, 5) if n * digit <= wanted) * digit:.6g}")
    return ScaleBar(per_pixel, length, unit, font_pt=18.0 if page is not None and page.kind == "slide" else 8.0)  # type: ignore[arg-type]
