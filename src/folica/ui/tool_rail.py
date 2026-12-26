"""左端の道具バー。"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .icons import load_icon
from .theme import ThemePalette

# 道具の番号、名前、絵、キー、使い方
_TOOL_GROUPS: tuple[tuple[str, tuple[tuple[str, str, str, str, str], ...]], ...] = (
    ("選択", (
        ("select", "選択", "pointer", "V", "動かす、大きさを変える、そろえる"),
        ("direct", "ダイレクト", "pointer2", "A", "まとまりの中の1つや、線と図形の点を直す"),
    )),
    ("図形", (
        ("rect", "四角", "rect", "R", "引いて描く。Shift で正方形"),
        ("ellipse", "丸", "circle", "O", "引いて描く。Shift で正円"),
        ("polygon", "多角形", "polygon", "Y", "引いて描く。角の数は右の設定で変える。Shift で正多角形"),
        ("arrow", "矢印", "arrow", "L", "引いて描く。物の上で離すとつながる"),
    )),
    ("描く", (
        ("curve", "ペン", "curve", "P", "クリックで角の点、押したまま引くと曲がる点。最初の点を押すと閉じる"),
        ("text", "文字", "typography", "T", "置く所を押して打つ"),
    )),
    ("入れる", (
        ("graph", "グラフ", "chart-line", "G", "Graphica のファイルを置く"),
        ("image", "画像", "photo", "I", "PNG・JPEG・TIFF を置く"),
        ("parts", "部品集", "puzzle", "", "用意した絵や、自分で登録したものを置く"),
    )),
)


TOOL_LABELS: dict[str, str] = {tool_id: label for _title, group in _TOOL_GROUPS for tool_id, label, *_rest in group}


class ToolRail(QFrame):
    """絵だけの道具を縦に並べた帯。名前と使い方は、カーソルを合わせ続けると出る。"""

    tool_clicked = Signal(str, str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("toolRail")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFixedWidth(48)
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
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 8, 0, 8)
        layout.setSpacing(4)

        for at, (title, group) in enumerate(_TOOL_GROUPS):
            if at > 0:
                layout.addSpacing(4)
            layout.addWidget(QLabel(title, objectName="toolGroupTitle", alignment=Qt.AlignmentFlag.AlignCenter))
            for tool_id, label, icon_name, key, use in group:
                btn = QToolButton(text=label, toolButtonStyle=Qt.ToolButtonStyle.ToolButtonIconOnly)
                btn.setProperty("role", "tool")
                btn.setFixedSize(32, 32)
                btn.setToolTip(f"{label} ({key})\n{use}" if key else f"{label}\n{use}")
                btn.setAccessibleName(label)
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
