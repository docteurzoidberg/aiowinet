"""The "params" dialect, spoken for instance by Invicta, Ravelli and Piazzetta stoves.

Answer to ``key=020&category=N``::

    {"params": [[id, value], ...], "cat": N, "signal": 0-4, "model": 1, ...}

Register map of module model 1, from the module's own web application and
verified on an Invicta Fontica 8 (module firmware 0.42). Other boards use
other registers and scales, sometimes under the same ``model`` number (a
Ravelli AIR-TOUCH board also answers ``model: 1``): a profile is chosen only
when the whole answer looks like the board it was verified on. Any other
board is read with ``PARAMS_GENERIC``, which never writes. See WINET-API.md
for the protocol reference.
"""

import dataclasses
import logging
from collections.abc import Callable, Mapping

from .._profile import Profile
from .._register import Register, Value
from ..const import API_KEY_SET_REGISTER, API_KEY_TOGGLE_POWER
from ..exceptions import PelletStoveResponseError
from ..models import Activity, PowerState, StoveAlarm, StoveState, StoveStatus
from .base import RegisterKey

_LOGGER = logging.getLogger(__name__)

# Category 2: status, temperatures, power (read last, see READ ORDER below).
ROOM_TEMPERATURE = Register(
    "air_temperature", "param", 0, fmt=float, read_only=True, scale=0.5
)
POWER_STATE = Register("power_state", "param", 2, read_only=True)
ALARM_BITS = Register("alarm_bits", "param", 3, read_only=True)
TARGET_TEMPERATURE = Register(
    "target_temperature", "param", 50, fmt=float, scale=0.5, minimum=5, maximum=40
)
POWER_LEVEL = Register("power_level", "param", 51, minimum=1, maximum=5)

# Category 11: preferences.
STANDBY_MODE = Register("standby_mode", "param", 52, category=11, fmt=bool)
BUZZER = Register("buzzer", "param", 53, category=11, fmt=bool)
ROOM_FAN = Register(
    "room_fan", "param", 55, category=11, scale=5, offset=50, minimum=50, maximum=100
)

# READ ORDER: preferences first, status last. A module seems to refresh from the
# stove board only the categories it is asked for often; reading category 2
# last keeps the status as fresh as possible (see WINET-API.md, stale data).
PREFERENCE_REGISTERS = (STANDBY_MODE, BUZZER, ROOM_FAN)
STATUS_REGISTERS = (
    ROOM_TEMPERATURE,
    POWER_STATE,
    ALARM_BITS,
    TARGET_TEMPERATURE,
    POWER_LEVEL,
)
REGISTERS = PREFERENCE_REGISTERS + STATUS_REGISTERS

# Register 3 bits, meaningful only in alarm states.
ALARM_BIT_NAMES = (
    StoveAlarm.SMOKE_PROBE_FAILURE,
    StoveAlarm.SMOKE_OVERTEMPERATURE,
    StoveAlarm.EXTRACTOR_MALFUNCTION,
    StoveAlarm.FAILED_IGNITION,
    StoveAlarm.NO_PELLETS,
    StoveAlarm.LACK_OF_PRESSURE,
    StoveAlarm.THERMAL_SAFETY,
    StoveAlarm.OPEN_PELLET_COMPARTMENT,
)


# Fields seen in the register answers of other firmwares and boards (Ravelli
# 0.51, firmware 0.17 and 0.79, ...), never in those of the board
# PARAMS_MODEL1 was verified on: firmware 0.42 sends cat, signal, bk,
# authLevel, model and name only.
FOREIGN_ANSWER_FIELDS = frozenset(
    {
        "alr",
        "board",
        "chrono",
        "custom",
        "flame",
        "isOld",
        "localWeb",
        "logTemp",
        "netatmo",
        "numPower",
        "setTempDiv",
        "stoveName",
        "tempDiv",
        "tsense",
    }
)


def is_model1_board(payload: Mapping[str, object]) -> bool:
    """Tell whether a register answer comes from the board of PARAMS_MODEL1."""
    return (
        payload.get("model") == 1
        and "bk" in payload
        and FOREIGN_ANSWER_FIELDS.isdisjoint(payload)
    )


PARAMS_MODEL1 = Profile(
    name="params_model1",
    dialect="params",
    status=PowerState,
    power_state=POWER_STATE,
    target_temperature=TARGET_TEMPERATURE,
    power_level=POWER_LEVEL,
    state_registers=REGISTERS,
    room_fan=ROOM_FAN,
    standby_mode=STANDBY_MODE,
    alarm_bits=ALARM_BITS,
    alarm_names=ALARM_BIT_NAMES,
    # The power toggle: in alarm it clears the alarm and starts the final
    # cleaning, as the stove's panel and the module web application do.
    alarm_clear_request={"key": API_KEY_TOGGLE_POWER},
    source="WiNET module web application, module model 1",
    verified_on="Invicta Fontica 8, module firmware 0.42",
    stoves=("Invicta: Fontica 8",),
    matches=is_model1_board,
)

