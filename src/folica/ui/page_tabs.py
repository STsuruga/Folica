"""タブの帯と「タブを足す」ダイアログ。"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QKeyEvent, QMouseEvent, QPainter, QPen, QPixmap, QWheelEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from folica.model.document import Page, PageKind
from folica.model.templates import TEMPLATES, Template

from .icons import load_icon
from .inspector.fields import repolish
from .name_edit import NameEdit
from .theme import ThemePalette

PAGE_PRESETS: tuple[tuple[str, str, str, float, float, PageKind], ...] = (
    ("paper_1col", "論文 1段幅", "幅 89 mm。高さは後から変えられます", 89.0, 60.0, "paper"),
    ("paper_2col", "論文 2段幅", "幅 180 mm", 180.0, 100.0, "paper"),
    ("slide_16_9", "スライド 16:9", "文字は 18 pt から始めます", 338.7, 190.5, "slide"),
    ("slide_4_3", "スライド 4:3", "", 254.0, 190.5, "slide"),
)


class AddPageDialog(QDialog):
    """4 種類のプリセットから新しいタブの大きさを選ぶダイアログ。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("タブを足す")
        self.setMinimumWidth(360)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(8)

        heading = QLabel("タブの大きさ")
        heading.setObjectName("inspectorHeading")
        layout.addWidget(heading)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        for index, (_preset_id, title, note, _w, _h, _kind) in enumerate(PAGE_PRESETS):
            card = QFrame()
            card.setObjectName("presetOptionCard")
            card.setFrameShape(QFrame.Shape.NoFrame)
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(10, 8, 10, 8)
            card_layout.setSpacing(2)

            radio = QRadioButton(title)
            radio.setChecked(index == 0)
            self._group.addButton(radio, index)
            card_layout.addWidget(radio)

            if note:
                desc = QLabel(note)
                desc.setProperty("role", "fieldLabel")
                desc.setIndent(22)
                card_layout.addWidget(desc)
            layout.addWidget(card)

        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 8, 0, 0)
        btn_row.setSpacing(8)
        btn_row.addStretch(1)

        cancel_btn = QPushButton("やめる")
        cancel_btn.setProperty("role", "action")
        cancel_btn.setFixedHeight(32)
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self.reject)

        add_btn = QPushButton("足す")
        add_btn.setProperty("role", "primary")
        add_btn.setFixedHeight(32)
        add_btn.setDefault(True)
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_btn.clicked.connect(self.accept)

        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(add_btn)
        layout.addLayout(btn_row)

    def selected_preset(self) -> tuple[str, float, float, PageKind]:
        """選択されているプリセットの (名前, 幅 mm, 高さ mm, 種別) を返す。"""
        idx = self._group.checkedId()
        if idx < 0 or idx >= len(PAGE_PRESETS):
            idx = 0
        _preset_id, title, _note, width, height, kind = PAGE_PRESETS[idx]
        return title, width, height, kind


class _TabButton(QPushButton):
    rename_asked = Signal(object)

    def __init__(self, page: Page) -> None:
        super().__init__()
        self.show_page(page)
        self.setObjectName(f"pageTab_{page.id}")
        self.setProperty("role", "pageTab")
        self.setFixedHeight(32)
        self.setToolTip("ダブルクリックか F2 で名前を変える。右クリックで消す")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def show_page(self, page: Page) -> None:
        self.page = page
        self.setText(f"{page.name}  {page.width:g} × {page.height:g} mm")

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_F2:
            event.accept()
            self.rename_asked.emit(self)
            return
        super().keyPressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.rename_asked.emit(self)
        event.accept()


class _TabScroll(QScrollArea):
    """タブが多いときは、窓を広げずに横へ送る。少なければ、タブの幅だけを使う。"""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("tabScroll")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(32)

    def sizeHint(self) -> QSize:
        return QSize(self.widget().sizeHint().width(), 32)

    def minimumSizeHint(self) -> QSize:
        return QSize(64, 32)

    def wheelEvent(self, event: QWheelEvent) -> None:
        turn = event.angleDelta()
        bar = self.horizontalScrollBar()
        bar.setValue(bar.value() - (turn.y() or turn.x()))
        event.accept()


