"""Async pellet stove register client."""

from ._profile import PowerSwitch, Profile
from .client import DEFAULT_POWER_GUARD, PelletStove
from .dialects import PROFILES
from .exceptions import (
    PelletStoveConnectionError,
    PelletStoveError,
    PelletStovePowerOutcomeUnknownError,
    PelletStoveReadOnlyError,
    PelletStoveRejectedError,
    PelletStoveResponseError,
    PelletStoveUnsupportedDialectError,
    PelletStoveUnsupportedError,
    PelletStoveValueError,
)
from .models import (
    ALARM_STATES,
    BLOCKED_ACTIVITIES,
    TOGGLE_BLOCKED_STATES,
    Activity,
    FanRegulation,
    ModuleInfo,
    PowerCommandOutcome,
    PowerResult,
    PowerState,
    StoveAlarm,
    StoveState,
    StoveStatus,
)
from .registers import Register

__all__ = [
    "ALARM_STATES",
    "BLOCKED_ACTIVITIES",
    "DEFAULT_POWER_GUARD",
    "PROFILES",
    "TOGGLE_BLOCKED_STATES",
    "Activity",
    "FanRegulation",
    "ModuleInfo",
    "PelletStove",
    "PelletStoveConnectionError",
    "PelletStoveError",
    "PelletStovePowerOutcomeUnknownError",
    "PelletStoveReadOnlyError",
    "PelletStoveRejectedError",
    "PelletStoveResponseError",
    "PelletStoveUnsupportedDialectError",
    "PelletStoveUnsupportedError",
    "PelletStoveValueError",
    "PowerCommandOutcome",
    "PowerResult",
    "PowerState",
    "PowerSwitch",
    "Profile",
    "Register",
    "StoveAlarm",
    "StoveState",
    "StoveStatus",
]
