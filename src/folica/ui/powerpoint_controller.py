"""「PowerPoint 用にコピー」と「スライドのグラフを入れ替える」の流れ。

グラフの SVG を描く役に頼み、そろったら裏で PowerPoint に渡す。画面と、渡す関数は、テストで差し替えられる。
"""

from __future__ import annotations

import time
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from typing import TYPE_CHECKING, Any, Protocol

from PySide6.QtCore import QEventLoop, QObject, Qt, Signal
from PySide6.QtWidgets import QApplication

from folica.model.document import Document, Graph, Id, Page

from .graph_svgs import GraphSvgs, SvgKey
from .powerpoint_dialog import (
    COPY_TITLE,
    SWAP_TITLE,
    UNDO_NOTE,
    TargetRow,
    WaitDialog,
    choose_copy_way,
    choose_targets,
    show_error,
    show_report,
)

if TYPE_CHECKING:
    from folica.powerpoint.replace import Search, Swapped
    from folica.powerpoint.slide_graphs import Found

    from .main_window import MainWindow

FIX_VALUE_TOAST = "まだ渡していません。入れた数を直してから、もう一度押してください"
NOTHING_TO_COPY = "渡すものがありません。ページに何か置くか、隠したものを出してから、やり直してください。"
UNEXPECTED = "思わぬ理由で、できませんでした。PowerPoint のスライドを確かめてから、もう一度やり直してください。"
SENDING = "PowerPoint に渡す形にしています"
SEARCHING = "PowerPoint の資料を調べています"
SWAPPING = "グラフを入れ替えています。PowerPoint に触らずにお待ちください"


class Wait(Protocol):
    def tell(self, text: str, *, can_cancel: bool) -> None: ...
    def finish(self) -> None: ...


def _copy_page(*args: Any, **options: Any) -> Any:
    from folica.powerpoint.output import copy_page  # 起動を遅くしないよう、使うときに読む

    return copy_page(*args, **options)


def _find_graphs(page: Page) -> Search:
    from folica.powerpoint.replace import find_graphs

    return find_graphs(page)


def _replace_graphs(*args: Any, **options: Any) -> Swapped:
    from folica.powerpoint.replace import replace_graphs

    return replace_graphs(*args, **options)


