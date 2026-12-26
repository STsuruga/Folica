"""グラフの設定の「同期」。"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QLabel

from folica.model.document import Id, Page
from folica.model.sync import SyncState

from .fields import SectionCard

ALONE = "このグラフをコピーして、ほかのシートに貼ると使えます。"
OFF = "Graphica で直しても、このグラフだけが替わります。"
OTHERS_OFF = "ほかの同じグラフは、同期を切ってあります。今は、このグラフだけが替わります。"


def places(pages: tuple[Page, ...], here: Id) -> str:
    """「このページと「スライド用」」のような、場所の言い方。"""
    names = ["このシート" for p in pages if p.id == here] + [f"「{p.name}」" for p in pages if p.id != here]
    return "と".join(names) if len(names) <= 2 else f"{names[0]}など {len(names)} 枚のシート"


def note_for(state: SyncState, here: Id) -> str:
    if not state.moving and not state.apart:
        return ALONE
    if not state.on:
        return OFF
    if not state.moving:
        return OTHERS_OFF
    return f"Graphica で直すと、{places(state.moving, here)}の同じグラフも替わります。大きさと文字は、グラフごとに別です。"


class SyncCard(SectionCard):
    toggled = Signal(bool)  # 人が押したときだけ

    def __init__(self) -> None:
        super().__init__("同期")
        self.check = QCheckBox("ほかの同じグラフも替える", objectName="graphSyncCheck")
        self.check.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.check.clicked.connect(lambda on: self.toggled.emit(on))
        self.note = QLabel("", objectName="inspectorHint", textFormat=Qt.TextFormat.PlainText)
        self.note.setWordWrap(True)
        self.body_layout.addWidget(self.check)
        self.body_layout.addWidget(self.note)

    def show_state(self, state: SyncState | None, here: Id) -> None:
        """None なら隠す(複数選んだとき、データを抜いたとき)。"""
        self.setVisible(state is not None)
        if state is not None:
            self.check.setChecked(state.on)
            self.check.setEnabled(bool(state.moving or state.apart))
            self.note.setText(note_for(state, here))
