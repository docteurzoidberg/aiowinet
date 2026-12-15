"""Async pellet stove register client."""

from ._profile import (
    CLEAR_BY_POWER_OFF,
    AlarmBits,
    AlarmCodes,
    PowerRequests,
    PowerSwitch,
    PowerToggle,
    Profile,
)
from .client import DEFAULT_POWER_GUARD, PelletStove
from .dialects import PROFILES
from .discovery import (
    DISCOVERY_PORT,
    DiscoveredModule,
    async_discover,
    async_get_module_id,
)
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
    "CLEAR_BY_POWER_OFF",
    "DEFAULT_POWER_GUARD",
    "DISCOVERY_PORT",
    "PROFILES",
    "TOGGLE_BLOCKED_STATES",
    "Activity",
    "AlarmBits",
    "AlarmCodes",
    "DiscoveredModule",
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
    "PowerRequests",
    "PowerResult",
    "PowerState",
    "PowerSwitch",
    "PowerToggle",
    "Profile",
    "Register",
    "StoveAlarm",
    "StoveState",
    "StoveStatus",
    "async_discover",
    "async_get_module_id",
]
