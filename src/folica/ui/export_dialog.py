"""書き出す形とシートを選ぶ画面・進み具合の画面・気をつけることの確認画面。"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from folica.model.document import Document, Id, Page
from folica.model.sheets import sheets_with

from .file_ops import ask_overwrite
from .sheet_list import THUMB_WIDTH, thumbnail_height

DPIS = (300, 600, 1200)
# 形ごとの、保存先を選ぶ画面での種類。初めの拡張子が、書かなかったときに付くもの
FILE_KINDS: dict[str, tuple[tuple[str, tuple[str, ...]], ...]] = {
    "pdf": (("PDF ファイル", (".pdf",)),),
    "raster": (("PNG ファイル", (".png",)), ("TIFF ファイル", (".tif", ".tiff"))),
    "svg": (("SVG ファイル", (".svg",)),),
    "pptx": (("PowerPoint のファイル", (".pptx",)),),
}
VECTOR_DATA_NOTE = (
    "PDF・SVG・PowerPoint のファイルには、線の元になった点の座標が残ります。"
    "データを渡したくないときは TIFF か PNG を選んでください。"
)
_PICKER_COLUMNS = 3
_PICKER_MAX_HEIGHT = 220


@dataclass(frozen=True)
class ExportChoice:
    """format は FILE_KINDS の名前。dpi は raster、text_as_shapes は svg だけで使う。sheets が空なら今のシート。"""

    format: str
    dpi: int = 600
    text_as_shapes: bool = False
    sheets: tuple[Id, ...] = ()


def format_progress_text(done: int, total: int) -> str:
    """グラフを待つ間の案内文を返す。"""
    return f"グラフを描いています({done}/{total})"


def format_overwrite_message(paths: Sequence[Path]) -> str:
    """すでにあるファイル名を並べる。4つ目からは「ほか N 個」にまとめる。"""
    names = "、".join(f"「{p.name}」" for p in paths[:3])
    more = f"、ほか {len(paths) - 3} 個" if len(paths) > 3 else ""
    return f"{names}{more}はすでにあります。置き換えますか？"


def _thumb_pixmap(width: int, height: int, dpr: float, image: QImage | None) -> QPixmap:
    scale = max(1.0, dpr)
    tw, th = max(1, round(width * scale)), max(1, round(height * scale))
    pixmap = QPixmap(tw, th)
    pixmap.fill(QColor("#FFFFFF"))
    if image is not None and not image.isNull():
        scaled = image.scaled(
            tw, th, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation,
        )
        painter = QPainter(pixmap)
        painter.drawImage((tw - scaled.width()) // 2, (th - scaled.height()) // 2, scaled)
        painter.end()
    pixmap.setDevicePixelRatio(scale)
    return pixmap


def _draw_sheet_thumbnail(page: Page, doc: Document | None, window: object | None, dpr: float) -> QImage:
    from folica.model.document import Graph
    from folica.ui.sheet_controller import draw_thumbnail

    width = max(1, round(THUMB_WIDTH * max(1.0, dpr)))
    visuals = {}
    graph_ctrl = getattr(window, "graph_controller", None)
    if doc is not None and graph_ctrl is not None:
        visuals = {
            item.id: graph_ctrl.still_visual(doc, item)
            for item in page.items
            if isinstance(item, Graph) and not item.hidden
        }
    return draw_thumbnail(page, visuals, width)


class _SheetThumbLabel(QLabel):
    def __init__(self, checkbox: QCheckBox, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._checkbox = checkbox
        self.setProperty("role", "sheetThumb")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._checkbox.toggle()
            event.accept()
            return
        super().mousePressEvent(event)


class ExportDialog(QDialog):
    """書き出すシートと形を選ぶ画面。"""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        sheets: Sequence[Page] | None = None,
        current_id: Id | None = None,
        thumbnails: Mapping[Id, QImage] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("書き出す")
        self.setMinimumWidth(460)

        self._source_window = parent
        self._source_doc: Document | None = getattr(parent, "document", None)
        if sheets is None:
            cur_page: Page | None = getattr(parent, "current_page", None)
            if self._source_doc is not None and cur_page is not None:
                resolved_sheets = sheets_with(self._source_doc, cur_page.id)
                resolved_current = cur_page.id if current_id is None else current_id
            else:
                resolved_sheets = ()
                resolved_current = current_id or ""
        else:
            resolved_sheets = tuple(sheets)
            resolved_current = current_id if current_id is not None else (resolved_sheets[0].id if resolved_sheets else "")
        if resolved_sheets and all(p.id != resolved_current for p in resolved_sheets):
            resolved_current = resolved_sheets[0].id

        self._sheets: tuple[Page, ...] = resolved_sheets
        self._current_id: Id = resolved_current
        self._given_thumbnails: dict[Id, QImage] = dict(thumbnails) if thumbnails is not None else {}
        self._thumbnails_ready = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(8)

        heading = QLabel("書き出す")
        heading.setObjectName("inspectorHeading")
        layout.addWidget(heading)

        self.scope_card = QFrame()
        self.scope_card.setObjectName("presetOptionCard")
        self.scope_card.setFrameShape(QFrame.Shape.NoFrame)
        scope_layout = QVBoxLayout(self.scope_card)
        scope_layout.setContentsMargins(12, 8, 12, 8)
        scope_layout.setSpacing(8)

        self._sheet_group = QButtonGroup(self)
        self._sheet_group.setExclusive(True)
        scope_row = QHBoxLayout()
        scope_row.setContentsMargins(0, 0, 0, 0)
        scope_row.setSpacing(16)
        self.current_sheet_radio = QRadioButton("このシート")
        self.all_sheets_radio = QRadioButton("このタブの全シート")
        self.selected_sheets_radio = QRadioButton("選んだシート")
        self.current_sheet_radio.setChecked(True)
        for idx, radio in enumerate((self.current_sheet_radio, self.all_sheets_radio, self.selected_sheets_radio)):
            self._sheet_group.addButton(radio, idx)
            radio.toggled.connect(self._on_scope_changed)
            scope_row.addWidget(radio)
        scope_row.addStretch(1)
        scope_layout.addLayout(scope_row)

        self.sheet_picker = QScrollArea()
        self.sheet_picker.setObjectName("exportSheetPicker")
        self.sheet_picker.setFrameShape(QFrame.Shape.NoFrame)
        self.sheet_picker.setWidgetResizable(True)
        self.sheet_picker.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        picker_content = QWidget()
        picker_content.setObjectName("exportSheetPickerContent")
        picker_grid = QGridLayout(picker_content)
        picker_grid.setContentsMargins(4, 4, 4, 4)
        picker_grid.setSpacing(8)
        self.sheet_checks: dict[Id, QCheckBox] = {}
        self.sheet_thumbs: dict[Id, QLabel] = {}
        for idx, page in enumerate(self._sheets):
            tile = QFrame()
            tile.setObjectName(f"exportSheet_{page.id}")
            tile.setFrameShape(QFrame.Shape.NoFrame)
            tile_layout = QVBoxLayout(tile)
            tile_layout.setContentsMargins(4, 4, 4, 4)
            tile_layout.setSpacing(4)

            check = QCheckBox(str(idx + 1))
            check.setObjectName(f"sheetCheck_{page.id}")
            check.setChecked(page.id == self._current_id)
            check.toggled.connect(self._update_export_enabled)
            tile_layout.addWidget(check)

            thumb_h = thumbnail_height(page.width, page.height)
            thumb = _SheetThumbLabel(check, tile)
            thumb.setFixedSize(THUMB_WIDTH, thumb_h)
            thumb.setPixmap(_thumb_pixmap(THUMB_WIDTH, thumb_h, self.devicePixelRatioF(), self._given_thumbnails.get(page.id)))
            tile_layout.addWidget(thumb)

            self.sheet_checks[page.id] = check
            self.sheet_thumbs[page.id] = thumb
            picker_grid.addWidget(tile, idx // _PICKER_COLUMNS, idx % _PICKER_COLUMNS)
        picker_grid.setRowStretch((len(self._sheets) // _PICKER_COLUMNS) + 1, 1)
        self.sheet_picker.setWidget(picker_content)
        # 高さを決めておかないと、画面の大きさに合わせてつぶれ、絵が見えない
        self.sheet_picker.setFixedHeight(min(picker_content.sizeHint().height(), _PICKER_MAX_HEIGHT))
        self.sheet_picker.hide()
        scope_layout.addWidget(self.sheet_picker)
        layout.addWidget(self.scope_card)

        has_many = len(self._sheets) > 1
        self.scope_card.setVisible(has_many)
        for radio in (self.current_sheet_radio, self.all_sheets_radio, self.selected_sheets_radio):
            radio.setVisible(has_many)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._formats: dict[int, str] = {}

        self.pdf_radio = self._add_option(
            layout, 0, "pdf", "PDF", "論文の投稿に。線と文字はくっきりしたまま", enabled=True, checked=True,
        )
        self.raster_radio = self._add_option(
            layout, 1, "raster", "TIFF / PNG", "画素で出します。背景は白になります", enabled=True, checked=False,
        )

        dpi_row = QHBoxLayout()
        dpi_row.setContentsMargins(24, 0, 8, 4)
        dpi_row.setSpacing(8)
        dpi_label = QLabel("解像度")
        dpi_label.setProperty("role", "fieldLabel")
        self.dpi_combo = QComboBox()
        for dpi in DPIS:
            self.dpi_combo.addItem(f"{dpi} dpi", dpi)
        self.dpi_combo.setCurrentText("600 dpi")
        for widget in (dpi_label, self.dpi_combo):
            widget.setEnabled(False)
            self.raster_radio.toggled.connect(widget.setEnabled)
        dpi_row.addWidget(dpi_label)
        dpi_row.addWidget(self.dpi_combo, stretch=1)
        layout.addLayout(dpi_row)

        self.svg_radio = self._add_option(
            layout, 2, "svg", "SVG",
            "ほかの作図ソフトで続きを描くとき", enabled=True, checked=False,
        )
        self.shapes_check = QCheckBox("文字を形にする(どの PC でも同じに見えます。文字は打ち直せません)")
        self.shapes_check.setEnabled(False)
        self.svg_radio.toggled.connect(self.shapes_check.setEnabled)
        shapes_row = QHBoxLayout()
        shapes_row.setContentsMargins(24, 0, 8, 4)
        shapes_row.addWidget(self.shapes_check)
        layout.addLayout(shapes_row)

        self.pptx_radio = self._add_option(
            layout, 3, "pptx", "PowerPoint のファイル", "コピーして貼る代わりに", enabled=True, checked=False,
        )

        note_card = QFrame()
        note_card.setObjectName("inspectorNoteCard")
        note_card.setFrameShape(QFrame.Shape.NoFrame)
        note_layout = QVBoxLayout(note_card)
        note_layout.setContentsMargins(10, 8, 10, 8)
        self.note_label = QLabel(VECTOR_DATA_NOTE)
        self.note_label.setProperty("role", "fieldLabel")
        self.note_label.setWordWrap(True)
        note_layout.addWidget(self.note_label)
        layout.addWidget(note_card)

        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 8, 0, 0)
        btn_row.setSpacing(8)
        btn_row.addStretch(1)

        self.cancel_button = QPushButton("やめる")
        self.cancel_button.setProperty("role", "action")
        self.cancel_button.setFixedHeight(32)
        self.cancel_button.setAutoDefault(False)
        self.cancel_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_button.clicked.connect(self.reject)

        self.export_button = QPushButton("書き出す")
        self.export_button.setProperty("role", "primary")
        self.export_button.setFixedHeight(32)
        self.export_button.setDefault(True)
        self.export_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.export_button.clicked.connect(self.accept)

        btn_row.addWidget(self.cancel_button)
        btn_row.addWidget(self.export_button)
        layout.addLayout(btn_row)
        self._update_export_enabled()

    def _on_scope_changed(self) -> None:
        show_picker = len(self._sheets) > 1 and self.selected_sheets_radio.isChecked()
        if show_picker:
            self._ensure_thumbnails()
        self.sheet_picker.setVisible(show_picker)
        if hasattr(self, "export_button"):
            self._update_export_enabled()
            self.adjustSize()

    def _ensure_thumbnails(self) -> None:
        if self._thumbnails_ready:
            return
        self._thumbnails_ready = True
        dpr = self.devicePixelRatioF()
        for page in self._sheets:
            label = self.sheet_thumbs.get(page.id)
            if label is None:
                continue
            img = self._given_thumbnails.get(page.id)
            if img is None:
                img = _draw_sheet_thumbnail(page, self._source_doc, self._source_window, dpr)
            label.setPixmap(_thumb_pixmap(THUMB_WIDTH, label.height(), dpr, img))

    def _update_export_enabled(self) -> None:
        if len(self._sheets) > 1 and self.selected_sheets_radio.isChecked():
            enabled = any(box.isChecked() for box in self.sheet_checks.values())
        else:
            enabled = True
        self.export_button.setEnabled(enabled)

    def _add_option(
        self,
        parent_layout: QVBoxLayout,
        option_id: int,
        fmt: str,
        title: str,
        description: str,
        *,
        enabled: bool,
        checked: bool,
    ) -> QRadioButton:
        card = QFrame()
        card.setObjectName("presetOptionCard")
        card.setFrameShape(QFrame.Shape.NoFrame)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(10, 8, 10, 8)
        card_layout.setSpacing(2)

        radio = QRadioButton(title)
        radio.setChecked(checked)
        radio.setEnabled(enabled)
        self._group.addButton(radio, option_id)
        self._formats[option_id] = fmt
        card_layout.addWidget(radio)

        desc = QLabel(description)
        desc.setProperty("role", "fieldLabel")
        desc.setIndent(22)
        desc.setWordWrap(True)
        desc.setEnabled(enabled)
        card_layout.addWidget(desc)
        parent_layout.addWidget(card)
        return radio

    def selected_format(self) -> str:
        return self._formats.get(self._group.checkedId(), "pdf")

    def selected_sheets(self) -> tuple[Id, ...]:
        if len(self._sheets) <= 1 or self.current_sheet_radio.isChecked():
            return ()
        if self.all_sheets_radio.isChecked():
            return tuple(page.id for page in self._sheets)
        return tuple(page.id for page in self._sheets if self.sheet_checks[page.id].isChecked())

    def choice(self) -> ExportChoice:
        return ExportChoice(
            self.selected_format(),
            self.dpi_combo.currentData(),
            self.shapes_check.isChecked(),
            self.selected_sheets(),
        )


class ExportWaitDialog(QDialog):
    """グラフがそろうまで待つ画面。"""

    def __init__(
        self,
        done: int,
        total: int,
        on_cancel: Callable[[], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("書き出す")
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setMinimumWidth(340)
        self._on_cancel = on_cancel
        self._finished = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        self.status_label = QLabel(format_progress_text(done, total))
        layout.addWidget(self.status_label)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.cancel_button = QPushButton("やめる")
        self.cancel_button.setProperty("role", "action")
        self.cancel_button.setFixedHeight(32)
        self.cancel_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_button.clicked.connect(self.reject)
        btn_row.addWidget(self.cancel_button)
        layout.addLayout(btn_row)

    def update_progress(self, done: int, total: int) -> None:
        """進み具合の表示を更新する。"""
        self.status_label.setText(format_progress_text(done, total))

    def finish(self) -> None:
        """処理が終わったので、キャンセル扱いせずに閉じる。"""
        if self._finished:
            return
        self._finished = True
        self.accept()
        self.deleteLater()

    def reject(self) -> None:
        """[やめる]・Esc・閉じるボタンで中断する。"""
        was_finished = self._finished
        self._finished = True
        super().reject()
        self.deleteLater()
        if not was_finished:
            self._on_cancel()


class ExportNoticeDialog(QDialog):
    """グラフに知らせがあるとき、書く前に名前と文を並べて確認する画面。"""

    def __init__(self, notices: Sequence[tuple[str, str]], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("気をつけること")
        self.setMinimumWidth(440)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        intro = QLabel("次のグラフに気をつけることがあります。このまま書き出しますか？")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setPlainText("\n\n".join(f"{name}\n{text}" for name, text in notices))
        self.details.setMaximumHeight(200)
        layout.addWidget(self.details)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)

        self.cancel_button = QPushButton("やめる")
        self.cancel_button.setProperty("role", "action")
        self.cancel_button.setFixedHeight(32)
        self.cancel_button.setAutoDefault(False)
        self.cancel_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_button.clicked.connect(self.reject)

        self.export_button = QPushButton("書き出す")
        self.export_button.setProperty("role", "primary")
        self.export_button.setFixedHeight(32)
        self.export_button.setDefault(True)
        self.export_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.export_button.clicked.connect(self.accept)

        btn_row.addWidget(self.cancel_button)
        btn_row.addWidget(self.export_button)
        layout.addLayout(btn_row)


def choose_export_format(
    parent: QWidget | None,
    *,
    sheets: Sequence[Page] | None = None,
    current_id: Id | None = None,
    thumbnails: Mapping[Id, QImage] | None = None,
) -> ExportChoice | None:
    """形を選ぶ画面を出す。やめたら None。"""
    dialog = ExportDialog(parent, sheets=sheets, current_id=current_id, thumbnails=thumbnails)
    accepted = dialog.exec() == QDialog.DialogCode.Accepted
    chosen = dialog.choice() if accepted else None
    dialog.deleteLater()
    return chosen


def choose_export_path(
    parent: QWidget | None,
    default_path: Path,
    export_format: str,
    *,
    confirm_overwrite: bool = True,
) -> Path | None:
    """保存先を選ぶ。拡張子が無ければ選んだ種類のものを補い、既存ファイルがあれば上書きを確認する。"""
    kinds = {f"{name} ({' '.join(f'*{e}' for e in ends)})": ends for name, ends in FILE_KINDS[export_format]}
    selected, chosen = QFileDialog.getSaveFileName(parent, "書き出す", str(default_path), ";;".join(kinds))
    if not selected:
        return None
    target = Path(selected)
    ends, suffix = kinds.get(chosen, next(iter(kinds.values()))), target.suffix.lower()
    # 種類だけを選び直しても、名前の終わりは初めのまま返ってくる。そのときは選んだ種類に合わせる
    if suffix in ends or (suffix != default_path.suffix.lower() and any(suffix in e for e in kinds.values())):
        return target
    known = suffix == default_path.suffix.lower()
    target = target.with_suffix(ends[0]) if known else target.with_name(f"{target.name}{ends[0]}")
    if not confirm_overwrite or not target.exists():
        return target
    return target if ask_overwrite(parent, target) else None


def ask_overwrite_files(parent: QWidget | None, paths: Sequence[Path]) -> bool:
    """番号付きの書き出し先がすでにあるとき、1回だけまとめて置き換えるか聞く。"""
    if not paths:
        return True
    box = QMessageBox(QMessageBox.Icon.Warning, "Folica", format_overwrite_message(paths), parent=parent)
    replace_btn = box.addButton("置き換える", QMessageBox.ButtonRole.DestructiveRole)
    cancel_btn = box.addButton("やめる", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(cancel_btn)
    box.setEscapeButton(cancel_btn)
    box.exec()
    return box.clickedButton() is replace_btn


def ask_export_notices(parent: QWidget | None, notices: Sequence[tuple[str, str]]) -> bool:
    """気をつけることを並べて、[書き出す] なら True、[やめる] なら False を返す。"""
    dialog = ExportNoticeDialog(notices, parent)
    accepted = dialog.exec() == QDialog.DialogCode.Accepted
    dialog.deleteLater()
    return accepted


def show_export_error(parent: QWidget | None, title: str, message: str) -> None:
    """書き出しに失敗した理由を警告ダイアログで出す。"""
    QMessageBox.warning(parent, title, message)
