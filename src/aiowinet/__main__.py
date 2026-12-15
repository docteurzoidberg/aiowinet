"""Command line: ``python -m aiowinet report`` and ``python -m aiowinet profiles``."""

import sys
from collections.abc import Callable, Sequence

from . import listing, report

_COMMANDS: dict[str, Callable[[Sequence[str] | None], int]] = {
    "report": report.main,
    "profiles": listing.main,
}
_USAGE = (
    "usage: python -m aiowinet report HOST [-o FILE] [--categories 0-12]\n"
    "       python -m aiowinet profiles [--json | --markdown]"
)


def run() -> int:
    if len(sys.argv) < 2 or sys.argv[1] not in _COMMANDS:
        print(_USAGE, file=sys.stderr)
        return 2
    return _COMMANDS[sys.argv[1]](sys.argv[2:])


if __name__ == "__main__":
    sys.exit(run())
