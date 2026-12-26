"""中央カード上部の「そろえる帯」。"""

from __future__ import annotations

from html import escape

from PySide6.QtCore import QEvent, QObject, QSize, Qt, Signal
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QToolButton,
    QWidget,
)

from folica.model.arrange import AlignOp, can_run_arrange

from .icons import load_icon
from .theme import ThemePalette

_KEEP_TEXT, _KEEP_TIP = "基準を動かさない", "オフにすると、選んだ全体を基準にします"
_TO_PAGE_TEXT, _USE_FRAMES_TEXT = "シートに合わせる", "グラフは軸の枠でそろえる"
_TO_PAGE_TIP, _USE_FRAMES_TIP = "シートを基準にします", "オフにすると、目盛りの文字も含めてそろえます"
# 帯に入りきらないときに、上から順に試す(名前の幅の上限 px、名前の後、印の文字)。帯の中身で窓を広げない。
_FIT_LEVELS = (
    (150, "(動かない)", _KEEP_TEXT, _TO_PAGE_TEXT, _USE_FRAMES_TEXT),
    (70, "(動かない)", _KEEP_TEXT, _TO_PAGE_TEXT, _USE_FRAMES_TEXT),
    (70, "(動かない)", "動かさない", "シート", "軸の枠"),
    (56, "", "動かさない", "シート", "軸の枠"),
    (36, "", "固定", "シート", "軸の枠"),
)

_ALIGN_GROUPS: tuple[tuple[tuple[AlignOp, str, str], ...], ...] = (
    (
        ("l", "al", "左をそろえる"),
        ("c", "ac", "左右の中心をそろえる"),
        ("r", "ar", "右をそろえる"),
    ),
    (
        ("t", "at", "上をそろえる"),
        ("m", "am", "上下の中心をそろえる"),
        ("b", "ab", "下をそろえる"),
    ),
    (
        ("dh", "dh", "左右の間隔をそろえる"),
        ("dv", "dv", "上下の間隔をそろえる"),
        ("sw", "sw", "幅をそろえる"),
        ("sh", "sh", "高さをそろえる"),
    ),
)


