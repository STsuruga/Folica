"""打っている文字のそばに出す、小さな文字の帯。"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QRectF, QSize, Qt, Signal
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QSizePolicy, QToolButton, QVBoxLayout, QWidget

from folica.model.document import Run

from .symbols import MAX_RECENT, SYMBOL_GROUPS, recent_symbols, remember_symbol

_COLUMNS = 14
_GAP_PX = 10.0
_EDGE_PX = 4.0
_BUTTONS = (
    ("super", "x²", "上付き (Ctrl+Shift+;)"),
    ("sub", "x₂", "下付き (Ctrl+Shift+−)"),
    ("bold", "B", "太字 (Ctrl+B)"),
    ("italic", "I", "斜体 (Ctrl+I)"),
)


def place_bar(target: QRectF, bar: QSize, area: QSize) -> tuple[int, int]:
    """帯の左上。文字の上、下、右、左の順に、area からはみ出さず文字に重ならない所を選ぶ。"""
    w, h = bar.width(), bar.height()
    max_x, max_y = max(_EDGE_PX, area.width() - w - _EDGE_PX), max(_EDGE_PX, area.height() - h - _EDGE_PX)

    def inside(value: float, limit: float) -> float:
        return max(_EDGE_PX, min(value, limit))

    x, y = inside(target.left() - 4.0, max_x), inside(target.top(), max_y)
    above, below = target.top() - _GAP_PX - h, target.bottom() + _GAP_PX
    right, left = target.right() + _GAP_PX, target.left() - _GAP_PX - w
    if _EDGE_PX <= above <= max_y:
        return round(x), round(above)
    if _EDGE_PX <= below <= max_y:
        return round(x), round(below)
    if _EDGE_PX <= right <= max_x:
        return round(right), round(y)
    if _EDGE_PX <= left <= max_x:
        return round(left), round(y)
    return round(x), round(inside(below, max_y))


class TextBar(QFrame):
    """上付き・下付き・太字・斜体・特殊文字。押しても、キーの行き先を奪わない。"""

    style_clicked = Signal(str)  # super / sub / bold / italic
    symbol_clicked = Signal(str)
    resized = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent, objectName="textBar")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)
        row = QHBoxLayout()
        row.setSpacing(2)
        self.style_buttons: dict[str, QToolButton] = {}
        for name, text, tip in _BUTTONS:
            button = self._button(text, tip, "textStyle", f"textBar_{name}")
            button.setCheckable(True)
            # 押しただけで見た目を変えない。今の書式に合わせて show_style が決める
            button.clicked.connect(lambda _c=False, key=name: self._on_style(key))
            font = button.font()
            font.setBold(name == "bold")
            font.setItalic(name == "italic")
            button.setFont(font)
            self.style_buttons[name] = button
            row.addWidget(button)
        self.symbols_button = self._button("Ω 特殊文字", "特殊文字の一覧を開く", "textStyle", "textBar_symbols")
        self.symbols_button.setCheckable(True)
        self.symbols_button.toggled.connect(self._toggle_palette)
        row.addWidget(self.symbols_button)
        row.addStretch(1)
        layout.addLayout(row)

        self.palette_box = QWidget(self)
        box = QVBoxLayout(self.palette_box)
        box.setContentsMargins(2, 0, 2, 2)
        box.setSpacing(1)
        self._recent_title = self._title("最近使った文字")
        self._recent_row = QHBoxLayout()
        self._recent_row.setSpacing(1)
        box.addWidget(self._recent_title)
        self.recent_buttons = [self._symbol_button("") for _ in range(MAX_RECENT)]
        for button in self.recent_buttons:
            self._recent_row.addWidget(button)
        self._recent_row.addStretch(1)
        box.addLayout(self._recent_row)
        for title, chars in SYMBOL_GROUPS:
            box.addWidget(self._title(title))
            grid = QGridLayout()
            grid.setSpacing(1)
            grid.setColumnStretch(_COLUMNS, 1)
            for index, ch in enumerate(chars):
                grid.addWidget(self._symbol_button(ch), index // _COLUMNS, index % _COLUMNS)
            box.addLayout(grid)
        self.palette_box.hide()
        layout.addWidget(self.palette_box)
        self._show_recent(recent_symbols())
        self.hide()

    def _button(self, text: str, tip: str, role: str, name: str = "") -> QToolButton:
        button = QToolButton(self, text=text, toolTip=tip, objectName=name)
        button.setProperty("role", role)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        return button

    def _symbol_button(self, ch: str) -> QToolButton:
        button = self._button(ch, "", "textSymbol")
        button.setFixedSize(25, 25)
        button.clicked.connect(lambda _c=False: self._on_symbol(button.text()))
        return button

    def _title(self, text: str) -> QLabel:
        label = QLabel(text, self.palette_box)
        label.setProperty("role", "unitLabel")
        label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        return label

    def _on_style(self, name: str) -> None:
        self.style_buttons[name].setChecked(not self.style_buttons[name].isChecked())
        self.style_clicked.emit(name)

    def _on_symbol(self, symbol: str) -> None:
        self.symbol_clicked.emit(symbol)
        self._show_recent(remember_symbol(symbol))

    def _show_recent(self, recent: str) -> None:
        self._recent_title.setVisible(bool(recent))
        for index, button in enumerate(self.recent_buttons):
            button.setText(recent[index] if index < len(recent) else "")
            button.setVisible(index < len(recent))
        self._fit()

    def _toggle_palette(self, opened: bool) -> None:
        self.palette_box.setVisible(opened)
        self._fit()

    def _fit(self) -> None:
        self.layout().activate()
        self.adjustSize()
        self.resized.emit()

    def close_palette(self) -> None:
        self.symbols_button.setChecked(False)

    def show_style(self, style: Run) -> None:
        """今の書式に合わせて、ボタンの押された見た目を変える。"""
        for name, checked in (("super", style.script == "super"), ("sub", style.script == "sub"),
                              ("bold", style.bold), ("italic", style.italic)):
            self.style_buttons[name].setChecked(checked)

    def event(self, event: QEvent) -> bool:
        # ボタンの間を押したとき、下の図に渡ると「外を押した」ことになり、編集が終わってしまう
        if event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease, QEvent.Type.MouseButtonDblClick,
                            QEvent.Type.MouseMove, QEvent.Type.Wheel):
            event.accept()
            return True
        return super().event(event)
