"""The "registers" dialect, spoken by Thermorossi stoves. Experimental.

Answer to ``key=020&category=N``::

    {"registers": [[index, value], ...], ...}

Category 1 holds the state, category 2 the weekly schedule (registers 24 to
65). Seen on module firmwares 0.73 and 0.81. Writes are
``key=002&regId=N&value=V&result=false``, as the module web application sends
them.

The ``thermorossi`` profile is the register map of notarobot63's
thermorossi-ha (MIT), ``const.py``, with the status table and alarm bits of
the module web application. No stove has confirmed it through this library
yet: reports from owners are welcome.

What other projects report and is not used yet (facts only):

- Thermorossi IDRA 21 (hydro), firmware 0.81: status in register 6 (low byte
  phase, bit 256 pump, bit 2048 automatic mode); water temperature register
  18; water set point register 112 (65 to 73). Source:
  superzu/hydrostove-thermorossi-ha (MIT).
- Thermorossi Slimquadro 9 Evo: same room temperature, set point and power
  registers; chrono flag in register 7. Source: igorsko/winnet_stove
  (GPL-3.0: facts only, no code).
- Clock register 22 = day x 2048 + hours x 64 + minutes; flags register 7:
  bit 0 schedule active, bit 6 room control, bit 7 eco mode.

See WINET-API.md for the protocol reference.
"""

from collections.abc import Mapping

from .._profile import PowerSwitch, Profile
from .._register import Register, Value
from ..const import API_KEY_SET_REGISTER
from ..exceptions import PelletStoveResponseError
from ..models import Activity, StoveAlarm, StoveState, StoveStatus
from .base import RegisterKey


class ThermorossiStatus(StoveStatus):
    """Status table of Thermorossi boards (register 6, low byte)."""

    OFF = 0
    OFF_1 = 1
    START = 2
    WORK = 3
    WAIT_ON = 4
    TEMPERATURE_REACHED = 5
    NO_PROGRAM = 6
    WAIT_TIME = 7
    STOP = 8
    SUN_OUT = 9

    @classmethod
    def describe(cls, code: int) -> tuple[str, Activity] | None:
        return _THERMOROSSI_STATUSES.get(code)


# Labels from thermorossi-ha; activities from the states it reports as active
# (2 to 6) and as an error stop (8).
_THERMOROSSI_STATUSES: dict[int, tuple[str, Activity]] = {
    0: ("off", Activity.OFF),
    1: ("off", Activity.OFF),
    2: ("start", Activity.STARTING),
    3: ("work", Activity.ON),
    4: ("wait_on", Activity.ON),
    5: ("temp_ok", Activity.ON),
    # On, but no schedule programmed ("NO PROGR." on the panel).
    6: ("no_prog", Activity.ON),
    # Waiting for the next scheduled time.
    7: ("wait_time", Activity.STANDBY),
    8: ("stop", Activity.ALARM),
    # Meaning not established: the client sends no power command in it.
    9: ("sunout", Activity.UNKNOWN),
}

# Temperatures: raw = (degrees + 18) x 4.
POWER_STATE = Register(
    "power_state", "register", 6, category=1, read_only=True, mask=0xFF
)
TARGET_TEMPERATURE = Register(
    "target_temperature",
    "register",
    15,
    category=1,
    minimum=7,
    maximum=30,
    fmt=float,
    scale=0.25,
    offset=-18,
)
ROOM_TEMPERATURE = Register(
    "air_temperature",
    "register",
    16,
    category=1,
    read_only=True,
    fmt=float,
    scale=0.25,
    offset=-18,
)
# Power level, read 0 to 5. Written 1 to 5 only: on the IDRA 21, 0 stops the
# stove and 5 is the automatic mode (superzu/hydrostove-thermorossi-ha), so a
# level setting never doubles as an off command.
POWER_LEVEL = Register("power_level", "register", 12, category=1, minimum=1, maximum=5)
FAN_LEVEL = Register("fan_level", "register", 13, category=1, minimum=1, maximum=6)
FLUE_TEMPERATURE = Register(
    "flue_temperature", "register", 21, category=1, read_only=True
)
PELLET_RESERVE = Register("pellet_reserve", "register", 10, category=1, read_only=True)
# On and off: absolute writes, 0x5A00 on and 0xA500 off (bitwise complements).
POWER_COMMAND = Register("power_command", "register", 1, category=1)
ALARM_LOW = Register("alarm_bits", "register", 8, category=1, read_only=True)
ALARM_HIGH = Register("alarm_bits_high", "register", 9, category=1, read_only=True)

