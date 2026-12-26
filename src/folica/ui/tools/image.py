"""画像のファイルを選んで置く道具。"""

from __future__ import annotations

from folica.ui.tools.base import CanvasTool


class ImageTool(CanvasTool):
    """選ぶとすぐファイル選択を開き、選択の道具へ戻る。"""

    status_hint = "画像(PNG・JPEG・TIFF)を選んで置く"

    def activate(self) -> None:
        self._view.tool_finished.emit()
        self._view.image_pick_requested.emit()
