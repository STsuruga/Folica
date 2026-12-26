"""拾えなかった Graphica の保存を取り戻す画面と確認ダイアログ。"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from PySide6.QtCore import QDateTime, Qt
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from folica.model.graph_edit import LeftoverEdit

from .file_ops import ask_overwrite
from .graph_drop import GRA_FILE_FILTER

RestoreChoice = Literal["place", "save", "delete", "close"]


class GraphEditRestoreDialog(QDialog):
    """図に入っていない Graphica の保存を一覧表示し、配置・別名保存・削除を選ぶ画面。"""

    def __init__(self, leftovers: Sequence[LeftoverEdit], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Graphica で直したグラフ")
        self.choice: RestoreChoice = "close"
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        note = QLabel("図に入っていない、Graphica で保存したグラフが残っています。")
        layout.addWidget(note)

        self.list = QListWidget()
        for leftover in leftovers:
            when = QDateTime.fromSecsSinceEpoch(int(leftover.saved_at)).toString("yyyy/MM/dd HH:mm")
            item = QListWidgetItem(f"{leftover.shown_name}    {when}")
            item.setData(Qt.ItemDataRole.UserRole, leftover.folder_id)
            item.setToolTip(str(leftover.path))
            self.list.addItem(item)
        if leftovers:
            self.list.setCurrentRow(0)
        self.list.itemDoubleClicked.connect(lambda _: self._finish("place"))
        layout.addWidget(self.list)

        buttons = QHBoxLayout()
        self.delete_button = QPushButton("消す")
        self.close_button = QPushButton("閉じる")
        self.save_button = QPushButton("別の場所に保存...")
        self.place_button = QPushButton("今の図に置く")
        for btn in (self.delete_button, self.close_button, self.save_button):
            btn.setAutoDefault(False)
        self.place_button.setDefault(True)

        self.delete_button.clicked.connect(self._delete)
        self.close_button.clicked.connect(self.reject)
        self.save_button.clicked.connect(lambda: self._finish("save"))
        self.place_button.clicked.connect(lambda: self._finish("place"))

        buttons.addWidget(self.delete_button)
        buttons.addStretch(1)
        buttons.addWidget(self.close_button)
        buttons.addWidget(self.save_button)
        buttons.addWidget(self.place_button)
        layout.addLayout(buttons)
        self.resize(520, 280)

    @property
    def selected_id(self) -> str:
        item = self.list.currentItem()
        return "" if item is None else str(item.data(Qt.ItemDataRole.UserRole))

    def _finish(self, choice: RestoreChoice) -> None:
        if self.list.currentItem() is not None:
            self.choice = choice
            self.accept()

    def _delete(self) -> None:
        if self.list.currentItem() is not None and self.confirm_delete():
            self._finish("delete")

    def confirm_delete(self) -> bool:
        box = QMessageBox(
            QMessageBox.Icon.Warning,
            "Folica",
            "このグラフを消しますか？ 消すと戻せません。",
            parent=self,
        )
        delete = box.addButton("消す", QMessageBox.ButtonRole.DestructiveRole)
        cancel = box.addButton("やめる", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        return box.clickedButton() is delete


def ask_replace_leftover(parent: QWidget | None, graph_name: str) -> bool:
    """図を開いたときに、拾えなかった保存を差し替えるか聞く。差し替えるなら True。"""
    box = QMessageBox(
        QMessageBox.Icon.Question,
        "Folica",
        f"Graphica で直した「{graph_name}」が、この図に入っていません。差し替えますか?",
        parent=parent,
    )
    replace_btn = box.addButton("差し替える", QMessageBox.ButtonRole.AcceptRole)
    later_btn = box.addButton("あとで", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(replace_btn)
    box.setEscapeButton(later_btn)
    box.exec()
    return box.clickedButton() is replace_btn


def choose_gra_save_path(parent: QWidget | None, default_name: str) -> Path | None:
    """別の場所に保存する .gra の保存先を選ぶ。拡張子が無ければ .gra を補う。"""
    selected, _ = QFileDialog.getSaveFileName(parent, "別の場所に保存", default_name, GRA_FILE_FILTER)
    if not selected:
        return None
    target = Path(selected)
    if target.suffix.lower() == ".gra":
        return target
    target = target.with_name(f"{target.name}.gra")
    return target if not target.exists() or ask_overwrite(parent, target) else None
