"""コピー・切り取り・貼り付け(Folica の中だけ)を窓とつなぐ。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QObject

from folica.model.clip import ItemClip, copy_items, offset_into_page, paste_items
from folica.model.document import Id, Page, Text
from folica.model.geometry import selection_bounds
from folica.model.layers import delete_unlocked_visible_items
from folica.ui.canvas.items import measure_text_size_mm

if TYPE_CHECKING:
    from .main_window import MainWindow

PASTE_STEP_MM = 4.0


class ClipboardController(QObject):
    """覚えたものを持つ。別の図を開いても、別のページに替えても、続けて貼れる。"""

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self._window = window
        self._clip: ItemClip | None = None
        self._pasted: dict[Id, int] = {}  # ページごとの、次に貼るときのずらす回数

    def copy(self) -> bool:
        window = self._window
        if not window.finish_editing():
            return False
        clip = copy_items(window.document, window.current_page_id, window.selected_ids)
        if clip is None:
            return False
        # 元と重なって見えなくならないよう、元のページでは1つ目からずらす
        self._clip, self._pasted = clip, {window.current_page_id: 1}
        return True

    def cut(self) -> bool:
        window = self._window
        if not window.finish_editing() or not (ids := window.selected_ids):
            return False
        page_id = window.current_page_id
        new_doc, deleted, skipped = delete_unlocked_visible_items(
            window.document, page_id, ids, ungrouped=window.canvas_view.active_tool_name == "direct",
        )
        clip = copy_items(window.document, page_id, deleted)
        if clip is not None:
            self._clip, self._pasted = clip, {}
            window.apply_document(new_doc, fit=False)
        if skipped:
            window.show_toast("動かないようにしたものは切り取っていません")
        return clip is not None

    def paste(self) -> bool:
        window = self._window
        if not window.finish_editing():
            return False
        if self._clip is None:
            window.show_toast("貼り付けるものがありません。先にコピーしてください")
            return False
        page = window.current_page
        count = self._pasted.get(page.id, 0)
        dx, dy = self._visible_offset(self._clip, page, count * PASTE_STEP_MM)
        new_doc, new_ids = paste_items(window.document, page.id, self._clip, dx=dx, dy=dy)
        if not window.apply_document(new_doc, fit=False):
            return False
        self._pasted[page.id] = count + 1
        window.canvas_view.set_selected_ids(new_ids)
        return True

    @staticmethod
    def _visible_offset(clip: ItemClip, page: Page, step: float) -> tuple[float, float]:
        """ずらす量。大きいページから小さいページへ貼ってページの外に出てしまうときは、中へ寄せる。"""
        sizes = {item.id: measure_text_size_mm(item.text) for item in clip.items if isinstance(item, Text)}
        bounds = selection_bounds(clip.items, items_by_id={i.id: i for i in clip.items}, text_sizes=sizes).translated(step, step)
        if bounds.right > 0 and bounds.bottom > 0 and bounds.x < page.width and bounds.y < page.height:
            return step, step
        dx, dy = offset_into_page(bounds, page.width, page.height)
        return step + dx, step + dy