STATE_REGISTERS = (
    POWER_STATE,
    TARGET_TEMPERATURE,
    ROOM_TEMPERATURE,
    POWER_LEVEL,
    FAN_LEVEL,
    FLUE_TEMPERATURE,
    PELLET_RESERVE,
    ALARM_LOW,
    ALARM_HIGH,
)

# Alarm bits of registers 8 (low word) and 9 (high word), lowest first.
ALARM_NAMES = (
    StoveAlarm.NO_PELLETS,
    StoveAlarm.FAILED_IGNITION,
    StoveAlarm.FLUE_BLOCKED,
    StoveAlarm.MAX_TEMPERATURE,
    StoveAlarm.SMOKE_PROBE_FAILURE,
    StoveAlarm.EXTRACTOR_SPEED,
    StoveAlarm.EXTRACTOR_MALFUNCTION,
    StoveAlarm.SEISMIC,
    StoveAlarm.PROBE_S1_FAILURE,
    StoveAlarm.PROBE_S2_FAILURE,
    StoveAlarm.PROBE_ACS_FAILURE,
    StoveAlarm.PROBE_STA_FAILURE,
    StoveAlarm.CLEANING_MOTOR,
    StoveAlarm.ASH_DRAWER_FULL,
    StoveAlarm.ASH_DRAWER_MISSING,
    StoveAlarm.DISPLAY_TIMEOUT,
    StoveAlarm.PROBE_STG_FAILURE,
)

THERMOROSSI = Profile(
    name="thermorossi",
    dialect="registers",
    status=ThermorossiStatus,
    power_state=POWER_STATE,
    target_temperature=TARGET_TEMPERATURE,
    power_level=POWER_LEVEL,
    fan_level=FAN_LEVEL,
    state_registers=STATE_REGISTERS,
    alarm_bits=ALARM_LOW,
    alarm_names=ALARM_NAMES,
    alarms_in_every_status=True,
    # On and off are absolute writes of register 1 on these boards, not a
    # toggle; turning off clears an alarm, as thermorossi-ha reports.
    power_switch=PowerSwitch(
        POWER_COMMAND, on=0x5A00, off=0xA500, off_clears_alarm=True
    ),
    power_toggle_request=None,
    alarm_clear_request=None,
    # Seen on real stoves by other projects (no raw answer published): status
    # 1 (off), set point 15, power 12, fan 13 (levels 1 to 5) and flue 21, in
    # tchoinard38/gladys-winet (MIT, test/devices.test.js) and
    # igorsko/winnet_stove (GPL-3.0, facts only); register 1 on and off in
    # daily use by the author of thermorossi-ha. Never seen: other statuses,
    # alarm bits, a pellet reserve other than 0, fan level 6.
    source="notarobot63/thermorossi-ha (MIT), const.py",
    verified_on="",
    # Not the IDRA 21 (hydro): there register 15 is a constant, on and off are
    # written to the power register 12, and register 1, written here for on
    # and off, has no known meaning (superzu/hydrostove-thermorossi-ha).
    stoves=("Thermorossi: Slimquadro 9 Evo",),
)


class RegistersDialect:
    """Registers listed as ``[index, value]`` pairs, one category per request."""

    name = "registers"
    profiles: tuple[Profile, ...] = (THERMOROSSI,)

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
        if profile.alarm_bits is not None:
            bits = int(values[profile.alarm_bits.name])
            bits |= int(values.get("alarm_bits_high", 0)) << 16
            alarms = profile.decode_alarms(status, bits)
        room = values.get("air_temperature")
        flue = values.get("flue_temperature")
        reserve = values.get("pellet_reserve")
        fan = values.get("fan_level")
        # A raw 0 means "no probe": decoded, it would read -18 degrees.
        if room is not None and room == ROOM_TEMPERATURE.offset:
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


REGISTERS = RegistersDialect()
