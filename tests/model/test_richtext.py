"""文字の足し引きと書式。"""

from __future__ import annotations

import pytest

from folica.model.document import Document, Page, RichText, Run, Text
from folica.model.richtext import (
    clamp_position,
    clean_input,
    delete_range,
    end_position,
    insert_text,
    is_blank,
    normalize,
    plain_text,
    position_after,
    range_style,
    set_script,
    split_paragraph,
    style_at,
    toggle_bold,
    toggle_italic,
    toggle_script,
)
from folica.model.storage import load_document, save_document


def _rich(*paragraphs: tuple[Run, ...]) -> RichText:
    return RichText(paragraphs, "Arial", 8.0, "#111111")


CM = _rich((Run("cm"), Run("−1", "super")))


def test_typed_superscript_survives_saving(tmp_path) -> None:
    rich = insert_text(_rich(()), (0, 0), "cm")
    rich = insert_text(rich, (0, 2), "−1", Run("", "super"))
    assert rich == CM
    page = Page("p", "論文用", 180.0, 100.0, items=(Text("t", "文字", 3.0, 4.0, rich),))
    path = tmp_path / "図.folica"
    save_document(Document((page,)), path)
    assert load_document(path) == Document((page,))


def test_only_the_chosen_part_becomes_superscript() -> None:
    rich = _rich((Run("cm−1です"),))
    raised = set_script(rich, (0, 2), (0, 4), "super")
    assert raised.paragraphs == ((Run("cm"), Run("−1", "super"), Run("です")),)
    assert rich.paragraphs == ((Run("cm−1です"),),)  # 元は変わらない
    assert set_script(raised, (0, 4), (0, 2), "normal") == rich  # 逆向きの範囲でも同じ


def test_typing_inside_superscript_stays_superscript() -> None:
    assert insert_text(CM, (0, 3), "2").paragraphs == ((Run("cm"), Run("−21", "super")),)
    assert insert_text(CM, (0, 4), "2").paragraphs == ((Run("cm"), Run("−12", "super")),)
    assert insert_text(CM, (0, 2), "2").paragraphs == ((Run("cm2"), Run("−1", "super")),)
    assert insert_text(CM, (0, 4), "x", Run("")).paragraphs == ((Run("cm"), Run("−1", "super"), Run("x")),)


def test_paragraphs_split_and_join() -> None:
    split = split_paragraph(CM, (0, 3))
    assert split.paragraphs == ((Run("cm"), Run("−", "super")), (Run("1", "super"),))
    assert delete_range(split, (0, 3), (1, 0)) == CM
    assert split_paragraph(CM, (0, 0)).paragraphs == ((), CM.paragraphs[0])
    assert split_paragraph(CM, (0, 4)).paragraphs == (CM.paragraphs[0], ())


def test_insert_text_with_line_breaks() -> None:
    rich = insert_text(_rich((Run("ab"),)), (0, 1), "1\n\n2")
    assert plain_text(rich) == "a1\n\n2b"
    assert rich.paragraphs[1] == ()
    assert position_after((0, 1), "1\n\n2") == (2, 1)
    assert position_after((3, 1), "xy") == (3, 3)


def test_delete_across_paragraphs() -> None:
    rich = _rich((Run("abc"),), (), (Run("def", bold=True),))
    assert delete_range(rich, (0, 1), (2, 2)).paragraphs == ((Run("a"), Run("f", bold=True)),)
    assert delete_range(rich, (0, 0), end_position(rich)).paragraphs == ((),)
    assert delete_range(rich, (0, 1), (0, 1)) == rich


def test_normalize_merges_neighbours_and_keeps_empty_paragraphs() -> None:
    rich = _rich((Run("a"), Run(""), Run("b"), Run("c", italic=True)), (), (Run(""),))
    assert normalize(rich).paragraphs == ((Run("ab"), Run("c", italic=True)), (), ())
    assert normalize(_rich()).paragraphs == ((),)


@pytest.mark.parametrize(("toggle", "name"), [(toggle_bold, "bold"), (toggle_italic, "italic")])
def test_toggle_turns_on_when_mixed_and_off_when_all_on(toggle, name: str) -> None:
    rich = _rich((Run("ab"), Run("cd", **{name: True})), (Run("ef"),))
    on = toggle(rich, (0, 1), (1, 1))
    assert on.paragraphs == ((Run("a"), Run("bcd", **{name: True})), (Run("e", **{name: True}), Run("f")))
    off = toggle(on, (0, 1), (1, 1))
    assert off.paragraphs == ((Run("abcd"),), (Run("ef"),))


def test_toggle_script_switches_and_returns() -> None:
    rich = _rich((Run("EC"),))
    sub = toggle_script(rich, (0, 1), (0, 2), "sub")
    assert sub.paragraphs == ((Run("E"), Run("C", "sub")),)
    assert toggle_script(sub, (0, 1), (0, 2), "super").paragraphs == ((Run("E"), Run("C", "super")),)
    assert toggle_script(sub, (0, 1), (0, 2), "sub") == rich


def test_styles_for_typing_and_buttons() -> None:
    assert style_at(CM, (0, 2)) == Run("")
    assert style_at(CM, (0, 3)) == style_at(CM, (0, 4)) == Run("", "super")
    assert style_at(_rich((Run("a", bold=True),)), (0, 0)) == Run("", bold=True)
    assert style_at(_rich(()), (0, 0)) is None
    assert range_style(CM, (0, 2), (0, 4)) == Run("", "super")
    assert range_style(CM, (0, 0), (0, 4)) == Run("")
    assert range_style(CM, (0, 1), (0, 1)) is None


def test_plain_text_ranges_and_blank() -> None:
    rich = _rich((Run("abc"),), (Run("de"),), (Run("f"),))
    assert plain_text(rich) == "abc\nde\nf"
    assert plain_text(rich, (2, 1), (0, 2)) == "c\nde\nf"
    assert plain_text(rich, (1, 0), (1, 1)) == "d"
    assert is_blank(_rich()) and is_blank(_rich((Run(" "),), ())) and not is_blank(rich)


def test_positions_outside_are_pulled_back() -> None:
    assert clamp_position(CM, (0, 99)) == clamp_position(CM, (5, 0)) == (0, 4)
    assert clamp_position(CM, (-1, 3)) == (0, 0)


def test_clean_input_keeps_only_what_can_be_drawn() -> None:
    assert clean_input("a\r\nb\rc\td\x00\x1b\ud83de") == "a\nb\nc de"
    assert clean_input("𝛼e\u0301") == "𝛼e\u0301"
