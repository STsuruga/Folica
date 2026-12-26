"""右側の「設定」「重ね順」パネル本体とページ/混在セクション。"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from html import escape

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from folica.model.document import MAX_PAGE_SIZE_MM, Arrow, Box, Curve, Graph, Id, Item, Page, Picture, Project, Text
from folica.model.sync import SyncState

from ..layers import LayersPanel
from ..theme import ThemePalette
from .fields import FontField
from .sections import BaseSection, ItemSection, SelectionKind, _common, action_button, error_label, note_card

_MARGIN = 16


def classify_selection(items: tuple[Item, ...], *, ungrouped: bool = False) -> SelectionKind:
    """選択要素から表示すべきセクション種別を決める。"""
    if not items:
        return "page"
    if not ungrouped and any(item.group is not None for item in items):
        return "group_or_mixed"
    for kind, cls in (("graph", Graph), ("text", Text), ("box", Box), ("arrow", Arrow), ("curve", Curve), ("picture", Picture)):
        if all(isinstance(i, cls) for i in items):
            return kind  # type: ignore[return-value]
    return "group_or_mixed"


class PageSection(BaseSection):
    """何も選んでいないときのページ設定セクション。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        size_card = self._card("シートの大きさ")
        self.page_error_label = error_label("pageErrorLabel")
        self.width_field = self._num(
            size_card, "幅", "mm", 0.0, MAX_PAGE_SIZE_MM, exclusive_min=True,
            object_name="pageWidthInput", error_label=self.page_error_label,
        )
        self.height_field = self._num(
            size_card, "高さ", "mm", 0.0, MAX_PAGE_SIZE_MM, exclusive_min=True,
            object_name="pageHeightInput", error_label=self.page_error_label,
        )
        size_card.body_layout.addWidget(self.page_error_label)
        self.same_size_note = QLabel("", objectName="inspectorHint")
        self.same_size_note.setWordWrap(True)
        self.same_size_note.hide()
        size_card.body_layout.addWidget(self.same_size_note)
        self.width_field.committed.connect(lambda v: self._emit_size(width=v))
        self.height_field.committed.connect(lambda v: self._emit_size(height=v))

        graphs_card = self._card("このシートのグラフ全部")
        self._graphs_error = error_label()
        self.all_graphs_pt = self._num(
            graphs_card, "文字", "pt", 1.0, 500.0, allow_empty=True,
            placeholder="Graphica のまま", object_name="allGraphsFontPtInput", error_label=self._graphs_error,
        )
        graphs_card.body_layout.addWidget(self._graphs_error)
        self.all_graphs_pt.committed.connect(lambda v: self._emit_all_graphs("font_pt", v))
        self.all_graphs_font = FontField("書体", allow_empty=True, empty_label="Graphica のまま", object_name="allGraphsFontCombo")
        self._connect_choice(self.all_graphs_font.font_committed, lambda v: self._emit_all_graphs("font", v))
        graphs_card.body_layout.addWidget(self.all_graphs_font)
        self.select_all_graphs_btn = action_button("グラフを全部選ぶ", "selectAllGraphsButton")
        self.select_all_graphs_btn.clicked.connect(lambda _c=False: self.select_all_graphs_requested.emit())
        graphs_card.body_layout.addWidget(self.select_all_graphs_btn)
        self._layout.addWidget(note_card("何も選んでいません"))

    def _emit_size(self, *, width: float | None = None, height: float | None = None) -> None:
        if self._page is not None:
            self.page_size_committed.emit(
                self._page.width if width is None else width,
                self._page.height if height is None else height,
            )

    def _emit_all_graphs(self, name: str, value: object) -> None:
        if self._page is None:
            return
        graphs = [item for item in self._page.items if isinstance(item, Graph)]
        if graphs:
            self.items_update_requested.emit({g.id: {name: value} for g in graphs})

    def show_sheet_count(self, count: int) -> None:
        self.same_size_note.setText(f"このタブのシート {count} 枚が、全部この大きさになります")
        self.same_size_note.setVisible(count > 1)

    def bind(self, page: Page | None) -> None:
        self._page = page
        if page is None:
            self.width_field.set_value(None)
            self.height_field.set_value(None)
            self.all_graphs_pt.set_value(None)
            self.all_graphs_pt.setEnabled(False)
            self.all_graphs_font.set_value(None)
            self.all_graphs_font.setEnabled(False)
            self.select_all_graphs_btn.setEnabled(False)
            return
        self.width_field.set_value(page.width)
        self.height_field.set_value(page.height)
        graphs = [item for item in page.items if isinstance(item, Graph)]
        self.all_graphs_pt.setEnabled(bool(graphs))
        self.all_graphs_font.setEnabled(bool(graphs))
        self.select_all_graphs_btn.setEnabled(bool(graphs))
        val, mixed = _common([g.font_pt for g in graphs]) if graphs else (None, False)
        self.all_graphs_pt.set_value(val, mixed=mixed)
        font, mixed = _common([g.font for g in graphs]) if graphs else (None, False)
        self.all_graphs_font.set_value(font, mixed=mixed, extra_fonts=tuple(g.font for g in graphs if g.font))


