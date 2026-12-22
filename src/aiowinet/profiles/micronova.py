"""Micronova boards: the status table and alarms most WiNET modules report,
and the register maps of the boards that use them.

- ``ram_eep`` dialect: the map of aiopelletstove 1.x (``RAM_EEP_*``), and the
  Bestove board.
- ``params`` dialect: the map of module model 1 (``PARAMS_*``), verified on an
  Invicta Fontica 8 (module firmware 0.42), and the boards of module model 0
  (firmware 0.79) and model 5 (firmware 0.17).

See WINET-API.md for the protocol reference.
"""

import dataclasses
from collections.abc import Mapping

from .._fans import valid_packed_fans
from .._profile import AlarmBits, Profile
from .._register import Register
from ..const import API_KEY_TOGGLE_POWER
from ..models import (
    BLOCKED_ACTIVITIES,
    Activity,
    StoveAlarm,
    StoveStatus,
)
from ._answers import params_register_ids


class PowerState(StoveStatus):
    """The Micronova status table, used by the Micronova boards' profiles.

    That is ``ram_eep_micronova`` and the "params" profiles of Micronova boards
    (``params_model1``, ``params_model0``...); other boards have their own
    table (``ThermorossiStatus``, the Ravelli tables).
    """

    OFF = 0
    AWAITING_FLAME_1 = 1
    AWAITING_FLAME_2 = 2
    LIGHTING = 3
    RUNNING = 4
    ASHPAN_CLEANING = 5
    FINAL_CLEANING = 6
    STANDBY = 7
    ALARM = 8
    ALARM_MEMORY = 9

    @classmethod
    def describe(cls, code: int) -> tuple[str, Activity] | None:
        return _MICRONOVA_STATUSES.get(code)


_MICRONOVA_STATUSES: dict[int, tuple[str, Activity]] = {
    0: ("off", Activity.OFF),
    1: ("awaiting_flame", Activity.STARTING),
    2: ("awaiting_flame", Activity.STARTING),
    3: ("lighting", Activity.STARTING),
    4: ("on", Activity.ON),
    5: ("on", Activity.ON),
    6: ("final_cleaning", Activity.SHUTTING_DOWN),
    7: ("standby", Activity.STANDBY),
    8: ("alarm", Activity.ALARM),
    9: ("alarm_memory", Activity.ALARM),
}
ALARM_STATES = frozenset(state for state in PowerState if state.is_alarm)
TOGGLE_BLOCKED_STATES = frozenset(
    state for state in PowerState if state.activity in BLOCKED_ACTIVITIES
)

# Alarm bits of the Micronova boards (register 3 of "params" boards, RAM 51 of
# Bestove boards), lowest first; they mean something in alarm states only.
MICRONOVA_ALARM_NAMES = (
    StoveAlarm.SMOKE_PROBE_FAILURE,
    StoveAlarm.SMOKE_OVERTEMPERATURE,
    StoveAlarm.EXTRACTOR_MALFUNCTION,
    StoveAlarm.FAILED_IGNITION,
    StoveAlarm.NO_PELLETS,
    StoveAlarm.LACK_OF_PRESSURE,
    StoveAlarm.THERMAL_SAFETY,
    StoveAlarm.OPEN_PELLET_COMPARTMENT,
)

# ---------------------------------------------------------------- ram_eep map

# aiopelletstove 1.x gives 0 for these values when the stove is off or in an
# unknown status: the board keeps the last ones.
_STALE_WHEN_OFF = frozenset({Activity.OFF, Activity.UNKNOWN})

