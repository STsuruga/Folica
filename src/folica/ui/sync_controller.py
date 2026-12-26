"""グラフの同期を切る・入れる。中身が違うときは、どちらに合わせるかを聞く。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QButtonGroup, QDialog, QRadioButton, QWidget

from folica.model.document import Id, Page
from folica.model.sheets import sheet_label
from folica.model.sync import Keep, SyncState, differs_from_others, find_graph, pages_using, rejoin, set_apart, sync_state

from .inspector.sync_card import places
from .powerpoint_dialog import PlainDialog, card, small_label

if TYPE_CHECKING:
    from .main_window import MainWindow

OFF_TOAST = "同期を切りました。直しても、このグラフだけが替わります"
ON_TOAST = "同期を入れました"


class KeepDialog(PlainDialog):
    """最初は、替わるグラフが少ない「ほかのグラフに合わせる」。"""

    def __init__(self, others: str, parent: QWidget | None = None) -> None:
        super().__init__("同期を入れる", parent)
        self.add_heading("どちらのグラフに合わせますか?")
        self.body.addWidget(small_label("このグラフと、ほかの同じグラフの中身が違います。合わせた後でも、元に戻せます。"))
        self._group = QButtonGroup(self)
        self.others_radio = self._option("ほかのグラフに合わせる", "このグラフが替わります")
        self.mine_radio = self._option("このグラフに合わせる", f"{others}の同じグラフが替わります")
        self.others_radio.setChecked(True)
        self.add_buttons("合わせる")

    def _option(self, title: str, text: str) -> QRadioButton:
        frame, layout = card()
        radio = QRadioButton(title)
        self._group.addButton(radio)
        layout.addWidget(radio)
        layout.addWidget(small_label(text, 22))
        self.body.addWidget(frame)
        return radio

    def keep(self) -> Keep:
        return "mine" if self.mine_radio.isChecked() else "others"


def ask_keep(parent: QWidget | None, others: str) -> Keep | None:
    dialog = KeepDialog(others, parent)
    accepted = dialog.exec() == QDialog.DialogCode.Accepted
    dialog.deleteLater()
    return dialog.keep() if accepted else None


class SyncController(QObject):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self._window = window
        self.ask_keep: Callable[[str], Keep | None] = lambda others: ask_keep(window, others)

    def state(self) -> SyncState | None:
        """1つだけ選んだグラフの同期。出せないときは None。"""
        doc, ids = self._window.document, self._window.selected_ids
        graph = find_graph(doc, ids[0]) if len(ids) == 1 else None
        if graph is None or doc.projects[graph.project].removed:
            return None
        state = sync_state(doc, graph.id)
        return replace(state, moving=self._named(state.moving), apart=self._named(state.apart))

    def _named(self, pages: tuple[Page, ...]) -> tuple[Page, ...]:
        return tuple(replace(p, name=sheet_label(self._window.document, p)) for p in pages)

    def switch(self, on: bool) -> bool:
        """変えたら True。やめたときは、呼んだ側が印を元に戻す。"""
        window = self._window
        if self.state() is None or not window.finish_editing():
            return False
        # Graphica で保存した分が届いていなければ、切り替える前の決まりで先に受け取る
        window.graph_edit.flush_pending()
        if (state := self.state()) is None or state.on == on:
            return False
        graph_id, doc = window.selected_ids[0], window.document
        if not on:
            changed = window.apply_document(set_apart(doc, graph_id), fit=False)
            if changed:
                window.show_toast(OFF_TOAST)
            return changed
        keep: Keep | None = "others"
        if differs_from_others(doc, graph_id):
            keep = self.ask_keep(places(self._on_pages(graph_id), window.current_page_id))
            if keep is None or window.document is not doc:
                return False
        changed = window.apply_document(rejoin(doc, graph_id, keep), fit=False)
        if changed:
            window.show_toast(ON_TOAST)
        return changed

    def _on_pages(self, graph_id: Id) -> tuple[Page, ...]:
        doc = self._window.document
        return self._named(pages_using(doc, find_graph(doc, graph_id).apart_from or ""))
