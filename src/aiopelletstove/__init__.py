"""Async pellet stove register client."""

from .client import DEFAULT_POWER_GUARD, PelletStove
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
    TOGGLE_BLOCKED_STATES,
    FanRegulation,
    ModuleInfo,
    PowerCommandOutcome,
    PowerResult,
    PowerState,
    StoveAlarm,
    StoveState,
)
from .registers import Register

__all__ = [
    "ALARM_STATES",
    "DEFAULT_POWER_GUARD",
    "TOGGLE_BLOCKED_STATES",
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
    "Register",
    "StoveAlarm",
    "StoveState",
]
