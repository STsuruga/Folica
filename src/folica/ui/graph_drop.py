"""Graphica ファイル(.gra)の安全な読み込み・初期配置計算・窓へのドロップ処理(画像も受け取る)。"""

from __future__ import annotations

import stat
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QObject, QPointF, Qt, QTimer
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent
from PySide6.QtWidgets import QFileDialog

from folica.model.document import Document, Graph, Id, ImageFile, Page, Project, new_id
from folica.model.edit import add_items, add_project, get_page
from folica.model.graph_edit import without_edit_mark
from folica.model.graph_names import name_copies
from folica.model.image_data import ImageError, make_image_file

from .picture_controller import MAX_IMAGE_BYTES, add_pictures, is_image

if TYPE_CHECKING:
    from folica.ui.main_window import MainWindow

GRA_FILE_FILTER = "Graphica ファイル (*.gra);;すべてのファイル (*.*)"
MAX_GRA_BYTES = 2 * 1024 * 1024 * 1024  # 2 GB
_READ_CHUNK_SIZE = 1024 * 1024
_PAPER_DEFAULT_SIZE = (80.0, 58.0)
_PAPER_DEFAULT_PT = 8.0
_SLIDE_DEFAULT_SIZE = (150.0, 110.0)
_SLIDE_DEFAULT_PT = 18.0
_TOOL_ORIGIN_MM = 10.0
_STACK_STEP_MM = 4.0


def _unused_id(used: set[Id]) -> Id:
    while (candidate := new_id()) in used:
        pass
    used.add(candidate)
    return candidate


def read_gra_file(path: Path) -> tuple[bytes | None, str | None]:
    """元の .gra を書き換えずに読み取り、(中身 bytes, エラー理由) を返す。"""
    try:
        st = path.stat()
    except FileNotFoundError:
        return None, "ファイルが見つかりません。場所を確認してください。"
    except OSError as exc:
        return None, f"ファイルを読み込めませんでした（{exc}）。権限や場所を確認してください。"

    if stat.S_ISDIR(st.st_mode):
        return None, "フォルダは置けません。.gra ファイルを選んでください。"
    if path.suffix.lower() != ".gra":
        return None, "Graphica のファイル（.gra）と、画像（PNG・JPEG・TIFF）のほかは置けません。"
    if not stat.S_ISREG(st.st_mode):
        return None, "通常のファイルではないため置けません。.gra ファイルを選んでください。"
    if st.st_size == 0:
        return None, "ファイルが空のため置けません。中身のある .gra ファイルを選んでください。"
    if st.st_size > MAX_GRA_BYTES:
        return None, "ファイルが大きすぎるため（2 GB 超）、置けませんでした。"

    chunks: list[bytes] = []
    total = 0
    try:
        with path.open("rb") as stream:
            while True:
                chunk = stream.read(_READ_CHUNK_SIZE)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_GRA_BYTES:
                    return None, "ファイルが大きすぎるため（2 GB 超）、置けませんでした。"
                chunks.append(chunk)
        data = b"".join(chunks)
    except OSError as exc:
        return None, f"ファイルを読み込めませんでした（{exc}）。権限や場所を確認してください。"
    except MemoryError:
        return None, "メモリが足りないため、置けませんでした。ほかのアプリを閉じてから、もう一度試してください。"

    if not data:
        return None, "ファイルが空のため置けません。中身のある .gra ファイルを選んでください。"
    return data, None


def read_image_file(path: Path) -> tuple[ImageFile | None, tuple[str, ...], str]:
    """(画像, 知らせ, 置けない理由)を返す。元のファイルは書き換えない。"""
    try:
        if path.stat().st_size > MAX_IMAGE_BYTES:
            return None, (), "ファイルが大きすぎるため（500 MB 超）、置けませんでした。"
        return *make_image_file(path.name, path.read_bytes()), ""
    except FileNotFoundError:
        return None, (), "ファイルが見つかりません。場所を確認してください。"
    except OSError as exc:
        return None, (), f"ファイルを読み込めませんでした（{exc}）。権限や場所を確認してください。"
    except MemoryError:
        return None, (), "メモリが足りないため、置けませんでした。ほかのアプリを閉じてから、もう一度試してください。"
    except ImageError as exc:
        return None, (), str(exc)


