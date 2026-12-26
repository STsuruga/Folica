"""メニューに無いキー操作(道具の切り替え、選んだものを動かす・消す・複製する)。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QAbstractSpinBox, QApplication, QLineEdit, QPlainTextEdit, QTextEdit

from .tool_rail import TOOL_LABELS

if TYPE_CHECKING:
    from .main_window import MainWindow

TOOL_KEYS = {
    Qt.Key.Key_V: "select",
    Qt.Key.Key_A: "direct",
    Qt.Key.Key_G: "graph",
    Qt.Key.Key_T: "text",
    Qt.Key.Key_L: "arrow",
    Qt.Key.Key_R: "rect",
    Qt.Key.Key_O: "ellipse",
    Qt.Key.Key_Y: "polygon",
    Qt.Key.Key_P: "curve",
    Qt.Key.Key_I: "image",
}
NUDGE_MM = 0.5
NUDGE_LARGE_MM = 5.0
_TEXT_INPUT_TYPES = (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox)
_VK_OEM_4 = 0xDB  # US / JIS とも [ キー
_VK_OEM_6 = 0xDD  # US / JIS とも ] キー
_ARROW_DIRECTIONS = {
    Qt.Key.Key_Left: (-1, 0),
    Qt.Key.Key_Right: (1, 0),
    Qt.Key.Key_Up: (0, -1),
    Qt.Key.Key_Down: (0, 1),
}


def handle_key(window: MainWindow, event: QKeyEvent) -> bool:
    """キーを処理したら True を返す。文字を打っている間は何もしない。"""
    if window.canvas_view.is_editing_text or isinstance(QApplication.focusWidget(), _TEXT_INPUT_TYPES):
        return False
    if window.canvas_view.active_tool.key_press(event):
        return True
    key, mods = event.key(), event.modifiers()
    if mods & (Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.MetaModifier):
        return False
    shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
    if mods & Qt.KeyboardModifier.ControlModifier:
        return _handle_ctrl_key(window, event, shift=shift)

    if key in TOOL_KEYS and not shift and not event.isAutoRepeat():
        tool_id = TOOL_KEYS[key]
        window.tool_rail.tool_clicked.emit(tool_id, TOOL_LABELS[tool_id])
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


def _z_order_direction(event: QKeyEvent) -> str | None:
    """Ctrl+] / Ctrl+[ を US・JIS 両配列で判定する。"""
    key = event.key()
    if key == Qt.Key.Key_Escape:
        return None
    text = event.text()
    vk = event.nativeVirtualKey()
    if key == Qt.Key.Key_BracketRight or text in ("]", "」", "］", "\x1d") or (vk == _VK_OEM_6 and key != Qt.Key.Key_BracketLeft):
        return "forward"
    if key == Qt.Key.Key_BracketLeft or text in ("[", "「", "［", "\x1b") or (vk == _VK_OEM_4 and key != Qt.Key.Key_BracketRight):
        return "backward"
    return None


def _handle_ctrl_key(window: MainWindow, event: QKeyEvent, *, shift: bool) -> bool:
    key = event.key()
    # JIS のキーボードでは、+ は Shift と ; 、US では Shift と =
    if key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal, Qt.Key.Key_Minus):
        view = window.canvas_view
        view.set_zoom(view.zoom_factor * (1 / 1.25 if key == Qt.Key.Key_Minus else 1.25))
        return True
    if shift:
        if key == Qt.Key.Key_G:
            return window.ungroup_selected()
        return False
    direction = _z_order_direction(event)
    if direction == "forward":
        return window.layers_link.bring_selected_forward()
    if direction == "backward":
        return window.layers_link.send_selected_backward()
    if key == Qt.Key.Key_A:
        window.canvas_view.select_all()
        return True
    if key == Qt.Key.Key_D:
        return window.duplicate_selected()
    if key == Qt.Key.Key_C:
        return window.clipboard_link.copy()
    if key == Qt.Key.Key_X:
        return window.clipboard_link.cut()
    if key == Qt.Key.Key_V:
        return window.clipboard_link.paste()
    if key == Qt.Key.Key_G:
        return window.group_selected()
    return False
