"""元に戻す・やり直すを管理する履歴クラス(PySide6 に依存しない)。"""

from __future__ import annotations

from folica.model.document import Document


class History:
    """不変な Document のスナップショットを保持して Undo / Redo を提供する。"""

    def __init__(self, initial: Document) -> None:
        self._current: Document = initial
        self._saved: Document = initial
        self._undo_stack: list[Document] = []
        self._redo_stack: list[Document] = []

    @property
    def current(self) -> Document:
        """現在の Document を返す。"""
        return self._current

    @property
    def can_undo(self) -> bool:
        """元に戻せるか返す。"""
        return bool(self._undo_stack)

    @property
    def can_redo(self) -> bool:
        """やり直せるか返す。"""
        return bool(self._redo_stack)

    @property
    def is_dirty(self) -> bool:
        """保存済みの状態から変更があるか返す。"""
        return self._current != self._saved

    def push(self, doc: Document) -> bool:
        """新しい状態を積む。現在値と同じなら積まずに False を返す。"""
        if doc == self._current:
            return False
        self._undo_stack.append(self._current)
        self._current = doc
        self._redo_stack.clear()
        return True

    def undo(self) -> Document | None:
        """1 つ前の状態に戻して返す。戻せなければ None。"""
        if not self._undo_stack:
            return None
        self._redo_stack.append(self._current)
        self._current = self._undo_stack.pop()
        return self._current

    def redo(self) -> Document | None:
        """1 つ先の状態に進めて返す。進められなければ None。"""
        if not self._redo_stack:
            return None
        self._undo_stack.append(self._current)
        self._current = self._redo_stack.pop()
        return self._current

    def mark_saved(self, doc: Document | None = None) -> None:
        """保存済みの状態を記録する(指定があればその Document、無ければ現在値)。"""
        self._saved = self._current if doc is None else doc

    def reset(self, doc: Document, *, mark_saved: bool = True) -> None:
        """履歴を空にして指定の Document で初期化する。"""
        self._current = doc
        self._undo_stack.clear()
        self._redo_stack.clear()
        if mark_saved:
            self._saved = doc
