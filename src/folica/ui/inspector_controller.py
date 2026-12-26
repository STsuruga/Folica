"""設定の欄・図の上の寸法の線・中身の変更をつなぐ。"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject

from folica.model.document import Graph, Id
from folica.model.edit import update_items
from folica.model.geometry import item_bounds
from folica.model.sheets import sheets_with

from .picture_controller import preview_of
from .sync_controller import SyncController

if TYPE_CHECKING:
    from .main_window import MainWindow


class InspectorController(QObject):
    """欄からの頼みを受けて中身を変え、選んだものに欄と寸法の線を合わせる。"""

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self._window = window
        self._panel = window.inspector
        self._view = window.canvas_view
        self.graph_sync = SyncController(window)
        self._panel.page_size_committed.connect(window.update_current_page_size)
        self._panel.items_update_requested.connect(self._update_items)
        self._panel.items_preview_requested.connect(
            lambda changes: self._view.render_preview_page(preview_of(window.current_page, changes)))
        self._panel.dimension_focus_changed.connect(self._show_dimension)
        self._panel.select_all_graphs_requested.connect(self.select_all_graphs)
        self._panel.group_requested.connect(window.group_selected)
        self._panel.ungroup_requested.connect(window.ungroup_selected)
        self._panel.feature_requested.connect(self._on_feature)
        self._view.page_previewed.connect(lambda page: self._panel.update_preview(page, self._view.selected_ids))
        self._panel.before_change = self._settle_text
        self._view.text_editor.active_changed.connect(lambda _active: self.sync())
        self._view.active_tool_changed.connect(lambda _name: self.sync())
        self._view.set_before_selection_change(lambda: window.finish_editing())

    def sync(self) -> None:
        """今の中身と選んだものに、欄と寸法の線を合わせる。"""
        window = self._window
        self._panel.set_state(
            window.shown_page,
            self._view.selected_ids,
            projects=window.document.projects,
            ungrouped=self._view.active_tool_name == "direct",
            sync=self.graph_sync.state(),
            sheet_count=len(sheets_with(window.document, window.current_page_id)),
        )
        self._show_dimension(self._panel.focused_axis())

    def select_all_graphs(self) -> None:
        graphs = [i for i in self._window.current_page.items if isinstance(i, Graph) and not i.hidden]
        self._view.set_selected_ids(tuple(g.id for g in sorted(graphs, key=lambda g: (g.x, g.y))))

    def _settle_text(self) -> None:
        """打った文字を確定し、欄に新しい中身を渡す。何も打っていなければ、終えると消えるので続ける。"""
        if not self._view.text_editor.is_blank:
            self._view.text_editor.finish()

    def _update_items(self, changes: Mapping[Id, Mapping[str, object]]) -> None:
        window, editor = self._window, self._view.text_editor
        for change in changes.values():
            if "sides" in change:
                self._view.next_sides = int(change["sides"])  # 次に描く多角形も、同じ角の数で始める
        if editor.take_changes(changes):
            self.sync()
            return
        editor.finish()
        existing = {item.id for item in window.current_page.items}  # 空にして終えた文字は、もう無い
        changes = {item_id: change for item_id, change in changes.items() if item_id in existing}
        if not window.apply_document(update_items(window.document, window.current_page.id, changes), fit=False):
            self._view.show_document_page()  # つまみを元の所で離したとき、仮の見た目を残さない

    def _show_dimension(self, axis: str) -> None:
        page, ids = self._window.shown_page, self._view.selected_ids
        by_id = {i.id: i for i in page.items}
        if not axis or len(ids) != 1 or ids[0] not in by_id:
            self._view.overlay_layer.set_dimensions("", None)
            return
        sizes = self._view.measure_page_text_sizes(page)
        self._view.overlay_layer.set_dimensions(axis, item_bounds(by_id[ids[0]], items_by_id=by_id, text_sizes=sizes))

    def _on_feature(self, name: str) -> None:
        if name == "graphica":
            ids = self._view.selected_ids
            if len(ids) == 1:
                self._window.graph_edit.open_graph(ids[0])
        elif name in ("sync_on", "sync_off"):
            if not self.graph_sync.switch(name == "sync_on"):
                self.sync()  # やめたので、印を元に戻す
        elif name in ("clear_on", "clear_off"):
            if not self._window.pictures.set_clear(name == "clear_on"):
                self.sync()
        elif name == "pick_clear":
            self._window.pictures.pick_clear_color()
        elif name == "crop":
            self._window.pictures.crop()
        else:
            self._window.show_not_implemented(name)