class PageTabBar(QFrame):
    """タブ(名前と大きさ)、「+」ボタン、「並べ方」「(a)(b) を付ける」ボタンを並べる帯。"""

    tab_selected = Signal(str)  # 1枚目のシートの番号。下の2つも同じ
    renamed = Signal(str, str)
    delete_requested = Signal(str)
    add_page_requested = Signal()
    number_clicked = Signal()
    template_chosen = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("pageTabRow")
        self.setFrameShape(QFrame.Shape.NoFrame)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(4)

        self.scroll, inside = _TabScroll(), QWidget(objectName="tabScrollContent")
        self._tabs_layout = QHBoxLayout(inside)
        self._tabs_layout.setContentsMargins(0, 0, 0, 0)
        self._tabs_layout.setSpacing(4)
        self.scroll.setWidget(inside)
        layout.addWidget(self.scroll)
        self._buttons: list[_TabButton] = []
        self._shown_id = ""

        self.add_page_button = QToolButton()
        self.add_page_button.setObjectName("addPageButton")
        self.add_page_button.setProperty("role", "icon")
        self.add_page_button.setFixedSize(32, 32)
        self.add_page_button.setToolTip("タブを足す")
        self.add_page_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_page_button.clicked.connect(lambda _checked=False: self.add_page_requested.emit())
        layout.addWidget(self.add_page_button)

        layout.addStretch(1)
        self._name_edit: NameEdit | None = None

        self.template_button = QPushButton("並べ方")
        self.template_button.setObjectName("templateButton")
        self.template_button.setProperty("role", "action")
        self.template_button.setFixedHeight(32)
        self.template_button.setToolTip("グラフと画像を、決まった並びに置き直す")
        self.template_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.template_menu = QMenu(self)
        self.template_actions = {
            t.id: self.template_menu.addAction(t.name, lambda tid=t.id: self.template_chosen.emit(tid)) for t in TEMPLATES}
        self.template_button.clicked.connect(self._open_templates)
        layout.addWidget(self.template_button)

        layout.addSpacing(4)
        self.number_button = QPushButton("(a)(b) を付ける")
        self.number_button.setObjectName("numberButton")
        self.number_button.setProperty("role", "action")
        self.number_button.setFixedHeight(32)
        self.number_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.number_button.clicked.connect(lambda _checked=False: self.number_clicked.emit())
        layout.addWidget(self.number_button)

    def _open_templates(self) -> None:
        self.template_menu.exec(self.template_button.mapToGlobal(QPoint(0, self.template_button.height() + 2)))

    def set_tabs(self, tabs: tuple[tuple[Page, ...], ...], current_page_id: str) -> None:
        """今あるタブに合わせる。打ちかけの名前は残す(Graphica の保存は、打っている間にも届く)。"""
        # 並びが同じなら、同じボタンを使う。作り直すと、ダブルクリックの2回目が別のボタンに届く
        if [b.page.id for b in self._buttons] != [sheets[0].id for sheets in tabs]:
            self._rebuild(tabs)
        for btn, sheets in zip(self._buttons, tabs, strict=True):
            btn.show_page(sheets[0])
            active = any(p.id == current_page_id for p in sheets)
            if btn.property("active") != active:
                btn.setProperty("active", active)
                repolish(btn)
        self.scroll.updateGeometry()
        shown = next((b for b in self._buttons if b.property("active")), None)
        if shown is not None and shown.page.id != self._shown_id:
            self._shown_id = shown.page.id
            QTimer.singleShot(0, self, self._show_active)

    def _rebuild(self, tabs: tuple[tuple[Page, ...], ...]) -> None:
        if (edit := self._name_edit) is not None:
            self._name_edit = None
            edit.finish_cancel()
        for old in self._buttons:
            old.hide()
            old.setParent(None)
            old.deleteLater()
        self._buttons, self._shown_id = [], ""
        for sheets in tabs:
            btn = _TabButton(sheets[0])
            btn.clicked.connect(lambda _checked=False, b=btn: self.tab_selected.emit(b.page.id))
            btn.rename_asked.connect(lambda b: self.start_rename(b.page.id))
            btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            btn.customContextMenuRequested.connect(lambda at, b=btn: self._open_tab_menu(b, at))
            self._tabs_layout.addWidget(btn)
            btn.show()  # 出ていない部品は、幅の計算に入らない
            self._buttons.append(btn)

    def _show_active(self) -> None:
        if (btn := self._button(self._shown_id)) is not None:
            self.scroll.ensureWidgetVisible(btn, 8, 0)

    def _button(self, page_id: str) -> _TabButton | None:
        return next((b for b in self._buttons if b.page.id == page_id), None)

    def _open_tab_menu(self, btn: _TabButton, at: QPoint) -> None:
        # 開いている間にタブが作り直されることがあるので、番号で渡す
        page_id = btn.page.id
        menu = QMenu(self)
        menu.addAction("名前を変える", lambda: self.start_rename(page_id))
        remove = menu.addAction("タブを消す", lambda: self.delete_requested.emit(page_id))
        remove.setEnabled(len(self._buttons) > 1)
        menu.exec(btn.mapToGlobal(at))
        menu.deleteLater()

    def start_rename(self, page_id: str) -> None:
        """タブの上に、名前を打つ欄を重ねる。"""
        self.finish_editing()
        if (btn := self._button(page_id)) is None:
            return
        self.scroll.ensureWidgetVisible(btn, 8, 0)
        edit = NameEdit(btn.page.name, self.scroll.widget())
        edit.setObjectName("tabNameEdit")
        edit.setFixedHeight(32)
        edit.setGeometry(btn.geometry())
        before = btn.page.name
        edit.committed.connect(lambda text: self._close_edit(edit, page_id, before, text))
        edit.cancelled.connect(lambda: self._close_edit(edit, page_id, before, before))
        self._name_edit = edit
        edit.show()
        edit.setFocus()
        edit.selectAll()

    def _close_edit(self, edit: NameEdit, page_id: str, before: str, text: str) -> None:
        self._name_edit = None
        edit.hide()
        edit.deleteLater()
        if text.strip() and text.strip() != before:
            self.renamed.emit(page_id, text.strip())

    def finish_editing(self) -> None:
        """打ちかけの名前を決める。空なら、元の名前のまま。"""
        if self._name_edit is not None:
            self._name_edit.finish_commit()

    def update_icons(self, palette: ThemePalette) -> None:
        """現在の配色に合わせて「+」アイコンを再生成する。"""
        self.add_page_button.setIcon(load_icon("plus", size=18, color=palette.sub))
        self.add_page_button.setIconSize(QSize(18, 18))
        for template in TEMPLATES:
            self.template_actions[template.id].setIcon(template_icon(template, palette.sub))


def template_icon(template: Template, color: str) -> QIcon:
    """並び方の小さな絵。"""
    scale, wide, high = 3, 24, 18  # 200% の画面でもぼけないように、大きく描く
    pixmap = QPixmap(wide * scale, high * scale)
    pixmap.setDevicePixelRatio(scale)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor(color), 1.2))
    for x, y, w, h in template.cells:
        painter.drawRect(QRectF(x * wide + 1, y * high + 1, w * wide - 2, h * high - 2))
    painter.end()
    return QIcon(pixmap)
