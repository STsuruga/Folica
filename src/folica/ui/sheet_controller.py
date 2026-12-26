"""タブとシートの操作(足す・複製・消す・並べ替え・名前)と、一覧の小さな絵。"""

from __future__ import annotations

import math
import time
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, QRectF, Qt, QTimer
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication, QGraphicsScene

from folica.model.document import Document, Graph, Id, Page
from folica.model.edit import get_page, update_page
from folica.model.sheet_style import find_style
from folica.model.sheets import add_sheet, duplicate_sheet, move_sheet, remove_sheet, remove_tab, sheet_tab, sheets_with, tabs

from .canvas.graph_item import GraphVisual
from .canvas.items import build_page_item_graphics
from .settings import own_styles
from .sheet_list import THUMB_MAX_HEIGHT, THUMB_WIDTH
from .sheet_style_dialog import SheetStyleDialog

if TYPE_CHECKING:
    from .main_window import MainWindow

_AT_ONCE_S = 0.03  # 1回に描く時間。多いときは、間をあけて続きを描く
_FINER = 4  # 細い線が点々にならないよう、大きく描いてから縮める
_WAIT_MS = 200  # 続けて直している間は、一覧の絵を描き直さない


def draw_thumbnail(page: Page, visuals: dict[Id, GraphVisual | None], width: int) -> QImage:
    """width は一覧の枠の幅。細長いシートでは、枠の高さに収まる大きさにする。"""
    small = min(width / page.width, width * THUMB_MAX_HEIGHT / THUMB_WIDTH / page.height)
    scale = small * _FINER
    image = QImage(max(1, math.ceil(page.width * scale)), max(1, math.ceil(page.height * scale)), QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.white)
    scene = QGraphicsScene()
    for item in build_page_item_graphics(page, graph_visual_for=visuals.get).values():
        scene.addItem(item)
    painter = QPainter(image)
    painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    scene.render(painter, QRectF(0, 0, page.width * scale, page.height * scale), QRectF(0, 0, page.width, page.height))
    painter.end()
    return image.scaled(
        max(1, round(page.width * small)), max(1, round(page.height * small)),
        Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)


