"""設定パネルで共通利用する入力部品。"""

from __future__ import annotations

import math
from collections.abc import Callable
from functools import cache

from PySide6.QtCore import QEvent, QObject, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontDatabase, QWheelEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..icons import load_icon
from ..theme import ThemePalette

MIXED_TEXT = "複数"  # 選んだものの値が違うとき、空の欄に薄く出す
STANDARD_FONTS: tuple[str, ...] = ("Arial", "Times New Roman", "Yu Gothic", "Meiryo")
COMMON_FONTS: tuple[str, ...] = ("Calibri", "Segoe UI", "Yu Mincho", "BIZ UDPGothic", "MS Gothic", "MS Mincho")  # あれば上に出す


def format_number(value: float) -> str:
    """小数 3 桁まで表示し、末尾の 0 と小数点を省く。"""
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


@cache
def installed_fonts() -> tuple[str, ...]:
    """この PC の書体。大きさを自由に変えられない古い形と、縦書き用の写しは除く。英字の名前を先に。"""
    names = (n for n in QFontDatabase.families() if not n.startswith("@") and QFontDatabase.isSmoothlyScalable(n))
    return tuple(sorted(names, key=lambda n: (not n.isascii(), n.casefold())))


def repolish(widget: QWidget) -> None:
    """動的プロパティ変更後に QSS スタイルを再適用する。"""
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


def range_error_message(min_value: float, max_value: float, *, exclusive_min: bool, unit: str) -> str:
    lo, hi = format_number(min_value), format_number(max_value)
    suffix = f" {unit}" if unit else ""
    if exclusive_min:
        return f"{lo} より大きく、{hi}{suffix}までの数を入れてください"
    return f"{lo} から {hi}{suffix}までの数を入れてください"


def _row_with_label(parent: QWidget, label: str) -> QHBoxLayout:
    layout = QHBoxLayout(parent)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(8)
    lbl = QLabel(label)
    lbl.setProperty("role", "fieldLabel")
    lbl.setFixedWidth(56)
    layout.addWidget(lbl)
    return layout


HEAD_OPTIONS = (
    ("", "なし"), ("triangle", "三角"), ("stealth", "細い三角"), ("arrow", "開いた矢"), ("diamond", "ひし形"), ("oval", "丸"))
HEAD_SIZE_OPTIONS = (("s", "小"), ("m", "中"), ("l", "大"))


class _ListBox(QComboBox):
    """一覧から選ぶ欄。設定をホイールで送ったとき、通りすがりに値が変わらないようにする。"""

    def __init__(self, object_name: str) -> None:
        super().__init__(objectName=object_name)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        # 長い書体の名前で、設定の幅が広がらないようにする
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(4)

    def wheelEvent(self, event: QWheelEvent) -> None:
        event.ignore()


