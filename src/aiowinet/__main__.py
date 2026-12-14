"""Command line: ``python -m aiowinet report HOST``."""

import sys

from .report import main

_USAGE = "usage: python -m aiowinet report HOST [-o FILE] [--categories 0-12]"


def run() -> int:
    if len(sys.argv) < 2 or sys.argv[1] != "report":
        print(_USAGE, file=sys.stderr)
        return 2
    return main(sys.argv[2:])


if __name__ == "__main__":
    sys.exit(run())
