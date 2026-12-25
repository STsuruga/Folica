"""メニューに無いキー操作(道具の切り替え、選んだものを動かす・消す・複製する)。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QAbstractSpinBox, QApplication, QLineEdit, QPlainTextEdit, QTextEdit

if TYPE_CHECKING:
    from .main_window import MainWindow

NUDGE_MM = 0.5
NUDGE_LARGE_MM = 5.0
_TEXT_INPUT_TYPES = (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox)
_ARROW_DIRECTIONS = {
    Qt.Key.Key_Left: (-1, 0),
    Qt.Key.Key_Right: (1, 0),
    Qt.Key.Key_Up: (0, -1),
    Qt.Key.Key_Down: (0, 1),
}


def handle_key(window: MainWindow, event: QKeyEvent) -> bool:
    """キーを処理したら True を返す。文字を打っている間は何もしない。"""
    if isinstance(QApplication.focusWidget(), _TEXT_INPUT_TYPES):
        return False
    key, mods = event.key(), event.modifiers()
    if mods & (Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.MetaModifier):
        return False
    shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
    if mods & Qt.KeyboardModifier.ControlModifier:
        return _handle_ctrl_key(window, key) if not shift else False

    if key == Qt.Key.Key_V and not shift:
        window.set_active_tool("select")
        return True
    if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
        return window.delete_selected()
    if key in _ARROW_DIRECTIONS:
        ux, uy = _ARROW_DIRECTIONS[key]
        step = NUDGE_LARGE_MM if shift else NUDGE_MM
        return window.nudge_selected(ux * step, uy * step)
    if key == Qt.Key.Key_Escape:
        if not window.canvas_view.cancel_active_interaction():
            window.canvas_view.clear_selection()
        return True
    return False


def _handle_ctrl_key(window: MainWindow, key: int) -> bool:
    if key == Qt.Key.Key_A:
        window.canvas_view.select_all()
        return True
    if key == Qt.Key.Key_D:
        return window.duplicate_selected()
    return False
