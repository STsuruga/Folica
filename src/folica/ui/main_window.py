"""Folica のメインウィンドウ（T1 土台）。"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .icons import load_icon
from .theme import ThemeName, ThemePalette, apply_theme, build_stylesheet, get_palette

_TOOL_GROUPS = (
    (("選択", "pointer", "選択 (V)"), ("ダイレクト", "pointer2", "ダイレクト (A)")),
    (
        ("グラフ", "chart-line", "グラフ (G)"), ("文字", "typography", "文字 (T)"), ("矢印", "arrow", "矢印 (L)"),
        ("四角", "rect", "四角 (R)"), ("丸", "circle", "丸 (O)"), ("曲線", "curve", "曲線 (P)"), ("画像", "photo", "画像 (I)"),
    ),
    (("部品集", "puzzle", "部品集"),),
)
_ALIGN_GROUPS = (
    (("al", "左をそろえる"), ("ac", "左右の中心をそろえる"), ("ar", "右をそろえる")),
    (("at", "上をそろえる"), ("am", "上下の中心をそろえる"), ("ab", "下をそろえる")),
    (("dh", "左右の間隔を同じにする"), ("dv", "上下の間隔を同じにする"), ("sw", "幅をそろえる"), ("sh", "高さをそろえる")),
)
_HEADER_ICONS = (
    ("arrow-back-up", "元に戻す (Ctrl+Z)", "元に戻す"),
    ("arrow-forward-up", "やり直す (Ctrl+Y)", "やり直す"),
    ("device-floppy", "保存 (Ctrl+S)", "保存"),
)
_MENU_ITEMS = (("新しい図", "新しい図"), ("開く...", "開く"), ("保存", "保存"), ("名前を付けて保存...", "名前を付けて保存"))
_PAGE_WIDTH_MM = 180.0
_PAGE_HEIGHT_MM = 100.0


def _frame(object_name: str, *, width: int | None = None, height: int | None = None) -> QFrame:
    """QSS の背景色と枠線を確実に描くための枠なしフレーム。"""
    frame = QFrame()
    frame.setObjectName(object_name)
    frame.setFrameShape(QFrame.Shape.NoFrame)
    if width is not None:
        frame.setFixedWidth(width)
    if height is not None:
        frame.setFixedHeight(height)
    return frame


def _label(text: str, *, parent: QWidget | None = None, name: str | None = None, role: str | None = None, wrap: bool = False) -> QLabel:
    lbl = QLabel(text, parent)
    if name:
        lbl.setObjectName(name)
    if role:
        lbl.setProperty("role", role)
    lbl.setWordWrap(wrap)
    return lbl


def _layout(
    cls: type[QHBoxLayout] | type[QVBoxLayout], parent: QWidget | None = None,
    margins: tuple[int, int, int, int] = (0, 0, 0, 0), spacing: int = 0,
):
    layout = cls(parent)
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    return layout


def _divider(vertical: bool, length: int) -> QFrame:
    line = _frame("")
    line.setProperty("orientation", "verticalDivider" if vertical else "horizontalDivider")
    line.setFixedSize(1 if vertical else length, length if vertical else 1)
    return line


class _PageStage(QFrame):
    """白いページプレースホルダーを縦横比を保って中央に置く領域。"""

    def __init__(self, page: QFrame, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("stageArea")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self._page = page
        _layout(QVBoxLayout, self, (24, 20, 24, 20)).addWidget(page, alignment=Qt.AlignmentFlag.AlignCenter)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        scale = min(max(180, self.width() - 64) / _PAGE_WIDTH_MM, max(100, self.height() - 48) / _PAGE_HEIGHT_MM)
        self._page.setFixedSize(round(_PAGE_WIDTH_MM * scale), round(_PAGE_HEIGHT_MM * scale))


class MainWindow(QMainWindow):
    """Folica の基本 5 領域を備えたメインウィンドウ。"""

    theme_changed = Signal(str)

    def __init__(self, theme: ThemeName = "light") -> None:
        super().__init__()
        self._theme_name: ThemeName = theme
        self._palette: ThemePalette = get_palette(theme)
        self._icon_entries: list[tuple[QAbstractButton, str, int, bool]] = []

        self.setWindowTitle("Folica")
        self.resize(1280, 720)
        self.setMinimumSize(1024, 600)

        root = QWidget()
        root_layout = _layout(QVBoxLayout, root)
        self._menu = self._build_menu()
        root_layout.addWidget(self._build_header())
        body = QWidget()
        body_layout = _layout(QHBoxLayout, body)
        for widget, stretch in ((self._build_tool_rail(), 0), (self._build_center_area(), 1), (self._build_inspector_panel(), 0)):
            body_layout.addWidget(widget, stretch=stretch)
        root_layout.addWidget(body, stretch=1)
        root_layout.addWidget(self._build_status_bar())
        self.setCentralWidget(root)

        self.toast_label = _label("", parent=self, name="toastLabel")
        self.toast_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.toast_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.toast_label.hide()
        self._toast_timer = QTimer(self, singleShot=True, interval=3500)
        self._toast_timer.timeout.connect(self.toast_label.hide)
        self.set_theme(theme)

    @property
    def theme_name(self) -> ThemeName:
        return self._theme_name

    @property
    def palette_colors(self) -> ThemePalette:
        return self._palette

    def _wire_button(
        self, btn: QAbstractButton, *, role: str, name: str | None = None,
        tooltip: str | None = None, icon: str | None = None, icon_size: int = 20,
        primary: bool = False, feature: str | None = None, on_click: Callable[[], None] | None = None,
    ) -> QAbstractButton:
        btn.setProperty("role", role)
        if name:
            btn.setObjectName(name)
        if tooltip:
            btn.setToolTip(tooltip)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        if on_click is not None:
            btn.clicked.connect(on_click)
        elif feature is not None:
            btn.clicked.connect(lambda _checked=False, label=feature: self.show_not_implemented(label))
        if icon is not None:
            self._icon_entries.append((btn, icon, icon_size, primary))
        return btn

    def _icon_btn(
        self, icon: str, tooltip: str, feature: str, *,
        size: tuple[int, int] = (32, 32), icon_size: int = 20,
        name: str | None = None, on_click: Callable[[], None] | None = None,
    ) -> QToolButton:
        btn = QToolButton()
        btn.setFixedSize(*size)
        self._wire_button(btn, role="icon", name=name, tooltip=tooltip, icon=icon, icon_size=icon_size,
                          feature=feature, on_click=on_click)
        return btn

    def _action_btn(self, text: str, name: str, *, icon: str | None = None, primary: bool = False) -> QPushButton:
        btn = QPushButton(text)
        btn.setFixedHeight(32)
        self._wire_button(btn, role="primary" if primary else "action", name=name, icon=icon,
                          icon_size=18, primary=primary, feature=text)
        return btn

    def _build_menu(self) -> QMenu:
        menu = QMenu(self)
        for label, feature in _MENU_ITEMS:
            action = menu.addAction(label)
            action.triggered.connect(lambda _checked=False, name=feature: self.show_not_implemented(name))
        menu.addSeparator()
        self._dark_theme_action = menu.addAction("暗い配色にする")
        self._dark_theme_action.setCheckable(True)
        self._dark_theme_action.triggered.connect(lambda _checked=False: self.toggle_theme())
        menu.addSeparator()
        menu.addAction("閉じる").triggered.connect(self.close)
        return menu

    def _build_header(self) -> QFrame:
        header = _frame("headerBar", height=48)
        layout = _layout(QHBoxLayout, header, (12, 0, 12, 0), 6)
        self._menu_button = self._icon_btn("menu-2", "メニュー", "メニュー", name="menuButton", on_click=self._open_menu)
        layout.addWidget(self._menu_button)
        logo = _label("F", name="logoBadge")
        logo.setFixedSize(26, 26)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(logo)
        layout.addWidget(_label("Folica", name="appTitle"))
        file_tab = _frame("fileTab", height=38)
        _layout(QHBoxLayout, file_tab, (14, 0, 14, 0)).addWidget(_label("図1", name="fileTabLabel"))
        layout.addSpacing(4)
        layout.addWidget(file_tab, alignment=Qt.AlignmentFlag.AlignBottom)
        layout.addWidget(self._icon_btn("plus", "新しい図", "新しい図"))
        layout.addStretch(1)
        for icon, tip, feat in _HEADER_ICONS:
            layout.addWidget(self._icon_btn(icon, tip, feat))
        layout.addWidget(_divider(vertical=True, length=20))
        layout.addWidget(self._action_btn("スライドのグラフを入れ替える", "swapButton", icon="refresh"))
        copy_pair = _layout(QHBoxLayout, spacing=2)
        copy_pair.addWidget(self._action_btn("PowerPoint 用にコピー", "copyPptButton", icon="copy"))
        copy_pair.addWidget(self._icon_btn("chevron-down", "コピーのしかたを選ぶ", "コピーのしかたを選ぶ",
                                           size=(24, 32), icon_size=16, name="copyMenuButton"))
        layout.addLayout(copy_pair)
        layout.addWidget(self._action_btn("書き出す", "exportButton", icon="file-export", primary=True))
        return header

    def _build_tool_rail(self) -> QFrame:
        rail = _frame("toolRail", width=72)
        scroll = QScrollArea(widgetResizable=True, frameShape=QFrame.Shape.NoFrame)
        scroll.setObjectName("toolRailScroll")
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        content.setObjectName("toolRailContent")
        # 左右余白 2px・ボタン幅 60px にし、スクロールバー表示時でも「ダイレクト」が切れない余裕を残す
        layout = _layout(QVBoxLayout, content, (2, 4, 2, 4), 2)
        for group_idx, group in enumerate(_TOOL_GROUPS):
            if group_idx > 0:
                layout.addWidget(_divider(vertical=False, length=40), alignment=Qt.AlignmentFlag.AlignHCenter)
            for label, icon, tooltip in group:
                btn = QToolButton(text=label, toolButtonStyle=Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
                btn.setFixedWidth(60)
                btn.setMinimumHeight(44)
                self._wire_button(btn, role="tool", tooltip=tooltip, icon=icon, icon_size=20, feature=label)
                layout.addWidget(btn, alignment=Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(1)
        scroll.setWidget(content)
        _layout(QVBoxLayout, rail).addWidget(scroll)
        return rail

    def _build_center_area(self) -> QFrame:
        center = _frame("centerArea")
        card = _frame("canvasCard")
        card_layout = _layout(QVBoxLayout, card)

        page_row = _frame("pageTabRow")
        page_layout = _layout(QHBoxLayout, page_row, (10, 6, 10, 6), 6)
        page_badge = _frame("pageTabBadge")
        badge_layout = _layout(QHBoxLayout, page_badge, (12, 4, 12, 4), 6)
        badge_layout.addWidget(_label("論文用", name="pageTabTitle"))
        badge_layout.addWidget(_label("180 × 100 mm", name="pageSizeHint"))
        page_layout.addWidget(page_badge)
        page_layout.addWidget(self._icon_btn("plus", "ページを足す", "ページを足す", size=(28, 28), icon_size=18))
        page_layout.addStretch(1)
        page_layout.addWidget(self._action_btn("(a)(b) を付ける", "numberButton"))
        card_layout.addWidget(page_row)

        align_row = _frame("alignBarRow")
        align_layout = _layout(QHBoxLayout, align_row, (10, 5, 10, 5), 2)
        for group in _ALIGN_GROUPS:
            for icon, tooltip in group:
                align_layout.addWidget(self._icon_btn(icon, tooltip, tooltip, size=(28, 28), icon_size=18))
            align_layout.addWidget(_divider(vertical=True, length=18))
        align_layout.addWidget(_label("そろえるものを選んでください", name="alignHint"))
        align_layout.addStretch(1)
        card_layout.addWidget(align_row)

        self.page_placeholder = _frame("pagePlaceholder")
        self.page_placeholder.setFixedSize(540, 300)
        card_layout.addWidget(_PageStage(self.page_placeholder), stretch=1)
        _layout(QVBoxLayout, center, (10, 10, 10, 10)).addWidget(card)
        return center

    def _build_inspector_panel(self) -> QFrame:
        panel = _frame("inspectorPanel", width=300)
        layout = _layout(QVBoxLayout, panel)
        tab_bar = _frame("inspectorTabs")
        tab_layout = _layout(QHBoxLayout, tab_bar, (14, 0, 14, 0), 16)
        tab_group = QButtonGroup(self)
        tab_group.setExclusive(True)
        self._inspector_stack = QStackedWidget()
        tabs = (("設定", "inspectorTabProps", "何も選んでいません"), ("重ね順", "inspectorTabLayers", "ページに置いたものがここに並びます"))
        for index, (label, obj_name, message) in enumerate(tabs):
            btn = QPushButton(label, checkable=True, checked=index == 0)
            self._wire_button(btn, role="inspectorTab", name=obj_name)
            tab_group.addButton(btn, index)
            tab_layout.addWidget(btn)
            page = QWidget()
            page_layout = _layout(QVBoxLayout, page, (14, 14, 14, 14), 10)
            page_layout.addWidget(_label(label, name="inspectorHeading"))
            card = _frame("inspectorNoteCard")
            _layout(QVBoxLayout, card, (12, 10, 12, 10)).addWidget(_label(message, name="inspectorHint", wrap=True))
            page_layout.addWidget(card)
            page_layout.addStretch(1)
            self._inspector_stack.addWidget(page)
        tab_layout.addStretch(1)
        tab_group.idClicked.connect(self._inspector_stack.setCurrentIndex)
        layout.addWidget(tab_bar)
        layout.addWidget(self._inspector_stack, stretch=1)
        return panel

    def _build_status_bar(self) -> QFrame:
        bar = _frame("statusBarRow", height=26)
        layout = _layout(QHBoxLayout, bar, (12, 0, 12, 0), 16)
        self.status_message_label = _label("準備完了", role="status")
        self.selection_count_label = _label("0 個を選択", role="status")
        self.zoom_label = _label("100%", role="status")
        for lbl, stretch in ((self.status_message_label, 1), (self.selection_count_label, 0), (self.zoom_label, 0)):
            layout.addWidget(lbl, stretch=stretch)
        self.theme_toggle_button = QPushButton("暗い配色")
        self.theme_toggle_button.setFixedHeight(20)
        self._wire_button(self.theme_toggle_button, role="themeToggle", name="themeToggleButton", on_click=self.toggle_theme)
        layout.addWidget(self.theme_toggle_button)
        return bar

    def _open_menu(self) -> None:
        self._menu.exec(self._menu_button.mapToGlobal(QPoint(0, self._menu_button.height() + 2)))

    def _refresh_icons(self) -> None:
        for button, icon_name, size, is_primary in self._icon_entries:
            color = self._palette.on_accent if is_primary else self._palette.sub
            button.setIcon(load_icon(icon_name, size=size, color=color))
            button.setIconSize(QSize(size, size))

    def _position_toast(self) -> None:
        if not self.toast_label.text():
            return
        self.toast_label.setMaximumWidth(max(160, self.width() - 48))
        self.toast_label.adjustSize()
        self.toast_label.move((self.width() - self.toast_label.width()) // 2, max(8, self.height() - self.toast_label.height() - 44))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self.toast_label.isVisible():
            self._position_toast()

    def set_theme(self, name: ThemeName) -> None:
        """配色を切り替え、アイコン・メニュー・下バーの表示を同期する。"""
        palette = get_palette(name)
        self._theme_name = name
        self._palette = palette
        app = QApplication.instance()
        if isinstance(app, QApplication):
            apply_theme(app, name)
        else:
            self.setStyleSheet(build_stylesheet(palette))
        self._refresh_icons()
        self._dark_theme_action.setChecked(name == "dark")
        self.theme_toggle_button.setText("明るい配色" if name == "dark" else "暗い配色")
        self.theme_changed.emit(name)

    def toggle_theme(self) -> None:
        """明るい配色と暗い配色を切り替える。"""
        self.set_theme("light" if self._theme_name == "dark" else "dark")

    def show_not_implemented(self, feature_name: str | None = None) -> None:
        """未実装の操作を押したときに案内を出し、動いたふりをしない。"""
        message = f"「{feature_name}」はまだ作っていません" if feature_name else "まだ作っていません"
        self.status_message_label.setText(message)
        self.toast_label.setText(message)
        self._position_toast()
        self.toast_label.show()
        self.toast_label.raise_()
        self._toast_timer.start()