RAM_EEP_AIR_TEMPERATURE = Register(
    "air_temperature", "ram", 1, fmt=float, read_only=True, scale=0.5
)
RAM_EEP_FLUE_TEMPERATURE = Register(
    "flue_temperature", "ram", 2, read_only=True, offset=30, zero_in=_STALE_WHEN_OFF
)
RAM_EEP_POWER_STATE = Register("power_state", "ram", 33, read_only=True)
# Alarm bits of Bestove boards (bit 0 first, as MICRONOVA_ALARM_NAMES); other boards
# of this dialect report the last alarm in EEPROM 224 instead.
RAM_EEP_ALARM_BITS = Register("alarm_bits", "ram", 51, read_only=True)
RAM_EEP_CURRENT_POWER = Register(
    "current_power", "ram", 52, read_only=True, zero_in=_STALE_WHEN_OFF
)
RAM_EEP_FAN_SPEED = Register(
    "fan_speed",
    "ram",
    55,
    read_only=True,
    scale=10,
    offset=250,
    zero_in=_STALE_WHEN_OFF,
)
# Set point bounds of the aiopelletstove 1.x map.
RAM_EEP_TARGET_TEMPERATURE = Register(
    "target_temperature", "eep", 125, fmt=float, minimum=7, maximum=40
)
RAM_EEP_POWER_LEVEL = Register("power_level", "eep", 127, minimum=1, maximum=5)
RAM_EEP_LAST_ALARM = Register("last_alarm", "eep", 224, category=5, read_only=True)
RAM_EEP_TOTAL_HOURS = Register(
    "total_hours", "eep", 234, category=5, read_only=True, high_byte_reg_id=235
)
RAM_EEP_PARTIAL_HOURS = Register(
    "partial_hours", "eep", 236, category=5, read_only=True, high_byte_reg_id=237
)
RAM_EEP_IGNITION_COUNT = Register(
    "ignition_count", "eep", 238, category=5, read_only=True, high_byte_reg_id=239
)
RAM_EEP_STANDBY_MODE = Register("standby_mode", "eep", 77, category=11, fmt=bool)
RAM_EEP_BUZZER = Register("buzzer", "eep", 78, category=11, fmt=bool)
RAM_EEP_ENABLE_FAN = Register("enable_fan", "eep", 80, category=11, fmt=bool)
RAM_EEP_FAN_REGULATION = Register(
    "fan_regulation",
    "eep",
    126,
    category=11,
    minimum=0,
    maximum=102,
    raw_check=valid_packed_fans,
)
RAM_EEP_COMMON_REGISTERS = (
    RAM_EEP_AIR_TEMPERATURE,
    RAM_EEP_FLUE_TEMPERATURE,
    RAM_EEP_POWER_STATE,
    RAM_EEP_CURRENT_POWER,
    RAM_EEP_FAN_SPEED,
    RAM_EEP_TARGET_TEMPERATURE,
    RAM_EEP_POWER_LEVEL,
)
RAM_EEP_PREFERENCE_REGISTERS = (
    RAM_EEP_STANDBY_MODE,
    RAM_EEP_BUZZER,
    RAM_EEP_ENABLE_FAN,
    RAM_EEP_FAN_REGULATION,
)
RAM_EEP_DIAGNOSTIC_REGISTERS = (
    RAM_EEP_LAST_ALARM,
    RAM_EEP_TOTAL_HOURS,
    RAM_EEP_PARTIAL_HOURS,
    RAM_EEP_IGNITION_COUNT,
)
RAM_EEP_REGISTERS = (
    RAM_EEP_COMMON_REGISTERS
    + RAM_EEP_PREFERENCE_REGISTERS
    + RAM_EEP_DIAGNOSTIC_REGISTERS
)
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


# Chosen by name only (``profile="ram_eep_micronova"``): nothing in the answer of a
# board tells that this map is the right one. Boards nobody reported are read
# with the same registers and never written (``RAM_EEP_GENERIC``).
RAM_EEP_MICRONOVA = Profile(
    name="ram_eep_micronova",
    dialect="ram_eep",
    status=PowerState,
    power_state=RAM_EEP_POWER_STATE,
    target_temperature=RAM_EEP_TARGET_TEMPERATURE,
    power_level=RAM_EEP_POWER_LEVEL,
    state_registers=RAM_EEP_COMMON_REGISTERS + RAM_EEP_PREFERENCE_REGISTERS,
    diagnostic_registers=RAM_EEP_DIAGNOSTIC_REGISTERS,
    fan_regulation=RAM_EEP_FAN_REGULATION,
    # Clearing an alarm is not established for this dialect yet (the toggle,
    # or key=025?).
    source="aiopelletstove 1.x (Voluzi, MIT) register map",
    verified_on="the aiopelletstove 1.x author's stove (model not documented)",
    stoves=("Duepi: EVO",),
)

