"""右側の「設定」「重ね順」パネル。"""

from __future__ import annotations

import math

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from folica.model.document import MAX_PAGE_SIZE_MM, Page

_ERROR_RANGE = f"0 より大きく、{MAX_PAGE_SIZE_MM:g} までの数を入れてください"


def _format_mm(value: float) -> str:
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def _parse_page_size(raw: str) -> float | None:
    try:
        value = float(raw.strip())
    except ValueError:
        return None
    if not 0 < value <= MAX_PAGE_SIZE_MM:
        return None
    return value


def _repolish(widget: QWidget) -> None:
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


class InspectorPanel(QFrame):
    """幅 300 px の右側パネル（T3 時点でページ幅・高さ編集と重ね順案内を提供）。"""

    page_size_committed = Signal(float, float)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("inspectorPanel")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFixedWidth(300)
        self._page: Page | None = None
        self._syncing = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        tab_bar = QFrame(objectName="inspectorTabs", frameShape=QFrame.Shape.NoFrame)
        tab_layout = QHBoxLayout(tab_bar)
        tab_layout.setContentsMargins(14, 0, 14, 0)
        tab_layout.setSpacing(16)

        tab_group = QButtonGroup(self)
        tab_group.setExclusive(True)
        self.stack = QStackedWidget()

        for index, (label, obj_name) in enumerate((("設定", "inspectorTabProps"), ("重ね順", "inspectorTabLayers"))):
            btn = QPushButton(label, checkable=True, checked=index == 0)
            btn.setObjectName(obj_name)
            btn.setProperty("role", "inspectorTab")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            tab_group.addButton(btn, index)
            tab_layout.addWidget(btn)

        self.stack.addWidget(self._build_props_page())
        self.stack.addWidget(self._build_layers_page())
        tab_layout.addStretch(1)
        tab_group.idClicked.connect(self.stack.setCurrentIndex)
        layout.addWidget(tab_bar)
        layout.addWidget(self.stack, stretch=1)

    def _build_props_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        self.props_heading_label = QLabel("設定")
        self.props_heading_label.setObjectName("inspectorHeading")
        layout.addWidget(self.props_heading_label)

        size_card = QFrame(objectName="inspectorGroupCard", frameShape=QFrame.Shape.NoFrame)
        size_layout = QVBoxLayout(size_card)
        size_layout.setContentsMargins(10, 10, 10, 10)
        size_layout.setSpacing(6)

        group_title = QLabel("ページの大きさ")
        group_title.setObjectName("inspectorGroupTitle")
        size_layout.addWidget(group_title)

        self.width_input = self._add_mm_row(size_layout, "幅", "pageWidthInput", "width")
        self.height_input = self._add_mm_row(size_layout, "高さ", "pageHeightInput", "height")

        self.page_error_label = QLabel("")
        self.page_error_label.setObjectName("pageErrorLabel")
        self.page_error_label.setProperty("role", "errorNote")
        self.page_error_label.setWordWrap(True)
        self.page_error_label.hide()
        size_layout.addWidget(self.page_error_label)
        layout.addWidget(size_card)

        note_card = QFrame(objectName="inspectorNoteCard", frameShape=QFrame.Shape.NoFrame)
        note_layout = QVBoxLayout(note_card)
        note_layout.setContentsMargins(12, 10, 12, 10)
        hint = QLabel("何も選んでいません")
        hint.setObjectName("inspectorHint")
        hint.setWordWrap(True)
        note_layout.addWidget(hint)
        layout.addWidget(note_card)
        layout.addStretch(1)
        return page

    def _add_mm_row(self, parent_layout: QVBoxLayout, label_text: str, obj_name: str, field: str) -> QLineEdit:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)

        lbl = QLabel(label_text)
        lbl.setProperty("role", "fieldLabel")
        lbl.setFixedWidth(44)
        row.addWidget(lbl)

        edit = QLineEdit()
        edit.setObjectName(obj_name)
        edit.setAlignment(Qt.AlignmentFlag.AlignRight)
        edit.editingFinished.connect(lambda f=field: self._commit_dimension(f))
        edit.textEdited.connect(lambda _text, w=edit: self._clear_field_error(w))
        row.addWidget(edit, stretch=1)

        unit = QLabel("mm")
        unit.setProperty("role", "unitLabel")
        row.addWidget(unit)
        parent_layout.addLayout(row)
        return edit

    @staticmethod
    def _build_layers_page() -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        title = QLabel("重ね順")
        title.setObjectName("inspectorHeading")
        layout.addWidget(title)

        card = QFrame(objectName="inspectorNoteCard", frameShape=QFrame.Shape.NoFrame)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(12, 10, 12, 10)
        hint = QLabel("ページに置いたものがここに並びます")
        hint.setObjectName("inspectorHint")
        hint.setWordWrap(True)
        card_layout.addWidget(hint)
        layout.addWidget(card)
        layout.addStretch(1)
        return page

    def _set_error(self, widget: QLineEdit, has_error: bool) -> None:
        if bool(widget.property("error")) != has_error:
            widget.setProperty("error", has_error)
            _repolish(widget)

    def _clear_field_error(self, widget: QLineEdit) -> None:
        self._set_error(widget, False)
        if not bool(self.width_input.property("error")) and not bool(self.height_input.property("error")):
            self.page_error_label.clear()
            self.page_error_label.hide()

    def _clear_all_errors(self) -> None:
        self._set_error(self.width_input, False)
        self._set_error(self.height_input, False)
        self.page_error_label.clear()
        self.page_error_label.hide()

    def commit_pending(self) -> bool:
        """打ちかけの値を確定する。使えない値だったら False(理由は欄に出る)。"""
        fields = (("width", self.width_input), ("height", self.height_input))
        return all(self._commit_dimension(field) for field, widget in fields if widget.isModified())

    def _commit_dimension(self, field: str) -> bool:
        if self._syncing or self._page is None:
            return True
        widget = self.width_input if field == "width" else self.height_input
        prev = self._page.width if field == "width" else self._page.height
        parsed = _parse_page_size(widget.text())
        if parsed is None:
            self._set_error(widget, True)
            self.page_error_label.setText(_ERROR_RANGE)
            self.page_error_label.show()
            self._syncing = True
            widget.setText(_format_mm(prev))
            self._syncing = False
            return False
        self._clear_field_error(widget)
        if math.isclose(parsed, prev, rel_tol=0.0, abs_tol=1e-9):
            return True
        new_w = parsed if field == "width" else self._page.width
        new_h = parsed if field == "height" else self._page.height
        self.page_size_committed.emit(new_w, new_h)
        return True

    def set_page(self, page: Page | None) -> None:
        """表示対象ページの情報を反映し、エラー状態を初期化する。"""
        self._page = page
        self._syncing = True
        try:
            if page is None:
                self.props_heading_label.setText("設定")
                self.width_input.clear()
                self.height_input.clear()
            else:
                self.props_heading_label.setText(f"{page.name}のページ")
                self.width_input.setText(_format_mm(page.width))
                self.height_input.setText(_format_mm(page.height))
            self._clear_all_errors()
        finally:
            self._syncing = False
