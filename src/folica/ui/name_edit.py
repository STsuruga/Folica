"""その場で名前を変える欄。"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFocusEvent, QGuiApplication, QInputMethodEvent, QKeyEvent
from PySide6.QtWidgets import QLineEdit, QWidget


class NameEdit(QLineEdit):
    """日本語変換中の Enter/Esc を邪魔しない、名前を打つ欄。重ね順とタブで使う。"""

    committed = Signal(str)
    cancelled = Signal()

    def __init__(self, initial_text: str, parent: QWidget | None = None) -> None:
        super().__init__(initial_text, parent)
        self.setProperty("role", "layerRename")
        self.setFixedHeight(24)
        self._composing = False
        self._preedit = ""
        self._finished = False

    def inputMethodEvent(self, event: QInputMethodEvent) -> None:
        self._preedit = event.preeditString()
        self._composing = bool(self._preedit)
        super().inputMethodEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if self._composing and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Escape):
            event.accept()
            return
        if not self._composing:
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                event.accept()
                self.finish_commit()
                return
            if key == Qt.Key.Key_Escape:
                event.accept()
                self.finish_cancel()
                return
        super().keyPressEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        if not self._finished:
            self.finish_commit()

    def finish_commit(self) -> None:
        if self._finished:
            return
        self._finished = True
        if self._composing and self._preedit:
            before = self.text()
            pre = self._preedit
            method = QGuiApplication.inputMethod()
            method.commit()
            method.reset()
            self._composing = False
            self._preedit = ""
            if self.text() == before and pre:
                self.insert(pre)
        self.committed.emit(self.text())

    def finish_cancel(self) -> None:
        if self._finished:
            return
        self._finished = True
        if self._composing:
            QGuiApplication.inputMethod().reset()
            self._composing = False
            self._preedit = ""
        self.cancelled.emit()
