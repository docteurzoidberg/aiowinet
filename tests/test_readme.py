"""The profile tables of the README are generated from the profiles."""

import importlib.util
import re
from pathlib import Path

import pytest

from aiowinet.listing import (
    README_END,
    README_START,
    catalog,
    format_markdown,
    replace_readme_block,
)

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
_SPEC = importlib.util.spec_from_file_location(
    "update_readme", ROOT / "scripts" / "update_readme.py"
)
update_readme = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(update_readme)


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


def test_state_fields_are_up_to_date():
    text = README.read_text(encoding="utf-8")
    assert update_readme.updated(text) == text, (
        "The tables of README.md are out of date: run python scripts/update_readme.py"
    )


def test_a_field_without_a_description_is_an_error(monkeypatch):
    fields = dict(update_readme._FIELDS)
    del fields["low_pellets"]
    monkeypatch.setattr(update_readme, "_FIELDS", fields)
    with pytest.raises(ValueError, match="low_pellets"):
        update_readme.format_state_fields()


def test_links_work_outside_the_repository():
    """PyPI shows this file too: a relative link would lead nowhere there."""
    text = README.read_text(encoding="utf-8")
    targets = re.findall(r"\]\(([^)\s]+)\)", text)
    assert [t for t in targets if not t.startswith(("https://", "#"))] == []
    if not (ROOT / "src").is_dir():
        return  # the tests alone, against an installed package
    blob = "https://github.com/docteurzoidberg/aiowinet/"
    for target in targets:
        for kind in ("blob/main/", "tree/main/"):
            if target.startswith(blob + kind):
                assert (ROOT / target.removeprefix(blob + kind)).exists(), target
