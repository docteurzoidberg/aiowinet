"""Register definitions and pure encoding helpers.

Kept for compatibility: the generic helpers live in ``aiopelletstove._register``
and the ram/eep register map in ``aiopelletstove.dialects.ram_eep``.
Names this module imported in version 1.x stay importable from it.
"""

from ._register import (
    Memory,
    Register,
    Value,
    combine_bytes,
    decode,
    encode,
)
from .dialects.ram_eep import (
    AIR_TEMPERATURE,
    BUZZER,
    COMMON_REGISTERS,
    CURRENT_POWER,
    DIAGNOSTIC_REGISTERS,
    ENABLE_FAN,
    FAN_REGULATION,
    FAN_SPEED,
    FLUE_TEMPERATURE,
    IGNITION_COUNT,
    LAST_ALARM,
    PARTIAL_HOURS,
    POWER_LEVEL,
    POWER_STATE,
    PREFERENCE_REGISTERS,
    REGISTERS,
    STANDBY_MODE,
    TARGET_TEMPERATURE,
    TOTAL_HOURS,
    pack_fans,
    unpack_fans,
)
from .exceptions import PelletStoveReadOnlyError as PelletStoveReadOnlyError
from .exceptions import PelletStoveResponseError as PelletStoveResponseError
from .exceptions import PelletStoveValueError as PelletStoveValueError
from .models import FanRegulation as FanRegulation

__all__ = [
    "AIR_TEMPERATURE",
    "BUZZER",
    "COMMON_REGISTERS",
    "CURRENT_POWER",
    "DIAGNOSTIC_REGISTERS",
    "ENABLE_FAN",
    "FAN_REGULATION",
    "FAN_SPEED",
    "FLUE_TEMPERATURE",
    "IGNITION_COUNT",
    "LAST_ALARM",
    "PARTIAL_HOURS",
    "POWER_LEVEL",
    "POWER_STATE",
    "PREFERENCE_REGISTERS",
    "REGISTERS",
    "STANDBY_MODE",
    "TARGET_TEMPERATURE",
    "TOTAL_HOURS",
    "Memory",
    "Register",
    "Value",
    "combine_bytes",
    "decode",
    "encode",
    "pack_fans",
    "unpack_fans",
]
