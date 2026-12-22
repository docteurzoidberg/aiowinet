"""Dialect-independent register description and pure encoding helpers."""

import dataclasses
import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from .exceptions import (
    PelletStoveReadOnlyError,
    PelletStoveResponseError,
    PelletStoveValueError,
)
from .models import Activity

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
    raw_check: Callable[[int], bool] | None = dataclasses.field(
        default=None, compare=False
    )
    # Largest raw value a write may carry: one byte unless the board takes a
    # whole word in this register.
    raw_max: int = 255
    # The ``StoveState`` field this register fills, when it is not its name.
    field: str | None = None
    # Raw values that mean "no value": no probe, or a board that did not
    # answer its module. They are read as None.
    absent: frozenset[int] = frozenset()
    # A raw 0 is the value 0 (something stopped), whatever the offset.
    zero_is_zero: bool = False
    # What the stove is doing when this register keeps a stale value: the
    # state then gives 0.
    zero_in: frozenset[Activity] = frozenset()


def decode(reg: Register, raw: int) -> Value:
    if reg.mask is not None:
        raw &= reg.mask
    if reg.fmt is bool:
        return bool(raw)
    if raw == 0 and reg.zero_is_zero:
        return reg.fmt(0)
    value = raw * reg.scale + reg.offset
    # Two decimals: the finest scale is a quarter of a degree, and a value read
    # must be one that can be written back.
    return round(float(value), 2) if reg.fmt is float else int(value)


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
    result = round(raw)
    # A module may send a scale such as 0.1, which floats do not hold exactly.
    if abs(raw - result) > 1e-6 or not 0 <= result <= reg.raw_max:
        raise PelletStoveValueError(f"Value cannot be encoded for {reg.name}")
    if reg.raw_check is not None and not reg.raw_check(result):
        raise PelletStoveValueError(f"Invalid packed value for {reg.name}")
    return result


def combine_bytes(low: int, high: int) -> int:
    if not (0 <= low <= 255 and 0 <= high <= 255):
        raise PelletStoveResponseError("Invalid counter byte")
    return (high << 8) | low
