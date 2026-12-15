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
    """The Micronova status table, used by the Micronova boards' profiles.

    That is ``ram_eep_micronova`` and the "params" profiles of Micronova boards
    (``params_model1``, ``params_model0``...); other boards have their own
    table (``ThermorossiStatus``, the Ravelli tables).
    """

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
ALARM_STATES = frozenset(state for state in PowerState if state.is_alarm)
# Activities in which the power toggle is never sent (``PowerToggle``): the
# effect of a toggle there is undocumented or unsafe.
BLOCKED_ACTIVITIES = frozenset(
    {Activity.SHUTTING_DOWN, Activity.STANDBY, Activity.ALARM, Activity.UNKNOWN}
)
TOGGLE_BLOCKED_STATES = frozenset(
    state for state in PowerState if state.activity in BLOCKED_ACTIVITIES
)


class PowerResult(StrEnum):
    """Outcome of ``async_set_power`` and ``async_clear_alarm``."""

    # The command was sent and acknowledged: the toggle, or the absolute on or
    # off command of boards that have one.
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
    """Alarms reported as bits; each profile says which bit means which."""

    SMOKE_PROBE_FAILURE = "smoke_probe_failure"
    SMOKE_OVERTEMPERATURE = "smoke_overtemperature"
    EXTRACTOR_MALFUNCTION = "extractor_malfunction"
    FAILED_IGNITION = "failed_ignition"
    NO_PELLETS = "no_pellets"
    LACK_OF_PRESSURE = "lack_of_pressure"
    THERMAL_SAFETY = "thermal_safety"
    OPEN_PELLET_COMPARTMENT = "open_pellet_compartment"
    # Reported by Thermorossi boards.
    FLUE_BLOCKED = "flue_blocked"
    MAX_TEMPERATURE = "max_temperature"
    EXTRACTOR_SPEED = "extractor_speed"
    SEISMIC = "seismic"
    PROBE_S1_FAILURE = "probe_s1_failure"
    PROBE_S2_FAILURE = "probe_s2_failure"
    PROBE_ACS_FAILURE = "probe_acs_failure"
    PROBE_STA_FAILURE = "probe_sta_failure"
    CLEANING_MOTOR = "cleaning_motor"
    ASH_DRAWER_FULL = "ash_drawer_full"
    ASH_DRAWER_MISSING = "ash_drawer_missing"
    DISPLAY_TIMEOUT = "display_timeout"
    PROBE_STG_FAILURE = "probe_stg_failure"
    # A bit the profile does not name.
    UNKNOWN = "unknown"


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
    # None when the stove has no room probe (Thermorossi boards report 0).
    air_temperature: float | None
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
    # Room fan level setting (Thermorossi boards: 1 to 6).
    fan_level: int | None = None
    # Pellet reserve reported low or empty, for boards that sense it.
    low_pellets: bool | None = None
    # Water of hydro stoves (degrees C): temperature and set point; None on
    # stoves without water or whose profile does not read it.
    water_temperature: float | None = None
    water_target_temperature: float | None = None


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