def initial_graph_layout(page: Page) -> tuple[float, float, float]:
    """ページの種類と大きさに応じた初期の (幅 mm, 高さ mm, 文字 pt) を返す。"""
    if page.kind == "slide":
        base_w, base_h = _SLIDE_DEFAULT_SIZE
        font_pt = _SLIDE_DEFAULT_PT
    else:
        base_w, base_h = _PAPER_DEFAULT_SIZE
        font_pt = _PAPER_DEFAULT_PT
    scale = min(1.0, page.width / base_w, page.height / base_h)
    return (base_w * scale, base_h * scale, font_pt)


def _clamp_origin(x: float, y: float, w: float, h: float, page: Page) -> tuple[float, float]:
    max_x = max(0.0, page.width - w)
    max_y = max(0.0, page.height - h)
    return (min(max(0.0, x), max_x), min(max(0.0, y), max_y))


def build_placed_graphs_doc(
    doc: Document,
    page_id: Id,
    valid_files: Sequence[tuple[Path | str, bytes]],
    *,
    center_mm: tuple[float, float] | None,
) -> tuple[Document, tuple[Id, ...]]:
    """読み込み済みの複数 .gra を 1 つの新 Document にまとめて追加し、(新 Document, 新 ID 群) を返す。"""
    if not valid_files:
        return doc, ()
    page = get_page(doc, page_id)
    w, h, font_pt = initial_graph_layout(page)
    if center_mm is not None:
        base_x, base_y = _clamp_origin(center_mm[0] - w / 2.0, center_mm[1] - h / 2.0, w, h, page)
    else:
        base_x, base_y = _clamp_origin(_TOOL_ORIGIN_MM, _TOOL_ORIGIN_MM, w, h, page)

    used_item_ids = {item.id for p in doc.pages for item in p.items}
    used_project_ids = set(doc.projects)
    new_doc = doc
    new_items: list[Graph] = []

    for index, (raw_path, data) in enumerate(valid_files):
        path = Path(without_edit_mark(Path(raw_path).name))
        proj_id = _unused_id(used_project_ids)
        project = Project(id=proj_id, file_name=path.name, data=data)
        new_doc = add_project(new_doc, project)

        gx, gy = _clamp_origin(base_x + index * _STACK_STEP_MM, base_y + index * _STACK_STEP_MM, w, h, page)
        graph_name = path.name[:-4] if path.name.lower().endswith(".gra") and len(path.name) > 4 else (path.stem or "グラフ")
        item_id = _unused_id(used_item_ids)
        new_items.append(
            Graph(
                id=item_id,
                name=graph_name,
                x=gx,
                y=gy,
                w=w,
                h=h,
                project=proj_id,
                font_pt=font_pt,
                font=None,
                keep_ratio=False,
            )
        )

    new_doc = add_items(new_doc, page_id, name_copies(page.items, new_items))
    return new_doc, tuple(item.id for item in new_items)


