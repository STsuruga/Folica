"""右側の「設定」「重ね順」パネル。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

_TABS = (
    ("設定", "inspectorTabProps", "何も選んでいません"),
    ("重ね順", "inspectorTabLayers", "ページに置いたものがここに並びます"),
)


class InspectorPanel(QFrame):
    """幅 300 px の右側パネル（T2 時点では案内表示とタブ切替のみ）。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("inspectorPanel")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFixedWidth(300)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        tab_bar = QFrame()
        tab_bar.setObjectName("inspectorTabs")
        tab_bar.setFrameShape(QFrame.Shape.NoFrame)
        tab_layout = QHBoxLayout(tab_bar)
        tab_layout.setContentsMargins(14, 0, 14, 0)
        tab_layout.setSpacing(16)

        tab_group = QButtonGroup(self)
        tab_group.setExclusive(True)
        self.stack = QStackedWidget()

        for index, (label, obj_name, message) in enumerate(_TABS):
            btn = QPushButton(label, checkable=True, checked=index == 0)
            btn.setObjectName(obj_name)
            btn.setProperty("role", "inspectorTab")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            tab_group.addButton(btn, index)
            tab_layout.addWidget(btn)
            self.stack.addWidget(self._make_page(label, message))

        tab_layout.addStretch(1)
        tab_group.idClicked.connect(self.stack.setCurrentIndex)
        layout.addWidget(tab_bar)
        layout.addWidget(self.stack, stretch=1)

    @staticmethod
    def _make_page(heading: str, message: str) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        title = QLabel(heading)
        title.setObjectName("inspectorHeading")
        layout.addWidget(title)

        card = QFrame()
        card.setObjectName("inspectorNoteCard")
        card.setFrameShape(QFrame.Shape.NoFrame)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(12, 10, 12, 10)
        hint = QLabel(message)
        hint.setObjectName("inspectorHint")
        hint.setWordWrap(True)
        card_layout.addWidget(hint)
        layout.addWidget(card)
        layout.addStretch(1)
        return page
