"""Helpers to recognise a board from a register answer."""

from collections.abc import Mapping


def _register_ids(payload: Mapping[str, object], key: str) -> frozenset[int]:
    rows = payload.get(key)
    if not isinstance(rows, list):
        return frozenset()
    return frozenset(
        row[0] for row in rows if isinstance(row, list) and row and type(row[0]) is int
    )


def params_register_ids(payload: Mapping[str, object]) -> frozenset[int]:
    """Numbers of the registers of a "params" answer."""
    return _register_ids(payload, "params")


def registers_register_ids(payload: Mapping[str, object]) -> frozenset[int]:
    """Numbers of the registers of a "registers" answer."""
    return _register_ids(payload, "registers")
