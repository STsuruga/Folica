"""ページタブ帯と「ページを足す」ダイアログ。"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from folica.model.document import Page, PageKind

from .icons import load_icon
from .theme import ThemePalette

PAGE_PRESETS: tuple[tuple[str, str, str, float, float, PageKind], ...] = (
    ("paper_1col", "論文 1段幅", "幅 89 mm。高さは後から変えられます", 89.0, 60.0, "paper"),
    ("paper_2col", "論文 2段幅", "幅 180 mm", 180.0, 100.0, "paper"),
    ("slide_16_9", "スライド 16:9", "文字は 18 pt から始めます", 338.7, 190.5, "slide"),
    ("slide_4_3", "スライド 4:3", "", 254.0, 190.5, "slide"),
)


class AddPageDialog(QDialog):
    """4 種類のプリセットから新しいページを選んで足すダイアログ。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("ページを足す")
        self.setMinimumWidth(360)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(8)

        heading = QLabel("ページの大きさ")
        heading.setObjectName("inspectorHeading")
        layout.addWidget(heading)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        for index, (_preset_id, title, note, _w, _h, _kind) in enumerate(PAGE_PRESETS):
            card = QFrame()
            card.setObjectName("presetOptionCard")
            card.setFrameShape(QFrame.Shape.NoFrame)
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(10, 8, 10, 8)
            card_layout.setSpacing(2)

            radio = QRadioButton(title)
            radio.setChecked(index == 0)
            self._group.addButton(radio, index)
            card_layout.addWidget(radio)

            if note:
                desc = QLabel(note)
                desc.setProperty("role", "fieldLabel")
                desc.setIndent(22)
                card_layout.addWidget(desc)
            layout.addWidget(card)

        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 8, 0, 0)
        btn_row.setSpacing(8)
        btn_row.addStretch(1)

        cancel_btn = QPushButton("やめる")
        cancel_btn.setProperty("role", "action")
        cancel_btn.setFixedHeight(32)
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self.reject)

        add_btn = QPushButton("足す")
        add_btn.setProperty("role", "primary")
        add_btn.setFixedHeight(32)
        add_btn.setDefault(True)
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_btn.clicked.connect(self.accept)

        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(add_btn)
        layout.addLayout(btn_row)

    def selected_preset(self) -> tuple[str, float, float, PageKind]:
        """選択されているプリセットの (ページ名, 幅 mm, 高さ mm, 種別) を返す。"""
        idx = self._group.checkedId()
        if idx < 0 or idx >= len(PAGE_PRESETS):
            idx = 0
        _preset_id, title, _note, width, height, kind = PAGE_PRESETS[idx]
        return title, width, height, kind


class PageTabBar(QFrame):
    """ページ切替タブ、「+」ボタン、「(a)(b) を付ける」ボタンを並べる帯。"""

    page_selected = Signal(str)
    add_page_requested = Signal()
    number_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("pageTabRow")
        self.setFrameShape(QFrame.Shape.NoFrame)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(6)

        self._tabs_layout = QHBoxLayout()
        self._tabs_layout.setContentsMargins(0, 0, 0, 0)
        self._tabs_layout.setSpacing(4)
        layout.addLayout(self._tabs_layout)

        self.add_page_button = QToolButton()
        self.add_page_button.setObjectName("addPageButton")
        self.add_page_button.setProperty("role", "icon")
        self.add_page_button.setFixedSize(28, 28)
        self.add_page_button.setToolTip("ページを足す")
        self.add_page_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_page_button.clicked.connect(lambda _checked=False: self.add_page_requested.emit())
        layout.addWidget(self.add_page_button)

        layout.addStretch(1)

        self.number_button = QPushButton("(a)(b) を付ける")
        self.number_button.setObjectName("numberButton")
        self.number_button.setProperty("role", "action")
        self.number_button.setFixedHeight(32)
        self.number_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.number_button.clicked.connect(lambda _checked=False: self.number_clicked.emit())
        layout.addWidget(self.number_button)

    def set_pages(self, pages: tuple[Page, ...], current_page_id: str) -> None:
        """現在のページ一覧に合わせてタブボタンを作り直す。"""
        while self._tabs_layout.count():
            item = self._tabs_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

        for page in pages:
            btn = QPushButton(f"{page.name}  {page.width:g} × {page.height:g} mm")
            btn.setObjectName(f"pageTab_{page.id}")
            btn.setProperty("role", "pageTab")
            btn.setProperty("active", page.id == current_page_id)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            btn.clicked.connect(lambda _checked=False, pid=page.id: self.page_selected.emit(pid))
            btn.style().unpolish(btn)
            btn.style().polish(btn)
            self._tabs_layout.addWidget(btn)

    def update_icons(self, palette: ThemePalette) -> None:
        """現在の配色に合わせて「+」アイコンを再生成する。"""
        self.add_page_button.setIcon(load_icon("plus", size=18, color=palette.sub))
        self.add_page_button.setIconSize(QSize(18, 18))
