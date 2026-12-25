"""render/ の型(frozen)・FakeRenderer(300 dpi・枠式・上限・非同期)・依存境界を検証する。"""

from __future__ import annotations

import ast
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtGui import QImage

from folica.model.document import Project
from folica.model.geometry import PT_TO_MM
from folica.render.base import GraphRenderer, RenderRequest, RenderResult
from folica.render.fake import (
    FAKE_RENDER_DPI,
    MAX_IMAGE_SIDE_PX,
    FakeRenderer,
    compute_image_pixel_size,
    fake_graph_frame,
    render_fake_graph,
)

ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = ROOT / "src" / "folica"


def _make_request(
    *,
    item_id: str = "g1",
    project_id: str = "j1",
    width: float = 80.0,
    height: float = 58.0,
    font_pt: float | None = 8.0,
    font: str | None = "Arial",
) -> RenderRequest:
    proj = Project(id=project_id, file_name="sample.gra", data=b"fake-gra-data")
    return RenderRequest(item_id=item_id, project=proj, width=width, height=height, font_pt=font_pt, font=font)


def test_render_request_and_result_are_frozen() -> None:
    req = _make_request()
    res = RenderResult(request=req, image=b"png", pdf=None, frames=((10.0, 2.0, 60.0, 45.0),))
    with pytest.raises(FrozenInstanceError):
        req.width = 90.0  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        res.image = b"other"  # type: ignore[misc]


def test_fake_graph_frame_matches_dev_plan_formula() -> None:
    u8 = 8.0 * PT_TO_MM
    f8 = fake_graph_frame(80.0, 60.0, None)
    assert f8 == pytest.approx((4.3 * u8, 0.8 * u8, 80.0 - 5.1 * u8, 60.0 - 4.2 * u8))

    u12 = 12.0 * PT_TO_MM
    f12 = fake_graph_frame(100.0, 80.0, 12.0)
    assert f12 == pytest.approx((4.3 * u12, 0.8 * u12, 100.0 - 5.1 * u12, 80.0 - 4.2 * u12))

    # 極端に小さいサイズでも枠が正の大きさを保ち外側に収まる
    fx, fy, fw, fh = fake_graph_frame(4.0, 4.0, 12.0)
    assert fw > 0.0 and fh > 0.0
    assert 0.0 <= fx and fx + fw <= 4.0 + 1e-9
    assert 0.0 <= fy and fy + fh <= 4.0 + 1e-9


def test_render_fake_graph_png_300dpi_distinct_colors_and_size_cap(qapp) -> None:
    req_a = _make_request(project_id="proj_a", width=80.0, height=58.0, font_pt=8.0)
    req_b = _make_request(project_id="proj_b", width=80.0, height=58.0, font_pt=8.0)
    res_a = render_fake_graph(req_a)
    res_b = render_fake_graph(req_b)

    assert res_a.request == req_a
    assert res_a.pdf is None
    assert len(res_a.frames) == 1
    assert res_a.frames[0] == fake_graph_frame(80.0, 58.0, 8.0)

    img_a = QImage()
    assert img_a.loadFromData(res_a.image, "PNG") and not img_a.isNull()
    # 300 dpi で拡大してもぼけない画素数を持つ
    exp_w, exp_h, exp_dpi = compute_image_pixel_size(80.0, 58.0)
    assert (img_a.width(), img_a.height()) == (exp_w, exp_h)
    assert exp_dpi == pytest.approx(FAKE_RENDER_DPI)
    assert img_a.width() == round(80.0 * 300.0 / 25.4)
    assert img_a.dotsPerMeterX() == pytest.approx(round(300.0 / 0.0254), abs=2)

    # project.id が違えば絵の内容(色・位相)も違う
    assert res_a.image != res_b.image

    # 極端に大きなグラフ(5000×2500 mm)は長辺上限 MAX_IMAGE_SIDE_PX 以内に比を保って抑える
    cap_w, cap_h, cap_dpi = compute_image_pixel_size(5000.0, 2500.0)
    assert cap_w == MAX_IMAGE_SIDE_PX
    assert cap_h == MAX_IMAGE_SIDE_PX // 2
    assert cap_dpi < FAKE_RENDER_DPI


def test_fake_renderer_returns_immediately_and_emits_async_and_failed(qapp) -> None:
    renderer = FakeRenderer(delay_ms=10)
    assert isinstance(renderer, GraphRenderer)
    received: list[RenderResult] = []
    failed: list[tuple[RenderRequest, str]] = []

    loop = QEventLoop()
    timeout = QTimer()
    timeout.setSingleShot(True)
    timeout.timeout.connect(loop.quit)

    def _on_rendered(res: RenderResult) -> None:
        received.append(res)
        loop.quit()

    def _on_failed(req: RenderRequest, reason: str) -> None:
        failed.append((req, reason))
        loop.quit()

    renderer.rendered.connect(_on_rendered)
    renderer.failed.connect(_on_failed)

    req = _make_request()
    renderer.request(req)
    # すぐ戻る(この時点ではまだ届いていない)
    assert received == []
    timeout.start(2000)
    loop.exec()
    timeout.stop()

    assert len(received) == 1
    assert received[0].request == req
    assert received[0].image.startswith(b"\x89PNG")

    # 不正なサイズ(幅 0)は failed を返す
    bad_req = _make_request(item_id="bad", width=0.0, height=50.0)
    renderer.request(bad_req)
    timeout.start(2000)
    loop.exec()
    timeout.stop()
    assert len(failed) == 1
    assert failed[0][0] == bad_req
    assert failed[0][1]


def test_fake_renderer_replaces_cancels_and_can_be_deleted_while_waiting(qapp) -> None:
    """同じグラフの頼みは新しいほうだけ返す。待っている途中や返した直後に消しても、落ちない。"""

    def pump(ms: int) -> None:
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    renderer = FakeRenderer(delay_ms=5)
    widths: list[float] = []
    renderer.rendered.connect(lambda res: widths.append(res.request.width))
    renderer.request(_make_request(width=40.0))
    renderer.request(_make_request(width=50.0))
    renderer.request(_make_request(item_id="g2", width=60.0))
    pump(200)
    assert sorted(widths) == [50.0, 60.0]

    renderer.request(_make_request(width=70.0))
    renderer.cancel_all()
    pump(60)
    assert sorted(widths) == [50.0, 60.0]

    renderer.request(_make_request(width=80.0))
    del renderer
    pump(60)
    assert sorted(widths) == [50.0, 60.0]


def test_only_main_window_imports_fake_renderer() -> None:
    """render/ と ui/ の分け方: fake を読み込むのは main_window.py の 1 か所だけ。"""
    importers: list[str] = []
    for path in sorted(SRC_DIR.rglob("*.py")):
        if path.name == "fake.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        rel = path.relative_to(ROOT).as_posix()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "folica.render.fake" or alias.name.endswith(".fake"):
                        importers.append(rel)
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if mod == "folica.render.fake" or mod.endswith(".fake") or any(a.name == "FakeRenderer" for a in node.names):
                    importers.append(rel)
    assert sorted(set(importers)) == ["src/folica/ui/main_window.py"]
