"""「データを抜いて保存」。人に渡すための写しを作る。今開いている図は変えない。"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QButtonGroup, QDialog, QFileDialog, QRadioButton, QWidget

from folica.model.document import Graph
from folica.model.image_data import ImageError
from folica.model.share import PictureMissing, without_data
from folica.model.storage import StorageError, save_document

from .file_ops import FILE_FILTER, ask_overwrite, show_storage_error
from .powerpoint_dialog import PlainDialog, card, small_label

if TYPE_CHECKING:
    from .main_window import MainWindow

TITLE = "データを抜いて保存"
FIX_VALUE_TOAST = "まだ保存していません。入れた数を直してから、もう一度やり直してください"
SAVED_TOAST = "データを抜いた写しを保存しました。今開いている図は、元のままです"
SAME_FILE = "今開いているファイルには保存できません。元のデータがなくなります。別の名前を選んでください。"
FAILED = "保存できませんでした"


class ShareDialog(PlainDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(TITLE, parent)
        self.add_heading(TITLE)
        self.body.addWidget(small_label(
            "グラフの元のデータを入れない写しを、別のファイルに保存します。写しでは、グラフの大きさや文字を変えられません。"
        ))
        self._group = QButtonGroup(self)
        self.pixels_radio = self._option("グラフの絵だけ残す", "元のデータは残りません。書き出すと、グラフは画素の絵(300 dpi)になります")
        self.lines_radio = self._option("グラフの線と文字も残す", "PDF にくっきり書き出せます。線の元になった点の座標が残ります")
        self.pixels_radio.setChecked(True)
        self.body.addWidget(small_label("シートに書いた文字や、自分で付けた名前は、そのまま残ります。"))
        self.add_buttons("保存先を選ぶ")

    def _option(self, title: str, text: str) -> QRadioButton:
        frame, layout = card()
        radio = QRadioButton(title)
        self._group.addButton(radio)
        layout.addWidget(radio)
        layout.addWidget(small_label(text, 22))
        self.body.addWidget(frame)
        return radio


def choose_way(parent: QWidget | None) -> bool | None:
    """線と文字も残すなら True、絵だけなら False、やめたら None。"""
    dialog = ShareDialog(parent)
    accepted = dialog.exec() == QDialog.DialogCode.Accepted
    dialog.deleteLater()
    return dialog.lines_radio.isChecked() if accepted else None


def choose_path(parent: QWidget, default: Path) -> Path | None:
    selected, _ = QFileDialog.getSaveFileName(parent, TITLE, str(default), FILE_FILTER)
    if not selected:
        return None
    target = Path(selected)
    if target.suffix.lower() == ".folica":
        return target
    target = target.with_name(f"{target.name}.folica")
    return target if not target.exists() or ask_overwrite(parent, target) else None


def _is_same_file(a: Path, b: Path) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


class ShareController(QObject):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self._window = window
        self.choose_way: Callable[[], bool | None] = lambda: choose_way(window)
        self.choose_path: Callable[[Path], Path | None] = lambda default: choose_path(window, default)
        self.show_error: Callable[[str, str], None] = lambda title, text: show_storage_error(window, title, text)

    def save_copy(self) -> bool:
        window = self._window
        if not self._settle():
            return False
        keep_lines = self.choose_way()
        if keep_lines is None:
            return False
        current = window.current_file
        name = f"{current.stem if current is not None else '図1'}_データなし.folica"
        target = self.choose_path(current.with_name(name) if current is not None else Path(name))
        if target is None or not self._settle():
            return False
        if current is not None and _is_same_file(target, current):
            self.show_error(FAILED, SAME_FILE)
            return False
        doc, kept = window.document, window.graph_controller.exact_kept
        graphs = (i for p in doc.pages for i in p.items if isinstance(i, Graph))
        pictures = {g.id: render for g in graphs if (render := kept(doc, g)) is not None}
        try:
            shared = without_data(doc, pictures, keep_lines=keep_lines)
            save_document(shared.document, target, shared.renders)
        except PictureMissing as exc:
            self.show_error(
                FAILED,
                f"シート「{exc.page}」の「{exc.graph}」の絵が、まだ出ていません。そのシートを開き、絵が出てから、もう一度やり直してください。",
            )
            return False
        except (StorageError, ImageError) as exc:
            self.show_error(FAILED, str(exc))
            return False
        told = []
        if shared.without_picture:
            told.append(f"隠してあるグラフは、絵が無いので入っていません({'、'.join(shared.without_picture)})。")
        if shared.only_pixels:
            told.append(f"線と文字を残せず、絵だけになったグラフがあります({'、'.join(shared.only_pixels)})。")
        if told:
            self.show_error("写しを保存しました", "\n".join(told))
        window.show_toast(SAVED_TOAST)
        return True

    def _settle(self) -> bool:
        if not self._window.finish_editing():
            self._window.show_toast(FIX_VALUE_TOAST)
            return False
        self._window.graph_edit.flush_pending()
        return True
