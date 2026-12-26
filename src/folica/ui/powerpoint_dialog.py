"""PowerPoint に渡すときの画面。渡し方を選ぶ、待つ、替えるグラフを選ぶ、結果を見せる。"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

COPY_TITLE = "PowerPoint 用にコピー"
SWAP_TITLE = "スライドのグラフを入れ替える"
UNDO_NOTE = "PowerPoint の「元に戻す」で、前のグラフに戻せます。スライドの保存は、PowerPoint でしてください。"


@dataclass(frozen=True)
class TargetRow:
    """スライドにあるグラフ1つ分の行。blocked があれば選べない。"""

    title: str
    details: tuple[str, ...]
    blocked: str | None
    checked: bool


def _card() -> tuple[QFrame, QVBoxLayout]:
    card = QFrame()
    card.setObjectName("presetOptionCard")
    card.setFrameShape(QFrame.Shape.NoFrame)
    layout = QVBoxLayout(card)
    layout.setContentsMargins(10, 8, 10, 8)
    layout.setSpacing(2)
    return card, layout


def _small(text: str, indent: int = 0) -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setProperty("role", "fieldLabel")
    label.setWordWrap(True)
    label.setIndent(indent)
    return label


class _Dialog(QDialog):
    def __init__(self, title: str, parent: QWidget | None, width: int = 460) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(width)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(18, 16, 18, 16)
        self.body.setSpacing(8)

    def add_heading(self, text: str) -> None:
        heading = QLabel(text)
        heading.setObjectName("inspectorHeading")
        self.body.addWidget(heading)

    def add_buttons(self, ok_text: str, *, cancel: bool = True) -> None:
        row = QHBoxLayout()
        row.setContentsMargins(0, 8, 0, 0)
        row.addStretch(1)
        if cancel:
            self.cancel_button = self._button("やめる", "action", self.reject)
            row.addWidget(self.cancel_button)
        self.ok_button = self._button(ok_text, "primary", self.accept)
        self.ok_button.setDefault(True)
        row.addWidget(self.ok_button)
        self.body.addLayout(row)

    def _button(self, text: str, role: str, on_click: Callable[[], None]) -> QPushButton:
        button = QPushButton(text)
        button.setProperty("role", role)
        button.setFixedHeight(32)
        button.setAutoDefault(False)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(on_click)
        return button


class CopyWayDialog(_Dialog):
    def __init__(self, what: str, parent: QWidget | None = None) -> None:
        super().__init__(COPY_TITLE, parent)
        self.add_heading(COPY_TITLE)
        self.body.addWidget(_small(f"{what}をコピーします。"))
        self.shapes_radio = self._option("直せる図形", "貼った後に、文字や線を PowerPoint で直せます")
        self.picture_radio = self._option("図", "グラフの見た目は変わりませんが、グラフの中は直せません")
        self.shapes_radio.setChecked(True)
        self.add_buttons("コピー")

    def _option(self, title: str, text: str) -> QRadioButton:
        card, layout = _card()
        radio = QRadioButton(title)
        # カードが別々だと、ほかの丸を選んでも外れないので、自分で外す
        radio.setAutoExclusive(False)
        radio.clicked.connect(lambda _checked=False, chosen=radio: self._choose(chosen))
        layout.addWidget(radio)
        layout.addWidget(_small(text, 22))
        self.body.addWidget(card)
        return radio

    def _choose(self, chosen: QRadioButton) -> None:
        for radio in (self.shapes_radio, self.picture_radio):
            radio.setChecked(radio is chosen)


class WaitDialog(_Dialog):
    """待つ画面。PowerPoint に渡し始めたら、途中でやめられない。"""

    def __init__(self, title: str, text: str, on_cancel: Callable[[], None], parent: QWidget | None = None) -> None:
        super().__init__(title, parent, 340)
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self._on_cancel = on_cancel
        self._finished = False
        self.status_label = QLabel(text)
        self.body.addWidget(self.status_label)
        row = QHBoxLayout()
        row.addStretch(1)
        self.cancel_button = self._button("やめる", "action", self.reject)
        row.addWidget(self.cancel_button)
        self.body.addLayout(row)

    def tell(self, text: str, *, can_cancel: bool) -> None:
        self.status_label.setText(text)
        self.cancel_button.setEnabled(can_cancel)

    def finish(self) -> None:
        if not self._finished:
            self._finished = True
            self.accept()
            self.deleteLater()

    def reject(self) -> None:
        if self._finished or not self.cancel_button.isEnabled():
            return
        self._finished = True
        super().reject()
        self.deleteLater()
        self._on_cancel()


class TargetsDialog(_Dialog):
    def __init__(self, rows: Sequence[TargetRow], notices: Sequence[str], parent: QWidget | None = None) -> None:
        super().__init__(SWAP_TITLE, parent, 520)
        self.add_heading(SWAP_TITLE)
        self.body.addWidget(_small("位置はそのままで、グラフだけを今の Folica のものにします。"))
        inside = QWidget()
        listing = QVBoxLayout(inside)
        listing.setContentsMargins(0, 0, 0, 0)
        listing.setSpacing(6)
        self.boxes: list[QCheckBox] = []
        for row in rows:
            card, layout = _card()
            # & は、チェックの文字では下線の印になるので、2つ重ねる
            box = QCheckBox(row.title.replace("&", "&&"))
            box.setEnabled(row.blocked is None)
            box.setChecked(row.checked and row.blocked is None)
            box.toggled.connect(self._update_button)
            layout.addWidget(box)
            for text in (*((row.blocked,) if row.blocked else ()), *row.details):
                layout.addWidget(_small(text, 20))
            listing.addWidget(card)
            self.boxes.append(box)
        listing.addStretch(1)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setWidget(inside)
        area.setObjectName("plainScroll")
        area.viewport().setAutoFillBackground(False)
        inside.setAutoFillBackground(False)
        area.setMinimumHeight(min(320, inside.sizeHint().height()))
        self.body.addWidget(area, 1)
        note = QFrame()
        note.setObjectName("inspectorNoteCard")
        note_layout = QVBoxLayout(note)
        note_layout.setContentsMargins(10, 8, 10, 8)
        for text in notices:
            note_layout.addWidget(_small(text))
        self.body.addWidget(note)
        self.add_buttons("入れ替える")
        self._update_button()

    def _update_button(self) -> None:
        self.ok_button.setEnabled(any(box.isChecked() for box in self.boxes))

    def chosen(self) -> tuple[int, ...]:
        return tuple(i for i, box in enumerate(self.boxes) if box.isChecked())


class ReportDialog(_Dialog):
    def __init__(self, title: str, summary: str, details: Sequence[str], parent: QWidget | None = None) -> None:
        super().__init__(title, parent)
        label = QLabel(summary)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        self.body.addWidget(label)
        self.details = QPlainTextEdit("\n\n".join(details))
        self.details.setReadOnly(True)
        self.details.setFixedHeight(min(220, 40 + 38 * len(details)))
        self.details.setVisible(bool(details))
        self.body.addWidget(self.details)
        self.add_buttons("閉じる", cancel=False)


def choose_copy_way(parent: QWidget | None, what: str) -> bool | None:
    """「図」なら True、「直せる図形」なら False、やめたら None。"""
    dialog = CopyWayDialog(what, parent)
    accepted = dialog.exec() == QDialog.DialogCode.Accepted
    dialog.deleteLater()
    return dialog.picture_radio.isChecked() if accepted else None


def choose_targets(parent: QWidget | None, rows: Sequence[TargetRow], notices: Sequence[str]) -> tuple[int, ...] | None:
    """選んだ行の番号。やめたら None。"""
    dialog = TargetsDialog(rows, notices, parent)
    accepted = dialog.exec() == QDialog.DialogCode.Accepted
    dialog.deleteLater()
    return dialog.chosen() if accepted else None


def show_report(parent: QWidget | None, title: str, summary: str, details: Sequence[str]) -> None:
    dialog = ReportDialog(title, summary, details, parent)
    dialog.exec()
    dialog.deleteLater()


def show_error(parent: QWidget | None, title: str, message: str) -> None:
    QMessageBox.warning(parent, title, message)
