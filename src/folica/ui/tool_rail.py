"""左端の道具バー。"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .icons import load_icon
from .theme import ThemePalette

_TOOL_GROUPS = (
    (
        ("select", "選択", "pointer", "選択 (V)"),
        ("direct", "ダイレクト", "pointer2", "ダイレクト (A)"),
    ),
    (
        ("graph", "グラフ", "chart-line", "グラフ (G)"),
        ("text", "文字", "typography", "文字 (T)"),
        ("arrow", "矢印", "arrow", "矢印 (L)"),
        ("rect", "四角", "rect", "四角 (R)"),
        ("ellipse", "丸", "circle", "丸 (O)"),
        ("curve", "曲線", "curve", "曲線 (P)"),
        ("image", "画像", "photo", "画像 (I)"),
    ),
    (("parts", "部品集", "puzzle", "部品集"),),
)


class ToolRail(QFrame):
    """幅 72 px の縦スクロール可能な道具バー。"""

    tool_clicked = Signal(str, str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("toolRail")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFixedWidth(72)
        self._icon_buttons: list[tuple[QToolButton, str]] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea(widgetResizable=True, frameShape=QFrame.Shape.NoFrame)
        scroll.setObjectName("toolRailScroll")
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        content = QWidget()
        content.setObjectName("toolRailContent")
        # 左右余白 2px・ボタン幅 60px にし、スクロールバー表示時でも「ダイレクト」が切れない余裕を残す
        layout = QVBoxLayout(content)
        layout.setContentsMargins(2, 4, 2, 4)
        layout.setSpacing(2)

        for group_idx, group in enumerate(_TOOL_GROUPS):
            if group_idx > 0:
                divider = QFrame()
                divider.setFrameShape(QFrame.Shape.NoFrame)
                divider.setProperty("orientation", "horizontalDivider")
                divider.setFixedSize(40, 1)
                layout.addWidget(divider, alignment=Qt.AlignmentFlag.AlignHCenter)
            for tool_id, label, icon_name, tooltip in group:
                btn = QToolButton(text=label, toolButtonStyle=Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
                btn.setProperty("role", "tool")
                btn.setFixedWidth(60)
                btn.setMinimumHeight(44)
                btn.setToolTip(tooltip)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.clicked.connect(
                    lambda _checked=False, tid=tool_id, name=label: self.tool_clicked.emit(tid, name),
                )
                self._icon_buttons.append((btn, icon_name))
                layout.addWidget(btn, alignment=Qt.AlignmentFlag.AlignHCenter)

        layout.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll)

    def update_icons(self, palette: ThemePalette) -> None:
        """現在の配色に合わせて道具アイコンを再生成する。"""
        for btn, icon_name in self._icon_buttons:
            btn.setIcon(load_icon(icon_name, size=20, color=palette.sub))
            btn.setIconSize(QSize(20, 20))
