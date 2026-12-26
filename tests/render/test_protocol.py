from __future__ import annotations

import json

import pytest

from folica.render.protocol import Hello, ProtocolError, Rendered, WorkerError, notice_for, parse_line, reason_for, render_line


def test_render_line_is_one_line_and_leaves_out_unset_fonts() -> None:
    line = render_line(3, "C:/図/a.gra", (85.0, 60.0), {"png": "C:/a.png"}, dpi=300, font_pt=None, font=None)
    assert line.endswith(b"\n") and line.count(b"\n") == 1
    job = json.loads(line)
    assert job["project"] == "C:/図/a.gra" and job["size_mm"] == [85.0, 60.0] and "font" not in job and "font_pt" not in job
    assert json.loads(render_line(3, "a", (1.0, 1.0), {}, dpi=300, font_pt=8.0, font="Arial"))["font_pt"] == 8.0


def test_parse_known_messages_and_ignore_unknown() -> None:
    hello = b'{"type": "hello", "protocol": [1, 9], "token": "t", "features": ["a", 3], "later": {}}'
    assert parse_line(hello) == Hello(1, "t", frozenset({"a"}))
    assert parse_line(b'{"type": "rendered", "id": 2, "output": "png", "size_mm": [8, 6], "frames_mm": [[1, 2, 3, 4]]}') == Rendered(
        2, "png", (8.0, 6.0), ((1.0, 2.0, 3.0, 4.0),))
    warned = b'{"type": "rendered", "id": 2, "output": "png", "size_mm": [8, 6], "frames_mm": [], "warnings": [{"code": "x"}, 3, {}]}'
    assert parse_line(warned).warnings == ("x",)
    assert parse_line(b'{"type": "error", "id": 2, "code": "x"}') == WorkerError(2, "x")
    assert parse_line(b'{"type": "tomorrow"}') is None


@pytest.mark.parametrize("line", [
    b"", b"[]", b"\xff", b"[" * 100_000, b'{"type": "hello", "protocol": [], "token": "t"}',
    b'{"type": "hello", "protocol": [true], "token": "t"}',
    b'{"type": "hello", "protocol": [1, 0]}',
    b'{"type": "rendered", "id": 1, "output": "png", "size_mm": [NaN, 6], "frames_mm": []}',
    b'{"type": "rendered", "id": 1, "output": "png", "size_mm": [8, 6], "frames_mm": [[1, 2, 3]]}',
    b'{"type": "rendered", "id": 1, "output": "png", "size_mm": [8, 6]}',
    b'{"type": "error", "id": "1", "code": "x"}',
])
def test_broken_messages_are_refused(line: bytes) -> None:
    with pytest.raises(ProtocolError):
        parse_line(line)


def test_unknown_error_code_still_has_a_reason() -> None:
    assert "プラグイン" in reason_for("plugin_missing")
    assert "描けませんでした" in reason_for("something_new")


def test_notices_are_told_once_and_unknown_ones_are_not_hidden() -> None:
    assert notice_for(()) is None
    assert "□" in notice_for(("glyph_missing",))
    assert notice_for(("new", "newer")).count("Graphica から知らせがあります") == 1


def test_svg_asks_for_real_text_and_leaves_the_cutting_to_folica() -> None:
    options = dict(dpi=300, font_pt=None, font=None)
    line = json.loads(render_line(1, "a.gra", (10.0, 10.0), {"svg": "a.svg"}, **options))
    assert line["svg_text_as_path"] is False and line["crop_outside_frame"] is False
    assert json.loads(render_line(1, "a.gra", (10.0, 10.0), {"svg": "a.svg"}, svg_as_shapes=True, **options))["svg_text_as_path"] is True
    assert "svg_text_as_path" not in json.loads(render_line(1, "a.gra", (10.0, 10.0), {"png": "a.png"}, **options))
