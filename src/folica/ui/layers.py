"""右側パネルの「重ね順」タブ(差分更新・ドラッグ並べ替え・目と鍵・インライン名前変更)。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from html import escape

from PySide6.QtCore import QMimeData, QPointF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QDrag,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDragMoveEvent,
    QDropEvent,
    QFocusEvent,
    QGuiApplication,
    QInputMethodEvent,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from folica.model.document import Id, Page, Text
from folica.model.layers import layer_display_name, layer_icon_name

from .icons import load_icon
from .inspector.fields import repolish
from .inspector.sections import action_button, note_card
from .theme import LIGHT_PALETTE, ThemePalette

LAYER_MIME_TYPE = "application/x-folica-layer-id"
_DRAG_THRESHOLD_PX = 5.0
_ROW_HEIGHT_PX = 32


@dataclass(frozen=True)
class _RowState:
    icon_name: str
    display_name: str
    editable_name: str
    can_rename: bool
    grouped: bool
    locked: bool
    hidden: bool
    selected: bool


class _RenameLineEdit(QLineEdit):
    """日本語変換中の Enter/Esc を邪魔しない、重ね順の行内名前入力欄。"""

    committed = Signal(str)
    cancelled = Signal()

    def __init__(self, initial_text: str, parent: QWidget | None = None) -> None:
        super().__init__(initial_text, parent)
        self.setProperty("role", "layerRename")
        self.setFixedHeight(24)
        self._composing = False
        self._preedit = ""
        self._finished = False

    def inputMethodEvent(self, event: QInputMethodEvent) -> None:
        self._preedit = event.preeditString()
        self._composing = bool(self._preedit)
        super().inputMethodEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if self._composing and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Escape):
            event.accept()
            return
        if not self._composing:
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                event.accept()
                self.finish_commit()
                return
            if key == Qt.Key.Key_Escape:
                event.accept()
                self.finish_cancel()
                return
        super().keyPressEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        if not self._finished:
            self.finish_commit()

    def finish_commit(self) -> None:
        if self._finished:
            return
        self._finished = True
        if self._composing and self._preedit:
            before = self.text()
            pre = self._preedit
            method = QGuiApplication.inputMethod()
            method.commit()
            method.reset()
            self._composing = False
            self._preedit = ""
            if self.text() == before and pre:
                self.insert(pre)
        self.committed.emit(self.text())

    def finish_cancel(self) -> None:
        if self._finished:
            return
        self._finished = True
        if self._composing:
            QGuiApplication.inputMethod().reset()
            self._composing = False
            self._preedit = ""
        self.cancelled.emit()


class _LayerRow(QFrame):
    """重ね順一覧の 1 行(種別アイコン・名前・目・鍵)。"""

    clicked = Signal(str, object)  # item_id, Qt.KeyboardModifier
    double_clicked = Signal(str)
    eye_clicked = Signal(str)
    lock_clicked = Signal(str)
    drag_requested = Signal(str)
    rename_committed = Signal(str, str)
    rename_cancelled = Signal(str)

    def __init__(self, item_id: Id, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.item_id = item_id
        self.setObjectName(f"layerRow_{item_id}")
        self.setProperty("role", "layerRow")
        self.setProperty("selected", False)
        self.setProperty("hiddenRow", False)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFixedHeight(_ROW_HEIGHT_PX)

        self._state: _RowState | None = None
        self._full_name = ""
        self._drag_origin: QPointF | None = None
        self._pressed_handled = False
        self._suppress_release = False
        self._rename_edit: _RenameLineEdit | None = None

        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(6, 2, 4, 2)
        self._layout.setSpacing(4)

        self.group_bar = QFrame(self)
        self.group_bar.setProperty("role", "layerGroupBar")
        self.group_bar.setFixedSize(3, 18)
        self.group_bar.setToolTip("まとまり")
        self.group_bar.hide()
        self._layout.addWidget(self.group_bar)

        self.kind_label = QLabel(self)
        self.kind_label.setFixedSize(16, 16)
        self.kind_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._layout.addWidget(self.kind_label)

        self.name_label = QLabel("", self)
        self.name_label.setProperty("role", "layerName")
        self.name_label.setTextFormat(Qt.TextFormat.PlainText)
        self.name_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._layout.addWidget(self.name_label, stretch=1)

        self.eye_button = QToolButton(self)
        self.eye_button.setObjectName(f"layerEye_{item_id}")
        self.eye_button.setProperty("role", "layerIcon")
        self.eye_button.setFixedSize(24, 24)
        self.eye_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.eye_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.eye_button.clicked.connect(lambda _c=False: self.eye_clicked.emit(self.item_id))
        self._layout.addWidget(self.eye_button)

        self.lock_button = QToolButton(self)
        self.lock_button.setObjectName(f"layerLock_{item_id}")
        self.lock_button.setProperty("role", "layerIcon")
        self.lock_button.setFixedSize(24, 24)
        self.lock_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.lock_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lock_button.clicked.connect(lambda _c=False: self.lock_clicked.emit(self.item_id))
        self._layout.addWidget(self.lock_button)

    @property
    def is_renaming(self) -> bool:
        return self._rename_edit is not None

    @property
    def rename_edit(self) -> _RenameLineEdit | None:
        return self._rename_edit

    @property
    def state(self) -> _RowState | None:
        return self._state

    def apply_state(self, state: _RowState, palette: ThemePalette, *, force_icons: bool = False) -> bool:
        """変わった項目だけを反映する。何も変わらなければ False を返す。"""
        prev = self._state
        if prev == state and not force_icons:
            return False
        self._state = state

        if prev is None or prev.grouped != state.grouped:
            self.group_bar.setVisible(state.grouped)

        if prev is None or prev.display_name != state.display_name:
            self._full_name = state.display_name
            self._refresh_elided_name()

        need_repolish = False
        if prev is None or prev.selected != state.selected:
            self.setProperty("selected", state.selected)
            need_repolish = True
        if prev is None or prev.hidden != state.hidden:
            self.setProperty("hiddenRow", state.hidden)
            need_repolish = True
        if need_repolish:
            repolish(self)
            repolish(self.name_label)

        if force_icons or prev is None or prev.icon_name != state.icon_name or prev.hidden != state.hidden:
            kind_color = palette.muted if state.hidden else palette.sub
            self.kind_label.setPixmap(load_icon(state.icon_name, size=16, color=kind_color).pixmap(QSize(16, 16)))

        if force_icons or prev is None or prev.hidden != state.hidden:
            eye_icon = "eye-off" if state.hidden else "eye"
            eye_color = palette.accent if state.hidden else palette.sub
            self.eye_button.setIcon(load_icon(eye_icon, size=16, color=eye_color))
            self.eye_button.setIconSize(QSize(16, 16))
            self.eye_button.setToolTip("表示する" if state.hidden else "隠す")
            self.eye_button.setProperty("iconName", eye_icon)

        if force_icons or prev is None or prev.locked != state.locked:
            lock_icon = "lock" if state.locked else "lock-open"
            lock_color = palette.accent if state.locked else palette.muted
            self.lock_button.setIcon(load_icon(lock_icon, size=16, color=lock_color))
            self.lock_button.setIconSize(QSize(16, 16))
            self.lock_button.setToolTip("動かせるようにする" if state.locked else "動かないようにする")
            self.lock_button.setProperty("iconName", lock_icon)

        return True

    def _refresh_elided_name(self) -> None:
        avail = max(40, self.name_label.width() if self.name_label.width() > 0 else 150)
        shown = self.name_label.fontMetrics().elidedText(self._full_name, Qt.TextElideMode.ElideRight, avail)
        self.name_label.setText(shown)
        if shown != self._full_name:
            self.name_label.setToolTip(f"<span>{escape(self._full_name)}</span>")
        else:
            self.name_label.setToolTip("")

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self._full_name:
            self._refresh_elided_name()

    def start_rename(self) -> bool:
        if self._state is None or not self._state.can_rename:
            return False
        if self._rename_edit is not None:
            self._rename_edit.setFocus()
            return True
        edit = _RenameLineEdit(self._state.editable_name, self)
        edit.committed.connect(self._on_rename_committed)
        edit.cancelled.connect(self._on_rename_cancelled)
        self._rename_edit = edit
        self.name_label.hide()
        self._layout.insertWidget(2, edit, stretch=1)
        edit.selectAll()
        edit.setFocus()
        return True

    def finish_rename(self) -> bool:
        if self._rename_edit is None:
            return False
        self._rename_edit.finish_commit()
        return True

    def cancel_rename(self) -> bool:
        if self._rename_edit is None:
            return False
        self._rename_edit.finish_cancel()
        return True

    def _close_rename_edit(self) -> None:
        edit = self._rename_edit
        if edit is None:
            return
        self._rename_edit = None
        self._layout.removeWidget(edit)
        edit.hide()
        edit.setParent(None)
        edit.deleteLater()
        self.name_label.show()

    def _on_rename_committed(self, text: str) -> None:
        self._close_rename_edit()
        self.rename_committed.emit(self.item_id, text)

    def _on_rename_cancelled(self) -> None:
        self._close_rename_edit()
        self.rename_cancelled.emit(self.item_id)

    def _is_interactive_child(self, pos: QPointF) -> bool:
        child = self.childAt(pos.toPoint())
        return child in (self.eye_button, self.lock_button) or (
            self._rename_edit is not None and child is self._rename_edit
        )

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self._is_interactive_child(event.position()):
            super().mousePressEvent(event)
            return
        self._drag_origin = QPointF(event.position())
        self._suppress_release = False
        mods = event.modifiers()
        has_mod = bool(mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier))
        already_selected = self._state is not None and self._state.selected
        if has_mod or not already_selected:
            self._pressed_handled = True
            self.clicked.emit(self.item_id, mods)
        else:
            self._pressed_handled = False
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if (
            self._drag_origin is not None
            and self._rename_edit is None
            and (event.buttons() & Qt.MouseButton.LeftButton)
        ):
            delta = event.position() - self._drag_origin
            if (delta.x() ** 2 + delta.y() ** 2) ** 0.5 >= _DRAG_THRESHOLD_PX:
                self._drag_origin = None
                self._suppress_release = True
                self.drag_requested.emit(self.item_id)
                event.accept()
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            had_origin = self._drag_origin is not None
            self._drag_origin = None
            if had_origin and not self._pressed_handled and not self._suppress_release:
                self.clicked.emit(self.item_id, event.modifiers())
            self._pressed_handled = False
            self._suppress_release = False
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and not self._is_interactive_child(event.position()):
            self._drag_origin = None
            self._suppress_release = True
            self.double_clicked.emit(self.item_id)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class _LayerListWidget(QWidget):
    """行の差分管理とドラッグ＆ドロップ並べ替えを担うコンテナ。"""

    drop_reordered = Signal(str, int)  # dragged_id, raw_ui_slot
    drag_moved = Signal(float)  # 引いている所の高さ

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("layersListContent")
        self.setAcceptDrops(True)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(6, 4, 6, 4)
        self._layout.setSpacing(2)
        self._layout.addStretch(1)

        self._rows: dict[Id, _LayerRow] = {}
        self._order: tuple[Id, ...] = ()
        self._drop_slot: int | None = None
        self._palette: ThemePalette = LIGHT_PALETTE
        self._slot_resolver: Callable[[Id, int], int] | None = None

    @property
    def order(self) -> tuple[Id, ...]:
        return self._order

    @property
    def drop_slot(self) -> int | None:
        return self._drop_slot

    def row_for(self, item_id: Id) -> _LayerRow | None:
        return self._rows.get(item_id)

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        if self._drop_slot is not None:
            self.update()

    def set_slot_resolver(self, resolver: Callable[[Id, int], int] | None) -> None:
        self._slot_resolver = resolver

    def begin_drag(self, item_id: Id) -> None:
        if item_id not in self._rows:
            return
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData(LAYER_MIME_TYPE, item_id.encode("utf-8"))
        drag.setMimeData(mime)
        try:
            drag.exec(Qt.DropAction.MoveAction)
        finally:
            if self._drop_slot is not None:
                self._drop_slot = None
                self.update()

    def _raw_slot_at(self, y: float) -> int:
        for idx, item_id in enumerate(self._order):
            row = self._rows[item_id]
            if y < row.geometry().center().y():
                return idx
        return len(self._order)

    def _decode_drag_id(self, mime: QMimeData | None) -> str | None:
        if mime is None or not mime.hasFormat(LAYER_MIME_TYPE):
            return None
        try:
            raw = bytes(mime.data(LAYER_MIME_TYPE)).decode("utf-8")
        except UnicodeDecodeError:
            return None
        return raw if raw in self._rows else None

    def _update_drop_indicator(self, dragged_id: Id, y: float) -> None:
        raw_slot = self._raw_slot_at(y)
        resolved = self._slot_resolver(dragged_id, raw_slot) if self._slot_resolver is not None else raw_slot
        if resolved != self._drop_slot:
            self._drop_slot = resolved
            self.update()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        dragged_id = self._decode_drag_id(event.mimeData())
        if dragged_id is None:
            event.ignore()
            return
        event.setDropAction(Qt.DropAction.MoveAction)
        event.accept()
        self._update_drop_indicator(dragged_id, event.position().y())

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        dragged_id = self._decode_drag_id(event.mimeData())
        if dragged_id is None:
            event.ignore()
            return
        event.setDropAction(Qt.DropAction.MoveAction)
        event.accept()
        self._update_drop_indicator(dragged_id, event.position().y())
        self.drag_moved.emit(event.position().y())

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        if self._drop_slot is not None:
            self._drop_slot = None
            self.update()
        event.accept()

    def dropEvent(self, event: QDropEvent) -> None:
        dragged_id = self._decode_drag_id(event.mimeData())
        if dragged_id is None:
            event.ignore()
            return
        raw_slot = self._raw_slot_at(event.position().y())
        if self._drop_slot is not None:
            self._drop_slot = None
            self.update()
        event.setDropAction(Qt.DropAction.MoveAction)
        event.accept()
        self.drop_reordered.emit(dragged_id, raw_slot)

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        if self._drop_slot is None or not self._order:
            return
        slot = max(0, min(len(self._order), self._drop_slot))
        if slot == 0:
            y = float(self._rows[self._order[0]].geometry().top())
        elif slot >= len(self._order):
            y = float(self._rows[self._order[-1]].geometry().bottom())
        else:
            prev_bot = self._rows[self._order[slot - 1]].geometry().bottom()
            next_top = self._rows[self._order[slot]].geometry().top()
            y = (prev_bot + next_top) / 2.0

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(QColor(self._palette.selection))
        pen.setWidthF(2.0)
        painter.setPen(pen)
        painter.drawLine(QPointF(8.0, y), QPointF(max(12.0, self.width() - 8.0), y))
        painter.end()


class LayersPanel(QWidget):
    """右パネルの「重ね順」タブ本体。変わった行だけを更新し、スクロール位置と編集を保つ。"""

    row_clicked = Signal(str, object)
    eye_clicked = Signal(str)
    lock_clicked = Signal(str)
    rename_committed = Signal(str, str)
    drop_reordered = Signal(str, int)
    forward_clicked = Signal()
    backward_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("layersPanel")
        self._palette: ThemePalette = LIGHT_PALETTE
        self._editing_id: Id | None = None
        self._last_updated_count = 0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 12)
        layout.setSpacing(8)

        self.heading_label = QLabel("重ね順", objectName="inspectorHeading")
        layout.addWidget(self.heading_label)

        self.hint_label = QLabel("上にあるものほど手前", objectName="layersHint")
        self.hint_label.setProperty("role", "fieldLabel")
        layout.addWidget(self.hint_label)

        self.empty_card = note_card("ページに置いたものがここに並びます", "layersEmptyCard")
        layout.addWidget(self.empty_card)

        self.scroll_area = QScrollArea(self)
        self.scroll_area.setObjectName("layersScroll")
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_widget = _LayerListWidget(self.scroll_area)
        self.list_widget.drop_reordered.connect(self.drop_reordered.emit)
        self.scroll_area.setWidget(self.list_widget)
        # 端まで引いたら送る。送らないと、長い一覧で見えていない所へ運べない
        self.list_widget.drag_moved.connect(lambda y: self.scroll_area.ensureVisible(0, round(y), 0, _ROW_HEIGHT_PX))
        layout.addWidget(self.scroll_area, stretch=1)

        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 4, 0, 0)
        btn_row.setSpacing(6)
        self.forward_button: QPushButton = action_button("手前へ", "layersForwardButton")
        self.forward_button.setToolTip("手前へ (Ctrl+])")
        self.forward_button.clicked.connect(lambda _c=False: self.forward_clicked.emit())
        self.backward_button: QPushButton = action_button("奥へ", "layersBackwardButton")
        self.backward_button.setToolTip("奥へ (Ctrl+[)")
        self.backward_button.clicked.connect(lambda _c=False: self.backward_clicked.emit())
        self.forward_button.setEnabled(False)
        self.backward_button.setEnabled(False)
        btn_row.addWidget(self.forward_button)
        btn_row.addWidget(self.backward_button)
        layout.addLayout(btn_row)

        self.scroll_area.hide()

    @property
    def last_updated_count(self) -> int:
        """直前の sync で実際に書き換えた行数(性能テスト・確認用)。"""
        return self._last_updated_count

    def ordered_ids(self) -> tuple[Id, ...]:
        """現在一覧に表示している ID の並び(上から手前→奥)を返す。"""
        return self.list_widget.order

    def row_for(self, item_id: Id) -> _LayerRow | None:
        return self.list_widget.row_for(item_id)

    def is_renaming(self) -> bool:
        return self._editing_id is not None and (row := self.row_for(self._editing_id)) is not None and row.is_renaming

    def set_drop_slot_resolver(self, resolver: Callable[[Id, int], int] | None) -> None:
        self.list_widget.set_slot_resolver(resolver)

    def _create_row(self, item_id: Id) -> _LayerRow:
        row = _LayerRow(item_id, self.list_widget)
        row.clicked.connect(self.row_clicked.emit)
        row.double_clicked.connect(self.start_rename)
        row.eye_clicked.connect(self.eye_clicked.emit)
        row.lock_clicked.connect(self.lock_clicked.emit)
        row.drag_requested.connect(self.list_widget.begin_drag)
        row.rename_committed.connect(self._on_row_rename_committed)
        row.rename_cancelled.connect(self._on_row_rename_cancelled)
        return row

    def start_rename(self, item_id: Id) -> bool:
        if self._editing_id is not None and self._editing_id != item_id:
            self.finish_editing()
        row = self.row_for(item_id)
        if row is None or not row.start_rename():
            return False
        self._editing_id = item_id
        return True

    def finish_editing(self) -> bool:
        """名前を打っている途中なら確定する。確定処理を行ったら True。"""
        editing_id = self._editing_id
        if editing_id is None:
            return False
        row = self.row_for(editing_id)
        self._editing_id = None
        if row is None:
            return False
        return row.finish_rename()

    def cancel_editing(self) -> bool:
        """名前を打っている途中なら取り消して元へ戻す。"""
        editing_id = self._editing_id
        if editing_id is None:
            return False
        row = self.row_for(editing_id)
        self._editing_id = None
        if row is None:
            return False
        return row.cancel_rename()

    def _on_row_rename_committed(self, item_id: Id, text: str) -> None:
        if self._editing_id == item_id:
            self._editing_id = None
        self.rename_committed.emit(item_id, text)

    def _on_row_rename_cancelled(self, item_id: Id) -> None:
        if self._editing_id == item_id:
            self._editing_id = None

    def sync(
        self,
        page: Page | None,
        selected_ids: tuple[Id, ...],
        *,
        hidden_selected_id: Id | None = None,
        can_forward: bool = False,
        can_backward: bool = False,
    ) -> None:
        """現在ページと選択状態に合わせて、変わった行と順序だけを差分更新する。"""
        self.forward_button.setEnabled(can_forward)
        self.backward_button.setEnabled(can_backward)

        items_ui = tuple(reversed(page.items)) if page is not None else ()
        has_items = bool(items_ui)
        self.empty_card.setVisible(not has_items)
        self.scroll_area.setVisible(has_items)

        new_order = tuple(item.id for item in items_ui)
        new_id_set = set(new_order)
        lw = self.list_widget
        selected_set = set(selected_ids)
        if hidden_selected_id is not None and hidden_selected_id in new_id_set:
            selected_set.add(hidden_selected_id)

        # 消えた行だけを取り除く
        removed_ids = [iid for iid in lw._rows if iid not in new_id_set]
        for iid in removed_ids:
            row = lw._rows.pop(iid)
            if self._editing_id == iid:
                self._editing_id = None
            lw._layout.removeWidget(row)
            row.hide()
            row.setParent(None)
            row.deleteLater()

        # グループごとのロック状態を O(N) で前計算(200 個でも O(N) を保つ)
        locked_groups: set[Id] = set()
        if page is not None:
            for item in page.items:
                if item.group is not None and item.locked:
                    locked_groups.add(item.group)

        updated_count = len(removed_ids)
        for item in items_ui:
            row = lw._rows.get(item.id)
            if row is None:
                row = self._create_row(item.id)
                lw._rows[item.id] = row
                lw._layout.insertWidget(lw._layout.count() - 1, row)
            eff_locked = item.locked or (item.group is not None and item.group in locked_groups)
            state = _RowState(
                icon_name=layer_icon_name(item),
                display_name=layer_display_name(item),
                editable_name=item.name,
                can_rename=not isinstance(item, Text),
                grouped=item.group is not None,
                locked=eff_locked,
                hidden=item.hidden,
                selected=item.id in selected_set,
            )
            if row.apply_state(state, self._palette):
                updated_count += 1

        if new_order != lw._order:
            for idx, iid in enumerate(new_order):
                row = lw._rows[iid]
                existing_item = lw._layout.itemAt(idx)
                if existing_item is None or existing_item.widget() is not row:
                    lw._layout.insertWidget(idx, row)
                    updated_count += 1
            lw._order = new_order

        self._last_updated_count = updated_count

    def update_icons(self, palette: ThemePalette) -> None:
        """テーマ切替時に全行のアイコン色とドロップ線色を更新する。"""
        self._palette = palette
        self.list_widget.set_palette(palette)
        for row in self.list_widget._rows.values():
            if row.state is not None:
                row.apply_state(row.state, palette, force_icons=True)