class PowerPointController(QObject):
    """1度に1つだけ行う。渡している間は、待つ画面がほかの操作を止める。"""

    finished = Signal(bool)  # 渡せたら True
    _worked = Signal(object)  # 裏の仕事が終わった(Future)

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self._window = window
        self.choose_way: Callable[[str], bool | None] = lambda what: choose_copy_way(window, what)
        self.choose_targets: Callable[[Sequence[TargetRow], Sequence[str]], tuple[int, ...] | None] = (
            lambda rows, notices: choose_targets(window, rows, notices)
        )
        self.open_wait: Callable[[str, str, Callable[[], None]], Wait] = self._open_wait
        self.show_report: Callable[[str, str, Sequence[str]], None] = lambda *said: show_report(window, *said)
        self.show_error: Callable[[str, str], None] = lambda title, text: show_error(window, title, text)
        self.copy_page: Callable[..., Any] = _copy_page
        self.find_graphs: Callable[[Page], Search] = _find_graphs
        self.replace_graphs: Callable[..., Swapped] = _replace_graphs
        self._svgs = GraphSvgs(lambda: window.graph_controller.renderer, self)
        self._svgs.progress.connect(self._on_progress)
        self._svgs.finished.connect(self._on_svgs)
        self._svgs.failed.connect(self._on_failed_svgs)
        self._worked.connect(self._on_worked, Qt.ConnectionType.QueuedConnection)
        self._line: ThreadPoolExecutor | None = None
        self._running: Future | None = None
        self._then: Callable[[Any], None] | None = None
        self._got: Callable[[dict[SvgKey, bytes], tuple[tuple[str, str], ...]], None] | None = None
        self._title = ""
        self._wait: Wait | None = None
        self._busy = self._closed = False
        self._told_fonts: set[str] = set()  # 書体の知らせは、ふつうのグラフで必ず出るので、同じ文は1回だけ見せる

    @property
    def is_busy(self) -> bool:
        return self._busy

    def copy(self) -> None:
        self._start_copy(as_picture=False)

    def copy_choosing_way(self) -> None:
        if self._busy or self._closed:
            return
        count = len(self._window.canvas_view.selected_ids)
        self._busy = True
        try:
            as_picture = self.choose_way(f"選んだ {count} 個" if count else "ページ全体")
        finally:
            self._busy = False
        if as_picture is not None:
            self._start_copy(as_picture=as_picture)

    def swap(self) -> None:
        """開いている資料からグラフを探し、選んでもらって替える。"""
        if self._busy or self._closed or not self._settle():
            return
        self._begin(SWAP_TITLE)
        page = self._window.current_page
        chosen = set(self._window.canvas_view.selected_ids)
        self._wait = self.open_wait(SWAP_TITLE, SEARCHING, self._cancelled)
        self._wait.tell(SEARCHING, can_cancel=False)
        self._work(lambda: self.find_graphs(page), lambda search: self._ask_targets(page, chosen, search))

    def cancel(self) -> None:
        """別の図に替えるときに、描き待ちをやめる。渡し始めたものは、最後まで行う。"""
        if self._svgs.is_waiting:
            self._svgs.cancel()
            self._end(False)

    def close(self) -> None:
        """渡している途中なら、終わるまで待つ。途中でやめると、スライドが半端に残る。"""
        self._closed = True
        self._svgs.cancel()
        running, self._then = self._running, None
        while running is not None and not running.done():
            # 前にコピーしたものを Folica が持っていると、裏の仕事がこの窓の返事を待つ。止めずに回す
            QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
            time.sleep(0.01)
        if self._line is not None:
            self._line.shutdown(wait=True)
            self._line = None
        self._close_wait()
        self._busy = False

    # --- 共通 ---

    def _settle(self) -> bool:
        if not self._window.finish_editing():
            self._window.show_toast(FIX_VALUE_TOAST)
            return False
        self._window.graph_edit.flush_pending()
        return True

    def _begin(self, title: str) -> None:
        self._busy, self._title = True, title

    def _end(self, ok: bool) -> None:
        self._close_wait()
        self._got, self._then, self._busy = None, None, False
        if not self._closed:
            self.finished.emit(ok)

    def _close_wait(self) -> None:
        wait, self._wait = self._wait, None
        if wait is not None:
            wait.finish()

    def _fail(self, text: str) -> None:
        self._close_wait()
        self.show_error(self._title, text)
        self._end(False)

    def _open_wait(self, title: str, text: str, on_cancel: Callable[[], None]) -> Wait:
        dialog = WaitDialog(title, text, on_cancel, self._window)
        dialog.open()
        return dialog

    def _cancelled(self) -> None:
        self._svgs.cancel()
        self._wait = None
        self._end(False)

    def _collect(
        self, doc: Document, graphs: Sequence[tuple[Graph, bool]],
        then: Callable[[dict[SvgKey, bytes], tuple[tuple[str, str], ...]], None],
    ) -> None:
        self._got = then
        self._svgs.collect(doc, graphs)

    def _on_progress(self, done: int, total: int) -> None:
        text = f"グラフを描いています({done}/{total})"
        if self._wait is None:
            self._wait = self.open_wait(self._title, text, self._cancelled)
        else:
            self._wait.tell(text, can_cancel=True)

    def _on_svgs(self, got: dict[SvgKey, bytes], notices: tuple[tuple[str, str], ...]) -> None:
        then, self._got = self._got, None
        if then is not None:
            then(got, notices)

    def _on_failed_svgs(self, text: str) -> None:
        self._fail(text)

    def _work(self, action: Callable[[], Any], then: Callable[[Any], None]) -> None:
        if self._line is None:
            self._line = ThreadPoolExecutor(max_workers=1, thread_name_prefix="folica-powerpoint")
        self._then = then
        self._running = self._line.submit(action)
        self._running.add_done_callback(self._worked.emit)

    def _on_worked(self, future: Future) -> None:
        if future is not self._running or self._closed:
            return
        self._running, then, self._then = None, self._then, None
        error = future.exception()
        if error is None:
            if then is not None:
                then(future.result())
            return
        from folica.powerpoint.output import PowerPointError

        self._fail(str(error) if isinstance(error, PowerPointError) else UNEXPECTED)
        if not isinstance(error, PowerPointError):
            raise error  # 作りの誤りは隠さない

    def _previews(self, doc: Document, graphs: Iterable[Graph]) -> dict[Id, bytes]:
        kept = {g.id: self._window.graph_controller.exact_kept(doc, g) for g in graphs}
        return {item: render.image for item, render in kept.items() if render is not None}

    def _lines(self, notices: Iterable[Any]) -> list[str]:
        lines = []
        for notice in notices:
            if notice.kind == "font":
                if notice.message in self._told_fonts:
                    continue
                self._told_fonts.add(notice.message)
            lines.append(notice.message + (f"({notice.count} か所)" if notice.count > 1 else ""))
        return list(dict.fromkeys(lines))

    # --- コピー ---

    def _start_copy(self, *, as_picture: bool) -> None:
        if self._busy or self._closed or not self._settle():
            return
        self._begin(COPY_TITLE)
        doc, page = self._window.document, self._window.current_page
        chosen = tuple(self._window.canvas_view.selected_ids)
        ids: Collection[Id] | None = chosen or None
        graphs = [i for i in page.items if isinstance(i, Graph) and not i.hidden and (ids is None or i.id in ids)]
        if not any(not i.hidden and (ids is None or i.id in ids) for i in page.items):
            self._fail(NOTHING_TO_COPY)
            return
        sizes = self._window.canvas_view.measure_page_text_sizes(page)
        what = f"選んだ {len(chosen)} 個" if chosen else "ページ全体"

        def send(got: dict[SvgKey, bytes], notices: tuple[tuple[str, str], ...]) -> None:
            svgs = {item: data for (item, _shapes), data in got.items()}
            previews = self._previews(doc, graphs) if as_picture else None
            if self._wait is None:
                self._wait = self.open_wait(self._title, SENDING, self._cancelled)
            self._wait.tell(SENDING, can_cancel=False)
            self._work(
                lambda: self.copy_page(page, svgs, ids, as_picture=as_picture, previews=previews, text_sizes=sizes),
                lambda outcome: self._copied(outcome, notices, what, as_picture),
            )

        self._collect(doc, [(g, as_picture) for g in graphs], send)

    def _copied(self, outcome: Any, drawn: Sequence[tuple[str, str]], what: str, as_picture: bool) -> None:
        self._close_wait()
        way = "図" if as_picture else "直せる図形"
        summary = f"{what}を「{way}」でコピーしました。スライドで Ctrl+V を押してください。"
        details = [f"「{s.name}」は入れられませんでした。{s.reason}" for s in outcome.skipped]
        details += [f"「{name}」: {text}" for name, text in drawn]
        details += self._lines(outcome.notices)
        if outcome.skipped:
            summary = f"入れられなかったものがあります。ほかの {outcome.count} 個はコピーしました。"
        if details:
            self.show_report(COPY_TITLE, summary, details)
        else:
            self._window.show_toast(summary)
        self._end(True)

    # --- 入れ替え ---

    def _ask_targets(self, page: Page, chosen: set[Id], search: Search) -> None:
        from folica.powerpoint.slide_graphs import EDITS_ARE_LOST, LOOKS_ARE_LOST

        self._close_wait()
        names = {i.id: i.name for i in page.items if isinstance(i, Graph)}
        prefer = chosen & {f.graph_id for f in search.found}
        common = (EDITS_ARE_LOST, LOOKS_ARE_LOST)
        rows = [
            TargetRow(
                f"スライド {f.slide_number} ・ {names.get(f.graph_id) or 'グラフ'}",
                (
                    f"{f.deck_name}、{f.w:.0f} × {f.h:.0f} mm、{'図' if f.as_picture else '直せる図形'}",
                    *(w for w in f.warnings if w not in common),
                ),
                f.blocked,
                not prefer or f.graph_id in prefer,
            )
            for f in search.found
        ]
        shared = [text for text in common if any(text in f.warnings for f in search.found)]
        picked = self.choose_targets(rows, (*shared, *search.notices, UNDO_NOTE))
        if self._closed:
            return
        targets = tuple(search.found[i] for i in picked or () if search.found[i].blocked is None)
        if not targets or not self._settle():
            self._end(False)
            return
        # 選んでいる間に Graphica で保存されたものも使う
        doc = self._window.document
        fresh = next((p for p in doc.pages if p.id == page.id), None)
        if fresh is None:
            self._fail("ページがなくなったので、入れ替えませんでした。")
            return
        wanted = {(t.graph_id, t.as_picture) for t in targets}
        graphs = {i.id: i for i in fresh.items if isinstance(i, Graph) and not i.hidden}
        pairs = [(graphs[item], shapes) for item, shapes in sorted(wanted) if item in graphs]
        self._collect(doc, pairs, lambda got, notices: self._send_swap(doc, fresh, targets, got, notices))

    def _send_swap(
        self, doc: Document, page: Page, targets: Sequence[Found],
        got: Mapping[SvgKey, bytes], drawn: Sequence[tuple[str, str]],
    ) -> None:
        previews = self._previews(doc, (i for i in page.items if isinstance(i, Graph) and not i.hidden))
        if self._wait is None:
            self._wait = self.open_wait(self._title, SWAPPING, self._cancelled)
        self._wait.tell(SWAPPING, can_cancel=False)

        def work() -> list[Swapped]:
            # SVG は1つのグラフに1つしか渡せないので、「直せる図形」と「図」を分ける
            results = []
            for as_picture in (False, True):
                some = [t for t in targets if t.as_picture == as_picture]
                if some:
                    svgs = {item: data for (item, shapes), data in got.items() if shapes == as_picture}
                    results.append(self.replace_graphs(page, svgs, some, previews=previews))
            return results

        self._work(work, lambda results: self._swapped(results, drawn))

    def _swapped(self, results: Sequence[Swapped], drawn: Sequence[tuple[str, str]]) -> None:
        self._close_wait()
        done = sum(len(r.done) for r in results)
        failed = [f for r in results for f in r.failed]
        summary = f"{done} 個のグラフを入れ替えました。{UNDO_NOTE}" if done else "グラフを入れ替えられませんでした。"
        if done and failed:
            summary = f"{done} 個を入れ替え、{len(failed)} 個は入れ替えられませんでした。{UNDO_NOTE}"
        details = [f"スライド {f.target.slide_number}({f.target.deck_name}): {f.reason}" for f in failed]
        if done:
            details += [f"「{name}」: {text}" for name, text in drawn]
        details += self._lines(n for r in results for n in r.notices)
        self.show_report(SWAP_TITLE, summary, details)
        self._end(done > 0)
