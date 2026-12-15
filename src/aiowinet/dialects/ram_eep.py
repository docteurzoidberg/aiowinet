"""The "ram/eep" dialect: RAM and EEPROM addresses of a Micronova stove board.

Answer to ``key=020&category=N``::

    {"ram": [[0, address, value, cat], ...], "eep": [[1, address, value, cat], ...]}
"""

from collections.abc import Mapping

from .._profile import AlarmBits, Profile
from .._register import Memory, Register, Value
from ..const import API_KEY_SET_REGISTER
from ..exceptions import PelletStoveResponseError
from ..models import FanRegulation, PowerState, StoveState
from .base import RegisterKey
from .params import ALARM_BIT_NAMES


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
# Alarm bits of Bestove boards (bit 0 first, as ALARM_BIT_NAMES); other boards
# of this dialect report the last alarm in EEPROM 224 instead.
ALARM_BITS = Register("alarm_bits", "ram", 51, read_only=True)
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
# Module model and customisation code of the Bestove board, as its module
# sends them with each register answer.
BESTOVE_MODEL = 3
BESTOVE_CUSTOM_CODE = "731"


def is_bestove_board(payload: Mapping[str, object]) -> bool:
    """Tell whether a register answer comes from a Bestove board."""
    model = payload.get("model")
    return (
        type(model) is int
        and model == BESTOVE_MODEL
        and payload.get("ccode") == BESTOVE_CUSTOM_CODE
    )


RAM_EEP_MICRONOVA = Profile(
    name="ram_eep_micronova",
    dialect="ram_eep",
    status=PowerState,
    power_state=POWER_STATE,
    target_temperature=TARGET_TEMPERATURE,
    power_level=POWER_LEVEL,
    state_registers=COMMON_REGISTERS + PREFERENCE_REGISTERS,
    diagnostic_registers=DIAGNOSTIC_REGISTERS,
    # Clearing an alarm is not established for this dialect yet (the toggle,
    # or key=025?).
    source="aiowinet 1.x register map",
    verified_on="the aiowinet 1.x author's stove (model not documented)",
    stoves=("Duepi: EVO",),
)

RAM_EEP_BESTOVE = Profile(
    name="ram_eep_bestove",
    dialect="ram_eep",
    status=PowerState,
    power_state=POWER_STATE,
    target_temperature=TARGET_TEMPERATURE,
    power_level=POWER_LEVEL,
    # Category 2 only: the other categories of this board were never published.
    state_registers=COMMON_REGISTERS + (ALARM_BITS,),
    alarm_register=AlarmBits(ALARM_BITS, ALARM_BIT_NAMES),
    source=(
        "renebigot/homebridge-plugin-bestove-winet and cesar7delta/homebridge-bestove"
        " (Apache-2.0), bestove_api.md: category 2 answer of a Bestove module"
        " (model 3, ccode 731) with its status and alarm tables; water temperature"
        " in RAM 3 (not read here). The plugins write the set point (EEPROM 125)"
        " and the power (EEPROM 127) and toggle with key=022: not sent here yet"
    ),
    verified_on="",
    stoves=("Bestove",),
    matches=is_bestove_board,
    # Read only until a Bestove owner confirms the writes through this library.
    writable=False,
)


class RamEepDialect:
    """Micronova RAM/EEPROM registers, as served by the module."""

    name = "ram_eep"
    # The first profile is the default one: boards no other profile recognises.
    profiles: tuple[Profile, ...] = (RAM_EEP_MICRONOVA, RAM_EEP_BESTOVE)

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


RAM_EEP = RamEepDialect()
