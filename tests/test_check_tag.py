"""The release tag must match the package (scripts/check_tag.py)."""

import importlib.util
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parent.parent / "scripts" / "check_tag.py"
_SPEC = importlib.util.spec_from_file_location("check_tag", _PATH)
check_tag = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(check_tag)

PYPROJECT = '[project]\nversion = "1.2.3"\n'
CHANGELOG = "# Changelog\n\n## [1.2.3] - 2026-12-23\n\n## [1.2.2] - 2026-12-01\n"


def test_matching_tag():
    assert check_tag.problems("v1.2.3", PYPROJECT, CHANGELOG) == []


@pytest.mark.parametrize("tag", ["1.2.3", "v1.2.2", "v1.2.30", "v1.2", "main"])
def test_other_tag(tag):
    (problem,) = check_tag.problems(tag, PYPROJECT, CHANGELOG)
    assert "package version is 1.2.3" in problem


@pytest.mark.parametrize(
    "changelog",
    ["", "## [1.2.3] - Unreleased\n", "## [1x2x3] - 2026-12-23\n"],
)
def test_changelog_without_a_dated_section(changelog):
    (problem,) = check_tag.problems("v1.2.3", PYPROJECT, changelog)
    assert "no dated section for 1.2.3" in problem
