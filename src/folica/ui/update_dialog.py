"""新しい版を知らせる画面。"""

from __future__ import annotations

from typing import Literal

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QLabel, QPushButton, QTextBrowser, QVBoxLayout, QWidget

from folica.model.update_info import Release

Choice = Literal["update", "page", "later"]


class UpdateDialog(QDialog):
    def __init__(self, release: Release, current: str, *, can_update: bool, checking: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("新しい Folica")
        self.choice: Choice = "later"
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.addWidget(QLabel(f"Folica {release.version} が出ています(今は {current})。"))
        self.notes = QTextBrowser()
        self.notes.setOpenLinks(False)
        self.notes.anchorClicked.connect(self._open)
        self.notes.document().setIndentWidth(18)
        self.notes.setMarkdown(release.notes or "変わったことは、リリースのページにあります。")
        layout.addWidget(self.notes, stretch=1)
        self.how_label = QLabel(
            "「今すぐ更新」を押すと、Folica を閉じて新しくし、同じ図を開き直します。\n保存していない図があるときは、閉じる前に聞きます。"
            if can_update else "リリースのページからダウンロードして、入れてください。",
        )
        layout.addWidget(self.how_label)
        self.check = QCheckBox("起動したときに、新しい版を確かめる")
        self.check.setChecked(checking)
        layout.addWidget(self.check)
        buttons = QHBoxLayout()
        self.page_button, self.later_button = QPushButton("ページを開く"), QPushButton("あとで")
        self.page_button.clicked.connect(lambda: self._finish("page"))
        self.later_button.clicked.connect(self.reject)
        buttons.addWidget(self.page_button)
        buttons.addStretch(1)
        buttons.addWidget(self.later_button)
        self.update_button = QPushButton("今すぐ更新")
        self.update_button.clicked.connect(lambda: self._finish("update"))
        self.update_button.setVisible(can_update)
        buttons.addWidget(self.update_button)
        # 急に出る画面なので、打ちかけの Enter や Space で更新が始まらないようにする
        for button, role in ((self.page_button, "action"), (self.later_button, "action"), (self.update_button, "primary")):
            button.setProperty("role", role)
            button.setFixedHeight(32)
            button.setAutoDefault(False)
        self.later_button.setDefault(True)
        self.later_button.setFocus()
        layout.addLayout(buttons)
        self.resize(480, 380)

    def _finish(self, choice: Choice) -> None:
        self.choice = choice
        self.accept()

    @staticmethod
    def _open(url: QUrl) -> None:
        if url.scheme() == "https":
            QDesktopServices.openUrl(url)
