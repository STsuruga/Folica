"""重ね順タブ・番号付け・重ね順ショートカットを MainWindow とつなぐコントローラ。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Qt

from folica.model.arrange import promote_unit_to_front
from folica.model.document import Id
from folica.model.geometry import expand_group_selection
from folica.model.layers import (
    can_step_z_order,
    drop_reorder_items,
    group_has_locked,
    rename_item,
    resolve_drop_slot,
    select_layer_range,
    set_item_hidden,
    set_items_locked,
    step_z_order,
)
from folica.model.numbering import number_page_graphs

if TYPE_CHECKING:
    from .main_window import MainWindow


class LayersController(QObject):
    """重ね順一覧の操作と (a)(b) 番号付けを受け、Document と選択を同期する。"""

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self._window = window
        self._panel = window.inspector.layers_panel
        self._view = window.canvas_view
        self._syncing = False
        self._anchor_id: Id | None = None
        self._hidden_selected_id: Id | None = None

        self._panel.set_drop_slot_resolver(self._resolve_drop_slot)
        self._panel.row_clicked.connect(self._on_row_clicked)
        self._panel.eye_clicked.connect(self._on_eye_clicked)
        self._panel.lock_clicked.connect(self._on_lock_clicked)
        self._panel.rename_committed.connect(self._on_rename_committed)
        self._panel.drop_reordered.connect(self._on_drop_reordered)
        self._panel.forward_clicked.connect(self.bring_selected_forward)
        self._panel.backward_clicked.connect(self.send_selected_backward)
        self._view.active_tool_changed.connect(lambda _name: self.sync())

    @property
    def _ungrouped(self) -> bool:
        return self._view.active_tool_name == "direct"

    @property
    def hidden_selected_id(self) -> Id | None:
        return self._hidden_selected_id

    def _active_order_targets(self) -> tuple[Id, ...]:
        if self._view.selected_ids:
            return self._view.selected_ids
        if self._hidden_selected_id is not None:
            page = self._window.current_page
            if any(item.id == self._hidden_selected_id for item in page.items):
                return (self._hidden_selected_id,)
        return ()

    def _resolve_drop_slot(self, dragged_id: Id, raw_ui_slot: int) -> int:
        page = self._window.current_page
        moving = self._drag_moving_ids(dragged_id)
        return resolve_drop_slot(page, moving, raw_ui_slot)

    def _drag_moving_ids(self, dragged_id: Id) -> tuple[Id, ...]:
        selected = self._view.selected_ids
        if dragged_id in selected:
            return selected
        return (dragged_id,)

    def sync(self) -> None:
        """現在のページと選択状態に合わせて重ね順タブを差分更新する。"""
        if self._syncing:
            return
        self._syncing = True
        try:
            page = self._window.shown_page
            by_id = {item.id: item for item in page.items}
            if self._hidden_selected_id is not None:
                hid = by_id.get(self._hidden_selected_id)
                if hid is None or not hid.hidden or self._view.selected_ids:
                    self._hidden_selected_id = None
            if self._anchor_id is not None and self._anchor_id not in by_id:
                self._anchor_id = None
            targets = self._active_order_targets()
            self._panel.sync(
                page,
                self._view.selected_ids,
                hidden_selected_id=self._hidden_selected_id,
                can_forward=can_step_z_order(page, targets, forward=True),
                can_backward=can_step_z_order(page, targets, forward=False),
            )
        finally:
            self._syncing = False

    def sync_selection(self) -> None:
        """キャンバス側の選択が変わったときに重ね順タブの選択表示だけを同期する。"""
        if self._view.selected_ids:
            self._hidden_selected_id = None
        self.sync()

    def _on_row_clicked(self, item_id: Id, modifiers: object) -> None:
        if self._syncing:
            return
        self._window.finish_editing()
        page = self._window.current_page
        by_id = {item.id: item for item in page.items}
        clicked = by_id.get(item_id)
        if clicked is None:
            return

        mods = modifiers if isinstance(modifiers, Qt.KeyboardModifier) else Qt.KeyboardModifier.NoModifier
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)

        if clicked.hidden:
            # 隠した行も一覧上では押せるが、ページでは選ばれない。
            self._anchor_id = item_id
            if not (ctrl or shift):
                self._hidden_selected_id = item_id
                self._view.set_selected_ids(())
                self.sync()
            return

        self._hidden_selected_id = None
        ungrouped = self._ungrouped
        expanded = (item_id,) if ungrouped else expand_group_selection(page, (item_id,))
        current = self._view.selected_ids

        if shift:
            has_anchor = self._anchor_id is not None and self._anchor_id in by_id
            anchor = self._anchor_id if has_anchor else (current[0] if current else None)
            if anchor is not None:
                new_ids = select_layer_range(page, anchor, item_id, ungrouped=ungrouped)
            else:
                new_ids = expanded
            self._view.set_selected_ids(new_ids)
            return

        self._anchor_id = item_id
        if ctrl:
            if item_id in current:
                drop = set(expanded)
                new_ids = tuple(iid for iid in current if iid not in drop)
            else:
                new_ids = tuple(dict.fromkeys((*current, *expanded)))
            self._view.set_selected_ids(new_ids)
            return

        if item_id in current:
            promoted = promote_unit_to_front(page, current, item_id, ungrouped=ungrouped)
            if promoted != current:
                self._view.set_selected_ids(promoted)
            return

        self._view.set_selected_ids(expanded)

    def _on_eye_clicked(self, item_id: Id) -> None:
        if not self._window.finish_editing():
            return
        page = self._window.current_page
        item = next((i for i in page.items if i.id == item_id), None)
        if item is None:
            return
        new_doc = set_item_hidden(self._window.document, page.id, item_id, not item.hidden)
        self._window.apply_document(new_doc, fit=False)

    def _on_lock_clicked(self, item_id: Id) -> None:
        if not self._window.finish_editing():
            return
        page = self._window.current_page
        item = next((i for i in page.items if i.id == item_id), None)
        if item is None:
            return
        eff_locked = item.locked or group_has_locked(page, item.group)
        new_doc = set_items_locked(self._window.document, page.id, (item_id,), not eff_locked)
        self._window.apply_document(new_doc, fit=False)

    def _on_rename_committed(self, item_id: Id, new_name: str) -> None:
        page = self._window.current_page
        new_doc = rename_item(self._window.document, page.id, item_id, new_name)
        if not self._window.apply_document(new_doc, fit=False):
            # 空欄などで元に戻した場合も表示を同期しておく
            self.sync()

    def _on_drop_reordered(self, dragged_id: Id, raw_ui_slot: int) -> None:
        if not self._window.finish_editing():
            return
        page = self._window.current_page
        moving = self._drag_moving_ids(dragged_id)
        new_doc = drop_reorder_items(self._window.document, page.id, moving, raw_ui_slot)
        self._window.apply_document(new_doc, fit=False)

    def bring_selected_forward(self) -> bool:
        """選んだもの(まとまり単位)を 1 つ手前へ移す。最前面なら何もしない。"""
        if not self._window.finish_editing():
            return False
        targets = self._active_order_targets()
        if not targets:
            return False
        new_doc = step_z_order(self._window.document, self._window.current_page_id, targets, forward=True)
        return self._window.apply_document(new_doc, fit=False)

    def send_selected_backward(self) -> bool:
        """選んだもの(まとまり単位)を 1 つ奥へ移す。最背面なら何もしない。"""
        if not self._window.finish_editing():
            return False
        targets = self._active_order_targets()
        if not targets:
            return False
        new_doc = step_z_order(self._window.document, self._window.current_page_id, targets, forward=False)
        return self._window.apply_document(new_doc, fit=False)

    def number_graphs(self) -> bool:
        """現在ページの表示中グラフと画像へ (a)(b)... の番号を付け直す。"""
        if not self._window.finish_editing():
            return False
        new_doc = number_page_graphs(self._window.document, self._window.current_page_id)
        if new_doc is None:
            self._window.show_toast("グラフか画像を置いてから押してください")
            return False
        changed = self._window.apply_document(new_doc, fit=False)
        if changed:
            self._window.show_toast("並び順に番号を付け直しました")
        return changed
