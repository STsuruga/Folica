"""残っていた自動保存の控えを選ぶ画面。"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

from PySide6.QtCore import QDateTime, Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout, QWidget

from folica.model.backup import Backup

Choice = Literal["restore", "delete", "later"]


class BackupDialog(QDialog):
    def __init__(self, backups: Sequence[Backup], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("保存していない図")
        self.choice: Choice = "later"
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        note = QLabel("保存しないまま終わった図が残っています。戻しますか？\n戻しても、元のファイルは保存するまで変わりません。")
        layout.addWidget(note)
        self.list = QListWidget()
        for backup in backups:
            when = QDateTime.fromSecsSinceEpoch(int(backup.saved_at)).toString("yyyy/MM/dd HH:mm")
            item = QListWidgetItem(f"{backup.name or '無題'}    {when}")
            item.setData(Qt.ItemDataRole.UserRole, backup.id)
            if backup.origin is not None:
                item.setToolTip(str(backup.origin.path))
            self.list.addItem(item)
        self.list.setCurrentRow(0)
        self.list.itemDoubleClicked.connect(lambda _: self._finish("restore"))
        layout.addWidget(self.list)
        buttons = QHBoxLayout()
        self.delete_button, self.later_button, self.restore_button = (QPushButton(t) for t in ("消す", "あとで", "戻す"))
        self.delete_button.setAutoDefault(False)
        self.restore_button.setDefault(True)
        self.delete_button.clicked.connect(self._delete)
        self.later_button.clicked.connect(self.reject)
        self.restore_button.clicked.connect(lambda: self._finish("restore"))
        buttons.addWidget(self.delete_button)
        buttons.addStretch(1)
        buttons.addWidget(self.later_button)
        buttons.addWidget(self.restore_button)
        layout.addLayout(buttons)
        self.resize(420, 260)

    @property
    def selected_id(self) -> str:
        return self.list.currentItem().data(Qt.ItemDataRole.UserRole)

    def _finish(self, choice: Choice) -> None:
        if self.list.currentItem() is not None:
            self.choice = choice
            self.accept()

    def _delete(self) -> None:
        if self.list.currentItem() is not None and self.confirm_delete():
            self._finish("delete")

    def confirm_delete(self) -> bool:
        box = QMessageBox(QMessageBox.Icon.Warning, "Folica", "この図を消しますか？ 消すと、もう戻せません。", parent=self)
        delete = box.addButton("消す", QMessageBox.ButtonRole.DestructiveRole)
        cancel = box.addButton("やめる", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        return box.clickedButton() is delete