class NumberField(QWidget):
    """ラベル・数値入力欄・単位を 1 つにまとめた共通入力部品。"""

    committed = Signal(object)  # float | None
    focus_changed = Signal(bool)

    def __init__(
        self, label: str, unit: str, min_value: float, max_value: float, *,
        exclusive_min: bool = False, allow_empty: bool = False, placeholder: str = "",
        object_name: str = "", error_label: QLabel | None = None, parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._unit, self._min_value, self._max_value = unit, min_value, max_value
        self._exclusive_min, self._allow_empty = exclusive_min, allow_empty
        self._error_label = error_label
        self._placeholder = placeholder
        self._value: float | None = None
        self.before_commit: Callable[[], None] = lambda: None  # 決まった値を知らせる直前に呼ぶ
        self._mixed, self._shown_text, self._syncing, self._has_error = False, "", False, False

        layout = _row_with_label(self, label)
        self.line_edit = QLineEdit(objectName=object_name, placeholderText=placeholder)
        self.line_edit.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.line_edit.editingFinished.connect(self.commit)
        self.line_edit.textEdited.connect(lambda _t: self.set_error(False))
        self.line_edit.installEventFilter(self)
        layout.addWidget(self.line_edit, stretch=1)
        unit_lbl = QLabel(unit)
        unit_lbl.setProperty("role", "unitLabel")
        if unit:
            unit_lbl.setMinimumWidth(24)  # mm・pt・% で、枠の右端をそろえる
        layout.addWidget(unit_lbl)

    @property
    def has_error(self) -> bool:
        return self._has_error

    def has_pending(self) -> bool:
        return self.line_edit.isModified() or self.line_edit.text() != self._shown_text

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.line_edit:
            if event.type() == QEvent.Type.FocusIn:
                self.focus_changed.emit(True)
            elif event.type() == QEvent.Type.FocusOut:
                self.focus_changed.emit(False)
        return super().eventFilter(watched, event)

    def _set_text_silent(self, text: str) -> None:
        self._syncing = True
        try:
            self.line_edit.setText(text)
            self.line_edit.setModified(False)
        finally:
            self._syncing = False

    def set_error(self, has_error: bool, message: str = "") -> None:
        self._has_error = has_error
        if bool(self.line_edit.property("error")) != has_error:
            self.line_edit.setProperty("error", has_error)
            repolish(self.line_edit)
        if self._error_label is None:
            return
        if has_error:
            self._error_label.setText(message)
            self._error_label.show()
        elif self._error_label.isVisible() and not self._sibling_has_error():
            self._error_label.clear()
            self._error_label.hide()

    def _sibling_has_error(self) -> bool:
        parent = self.parentWidget()
        if parent is None:
            return False
        return any(
            f is not self and f._error_label is self._error_label and f.has_error
            for f in parent.findChildren(NumberField)
        )

    def revert(self, message: str = "") -> None:
        self._set_text_silent(self._shown_text)
        if message:
            self.set_error(True, message)

    def _parse(self, raw: str) -> tuple[bool, float | None]:
        text = raw.strip()
        if not text:
            return (True, None) if self._allow_empty else (False, None)
        try:
            value = float(text)
        except ValueError:
            return False, None
        if not math.isfinite(value):
            return False, None
        too_low = value <= self._min_value if self._exclusive_min else value < self._min_value
        return (False, None) if (too_low or value > self._max_value) else (True, value)

    def restore_pending(self, text: str) -> None:
        self._syncing = True
        try:
            self.line_edit.setText(text)
            self.line_edit.setModified(True)
        finally:
            self._syncing = False

    def commit(self) -> bool:
        if self._syncing or not self.isEnabled() or not self.has_pending():
            return True
        ok, parsed = self._parse(self.line_edit.text())
        if not ok:
            self.revert(range_error_message(self._min_value, self._max_value, exclusive_min=self._exclusive_min, unit=self._unit))
            return False
        self.set_error(False)
        # 値が違うときの空の欄に、打って消しただけなら、それぞれの値を残す(set_value が _value を None にしている)
        unchanged = (parsed is None and self._value is None) or (
            parsed is not None and self._value is not None and math.isclose(parsed, self._value, rel_tol=0.0, abs_tol=1e-9)
        )
        if unchanged:
            self._set_text_silent(self._shown_text)
            return True
        self._value, self._mixed = parsed, False
        self._shown_text = "" if parsed is None else format_number(parsed)
        self._set_text_silent(self._shown_text)
        self.before_commit()
        self.committed.emit(parsed)
        # 受け側で縦横比の範囲外などの差し戻しが起きた場合も False を返す
        return not self._has_error

    def set_value(self, value: float | None, *, mixed: bool = False, clear_error: bool = True) -> None:
        self._value = None if mixed else value
        self._mixed = mixed
        self.line_edit.setPlaceholderText(MIXED_TEXT if mixed else self._placeholder)
        self._shown_text = "" if (mixed or value is None) else format_number(value)
        self._set_text_silent(self._shown_text)
        if clear_error:
            self.set_error(False)


class ColorField(QWidget):
    """色見本ボタンと #RRGGBB 表示を組み合わせた色選択部品。"""

    color_committed = Signal(str)

    def __init__(self, label: str, *, object_name: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._color: str | None = "#000000"
        layout = _row_with_label(self, label)
        self.swatch_button = QPushButton("", objectName=object_name)
        self.swatch_button.setProperty("role", "colorSwatch")
        self.swatch_button.setFixedSize(40, 24)
        self.swatch_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.swatch_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.swatch_button.clicked.connect(lambda _c=False: self._on_clicked())
        layout.addWidget(self.swatch_button)
        self.code_label = QLabel("")
        self.code_label.setProperty("role", "unitLabel")
        layout.addWidget(self.code_label, stretch=1)

    def _pick_color(self, initial: QColor) -> QColor:
        return QColorDialog.getColor(initial, self, "色を選ぶ")

    def _on_clicked(self) -> None:
        chosen = self._pick_color(QColor(self._color) if self._color else QColor("#FFFFFF"))
        if chosen.isValid():
            hex_color = chosen.name().upper()
            self.set_color(hex_color)
            self.color_committed.emit(hex_color)

    def set_color(self, color: str | None, *, mixed: bool = False) -> None:
        self._color = None if mixed else color
        if mixed or color is None:
            self.swatch_button.setStyleSheet("")
            self.code_label.setText(MIXED_TEXT if mixed else "なし")
        else:
            upper = color.upper()
            self.swatch_button.setStyleSheet(f"background-color: {upper};")
            self.code_label.setText(upper)


class FontField(QWidget):
    """PC に導入済みかを確認して書体一覧を出す選択部品。"""

    font_committed = Signal(object)  # str | None

    def __init__(
        self, label: str, *, allow_empty: bool = False, empty_label: str = "Graphica のまま",
        object_name: str = "", parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._allow_empty, self._empty_label = allow_empty, empty_label
        self._installed = {name.lower() for name in QFontDatabase.families()}
        self._syncing = False
        layout = _row_with_label(self, label)
        self.combo = _ListBox(object_name)
        self.combo.setPlaceholderText(MIXED_TEXT)
        self.combo.setMaxVisibleItems(20)
        self._used: tuple[str, ...] | None = None
        self.combo.currentIndexChanged.connect(self._on_index_changed)
        layout.addWidget(self.combo, stretch=1)

    def _on_index_changed(self, index: int) -> None:
        if not self._syncing and index >= 0:
            self.font_committed.emit(self.combo.itemData(index))

    def set_value(self, value: str | None, *, mixed: bool = False, extra_fonts: tuple[str, ...] = ()) -> None:
        used = tuple(f for f in dict.fromkeys((*extra_fonts, value)) if f)
        self._syncing = True
        try:
            if used != self._used:
                self._fill(used)
            self.combo.setCurrentIndex(-1 if mixed else self.combo.findData(value))
        finally:
            self._syncing = False

    def _fill(self, used: tuple[str, ...]) -> None:
        self._used = used
        everything = installed_fonts()
        self.combo.clear()
        if self._allow_empty:
            self.combo.addItem(self._empty_label, None)
        top = tuple(dict.fromkeys((*STANDARD_FONTS, *(f for f in COMMON_FONTS if f in everything), *used)))
        for name in top:
            self.combo.addItem(name if name.lower() in self._installed else f"{name} (この PC に無い)", name)
        self.combo.insertSeparator(self.combo.count())
        for name in everything:
            if name not in top:
                self.combo.addItem(name, name)


class ChoiceField(QWidget):
    """線の種類や文字のそろえを選ぶドロップダウン部品。"""

    choice_committed = Signal(str)

    def __init__(self, label: str, options: tuple[tuple[str, str], ...], *, object_name: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._syncing = False
        layout = _row_with_label(self, label)
        self.combo = _ListBox(object_name)
        self.combo.setPlaceholderText(MIXED_TEXT)
        for value, text in options:
            self.combo.addItem(text, value)
        self.combo.currentIndexChanged.connect(self._on_index_changed)
        layout.addWidget(self.combo, stretch=1)

    def _on_index_changed(self, index: int) -> None:
        if not self._syncing and index >= 0:
            self.choice_committed.emit(str(self.combo.itemData(index)))

    def set_value(self, value: str | None, *, mixed: bool = False) -> None:
        self._syncing = True
        try:
            self.combo.setCurrentIndex(-1 if mixed or value is None else self.combo.findData(value))
        finally:
            self._syncing = False


class HeadField(QWidget):
    """線の端の形と大きさを、1行で選ぶ欄。"""

    shape_committed = Signal(str)  # 付けないときは空
    size_committed = Signal(str)

    def __init__(self, label: str, object_name: str) -> None:
        super().__init__()
        layout = _row_with_label(self, label)
        self.shape, self.size_box = _ListBox(f"{object_name}Shape"), _ListBox(f"{object_name}Size")
        self._syncing = False
        for box, options, signal in (
            (self.shape, HEAD_OPTIONS, self.shape_committed), (self.size_box, HEAD_SIZE_OPTIONS, self.size_committed),
        ):
            box.setPlaceholderText(MIXED_TEXT)
            for value, text in options:
                box.addItem(text, value)
            box.currentIndexChanged.connect(lambda i, b=box, s=signal: None if self._syncing or i < 0 else s.emit(str(b.itemData(i))))
        self.size_box.setFixedWidth(64)
        self.size_box.setToolTip("大きさ")
        layout.addWidget(self.shape, stretch=1)
        layout.addWidget(self.size_box)

    def set_values(self, shape: str | None, size: str | None) -> None:
        """None は、選んだものの値が違うとき。付けないときは、大きさを出さない。"""
        self._syncing = True
        try:
            self.shape.setCurrentIndex(-1 if shape is None else self.shape.findData(shape))
            self.size_box.setCurrentIndex(-1 if size is None else self.size_box.findData(size))
            self.size_box.setVisible(shape != "")
        finally:
            self._syncing = False


class CheckField(QCheckBox):
    """混在状態(None)も表せるチェックボックス。"""

    value_committed = Signal(bool)

    def __init__(self, text: str, *, object_name: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        if object_name:
            self.setObjectName(object_name)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(self._on_clicked)

    def _on_clicked(self, checked: bool) -> None:
        if self.isTristate():
            self.setTristate(False)
            self.setChecked(True)
            self.value_committed.emit(True)
        else:
            self.value_committed.emit(checked)

    def set_state(self, value: bool | None) -> None:
        self.setTristate(value is None)
        if value is None:
            self.setCheckState(Qt.CheckState.PartiallyChecked)
        else:
            self.setChecked(value)


class SectionCard(QFrame):
    """設定パネル内の囲み枠（任意でアイコン付き見出しを持つ）。"""

    def __init__(self, title: str, *, icon_name: str | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("inspectorGroupCard")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self._icon_name = icon_name
        self._icon_label: QLabel | None = None
        self.body_layout = QVBoxLayout(self)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(8)

        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(6)
        if icon_name:
            self._icon_label = QLabel()
            self._icon_label.setFixedSize(16, 16)
            head.addWidget(self._icon_label)
        title_lbl = QLabel(title, objectName="inspectorGroupTitle")
        head.addWidget(title_lbl)
        head.addStretch(1)
        self.body_layout.addLayout(head)

    def update_icon(self, palette: ThemePalette) -> None:
        if self._icon_name and self._icon_label is not None:
            self._icon_label.setPixmap(load_icon(self._icon_name, size=16, color=palette.accent).pixmap(QSize(16, 16)))