class GraphDropHandler(QObject):
    """窓とキャンバスへの .gra ドロップおよびグラフ道具からのファイル選択を処理する。"""

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self._window = window
        view = window.canvas_view
        view.graph_pick_requested.connect(self.pick_and_place)
        for target in (window, view, view.viewport()):
            target.setAcceptDrops(True)
            target.installEventFilter(self)

    def pick_and_place(self) -> tuple[Id, ...]:
        """ファイル選択ダイアログから .gra を選び、ページの左上 10 mm から配置する。"""
        self._window.finish_editing()
        selected, _ = QFileDialog.getOpenFileNames(
            self._window,
            "Graphica のファイルを選ぶ",
            "",
            GRA_FILE_FILTER,
        )
        if not selected:
            return ()
        return self.place_paths([Path(p) for p in selected], center_mm=None)

    def place_gra_data(
        self,
        items: Sequence[tuple[str | Path, bytes]],
        *,
        center_mm: tuple[float, float] | None,
    ) -> tuple[Id, ...]:
        """名前と中身(bytes)の組を 1 履歴で今のページに配置し、追加したグラフ ID 群を返す。"""
        self._window.finish_editing()
        if not items:
            return ()
        new_doc, placed_ids = build_placed_graphs_doc(
            self._window.document,
            self._window.current_page_id,
            items,
            center_mm=center_mm,
        )
        if self._window.apply_document(new_doc, fit=False) and placed_ids:
            self._window.canvas_view.set_selected_ids(placed_ids)
            return placed_ids
        return ()

    def place_paths(
        self,
        paths: Sequence[Path | str],
        *,
        center_mm: tuple[float, float] | None,
    ) -> tuple[Id, ...]:
        """指定パス群を検証して 1 履歴で配置し、置けなかったファイルは名前と理由を知らせる。"""
        self._window.finish_editing()
        if not paths:
            return ()

        valid_files: list[tuple[Path, bytes]] = []
        failures: list[tuple[str, str]] = []
        images: list[ImageFile] = []
        told: list[tuple[str, str]] = []
        for raw in paths:
            path = Path(raw)
            if is_image(path):
                image, notes, error = read_image_file(path)
                told.extend((path.name, note) for note in notes)
                if image is None:
                    failures.append((path.name, error))
                else:
                    images.append(image)
                continue
            data, error = read_gra_file(path)
            if error is not None or data is None:
                failures.append((path.name or str(path), error or "ファイルを読み込めませんでした。"))
            else:
                valid_files.append((path, data))

        if images:
            placed_ids = self._place_with_images(valid_files, images, center_mm)
        else:
            placed_ids = self.place_gra_data(valid_files, center_mm=center_mm) if valid_files else ()
        if told and placed_ids:
            self._window._show_error("画像を置きました", "\n".join(f"・{name}: {note}" for name, note in told))

        if failures:
            details = "\n".join(f"・{name}: {reason}" for name, reason in failures)
            if placed_ids:
                message = f"置けなかったファイルがあります（置けたものは追加しました）:\n{details}"
            else:
                message = details
            only_graphs = not images and not any(is_image(Path(name)) for name, _ in failures)
            self._window._show_error("グラフを置けませんでした" if only_graphs else "置けませんでした", message)

        return placed_ids

    def _place_with_images(
        self, graphs: Sequence[tuple[Path, bytes]], images: Sequence[ImageFile], center_mm: tuple[float, float] | None
    ) -> tuple[Id, ...]:
        """グラフと画像を一緒に落としても、1回で元に戻せるように、まとめて置く。"""
        window = self._window
        doc, first = build_placed_graphs_doc(window.document, window.current_page_id, graphs, center_mm=center_mm)
        doc, second = add_pictures(doc, window.current_page_id, images, center_mm=center_mm, unused_id=_unused_id)
        if not window.apply_document(doc, fit=False):
            return ()
        window.canvas_view.set_selected_ids(first + second)
        return first + second

    def _drop_center_mm(self, watched: QObject, pos: QPointF) -> tuple[float, float]:
        view = self._window.canvas_view
        vp = view.viewport()
        page = self._window.current_page
        if watched is vp:
            scene_pt = view.scene_pos_from_viewport(pos)
            return (scene_pt.x(), scene_pt.y())
        if watched is view:
            vp_pt = vp.mapFrom(view, pos.toPoint())
            scene_pt = view.scene_pos_from_viewport(QPointF(vp_pt))
            return (scene_pt.x(), scene_pt.y())
        vp_pt = vp.mapFrom(self._window, pos.toPoint())
        if vp.rect().contains(vp_pt):
            scene_pt = view.scene_pos_from_viewport(QPointF(vp_pt))
            return (scene_pt.x(), scene_pt.y())
        return (page.width / 2.0, page.height / 2.0)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        etype = event.type()
        if etype in (QEvent.Type.DragEnter, QEvent.Type.DragMove):
            assert isinstance(event, (QDragEnterEvent, QDragMoveEvent))
            mime = event.mimeData()
            if mime is not None and mime.hasUrls() and any(url.isLocalFile() for url in mime.urls()):
                self._accept_as_copy(event)
                return True
            return False
        if etype == QEvent.Type.Drop:
            assert isinstance(event, QDropEvent)
            mime = event.mimeData()
            if mime is None or not mime.hasUrls():
                return False
            local_paths = [Path(url.toLocalFile()) for url in mime.urls() if url.isLocalFile()]
            if not local_paths:
                return False
            center_mm = self._drop_center_mm(watched, event.position())
            if self._accept_as_copy(event):
                # 落とした側のアプリは、ここから戻るまで固まる。読み込みと知らせは戻ってからにする
                QTimer.singleShot(0, self, lambda: self.place_paths(local_paths, center_mm=center_mm))
            return True
        return False

    @staticmethod
    def _accept_as_copy(event: QDropEvent) -> bool:
        """いつも「コピー」として受け取る。「移動」と返すと、落とした側が元のファイルを消すことがある。"""
        if not event.possibleActions() & Qt.DropAction.CopyAction:
            event.ignore()
            return False
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
        return True