# Customisation code of the module's default tables (firmware 0.79); the
# module web application switches tables for about a hundred other codes.
DEFAULT_CUSTOM_CODE = 65535

# Module model 0 (firmware 0.79, default customisation code): the module sends
# its scales with every answer, so these are only the scales it sent so far.
FLUE_TEMPERATURE = Register("flue_temperature", "param", 4, read_only=True, offset=30)
MODEL0_TARGET_TEMPERATURE = dataclasses.replace(TARGET_TEMPERATURE, scale=1.0)


def is_model0_default_board(payload: Mapping[str, object]) -> bool:
    """Tell whether a register answer comes from the board of PARAMS_MODEL0."""
    return (
        payload.get("model") == 0
        and payload.get("custom") == DEFAULT_CUSTOM_CODE
        and "setTempDiv" in payload
    )


PARAMS_MODEL0 = Profile(
    name="params_model0",
    dialect="params",
    status=PowerState,
    power_state=POWER_STATE,
    target_temperature=MODEL0_TARGET_TEMPERATURE,
    power_level=POWER_LEVEL,
    # Category 2 only: what other categories hold on this board is not known.
    state_registers=(
        ROOM_TEMPERATURE,
        POWER_STATE,
        ALARM_BITS,
        FLUE_TEMPERATURE,
        MODEL0_TARGET_TEMPERATURE,
        POWER_LEVEL,
    ),
    alarm_bits=ALARM_BITS,
    alarm_names=ALARM_BIT_NAMES,
    # How to clear an alarm on this board has not been seen yet.
    alarm_clear_request=None,
    source=(
        "notarobot63/thermorossi-ha (MIT), issue 4: capture of a firmware 0.79"
        " module, model 0, customisation code 65535 (lighting, set point and"
        " power writes read back, toggle); Th3ABombs/winet-ha-integration (MIT):"
        " flue temperature, raw + 30 C"
    ),
    # Seen on the stoves of other projects, not through this library yet.
    verified_on="",
    stoves=("Thermorossi",),
    matches=is_model0_default_board,
)

# Ravelli boards with firmware 0.51 (Greite/ha-ravelli-smart-wifi, MIT, whose
# docs/hardware-verification.md records what was compared with the stoves).
# There ``model`` is the code of the stove board (the module page names them)
# and the answers carry these fields, never ``bk``. An Invicta Lodi 8 module
# answers the same fields, so a board is recognised from its model and the
# exact list of registers of category 2 together.
RAVELLI_ANSWER_FIELDS = frozenset({"localWeb", "flame", "chrono", "alr"})


def _row_ids(payload: Mapping[str, object]) -> frozenset[int]:
    rows = payload.get("params")
    if not isinstance(rows, list):
        return frozenset()
    return frozenset(
        row[0] for row in rows if isinstance(row, list) and row and type(row[0]) is int
    )


