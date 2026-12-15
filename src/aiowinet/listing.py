"""List the dialects and profiles this version knows (``python -m aiowinet profiles``).

For each dialect, its profiles: whether a real stove confirmed the map,
whether the library writes to the board, and the stoves seen answering that
way (candidates, not a promise). Nothing is sent to any module.
"""

import argparse
import json
import sys
from collections.abc import Sequence
from typing import Any

from ._profile import Profile
from .dialects import DIALECTS, PLANNED_DIALECTS


def _profile_entry(profile: Profile) -> dict[str, Any]:
    return {
        "name": profile.name,
        "verified": not profile.experimental,
        "verified_on": profile.verified_on or None,
        "writable": profile.writable,
        "stoves": list(profile.stoves),
    }


def catalog() -> dict[str, Any]:
    """The dialects this version reads, with their profiles, in selection order."""
    return {
        "dialects": [
            {
                "name": dialect.name,
                "profiles": [_profile_entry(p) for p in dialect.profiles],
            }
            for dialect in DIALECTS.values()
        ],
        "planned_dialects": [dialect.name for dialect in PLANNED_DIALECTS],
    }


def format_catalog(data: dict[str, Any]) -> str:
    """The catalog as plain text, one block per dialect."""
    lines: list[str] = []
    for dialect in data["dialects"]:
        if lines:
            lines.append("")
        lines.append(f'Dialect "{dialect["name"]}"')
        width = max(len(p["name"]) for p in dialect["profiles"])
        indent = " " * (width + 4)
        for profile in dialect["profiles"]:
            if profile["verified"]:
                status = f"verified on {profile['verified_on']}"
            else:
                status = "experimental"
            if not profile["writable"]:
                status += ", read only"
            lines.append(f"  {profile['name']:<{width}}  {status}")
            stoves = (
                ", ".join(profile["stoves"]) or "any board no other profile recognises"
            )
            lines.append(f"{indent}stoves: {stoves}")
    if data["planned_dialects"]:
        lines.append("")
        planned = ", ".join(data["planned_dialects"])
        lines.append(f"Recognised, not supported yet: {planned}")
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m aiowinet profiles",
        description=(
            "List the dialects and profiles this version knows, with the stoves"
            " seen answering the way each profile reads. Nothing is sent to any"
            " module."
        ),
    )
    parser.add_argument("--json", action="store_true", help="write JSON instead")
    args = parser.parse_args(argv)
    data = catalog()
    if args.json:
        sys.stdout.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    else:
        sys.stdout.write(format_catalog(data))
    return 0
