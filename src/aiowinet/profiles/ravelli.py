"""Ravelli boards (firmware 0.51), in the "params" dialect.

From Greite/ha-ravelli-smart-wifi (MIT), whose docs/hardware-verification.md
records what was compared with the stoves. Each board has its own status
table; they share the status, alarm and power registers of the "params" map
(``micronova.PARAMS_*``).
"""

from collections.abc import Callable, Mapping

from .._profile import AlarmCodes, PowerRequests, Profile
from .._register import Register
from ..const import API_KEY_TOGGLE_POWER
from ..models import Activity, StoveAlarm, StoveStatus
from ._answers import params_register_ids
from .micronova import (
    PARAMS_AIR_TEMPERATURE,
    PARAMS_ALARM_BITS,
    PARAMS_NO_ANSWER,
    PARAMS_POWER_LEVEL,
    PARAMS_POWER_STATE,
)

# Ravelli boards with firmware 0.51 (Greite/ha-ravelli-smart-wifi, MIT, whose
# docs/hardware-verification.md records what was compared with the stoves).
# There ``model`` is the code of the stove board (the module page names them)
# and the answers carry these fields, never ``bk``. An Invicta Lodi 8 module
# answers the same fields, so a board is recognised from its model and the
# exact list of registers of category 2 together.
RAVELLI_ANSWER_FIELDS = frozenset({"localWeb", "flame", "chrono", "alr"})


def ravelli_board(
    model: int, registers: frozenset[int]
) -> Callable[[Mapping[str, object]], bool]:
    """Recognise a Ravelli board from a category 2 answer."""

    def matches(payload: Mapping[str, object]) -> bool:
        return (
            payload.get("model") == model
            and "bk" not in payload
            and RAVELLI_ANSWER_FIELDS <= payload.keys()
            and params_register_ids(payload) == registers
        )

    return matches


class RavelliRdsStatus(StoveStatus):
    """Status table of the Ravelli AIR-RDS board, read on its display."""

    OFF = 0
    IGNITION = 1
    WAITING_FLAME = 2
    FLAME_PRESENT = 3
    WORKING = 4
    FINAL_CLEANING = 6
    ECO_STOP = 7
    ALARM = 9

    @classmethod
    def describe(cls, code: int) -> tuple[str, Activity] | None:
        return _RAVELLI_RDS_STATUSES.get(code)


# Codes 5 and 8 were never seen; 9 was seen once, with "01-Black-out" on the
# display. Code 4 is also "modulation".
_RAVELLI_RDS_STATUSES: dict[int, tuple[str, Activity]] = {
    0: ("off", Activity.OFF),
    1: ("ignition", Activity.STARTING),
    2: ("waiting_flame", Activity.STARTING),
    3: ("flame_present", Activity.STARTING),
    4: ("working", Activity.ON),
    6: ("final_cleaning", Activity.SHUTTING_DOWN),
    7: ("eco_stop", Activity.STANDBY),
    9: ("alarm", Activity.ALARM),
}


class RavelliKtrAirStatus(StoveStatus):
    """Status table of the Ravelli KTR-AIR board, read on its display."""

    OFF = 0
    WAITING_START = 1
    IGNITION = 2
    FLAME_PRESENT = 4
    WORKING = 5
    BRAZIER_CLEANING = 6
    FINAL_CLEANING = 7
    ECO_STOP = 8
    ALARM = 10

    @classmethod
    def describe(cls, code: int) -> tuple[str, Activity] | None:
        return _RAVELLI_KTR_AIR_STATUSES.get(code)


# Code 1 ("Restart / Cleaning") starts every lighting, eco stop restarts
# included; 6 comes every two hours of work, for up to a minute; 10 was seen
# once, with AL7. Code 3 was never seen.
_RAVELLI_KTR_AIR_STATUSES: dict[int, tuple[str, Activity]] = {
    0: ("off", Activity.OFF),
    1: ("waiting_start", Activity.STARTING),
    2: ("ignition", Activity.STARTING),
    4: ("flame_present", Activity.STARTING),
    5: ("working", Activity.ON),
    6: ("brazier_cleaning", Activity.ON),
    7: ("final_cleaning", Activity.SHUTTING_DOWN),
    8: ("eco_stop", Activity.STANDBY),
    10: ("alarm", Activity.ALARM),
}


class RavelliKtrBldcStatus(StoveStatus):
    """Status table of the Ravelli KTR-AIR BLDC board, read on its remote."""

    OFF = 0
    WAITING_START = 1
    IGNITION = 2
    FLAME_PRESENT = 4
    WORKING = 5
    FINAL_CLEANING = 7
    ECO_STOP = 8

    @classmethod
    def describe(cls, code: int) -> tuple[str, Activity] | None:
        return _RAVELLI_KTR_BLDC_STATUSES.get(code)


