"""Graphica のファイル(.gra)を選んで置く道具。"""

from __future__ import annotations

from folica.ui.tools.base import CanvasTool


class GraphTool(CanvasTool):
    """選ぶとすぐファイル選択を開き、選択の道具へ戻る。"""

    status_hint = "Graphica のファイル(.gra)を選んで置く"

    def activate(self) -> None:
        # 先に選択の道具へ戻してからファイル選択を開く(完了後の案内や選択状態を上書きしない)。
        self._view.tool_finished.emit()
        self._view.graph_pick_requested.emit()
