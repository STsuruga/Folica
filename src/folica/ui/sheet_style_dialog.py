"""シートスタイルを選ぶ窓。タブを足すときと、今のタブのスタイルを編集するときに使う。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import astuple, replace

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from folica.model.document import NO_MARGINS, Margins, Page
from folica.model.sheet_style import (
    BUILT_IN,
    GROUPS,
    MARGIN_PRESETS,
    MAX_NAME,
    SheetStyle,
    find_style,
    style_label,
    style_problem,
)

from .canvas.marks import MARGIN_COLOR, mark_pen
from .inspector.fields import format_number, repolish
from .powerpoint_dialog import PlainDialog, small_label
from .settings import keep_own_styles, own_styles

OWN_TITLE = "マイスタイル"
CUSTOM = "ユーザー設定"
_STYLE_ROLE = int(Qt.ItemDataRole.UserRole)


class _Preview(QWidget):
    """紙と余白の見本。"""

    def __init__(self) -> None:
        super().__init__(objectName="sheetStylePreview")
        self.setFixedSize(220, 260)
        self.style_shown: SheetStyle | None = None

    def show_style(self, style: SheetStyle | None) -> None:
        self.style_shown = style
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        style = self.style_shown
        if style is None:
            return
        painter = QPainter(self)
        scale = min((self.width() - 16) / style.width, (self.height() - 16) / style.height)
        wide, high = style.width * scale, style.height * scale
        paper = QRectF(round((self.width() - wide) / 2), round((self.height() - high) / 2), round(wide), round(high))
        painter.fillRect(paper, QColor("#FFFFFF"))
        painter.setPen(mark_pen("#9AA3AB"))
        painter.drawRect(paper)
        if style.margins != NO_MARGINS:
            m = style.margins
            painter.setPen(mark_pen(MARGIN_COLOR, dash=True))
            painter.drawRect(paper.adjusted(m.left * scale, m.top * scale, -m.right * scale, -m.bottom * scale))
        painter.end()


class SheetStyleDialog(PlainDialog):
    """page を渡すと、そのシートのスタイルの編集。渡さなければ、新しいタブのスタイル。"""

    def __init__(self, parent: QWidget | None = None, page: Page | None = None, sheet_count: int = 1) -> None:
        super().__init__("シートスタイルの編集" if page is not None else "タブを追加", parent, 620)
        self.ask_name: Callable[[], str | None] = self._ask_name
        self.confirm: Callable[[str, str], bool] = self._confirm
        self._own = own_styles()
        self._kind = "paper"
        self._filling = False

        columns = QHBoxLayout()
        columns.setSpacing(16)
        self.list = QListWidget(objectName="sheetStyleList")
        self.list.setFixedWidth(168)
        self.list.setMinimumHeight(400)
        columns.addWidget(self.list)
        right = QVBoxLayout()
        right.setSpacing(8)
        columns.addLayout(right, stretch=1)
        self.body.addLayout(columns)

        top = QHBoxLayout()
        self.name_label = QLabel(objectName="inspectorHeading", textFormat=Qt.TextFormat.PlainText)
        top.addWidget(self.name_label, stretch=1)
        self._ways = QButtonGroup(self)
        self.tall_button = self._button("縦", "action", lambda: self._turn(wide=False))
        self.wide_button = self._button("横", "action", lambda: self._turn(wide=True))
        for button in (self.tall_button, self.wide_button):
            button.setCheckable(True)
            button.setFixedWidth(48)
            self._ways.addButton(button)
            top.addWidget(button)
        right.addLayout(top)

        middle = QHBoxLayout()
        middle.setSpacing(16)
        back = QFrame(objectName="presetOptionCard", frameShape=QFrame.Shape.NoFrame)
        back_layout = QVBoxLayout(back)
        self.preview = _Preview()
        back_layout.addWidget(self.preview, alignment=Qt.AlignmentFlag.AlignCenter)
        middle.addWidget(back, stretch=1)
        fields = QVBoxLayout()
        fields.setSpacing(6)
        middle.addLayout(fields)
        right.addLayout(middle, stretch=1)

        fields.addWidget(QLabel("大きさ", objectName="inspectorGroupTitle"))
        self.width_edit = self._number(fields, "幅", "styleWidthInput")
        self.height_edit = self._number(fields, "高さ", "styleHeightInput")
        fields.addSpacing(8)
        fields.addWidget(QLabel("余白", objectName="inspectorGroupTitle"))
        self.margin_box = QComboBox(objectName="marginPresetCombo")
        self.margin_box.addItems([name for name, _m in MARGIN_PRESETS] + [CUSTOM])
        self.margin_box.activated.connect(self._use_margins)
        fields.addWidget(self.margin_box)
        self.margin_edits = tuple(
            self._number(fields, label, name) for label, name in (
                ("上", "marginTopInput"), ("下", "marginBottomInput"), ("左", "marginLeftInput"), ("右", "marginRightInput")))
        fields.addStretch(1)

        self.problem_label = QLabel(objectName="styleProblemLabel")
        self.problem_label.setProperty("role", "errorNote")
        self.problem_label.setMinimumHeight(18)
        right.addWidget(self.problem_label)
        if sheet_count > 1:
            right.addWidget(small_label(f"シート {sheet_count} 枚すべてに反映"))

        self.add_buttons("適用" if page is not None else "追加")
        self.cancel_button.setText("キャンセル")
        row = self.body.itemAt(self.body.count() - 1).layout()
        self.keep_button = self._button("マイスタイルに保存", "action", self._keep)
        self.remove_button = self._button("削除", "action", self._remove)
        row.insertWidget(0, self.keep_button)
        row.insertWidget(1, self.remove_button)

        self.list.currentItemChanged.connect(self._on_picked)
        if page is None:
            self._fill_list(BUILT_IN[0])
            self._show(BUILT_IN[0])
        else:
            found = find_style(page, self._own)
            self._fill_list(found)
            self._show(SheetStyle(found.name if found else CUSTOM, page.width, page.height, page.kind, page.margins))

    def _number(self, layout: QVBoxLayout, label: str, name: str) -> QLineEdit:
        row = QHBoxLayout()
        row.setSpacing(8)
        title, unit = QLabel(label), QLabel("mm")
        title.setProperty("role", "fieldLabel")
        title.setFixedWidth(32)
        unit.setProperty("role", "unitLabel")
        edit = QLineEdit(objectName=name)
        edit.setFixedWidth(88)
        edit.setAlignment(Qt.AlignmentFlag.AlignRight)
        edit.textChanged.connect(lambda _t: self._refresh())
        for widget in (title, edit, unit):
            row.addWidget(widget)
        layout.addLayout(row)
        return edit

    def _fill_list(self, chosen: SheetStyle | None) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        for title, styles in (*GROUPS, (OWN_TITLE, self._own)):
            if not styles:
                continue
            head = QListWidgetItem(title)
            head.setFlags(Qt.ItemFlag.NoItemFlags)
            head.setSizeHint(QSize(0, 26))
            self.list.addItem(head)
            for style in styles:
                item = QListWidgetItem(style.name.removeprefix(f"{title} "))
                item.setData(_STYLE_ROLE, style)
                item.setSizeHint(QSize(0, 26))
                self.list.addItem(item)
                if style is chosen:
                    self.list.setCurrentItem(item)
        if chosen is None:
            self.list.setCurrentItem(None)
        self.list.blockSignals(False)
        self._refresh_remove()

    def _on_picked(self, item: QListWidgetItem | None, _before: QListWidgetItem | None) -> None:
        if item is not None and (style := item.data(_STYLE_ROLE)) is not None:
            self._show(style)
        self._refresh_remove()

    def _picked_own(self) -> SheetStyle | None:
        item = self.list.currentItem()
        style = item.data(_STYLE_ROLE) if item is not None else None
        return next((s for s in self._own if s == style), None)

    def _refresh_remove(self) -> None:
        self.remove_button.setVisible(self._picked_own() is not None)

    def _show(self, style: SheetStyle) -> None:
        self._filling = True
        self._kind = style.kind
        self.width_edit.setText(format_number(style.width))
        self.height_edit.setText(format_number(style.height))
        self._show_margins(style.margins)
        self._filling = False
        self._refresh()

    def _show_margins(self, margins: Margins) -> None:
        for edit, value in zip(self.margin_edits, astuple(margins), strict=True):
            edit.setText(format_number(value))

    def _use_margins(self, index: int) -> None:
        if index < len(MARGIN_PRESETS):
            self._filling = True
            self._show_margins(MARGIN_PRESETS[index][1])
            self._filling = False
            self._refresh()

    def _turn(self, *, wide: bool) -> None:
        style = self._typed()
        if style is not None and style.width != style.height and wide != (style.width > style.height):
            self._show(replace(style, width=style.height, height=style.width))
        self._refresh()

    def _typed(self) -> SheetStyle | None:
        """打ってある数。数でないものがあれば None。"""
        try:
            width, height, *margins = (float(e.text()) for e in (self.width_edit, self.height_edit, *self.margin_edits))
        except ValueError:
            return None
        return SheetStyle(CUSTOM, width, height, self._kind, Margins(*margins))  # type: ignore[arg-type]

    def _refresh(self) -> None:
        if self._filling:
            return
        style = self._typed()
        problem = "数を入力してください" if style is None else style_problem(style)
        self.problem_label.setText(problem or "")
        self.ok_button.setEnabled(problem is None)
        self.keep_button.setEnabled(problem is None)
        for edit in (self.width_edit, self.height_edit, *self.margin_edits):
            bad = self._is_bad(edit)
            if bool(edit.property("error")) != bad:
                edit.setProperty("error", bad)
                repolish(edit)
        if style is None or problem is not None:
            return
        self.preview.show_style(style)
        self.name_label.setText(style_label(self._as_page(style), self._own))
        (self.wide_button if style.width > style.height else self.tall_button).setChecked(True)
        margins = [m for _name, m in MARGIN_PRESETS]
        self.margin_box.setCurrentIndex(margins.index(style.margins) if style.margins in margins else len(margins))

    @staticmethod
    def _is_bad(edit: QLineEdit) -> bool:
        try:
            return not float(edit.text()) >= 0
        except ValueError:
            return True

    @staticmethod
    def _as_page(style: SheetStyle) -> Page:
        return Page("style", style.name, style.width, style.height, style.kind, margins=style.margins)

    def chosen(self) -> SheetStyle:
        """決めたスタイル。名前は、大きさの合うスタイルのもの。"""
        style = self._typed()
        assert style is not None
        found = find_style(self._as_page(style), self._own)
        return style if found is None else replace(style, name=found.name)

    def accept(self) -> None:
        style = self._typed()
        if style is not None and style_problem(style) is None:
            super().accept()

    def _keep(self) -> None:
        style, name = self._typed(), self.ask_name()
        if style is None or name is None or not (name := name.strip()[:MAX_NAME]):
            return
        if any(s.name == name for s in BUILT_IN):
            self.problem_label.setText(f"「{name}」は、最初からあるスタイルの名前です")
            return
        if any(s.name == name for s in self._own) and not self.confirm(f"「{name}」はすでにあります。置き換えますか?", "置き換える"):
            return
        made = replace(style, name=name)
        self._own = (*(s for s in self._own if s.name != name), made)
        keep_own_styles(self._own)
        self._fill_list(made)
        self._refresh()

    def _remove(self) -> None:
        style = self._picked_own()
        if style is None or not self.confirm(f"「{style.name}」を削除しますか? 使っているシートは変わりません。", "削除"):
            return
        self._own = tuple(s for s in self._own if s is not style)
        keep_own_styles(self._own)
        self._fill_list(None)
        self._refresh()

    def _ask_name(self) -> str | None:
        dialog = QInputDialog(self)
        dialog.setWindowTitle(OWN_TITLE)
        dialog.setLabelText("名前")
        dialog.setOkButtonText("保存")
        dialog.setCancelButtonText("キャンセル")
        return dialog.textValue() if dialog.exec() else None

    def _confirm(self, text: str, yes: str) -> bool:
        box = QMessageBox(QMessageBox.Icon.Warning, "Folica", text, parent=self)
        go = box.addButton(yes, QMessageBox.ButtonRole.DestructiveRole)
        cancel = box.addButton("キャンセル", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        return box.clickedButton() is go