# Code 6 was seen without a meaning, 3 never; no alarm was seen on this board.
_RAVELLI_KTR_BLDC_STATUSES: dict[int, tuple[str, Activity]] = {
    code: entry
    for code, entry in _RAVELLI_KTR_AIR_STATUSES.items()
    if code not in (6, 10)
}


class RavelliKtrHydroStatus(StoveStatus):
    """Status table of the Ravelli KTR-HYDRO board, read on its remote."""

    OFF = 0
    WAITING_START = 1
    IGNITION = 2
    WORKING = 5
    FINAL_CLEANING = 7
    ECO_STOP = 8

    @classmethod
    def describe(cls, code: int) -> tuple[str, Activity] | None:
        return _RAVELLI_KTR_HYDRO_STATUSES.get(code)


# One cycle read on the remote: 0 off, 1 hourglass and cleaning icon, 2 "ON",
# 5 "MOD", 8 "ECO" with an hourglass, 7 "OFF" with the flame icon. Codes 3, 4,
# 6 and 9 were never seen, nor any alarm.
_RAVELLI_KTR_HYDRO_STATUSES: dict[int, tuple[str, Activity]] = {
    code: entry
    for code, entry in _RAVELLI_KTR_AIR_STATUSES.items()
    if code in (0, 1, 2, 5, 7, 8)
}

# Whole degrees on every Ravelli board (41 is read as "MAN", manual mode, and
# is never written); the KTR boards keep the room temperature of the remote
# in register 6, register 0 stays at 0. Set point 5 to 40, as
# ha-ravelli-smart-wifi bounds it (climate.py, the stove entity).
RAVELLI_TARGET_TEMPERATURE = Register(
    "target_temperature",
    "param",
    50,
    fmt=float,
    minimum=5,
    maximum=40,
    absent=PARAMS_NO_ANSWER,
)
RAVELLI_KTR_AIR_TEMPERATURE = Register(
    "air_temperature", "param", 6, fmt=float, read_only=True, absent=PARAMS_NO_ANSWER
)
# Extractor speed of the AIR-RDS board, compared four times with its display. A
# stopped extractor reads 0, which would decode to the offset alone.
RAVELLI_FAN_SPEED = Register(
    "fan_speed",
    "param",
    5,
    read_only=True,
    scale=10,
    offset=250,
    zero_in=frozenset({Activity.OFF}),
)
# Absolute on and off, confirmed on every Ravelli board above. The stove is
# lit from off only, as the projects that verified them do: not from final
# cleaning or eco stop, which restarts by itself.
RAVELLI_POWER = PowerRequests(
    on={"key": API_KEY_TOGGLE_POWER, "status": "1"},
    off={"key": API_KEY_TOGGLE_POWER, "status": "0"},
    on_from=frozenset({Activity.OFF}),
)
_RAVELLI_SOURCE = "Greite/ha-ravelli-smart-wifi (MIT), docs/hardware-verification.md"

PARAMS_RAVELLI_AIR_RDS = Profile(
    name="params_ravelli_air_rds",
    dialect="params",
    status=RavelliRdsStatus,
    power_state=PARAMS_POWER_STATE,
    target_temperature=RAVELLI_TARGET_TEMPERATURE,
    power_level=PARAMS_POWER_LEVEL,
    state_registers=(
        PARAMS_AIR_TEMPERATURE,
        PARAMS_POWER_STATE,
        PARAMS_ALARM_BITS,
        RAVELLI_FAN_SPEED,
        RAVELLI_TARGET_TEMPERATURE,
        PARAMS_POWER_LEVEL,
    ),
    # Register 3 read 255 in the only alarm seen, with no alarm text.
    alarm_register=AlarmCodes(PARAMS_ALARM_BITS),
    power=RAVELLI_POWER,
    source=f"{_RAVELLI_SOURCE}; capture tests/fixtures/air_rds.json",
    verified_on="",
    stoves=("Ravelli: AIR-RDS board",),
    matches=ravelli_board(7, frozenset({0, 2, 3, 4, 5, 37, 50, 51})),
)

_KTR_REGISTER_IDS = frozenset({0, 2, 3, 5, 6, 7, 8, 9, 10, 37, 50, 51, 175})

