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
from collections.abc import Mapping

from .._profile import Profile
from .._register import Register, Value
from ..const import API_KEY_SET_REGISTER, API_KEY_TOGGLE_POWER
from ..exceptions import PelletStoveResponseError
from ..models import PowerState, StoveAlarm, StoveState, StoveStatus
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
    matches=is_model0_default_board,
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


class ParamsDialect:
    """Registers listed as ``[id, value]`` pairs, one category per request."""

    name = "params"
    # The default (first) profile, the recognised ones, then the fallback.
    profiles: tuple[Profile, ...] = (PARAMS_MODEL1, PARAMS_MODEL0, PARAMS_GENERIC)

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
            fan_speed=_int_or_none(values, "fan_speed"),
            target_temperature=float(values[profile.target_temperature.name]),
            power_level=int(values[profile.power_level.name]),
            standby_mode=_bool_or_none(values, "standby_mode"),
            buzzer=_bool_or_none(values, "buzzer"),
            enable_fan=None,
            fan2_regulation=None,
            fan3_regulation=None,
            alarms=alarms,
            room_fan=_int_or_none(values, "room_fan"),
        )


PARAMS = ParamsDialect()
