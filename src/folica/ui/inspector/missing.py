"""「この書体に無い文字」の知らせ。"""

from __future__ import annotations

from collections.abc import Iterable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QWidget

from folica.model.document import Box, Item, Text

from ..canvas.text_layout import missing_characters

_MAX_SHOWN = 12


class MissingNote(QLabel):
    """書体に無い文字があるときだけ出る。文字は、似た書体で代わりに描かれる。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("", parent, objectName="missingCharsNote", textFormat=Qt.TextFormat.PlainText, wordWrap=True)
        self.setProperty("role", "errorNote")
        self.hide()

    def show_for(self, items: Iterable[Item]) -> None:
        found = dict.fromkeys(
            ch for item in items if isinstance(item, (Text, Box)) and item.text is not None for ch in missing_characters(item.text)
        )
        chars = "".join(found)
        shown = chars if len(chars) <= _MAX_SHOWN else f"{chars[:_MAX_SHOWN]}…"
        self.setText(f"この書体に無い文字: {shown}\n別の書体で代わりに出しています" if found else "")
        self.setVisible(bool(found))
