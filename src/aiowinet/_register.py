"""Dialect-independent register description and pure encoding helpers."""

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

from .exceptions import (
    PelletStoveReadOnlyError,
    PelletStoveResponseError,
    PelletStoveValueError,
)

Value = int | float | bool
Memory = Literal["ram", "eep", "param", "register"]


@dataclass(frozen=True)
class Register:
    name: str
    memory: Memory
    reg_id: int
    category: int = 2
    fmt: type[int] | type[float] | type[bool] = int
    read_only: bool = False
    minimum: int | None = None
    maximum: int | None = None
    scale: float = 1.0
    offset: int = 0
    high_byte_reg_id: int | None = None
    # Bits of the raw value that hold this register's value (read-only use).
    mask: int | None = None
    # Extra check on the raw value to write, for packed registers.
    raw_check: Callable[[int], bool] | None = field(default=None, compare=False)
    # Largest raw value a write may carry: one byte unless the board takes a
    # whole word in this register.
    raw_max: int = 255


def decode(reg: Register, raw: int) -> Value:
    if reg.mask is not None:
        raw &= reg.mask
    if reg.fmt is bool:
        return bool(raw)
    value = raw * reg.scale + reg.offset
    return round(value, 1) if reg.fmt is float else int(value)


def encode(reg: Register, value: Value) -> int:
    if reg.read_only:
        raise PelletStoveReadOnlyError(f"{reg.name} is read-only")
    if not isinstance(value, (int, float)) or not math.isfinite(value):
        raise PelletStoveValueError(f"Invalid value for {reg.name}")
    if reg.minimum is not None and value < reg.minimum:
        raise PelletStoveValueError(f"{reg.name} minimum is {reg.minimum}")
    if reg.maximum is not None and value > reg.maximum:
        raise PelletStoveValueError(f"{reg.name} maximum is {reg.maximum}")
    if reg.fmt is bool and value not in (0, 1):
        raise PelletStoveValueError(f"{reg.name} requires a boolean")
    raw = (value - reg.offset) / reg.scale
    if not raw.is_integer() or not 0 <= raw <= reg.raw_max:
        raise PelletStoveValueError(f"Value cannot be encoded for {reg.name}")
    result = int(raw)
    if reg.raw_check is not None and not reg.raw_check(result):
        raise PelletStoveValueError(f"Invalid packed value for {reg.name}")
    return result


def combine_bytes(low: int, high: int) -> int:
    if not (0 <= low <= 255 and 0 <= high <= 255):
        raise PelletStoveResponseError("Invalid counter byte")
    return (high << 8) | low