def ravelli_board(
    model: int, registers: frozenset[int]
) -> Callable[[Mapping[str, object]], bool]:
    """Recognise a Ravelli board from a category 2 answer."""

    def matches(payload: Mapping[str, object]) -> bool:
        return (
            payload.get("model") == model
            and "bk" not in payload
            and RAVELLI_ANSWER_FIELDS <= payload.keys()
            and _row_ids(payload) == registers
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
# in register 6, register 0 stays at 0.
RAVELLI_TARGET_TEMPERATURE = Register(
    "target_temperature", "param", 50, fmt=float, minimum=5, maximum=40
)
RAVELLI_KTR_ROOM_TEMPERATURE = Register(
    "air_temperature", "param", 6, fmt=float, read_only=True
)
# Extractor speed of the AIR-RDS board, compared four times with its display.
RAVELLI_EXTRACTOR_SPEED = Register(
    "fan_speed", "param", 5, read_only=True, scale=10, offset=250
)
# Absolute on and off, confirmed on every Ravelli board above.
RAVELLI_POWER_REQUESTS = (
    {"key": API_KEY_TOGGLE_POWER, "status": "1"},
    {"key": API_KEY_TOGGLE_POWER, "status": "0"},
)
_RAVELLI_SOURCE = "Greite/ha-ravelli-smart-wifi (MIT), docs/hardware-verification.md"

PARAMS_RAVELLI_AIR_RDS = Profile(
    name="params_ravelli_air_rds",
    dialect="params",
    status=RavelliRdsStatus,
    power_state=POWER_STATE,
    target_temperature=RAVELLI_TARGET_TEMPERATURE,
    power_level=POWER_LEVEL,
    state_registers=(
        ROOM_TEMPERATURE,
        POWER_STATE,
        ALARM_BITS,
        RAVELLI_EXTRACTOR_SPEED,
        RAVELLI_TARGET_TEMPERATURE,
        POWER_LEVEL,
    ),
    # Register 3 read 255 in the only alarm seen, with no alarm text.
    alarm_bits=ALARM_BITS,
    alarm_codes={},
    power_requests=RAVELLI_POWER_REQUESTS,
    power_toggle_request=None,
    source=f"{_RAVELLI_SOURCE}; capture tests/fixtures/air_rds.json",
    verified_on="",
    stoves=("Ravelli: AIR-RDS board",),
    matches=ravelli_board(7, frozenset({0, 2, 3, 4, 5, 37, 50, 51})),
)

_KTR_REGISTERS = frozenset({0, 2, 3, 5, 6, 7, 8, 9, 10, 37, 50, 51, 175})

# KTR-HYDRO: water in register 1, in half degrees (38 while the remote showed
# 19 C); water set point in register 49, in whole degrees (81 is read as
# "MAN" and is never written). Register 51 is 0 (MIN) or 1 (MAX), not a power
# level from 1 to 5: it is read as the power level and never written.
RAVELLI_HYDRO_WATER_TEMPERATURE = Register(
    "water_temperature", "param", 1, fmt=float, read_only=True, scale=0.5
)
RAVELLI_HYDRO_WATER_TARGET = Register(
    "water_target_temperature", "param", 49, fmt=float, minimum=30, maximum=80
)
RAVELLI_HYDRO_MIN_MAX = Register("power_level", "param", 51, read_only=True)

PARAMS_RAVELLI_KTR_HYDRO = Profile(
    name="params_ravelli_ktr_hydro",
    dialect="params",
    status=RavelliKtrHydroStatus,
    power_state=POWER_STATE,
    target_temperature=RAVELLI_TARGET_TEMPERATURE,
    power_level=RAVELLI_HYDRO_MIN_MAX,
    state_registers=(
        RAVELLI_KTR_ROOM_TEMPERATURE,
        RAVELLI_HYDRO_WATER_TEMPERATURE,
        POWER_STATE,
        ALARM_BITS,
        RAVELLI_TARGET_TEMPERATURE,
        RAVELLI_HYDRO_WATER_TARGET,
        RAVELLI_HYDRO_MIN_MAX,
    ),
    # Register 3 read 0 in every download; no alarm was seen on this board.
    alarm_bits=ALARM_BITS,
    alarm_codes={},
    water_target_temperature=RAVELLI_HYDRO_WATER_TARGET,
    power_requests=RAVELLI_POWER_REQUESTS,
    power_toggle_request=None,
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
    power_state=POWER_STATE,
    target_temperature=RAVELLI_TARGET_TEMPERATURE,
    power_level=POWER_LEVEL,
    state_registers=(
        RAVELLI_KTR_ROOM_TEMPERATURE,
        POWER_STATE,
        ALARM_BITS,
        RAVELLI_TARGET_TEMPERATURE,
        POWER_LEVEL,
    ),
    # Register 3 holds the alarm number: 7 with "AL7" (filling hatch open).
    alarm_bits=ALARM_BITS,
    alarm_codes={7: StoveAlarm.OPEN_PELLET_COMPARTMENT},
    power_requests=RAVELLI_POWER_REQUESTS,
    power_toggle_request=None,
    source=f"{_RAVELLI_SOURCE}; capture in its issue 9 (Ravelli Olympia)",
    verified_on="",
    stoves=("Ravelli: Olympia",),
    matches=ravelli_board(5, _KTR_REGISTERS),
)

PARAMS_RAVELLI_KTR_AIR_BLDC = Profile(
    name="params_ravelli_ktr_air_bldc",
    dialect="params",
    status=RavelliKtrBldcStatus,
    power_state=POWER_STATE,
    target_temperature=RAVELLI_TARGET_TEMPERATURE,
    power_level=POWER_LEVEL,
    state_registers=(
        RAVELLI_KTR_ROOM_TEMPERATURE,
        POWER_STATE,
        RAVELLI_TARGET_TEMPERATURE,
        POWER_LEVEL,
    ),
    power_requests=RAVELLI_POWER_REQUESTS,
    power_toggle_request=None,
    source=(
        f"{_RAVELLI_SOURCE}; captures in its issues 1 and 10 (Ravelli Flexi 7"
        " and 9); grevaillot/dev.ppp0.poele (WTFPL), SPEC.md"
    ),
    verified_on="",
    stoves=("Ravelli: Flexi 7", "Ravelli: Flexi 9"),
    matches=ravelli_board(8, _KTR_REGISTERS),
)

RAVELLI_PROFILES = (
    PARAMS_RAVELLI_AIR_RDS,
    PARAMS_RAVELLI_KTR_AIR,
    PARAMS_RAVELLI_KTR_AIR_BLDC,
    PARAMS_RAVELLI_KTR_HYDRO,
)

# Module model 5 ("AIR" in ``stoveName``) with firmware 0.17: answers without
# ``bk`` and without scales, the set point in whole degrees (key=019 has no
# divisor either), the room in half degrees. Seen by notarobot63/thermorossi-ha
# (MIT, issues 1, 5 and 8, Stufe a Pellet Italia stove) and
# WieserJulian/WINET-Stove (MIT), with the same register list.
MODEL5_TARGET_TEMPERATURE = Register(
    "target_temperature", "param", 50, fmt=float, minimum=7, maximum=40
)


def is_model5_air_board(payload: Mapping[str, object]) -> bool:
    """Tell whether a category 2 answer comes from the board of PARAMS_MODEL5_AIR."""
    return (
        payload.get("model") == 5
        and payload.get("stoveName") == "AIR"
        and "bk" not in payload
        and "setTempDiv" not in payload
        and _row_ids(payload) == frozenset({0, 2, 3, 50, 51, 199})
    )


PARAMS_MODEL5_AIR = Profile(
    name="params_model5_air",
    dialect="params",
    status=PowerState,
    power_state=POWER_STATE,
    target_temperature=MODEL5_TARGET_TEMPERATURE,
    power_level=POWER_LEVEL,
    state_registers=(
        ROOM_TEMPERATURE,
        POWER_STATE,
        ALARM_BITS,
        MODEL5_TARGET_TEMPERATURE,
        POWER_LEVEL,
    ),
    alarm_bits=ALARM_BITS,
    alarm_names=ALARM_BIT_NAMES,
    alarm_clear_request=None,
    source=(
        "notarobot63/thermorossi-ha (MIT): diagnostics in issues 1 and 5 (set"
        " point written from Home Assistant, shown halved before its fix, then"
        " right); WieserJulian/WINET-Stove (MIT): README answer and register map"
    ),
    verified_on="",
    stoves=("Stufe a Pellet Italia",),
    matches=is_model5_air_board,
)

# Fallback for a board no profile recognises: the registers every "params"
# board seen so far holds (status 2, room 0, set point 50, power 51), with the
# scales of PARAMS_MODEL1 unless the module sends its own. Values may be wrong
# on such a board (several keep the room temperature elsewhere, in whole
# degrees), so nothing is ever written: no register, no power command.
PARAMS_GENERIC = Profile(
    name="params_generic",
    dialect="params",
    status=PowerState,
    power_state=POWER_STATE,
    target_temperature=TARGET_TEMPERATURE,
    power_level=POWER_LEVEL,
    state_registers=(ROOM_TEMPERATURE, POWER_STATE, TARGET_TEMPERATURE, POWER_LEVEL),
    power_toggle_request=None,
    source="registers common to the params boards reported by other projects",
    verified_on="",
    writable=False,
)


def decode_alarms(power_state: StoveStatus, bits: int) -> frozenset[StoveAlarm]:
    """Alarms set in register 3; it means nothing outside alarm states."""
    return PARAMS_MODEL1.decode_alarms(power_state, bits)


def _positive(payload: Mapping[str, object], key: str) -> float | None:
    value = payload.get(key)
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
        return value
    return None


def with_module_scales(profile: Profile, payload: Mapping[str, object]) -> Profile:
    """Apply the scales some firmwares send along with the values.

    Firmware 0.79 answers with ``tempDiv`` (room temperature), ``setTempDiv``
    (set point) and ``numPower`` (highest power level), as the module web
    application reads them (reported by notarobot63/thermorossi-ha). Firmware
    0.42 sends none: the profile's own scales apply.
    """
    temp_div = _positive(payload, "tempDiv")
    set_temp_div = _positive(payload, "setTempDiv")
    num_power = _positive(payload, "numPower")
    if temp_div is None and set_temp_div is None and num_power is None:
        return profile
    replaced: dict[Register, Register] = {}
    room = next(
        (reg for reg in profile.state_registers if reg.name == "air_temperature"),
        None,
    )
    if temp_div is not None and room is not None:
        replaced[room] = dataclasses.replace(room, scale=temp_div)
    if set_temp_div is not None:
        reg = profile.target_temperature
        replaced[reg] = dataclasses.replace(reg, scale=set_temp_div)
    if num_power is not None:
        reg = profile.power_level
        replaced[reg] = dataclasses.replace(reg, maximum=max(1, int(num_power)))

    def swap(reg: Register) -> Register:
        return replaced.get(reg, reg)

    return dataclasses.replace(
        profile,
        target_temperature=swap(profile.target_temperature),
        power_level=swap(profile.power_level),
        state_registers=tuple(swap(reg) for reg in profile.state_registers),
    )


def _int_or_none(values: Mapping[str, Value], name: str) -> int | None:
    value = values.get(name)
    return None if value is None else int(value)


def _bool_or_none(values: Mapping[str, Value], name: str) -> bool | None:
    value = values.get(name)
    return None if value is None else bool(value)


def _float_or_none(values: Mapping[str, Value], name: str) -> float | None:
    value = values.get(name)
    return None if value is None else float(value)


def _extractor_speed(status: StoveStatus, values: Mapping[str, Value]) -> int | None:
    speed = _int_or_none(values, "fan_speed")
    # A stopped extractor reads 0, which decodes to the offset alone.
    return 0 if speed is not None and status.is_off else speed


class ParamsDialect:
    """Registers listed as ``[id, value]`` pairs, one category per request."""

    name = "params"
    # The default (first) profile, the recognised ones, then the fallback.
    profiles: tuple[Profile, ...] = (
        PARAMS_MODEL1,
        PARAMS_MODEL0,
        PARAMS_MODEL5_AIR,
        *RAVELLI_PROFILES,
        PARAMS_GENERIC,
    )

    def matches(self, payload: Mapping[str, object]) -> bool:
        return isinstance(payload.get("params"), list)

    def select_profile(self, payload: Mapping[str, object]) -> Profile:
        for profile in self.profiles:
            if profile.matches is not None and profile.matches(payload):
                return with_module_scales(profile, payload)
        _LOGGER.warning(
            "Stove board not recognised (module model %r, customisation code %r):"
            " read only, with the %s profile; values may be wrong. Please report"
            " the module answers (python -m aiowinet report)",
            payload.get("model"),
            payload.get("custom"),
            PARAMS_GENERIC.name,
        )
        return with_module_scales(PARAMS_GENERIC, payload)

    def parse_registers(
        self, payload: Mapping[str, object], category: int
    ) -> dict[RegisterKey, int]:
        answered = payload.get("cat")
        if answered is not None and answered != category:
            raise PelletStoveResponseError(
                f"Asked for category {category}, the stove answered {answered}"
            )
        rows = payload.get("params")
        if not isinstance(rows, list):
            raise PelletStoveResponseError("Invalid register array")
        result: dict[RegisterKey, int] = {}
        for row in rows:
            if (
                not isinstance(row, list)
                or len(row) < 2
                or type(row[0]) is not int
                or type(row[1]) is not int
            ):
                raise PelletStoveResponseError("Invalid register row")
            result[("param", row[0])] = row[1]
        return result

    def write_request(self, reg: Register, raw: int) -> dict[str, str]:
        # The module web application writes every register with memory=1.
        return {
            "key": API_KEY_SET_REGISTER,
            "memory": "1",
            "regId": str(reg.reg_id),
            "value": str(raw),
        }

    def build_state(
        self, profile: Profile, values: Mapping[str, Value], include_diagnostics: bool
    ) -> StoveState:
        status = profile.status(int(values[profile.power_state.name]))
        alarms = (
            None
            if profile.alarm_bits is None
            else profile.decode_alarms(status, int(values[profile.alarm_bits.name]))
        )
        return StoveState(
            air_temperature=float(values["air_temperature"]),
            flue_temperature=_int_or_none(values, "flue_temperature"),
            power_state=status,
            current_power=_int_or_none(values, "current_power"),
            fan_speed=_extractor_speed(status, values),
            target_temperature=float(values[profile.target_temperature.name]),
            power_level=int(values[profile.power_level.name]),
            standby_mode=_bool_or_none(values, "standby_mode"),
            buzzer=_bool_or_none(values, "buzzer"),
            enable_fan=None,
            fan2_regulation=None,
            fan3_regulation=None,
            alarms=alarms,
            room_fan=_int_or_none(values, "room_fan"),
            water_temperature=_float_or_none(values, "water_temperature"),
            water_target_temperature=_float_or_none(values, "water_target_temperature"),
        )


PARAMS = ParamsDialect()
