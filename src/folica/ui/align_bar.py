"""中央カード上部の「そろえる帯」。"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QToolButton,
    QWidget,
)

from .icons import load_icon
from .theme import ThemePalette

_ALIGN_GROUPS = (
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
    """整列・間隔・サイズ合わせボタンと基準案内を並べる帯。"""

    align_clicked = Signal(str, str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("alignBarRow")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self._icon_buttons: list[tuple[QToolButton, str]] = []

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 5, 10, 5)
        layout.setSpacing(2)

        for group in _ALIGN_GROUPS:
            for align_id, icon_name, tooltip in group:
                btn = QToolButton()
                btn.setProperty("role", "icon")
                btn.setFixedSize(28, 28)
                btn.setToolTip(tooltip)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.clicked.connect(
                    lambda _checked=False, aid=align_id, label=tooltip: self.align_clicked.emit(aid, label),
                )
                self._icon_buttons.append((btn, icon_name))
                layout.addWidget(btn)
            divider = QFrame()
            divider.setFrameShape(QFrame.Shape.NoFrame)
            divider.setProperty("orientation", "verticalDivider")
            divider.setFixedSize(1, 18)
            layout.addWidget(divider)

        self.hint_label = QLabel("そろえるものを選んでください")
        self.hint_label.setObjectName("alignHint")
        layout.addWidget(self.hint_label)
        layout.addStretch(1)

    def update_icons(self, palette: ThemePalette) -> None:
        """現在の配色に合わせて整列アイコンを再生成する。"""
        for btn, icon_name in self._icon_buttons:
            btn.setIcon(load_icon(icon_name, size=18, color=palette.sub))
            btn.setIconSize(QSize(18, 18))
