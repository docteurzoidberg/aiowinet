"""Thermorossi boards, in the "registers" dialect. Experimental.

The ``thermorossi`` profile is the register map of notarobot63's
thermorossi-ha (MIT), ``const.py``, with the status table and alarm bits of
the module web application. The author of thermorossi-ha read a real stove
(firmware 0.73, off) with aiowinet 0.3.0 on 2026-12-22 and got the same values
as in that integration (issue 6). It stays experimental: that is the same
register map, and neither a running stove nor a command was tried. Reports
from owners are welcome.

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
"""

from collections.abc import Mapping

from .._profile import CLEAR_BY_POWER_OFF, AlarmBits, PowerSwitch, Profile
from .._register import Register
from ..models import Activity, StoveAlarm, StoveStatus
from ._answers import registers_register_ids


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
    # "Summer shutdown" (WINET_API.md of thermorossi-ha), never seen: whether the
    # stove may be lit from it is not known, so it stays unknown and the client
    # sends no power command in it.
    9: ("sunout", Activity.UNKNOWN),
}

# A temperature register at 0 has no probe behind it.
_NO_PROBE = frozenset({0})

# Temperatures: raw = (degrees + 18) x 4.
THERMOROSSI_POWER_STATE = Register(
    "power_state", "register", 6, category=1, read_only=True, mask=0xFF
)
# Set point 7 to 30 degrees, as thermorossi-ha bounds it (number.py).
THERMOROSSI_TARGET_TEMPERATURE = Register(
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
THERMOROSSI_AIR_TEMPERATURE = Register(
    "air_temperature",
    "register",
    16,
    category=1,
    read_only=True,
    fmt=float,
    scale=0.25,
    offset=-18,
    absent=_NO_PROBE,
)
# Power level, read 0 to 5. Written 1 to 5 only: on the IDRA 21, 0 stops the
# stove and 5 is the automatic mode (superzu/hydrostove-thermorossi-ha), so a
# level setting never doubles as an off command.
THERMOROSSI_POWER_LEVEL = Register(
    "power_level", "register", 12, category=1, minimum=1, maximum=5
)
THERMOROSSI_FAN_LEVEL = Register(
    "fan_level", "register", 13, category=1, minimum=1, maximum=6
)
THERMOROSSI_FLUE_TEMPERATURE = Register(
    "flue_temperature", "register", 21, category=1, read_only=True, absent=_NO_PROBE
)
THERMOROSSI_PELLET_RESERVE = Register(
    "pellet_reserve",
    "register",
    10,
    category=1,
    fmt=bool,
    read_only=True,
    field="low_pellets",
)
# On and off: absolute writes, 0x5A00 on and 0xA500 off (bitwise complements).
THERMOROSSI_POWER_COMMAND = Register(
    "power_command", "register", 1, category=1, raw_max=0xFFFF
)
THERMOROSSI_ALARM_BITS = Register(
    "alarm_bits", "register", 8, category=1, read_only=True
)
THERMOROSSI_ALARM_BITS_HIGH = Register(
    "alarm_bits_high", "register", 9, category=1, read_only=True
)

THERMOROSSI_STATE_REGISTERS = (
    THERMOROSSI_POWER_STATE,
    THERMOROSSI_TARGET_TEMPERATURE,
    THERMOROSSI_AIR_TEMPERATURE,
    THERMOROSSI_POWER_LEVEL,
    THERMOROSSI_FAN_LEVEL,
    THERMOROSSI_FLUE_TEMPERATURE,
    THERMOROSSI_PELLET_RESERVE,
    THERMOROSSI_ALARM_BITS,
    THERMOROSSI_ALARM_BITS_HIGH,
)

# Alarm bits of registers 8 (low word) and 9 (high word), lowest first.
THERMOROSSI_ALARM_NAMES = (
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

# Category 1 of the air stoves: registers 0 to 23 (24 values on the stove read by the
# author of thermorossi-ha, whose WINET_API.md names them). The IDRA 21 hydro also
# serves register 112, its water set point.
_AIR_REGISTERS = frozenset(range(24))


def is_thermorossi_air_board(payload: Mapping[str, object]) -> bool:
    """Tell whether a category 1 answer comes from a Thermorossi air stove."""
    return registers_register_ids(payload) == _AIR_REGISTERS


THERMOROSSI = Profile(
    name="thermorossi",
    dialect="registers",
    status=ThermorossiStatus,
    power_state=THERMOROSSI_POWER_STATE,
    target_temperature=THERMOROSSI_TARGET_TEMPERATURE,
    power_level=THERMOROSSI_POWER_LEVEL,
    fan_level=THERMOROSSI_FAN_LEVEL,
    state_registers=THERMOROSSI_STATE_REGISTERS,
    alarm_register=AlarmBits(
        THERMOROSSI_ALARM_BITS,
        THERMOROSSI_ALARM_NAMES,
        in_every_status=True,
        high_register=THERMOROSSI_ALARM_BITS_HIGH,
    ),
    # On and off are absolute writes of register 1 on these boards, not a
    # toggle; turning off clears an alarm, as thermorossi-ha reports.
    power=PowerSwitch(THERMOROSSI_POWER_COMMAND, on=0x5A00, off=0xA500),
    alarm_clear=CLEAR_BY_POWER_OFF,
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
    matches=is_thermorossi_air_board,
    # It does on the IDRA 21; nobody has said what an air stove does.
    power_level_may_light=True,
)