RAM_EEP_BESTOVE = Profile(
    name="ram_eep_bestove",
    dialect="ram_eep",
    status=PowerState,
    power_state=RAM_EEP_POWER_STATE,
    target_temperature=RAM_EEP_TARGET_TEMPERATURE,
    power_level=RAM_EEP_POWER_LEVEL,
    # Category 2 only: the other categories of this board were never published.
    state_registers=RAM_EEP_COMMON_REGISTERS + (RAM_EEP_ALARM_BITS,),
    alarm_register=AlarmBits(RAM_EEP_ALARM_BITS, MICRONOVA_ALARM_NAMES),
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


# ----------------------------------------------------------------- params map

# 255 in a register means that the stove board did not answer the module
# (Th3ABombs/winet-ha-integration, MIT: register 51 of a 0.79 module). It is
# declared only where 255 cannot be a value: not on flue temperatures nor
# extractor speeds (253 was read on a working AIR-RDS), nor on the alarm
# register (255 during its only alarm seen).
PARAMS_NO_ANSWER = frozenset({255})

# Category 2: status, temperatures, power (read last, see READ ORDER below).
PARAMS_AIR_TEMPERATURE = Register(
    "air_temperature",
    "param",
    0,
    fmt=float,
    read_only=True,
    scale=0.5,
    absent=PARAMS_NO_ANSWER,
)
PARAMS_POWER_STATE = Register("power_state", "param", 2, read_only=True)
PARAMS_ALARM_BITS = Register("alarm_bits", "param", 3, read_only=True)
# Set point 5 to 40 degrees, in half degrees: the map of module model 1, the
# bounds kept from it by every "params" board without its own (model 0, the
# fallback).
PARAMS_TARGET_TEMPERATURE = Register(
    "target_temperature",
    "param",
    50,
    fmt=float,
    scale=0.5,
    minimum=5,
    maximum=40,
    absent=PARAMS_NO_ANSWER,
)
PARAMS_POWER_LEVEL = Register(
    "power_level", "param", 51, minimum=1, maximum=5, absent=PARAMS_NO_ANSWER
)

# Category 11: preferences.
PARAMS_STANDBY_MODE = Register(
    "standby_mode", "param", 52, category=11, fmt=bool, absent=PARAMS_NO_ANSWER
)
PARAMS_BUZZER = Register(
    "buzzer", "param", 53, category=11, fmt=bool, absent=PARAMS_NO_ANSWER
)
PARAMS_ROOM_FAN = Register(
    "room_fan",
    "param",
    55,
    category=11,
    scale=5,
    offset=50,
    minimum=50,
    maximum=100,
    absent=PARAMS_NO_ANSWER,
)

# READ ORDER: preferences first, status last. A module seems to refresh from the
# stove board only the categories it is asked for often; reading category 2
# last keeps the status as fresh as possible (see WINET-API.md, stale data).
PARAMS_MODEL1_PREFERENCE_REGISTERS = (
    PARAMS_STANDBY_MODE,
    PARAMS_BUZZER,
    PARAMS_ROOM_FAN,
)
PARAMS_MODEL1_STATUS_REGISTERS = (
    PARAMS_AIR_TEMPERATURE,
    PARAMS_POWER_STATE,
    PARAMS_ALARM_BITS,
    PARAMS_TARGET_TEMPERATURE,
    PARAMS_POWER_LEVEL,
)
PARAMS_MODEL1_REGISTERS = (
    PARAMS_MODEL1_PREFERENCE_REGISTERS + PARAMS_MODEL1_STATUS_REGISTERS
)

PARAMS_ALARMS = AlarmBits(PARAMS_ALARM_BITS, MICRONOVA_ALARM_NAMES)


# The only fields of the register answers of the board PARAMS_MODEL1 was
# verified on (firmware 0.42, every category). A board is recognised only
# when it sends these and nothing else: an answer with any other field (as
# other firmwares and boards send: tempDiv, custom, board, stoveName...) is
# not this board, even with ``model: 1``. A module update that adds a field
# therefore makes the stove read only until a new version knows it.
MODEL1_ANSWER_FIELDS = frozenset(
    {"params", "cat", "signal", "bk", "authLevel", "model", "name"}
)


def is_model1_board(payload: Mapping[str, object]) -> bool:
    """Tell whether a register answer comes from the board of PARAMS_MODEL1."""
    return (
        payload.get("model") == 1
        and "bk" in payload
        and MODEL1_ANSWER_FIELDS.issuperset(payload)
    )


PARAMS_MODEL1 = Profile(
    name="params_model1",
    dialect="params",
    status=PowerState,
    power_state=PARAMS_POWER_STATE,
    target_temperature=PARAMS_TARGET_TEMPERATURE,
    power_level=PARAMS_POWER_LEVEL,
    state_registers=PARAMS_MODEL1_REGISTERS,
    room_fan=PARAMS_ROOM_FAN,
    standby_mode=PARAMS_STANDBY_MODE,
    alarm_register=PARAMS_ALARMS,
    # The power toggle: in alarm it clears the alarm and starts the final
    # cleaning, as the stove's panel and the module web application do.
    alarm_clear={"key": API_KEY_TOGGLE_POWER},
    source="WiNET module web application, module model 1",
    verified_on="Invicta Fontica 8, module firmware 0.42",
    stoves=("Invicta: Fontica 8",),
    matches=is_model1_board,
)

# Customisation code of the module's default tables (firmware 0.79); the
# module web application switches tables for about a hundred other codes.
MODEL0_DEFAULT_CUSTOM_CODE = 65535

# Module model 0 (firmware 0.79, default customisation code): the module sends
# its scales with every answer, so these are only the scales it sent so far.
# Flue temperature: read so by Th3ABombs/winet-ha-integration. The page of the
# module shows this register as the flue temperature (raw + 30 C) for other
# customisation codes, but does not show it for 65535, the code of this board
# (WINET_API.md of thermorossi-ha, "Unresolved"): not compared with a display yet.
PARAMS_FLUE_TEMPERATURE = Register(
    "flue_temperature", "param", 4, read_only=True, offset=30
)
PARAMS_MODEL0_TARGET_TEMPERATURE = dataclasses.replace(
    PARAMS_TARGET_TEMPERATURE, scale=1.0
)


# Category 2 registers of the capture this board is known from.
_MODEL0_REGISTERS = frozenset({0, 2, 3, 4, 50, 51, *range(59, 65), *range(300, 304)})


def is_model0_default_board(payload: Mapping[str, object]) -> bool:
    """Tell whether a category 2 answer comes from the board of PARAMS_MODEL0.

    ``isOld`` was false in the capture, and nobody knows what it means when it
    is true: such a board is not recognised, nor is one with other registers.
    """
    return (
        payload.get("model") == 0
        and payload.get("custom") == MODEL0_DEFAULT_CUSTOM_CODE
        and payload.get("isOld") is False
        and "setTempDiv" in payload
        and params_register_ids(payload) == _MODEL0_REGISTERS
    )


PARAMS_MODEL0 = Profile(
    name="params_model0",
    dialect="params",
    status=PowerState,
    power_state=PARAMS_POWER_STATE,
    target_temperature=PARAMS_MODEL0_TARGET_TEMPERATURE,
    power_level=PARAMS_POWER_LEVEL,
    # Category 2 only: what other categories hold on this board is not known.
    state_registers=(
        PARAMS_AIR_TEMPERATURE,
        PARAMS_POWER_STATE,
        PARAMS_ALARM_BITS,
        PARAMS_FLUE_TEMPERATURE,
        PARAMS_MODEL0_TARGET_TEMPERATURE,
        PARAMS_POWER_LEVEL,
    ),
    alarm_register=PARAMS_ALARMS,
    # How to clear an alarm on this board has not been seen yet.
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


# Module model 5 ("AIR" in ``stoveName``) with firmware 0.17: answers without
# ``bk`` and without scales, the set point in whole degrees (key=019 has no
# divisor either), the room in half degrees. Seen by notarobot63/thermorossi-ha
# (MIT, issues 1, 5 and 8, Stufe a Pellet Italia stove) and
# WieserJulian/WINET-Stove (MIT), with the same register list. Neither
# project publishes the set point range of this board: the stricter minimum
# of the other Micronova maps (7, ram_eep) is kept until an owner reports the
# range of the stove's panel.
PARAMS_MODEL5_TARGET_TEMPERATURE = Register(
    "target_temperature",
    "param",
    50,
    fmt=float,
    minimum=7,
    maximum=40,
    absent=PARAMS_NO_ANSWER,
)


def is_model5_air_board(payload: Mapping[str, object]) -> bool:
    """Tell whether a category 2 answer comes from the board of PARAMS_MODEL5_AIR."""
    return (
        payload.get("model") == 5
        and payload.get("stoveName") == "AIR"
        and "bk" not in payload
        and "setTempDiv" not in payload
        and params_register_ids(payload) == frozenset({0, 2, 3, 50, 51, 199})
    )


PARAMS_MODEL5_AIR = Profile(
    name="params_model5_air",
    dialect="params",
    status=PowerState,
    power_state=PARAMS_POWER_STATE,
    target_temperature=PARAMS_MODEL5_TARGET_TEMPERATURE,
    power_level=PARAMS_POWER_LEVEL,
    state_registers=(
        PARAMS_AIR_TEMPERATURE,
        PARAMS_POWER_STATE,
        PARAMS_ALARM_BITS,
        PARAMS_MODEL5_TARGET_TEMPERATURE,
        PARAMS_POWER_LEVEL,
    ),
    alarm_register=PARAMS_ALARMS,
    source=(
        "notarobot63/thermorossi-ha (MIT): diagnostics in issues 1 and 5 (set"
        " point written from Home Assistant, shown halved before its fix, then"
        " right); WieserJulian/WINET-Stove (MIT): README answer and register map"
    ),
    verified_on="",
    stoves=("Stufe a Pellet Italia",),
    matches=is_model5_air_board,
)
