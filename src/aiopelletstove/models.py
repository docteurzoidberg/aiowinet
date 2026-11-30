"""Immutable decoded stove state."""

from dataclasses import dataclass
from enum import IntEnum, StrEnum
from typing import Self


class PowerState(IntEnum):
    OFF = 0
    AWAITING_FLAME_1 = 1
    AWAITING_FLAME_2 = 2
    LIGHTING = 3
    RUNNING = 4
    ASHPAN_CLEANING = 5
    FINAL_CLEANING = 6
    STANDBY = 7
    ALARM = 8
    ALARM_MEMORY = 9

    @classmethod
    def _missing_(cls, value: object) -> Self | None:
        if not isinstance(value, int):
            return None
        state = int.__new__(cls, value)
        state._name_ = f"UNKNOWN_{value}"
        state._value_ = value
        return state

    @property
    def is_known(self) -> bool:
        return self in POWER_STATE_LABELS

    @property
    def is_on(self) -> bool:
        return self in ON_STATES

    @property
    def is_off(self) -> bool:
        return self == PowerState.OFF

    @property
    def is_alarm(self) -> bool:
        """In alarm the stove is neither on nor off: it waits for the user."""
        return self in ALARM_STATES

    @property
    def label(self) -> str:
        return POWER_STATE_LABELS.get(self, f"unknown_{self.value}")


ON_STATES = frozenset(
    {
        PowerState.AWAITING_FLAME_1,
        PowerState.AWAITING_FLAME_2,
        PowerState.LIGHTING,
        PowerState.RUNNING,
        PowerState.ASHPAN_CLEANING,
    }
)
ALARM_STATES = frozenset({PowerState.ALARM, PowerState.ALARM_MEMORY})
# States in which the effect of the power toggle is undocumented or unsafe.
TOGGLE_BLOCKED_STATES = frozenset(
    {
        PowerState.FINAL_CLEANING,
        PowerState.STANDBY,
        PowerState.ALARM,
        PowerState.ALARM_MEMORY,
    }
)


class PowerResult(StrEnum):
    """Outcome of an absolute power command."""

    TOGGLED = "toggled"
    UNCHANGED = "unchanged"
    BLOCKED = "blocked"
    PENDING = "pending"


@dataclass(frozen=True, slots=True)
class PowerCommandOutcome:
    """Result of ``async_set_power`` and the power state read under its lock."""

    result: PowerResult
    state: PowerState


POWER_STATE_LABELS = {
    PowerState.OFF: "off",
    PowerState.AWAITING_FLAME_1: "awaiting_flame",
    PowerState.AWAITING_FLAME_2: "awaiting_flame",
    PowerState.LIGHTING: "lighting",
    PowerState.RUNNING: "on",
    PowerState.ASHPAN_CLEANING: "on",
    PowerState.FINAL_CLEANING: "final_cleaning",
    PowerState.STANDBY: "standby",
    PowerState.ALARM: "alarm",
    PowerState.ALARM_MEMORY: "alarm_memory",
}


class StoveAlarm(StrEnum):
    """Alarms reported as bits by the "params" dialect (register 3)."""

    SMOKE_PROBE_FAILURE = "smoke_probe_failure"
    SMOKE_OVERTEMPERATURE = "smoke_overtemperature"
    EXTRACTOR_MALFUNCTION = "extractor_malfunction"
    FAILED_IGNITION = "failed_ignition"
    NO_PELLETS = "no_pellets"
    LACK_OF_PRESSURE = "lack_of_pressure"
    THERMAL_SAFETY = "thermal_safety"
    OPEN_PELLET_COMPARTMENT = "open_pellet_compartment"


class FanRegulation(StrEnum):
    OFF = "off"
    LEVEL_1 = "1"
    LEVEL_2 = "2"
    LEVEL_3 = "3"
    LEVEL_4 = "4"
    LEVEL_5 = "5"
    AUTO = "auto"


@dataclass(frozen=True)
class StoveState:
    air_temperature: float
    flue_temperature: int | None
    power_state: PowerState
    current_power: int | None
    fan_speed: int | None
    target_temperature: float
    power_level: int
    standby_mode: bool | None
    buzzer: bool | None
    enable_fan: bool | None
    fan2_regulation: FanRegulation | None
    fan3_regulation: FanRegulation | None
    last_alarm: int | None = None
    total_hours: int | None = None
    partial_hours: int | None = None
    ignition_count: int | None = None
    # Decoded alarms, empty outside alarm states; None when the dialect has none.
    alarms: frozenset[StoveAlarm] | None = None
    # Room fan setting in percent, for dialects that have one.
    room_fan: int | None = None


@dataclass(frozen=True, slots=True)
class ModuleInfo:
    """Status of the Wi-Fi module itself, from ``/ajax/get-status``.

    Only fields that identify no network or person are kept: the answer also
    holds IP addresses and the Wi-Fi network name.
    """

    firmware_version: str | None
    firmware_update: bool | None
    signal: int | None
    rssi: int | None