class SheetController(QObject):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self._window, self._list, self._tabs = window, window.sheet_list, window.page_tabs
        self._shown: dict[Id, Id] = {}  # タブごとの、最後に見ていたシート
        self._place: tuple[Id, int] | None = None
        self._drawn: dict[Id, tuple[Page, tuple[tuple[Id, int], ...], int]] = {}
        self._timer = QTimer(self, singleShot=True, interval=_WAIT_MS)
        self._timer.timeout.connect(self.draw_now)
        self._list.sheet_selected.connect(self.open_sheet)
        self._list.add_requested.connect(self.add)
        self._list.duplicate_requested.connect(self.duplicate)
        self._list.delete_requested.connect(self.delete)
        self._list.moved.connect(self.move)
        self._tabs.tab_selected.connect(self.open_tab)
        self._tabs.renamed.connect(self.rename)
        self._tabs.delete_requested.connect(self.delete_tab)

    def forget(self) -> None:
        """別の図を開いた。"""
        self._shown.clear()
        self._drawn.clear()
        self._place = None

    def fallback(self, doc: Document) -> Id:
        """見ていたシートが、元に戻すなどで無くなったときに見せるもの。"""
        if self._place is not None:
            key, at = self._place
            if near := [p for p in doc.pages if sheet_tab(p) == key]:
                return near[min(at, len(near) - 1)].id
        return doc.pages[0].id

    def sync(self) -> None:
        doc, page = self._window.document, self._window.current_page
        sheets = sheets_with(doc, page.id)
        self._place = sheet_tab(page), [s.id for s in sheets].index(page.id)
        self._shown[sheet_tab(page)] = page.id
        self._tabs.set_tabs(tabs(doc), page.id)
        self._list.set_sheets(sheets, page.id)
        self._timer.start()

    def refresh_soon(self) -> None:
        self._timer.start()

    def draw_now(self) -> None:
        window = self._window
        doc, width = window.document, max(1, round(THUMB_WIDTH * window.devicePixelRatioF()))
        here, began, drew = window.current_page, time.perf_counter(), False
        for page in sorted(sheets_with(doc, here.id), key=lambda p: p.id != here.id):
            visuals = {i.id: window.graph_controller.still_visual(doc, i) for i in page.items if isinstance(i, Graph) and not i.hidden}
            key = page, tuple((i, v.token if v is not None else 0) for i, v in visuals.items()), width
            card = self._list.card_for(page.id)  # 別のタブを見ている間に、一覧は絵を捨てる
            if self._drawn.get(page.id) != key or (card is not None and not card.has_thumbnail):
                if drew and time.perf_counter() - began > _AT_ONCE_S:
                    QTimer.singleShot(0, self, self.draw_now)
                    break
                drew = True
                self._list.set_thumbnail(page.id, draw_thumbnail(page, visuals, width))
                self._drawn[page.id] = key
        self._drawn = {p.id: self._drawn[p.id] for p in doc.pages if p.id in self._drawn}

    def open_sheet(self, sheet: Id) -> None:
        by_key = self._list.isAncestorOf(QApplication.focusWidget()) if QApplication.focusWidget() is not None else False
        self._window.select_page(sheet, fit=False)
        if by_key and (card := self._list.card_for(sheet)) is not None:
            card.setFocus()  # 上下のキーで続けて送れるように

    def open_tab(self, first: Id) -> None:
        doc = self._window.document
        sheets = [p.id for p in sheets_with(doc, first)]
        if self._window.current_page_id in sheets:
            return
        last = self._shown.get(sheet_tab(get_page(doc, first)), first)
        self._window.select_page(last if last in sheets else first, fit=True)

    def add(self) -> None:
        self._change(lambda doc, here: add_sheet(doc, here))

    def duplicate(self) -> None:
        self._change(lambda doc, here: duplicate_sheet(doc, here))

    def delete(self) -> None:
        if len(sheets_with(self._window.document, self._window.current_page_id)) > 1:
            self._change(lambda doc, here: remove_sheet(doc, here), done="シートを消しました。Ctrl+Z で戻せます")

    def move(self, sheet: Id, index: int) -> None:
        self._change(lambda doc, here: (move_sheet(doc, sheet, index), here))

    def rename(self, first: Id, name: str) -> None:
        if name.strip():
            self._change(lambda doc, here: (update_page(doc, first, name=name.strip()), here))

    def add_tab(self) -> None:
        window = self._window
        if not window.ready_to_leave():
            return
        dialog = SheetStyleDialog(window)
        if dialog.exec():
            style = dialog.chosen()
            window.add_page_from_preset(style.name, style.width, style.height, style.kind, style.margins)
        window.inspector_link.sync()  # マイスタイルが増えると、呼び名が変わることがある

    def edit_style(self) -> None:
        window = self._window
        if not window.ready_to_leave():
            return
        page = window.current_page
        before = find_style(page, own_styles())
        dialog = SheetStyleDialog(window, page, len(sheets_with(window.document, page.id)))
        if dialog.exec():
            style = dialog.chosen()
            # スタイルの名前のままのタブは、名前もいっしょに変える。自分で付けた名前は残す
            name = style.name if before is not None and page.name == before.name else None
            self._change(lambda doc, here: (update_page(
                doc, page.id, name=name, width=style.width, height=style.height, kind=style.kind, margins=style.margins), here), fit=True)
        window.inspector_link.sync()

    def delete_tab(self, first: Id) -> None:
        doc = self._window.document
        if len(tabs(doc)) == 1:
            self._window.show_toast("最後のタブは消せません")
            return
        inside = {p.id for p in sheets_with(doc, first)}
        self._change(
            lambda doc, here: (left := remove_tab(doc, first))[:1] + ((left[1],) if here in inside else (here,)),
            fit=self._window.current_page_id in inside, done="タブを消しました。Ctrl+Z で戻せます")

    def _change(self, step, *, fit: bool = False, done: str = "") -> None:
        window = self._window
        if not window.ready_to_leave():
            return
        # Graphica で保存した分が届いていなければ、写しを作る前に受け取る
        window.graph_edit.flush_pending()
        doc, shown = step(window.document, window.current_page_id)
        if window.show_after(doc, shown, fit=fit) and done:
            window.show_toast(done)