class GroupOrMixedSection(BaseSection):
    """まとまり・異種混在選択時のセクション。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.group_btn = action_button("まとめる", "groupButton")
        self.ungroup_btn = action_button("ばらす", "ungroupButton")
        self.group_btn.clicked.connect(lambda _c=False: self.group_requested.emit())
        self.ungroup_btn.clicked.connect(lambda _c=False: self.ungroup_requested.emit())
        row.addWidget(self.group_btn)
        row.addWidget(self.ungroup_btn)
        self._layout.addLayout(row)
        self._note = note_card("まとめる (Ctrl+G) / ばらす (Ctrl+Shift+G)")
        self._note_label = self._note.findChild(QLabel, "inspectorHint")
        self._layout.addWidget(self._note)
        self._layout.addStretch(1)

    def bind(self, page: Page, items: tuple[Item, ...]) -> None:
        self._page, self._items = page, items
        sel_ids = {i.id for i in items}
        existing_groups = {i.group for i in items if i.group is not None}
        member_ids = {i.id for i in page.items if i.id in sel_ids or i.group in existing_groups}
        member_groups = {i.group for i in page.items if i.id in member_ids}
        single_group = len(member_groups) == 1 and None not in member_groups
        self.group_btn.setEnabled(len(member_ids) >= 2 and not single_group)
        self.ungroup_btn.setEnabled(bool(existing_groups))
        if self._note_label is not None:
            if single_group:
                self._note_label.setText("中の1つだけを直すときは、ダイレクト選択 (A) で選びます")
            else:
                self._note_label.setText("まとめる (Ctrl+G) / ばらす (Ctrl+Shift+G)")


def _heading_for(page: Page | None, items: tuple[Item, ...], kind: SelectionKind) -> str:
    if page is None:
        return "設定"
    if kind == "page":
        return f"{page.name}のタブ"
    if len(items) == 1:
        item = items[0]
        return "文字" if isinstance(item, Text) else (item.name or "選んだもの")
    if kind == "box":
        kinds = {i.kind for i in items if isinstance(i, Box)}
        label = {"rect": "四角", "ellipse": "丸", "polygon": "多角形"}[kinds.pop()] if len(kinds) == 1 else "図形"
        return f"{label} {len(items)} 個"
    labels = {"graph": "グラフ", "text": "文字", "arrow": "矢印", "curve": "曲線", "picture": "画像"}
    if kind in labels:
        return f"{labels[kind]} {len(items)} 個"
    groups = {i.group for i in items}
    return "まとまり" if len(groups) == 1 and None not in groups else f"{len(items)} 個を選択"


class InspectorPanel(QFrame):
    """幅 300 px の右側パネル。選択内容に合わせて設定セクションを切り替える。"""

    page_size_committed = Signal(float, float)
    items_update_requested = Signal(dict)
    items_preview_requested = Signal(dict)
    dimension_focus_changed = Signal(str)
    select_all_graphs_requested = Signal()
    group_requested = Signal()
    ungroup_requested = Signal()
    feature_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("inspectorPanel")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFixedWidth(300)
        self._page: Page | None = None
        self._selected_ids: tuple[Id, ...] = ()
        self._active_kind: SelectionKind = "page"
        self._palette: ThemePalette | None = None
        # 欄から中身を変える前に呼ぶ(打っている途中の文字を確定させる)
        self.before_change: Callable[[], None] = lambda: None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        tab_bar = QFrame(objectName="inspectorTabs", frameShape=QFrame.Shape.NoFrame)
        tab_layout = QHBoxLayout(tab_bar)
        tab_layout.setContentsMargins(16, 0, 14, 0)
        tab_layout.setSpacing(16)

        tab_group = QButtonGroup(self)
        tab_group.setExclusive(True)
        self.stack = QStackedWidget()
        for index, (label, obj_name) in enumerate((("設定", "inspectorTabProps"), ("重ね順", "inspectorTabLayers"))):
            btn = QPushButton(label, checkable=True, checked=index == 0, objectName=obj_name)
            btn.setProperty("role", "inspectorTab")
            btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            tab_group.addButton(btn, index)
            tab_layout.addWidget(btn)

        self.layers_panel = LayersPanel()
        self.stack.addWidget(self._build_props_page())
        self.stack.addWidget(self.layers_panel)
        tab_layout.addStretch(1)
        tab_group.idClicked.connect(self._on_tab_clicked)
        layout.addWidget(tab_bar)
        layout.addWidget(self.stack, stretch=1)

    def _on_tab_clicked(self, index: int) -> None:
        self.commit_pending()
        self.layers_panel.finish_editing()
        self.stack.setCurrentIndex(index)

    def _register_section(self, section: BaseSection) -> None:
        section.before_change = lambda: self.before_change()
        section.page_size_committed.connect(self.page_size_committed.emit)
        section.items_preview_requested.connect(self.items_preview_requested.emit)
        section.items_update_requested.connect(self.items_update_requested.emit)
        section.dimension_focus_changed.connect(self.dimension_focus_changed.emit)
        section.select_all_graphs_requested.connect(self.select_all_graphs_requested.emit)
        section.group_requested.connect(self.group_requested.emit)
        section.ungroup_requested.connect(self.ungroup_requested.emit)
        section.feature_requested.connect(self.feature_requested.emit)
        self._section_stack.addWidget(section)

    def _get_section(self, kind: SelectionKind) -> BaseSection:
        section = self._sections.get(kind)
        if section is not None:
            return section
        section = GroupOrMixedSection() if kind == "group_or_mixed" else ItemSection(kind)
        self._register_section(section)
        self._sections[kind] = section
        if self._palette is not None:
            section.update_icons(self._palette)
        return section

    def _build_props_page(self) -> QWidget:
        scroll = QScrollArea(widgetResizable=True, frameShape=QFrame.Shape.NoFrame, objectName="inspectorScroll")
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget(objectName="inspectorScrollContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(_MARGIN, _MARGIN, _MARGIN, _MARGIN)
        layout.setSpacing(16)

        # 名前に <b> などが入っていても、そのままの字で出す
        self.props_heading_label = QLabel("設定", objectName="inspectorHeading", textFormat=Qt.TextFormat.PlainText)
        layout.addWidget(self.props_heading_label)

        self._section_stack = QStackedWidget()
        self._page_section = PageSection()
        self._sections: dict[SelectionKind, BaseSection] = {"page": self._page_section}
        self._register_section(self._page_section)

        # 既存 T3 テスト互換の参照名
        self.width_input: QLineEdit = self._page_section.width_field.line_edit
        self.height_input: QLineEdit = self._page_section.height_field.line_edit
        self.page_error_label: QLabel = self._page_section.page_error_label

        layout.addWidget(self._section_stack)
        layout.addStretch(1)
        scroll.setWidget(content)
        return scroll

    def set_page(self, page: Page | None) -> None:
        self.set_state(page, ())

    def set_state(
        self,
        page: Page | None,
        selected_ids: tuple[Id, ...] = (),
        *,
        projects: Mapping[Id, Project] | None = None,
        ungrouped: bool = False,
        sync: SyncState | None = None,
        sheet_count: int = 1,
    ) -> None:
        self._page, self._selected_ids = page, selected_ids
        if page is None:
            items: tuple[Item, ...] = ()
        else:
            by_id = {item.id: item for item in page.items}
            items = tuple(by_id[iid] for iid in selected_ids if iid in by_id)
        kind = classify_selection(items, ungrouped=ungrouped)
        self._active_kind = kind
        self._set_heading(_heading_for(page, items, kind))
        section = self._get_section(kind)
        if isinstance(section, PageSection):
            section.bind(page)
            section.show_sheet_count(sheet_count)
        elif isinstance(section, GroupOrMixedSection) and page is not None:
            section.bind(page, items)
        elif isinstance(section, ItemSection) and page is not None:
            section.bind(page, items, dict(projects) if projects is not None else {})
            if kind == "graph":
                section.sync_card.show_state(sync, page.id)
        self._section_stack.setCurrentWidget(section)
        if self._palette is not None:
            section.update_icons(self._palette)

    def _set_heading(self, text: str) -> None:
        """長い名前は縮める。そのまま出すと、欄が右へはみ出して数字が見えなくなる。"""
        label = self.props_heading_label
        label.ensurePolished()
        shown = label.fontMetrics().elidedText(text, Qt.TextElideMode.ElideMiddle, self.width() - 2 * _MARGIN)
        label.setText(shown)
        label.setToolTip(f"<span>{escape(text)}</span>" if shown != text else "")

    def focused_axis(self) -> str:
        return self._sections[self._active_kind].focused_axis()

    def update_preview(self, preview_page: Page, selected_ids: tuple[Id, ...]) -> None:
        section = self._sections.get(self._active_kind)
        if isinstance(section, ItemSection) and selected_ids:
            section.update_preview(preview_page, selected_ids)

    def commit_pending(self) -> bool:
        return self._sections[self._active_kind].commit_pending()

    def update_icons(self, palette: ThemePalette) -> None:
        self._palette = palette
        for section in self._sections.values():
            section.update_icons(palette)
        self.layers_panel.update_icons(palette)
