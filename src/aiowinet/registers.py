"""Register definitions and pure encoding helpers.

Kept for compatibility: the generic helpers live in ``aiowinet._register``
and the ram/eep register map in ``aiowinet.profiles.micronova``.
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
from .exceptions import PelletStoveReadOnlyError as PelletStoveReadOnlyError
from .exceptions import PelletStoveResponseError as PelletStoveResponseError
from .exceptions import PelletStoveValueError as PelletStoveValueError
from .models import FanRegulation as FanRegulation
from .profiles.micronova import RAM_EEP_AIR_TEMPERATURE as AIR_TEMPERATURE
from .profiles.micronova import RAM_EEP_BUZZER as BUZZER
from .profiles.micronova import RAM_EEP_COMMON_REGISTERS as COMMON_REGISTERS
from .profiles.micronova import RAM_EEP_CURRENT_POWER as CURRENT_POWER
from .profiles.micronova import RAM_EEP_DIAGNOSTIC_REGISTERS as DIAGNOSTIC_REGISTERS
from .profiles.micronova import RAM_EEP_ENABLE_FAN as ENABLE_FAN
from .profiles.micronova import RAM_EEP_FAN_REGULATION as FAN_REGULATION
from .profiles.micronova import RAM_EEP_FAN_SPEED as FAN_SPEED
from .profiles.micronova import RAM_EEP_FLUE_TEMPERATURE as FLUE_TEMPERATURE
from .profiles.micronova import RAM_EEP_IGNITION_COUNT as IGNITION_COUNT
from .profiles.micronova import RAM_EEP_LAST_ALARM as LAST_ALARM
from .profiles.micronova import RAM_EEP_PARTIAL_HOURS as PARTIAL_HOURS
from .profiles.micronova import RAM_EEP_POWER_LEVEL as POWER_LEVEL
from .profiles.micronova import RAM_EEP_POWER_STATE as POWER_STATE
from .profiles.micronova import RAM_EEP_PREFERENCE_REGISTERS as PREFERENCE_REGISTERS
from .profiles.micronova import RAM_EEP_REGISTERS as REGISTERS
from .profiles.micronova import RAM_EEP_STANDBY_MODE as STANDBY_MODE
from .profiles.micronova import RAM_EEP_TARGET_TEMPERATURE as TARGET_TEMPERATURE
from .profiles.micronova import RAM_EEP_TOTAL_HOURS as TOTAL_HOURS
from .profiles.micronova import pack_fans as pack_fans
from .profiles.micronova import unpack_fans as unpack_fans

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
