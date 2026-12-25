"""文字を打つテストで共通に使うもの。"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QInputMethodEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from folica.model.document import Box, Document, Page, RichText, Run, Stroke, Text
from folica.model.richtext import plain_text
from folica.ui.main_window import MainWindow

CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
NO_MOD = Qt.KeyboardModifier.NoModifier
Key = Qt.Key


def rich(*paragraphs: tuple[Run, ...], size: float = 9.0, align: str = "left") -> RichText:
    return RichText(paragraphs, "Arial", size, "#222222", align)


TEXT = Text(id="t", name="文字", x=20.0, y=20.0, text=rich((Run("hello"),)))
BOX = Box(id="b", name="箱", kind="rect", x=80.0, y=40.0, w=40.0, h=20.0, fill="#E6EEF0", stroke=Stroke("#0F4C5C", 1.0),
          text=rich((Run("abc"),), align="center"))


def open_window(*items, selected: tuple[str, ...] = (), kind: str = "paper") -> MainWindow:
    window = MainWindow(theme="light")
    window.resize(1280, 720)
    page = Page(id="p", name="論文用", width=180.0, height=100.0, kind=kind, items=items)
    window._replace_document(Document(pages=(page,)), None)
    window.show()
    window.canvas_view.setFocus()
    window.canvas_view.set_selected_ids(selected)
    QApplication.processEvents()
    return window


def at(window: MainWindow, x: float, y: float) -> QPoint:
    return window.canvas_view.viewportTransform().map(QPointF(x, y)).toPoint()


def click(window: MainWindow, x: float, y: float, modifiers=NO_MOD) -> None:
    QTest.mouseClick(window.canvas_view.viewport(), Qt.MouseButton.LeftButton, modifiers, at(window, x, y))


def double_click(window: MainWindow, x: float, y: float) -> None:
    click(window, x, y)
    QTest.mouseDClick(window.canvas_view.viewport(), Qt.MouseButton.LeftButton, NO_MOD, at(window, x, y))


def key(window: MainWindow, code: Qt.Key, modifiers=NO_MOD) -> None:
    QTest.keyClick(window.canvas_view, code, modifiers)


def type_text(window: MainWindow, text: str) -> None:
    QTest.keyClicks(window.canvas_view, text)


def compose(window: MainWindow, preedit: str, commit: str = "", attributes: list | None = None) -> None:
    """日本語入力から届くのと同じ知らせを送る。"""
    event = QInputMethodEvent(preedit, attributes or [])
    event.setCommitString(commit)
    QApplication.sendEvent(window.canvas_view, event)


def item(window: MainWindow, item_id: str):
    return next((i for i in window.current_page.items if i.id == item_id), None)


def words(window: MainWindow, item_id: str) -> str:
    return plain_text(item(window, item_id).text)


def undo_count(window: MainWindow) -> int:
    return len(window.history._undo_stack)
