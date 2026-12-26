"""部品集を窓とつなぐ。置く・登録する・人と受け渡す。"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, QStandardPaths
from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox

from folica.model.document import Id
from folica.model.part_library import (
    OWN_SET,
    SLIDE_SCALE,
    SUFFIX,
    PartError,
    PartFolder,
    PartSet,
    export_set,
    make_part,
    place_part,
    step_offset,
)
from folica.parts import built_in_sets

from .file_ops import ask_overwrite
from .parts_panel import PartsPanel

if TYPE_CHECKING:
    from .main_window import MainWindow

FILE_FILTER = f"Folica の部品集 (*{SUFFIX})"


def default_parts_folder() -> Path:
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
    return Path(base) / "Folica" / "parts"


class PartsController(QObject):
    """start を呼ぶまで、この PC の部品集を読み書きしない(テストの窓が、使っている人の部品を触らないように)。"""

    def __init__(self, window: MainWindow, panel: PartsPanel) -> None:
        super().__init__(window)
        self._window, self._panel = window, panel
        self._folder: PartFolder | None = None
        self._sets: list[PartSet] = []
        self._current = ""
        self._placed: tuple[object, int] = (None, 0)  # 続けて置くときに、少しずつずらす
        self.ask_name: Callable[[str, str], str | None] = self._ask_name
        self.ask_yes: Callable[[str, str], bool] = self._ask_yes
        self.choose_import: Callable[[], Path | None] = self._choose_import
        self.choose_export: Callable[[str], Path | None] = self._choose_export
        panel.hide()
        panel.set_changed.connect(self._select_set)
        panel.part_chosen.connect(self.place)
        panel.register_clicked.connect(self.register)
        panel.import_clicked.connect(self.bring_in)
        panel.export_clicked.connect(self.export)
        panel.remove_set_clicked.connect(self.remove_set)
        panel.rename_clicked.connect(self.rename)
        panel.remove_clicked.connect(self.remove)
        panel.close_clicked.connect(self.toggle)

    def start(self, folder: Path) -> None:
        self._folder = PartFolder(folder)

    @property
    def current_set(self) -> PartSet:
        return next((s for s in self._sets if s.name == self._current), self._sets[0])

    def toggle(self) -> None:
        opening = self._panel.isHidden()
        if opening:
            self.reload()
        self._panel.setVisible(opening)
        self._window.tool_rail.set_open("parts", opening)
        self._window.canvas_view.setFocus()

    def reload(self, show: str | None = None) -> None:
        found, failed = self._folder.load() if self._folder is not None else ([], [])
        own_path = self._folder.own_path if self._folder is not None else Path(OWN_SET)
        own = next((s for s in found if s.is_own), PartSet(OWN_SET, (), own_path))
        built_in = [PartSet(name, doc.pages) for name, doc in built_in_sets()]
        self._sets = [*built_in, own, *(s for s in found if not s.is_own)]
        self._current = show or self._current or self._sets[0].name
        if failed:
            self._window.show_toast(f"部品集「{failed[0][0]}」を読めませんでした。{failed[0][1]}")
        current = self.current_set
        self._panel.show_sets([s.name for s in self._sets], self._sets.index(current))
        self._panel.show_parts(current)

    def _select_set(self, index: int) -> None:
        self._current = self._sets[index].name
        self._panel.show_parts(self.current_set)

    def place(self, part_id: Id) -> tuple[Id, ...]:
        window = self._window
        shown = self.current_set
        part = next((p for p in shown.parts if p.id == part_id), None)
        if part is None or not window.finish_editing():
            return ()
        view, page = window.canvas_view, window.current_page
        middle = view.mapToScene(view.viewport().rect().center())
        spot = (page.id, round(middle.x(), 3), round(middle.y(), 3))
        count = self._placed[1] if self._placed[0] == spot else 0
        self._placed = (spot, count + 1)
        step = step_offset(count)
        center = (min(max(middle.x(), 0.0), page.width) + step, min(max(middle.y(), 0.0), page.height) + step)
        # 登録した部品は、登録したときの大きさのまま置く
        scale = SLIDE_SCALE if shown.path is None and page.kind == "slide" else 1.0
        doc, ids = place_part(window.document, page.id, part, center, scale=scale)
        if not window.apply_document(doc, fit=False):
            return ()
        window.set_active_tool("select")
        view.set_selected_ids(ids)
        return ids

    def register(self) -> bool:
        window = self._window
        if not window.finish_editing():
            return False
        page = window.current_page
        ids = window.selected_ids
        sizes = window.canvas_view.measure_page_text_sizes(page)
        try:
            make_part(window.document, page.id, ids, OWN_SET, sizes)  # 名前を聞く前に、部品にできるか確かめる
        except PartError as exc:
            window.show_toast(str(exc))
            return False
        name = self.ask_name("部品の名前", next((i.name for i in page.items if i.id in ids), "") if len(ids) == 1 else "")
        if name is None:
            return False

        def work(folder: PartFolder) -> None:
            folder.add(make_part(window.document, page.id, ids, name, sizes))

        return self._change("部品を登録できませんでした", work, OWN_SET, f"「{name.strip()}」を部品に登録しました")

    def rename(self, part_id: Id) -> bool:
        part = next((p for p in self.current_set.parts if p.id == part_id), None)
        name = self.ask_name("部品の名前", part.name) if part is not None and self.current_set.is_own else None
        return name is not None and self._change("名前を変えられませんでした", lambda f: f.rename(part_id, name), OWN_SET, "")

    def remove(self, part_id: Id) -> bool:
        part = next((p for p in self.current_set.parts if p.id == part_id), None)
        if part is None or not self.current_set.is_own:
            return False
        if not self.ask_yes(f"部品「{part.name}」を消しますか? 消すと戻せません。図に置いたものは残ります。", "消す"):
            return False
        return self._change("消せませんでした", lambda f: f.remove(part_id), OWN_SET, f"部品「{part.name}」を消しました")

    def remove_set(self) -> bool:
        shown = self.current_set
        path = shown.path
        if path is None or shown.is_own:
            return False
        if not self.ask_yes(f"部品集「{shown.name}」を一覧から消しますか? 消すと戻せません。図に置いたものは残ります。", "消す"):
            return False
        return self._change("消せませんでした", lambda f: f.remove_set(path), OWN_SET, f"部品集「{shown.name}」を消しました")

    def bring_in(self) -> bool:
        source = self.choose_import()
        if source is None:
            return False
        names: list[str] = []
        done = self._change("部品集を読み込めませんでした", lambda f: names.append(f.bring_in(source).name), None, "")
        if done:
            self.reload(names[0])
            self._window.show_toast(f"部品集「{names[0]}」を読み込みました")
        return done

    def export(self) -> bool:
        shown = self.current_set
        target = self.choose_export(shown.name)
        if target is None:
            return False
        try:
            export_set(shown.parts, target)
        except PartError as exc:
            self._window._show_error("書き出せませんでした", str(exc))
            return False
        self._window.show_toast(f"部品集を「{target.name}」に書き出しました")
        return True

    def _change(self, failed: str, work: Callable[[PartFolder], None], show: str | None, done: str) -> bool:
        try:
            if self._folder is None:
                raise PartError("部品をしまうフォルダが決まっていません。Folica を開き直してください。")
            work(self._folder)
        except PartError as exc:
            self._window._show_error(failed, str(exc))
            return False
        self.reload(show)
        if done:
            self._window.show_toast(done)
        return True

    def _ask_name(self, title: str, first: str) -> str | None:
        dialog = QInputDialog(self._window)
        dialog.setWindowTitle(title)
        dialog.setLabelText("一覧に出す名前")
        dialog.setTextValue(first)
        dialog.setOkButtonText("決める")
        dialog.setCancelButtonText("やめる")
        return dialog.textValue() if dialog.exec() else None

    def _ask_yes(self, text: str, yes: str) -> bool:
        box = QMessageBox(QMessageBox.Icon.Warning, "Folica", text, parent=self._window)
        go = box.addButton(yes, QMessageBox.ButtonRole.DestructiveRole)
        cancel = box.addButton("やめる", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        return box.clickedButton() is go

    def _choose_import(self) -> Path | None:
        chosen, _ = QFileDialog.getOpenFileName(self._window, "部品集を読み込む", "", FILE_FILTER)
        return Path(chosen) if chosen else None

    def _choose_export(self, name: str) -> Path | None:
        chosen, _ = QFileDialog.getSaveFileName(self._window, "部品集を書き出す", f"{name}{SUFFIX}", FILE_FILTER)
        if not chosen:
            return None
        target = Path(chosen)
        if target.suffix.lower() == SUFFIX:
            return target
        target = target.with_name(target.name + SUFFIX)  # 足した後の名前は、上書きの確認がされていない
        return target if not target.exists() or ask_overwrite(self._window, target) else None
