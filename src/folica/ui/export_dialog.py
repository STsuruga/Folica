"""書き出す形を選ぶ画面・進み具合の画面・気をつけることの確認画面。"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from .file_ops import ask_overwrite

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


@dataclass(frozen=True)
class ExportChoice:
    """format は FILE_KINDS の名前。dpi は raster、text_as_shapes は svg だけで使う。"""

    format: str
    dpi: int = 600
    text_as_shapes: bool = False


def format_progress_text(done: int, total: int) -> str:
    """グラフを待つ間の案内文を返す。"""
    return f"グラフを描いています({done}/{total})"


class ExportDialog(QDialog):
    """書き出す形を選ぶ画面。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("書き出す")
        self.setMinimumWidth(460)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(8)

        heading = QLabel("書き出す")
        heading.setObjectName("inspectorHeading")
        layout.addWidget(heading)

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

    def choice(self) -> ExportChoice:
        return ExportChoice(self.selected_format(), self.dpi_combo.currentData(), self.shapes_check.isChecked())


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


def choose_export_format(parent: QWidget | None) -> ExportChoice | None:
    """形を選ぶ画面を出す。やめたら None。"""
    dialog = ExportDialog(parent)
    accepted = dialog.exec() == QDialog.DialogCode.Accepted
    chosen = dialog.choice() if accepted else None
    dialog.deleteLater()
    return chosen


def choose_export_path(parent: QWidget | None, default_path: Path, export_format: str) -> Path | None:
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
    return target if not target.exists() or ask_overwrite(parent, target) else None


def ask_export_notices(parent: QWidget | None, notices: Sequence[tuple[str, str]]) -> bool:
    """気をつけることを並べて、[書き出す] なら True、[やめる] なら False を返す。"""
    dialog = ExportNoticeDialog(notices, parent)
    accepted = dialog.exec() == QDialog.DialogCode.Accepted
    dialog.deleteLater()
    return accepted


def show_export_error(parent: QWidget | None, title: str, message: str) -> None:
    """書き出しに失敗した理由を警告ダイアログで出す。"""
    QMessageBox.warning(parent, title, message)
