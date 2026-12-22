"""Refuse a release tag that does not match the package.

    python scripts/check_tag.py v1.2.3

The tag must be ``v`` and the version of ``pyproject.toml``, and that version must
have a dated section in ``CHANGELOG.md``. A version published on PyPI can never
be replaced.
"""

import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def problems(tag: str, pyproject: str, changelog: str) -> list[str]:
    """What prevents this tag from being released."""
    version = tomllib.loads(pyproject)["project"]["version"]
    found = []
    if tag != f"v{version}":
        found.append(f"the tag is {tag}, the package version is {version}")
    dated = rf"^## \[{re.escape(version)}\] - \d{{4}}-\d\d-\d\d$"
    if not re.search(dated, changelog, re.MULTILINE):
        found.append(f"CHANGELOG.md has no dated section for {version}")
    return found


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: check_tag.py TAG", file=sys.stderr)
        return 2
    found = problems(
        argv[0],
        (ROOT / "pyproject.toml").read_text(encoding="utf-8"),
        (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"),
    )
    for problem in found:
        print(f"Not released: {problem}", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
