"""The "ram/eep" dialect: RAM and EEPROM addresses of a Micronova stove board.

Answer to ``key=020&category=N``::

    {"ram": [[0, address, value, cat], ...], "eep": [[1, address, value, cat], ...]}
"""

from collections.abc import Mapping

from .._profile import Profile
from .._register import Memory, Register, Value
from ..const import API_KEY_SET_REGISTER
from ..exceptions import PelletStoveResponseError
from ..models import FanRegulation, PowerState, StoveState
from .base import RegisterKey


def unpack_fans(raw: int) -> tuple[FanRegulation | None, FanRegulation | None]:
    options = tuple(FanRegulation)
    low, high = raw % 16, raw // 16
    return (
        options[low] if 0 <= low < len(options) else None,
        options[high] if 0 <= high < len(options) else None,
    )


def pack_fans(fan2: FanRegulation, fan3: FanRegulation) -> int:
    options = tuple(FanRegulation)
    return options.index(fan2) + 16 * options.index(fan3)


def _valid_packed_fans(raw: int) -> bool:
    return None not in unpack_fans(raw)


AIR_TEMPERATURE = Register(
    "air_temperature", "ram", 1, fmt=float, read_only=True, scale=0.5
)
FLUE_TEMPERATURE = Register("flue_temperature", "ram", 2, read_only=True, offset=30)
POWER_STATE = Register("power_state", "ram", 33, read_only=True)
CURRENT_POWER = Register("current_power", "ram", 52, read_only=True)
FAN_SPEED = Register("fan_speed", "ram", 55, read_only=True, scale=10, offset=250)
TARGET_TEMPERATURE = Register("target_temperature", "eep", 125, minimum=7, maximum=40)
POWER_LEVEL = Register("power_level", "eep", 127, minimum=1, maximum=5)
LAST_ALARM = Register("last_alarm", "eep", 224, category=5, read_only=True)
TOTAL_HOURS = Register(
    "total_hours", "eep", 234, category=5, read_only=True, high_byte_reg_id=235
)
PARTIAL_HOURS = Register(
    "partial_hours", "eep", 236, category=5, read_only=True, high_byte_reg_id=237
)
IGNITION_COUNT = Register(
    "ignition_count", "eep", 238, category=5, read_only=True, high_byte_reg_id=239
)
STANDBY_MODE = Register("standby_mode", "eep", 77, category=11, fmt=bool)
BUZZER = Register("buzzer", "eep", 78, category=11, fmt=bool)
ENABLE_FAN = Register("enable_fan", "eep", 80, category=11, fmt=bool)
FAN_REGULATION = Register(
    "fan_regulation",
    "eep",
    126,
    category=11,
    minimum=0,
    maximum=102,
    raw_check=_valid_packed_fans,
)
COMMON_REGISTERS = (
    AIR_TEMPERATURE,
    FLUE_TEMPERATURE,
    POWER_STATE,
    CURRENT_POWER,
    FAN_SPEED,
    TARGET_TEMPERATURE,
    POWER_LEVEL,
)
PREFERENCE_REGISTERS = (STANDBY_MODE, BUZZER, ENABLE_FAN, FAN_REGULATION)
DIAGNOSTIC_REGISTERS = (LAST_ALARM, TOTAL_HOURS, PARTIAL_HOURS, IGNITION_COUNT)
REGISTERS = COMMON_REGISTERS + PREFERENCE_REGISTERS + DIAGNOSTIC_REGISTERS


RAM_EEP_MICRONOVA = Profile(
    name="ram_eep_micronova",
    dialect="ram_eep",
    status=PowerState,
    power_state=POWER_STATE,
    target_temperature=TARGET_TEMPERATURE,
    power_level=POWER_LEVEL,
    state_registers=COMMON_REGISTERS + PREFERENCE_REGISTERS,
    diagnostic_registers=DIAGNOSTIC_REGISTERS,
    # Not established for this dialect yet (the toggle, or key=025?).
    alarm_clear_request=None,
    source="aiowinet 1.x register map",
    verified_on="the aiowinet 1.x author's stove (model not documented)",
    stoves=("Duepi: EVO", "Bestove"),
)


class RamEepDialect:
    """Micronova RAM/EEPROM registers, as served by the module."""

    name = "ram_eep"
    profiles: tuple[Profile, ...] = (RAM_EEP_MICRONOVA,)

    def matches(self, payload: Mapping[str, object]) -> bool:
        return isinstance(payload.get("ram"), list) or isinstance(
            payload.get("eep"), list
        )

    def select_profile(self, payload: Mapping[str, object]) -> Profile:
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
        fan2, fan3 = unpack_fans(int(values["fan_regulation"]))
        off = power_state.is_off or not power_state.is_known
        return StoveState(
            air_temperature=float(values["air_temperature"]),
            flue_temperature=0 if off else int(values["flue_temperature"]),
            power_state=power_state,
            current_power=0 if off else int(values["current_power"]),
            fan_speed=0 if off else int(values["fan_speed"]),
            target_temperature=float(values[profile.target_temperature.name]),
            power_level=int(values[profile.power_level.name]),
            standby_mode=bool(values["standby_mode"]),
            buzzer=bool(values["buzzer"]),
            enable_fan=bool(values["enable_fan"]),
            fan2_regulation=fan2,
            fan3_regulation=fan3,
            last_alarm=int(values["last_alarm"]) if include_diagnostics else None,
            total_hours=int(values["total_hours"]) if include_diagnostics else None,
            partial_hours=int(values["partial_hours"]) if include_diagnostics else None,
            ignition_count=int(values["ignition_count"])
            if include_diagnostics
            else None,
        )


RAM_EEP = RamEepDialect()
