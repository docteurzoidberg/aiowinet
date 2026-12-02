"""The "params" dialect, spoken for instance by Invicta, Ravelli and Piazzetta stoves.

Answer to ``key=020&category=N``::

    {"params": [[id, value], ...], "cat": N, "signal": 0-4, "model": 1, ...}

Register map of module model 1, from the module's own web application and
verified on an Invicta Fontica 8 (module firmware 0.42). Other module models
and stove boards may use other registers: a missing register is reported as
an error rather than guessed. See WINET-API.md for the protocol reference.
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
)


def decode_alarms(power_state: StoveStatus, bits: int) -> frozenset[StoveAlarm]:
    """Alarms set in register 3; it means nothing outside alarm states."""
    return PARAMS_MODEL1.decode_alarms(power_state, bits)


# Customisation code (model variant) whose tables this profile decodes; the
# module web application switches tables for about a hundred other codes.
DEFAULT_CUSTOM_CODE = 65535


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
    profiles: tuple[Profile, ...] = (PARAMS_MODEL1,)

    def matches(self, payload: Mapping[str, object]) -> bool:
        return isinstance(payload.get("params"), list)

    def select_profile(self, payload: Mapping[str, object]) -> Profile:
        model = payload.get("model")
        if model != 1:
            _LOGGER.warning(
                "Module model %r: reading it with the %s profile, verified on"
                " module model 1 only",
                model,
                PARAMS_MODEL1.name,
            )
        custom = payload.get("custom")
        if custom not in (None, DEFAULT_CUSTOM_CODE):
            _LOGGER.warning(
                "Module customisation code %r: statuses and alarms are decoded"
                " with the tables of code %d, and may be named wrongly",
                custom,
                DEFAULT_CUSTOM_CODE,
            )
        return with_module_scales(PARAMS_MODEL1, payload)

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
