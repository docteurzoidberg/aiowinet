"""The profile tables of the README are generated from the profiles."""

from pathlib import Path

import pytest

from aiowinet.listing import (
    README_END,
    README_START,
    catalog,
    format_markdown,
    replace_readme_block,
)

README = Path(__file__).resolve().parent.parent / "README.md"


def test_readme_profile_tables_are_up_to_date():
    text = README.read_text(encoding="utf-8")
    assert text.count(README_START) == 1
    assert text.count(README_END) == 1
    expected = replace_readme_block(text, format_markdown(catalog()))
    assert text == expected, (
        "The profile tables of README.md are out of date:"
        " run python scripts/update_readme.py"
    )


def test_every_profile_has_a_row_in_both_tables():
    block = format_markdown(catalog())
    for dialect in catalog()["dialects"]:
        for profile in dialect["profiles"]:
            assert block.count(f"| `{profile['name']}` |") == 2


def test_replacing_the_block_keeps_the_rest():
    text = f"before\n{README_START}\nold\n{README_END}\nafter\n"
    assert replace_readme_block(text, "NEW\n") == "before\nNEW\nafter\n"


def test_missing_markers_are_an_error():
    with pytest.raises(ValueError):
        replace_readme_block("no markers here", "NEW\n")