class AlignBar(QFrame):
    """整列・間隔・サイズ合わせボタンと基準案内・切り替え印を並べる帯。"""

    align_clicked = Signal(str, str)
    align_hovered = Signal(str)
    align_hover_ended = Signal()
    keep_first_changed = Signal(bool)
    to_page_changed = Signal(bool)
    use_frames_changed = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("alignBarRow")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self._icon_buttons: list[tuple[QToolButton, str]] = []
        self.align_buttons: dict[str, QToolButton] = {}
        self._btn_ops: dict[QObject, AlignOp] = {}
        self._hovered_op: AlignOp | None = None
        self._basis_name: str | None = None
        self._has_margins = False

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 4, 12, 4)
        layout.setSpacing(4)

        for group in _ALIGN_GROUPS:
            for align_id, icon_name, tooltip in group:
                btn = QToolButton()
                btn.setProperty("role", "icon")
                btn.setFixedSize(32, 32)
                btn.setToolTip(tooltip)
                btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.installEventFilter(self)
                btn.clicked.connect(
                    lambda _checked=False, aid=align_id, label=tooltip: self._on_button_clicked(aid, label),
                )
                self._icon_buttons.append((btn, icon_name))
                self.align_buttons[align_id] = btn
                self._btn_ops[btn] = align_id
                layout.addWidget(btn)
            divider = QFrame()
            divider.setFrameShape(QFrame.Shape.NoFrame)
            divider.setProperty("orientation", "verticalDivider")
            divider.setFixedSize(1, 16)
            layout.addWidget(divider)

        self.hint_label = QLabel("選択なし")
        self.hint_label.setObjectName("alignHint")
        layout.addWidget(self.hint_label)

        self.basis_label = QLabel("")
        self.basis_label.setObjectName("alignBasisLabel")
        self.basis_label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.basis_label)

        self.keep_first_checkbox = QCheckBox(_KEEP_TEXT)
        self.keep_first_checkbox.setObjectName("alignKeepFirstCheck")
        self.keep_first_checkbox.setChecked(True)
        self.keep_first_checkbox.setToolTip(_KEEP_TIP)
        self.keep_first_checkbox.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.keep_first_checkbox.setCursor(Qt.CursorShape.PointingHandCursor)
        self.keep_first_checkbox.toggled.connect(self.keep_first_changed.emit)
        layout.addWidget(self.keep_first_checkbox)

        self.to_page_checkbox = QCheckBox(_TO_PAGE_TEXT)
        self.to_page_checkbox.setObjectName("alignToPageCheck")
        self.to_page_checkbox.setChecked(False)
        self.to_page_checkbox.setToolTip(_TO_PAGE_TIP)
        self.to_page_checkbox.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.to_page_checkbox.setCursor(Qt.CursorShape.PointingHandCursor)
        self.to_page_checkbox.toggled.connect(self.to_page_changed.emit)
        layout.addSpacing(4)
        layout.addWidget(self.to_page_checkbox)

        self.use_frames_checkbox = QCheckBox(_USE_FRAMES_TEXT)
        self.use_frames_checkbox.setObjectName("alignUseFramesCheck")
        self.use_frames_checkbox.setChecked(True)
        self.use_frames_checkbox.setToolTip(_USE_FRAMES_TIP)
        self.use_frames_checkbox.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.use_frames_checkbox.setCursor(Qt.CursorShape.PointingHandCursor)
        self.use_frames_checkbox.toggled.connect(self.use_frames_changed.emit)
        layout.addSpacing(4)
        layout.addWidget(self.use_frames_checkbox)
        layout.addStretch(1)

        self.update_state(unit_count=0, basis_name=None, has_graph=False)

    @property
    def keep_first(self) -> bool:
        """「基準を動かさない」のチェック状態を返す。"""
        return self.keep_first_checkbox.isChecked()

    @property
    def to_page(self) -> bool:
        """「ページに合わせる」のチェック状態を返す。"""
        return self.to_page_checkbox.isChecked()

    @property
    def use_frames(self) -> bool:
        """「グラフは軸の枠でそろえる」のチェック状態を返す。"""
        return self.use_frames_checkbox.isChecked()

    def _on_button_clicked(self, align_id: AlignOp, label: str) -> None:
        self._hovered_op = None
        self.align_hover_ended.emit()
        self.align_clicked.emit(align_id, label)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        op = self._btn_ops.get(watched)
        if op is not None:
            btn = self.align_buttons[op]
            if event.type() == QEvent.Type.Enter and btn.isEnabled():
                self._hovered_op = op
                self.align_hovered.emit(op)
            elif event.type() == QEvent.Type.Leave:
                if self._hovered_op == op:
                    self._hovered_op = None
                self.align_hover_ended.emit()
        return super().eventFilter(watched, event)

    def update_state(self, *, unit_count: int, basis_name: str | None, has_graph: bool, has_margins: bool = False) -> None:
        """選んだ単位の数・基準名・グラフの有無に合わせてボタンと表示を更新する。"""
        for op, btn in self.align_buttons.items():
            enabled = can_run_arrange(unit_count, op)
            btn.setEnabled(enabled)
            if self._hovered_op == op and not enabled:
                self._hovered_op = None
                self.align_hover_ended.emit()

        if unit_count == 0:
            self.hint_label.setVisible(True)
            self.basis_label.setVisible(False)
            self.keep_first_checkbox.setVisible(False)
            self.to_page_checkbox.setVisible(False)
            self.use_frames_checkbox.setVisible(False)
            return

        self._has_margins = has_margins
        self.hint_label.setVisible(False)
        # 基準ごと動かすときは、基準になるものが無い
        self.basis_label.setVisible(unit_count == 1 or self.to_page or self.keep_first)
        self.keep_first_checkbox.setVisible(unit_count >= 2)
        self.keep_first_checkbox.setEnabled(not self.to_page)
        self._basis_name = None if unit_count == 1 or self.to_page else (basis_name or "")
        self.to_page_checkbox.setVisible(unit_count >= 2)
        self.use_frames_checkbox.setVisible(has_graph)
        self._fit_contents()

    def minimumSizeHint(self) -> QSize:
        return QSize(0, super().minimumSizeHint().height())

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit_contents()

    def _fit_contents(self) -> None:
        """今の幅に入るように、名前と印の文字を縮める。縮めた名前は、マウスを乗せると全部出す。"""
        layout = self.layout()
        if layout is None:
            return
        for name_px, note, keep_text, page_text, frames_text in _FIT_LEVELS:
            self.keep_first_checkbox.setText(keep_text)
            self.to_page_checkbox.setText(page_text)
            self.use_frames_checkbox.setText(frames_text)
            if self._basis_name is None:
                self.basis_label.setText("基準: 余白" if self._has_margins else "基準: シート")
                self.basis_label.setToolTip("")
            else:
                metrics = self.basis_label.fontMetrics()
                shown = metrics.elidedText(self._basis_name, Qt.TextElideMode.ElideMiddle, name_px)
                self.basis_label.setText(f"基準: {shown}{note}")
                self.basis_label.setToolTip(f"<qt>{escape(self._basis_name)}</qt>" if shown != self._basis_name else "")
            layout.invalidate()
            if layout.minimumSize().width() <= self.width():
                return

    def update_icons(self, palette: ThemePalette) -> None:
        """現在の配色に合わせて整列アイコンを再生成する。"""
        for btn, icon_name in self._icon_buttons:
            btn.setIcon(load_icon(icon_name, size=18, color=palette.sub, disabled_color=palette.strong))
            btn.setIconSize(QSize(18, 18))
