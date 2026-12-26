"""要素種別ごとの設定セクション構築と更新データ生成。"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import replace
from typing import Literal

from PySide6.QtCore import Qt, Signal, SignalInstance
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from folica.model.document import MAX_SIDES, MIN_SIDES, Arrow, Box, Curve, Graph, Id, Item, Page, Picture, Project, Stroke, Text
from folica.model.outline import corner_changes

from ..theme import ThemePalette
from .fields import CheckField, ChoiceField, ColorField, FontField, HeadField, NumberField, SectionCard
from .missing import MissingNote
from .picture_cards import PictureCards, SliderField
from .sync_card import SyncCard

SelectionKind = Literal["page", "graph", "text", "box", "arrow", "curve", "picture", "group_or_mixed"]
DASH_OPTIONS = (("solid", "実線"), ("dash", "破線"), ("dot", "点線"))
ALIGN_OPTIONS = (("left", "左"), ("center", "中央"), ("right", "右"))
_DEFAULT_BOX_FILL, _DEFAULT_CURVE_FILL = "#E6EEF0", "#DBE9F4"
_DEFAULT_STROKE = Stroke(color="#0F4C5C", width_pt=1.0, dash="solid")
_SIZE_MIN, _SIZE_MAX = 4.0, 5000.0


def _common(values: list) -> tuple[object, bool]:
    if not values:
        return None, False
    return (values[0], False) if all(v == values[0] for v in values[1:]) else (None, True)


def _flag_state(flags: list[bool]) -> bool | None:
    return None if len(set(flags)) > 1 else flags[0]


def note_card(text: str, object_name: str = "inspectorNoteCard") -> QFrame:
    card = QFrame(objectName=object_name, frameShape=QFrame.Shape.NoFrame)
    card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
    lay = QVBoxLayout(card)
    lay.setContentsMargins(12, 10, 12, 10)
    lbl = QLabel(text, objectName="inspectorHint")
    lbl.setWordWrap(True)
    lay.addWidget(lbl)
    return card


def error_label(object_name: str = "") -> QLabel:
    lbl = QLabel("", objectName=object_name)
    lbl.setProperty("role", "errorNote")
    lbl.setWordWrap(True)
    lbl.hide()
    return lbl


def action_button(text: str, object_name: str = "") -> QPushButton:
    btn = QPushButton(text, objectName=object_name)
    btn.setProperty("role", "action")
    btn.setFixedHeight(30)
    btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    return btn


class BaseSection(QWidget):
    """全セクション共通のシグナル・補助インターフェース。"""

    page_size_committed = Signal(float, float)
    items_update_requested = Signal(dict)
    items_preview_requested = Signal(dict)  # つまみを動かしている間だけの、仮の見た目
    dimension_focus_changed = Signal(str)
    select_all_graphs_requested = Signal()
    group_requested = Signal()
    ungroup_requested = Signal()
    feature_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(24)
        # 積んだ中でいちばん高い欄に、ほかの欄の高さもそろうので、囲みが伸びないように上へ寄せる
        self._layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._cards: list[SectionCard] = []
        self._number_fields: list[NumberField] = []
        # 変更を作る前に呼ぶ。打っている途中の文字を確定させないと、古い文字で上書きしてしまう
        self.before_change: Callable[[], None] = lambda: None
        self._items: tuple[Item, ...] = ()
        self._page: Page | None = None

    def _card(self, title: str, *, icon_name: str | None = None) -> SectionCard:
        card = SectionCard(title, icon_name=icon_name)
        self._cards.append(card)
        self._layout.addWidget(card)
        return card

    def _num(self, card: SectionCard, label: str, unit: str, lo: float, hi: float, **kw) -> NumberField:
        field = NumberField(label, unit, lo, hi, **kw)
        field.before_commit = lambda: self.before_change()
        self._number_fields.append(field)
        card.body_layout.addWidget(field)
        return field

    def _slider(
        self, card: SectionCard, label: str, low: int, high: int, object_name: str, changes: Callable[[float], dict[Id, dict[str, object]]],
    ) -> SliderField:
        field = SliderField(label, low, high, object_name)
        field.before_commit = lambda: self.before_change()
        self._number_fields.append(field)
        card.body_layout.addWidget(field)
        field.previewed.connect(lambda v: self.items_preview_requested.emit(changes(v)))
        self._connect_choice(field.value_committed, lambda v: self._emit_if_any(changes(v)))
        return field

    def _emit_if_any(self, changes: dict[Id, dict[str, object]]) -> None:
        if changes:
            self.items_update_requested.emit(changes)

    def focused_axis(self) -> str:
        """今いる欄が位置か大きさなら、その名前(x・y・w・h)。"""
        return ""

    def _connect_choice(self, signal: SignalInstance, apply: Callable[[object], None]) -> None:
        """印・色・一覧から選ぶ欄をつなぐ。数の欄に打ちかけの値があれば、先に決めてから変える。"""

        def run(value: object) -> None:
            errors = self._commit_numbers()
            apply(value)
            self._show_errors(errors)

        signal.connect(run)

    def commit_pending(self) -> bool:
        """表示中の全 NumberField を短絡評価せずに確定する。"""
        errors = self._commit_numbers()
        self._show_errors(errors)
        return not errors

    @staticmethod
    def _show_errors(errors: list[tuple[NumberField, str]]) -> None:
        for field, msg in errors:
            field.set_error(True, msg)

    def _commit_numbers(self) -> list[tuple[NumberField, str]]:
        pending = [(f, f.line_edit.text()) for f in self._number_fields if f.isVisibleTo(self) and f.has_pending()]
        self.before_change()
        errors: list[tuple[NumberField, str]] = []
        for field, raw in pending:
            if field.line_edit.text() != raw:
                field.restore_pending(raw)
            if not field.commit():
                msg = field._error_label.text() if field._error_label is not None else ""
                errors.append((field, msg))
        return errors

    def update_icons(self, palette: ThemePalette) -> None:
        for card in self._cards:
            card.update_icon(palette)


class ItemSection(BaseSection):
    """Graph / Text / Box / Arrow / Curve 共通のセクション生成・更新。"""

    def __init__(self, kind: SelectionKind, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._kind = kind
        self._pos_card: SectionCard | None = None
        self._size_card: SectionCard | None = None
        self._x_field: NumberField | None = None
        self._y_field: NumberField | None = None
        self._w_field: NumberField | None = None
        self._h_field: NumberField | None = None
        self._ratio_check: CheckField | None = None
        self._stroke_check: CheckField | None = None
        self._each_ids: tuple[Id, ...] = ()  # 「角ごとに決める」を押した相手。選び直したら戻る
        self._build_ui()

    def _build_ui(self) -> None:
        if self._kind in ("graph", "text", "box", "picture"):
            self._pos_card = self._card("位置", icon_name="pos")
            pos_err = error_label()
            self._x_field = self._num(self._pos_card, "左から", "mm", -5000.0, 5000.0, object_name="itemXInput", error_label=pos_err)
            self._y_field = self._num(self._pos_card, "上から", "mm", -5000.0, 5000.0, object_name="itemYInput", error_label=pos_err)
            self._pos_card.body_layout.addWidget(pos_err)
            for axis, field in (("x", self._x_field), ("y", self._y_field)):
                field.committed.connect(lambda v, a=axis: self._emit_simple(a, v))
                field.focus_changed.connect(lambda f, a=axis: self.dimension_focus_changed.emit(a if f else ""))
        if self._kind in ("graph", "box", "picture"):
            self._size_card = self._card("大きさ", icon_name="size")
            size_err = error_label()
            self._w_field = self._num(self._size_card, "幅", "mm", _SIZE_MIN, _SIZE_MAX, object_name="itemWInput", error_label=size_err)
            self._h_field = self._num(self._size_card, "高さ", "mm", _SIZE_MIN, _SIZE_MAX, object_name="itemHInput", error_label=size_err)
            self._ratio_check = CheckField("縦と横の比を保つ", object_name="keepRatioCheck")
            self._connect_choice(self._ratio_check.value_committed, lambda v: self._emit_simple("keep_ratio", v))
            self._size_card.body_layout.addWidget(self._ratio_check)
            self._ratio_check.setVisible(self._kind != "picture")  # 画像は、いつも比を保つ
            self._size_card.body_layout.addWidget(size_err)
            for axis, field in (("w", self._w_field), ("h", self._h_field)):
                field.committed.connect(lambda v, a=axis: self._emit_resize(a, v))
                field.focus_changed.connect(lambda f, a=axis: self.dimension_focus_changed.emit(a if f else ""))
        self._locked_note = note_card("動かないようにしたものが入っています")
        self._layout.addWidget(self._locked_note)
        getattr(self, f"_build_{self._kind}_extra")()

    def focused_axis(self) -> str:
        fields = (("x", self._x_field), ("y", self._y_field), ("w", self._w_field), ("h", self._h_field))
        return next((axis for axis, f in fields if f is not None and f.line_edit.hasFocus() and f.isVisibleTo(self)), "")

    def _build_stroke(self, card: SectionCard, *, optional: bool) -> None:
        err = error_label()
        if optional:
            self._stroke_check = CheckField("線を描く", object_name="strokeEnabledCheck")
            self._connect_choice(self._stroke_check.value_committed, self._emit_stroke_enabled)
            card.body_layout.addWidget(self._stroke_check)
        self._stroke_color = ColorField("線の色", object_name="strokeColorButton")
        card.body_layout.addWidget(self._stroke_color)
        self._stroke_width = self._num(card, "太さ", "pt", 0.1, 50.0, object_name="strokeWidthInput", error_label=err)
        self._stroke_dash = ChoiceField("種類", DASH_OPTIONS, object_name="strokeDashCombo")
        card.body_layout.addWidget(self._stroke_dash)
        card.body_layout.addWidget(err)
        self._connect_choice(self._stroke_color.color_committed, lambda v: self._emit_stroke_attr("color", v))
        self._stroke_width.committed.connect(lambda v: self._emit_stroke_attr("width_pt", v))
        self._connect_choice(self._stroke_dash.choice_committed, lambda v: self._emit_stroke_attr("dash", v))

    def _build_fill(self, card: SectionCard, default_color: str, *, closed_only: bool) -> None:
        self._fill_check = CheckField("塗る", object_name="fillEnabledCheck")
        self._fill_color = ColorField("塗り", object_name="fillColorButton")
        card.body_layout.addWidget(self._fill_check)
        card.body_layout.addWidget(self._fill_color)
        self._connect_choice(
            self._fill_check.value_committed, lambda on: self._emit_fill_enabled(on, default_color, closed_only=closed_only),
        )
        self._connect_choice(self._fill_color.color_committed, lambda v: self._emit_fill_color(v, closed_only=closed_only))
        self._clear_slider = self._slider(card, "透明度", 0, 100, "clearnessSlider", self._clearness_changes)
        self._clear_slider.setToolTip("塗りだけが薄くなります。線と文字は変わりません")

    def _clearness_changes(self, value: float) -> dict[Id, dict[str, object]]:
        return {i.id: {"opacity": round(1 - value / 100, 2)} for i in self._items
                if isinstance(i, (Box, Curve)) and i.fill is not None and (isinstance(i, Box) or i.closed)}

    def _build_heads(self, card: SectionCard) -> None:
        self._heads = {"start": HeadField("始まり", "headStart"), "end": HeadField("終わり", "headEnd")}
        for side, field in self._heads.items():
            card.body_layout.addWidget(field)
            self._connect_choice(field.shape_committed, lambda v, s=side: self._emit_head(s, shape=v))
            self._connect_choice(field.size_committed, lambda v, s=side: self._emit_head(s, size=v))

    def _with_heads(self) -> list[Arrow | Curve]:
        return [i for i in self._items if isinstance(i, Arrow) or (isinstance(i, Curve) and not i.closed)]

    def _emit_head(self, side: str, **values: str) -> None:
        """side は start か end。形を「なし」にしても、前の形と大きさは覚えておく。"""
        if values.get("shape") == "":
            self._emit_if_any({i.id: {f"head_{side}": False} for i in self._with_heads()})
            return
        changes: dict[Id, dict[str, object]] = {}
        for i in self._with_heads():
            if "shape" in values or getattr(i, f"head_{side}"):
                changes[i.id] = {f"head_{side}": True, f"{side}_head": replace(getattr(i, f"{side}_head"), **values)}
        self._emit_if_any(changes)

    def _bind_heads(self) -> None:
        items = self._with_heads()
        for side, field in self._heads.items():
            field.setVisible(bool(items))
            on = [getattr(i, f"{side}_head") for i in items if getattr(i, f"head_{side}")]
            shape, _mixed = _common([getattr(i, f"{side}_head").shape if getattr(i, f"head_{side}") else "" for i in items])
            size, _mixed = _common([h.size for h in on])
            field.set_values(shape, size)

    def _build_graph_extra(self) -> None:
        card, err = self._card("グラフの文字"), error_label()
        self._graph_pt = self._num(card, "大きさ", "pt", 1.0, 500.0, allow_empty=True,
                                   placeholder="Graphica のまま", object_name="graphFontPtInput", error_label=err)
        self._graph_font = FontField("書体", allow_empty=True, empty_label="Graphica のまま", object_name="graphFontCombo")
        card.body_layout.addWidget(self._graph_font)
        card.body_layout.addWidget(err)
        self._graph_pt.committed.connect(lambda v: self._emit_simple("font_pt", v))
        self._connect_choice(self._graph_font.font_committed, lambda v: self._emit_simple("font", v))
        self.sync_card = SyncCard()
        self._cards.append(self.sync_card)
        self._layout.addWidget(self.sync_card)
        self._connect_choice(self.sync_card.toggled, lambda on: self.feature_requested.emit("sync_on" if on else "sync_off"))
        self._graphica_btn = action_button("Graphica で直す", "openGraphicaButton")
        self._graphica_btn.clicked.connect(lambda _c=False: self.feature_requested.emit("graphica"))
        self._layout.addWidget(self._graphica_btn)

    def _build_picture_extra(self) -> None:
        self.picture_cards = PictureCards(self)

    def _build_text_extra(self) -> None:
        card, err = self._card("文字"), error_label()
        self._text_pt = self._num(card, "大きさ", "pt", 1.0, 500.0, object_name="textSizePtInput", error_label=err)
        self._text_font = FontField("書体", object_name="textFontCombo")
        self._text_color = ColorField("色", object_name="textColorButton")
        self._text_align = ChoiceField("そろえ", ALIGN_OPTIONS, object_name="textAlignCombo")
        self._missing_note = MissingNote()
        for w in (self._text_font, self._text_color, self._text_align, err, self._missing_note):
            card.body_layout.addWidget(w)
        self._text_pt.committed.connect(lambda v: self._emit_text_attr("size_pt", v))
        self._connect_choice(self._text_font.font_committed, lambda v: self._emit_text_attr("font", v))
        self._connect_choice(self._text_color.color_committed, lambda v: self._emit_text_attr("color", v))
        self._connect_choice(self._text_align.choice_committed, lambda v: self._emit_text_attr("align", v))

    def _build_box_extra(self) -> None:
        card = self._card("見た目")
        self._build_fill(card, _DEFAULT_BOX_FILL, closed_only=False)
        self._build_stroke(card, optional=True)
        rad_err, txt_err = error_label(), error_label()
        self._radius_field = self._num(card, "角の丸み", "mm", 0.0, 5000.0, object_name="boxRadiusInput", error_label=rad_err)
        self._radius_field.committed.connect(lambda v: self._emit_if_any({i: corner_changes((v,) * 4) for i in self._rect_corners()}))
        self._each_corner = CheckField("角ごとに決める", object_name="eachCornerCheck")
        self._connect_choice(self._each_corner.value_committed, self._set_each_corner)
        card.body_layout.addWidget(self._each_corner)
        self._corner_fields = [
            self._num(card, label, "mm", 0.0, 5000.0, object_name=f"boxCorner{n}Input", error_label=rad_err)
            for n, label in enumerate(("左上", "右上", "右下", "左下"))]
        for n, field in enumerate(self._corner_fields):
            field.committed.connect(lambda v, n=n: self._emit_corner(n, v))
        card.body_layout.addWidget(rad_err)
        self._sides_slider = self._slider(
            card, "角の数", MIN_SIDES, MAX_SIDES, "sidesSlider", lambda v: {i.id: {"sides": round(v)} for i in self._items})
        self._sides_slider.slider.setPageStep(1)
        self._box_text_pt = self._num(card, "文字", "pt", 1.0, 500.0, object_name="boxTextSizeInput", error_label=txt_err)
        card.body_layout.addWidget(txt_err)
        self._box_text_pt.committed.connect(self._emit_box_text_pt)
        self._missing_note = MissingNote()
        card.body_layout.addWidget(self._missing_note)

    def _build_arrow_extra(self) -> None:
        card = self._card("線と矢じり")
        self._build_stroke(card, optional=False)
        self._build_heads(card)

    def _build_curve_extra(self) -> None:
        card = self._card("線と塗り")
        self._build_stroke(card, optional=True)
        self._build_heads(card)
        self._closed_check = CheckField("閉じる", object_name="curveClosedCheck")
        self._connect_choice(self._closed_check.value_committed, self._set_closed)
        card.body_layout.addWidget(self._closed_check)
        self._build_fill(card, _DEFAULT_CURVE_FILL, closed_only=True)

    def _set_closed(self, closed: object) -> None:
        self._emit_if_any({
            i.id: {"closed": closed} if closed or i.stroke is not None else {"closed": closed, "stroke": _DEFAULT_STROKE}
            for i in self._items if isinstance(i, Curve)})

    def _emit_simple(self, key: str, value: object) -> None:
        self._emit_if_any({item.id: {key: value} for item in self._items})

    def _emit_resize(self, axis: str, value: float | None) -> None:
        if value is None or not self._items:
            return
        changes: dict[Id, dict[str, object]] = {}
        for item in self._items:
            if not isinstance(item, (Graph, Box, Picture)) or item.locked:
                continue
            if item.keep_ratio and item.w > 0 and item.h > 0:
                other = "h" if axis == "w" else "w"
                other_val = value * (item.h / item.w) if axis == "w" else value * (item.w / item.h)
                if not math.isfinite(other_val) or not (_SIZE_MIN <= other_val <= _SIZE_MAX):
                    field = self._w_field if axis == "w" else self._h_field
                    if field is not None:
                        pv, pm = _common([getattr(i, axis) for i in self._items if isinstance(i, (Graph, Box, Picture))])
                        field.set_value(pv, mixed=pm, clear_error=False)
                        field.set_error(True, "縦横比を保つと、大きさが範囲（4〜5000 mm）を超えます")
                    return
                changes[item.id] = {axis: value, other: other_val}
            else:
                changes[item.id] = {axis: value}
        self._emit_if_any(changes)

    def _emit_text_attr(self, key: str, value: object) -> None:
        self._emit_if_any({i.id: {"text": replace(i.text, **{key: value})} for i in self._items if isinstance(i, Text)})

    def _emit_box_text_pt(self, value: float | None) -> None:
        if value is None:
            return
        self._emit_if_any({
            i.id: {"text": replace(i.text, size_pt=value)}
            for i in self._items if isinstance(i, Box) and i.text is not None
        })

    def _emit_fill_enabled(self, enabled: bool, default_color: str, *, closed_only: bool) -> None:
        targets = [i for i in self._items if isinstance(i, (Box, Curve)) and (not closed_only or (isinstance(i, Curve) and i.closed))]
        self._emit_if_any({i.id: {"fill": (i.fill or default_color) if enabled else None} for i in targets})

    def _emit_fill_color(self, color: str, *, closed_only: bool) -> None:
        targets = [i for i in self._items if isinstance(i, (Box, Curve)) and (not closed_only or (isinstance(i, Curve) and i.closed))]
        self._emit_if_any({i.id: {"fill": color} for i in targets})

    def _emit_stroke_enabled(self, enabled: bool) -> None:
        self._emit_if_any({i.id: {"stroke": (i.stroke or _DEFAULT_STROKE) if enabled else None} for i in self._items
                           if isinstance(i, Box) or (isinstance(i, Curve) and i.closed)})

    def _emit_stroke_attr(self, key: str, value: object) -> None:
        self._emit_if_any({
            i.id: {"stroke": replace(i.stroke, **{key: value})}
            for i in self._items if isinstance(i, (Box, Arrow, Curve)) and i.stroke is not None
        })

    def _rect_corners(self, items: tuple[Item, ...] | None = None) -> dict[Id, tuple[float, float, float, float]]:
        shown = self._items if items is None else items
        return {i.id: i.corners or (i.radius,) * 4 for i in shown if isinstance(i, Box) and i.kind == "rect"}

    def _emit_corner(self, index: int, value: float) -> None:
        self._emit_if_any({
            i: corner_changes((*old[:index], value, *old[index + 1:])) for i, old in self._rect_corners().items()})  # type: ignore[arg-type]

    def _set_each_corner(self, on: object) -> None:
        """付けただけでは、図は変わらない。外すと、いちばん大きい丸みに4つともそろえる。"""
        self._each_ids = tuple(i.id for i in self._items) if on else ()
        uneven = {i: c for i, c in self._rect_corners().items() if len(set(c)) > 1}
        if on or not uneven:
            self._bind_corners()
        else:
            self._emit_if_any({i: corner_changes((max(c),) * 4) for i, c in uneven.items()})

    def _bind_corners(self, items: tuple[Item, ...] | None = None) -> None:
        found = list(self._rect_corners(items).values())
        all_rect = len(found) == len(self._items)
        each = all_rect and (self._each_ids == tuple(i.id for i in self._items) or any(len(set(c)) > 1 for c in found))
        self._radius_field.setVisible(all_rect and not each)
        self._each_corner.setVisible(all_rect)
        self._each_corner.set_state(each)
        for n, field in enumerate(self._corner_fields):
            field.setVisible(each)
            if each:
                value, mixed = _common([c[n] for c in found])
                field.set_value(value, mixed=mixed)
        if all_rect:
            value, mixed = _common([c[0] for c in found])
            self._radius_field.set_value(value, mixed=mixed)

    def _bind_fills(self, items: list[Box] | list[Curve]) -> None:
        self._fill_check.set_state(_flag_state([i.fill is not None for i in items]))
        active = [i for i in items if i.fill is not None]
        self._fill_color.setVisible(bool(active))
        self._clear_slider.setVisible(bool(active))
        if active:
            color, mix = _common([i.fill for i in active])
            self._fill_color.set_color(color, mixed=mix)
            opacity, mix = _common([i.opacity for i in active])
            self._clear_slider.set_value(None if mix else (1 - opacity) * 100)

    def _bind_strokes(self, strokes: list[Stroke | None], *, optional: bool) -> None:
        if optional and self._stroke_check is not None:
            self._stroke_check.set_state(_flag_state([s is not None for s in strokes]))
        active = [s for s in strokes if s is not None]
        for w in (self._stroke_color, self._stroke_width, self._stroke_dash):
            w.setVisible(bool(active))
        if active:
            c, cm = _common([s.color for s in active])
            w, wm = _common([s.width_pt for s in active])
            d, dm = _common([s.dash for s in active])
            self._stroke_color.set_color(c, mixed=cm)
            self._stroke_width.set_value(w, mixed=wm)
            self._stroke_dash.set_value(d, mixed=dm)

    def bind(self, page: Page, items: tuple[Item, ...], projects: dict[Id, Project]) -> None:
        del projects
        self._page, self._items = page, items
        if self._kind in ("text", "box"):
            self._missing_note.show_for(items)
        has_locked, is_single = any(i.locked for i in items), len(items) == 1
        if self._pos_card is not None and self._x_field is not None and self._y_field is not None:
            self._pos_card.setVisible(is_single)
            self._pos_card.setEnabled(not has_locked)
            if is_single:
                self._x_field.set_value(items[0].x)  # type: ignore[attr-defined]
                self._y_field.set_value(items[0].y)  # type: ignore[attr-defined]
        if self._size_card is not None and self._w_field is not None and self._h_field is not None and self._ratio_check is not None:
            self._size_card.setEnabled(not has_locked)
            sized = [i for i in items if isinstance(i, (Graph, Box, Picture))]
            wv, wm = _common([i.w for i in sized])
            hv, hm = _common([i.h for i in sized])
            rv, rm = _common([i.keep_ratio for i in sized])
            self._w_field.set_value(wv, mixed=wm)
            self._h_field.set_value(hv, mixed=hm)
            self._ratio_check.set_state(None if rm else rv)
        self._locked_note.setVisible(has_locked and self._kind in ("graph", "text", "box", "picture"))

        if self._kind == "graph":
            graphs = [i for i in items if isinstance(i, Graph)]
            pv, pm = _common([i.font_pt for i in graphs])
            fv, fm = _common([i.font for i in graphs])
            self._graph_pt.set_value(pv, mixed=pm)
            self._graph_font.set_value(fv, mixed=fm, extra_fonts=tuple(i.font for i in graphs if i.font))
            self._graphica_btn.setVisible(is_single)
        elif self._kind == "picture":
            self.picture_cards.bind(items, _common)
        elif self._kind == "text":
            texts = [i.text for i in items if isinstance(i, Text)]
            pv, pm = _common([t.size_pt for t in texts])
            fv, fm = _common([t.font for t in texts])
            cv, cm = _common([t.color for t in texts])
            av, am = _common([t.align for t in texts])
            self._text_pt.set_value(pv, mixed=pm)
            self._text_font.set_value(fv, mixed=fm, extra_fonts=tuple(t.font for t in texts))
            self._text_color.set_color(cv, mixed=cm)
            self._text_align.set_value(av, mixed=am)
        elif self._kind == "box":
            boxes = [i for i in items if isinstance(i, Box)]
            self._bind_fills(boxes)
            self._bind_strokes([b.stroke for b in boxes], optional=True)
            self._bind_corners()
            all_polygon = all(b.kind == "polygon" for b in boxes)
            self._sides_slider.setVisible(all_polygon)
            if all_polygon:
                nv, nm = _common([b.sides for b in boxes])
                self._sides_slider.set_value(None if nm else nv)
            with_text = [b.text.size_pt for b in boxes if b.text is not None]
            self._box_text_pt.setVisible(bool(with_text))
            if with_text:
                tv, tm = _common(with_text)
                self._box_text_pt.set_value(tv, mixed=tm)
        elif self._kind == "arrow":
            arrows = [i for i in items if isinstance(i, Arrow)]
            self._bind_strokes([a.stroke for a in arrows], optional=False)
            self._bind_heads()
        elif self._kind == "curve":
            curves = [i for i in items if isinstance(i, Curve)]
            self._bind_strokes([c.stroke for c in curves], optional=True)
            self._stroke_check.setVisible(all(c.closed for c in curves))  # 開いた曲線は、線を消すと何も残らない
            self._closed_check.set_state(_flag_state([c.closed for c in curves]))
            self._bind_heads()
            closed_curves = [c for c in curves if c.closed]
            self._fill_check.setVisible(bool(closed_curves))
            if closed_curves:
                self._bind_fills(closed_curves)
            else:
                self._clear_slider.setVisible(False)
                self._fill_color.setVisible(False)

    def update_preview(self, page: Page, selected_ids: tuple[Id, ...]) -> None:
        by_id = {item.id: item for item in page.items}
        items = tuple(by_id[iid] for iid in selected_ids if iid in by_id)
        if not items:
            return
        if self._kind in ("text", "box"):
            self._missing_note.show_for(items)
        if self._kind == "box" and not any(f.line_edit.hasFocus() for f in (self._radius_field, *self._corner_fields)):
            self._bind_corners(items)
        if len(items) == 1 and self._x_field is not None and self._y_field is not None:
            for attr, field in (("x", self._x_field), ("y", self._y_field)):
                if not field.line_edit.hasFocus():
                    field.set_value(getattr(items[0], attr), clear_error=False)
        if self._w_field is not None and self._h_field is not None:
            sized = [i for i in items if isinstance(i, (Graph, Box, Picture))]
            if sized:
                for attr, field in (("w", self._w_field), ("h", self._h_field)):
                    if not field.line_edit.hasFocus():
                        val, mix = _common([getattr(i, attr) for i in sized])
                        field.set_value(val, mixed=mix, clear_error=False)