# KTR-HYDRO: water in register 1, in half degrees (38 while the remote showed
# 19 C); water set point in register 49, in whole degrees (81 is read as
# "MAN" and is never written). Register 51 is 0 (MIN) or 1 (MAX), not a power
# level from 1 to 5: it is read as the power level and never written.
RAVELLI_HYDRO_WATER_TEMPERATURE = Register(
    "water_temperature",
    "param",
    1,
    fmt=float,
    read_only=True,
    scale=0.5,
    absent=PARAMS_NO_ANSWER,
)
RAVELLI_HYDRO_WATER_TARGET_TEMPERATURE = Register(
    "water_target_temperature",
    "param",
    49,
    fmt=float,
    minimum=30,
    maximum=80,
    absent=PARAMS_NO_ANSWER,
)
RAVELLI_HYDRO_POWER_LEVEL = Register(
    "power_level", "param", 51, read_only=True, absent=PARAMS_NO_ANSWER
)

PARAMS_RAVELLI_KTR_HYDRO = Profile(
    name="params_ravelli_ktr_hydro",
    dialect="params",
    status=RavelliKtrHydroStatus,
    power_state=PARAMS_POWER_STATE,
    target_temperature=RAVELLI_TARGET_TEMPERATURE,
    power_level=RAVELLI_HYDRO_POWER_LEVEL,
    state_registers=(
        RAVELLI_KTR_AIR_TEMPERATURE,
        RAVELLI_HYDRO_WATER_TEMPERATURE,
        PARAMS_POWER_STATE,
        PARAMS_ALARM_BITS,
        RAVELLI_TARGET_TEMPERATURE,
        RAVELLI_HYDRO_WATER_TARGET_TEMPERATURE,
        RAVELLI_HYDRO_POWER_LEVEL,
    ),
    # Register 3 read 0 in every download; no alarm was seen on this board.
    alarm_register=AlarmCodes(PARAMS_ALARM_BITS),
    water_target_temperature=RAVELLI_HYDRO_WATER_TARGET_TEMPERATURE,
    power=RAVELLI_POWER,
    source=(
        f"{_RAVELLI_SOURCE}; categories 0 to 12 posted in its issue 2, status"
        " codes, water and room temperatures read on the remote; on and off,"
        " room and water set points reported to work from Home Assistant"
    ),
    verified_on="",
    stoves=("Ravelli: KTR-HYDRO board",),
    matches=ravelli_board(
        6, frozenset({0, 1, 2, 3, 5, 6, 7, 8, 9, 10, 37, 46, 49, 50, 51, 69, 70})
    ),
)

PARAMS_RAVELLI_KTR_AIR = Profile(
    name="params_ravelli_ktr_air",
    dialect="params",
    status=RavelliKtrAirStatus,
    power_state=PARAMS_POWER_STATE,
    target_temperature=RAVELLI_TARGET_TEMPERATURE,
    power_level=PARAMS_POWER_LEVEL,
    state_registers=(
        RAVELLI_KTR_AIR_TEMPERATURE,
        PARAMS_POWER_STATE,
        PARAMS_ALARM_BITS,
        RAVELLI_TARGET_TEMPERATURE,
        PARAMS_POWER_LEVEL,
    ),
    # Register 3 holds the alarm number: 7 with "AL7" (filling hatch open).
    alarm_register=AlarmCodes(
        PARAMS_ALARM_BITS, {7: StoveAlarm.OPEN_PELLET_COMPARTMENT}
    ),
    power=RAVELLI_POWER,
    source=f"{_RAVELLI_SOURCE}; capture in its issue 9 (Ravelli Olympia)",
    verified_on="",
    stoves=("Ravelli: Olympia",),
    matches=ravelli_board(5, _KTR_REGISTER_IDS),
)

PARAMS_RAVELLI_KTR_AIR_BLDC = Profile(
    name="params_ravelli_ktr_air_bldc",
    dialect="params",
    status=RavelliKtrBldcStatus,
    power_state=PARAMS_POWER_STATE,
    target_temperature=RAVELLI_TARGET_TEMPERATURE,
    power_level=PARAMS_POWER_LEVEL,
    state_registers=(
        RAVELLI_KTR_AIR_TEMPERATURE,
        PARAMS_POWER_STATE,
        RAVELLI_TARGET_TEMPERATURE,
        PARAMS_POWER_LEVEL,
    ),
    power=RAVELLI_POWER,
    source=(
        f"{_RAVELLI_SOURCE}; captures in its issues 1 and 10 (Ravelli Flexi 7"
        " and 9); grevaillot/dev.ppp0.poele (WTFPL), SPEC.md"
    ),
    verified_on="",
    stoves=("Ravelli: Flexi 7", "Ravelli: Flexi 9"),
    matches=ravelli_board(8, _KTR_REGISTER_IDS),
)

RAVELLI_PROFILES = (
    PARAMS_RAVELLI_AIR_RDS,
    PARAMS_RAVELLI_KTR_AIR,
    PARAMS_RAVELLI_KTR_AIR_BLDC,
    PARAMS_RAVELLI_KTR_HYDRO,
)
