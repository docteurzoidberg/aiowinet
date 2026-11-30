"""The "params" dialect, spoken for instance by Invicta, Ravelli and Piazzetta stoves.

Answer to ``key=020&category=N``::

    {"params": [[id, value], ...], "cat": N, "signal": 0-4, "model": 1, ...}

Register map of module model 1, from the module's own web application and
verified on an Invicta Fontica 8 (module firmware 0.42). Other module models
and stove boards may use other registers: a missing register is reported as
an error rather than guessed. See WINET-API.md for the protocol reference.
"""

from collections.abc import Mapping

from .._register import Register, Value
from ..const import API_KEY_SET_REGISTER, API_KEY_TOGGLE_POWER
from ..exceptions import PelletStoveResponseError
from ..models import ALARM_STATES, PowerState, StoveAlarm, StoveState
from .base import RegisterKey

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


def decode_alarms(power_state: PowerState, bits: int) -> frozenset[StoveAlarm]:
    """Alarms set in register 3; it means nothing outside alarm states."""
    if power_state not in ALARM_STATES:
        return frozenset()
    return frozenset(
        name for bit, name in enumerate(ALARM_BIT_NAMES) if bits & (1 << bit)
    )


class ParamsDialect:
    """Registers listed as ``[id, value]`` pairs, one category per request."""

    name = "params"
    power_state = POWER_STATE
    target_temperature = TARGET_TEMPERATURE
    power_level = POWER_LEVEL
    room_fan: Register | None = ROOM_FAN
    # The power toggle: in alarm it clears the alarm and starts the final
    # cleaning, as the stove's panel and the module web application do.
    alarm_clear_request: Mapping[str, str] | None = {"key": API_KEY_TOGGLE_POWER}

    def matches(self, payload: Mapping[str, object]) -> bool:
        return isinstance(payload.get("params"), list)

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

    def state_registers(self, include_diagnostics: bool) -> tuple[Register, ...]:
        return REGISTERS

    def build_state(
        self, values: Mapping[str, Value], include_diagnostics: bool
    ) -> StoveState:
        power_state = PowerState(int(values["power_state"]))
        return StoveState(
            air_temperature=float(values["air_temperature"]),
            flue_temperature=None,
            power_state=power_state,
            current_power=None,
            fan_speed=None,
            target_temperature=float(values["target_temperature"]),
            power_level=int(values["power_level"]),
            standby_mode=bool(values["standby_mode"]),
            buzzer=bool(values["buzzer"]),
            enable_fan=None,
            fan2_regulation=None,
            fan3_regulation=None,
            alarms=decode_alarms(power_state, int(values["alarm_bits"])),
            room_fan=int(values["room_fan"]),
        )


PARAMS = ParamsDialect()
