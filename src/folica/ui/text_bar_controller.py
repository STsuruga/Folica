"""文字の帯を、打っている文字のそばに出し、押されたことを編集に伝える。"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject

from .canvas import PageCanvasView
from .text_bar import TextBar, place_bar


class TextBarController(QObject):
    """帯は、最初に文字を打つときに作る。"""

    def __init__(self, view: PageCanvasView) -> None:
        super().__init__(view)
        self._view, self._editor = view, view.text_editor
        self.bar: TextBar | None = None
        self._editor.active_changed.connect(self._on_active)
        self._editor.changed.connect(self._sync)
        view.zoom_changed.connect(lambda _zoom: self._place())
        for scroll in (view.horizontalScrollBar(), view.verticalScrollBar()):
            scroll.valueChanged.connect(lambda _value: self._place())
        view.installEventFilter(self)

    def _on_active(self, active: bool) -> None:
        if active and self.bar is None:
            self.bar = TextBar(self._view)
            self.bar.style_clicked.connect(self._apply_style)
            self.bar.symbol_clicked.connect(self._editor.insert)
            self.bar.resized.connect(self._place)
        if self.bar is None:
            return
        if active:
            self.bar.close_palette()
            self._sync()
            self.bar.show()
            self.bar.raise_()
            self.bar.adjustSize()
            self._place()
        else:
            self.bar.hide()

    def _apply_style(self, name: str) -> None:
        if name == "bold":
            self._editor.toggle_bold()
        elif name == "italic":
            self._editor.toggle_italic()
        else:
            self._editor.toggle_script("super" if name == "super" else "sub")

    def _sync(self) -> None:
        if self.bar is not None and self._editor.is_active:
            self.bar.show_style(self._editor.current_style)
            self._place()

    def _place(self) -> None:
        if self.bar is None or not self._editor.is_active:
            return
        viewport = self._view.viewport()
        target = self._view.viewportTransform().mapRect(self._editor.text_rect()).translated(viewport.pos())
        x, y = place_bar(target, self.bar.size(), viewport.size())
        self.bar.move(x + viewport.x(), y + viewport.y())

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Resize:
            self._place()
        return False
