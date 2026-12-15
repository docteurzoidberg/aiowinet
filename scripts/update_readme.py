"""Rewrite the generated profile tables of README.md from the profiles.

Usage, from the repository root: python scripts/update_readme.py
The block between the profile markers is replaced by the output of
``python -m aiowinet profiles --markdown``; the rest of the file is kept.
"""

from pathlib import Path

from aiowinet.listing import catalog, format_markdown, replace_readme_block

README = Path(__file__).resolve().parent.parent / "README.md"


def main() -> None:
    text = README.read_text(encoding="utf-8")
    updated = replace_readme_block(text, format_markdown(catalog()))
    if updated == text:
        print("README.md is up to date")
        return
    README.write_text(updated, encoding="utf-8")
    print("README.md updated")


if __name__ == "__main__":
    main()
