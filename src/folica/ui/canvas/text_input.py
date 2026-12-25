"""文字を打っている間だけ、キー・日本語の変換・マウスを受け取って TextEditor に渡す。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QInputMethodEvent, QInputMethodQueryEvent, QKeyEvent, QMouseEvent, QTextFormat

from folica.model.richtext import plain_text
from folica.ui.canvas.text_breaks import index_from_utf16, utf16_length

if TYPE_CHECKING:
    from folica.ui.canvas.text_edit import TextEditor
    from folica.ui.canvas.view import PageCanvasView

_K, _M, _Q = Qt.Key, Qt.KeyboardModifier, Qt.InputMethodQuery
_CTRL_KEYS = frozenset({_K.Key_Z, _K.Key_Y, _K.Key_A, _K.Key_C, _K.Key_X, _K.Key_V, _K.Key_B, _K.Key_I, _K.Key_Plus, _K.Key_Equal})
_CTRL_SHIFT_KEYS = frozenset({_K.Key_Z, _K.Key_Plus, _K.Key_Equal})
_MOVE_KEYS = frozenset({_K.Key_Left, _K.Key_Right, _K.Key_Up, _K.Key_Down, _K.Key_Home, _K.Key_End})
_EDIT_KEYS = frozenset({_K.Key_Backspace, _K.Key_Delete, _K.Key_Return, _K.Key_Enter, _K.Key_Escape})


class TextInputFilter(QObject):
    """attach している間だけ、ビューより先にイベントを見る。使ったものは True を返し、ほかへ渡さない。"""

    QUERIES = _Q.ImEnabled | _Q.ImCursorRectangle | _Q.ImCursorPosition | _Q.ImAnchorPosition | _Q.ImSurroundingText

    def __init__(self, editor: TextEditor, view: PageCanvasView) -> None:
        super().__init__(editor)
        self._editor, self._view = editor, view
        self._attached = self._selecting = False

    def attach(self) -> None:
        self._attached, self._selecting = True, False
        self._view.setAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled, True)
        self._view.installEventFilter(self)
        self._view.viewport().installEventFilter(self)
        QGuiApplication.inputMethod().update(self.QUERIES)

    def detach(self) -> None:
        self._attached = self._selecting = False
        self._view.removeEventFilter(self)
        self._view.viewport().removeEventFilter(self)
        self._view.setAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled, False)
        QGuiApplication.inputMethod().update(self.QUERIES)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if not self._attached:
            return False
        kind = event.type()
        if watched is self._view:
            if kind == QEvent.Type.ShortcutOverride:
                if self._uses_key(event):
                    event.accept()
                    return True
            elif kind == QEvent.Type.KeyPress:
                self._key_press(event)
                return True
            elif kind == QEvent.Type.KeyRelease:
                return True
            elif kind == QEvent.Type.InputMethod:
                self._input_method(event)
                return True
            elif kind == QEvent.Type.InputMethodQuery:
                self._answer(event)
                return True
            elif kind in (QEvent.Type.FocusIn, QEvent.Type.FocusOut):
                self._editor.set_focused(kind == QEvent.Type.FocusIn)
            return False
        if kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick):
            return self._mouse_press(event, double=kind == QEvent.Type.MouseButtonDblClick)
        if kind == QEvent.Type.MouseMove:
            return self._mouse_move(event)
        if kind == QEvent.Type.MouseButtonRelease and self._selecting:
            self._selecting = False
            return True
        return False

    # --- キー ---

    @staticmethod
    def _is_command(event: QKeyEvent) -> bool:
        """Ctrl を使う操作か。右の Alt(AltGr)は Ctrl+Alt として届き、これは文字を打つキー。"""
        mods = event.modifiers()
        return bool(mods & _M.ControlModifier) and not mods & _M.AltModifier

    def _uses_key(self, event: QKeyEvent) -> bool:
        """メニューのショートカットより先に、編集が使うキーか。保存や開くなどは、メニューに渡す。"""
        if not self._is_command(event):
            return not event.modifiers() & (_M.AltModifier | _M.MetaModifier)
        keys = _CTRL_SHIFT_KEYS if event.modifiers() & _M.ShiftModifier else _CTRL_KEYS
        return event.key() in keys or event.key() in _MOVE_KEYS or event.key() in _EDIT_KEYS

    def _key_press(self, event: QKeyEvent) -> None:
        editor, key = self._editor, event.key()
        event.accept()
        if editor.preedit:
            return  # 変換中の Enter や Esc は、変換に使う
        command, shift = self._is_command(event), bool(event.modifiers() & _M.ShiftModifier)
        if key == _K.Key_Escape or (command and key in (_K.Key_Return, _K.Key_Enter)):
            editor.finish()
        elif key in _MOVE_KEYS:
            self._move(key, command, shift)
        elif key in (_K.Key_Backspace, _K.Key_Delete):
            editor.delete("word" if command else "char", key == _K.Key_Delete)
        elif key in (_K.Key_Return, _K.Key_Enter):
            editor.insert("\n")
        elif command:
            self._command(key, shift)
        elif event.text().isprintable():
            editor.insert(event.text())

    def _move(self, key: int, command: bool, shift: bool) -> None:
        if key in (_K.Key_Left, _K.Key_Right):
            self._editor.move("word" if command else "char", key == _K.Key_Right, extend=shift)
        elif key in (_K.Key_Up, _K.Key_Down):
            self._editor.move_line(key == _K.Key_Down, extend=shift)
        else:
            self._editor.move_edge(key == _K.Key_End, whole=command, extend=shift)

    def _command(self, key: int, shift: bool) -> None:
        editor = self._editor
        if key == _K.Key_Plus:
            editor.toggle_script("super")
        elif key == _K.Key_Equal:
            editor.toggle_script("sub")
        elif key == _K.Key_Z:
            editor.redo() if shift else editor.undo()
        elif shift:
            return
        elif key == _K.Key_Y:
            editor.redo()
        elif key == _K.Key_A:
            editor.select_all()
        elif key == _K.Key_B:
            editor.toggle_bold()
        elif key == _K.Key_I:
            editor.toggle_italic()
        elif key == _K.Key_V:
            editor.insert(QGuiApplication.clipboard().text())  # 書式は受け取らない
        elif key in (_K.Key_C, _K.Key_X) and editor.has_selection:
            QGuiApplication.clipboard().setText(editor.selected_text())
            if key == _K.Key_X:
                editor.delete("char", True)

    # --- 日本語の変換 ---

    def _input_method(self, event: QInputMethodEvent) -> None:
        editor, preedit = self._editor, event.preeditString()
        event.accept()
        line = self._caret_line()
        caret, target = len(preedit), None
        for attribute in event.attributes():
            start = attribute.start
            if attribute.type == QInputMethodEvent.AttributeType.Cursor:
                caret = index_from_utf16(preedit, start)
            elif attribute.type == QInputMethodEvent.AttributeType.TextFormat:
                if attribute.value is not None and attribute.value.hasProperty(QTextFormat.Property.BackgroundBrush):
                    target = (index_from_utf16(preedit, start), index_from_utf16(preedit, start + attribute.length))
            elif attribute.type == QInputMethodEvent.AttributeType.Selection:  # 確定した文字の再変換
                para, ends = editor.caret[0], (start, start + attribute.length)
                editor.set_caret((para, index_from_utf16(line, max(ends))), anchor=(para, index_from_utf16(line, max(0, min(ends)))))
        if event.replacementLength() > 0:
            para, base = editor.caret[0], utf16_length(line[:editor.caret[1]]) + event.replacementStart()
            first, last = (index_from_utf16(line, max(0, units)) for units in (base, base + event.replacementLength()))
            editor.set_caret((para, last), anchor=(para, first))
        editor.compose(event.commitString(), preedit, caret, target)

    def _caret_line(self) -> str:
        para = self._editor.caret[0]
        return plain_text(self._editor.rich).split("\n")[para]

    def _answer(self, event: QInputMethodQueryEvent) -> None:
        for query in (_Q.ImEnabled, _Q.ImCursorRectangle, _Q.ImAnchorRectangle, _Q.ImCursorPosition, _Q.ImAnchorPosition,
                      _Q.ImSurroundingText, _Q.ImCurrentSelection, _Q.ImHints):
            if event.queries() & query:
                event.setValue(query, self._value(query))
        event.accept()

    def _value(self, query: Qt.InputMethodQuery) -> object:
        editor, line = self._editor, self._caret_line()
        (start_para, start), (end_para, end) = editor.selection
        para, index = editor.caret
        if query == _Q.ImEnabled:
            return True
        if query in (_Q.ImCursorRectangle, _Q.ImAnchorRectangle):
            return self.caret_rect_in_view()
        if query == _Q.ImHints:
            return 0
        if query == _Q.ImSurroundingText:
            return line
        if query == _Q.ImCurrentSelection:
            return editor.selected_text()
        if query == _Q.ImAnchorPosition:
            # 段落をまたいで選んでいるときは、カーソルのある段落の中だけを答える
            other = (start if (para, index) == (end_para, end) else end) if start_para == end_para else index
            return utf16_length(line[:other])
        return utf16_length(line[:index])

    def caret_rect_in_view(self) -> QRectF:
        """カーソルの場所(ビューの px)。変換の候補は、この下に出る。"""
        rect = self._view.viewportTransform().mapRect(self._editor.caret_rect())
        rect.translate(QPointF(self._view.viewport().pos()))
        rect.setWidth(max(1.0, rect.width()))
        return rect

    # --- マウス ---

    def _mouse_press(self, event: QMouseEvent, *, double: bool) -> bool:
        if event.button() != Qt.MouseButton.LeftButton:
            return True
        point = self._view.scene_pos_from_viewport(event.position())
        if not self._editor.is_inside(point):
            # 外を押したら確定して、その押し下げは、いつもの道具に渡す
            self._view.notify_before_selection_change()
            self._editor.finish()
            return False
        self._view.setFocus()
        if double:
            self._editor.select_word_at(point)
        else:
            self._editor.point_to(point, extend=bool(event.modifiers() & _M.ShiftModifier))
            self._selecting = True
        return True

    def _mouse_move(self, event: QMouseEvent) -> bool:
        point = self._view.scene_pos_from_viewport(event.position())
        if self._selecting and event.buttons() & Qt.MouseButton.LeftButton:
            self._editor.point_to(point, extend=True)
            return True
        self._selecting = False
        if not self._editor.is_inside(point):
            return False
        self._view.viewport().setCursor(Qt.CursorShape.IBeamCursor)
        return True
