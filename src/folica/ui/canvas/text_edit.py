"""図の上で、その場で文字を打つ。文字は表示と同じ絵で描き、カーソルと選んだ範囲だけを上に描く。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, QPointF, QRectF, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

from folica.model import richtext as rt
from folica.model.document import Box, Id, Page, RichText, Run, ScriptStyle, Text, new_id
from folica.model.edit import add_item, delete_items, update_item
from folica.model.geometry import expand_group_selection
from folica.model.layers import is_item_locked_for_edit
from folica.model.richtext import Position
from folica.ui.canvas.items import hit_test_item
from folica.ui.canvas.text_buffer import Step, TextBuffer
from folica.ui.canvas.text_input import TextInputFilter
from folica.ui.canvas.text_layout import TextLayout, layout_for_item
from folica.ui.canvas.text_marks import TextMarksItem

if TYPE_CHECKING:
    from folica.ui.canvas.view import PageCanvasView

DEFAULT_FONT, DEFAULT_COLOR = "Arial", "#111111"
_DEFAULT_SIZE_PT = {"paper": 8.0, "slide": 18.0}
_HINT = "文字を打つ。Enter で改行、Esc か外をクリックで終わり"
_NEAR_PX = 6.0  # 文字のすぐ外を押しても、文字の中とみなす
_MIN_TARGET_PX = 28.0


class TextEditor(QObject):
    """打ち始めから確定まで。確定するまで Document は変えない。"""

    changed = Signal()  # 文字、カーソル、書式のどれかが変わった
    active_changed = Signal(bool)

    def __init__(self, view: PageCanvasView) -> None:
        super().__init__(view)
        self._view = view
        self._item: Text | Box | None = None  # 編集しているもの(文字は、打つ前のまま)
        self._is_new = False
        self._buffer = TextBuffer(RichText(((),), DEFAULT_FONT, 8.0, DEFAULT_COLOR))
        self._preedit, self._preedit_caret = "", 0
        self._preedit_target: tuple[int, int] | None = None  # 変換中の文字のうち、いま変換している所
        self._platform_committed = False
        self._goal_x: float | None = None  # 上下に動くとき、保つ横の位置
        self._layout = TextLayout(self._buffer.rich)
        self._marks = TextMarksItem()
        self._caret_visible = True
        self._blink = QTimer(self)
        self._blink.timeout.connect(self._on_blink)
        self._input = TextInputFilter(self, view)

    @property
    def is_active(self) -> bool: return self._item is not None

    @property
    def item_id(self) -> Id | None: return self._item.id if self._item is not None else None

    @property
    def rich(self) -> RichText:
        """確定した文字(変換中のものは入らない)。"""
        return self._buffer.rich

    @property
    def caret(self) -> Position: return self._buffer.caret

    @property
    def selection(self) -> tuple[Position, Position]: return self._buffer.selection

    @property
    def has_selection(self) -> bool: return self._buffer.has_selection

    @property
    def preedit(self) -> str: return self._preedit

    @property
    def marks(self) -> TextMarksItem: return self._marks

    @property
    def current_style(self) -> Run: return self._buffer.current_style

    @property
    def is_blank(self) -> bool:
        """今終えると、文字が残らないか。"""
        return self.is_active and not self._preedit and rt.is_blank(self.rich)

    # --- 始める・終える ---

    def start_new(self, x: float, y: float) -> bool:
        """(x, y) を左上に、空の文字を打ち始める。確定するまで Document には入れない。"""
        self._settle_all()
        page = self._document_page()
        if page is None:
            return False
        rich = RichText(((),), DEFAULT_FONT, _DEFAULT_SIZE_PT[page.kind], DEFAULT_COLOR)
        return self._begin(Text(self._unused_id(), "文字", x, y, rich), is_new=True)

    def start_existing(self, item_id: Id) -> bool:
        """置いてある文字、または四角・丸の中の文字を、全部選んだ状態で打ち直す。"""
        self._settle_all()
        page = self._document_page()
        item = next((i for i in page.items if i.id == item_id), None) if page is not None else None
        if (
            not isinstance(item, (Text, Box))
            or item.hidden
            or is_item_locked_for_edit(page, item.id, ungrouped=self._view.active_tool_name == "direct")
        ):
            return False
        return self._begin(item, is_new=False)

    def start_at(self, viewport_pos: QPointF) -> bool:
        """その場所にある文字か、四角・丸を打ち直す。無ければ False。"""
        page = self._document_page()
        if page is None:
            return False
        point = self._view.scene_pos_from_viewport(viewport_pos)
        hit = hit_test_item(page, (point.x(), point.y()), 4.0 / self._view.px_per_mm)
        return hit is not None and self.start_existing(hit.id)

    def _settle_all(self) -> None:
        self._view.notify_before_selection_change()
        self.finish()

    def _begin(self, item: Text | Box, *, is_new: bool) -> bool:
        view, page = self._view, self._document_page()
        if page is None:
            return False
        rich = item.text or RichText(((),), DEFAULT_FONT, _DEFAULT_SIZE_PT[page.kind], DEFAULT_COLOR, "center")
        buffer = TextBuffer(rich)
        # 新しい文字は仮のページにしか無いので、先に見せてから選ぶ
        view.render_preview_page(self._page_with(page, item, buffer.rich, is_new))
        selected = (item.id,) if (is_new or view.active_tool_name == "direct") else expand_group_selection(page, (item.id,))
        view.set_selected_ids(selected)
        self._item, self._is_new, self._buffer, self._goal_x = item, is_new, buffer, None
        view.scene().addItem(self._marks)
        view.setFocus()
        self._input.attach()
        self._refresh()
        view.status_hint_changed.emit(_HINT)
        self.active_changed.emit(True)
        return True

    def finish(self) -> bool:
        """打った文字を確定する。中身が変わったら True。空なら文字を消す。"""
        if not self.is_active:
            return False
        self._settle_preedit()
        item, is_new, rich = self._item, self._is_new, rt.normalize(self.rich)
        blank = rt.is_blank(rich)
        self._stop()
        doc, page = self._view.document, self._document_page()
        new_doc = None
        if doc is not None and page is not None and item is not None:
            if is_new:
                new_doc = None if blank else add_item(doc, page.id, replace(item, text=rich))
            elif item.text is None or rich != rt.normalize(item.text):
                if not blank:
                    new_doc = update_item(doc, page.id, item.id, text=rich)
                elif isinstance(item, Text):
                    new_doc = delete_items(doc, page.id, (item.id,))
                elif item.text is not None:
                    new_doc = update_item(doc, page.id, item.id, text=None)
        if new_doc is not None:
            self._view.commit_document(new_doc)
        else:
            self._view.show_document_page()
        self._view.status_hint_changed.emit(self._view.active_tool.status_hint)
        self.active_changed.emit(False)
        return new_doc is not None

    def _stop(self) -> None:
        self._input.detach()
        self._blink.stop()
        self._item = None
        self._preedit, self._preedit_target = "", None
        if self._marks.scene() is not None:
            self._marks.scene().removeItem(self._marks)
        self._view.reset_cursor()

    def on_document_replaced(self) -> None:
        """打っている途中に、ほかの所で中身が変わった。打っているものが残っていれば、そのまま続ける。"""
        if self._item is None:
            return
        page = self._document_page()
        current = next((i for i in page.items if i.id == self._item.id), None) if page is not None else None
        if page is not None and (self._is_new or isinstance(current, (Text, Box))):
            self._item = self._item if self._is_new else current
            self._refresh()
        else:
            self._stop()
            self.active_changed.emit(False)

    def take_changes(self, changes: Mapping[Id, Mapping[str, object]]) -> bool:
        """まだ何も打っていない文字の書式や位置を変える。終えると消えてしまうので、打つ前の設定として受け取る。"""
        own = changes.get(self._item.id) if self._item is not None and self.is_blank else None
        if own is None or not (self._is_new or set(own) == {"text"}):
            return False
        text = own.get("text")
        if isinstance(text, RichText):
            self._buffer.set_format(text)
        self._item = replace(self._item, **{key: value for key, value in own.items() if key != "text"})
        self._refresh()
        return True

    # --- 見せる ---

    def _document_page(self) -> Page | None:
        doc = self._view.document
        return next((p for p in doc.pages if p.id == self._view.page_id), None) if doc is not None else None

    def _unused_id(self) -> Id:
        used = {item.id for page in self._view.document.pages for item in page.items}
        while (candidate := new_id()) in used:
            pass
        return candidate

    @staticmethod
    def _page_with(page: Page, item: Text | Box, rich: RichText, is_new: bool) -> Page:
        shown = replace(item, text=rich)
        return replace(page, items=(*page.items, shown) if is_new else tuple(shown if i.id == item.id else i for i in page.items))

    def _refresh(self) -> None:
        """文字が変わった後に、図とカーソルを描き直す。"""
        page = self._document_page()
        if page is None or self._item is None:
            return
        shown = self._buffer.with_preedit(self._preedit)
        self._layout = layout_for_item(replace(self._item, text=shown))
        self._view.render_preview_page(self._page_with(page, self._item, shown, self._is_new))
        self._refresh_marks()

    def _refresh_marks(self) -> None:
        self._caret_visible = True
        if self._view.hasFocus() and QApplication.cursorFlashTime() > 0:
            self._blink.start(max(100, QApplication.cursorFlashTime() // 2))
        self._place_marks()
        QGuiApplication.inputMethod().update(self._input.QUERIES)
        self.changed.emit()

    def _place_marks(self) -> None:
        self._marks.set_marks(
            caret=self.caret_rect() if self._caret_visible else None,
            selection=self._layout.range_rects(*self.selection) if self.has_selection and not self._preedit else (),
            underlines=self._layout.underlines(self.selection[0], len(self._preedit), self._preedit_target),
            color=self.rich.color,
        )

    def caret_rect(self) -> QRectF:
        """カーソルの場所(ページの mm、幅 0)。"""
        if self._preedit:
            para, index = self.selection[0]
            return self._layout.caret_rect((para, index + self._preedit_caret), self._buffer.typing_style.script)
        return self._layout.caret_rect(self.caret, self._buffer.style.script)

    def text_rect(self) -> QRectF:
        """打っている文字の範囲(ページの mm)。"""
        return self._layout.rect()

    def _on_blink(self) -> None:
        self._caret_visible = not self._caret_visible
        self._place_marks()

    def set_focused(self, focused: bool) -> None:
        """キーの行き先が離れたら、カーソルの点滅を止める。編集は終えない(設定の欄を触っていることがある)。"""
        if focused:
            self._refresh_marks()
            return
        self._settle_preedit()
        self._blink.stop()
        self._caret_visible = False
        self._place_marks()

    # --- 文字を変える ---

    def _edited(self) -> None:
        self._goal_x = None
        self._refresh()
        self._scroll_to_caret()

    def insert(self, text: str) -> None:
        """打った文字、貼り付けた文字、特殊文字を入れる。選んでいた所は置き換わる。"""
        self._settle_preedit()
        self._buffer.insert(text)
        self._edited()

    def delete(self, step: Step, forward: bool) -> None:
        self._buffer.delete(step, forward)
        self._edited()

    def toggle_script(self, script: ScriptStyle) -> None:
        self._settle_preedit()
        self._buffer.toggle_script(script)
        self._edited()

    def toggle_bold(self) -> None:
        self._settle_preedit()
        self._buffer.toggle_bold()
        self._edited()

    def toggle_italic(self) -> None:
        self._settle_preedit()
        self._buffer.toggle_italic()
        self._edited()

    def undo(self) -> None:
        self._buffer.undo()
        self._edited()

    def redo(self) -> None:
        self._buffer.redo()
        self._edited()

    def selected_text(self) -> str:
        return self._buffer.selected_text()

    # --- 日本語の変換 ---

    def compose(self, commit: str, preedit: str, caret: int, target: tuple[int, int] | None) -> None:
        """変換で確定した文字と、変換中の文字を受け取る。選んでいた所は、確定するまで消さない。"""
        self._preedit, self._preedit_target = "", None
        if commit:
            self._platform_committed = True
            self._buffer.insert(commit)
        self._preedit = rt.clean_input(preedit).replace("\n", "")
        self._preedit_caret = max(0, min(caret, len(self._preedit)))
        self._preedit_target = target
        self._refresh()

    def _settle_preedit(self) -> None:
        """変換中なら、見えている文字で確定する。"""
        if not self._preedit:
            return
        shown, self._platform_committed = self._preedit, False
        # Windows は、ここで変換中の文字を確定として送ってくる。来なければ自分で入れる(二重に入れない)
        method = QGuiApplication.inputMethod()
        method.commit()
        method.reset()
        self._preedit, self._preedit_target = "", None
        if not self._platform_committed:
            self._buffer.insert(shown)
        self._edited()

    # --- カーソル ---

    def set_caret(self, pos: Position, *, extend: bool = False, anchor: Position | None = None) -> None:
        """カーソルを動かす。extend なら、選んだ範囲を伸ばす。"""
        self._settle_preedit()
        self._buffer.set_caret(pos, extend=extend, anchor=anchor)
        self._goal_x = None
        self._refresh_marks()
        self._scroll_to_caret()

    def move(self, step: Step, forward: bool, *, extend: bool = False) -> None:
        if self.has_selection and not extend and step == "char":
            self.set_caret(self.selection[1 if forward else 0])
        else:
            self.set_caret(self._buffer.neighbor(self.caret, step, forward), extend=extend)

    def move_line(self, down: bool, *, extend: bool = False) -> None:
        rect = self._layout.caret_rect(self.caret)
        goal = self._goal_x if self._goal_x is not None else rect.x()
        self.set_caret(self._layout.position_at(goal, rect.center().y() + (1 if down else -1) * self._layout.line_height), extend=extend)
        self._goal_x = goal

    def move_edge(self, end: bool, *, whole: bool = False, extend: bool = False) -> None:
        if whole:
            target = rt.end_position(self.rich) if end else (0, 0)
        else:
            target = (self.caret[0], len(self._buffer.line(self.caret[0])) if end else 0)
        self.set_caret(target, extend=extend)

    def select_all(self) -> None:
        self.set_caret(rt.end_position(self.rich), anchor=(0, 0))

    def _scroll_to_caret(self) -> None:
        self._view.ensureVisible(self.caret_rect().adjusted(-0.1, 0.0, 0.1, 0.0), 12, 12)

    # --- マウス(場所はページの mm) ---

    def is_inside(self, point: QPointF) -> bool:
        """文字か、文字の入っている四角・丸の中か。"""
        near = _NEAR_PX / self._view.px_per_mm
        rect = self._layout.rect()
        short = max(0.0, _MIN_TARGET_PX / self._view.px_per_mm - rect.width())
        if isinstance(self._item, Box):
            rect = rect.united(QRectF(self._item.x, self._item.y, self._item.w, self._item.h))
            return rect.adjusted(0.0, -near, 0.0, near).contains(point)
        return rect.adjusted(-near, -near, near + short, near).contains(point)

    def point_to(self, point: QPointF, *, extend: bool) -> None:
        self.set_caret(self._layout.position_at(point.x(), point.y()), extend=extend)

    def select_word_at(self, point: QPointF) -> None:
        self._buffer.select_word(self._layout.position_at(point.x(), point.y()))
        self._goal_x = None
        self._refresh_marks()
