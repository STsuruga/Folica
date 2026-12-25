import sys

import pytest

from folica.powerpoint.fonts import FontBook, read_font_file

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows に付いている書体を使う")


@pytest.mark.parametrize(
    ("family", "baseline"),
    # 2026-12-26 に、本物の PowerPoint で 40 pt の「H」を画像にして測った、行の上端から基準線まで(文字の大きさに対する割合)
    [("Verdana", 0.994), ("Arial", 0.975), ("Times New Roman", 0.969), ("Segoe UI", 0.975), ("Cambria Math", 0.975), ("Consolas", 0.944)],
)
def test_baseline_is_where_powerpoint_puts_it(family, baseline):
    assert FontBook.of_this_pc().face(family).ascent == pytest.approx(baseline, abs=0.008)


def test_substitute_and_letters():
    book = FontBook.of_this_pc()
    assert book.choose(("DejaVu Sans", "Arial"), "a") == "Verdana"
    assert book.choose(("Arial",), "a") == "Arial"
    assert book.face("Verdana").has("α") and not book.face("Verdana").has("強")
    assert book.choose(("DejaVu Sans",), "強") != "Verdana"
    assert book.face("Verdana").width("0") == pytest.approx(0.636, abs=0.002)
    assert book.face("無い書体") is None


def test_greek_that_looks_like_another_letter_gets_a_clear_font():
    book = FontBook.of_this_pc()
    for char in "ανυιπ":
        assert book.choose(("DejaVu Sans",), char, italic=True) == "Segoe UI"
    assert book.choose(("DejaVu Sans",), "π") == "Segoe UI"
    assert book.choose(("DejaVu Sans",), "α") == "Verdana"
    assert book.choose(("DejaVu Sans",), "β", italic=True) == "Verdana"
    assert book.choose(("Verdana",), "α", italic=True) == "Verdana"  # ユーザーが選んだ書体は替えない


def test_broken_font_file_is_skipped(tmp_path):
    for i, data in enumerate((b"", b"ttcf", b"\0\1\0\0\0\xff" + b"x" * 40)):
        path = tmp_path / f"{i}.ttf"
        path.write_bytes(data)
        assert read_font_file(path) == []
