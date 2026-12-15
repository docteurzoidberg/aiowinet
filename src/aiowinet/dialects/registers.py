"""The "registers" dialect, spoken by Thermorossi stoves. Experimental.

Answer to ``key=020&category=N``::

    {"registers": [[index, value], ...], ...}

Category 1 holds the state, category 2 the weekly schedule (registers 24 to
65). Seen on module firmwares 0.73 and 0.81. Writes are
``key=002&regId=N&value=V&result=false``, as the module web application sends
them. The register map is in ``aiowinet.profiles.thermorossi``. See
WINET-API.md for the protocol reference.
"""

from collections.abc import Mapping

from .._profile import Profile
from .._register import Register, Value
from ..const import API_KEY_SET_REGISTER
from ..exceptions import PelletStoveResponseError
from ..models import StoveState
from ..profiles import REGISTERS_PROFILES, THERMOROSSI
from ..profiles.thermorossi import THERMOROSSI_AIR_TEMPERATURE
from .base import RegisterKey


class RegistersDialect:
    """Registers listed as ``[index, value]`` pairs, one category per request."""

    name = "registers"
    profiles: tuple[Profile, ...] = REGISTERS_PROFILES

    def matches(self, payload: Mapping[str, object]) -> bool:
        return isinstance(payload.get("registers"), list)

    def select_profile(self, payload: Mapping[str, object]) -> Profile:
        return THERMOROSSI

    def parse_registers(
        self, payload: Mapping[str, object], category: int
    ) -> dict[RegisterKey, int]:
        rows = payload.get("registers")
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
            result[("register", row[0])] = row[1]
        return result

    def write_request(self, reg: Register, raw: int) -> dict[str, str]:
        # As the module web application sends them, "result=false" included.
        return {
            "key": API_KEY_SET_REGISTER,
            "regId": str(reg.reg_id),
            "value": str(raw),
            "result": "false",
        }

    def build_state(
        self, profile: Profile, values: Mapping[str, Value], include_diagnostics: bool
    ) -> StoveState:
        status = profile.status(int(values[profile.power_state.name]))
        alarms = None
        if profile.alarm_register is not None:
            bits = int(values[profile.alarm_register.register.name])
            bits |= int(values.get("alarm_bits_high", 0)) << 16
            alarms = profile.decode_alarms(status, bits)
        room = values.get("air_temperature")
        flue = values.get("flue_temperature")
        reserve = values.get("pellet_reserve")
        fan = values.get("fan_level")
        # A raw 0 means "no probe": decoded, it would read -18 degrees.
        if room is not None and room == THERMOROSSI_AIR_TEMPERATURE.offset:
            room = None
        return StoveState(
            air_temperature=None if room is None else float(room),
            flue_temperature=int(flue) if flue else None,
            power_state=status,
            current_power=None,
            fan_speed=None,
            target_temperature=float(values[profile.target_temperature.name]),
            power_level=int(values[profile.power_level.name]),
            standby_mode=None,
            buzzer=None,
            enable_fan=None,
            fan2_regulation=None,
            fan3_regulation=None,
            alarms=alarms,
            fan_level=None if fan is None else int(fan),
            low_pellets=None if reserve is None else bool(reserve),
        )


REGISTERS_DIALECT = RegistersDialect()
