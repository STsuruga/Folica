"""描く役とのやりとり。本物のプロセスを起動して、落ちる・黙る・違う返事をする相手で確かめる。"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QTemporaryDir
from PySide6.QtNetwork import QLocalSocket

from folica.model.document import Project
from folica.render import graphica, worker_process
from folica.render.base import RenderRequest, SvgResult
from folica.render.graphica import GraphicaRenderer
from folica.render.locate import GraphicaUnavailable

WORKER = str(Path(__file__).with_name("pretend_worker.py"))


def _ask(order: str, item: str = "a", **extra) -> RenderRequest:
    values = {"width": 80.0, "height": 60.0, "font_pt": None, "font": None, **extra}
    return RenderRequest(item_id=item, project=Project(id="j", file_name="図.gra", data=order.encode()), **values)


class _Case:
    def __init__(self, app, log: Path, mode: str = "ok", **options) -> None:
        self.app, self.log = app, log
        self.renderer = GraphicaRenderer(lambda: [sys.executable, WORKER, mode, str(log)], **options)
        self.done: list[tuple[str, bytes]] = []
        self.failed: list[tuple[str, str]] = []
        self.results: list = []
        self.renderer.rendered.connect(lambda r: (self.done.append((r.request.item_id, r.image)), self.results.append(r)))
        self.renderer.failed.connect(lambda r, why: self.failed.append((r.item_id, why)))

    def wait(self, count: int, seconds: float = 20.0) -> None:
        self.until(lambda: len(self.done) + len(self.failed) >= count, seconds)

    def until(self, check, seconds: float = 20.0) -> None:
        end = time.monotonic() + seconds
        while not check():
            assert time.monotonic() < end, (self.done, self.failed, self.lines())
            self.app.processEvents()
            time.sleep(0.005)

    def lines(self) -> list[str]:
        return self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []

    def files(self) -> list[str]:
        folder = self.renderer._folder
        return [p.name for p in Path(folder.path()).iterdir()] if folder is not None else []


@pytest.fixture
def case(qapp, tmp_path):
    made: list[_Case] = []

    def make(mode: str = "ok", **options) -> _Case:
        made.append(_Case(qapp, tmp_path / f"log{len(made)}.txt", mode, **options))
        return made[-1]

    yield make
    for one in made:
        one.renderer.close()


def test_draws_with_one_running_worker_and_cleans_files(case) -> None:
    c = case()
    c.renderer.request(_ask("one", "a"))
    c.renderer.request(_ask("two", "b", width=50.5))
    assert not c.done, "頼んだらすぐ戻る"
    c.wait(2)
    c.renderer.request(_ask("three", "c"))
    c.wait(3)
    assert c.done == [("a", b"PNG one"), ("b", b"PNG two"), ("c", b"PNG three")]
    assert c.results[0].frames == ((1.0, 2.0, 30.0, 20.5),) and c.results[0].request == _ask("one", "a")
    sent = [f"job {name} [{width}, 60.0] 300 None None" for name, width in (("one", 80.0), ("two", 50.5), ("three", 80.0))]
    assert c.lines() == ["start", *sent]
    assert c.files() == []


def test_only_the_newest_request_of_a_graph_is_answered(case) -> None:
    c = case()
    c.renderer.request(_ask("slow"))
    c.until(lambda: any("slow" in line for line in c.lines()))
    for order in ("2", "3", "4"):
        c.renderer.request(_ask(order))
    c.wait(1)
    assert c.done == [("a", b"PNG 4")] and not c.failed
    assert len([line for line in c.lines() if line.startswith("job")]) == 2, "途中の頼みは描かない"


@pytest.mark.parametrize(("order", "words"), [
    ("error:plugin_missing", "プラグイン"), ("error:project_too_new", "新しい版"), ("error:new_code", "描けませんでした"),
    ("big", "もう少し大きく"), ("no-image", "読めませんでした"),
])
def test_one_failure_does_not_stop_the_next(case, order, words) -> None:
    c = case()
    c.renderer.request(_ask(order, "bad"))
    c.renderer.request(_ask("ok", "good"))
    c.wait(2)
    assert [i for i, _ in c.failed] == ["bad"] and words in c.failed[0][1]
    assert c.done == [("good", b"PNG ok")] and c.lines().count("start") == 1 and c.files() == []


def test_restarts_after_a_crash_and_draws_the_same_graph(case) -> None:
    c = case()
    c.renderer.request(_ask("crash-once", "a"))
    c.renderer.request(_ask("ok", "b"))
    c.wait(2)
    assert c.done == [("a", b"PNG crash-once"), ("b", b"PNG ok")] and not c.failed and c.lines().count("start") == 2


@pytest.mark.parametrize("order", ["crash", "garbage"])
def test_a_graph_that_always_breaks_the_worker_is_given_up(case, order) -> None:
    c = case()
    c.renderer.request(_ask(order, "bad"))
    c.renderer.request(_ask("ok", "good"))
    c.wait(2)
    assert [i for i, _ in c.failed] == ["bad"] and c.done == [("good", b"PNG ok")]
    assert len([line for line in c.lines() if order in line]) == graphica.MAX_TRIES


def test_a_worker_that_hangs_is_stopped(case) -> None:
    c = case(job_timeout_ms=1500)
    c.renderer.request(_ask("hang", "bad"))
    c.renderer.request(_ask("ok", "good"))
    c.wait(2)
    assert c.failed == [("bad", graphica.TOO_SLOW)] and c.done == [("good", b"PNG ok")]


@pytest.mark.parametrize(("mode", "reason"), [
    ("old", worker_process.GRAPHICA_OLD), ("new", worker_process.FOLICA_OLD), ("quit", worker_process.NOT_ANSWERED),
    ("silent", worker_process.NOT_ANSWERED), ("stranger", worker_process.NOT_ANSWERED),
])
def test_workers_that_cannot_be_used(case, mode, reason) -> None:
    c = case(mode, start_timeout_ms=2500)
    c.renderer.request(_ask("x", "a"))
    c.renderer.request(_ask("x", "b"))
    c.wait(2)
    assert c.failed == [("a", reason), ("b", reason)] and not c.done
    assert not any(line.startswith("job") for line in c.lines()), "合わない相手に、データの場所を渡さない"
    assert c.lines().count("start") == 1, "何度も起動し続けない"


def test_missing_program_fails_and_the_next_request_tries_again(case, tmp_path) -> None:
    c = case()
    good, c.renderer._find = c.renderer._find, lambda: (str(tmp_path / "no.exe"),)
    c.renderer.request(_ask("ok"))
    c.wait(1)
    assert c.failed == [("a", worker_process.NOT_STARTED)]
    c.renderer._find = good
    c.renderer.request(_ask("ok"))
    c.wait(2)
    assert c.done == [("a", b"PNG ok")]


def test_font_is_refused_when_the_worker_cannot_change_it(case) -> None:
    c = case()
    c.renderer.request(_ask("x", "a", font_pt=8.0))
    c.renderer.request(_ask("x", "b", font="Arial"))
    c.wait(2)
    assert c.failed == [("a", graphica.NO_FONT), ("b", graphica.NO_FONT)]
    d = case("font")
    d.renderer.request(_ask("x", "a", font_pt=8.0, font="Arial"))
    d.wait(1)
    assert d.done and "job x [80.0, 60.0] 300 8.0 Arial" in d.lines()


def test_close_stops_the_worker_and_removes_the_data(case, qapp) -> None:
    c = case()
    c.renderer.request(_ask("hang"))
    c.until(lambda: any("hang" in line for line in c.lines()))
    folder = Path(c.renderer._folder.path())
    process = c.renderer._worker._process
    assert folder.exists() and c.renderer.worker_process_id
    c.renderer.close()
    assert process.processId() == 0 and not folder.exists()
    c.renderer.request(_ask("ok"))
    for _ in range(20):
        qapp.processEvents()
        time.sleep(0.005)
    assert not c.done and not c.failed


def test_worker_ends_by_itself_when_the_line_is_cut(case) -> None:
    c = case()
    c.renderer.request(_ask("ok"))
    c.wait(1)
    c.renderer._worker._process.blockSignals(True)
    c.renderer._worker._socket.blockSignals(True)
    c.renderer._worker._socket.abort()
    c.until(lambda: "end" in c.lines(), 5.0)


def test_strangers_are_cut_while_waiting_for_the_worker(case, qapp) -> None:
    c = case("silent", start_timeout_ms=4000)
    c.renderer.request(_ask("secret"))
    c.until(lambda: c.renderer._worker is not None and c.renderer._worker._server.isListening())
    stranger = QLocalSocket()
    stranger.connectToServer(c.renderer._worker._server.serverName())
    assert stranger.waitForConnected(1000)
    stranger.write(b'{"type": "hello", "protocol": [1, 0], "token": "guess", "features": []}\n')
    stranger.flush()
    c.until(lambda: stranger.state() == QLocalSocket.LocalSocketState.UnconnectedState, 5.0)
    assert bytes(stranger.readAll()) == b"" and not c.failed


def test_no_room_for_the_work_file(case, monkeypatch) -> None:
    c = case()
    c.renderer.request(_ask("ok"))
    c.wait(1)
    monkeypatch.setattr(QTemporaryDir, "path", lambda self: "Z:/無い場所")
    c.renderer.request(_ask("ok", "b"))
    c.wait(2)
    monkeypatch.undo()
    assert c.failed == [("b", graphica.NO_WORK_FILE)]


def test_unavailable_graphica_is_told_once_and_works_after_installing(case) -> None:
    c = case()
    told: list[str] = []
    c.renderer.unavailable.connect(told.append)
    good = c.renderer._find

    def missing():
        raise GraphicaUnavailable("ありません")

    c.renderer._find = missing
    c.renderer.request(_ask("ok", "a"))
    c.wait(1)
    c.renderer.request(_ask("ok", "b"))
    c.wait(2)
    assert c.failed == [("a", "ありません"), ("b", "ありません")] and told == ["ありません"]
    c.renderer._find = good
    c.renderer.request(_ask("ok", "c"))
    c.wait(3)
    assert c.done == [("c", b"PNG ok")]


def test_warnings_become_a_notice(case) -> None:
    c = case()
    c.renderer.request(_ask("ok", "a"))
    c.renderer.request(_ask("warn", "b"))
    c.wait(2)
    assert c.results[0].notice is None and "□" in c.results[1].notice


def test_only_very_large_graphs_are_drawn_coarser() -> None:
    assert graphica.render_dpi(338.7, 190.5) == 300
    assert graphica.render_dpi(5000.0, 10.0) * 5000.0 / 25.4 <= graphica.MAX_SIDE_PX


def test_pdf_is_made_after_all_pictures_and_is_dropped_by_a_new_request(case) -> None:
    c = case()
    pdfs: list[tuple[str, bytes]] = []
    c.renderer.pdf_ready.connect(lambda r, data: pdfs.append((r.project.data.decode(), data)))
    c.renderer.request_pdf(_ask("one", "a"))
    c.renderer.request_pdf(_ask("old", "b"))
    c.renderer.request(_ask("new", "b"))
    c.wait(1)
    c.until(lambda: pdfs)
    assert c.done == [("b", b"PNG new")] and pdfs == [("one", b"PNG one")]
    assert [line.split()[1] for line in c.lines() if line.startswith("job")] == ["new", "one"]


@pytest.mark.parametrize("order", ["crash", "error:render_failed"])
def test_a_failed_pdf_is_quiet_and_does_not_stop_the_rest(case, order) -> None:
    c = case()
    c.renderer.request(_ask("ok", "first"))
    c.wait(1)
    c.renderer.request_pdf(_ask(order, "bad"))
    c.until(lambda: any(order in line for line in c.lines()))
    c.renderer.request(_ask("ok", "good"))
    c.wait(2)
    assert not c.failed and c.done[-1] == ("good", b"PNG ok")


@pytest.mark.parametrize(("order", "words"), [
    ("error:plugin_missing", "プラグイン"),
    ("error:render_failed", "描けませんでした"),
    ("big", "もう少し大きく"),
    ("no-image", "PDF を読めませんでした"),
])
def test_pdf_failed_on_worker_error_wrong_size_and_missing_output(case, order, words) -> None:
    c = case()
    pdf_done: list[tuple[str, bytes]] = []
    pdf_failed: list[tuple[str, str]] = []
    c.renderer.pdf_ready.connect(lambda r, data: pdf_done.append((r.item_id, data)))
    c.renderer.pdf_failed.connect(lambda r, why: pdf_failed.append((r.item_id, why)))

    c.renderer.request_pdf(_ask(order, "bad"))
    c.renderer.request_pdf(_ask("ok", "good"))
    c.until(lambda: len(pdf_failed) >= 1 and len(pdf_done) >= 1)
    assert [i for i, _ in pdf_failed] == ["bad"] and words in pdf_failed[0][1]
    assert pdf_done == [("good", b"PNG ok")] and not c.failed and c.files() == []


def test_pdf_failed_on_crash_and_next_pdf_succeeds(case) -> None:
    c = case()
    pdf_done: list[tuple[str, bytes]] = []
    pdf_failed: list[tuple[str, str]] = []
    c.renderer.pdf_ready.connect(lambda r, data: pdf_done.append((r.item_id, data)))
    c.renderer.pdf_failed.connect(lambda r, why: pdf_failed.append((r.item_id, why)))

    c.renderer.request_pdf(_ask("crash", "bad"))
    c.renderer.request_pdf(_ask("ok", "good"))
    c.until(lambda: len(pdf_failed) >= 1 and len(pdf_done) >= 1)
    assert pdf_failed == [("bad", worker_process.STOPPED)]
    assert pdf_done == [("good", b"PNG ok")] and not c.failed


def test_pdf_failed_on_timeout(case) -> None:
    c = case(job_timeout_ms=1500)
    pdf_done: list[tuple[str, bytes]] = []
    pdf_failed: list[tuple[str, str]] = []
    c.renderer.pdf_ready.connect(lambda r, data: pdf_done.append((r.item_id, data)))
    c.renderer.pdf_failed.connect(lambda r, why: pdf_failed.append((r.item_id, why)))

    c.renderer.request_pdf(_ask("hang", "bad"))
    c.renderer.request_pdf(_ask("ok", "good"))
    c.until(lambda: len(pdf_failed) >= 1 and len(pdf_done) >= 1)
    assert pdf_failed == [("bad", graphica.TOO_SLOW)]
    assert pdf_done == [("good", b"PNG ok")] and not c.failed


def test_pdf_failed_when_graphica_unavailable_without_screen_notice(case) -> None:
    c = case()
    pdf_done: list[tuple[str, bytes]] = []
    pdf_failed: list[tuple[str, str]] = []
    told: list[str] = []
    c.renderer.pdf_ready.connect(lambda r, data: pdf_done.append((r.item_id, data)))
    c.renderer.pdf_failed.connect(lambda r, why: pdf_failed.append((r.item_id, why)))
    c.renderer.unavailable.connect(told.append)
    good = c.renderer._find

    def missing():
        raise GraphicaUnavailable("ありません")

    c.renderer._find = missing
    c.renderer.request_pdf(_ask("ok", "a"))
    c.renderer.request_pdf(_ask("ok", "b"))
    c.until(lambda: len(pdf_failed) == 2)
    assert pdf_failed == [("a", "ありません"), ("b", "ありません")]
    assert not c.failed and not told

    c.renderer._find = good
    c.renderer.request_pdf(_ask("ok", "c"))
    c.until(lambda: len(pdf_done) == 1)
    assert pdf_done == [("c", b"PNG ok")]


def test_pdf_failed_when_worker_incompatible_or_font_unsupported(case) -> None:
    old_case = case("old", start_timeout_ms=2500)
    old_failed: list[tuple[str, str]] = []
    old_case.renderer.pdf_failed.connect(lambda r, why: old_failed.append((r.item_id, why)))
    old_case.renderer.request_pdf(_ask("ok", "a"))
    old_case.until(lambda: len(old_failed) == 1)
    assert old_failed == [("a", worker_process.GRAPHICA_OLD)] and not old_case.failed

    font_case = case("ok")
    font_failed: list[tuple[str, str]] = []
    font_case.renderer.pdf_failed.connect(lambda r, why: font_failed.append((r.item_id, why)))
    font_case.renderer.request_pdf(_ask("ok", "a", font_pt=8.0))
    font_case.until(lambda: len(font_failed) == 1)
    assert font_failed == [("a", graphica.NO_FONT)] and not font_case.failed


def test_pdf_failed_when_replaced_or_interrupted_by_png(case) -> None:
    c = case()
    pdf_done: list[tuple[str, str]] = []
    pdf_failed: list[tuple[str, str, str]] = []
    c.renderer.pdf_ready.connect(lambda r, data: pdf_done.append((r.item_id, data.decode())))
    c.renderer.pdf_failed.connect(lambda r, why: pdf_failed.append((r.item_id, r.project.data.decode(), why)))

    # 待機中の PDF が新しい PDF に替わると、古い方に pdf_failed が送られる
    c.renderer.request_pdf(_ask("old", "a"))
    c.renderer.request_pdf(_ask("new", "a"))
    c.renderer.request_pdf(_ask("new", "a"))  # 同じ頼みの重複は失敗にしない
    assert pdf_failed == [("a", "old", graphica.PDF_REPLACED)]
    c.until(lambda: ("a", "PNG new") in pdf_done)

    # 実行中の PDF が新しい PDF に替わると、古い方にすぐ pdf_failed が送られる
    c.renderer.request_pdf(_ask("slow", "b"))
    c.until(lambda: any("job slow " in line for line in c.lines()))
    c.renderer.request_pdf(_ask("after", "b"))
    assert ("b", "slow", graphica.PDF_REPLACED) in pdf_failed
    c.until(lambda: ("b", "PNG after") in pdf_done)
    assert ("b", "PNG slow") not in pdf_done

    # 実行中の PDF に同じ要素の PNG が割り込むと、PDF にすぐ pdf_failed が送られる
    c.renderer.request_pdf(_ask("slow", "c"))
    c.until(lambda: sum(1 for line in c.lines() if "job slow " in line) >= 2)
    c.renderer.request(_ask("png_cut", "c"))
    assert ("c", "slow", graphica.PDF_REPLACED) in pdf_failed
    c.wait(1)
    assert c.done == [("c", b"PNG png_cut")] and ("c", "PNG slow") not in pdf_done


def test_pdf_requested_while_png_is_waiting_still_completes(case) -> None:
    c = case()
    pdf_done: list[tuple[str, bytes]] = []
    pdf_failed: list[tuple[str, str]] = []
    c.renderer.pdf_ready.connect(lambda r, data: pdf_done.append((r.item_id, data)))
    c.renderer.pdf_failed.connect(lambda r, why: pdf_failed.append((r.item_id, why)))

    req = _ask("ok", "a")
    c.renderer.request(req)
    c.renderer.request_pdf(req)
    c.wait(1)
    c.until(lambda: len(pdf_done) == 1)
    assert c.done == [("a", b"PNG ok")] and pdf_done == [("a", b"PNG ok")] and not pdf_failed


def test_asking_the_same_picture_again_keeps_the_waiting_pdf(case) -> None:
    c = case()
    pdfs: list[bytes] = []
    lost: list[str] = []
    c.renderer.pdf_ready.connect(lambda _r, data: pdfs.append(data))
    c.renderer.pdf_failed.connect(lambda _r, reason: lost.append(reason))
    c.renderer.request_pdf(_ask("one", "a"))
    c.renderer.request(_ask("one", "a"))
    c.wait(1)
    c.until(lambda: pdfs)
    assert pdfs == [b"PNG one"] and not lost


def _svgs(c: _Case) -> list[SvgResult]:
    got: list[SvgResult] = []
    c.renderer.svg_done.connect(got.append)
    return got


def test_svg_is_never_replaced_by_a_newer_picture(case) -> None:
    c = case()
    got = _svgs(c)
    c.renderer.request_svg(_ask("old", "a"), False)
    c.renderer.request_svg(_ask("old", "a"), True)
    c.renderer.request(_ask("new", "a"))
    c.until(lambda: len(got) == 2)
    assert c.done == [("a", b"PNG new")]
    assert [(r.data, r.as_shapes, r.reason) for r in got] == [(b"PNG old", False, ""), (b"PNG old", True, "")]
    assert c.files() == []


@pytest.mark.parametrize("order", ["crash", "error:render_failed", "big", "no-image"])
def test_a_failed_svg_always_answers_once(case, order) -> None:
    c = case()
    got = _svgs(c)
    c.renderer.request_svg(_ask(order, "a"), True)
    c.renderer.request_svg(_ask("ok", "a"), False)
    c.until(lambda: len(got) == 2)
    assert not got[0].data and got[0].reason and got[0].as_shapes and got[1].data == b"PNG ok"
    assert not c.failed and not c.done


def test_cancelled_svgs_do_not_answer(case) -> None:
    c = case()
    got = _svgs(c)
    c.renderer.request_svg(_ask("slow", "a"), False)
    c.renderer.request_svg(_ask("ok", "b"), False)
    c.until(lambda: any("slow" in line for line in c.lines()))
    c.renderer.cancel_svgs()
    c.renderer.request(_ask("ok", "c"))
    c.wait(1)
    assert not got
