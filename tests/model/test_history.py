"""history.py の Undo / Redo / dirty 管理を検証する。"""

from __future__ import annotations

from folica.model.document import Box, default_document
from folica.model.edit import add_item, move_items
from folica.model.history import History


def test_undo_redo_restores_exact_document_and_clears_redo_on_branch() -> None:
    d0 = default_document()
    page_id = d0.pages[0].id
    d1 = add_item(d0, page_id, Box(id="b1", name="箱", kind="rect", x=10.0, y=10.0, w=20.0, h=10.0))
    d2 = move_items(d1, page_id, ("b1",), 5.0, 3.0)

    history = History(d0)
    assert history.current == d0
    assert not history.can_undo
    assert not history.can_redo
    assert not history.is_dirty

    assert history.push(d1) is True
    assert history.push(d2) is True
    assert history.current == d2
    assert history.can_undo
    assert not history.can_redo
    assert history.is_dirty

    assert history.undo() == d1
    assert history.current == d1
    assert history.can_redo
    assert history.undo() == d0
    assert history.current == d0
    assert not history.can_undo
    assert not history.is_dirty

    assert history.undo() is None
    assert history.redo() == d1
    assert history.redo() == d2
    assert history.redo() is None

    # 戻した後に別の操作を積むと、やり直し履歴が消える
    assert history.undo() == d1
    d3 = move_items(d1, page_id, ("b1",), -2.0, 4.0)
    assert history.push(d3) is True
    assert not history.can_redo
    assert history.redo() is None
    assert history.current == d3


def test_push_same_document_does_not_add_history() -> None:
    d0 = default_document()
    history = History(d0)
    assert history.push(d0) is False
    assert not history.can_undo
    assert not history.is_dirty


def test_mark_saved_and_reset() -> None:
    d0 = default_document()
    page_id = d0.pages[0].id
    d1 = add_item(d0, page_id, Box(id="b1", name="箱", kind="rect", x=0.0, y=0.0, w=10.0, h=10.0))

    history = History(d0)
    history.push(d1)
    assert history.is_dirty
    history.mark_saved()
    assert not history.is_dirty

    history.undo()
    assert history.is_dirty
    history.redo()
    assert not history.is_dirty

    d2 = default_document()
    history.reset(d2, mark_saved=True)
    assert history.current == d2
    assert not history.can_undo
    assert not history.can_redo
    assert not history.is_dirty

    history.reset(d1, mark_saved=False)
    assert history.current == d1
    assert history.is_dirty
