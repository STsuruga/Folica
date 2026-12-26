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


TOOL_LABELS: dict[str, str] = {tool_id: label for group in _TOOL_GROUPS for tool_id, label, _icon, _tip in group}


class ToolRail(QFrame):
    """幅 72 px の縦スクロール可能な道具バー。"""

    tool_clicked = Signal(str, str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("toolRail")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFixedWidth(72)
        self._icon_buttons: list[tuple[str, QToolButton, str]] = []
        self._active_tool_id: str = "select"
        self._last_palette: ThemePalette | None = None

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
                self._icon_buttons.append((tool_id, btn, icon_name))
                layout.addWidget(btn, alignment=Qt.AlignmentFlag.AlignHCenter)

        layout.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll)
        self.set_active_tool("select")

    @property
    def active_tool_id(self) -> str:
        """現在アクティブ表示の道具 ID を返す。"""
        return self._active_tool_id

    def set_active_tool(self, tool_id: str) -> None:
        """指定された道具ボタンをアクティブ表示にし、アイコン色を更新する。"""
        if not any(tid == tool_id for tid, _btn, _icon in self._icon_buttons):
            raise ValueError(f"未定義の道具 ID です: {tool_id}")
        self._active_tool_id = tool_id
        for tid, btn, _icon_name in self._icon_buttons:
            is_active = tid == tool_id
            if bool(btn.property("active")) != is_active:
                btn.setProperty("active", is_active)
                style = btn.style()
                style.unpolish(btn)
                style.polish(btn)
                btn.update()
        if self._last_palette is not None:
            self.update_icons(self._last_palette)

    def set_open(self, tool_id: str, on: bool) -> None:
        """押すと一覧が開くボタンに、開いている印を付ける。"""
        for tid, btn, _icon_name in self._icon_buttons:
            if tid == tool_id:
                btn.setProperty("open", on)
                btn.style().unpolish(btn)
                btn.style().polish(btn)

    def update_icons(self, palette: ThemePalette) -> None:
        """現在の配色とアクティブ状態に合わせて道具アイコンを再生成する。"""
        self._last_palette = palette
        for tid, btn, icon_name in self._icon_buttons:
            color = palette.on_accent if tid == self._active_tool_id else palette.sub
            btn.setIcon(load_icon(icon_name, size=20, color=color))
            btn.setIconSize(QSize(20, 20))
