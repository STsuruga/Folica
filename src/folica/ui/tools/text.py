"""文字を置く道具。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QMouseEvent

from folica.ui.tools.base import CanvasTool


class TextTool(CanvasTool):
    """押した所を左上にして、すぐ打てるようにする。"""

    status_hint = "置く所をクリックして、文字を打つ"
    cursor = Qt.CursorShape.IBeamCursor

    def mouse_press(self, event: QMouseEvent) -> bool:
        if event.button() != Qt.MouseButton.LeftButton:
            return False
        point = self._view.scene_pos_from_viewport(event.position())
        # 先に選択の道具へ戻す。打ち始めた後で道具を替えると、そこで確定してしまう
        self._view.tool_finished.emit()
        self._view.text_editor.start_new(point.x(), point.y())
        return True
