"""The "ram/eep" dialect: RAM and EEPROM addresses of a Micronova stove board.

Answer to ``key=020&category=N``::

    {"ram": [[0, address, value, cat], ...], "eep": [[1, address, value, cat], ...]}

The register maps are in ``aiowinet.profiles.micronova``.
"""

from collections.abc import Mapping

from .._profile import Profile
from .._register import Memory, Register, Value
from ..const import API_KEY_SET_REGISTER
from ..exceptions import PelletStoveResponseError
from ..models import StoveState
from ..profiles import RAM_EEP_MICRONOVA, RAM_EEP_PROFILES
from ..profiles.micronova import unpack_fans
from .base import RegisterKey


class RamEepDialect:
    """Micronova RAM/EEPROM registers, as served by the module."""

    name = "ram_eep"
    # The first profile is the default one: boards no other profile recognises.
    profiles: tuple[Profile, ...] = RAM_EEP_PROFILES

    def matches(self, payload: Mapping[str, object]) -> bool:
        return isinstance(payload.get("ram"), list) or isinstance(
            payload.get("eep"), list
        )

    def select_profile(self, payload: Mapping[str, object]) -> Profile:
        for profile in self.profiles:
            if profile.matches is not None and profile.matches(payload):
                return profile
        return RAM_EEP_MICRONOVA

    def parse_registers(
        self, payload: Mapping[str, object], category: int
    ) -> dict[RegisterKey, int]:
        result: dict[RegisterKey, int] = {}
        for memory in ("ram", "eep"):
            rows = payload.get(memory, [])
            if not isinstance(rows, list):
                raise PelletStoveResponseError("Invalid register array")
            for row in rows:
                if (
                    not isinstance(row, list)
                    or len(row) < 3
                    or type(row[1]) is not int
                    or type(row[2]) is not int
                ):
                    raise PelletStoveResponseError("Invalid register row")
                mem: Memory = "ram" if memory == "ram" else "eep"
                result[(mem, row[1])] = row[2]
        return result

    def write_request(self, reg: Register, raw: int) -> dict[str, str]:
        return {
            "key": API_KEY_SET_REGISTER,
            "memory": "0" if reg.memory == "ram" else "1",
            "regId": str(reg.reg_id),
            "value": str(raw),
        }

    def build_state(
        self, profile: Profile, values: Mapping[str, Value], include_diagnostics: bool
    ) -> StoveState:
        power_state = profile.status(int(values[profile.power_state.name]))
        # Preferences and diagnostics are absent from the profiles that do not
        # read them: those fields are then None.
        fans = values.get("fan_regulation")
        fan2, fan3 = (None, None) if fans is None else unpack_fans(int(fans))
        off = power_state.is_off or not power_state.is_known
        alarm_register = profile.alarm_register
        alarms = (
            None
            if alarm_register is None
            else profile.decode_alarms(
                power_state, int(values[alarm_register.register.name])
            )
        )

        def optional_int(name: str) -> int | None:
            value = values.get(name) if include_diagnostics else None
            return None if value is None else int(value)

        def optional_bool(name: str) -> bool | None:
            value = values.get(name)
            return None if value is None else bool(value)

        return StoveState(
            air_temperature=float(values["air_temperature"]),
            flue_temperature=0 if off else int(values["flue_temperature"]),
            power_state=power_state,
            current_power=0 if off else int(values["current_power"]),
            fan_speed=0 if off else int(values["fan_speed"]),
            target_temperature=float(values[profile.target_temperature.name]),
            power_level=int(values[profile.power_level.name]),
            standby_mode=optional_bool("standby_mode"),
            buzzer=optional_bool("buzzer"),
            enable_fan=optional_bool("enable_fan"),
            fan2_regulation=fan2,
            fan3_regulation=fan3,
            last_alarm=optional_int("last_alarm"),
            total_hours=optional_int("total_hours"),
            partial_hours=optional_int("partial_hours"),
            ignition_count=optional_int("ignition_count"),
            alarms=alarms,
        )


RAM_EEP_DIALECT = RamEepDialect()
