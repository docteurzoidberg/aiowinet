"""Immutable decoded stove state."""

from dataclasses import dataclass
from enum import IntEnum, StrEnum
from typing import Self


class Activity(StrEnum):
    """What the stove is doing, whatever the status table of its board."""

    OFF = "off"
    STARTING = "starting"
    ON = "on"
    SHUTTING_DOWN = "shutting_down"
    STANDBY = "standby"
    # Neither on nor off: the stove stopped burning and waits for the user.
    ALARM = "alarm"
    UNKNOWN = "unknown"


class StoveStatus(IntEnum):
    """Status code of a stove board, with the meaning given by its table.

    Boards number their statuses differently: each profile has a subclass with
    its own members and ``describe`` table. Codes missing from the table keep
    their integer value, with a label of ``unknown_<code>``.
    """

    @classmethod
    def _missing_(cls, value: object) -> Self | None:
        if not isinstance(value, int):
            return None
        state = int.__new__(cls, value)
        state._name_ = f"UNKNOWN_{value}"
        state._value_ = value
        return state

    @classmethod
    def describe(cls, code: int) -> tuple[str, Activity] | None:
        """Label and activity of a code, or None for an unknown code."""
        raise NotImplementedError

    @property
    def activity(self) -> Activity:
        entry = type(self).describe(self.value)
        return Activity.UNKNOWN if entry is None else entry[1]

    @property
    def is_known(self) -> bool:
        return self.activity != Activity.UNKNOWN

    @property
    def is_on(self) -> bool:
        return self.activity in (Activity.STARTING, Activity.ON)

    @property
    def is_off(self) -> bool:
        return self.activity == Activity.OFF

    @property
    def is_alarm(self) -> bool:
        """In alarm the stove is neither on nor off: it waits for the user."""
        return self.activity == Activity.ALARM

    @property
    def label(self) -> str:
        entry = type(self).describe(self.value)
        return f"unknown_{self.value}" if entry is None else entry[0]


class PowerState(StoveStatus):
    """The Micronova status table, used by the ram/eep and params dialects."""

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
    def describe(cls, code: int) -> tuple[str, Activity] | None:
        return _MICRONOVA_STATUSES.get(code)


_MICRONOVA_STATUSES: dict[int, tuple[str, Activity]] = {
    0: ("off", Activity.OFF),
    1: ("awaiting_flame", Activity.STARTING),
    2: ("awaiting_flame", Activity.STARTING),
    3: ("lighting", Activity.STARTING),
    4: ("on", Activity.ON),
    5: ("on", Activity.ON),
    6: ("final_cleaning", Activity.SHUTTING_DOWN),
    7: ("standby", Activity.STANDBY),
    8: ("alarm", Activity.ALARM),
    9: ("alarm_memory", Activity.ALARM),
}
POWER_STATE_LABELS = {
    PowerState(code): label for code, (label, _) in _MICRONOVA_STATUSES.items()
}
ON_STATES = frozenset(state for state in PowerState if state.is_on)
ALARM_STATES = frozenset(state for state in PowerState if state.is_alarm)
# Activities in which ``async_set_power`` sends nothing: the effect of a power
# command there is undocumented or unsafe.
BLOCKED_ACTIVITIES = frozenset(
    {Activity.SHUTTING_DOWN, Activity.STANDBY, Activity.ALARM, Activity.UNKNOWN}
)
TOGGLE_BLOCKED_STATES = frozenset(
    state for state in PowerState if state.activity in BLOCKED_ACTIVITIES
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
    state: StoveStatus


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
    power_state: StoveStatus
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
