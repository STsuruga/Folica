"""書き出す形を選ぶ画面・進み具合の画面・気をつけることの確認画面。"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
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

PDF_FILE_FILTER = "PDF ファイル (*.pdf);;すべてのファイル (*.*)"
VECTOR_DATA_NOTE = (
    "PDF と SVG には、線の元になった点の座標が残ります。"
    "データを渡したくないときは TIFF か PNG を選んでください。"
)


def format_progress_text(done: int, total: int) -> str:
    """グラフの PDF を待つ間の案内文を返す。"""
    return f"グラフを描いています({done}/{total})"


class ExportDialog(QDialog):
    """書き出す形を選ぶ画面。今回動くのは PDF だけ。"""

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
            layout, 1, "raster", "TIFF / PNG", "画素で出します（まだ作っていません）", enabled=False, checked=False,
        )

        dpi_row = QHBoxLayout()
        dpi_row.setContentsMargins(24, 0, 8, 4)
        dpi_row.setSpacing(8)
        dpi_label = QLabel("解像度")
        dpi_label.setProperty("role", "fieldLabel")
        dpi_label.setEnabled(False)
        self.dpi_combo = QComboBox()
        self.dpi_combo.addItems(["300 dpi", "600 dpi", "1200 dpi"])
        self.dpi_combo.setCurrentText("600 dpi")
        self.dpi_combo.setEnabled(False)
        dpi_row.addWidget(dpi_label)
        dpi_row.addWidget(self.dpi_combo, stretch=1)
        layout.addLayout(dpi_row)

        self.svg_radio = self._add_option(
            layout, 2, "svg", "SVG", "ほかの作図ソフトで続きを描くとき（まだ作っていません）", enabled=False, checked=False,
        )
        self.pptx_radio = self._add_option(
            layout, 3, "pptx", "PowerPoint のファイル", "コピーして貼る代わりに（まだ作っていません）", enabled=False, checked=False,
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
        """選ばれている形(現在は "pdf")を返す。"""
        checked_id = self._group.checkedId()
        return self._formats.get(checked_id, "pdf")


class ExportWaitDialog(QDialog):
    """グラフの PDF がそろうまで待つ画面。"""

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


def choose_export_format(parent: QWidget | None) -> str | None:
    """形を選ぶ画面を出し、決定された形("pdf")を返す。やめたら None。"""
    dialog = ExportDialog(parent)
    accepted = dialog.exec() == QDialog.DialogCode.Accepted
    chosen = dialog.selected_format() if accepted else None
    dialog.deleteLater()
    return chosen


def choose_pdf_save_path(parent: QWidget | None, default_path: Path) -> Path | None:
    """PDF の保存先を選ぶ。拡張子が無ければ .pdf を補い、既存ファイルがあれば上書きを確認する。"""
    selected, _ = QFileDialog.getSaveFileName(parent, "PDF に書き出す", str(default_path), PDF_FILE_FILTER)
    if not selected:
        return None
    target = Path(selected)
    if target.suffix.lower() == ".pdf":
        return target
    target = target.with_name(f"{target.name}.pdf")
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
