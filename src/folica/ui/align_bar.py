"""中央カード上部の「そろえる帯」。"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QSize, Qt, Signal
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
        ("dh", "dh", "左右の間隔を同じにする"),
        ("dv", "dv", "上下の間隔を同じにする"),
        ("sw", "sw", "幅をそろえる"),
        ("sh", "sh", "高さをそろえる"),
    ),
)


class AlignBar(QFrame):
    """整列・間隔・サイズ合わせボタンと基準案内・切り替え印を並べる帯。"""

    align_clicked = Signal(str, str)
    align_hovered = Signal(str)
    align_hover_ended = Signal()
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

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 5, 10, 5)
        layout.setSpacing(2)

        for group in _ALIGN_GROUPS:
            for align_id, icon_name, tooltip in group:
                btn = QToolButton()
                btn.setProperty("role", "icon")
                btn.setFixedSize(28, 28)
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
            divider.setFixedSize(1, 18)
            layout.addWidget(divider)

        self.hint_label = QLabel("そろえるものを選んでください")
        self.hint_label.setObjectName("alignHint")
        layout.addWidget(self.hint_label)

        self.basis_label = QLabel("")
        self.basis_label.setObjectName("alignBasisLabel")
        layout.addWidget(self.basis_label)

        self.to_page_checkbox = QCheckBox("ページに合わせる")
        self.to_page_checkbox.setObjectName("alignToPageCheck")
        self.to_page_checkbox.setChecked(False)
        self.to_page_checkbox.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.to_page_checkbox.setCursor(Qt.CursorShape.PointingHandCursor)
        self.to_page_checkbox.toggled.connect(self.to_page_changed.emit)
        layout.addSpacing(4)
        layout.addWidget(self.to_page_checkbox)

        self.use_frames_checkbox = QCheckBox("グラフは軸の枠でそろえる")
        self.use_frames_checkbox.setObjectName("alignUseFramesCheck")
        self.use_frames_checkbox.setChecked(True)
        self.use_frames_checkbox.setToolTip("外すと、目盛りの文字まで含めた外側でそろえます")
        self.use_frames_checkbox.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.use_frames_checkbox.setCursor(Qt.CursorShape.PointingHandCursor)
        self.use_frames_checkbox.toggled.connect(self.use_frames_changed.emit)
        layout.addSpacing(4)
        layout.addWidget(self.use_frames_checkbox)
        layout.addStretch(1)

        self.update_state(unit_count=0, basis_name=None, has_graph=False)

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

    def update_state(self, *, unit_count: int, basis_name: str | None, has_graph: bool) -> None:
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
            self.to_page_checkbox.setVisible(False)
            self.use_frames_checkbox.setVisible(False)
            return

        self.hint_label.setVisible(False)
        self.basis_label.setVisible(True)
        if unit_count == 1 or self.to_page:
            self.basis_label.setText("基準: ページ")
        else:
            self.basis_label.setText(f"基準: {basis_name}(動かない)")
        self.to_page_checkbox.setVisible(unit_count >= 2)
        self.use_frames_checkbox.setVisible(has_graph)

    def update_icons(self, palette: ThemePalette) -> None:
        """現在の配色に合わせて整列アイコンを再生成する。"""
        for btn, icon_name in self._icon_buttons:
            btn.setIcon(load_icon(icon_name, size=18, color=palette.sub, disabled_color=palette.strong))
            btn.setIconSize(QSize(18, 18))
