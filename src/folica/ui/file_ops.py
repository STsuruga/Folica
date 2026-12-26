"""ファイル選択・読み込み/保存・未保存確認の補助。"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Literal

from PySide6.QtWidgets import QFileDialog, QMessageBox, QWidget

from folica.model.document import Document
from folica.model.renders import KeptRender
from folica.model.storage import SUFFIX, SUFFIXES, StorageError, load_with_renders, save_document

FILE_FILTER = f"Folica ファイル ({' '.join(f'*{s}' for s in SUFFIXES)});;すべてのファイル (*.*)"
UnsavedChoice = Literal["save", "discard", "cancel"]


def choose_open_path(parent: QWidget) -> Path | None:
    """開くファイルを選ぶダイアログを出し、キャンセル時は None を返す。"""
    selected, _ = QFileDialog.getOpenFileName(parent, "ファイルを開く", "", FILE_FILTER)
    return Path(selected) if selected else None


def choose_save_path(parent: QWidget, current_file: Path | None) -> Path | None:
    """保存先を選ぶダイアログを出し、拡張子が無ければ .fol を補う。"""
    default_path = str(current_file.with_suffix(SUFFIX)) if current_file is not None else f"図1{SUFFIX}"
    selected, _ = QFileDialog.getSaveFileName(parent, "名前を付けて保存", default_path, FILE_FILTER)
    if not selected:
        return None
    return with_suffix(parent, Path(selected))


def with_suffix(parent: QWidget | None, target: Path) -> Path | None:
    """選んだ名前に拡張子が無ければ補う。補った名前のファイルがすでにあって、置き換えないなら None。"""
    if target.suffix.lower() in SUFFIXES:
        return target
    # 名前を足した後の行き先は、ファイル選択の画面では上書きの確認がされていない。
    target = target.with_name(f"{target.name}{SUFFIX}")
    return target if not target.exists() or ask_overwrite(parent, target) else None


def ask_overwrite(parent: QWidget, target: Path) -> bool:
    """すでにあるファイルを置き換えてよいか聞く。"""
    box = QMessageBox(
        QMessageBox.Icon.Warning, "Folica", f"「{target.name}」はすでにあります。置き換えますか？", parent=parent,
    )
    replace_btn = box.addButton("置き換える", QMessageBox.ButtonRole.DestructiveRole)
    cancel_btn = box.addButton("やめる", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(cancel_btn)
    box.setEscapeButton(cancel_btn)
    box.exec()
    return box.clickedButton() is replace_btn


def ask_unsaved_choice(parent: QWidget) -> UnsavedChoice:
    """未保存の変更があるときに「保存する」「保存しない」「やめる」を聞く。"""
    box = QMessageBox(QMessageBox.Icon.Question, "Folica", "保存していない変更があります。保存しますか？", parent=parent)
    save_btn = box.addButton("保存する", QMessageBox.ButtonRole.AcceptRole)
    discard_btn = box.addButton("保存しない", QMessageBox.ButtonRole.DestructiveRole)
    cancel_btn = box.addButton("やめる", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(save_btn)
    box.setEscapeButton(cancel_btn)
    box.exec()
    clicked = box.clickedButton()
    if clicked is save_btn:
        return "save"
    if clicked is discard_btn:
        return "discard"
    return "cancel"


def show_storage_error(parent: QWidget, title: str, message: str) -> None:
    """読み込み・保存の失敗理由を警告ダイアログで出す。"""
    QMessageBox.warning(parent, title, message)


def load_with_feedback(
    parent: QWidget,
    path: Path | str | None,
    on_error: Callable[[str, str], None],
) -> tuple[Document, Path, tuple[KeptRender, ...]] | None:
    """ファイルを読み込み、失敗時は on_error に理由を渡して None を返す。"""
    target = Path(path) if path is not None else choose_open_path(parent)
    if target is None:
        return None
    try:
        doc, renders = load_with_renders(target)
        return doc, target, renders
    except StorageError as exc:
        on_error("ファイルを開けません", str(exc))
        return None


def save_with_feedback(
    parent: QWidget,
    doc: Document,
    path: Path | str | None,
    current_file: Path | None,
    on_error: Callable[[str, str], None],
    renders: Sequence[KeptRender] = (),
) -> Path | None:
    """ファイルを保存し、失敗時は on_error に理由を渡して None を返す。"""
    target = Path(path) if path is not None else choose_save_path(parent, current_file)
    if target is None:
        return None
    try:
        save_document(doc, target, renders)
    except StorageError as exc:
        on_error("保存できませんでした", str(exc))
        return None
    return target


def confirm_discard_or_save(
    is_dirty: bool,
    ask_choice: Callable[[], UnsavedChoice],
    save_fn: Callable[[], bool],
) -> bool:
    """未保存の変更があるときだけ確認し、続行してよければ True を返す。"""
    if not is_dirty:
        return True
    choice = ask_choice()
    if choice == "save":
        return save_fn()
    return choice == "discard"
