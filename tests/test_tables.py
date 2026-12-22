"""Status and alarm tables of every profile, written out from their sources.

The expected tables are copied from the published sources, never built from the
tables of the library: a swapped alarm bit or a status with the wrong activity
(which decides whether a power command may be sent) must fail here.
"""

import pytest

from aiowinet import PROFILES, Activity
from aiowinet._state import build_state

OFF = Activity.OFF
STARTING = Activity.STARTING
ON = Activity.ON
SHUTTING_DOWN = Activity.SHUTTING_DOWN
STANDBY = Activity.STANDBY
ALARM = Activity.ALARM
UNKNOWN = Activity.UNKNOWN

# msg_status_0 to msg_status_9 of the module page (firmware 0.42): OFF, WAIT FOR
# FLAME (twice), POWER ON, WORK, BRAZIER CLEANING, FINAL CLEANING, STAND-BY,
# ALARM, ALARM MEMORY.
MICRONOVA = {
    0: OFF,
    1: STARTING,
    2: STARTING,
    3: STARTING,
    4: ON,
    5: ON,
    6: SHUTTING_DOWN,
    7: STANDBY,
    8: ALARM,
    9: ALARM,
}
# STATUS_CODES and ACTIVE_STATES of notarobot63/thermorossi-ha (const.py): off,
# off, start, work, wait_on, temp_ok, no_prog, wait_time, stop (a fault), sunout.
THERMOROSSI = {
    0: OFF,
    1: OFF,
    2: STARTING,
    3: ON,
    4: ON,
    5: ON,
    6: ON,
    7: STANDBY,
    8: ALARM,
    9: UNKNOWN,
}
# STATUS_KEYS, KTR_AIR_STATUS_KEYS, KTR_STATUS_KEYS and KTR_HYDRO_STATUS_KEYS of
# Greite/ha-ravelli-smart-wifi (models.py). Codes left out there are unknown.
RAVELLI_AIR_RDS = {
    0: OFF,
    1: STARTING,
    2: STARTING,
    3: STARTING,
    4: ON,
    6: SHUTTING_DOWN,
    7: STANDBY,
    9: ALARM,
}
RAVELLI_KTR_AIR = {
    0: OFF,
    1: STARTING,
    2: STARTING,
    4: STARTING,
    5: ON,
    6: ON,
    7: SHUTTING_DOWN,
    8: STANDBY,
    10: ALARM,
}
RAVELLI_KTR_AIR_BLDC = {
    0: OFF,
    1: STARTING,
    2: STARTING,
    4: STARTING,
    5: ON,
    7: SHUTTING_DOWN,
    8: STANDBY,
}
RAVELLI_KTR_HYDRO = {
    0: OFF,
    1: STARTING,
    2: STARTING,
    5: ON,
    7: SHUTTING_DOWN,
    8: STANDBY,
}

STATUSES = {
    "params_model1": MICRONOVA,
    "params_model0": MICRONOVA,
    "params_model5_air": MICRONOVA,
    "params_generic": MICRONOVA,
    "ram_eep_micronova": MICRONOVA,
    "ram_eep_bestove": MICRONOVA,
    "ram_eep_generic": MICRONOVA,
    "thermorossi": THERMOROSSI,
    "registers_generic": THERMOROSSI,
    "params_ravelli_air_rds": RAVELLI_AIR_RDS,
    "params_ravelli_ktr_air": RAVELLI_KTR_AIR,
    "params_ravelli_ktr_air_bldc": RAVELLI_KTR_AIR_BLDC,
    "params_ravelli_ktr_hydro": RAVELLI_KTR_HYDRO,
}

# msg_alarm_bit0 to msg_alarm_bit7 of the module page (firmware 0.42).
MICRONOVA_ALARMS = {
    0: "smoke_probe_failure",
    1: "smoke_overtemperature",
    2: "extractor_malfunction",
    3: "failed_ignition",
    4: "no_pellets",
    5: "lack_of_pressure",
    6: "thermal_safety",
    7: "open_pellet_compartment",
}
# ALARM_CODES of notarobot63/thermorossi-ha (const.py), bits 0 to 15 in register
# 8 and 16 to 31 in register 9: no_pellets, start_failed, flue_gas_blocked,
# max_temp, flue_probe_disconnected, exhaust_fan_rpm, exhaust_fan_fault, seismic,
# probe_s1/s2/acs/sta_disconnected, cleaning_motor, ash_drawer_full,
# ash_drawer_missing, lcd_timeout, probe_stg_disconnected.
THERMOROSSI_ALARMS = {
    0: "no_pellets",
    1: "failed_ignition",
    2: "flue_blocked",
    3: "max_temperature",
    4: "smoke_probe_failure",
    5: "extractor_speed",
    6: "extractor_malfunction",
    7: "seismic",
    8: "probe_s1_failure",
    9: "probe_s2_failure",
    10: "probe_acs_failure",
    11: "probe_sta_failure",
    12: "cleaning_motor",
    13: "ash_drawer_full",
    14: "ash_drawer_missing",
    15: "display_timeout",
    16: "probe_stg_failure",
}


def test_every_profile_has_its_table_here():
    assert set(STATUSES) == set(PROFILES)


@pytest.mark.parametrize("name", sorted(PROFILES))
def test_activity_of_every_status_code(name):
    expected = STATUSES[name]
    status = PROFILES[name].status
    assert {code: status(code).activity for code in range(256)} == {
        code: expected.get(code, UNKNOWN) for code in range(256)
    }


def _alarms(profile, code, bit):
    values = {reg.name: 0 for reg in profile.state_registers}
    values[profile.power_state.name] = code
    registers = profile.alarm_register.registers
    values[registers[bit // 16].name] = 1 << (bit % 16)
    return build_state(profile, values).alarms


@pytest.mark.parametrize("name", ["params_model1", "ram_eep_bestove"])
@pytest.mark.parametrize("code", [8, 9])
def test_micronova_alarm_bits(name, code):
    profile = PROFILES[name]
    found = {bit: _alarms(profile, code, bit) for bit in MICRONOVA_ALARMS}
    assert found == {bit: {alarm} for bit, alarm in MICRONOVA_ALARMS.items()}


def test_thermorossi_alarm_bits():
    profile = PROFILES["thermorossi"]
    assert [reg.reg_id for reg in profile.alarm_register.registers] == [8, 9]
    found = {bit: _alarms(profile, 8, bit) for bit in range(18)}
    assert found == {bit: {THERMOROSSI_ALARMS.get(bit, "unknown")} for bit in range(18)}
