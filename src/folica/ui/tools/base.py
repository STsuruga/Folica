"""キャンバスの道具の共通の形。道具を足すときは、これを継いで tools/__init__.py の TOOL_CLASSES に書く。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent

if TYPE_CHECKING:
    from folica.ui.canvas.view import PageCanvasView


def is_free(modifiers: Qt.KeyboardModifier) -> bool:
    """Alt を押している間は、吸い付かない。"""
    return bool(modifiers & Qt.KeyboardModifier.AltModifier)


class CanvasTool:
    """道具の土台。どの操作も、自分が使ったら True を返す(返した操作はほかで使われない)。"""

    status_hint = ""
    cursor: Qt.CursorShape | None = None

    def __init__(self, view: PageCanvasView) -> None:
        self._view = view

    def activate(self) -> None:
        """道具に切り替わったときに呼ばれる。"""

    def hover(self, point_mm: tuple[float, float], modifiers: Qt.KeyboardModifier) -> None:
        """マウスを止めたまま、Ctrl を押した・離したとき。"""

    def mouse_press(self, event: QMouseEvent) -> bool:
        return False

    def mouse_move(self, event: QMouseEvent) -> bool:
        return False

    def mouse_release(self, event: QMouseEvent) -> bool:
        return False

    def mouse_double_click(self, event: QMouseEvent) -> bool:
        return False

    def key_press(self, event: QKeyEvent) -> bool:
        """窓のキー操作より先に呼ばれる(曲線の Enter や Backspace など)。"""
        return False

    def finish(self) -> bool:
        """描きかけのものを確定する(曲線の途中など)。確定したら True。"""
        return False

    def document_replaced(self, *, same_page: bool) -> None:
        """途中で中身が変わったとき。古い中身をもとにした続きをさせない(消したものがよみがえる)。"""
        self.cancel()

    def cancel(self) -> bool:
        """途中の操作をやめて元に戻す。やめるものがあったら True。"""
        return False
