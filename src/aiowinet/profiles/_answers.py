"""Helpers to recognise a board from a register answer."""

from collections.abc import Mapping


def params_register_ids(payload: Mapping[str, object]) -> frozenset[int]:
    rows = payload.get("params")
    if not isinstance(rows, list):
        return frozenset()
    return frozenset(
        row[0] for row in rows if isinstance(row, list) and row and type(row[0]) is int
    )
