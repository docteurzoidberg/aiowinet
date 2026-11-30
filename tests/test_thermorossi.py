"""The "registers" dialect and the thermorossi profile (experimental)."""

import pytest

from aiopelletstove import (
    Activity,
    PelletStove,
    PelletStoveUnsupportedError,
    PelletStoveValueError,
    PowerState,
    StoveAlarm,
)
from aiopelletstove.dialects import THERMOROSSI, ThermorossiStatus


async def test_state(registers_server):
    async with PelletStove(registers_server.host) as stove:
        state = await stove.async_get_state()
        assert stove.dialect == "registers"
        assert stove.profile is THERMOROSSI
        assert stove.profile.experimental
    assert state.power_state == ThermorossiStatus.WORK
    assert state.power_state.label == "work"
    assert state.power_state.is_on
    assert state.target_temperature == 21.0
    assert state.air_temperature == 20.5
    assert state.power_level == 3
    assert state.fan_level == 4
    assert state.flue_temperature == 120
    assert state.low_pellets is False
    assert state.alarms == frozenset()
    # Only the state category: the weekly schedule is not read.
    assert [req["category"] for req in registers_server.requests] == ["2", "1"]


@pytest.mark.parametrize(
    "code,label,activity",
    [
        (0, "off", Activity.OFF),
        (1, "off", Activity.OFF),
        (2, "start", Activity.STARTING),
        (3, "work", Activity.ON),
        (4, "wait_on", Activity.ON),
        (5, "temp_ok", Activity.ON),
        (6, "no_prog", Activity.ON),
        (7, "wait_time", Activity.STANDBY),
        (8, "stop", Activity.ALARM),
        (9, "sunout", Activity.UNKNOWN),
        (42, "unknown_42", Activity.UNKNOWN),
    ],
)
async def test_status_table(registers_server, code, label, activity):
    registers_server.power_state = code
    async with PelletStove(registers_server.host) as stove:
        status = (await stove.async_get_state()).power_state
    assert isinstance(status, ThermorossiStatus)
    assert (int(status), status.label, status.activity) == (code, label, activity)


@pytest.mark.parametrize("code", [1, 6, 9])
def test_same_numbers_other_meanings_than_micronova(code):
    assert ThermorossiStatus(code).activity != PowerState(code).activity


async def test_status_ignores_the_high_bits(registers_server):
    registers_server.set_register(6, 256 | 2048 | 8)
    async with PelletStove(registers_server.host) as stove:
        assert (await stove.async_get_state()).power_state == ThermorossiStatus.STOP


async def test_alarms_over_two_registers(registers_server):
    registers_server.set_register(8, 0b10001)  # no pellets, smoke probe
    registers_server.set_register(9, 0b1 | 0b1000)  # stg probe, bit 19 unnamed
    async with PelletStove(registers_server.host) as stove:
        state = await stove.async_get_state()
    assert state.alarms == {
        StoveAlarm.NO_PELLETS,
        StoveAlarm.SMOKE_PROBE_FAILURE,
        StoveAlarm.PROBE_STG_FAILURE,
        StoveAlarm.UNKNOWN,
    }


async def test_missing_probes_are_none(registers_server):
    registers_server.set_register(16, 0)
    registers_server.set_register(21, 0)
    registers_server.set_register(10, 1)
    async with PelletStove(registers_server.host) as stove:
        state = await stove.async_get_state()
    assert state.air_temperature is None
    assert state.flue_temperature is None
    assert state.low_pellets is True


async def test_power_commands_are_not_sent_yet(registers_server):
    registers_server.power_state = 0
    async with PelletStove(registers_server.host) as stove:
        with pytest.raises(PelletStoveUnsupportedError, match="thermorossi"):
            await stove.async_set_power(True)
        with pytest.raises(PelletStoveUnsupportedError, match="thermorossi"):
            await stove.async_toggle_power()
        registers_server.power_state = 8
        with pytest.raises(PelletStoveUnsupportedError, match="thermorossi"):
            await stove.async_clear_alarm()
    assert all(req.get("key") == "020" for req in registers_server.requests)


async def test_set_point_write(registers_server):
    async with PelletStove(registers_server.host) as stove:
        assert await stove.async_set_target_temperature(22.5) == 22.5
        with pytest.raises(PelletStoveValueError):
            await stove.async_set_target_temperature(31)
    assert {"key": "002", "regId": "15", "value": "162", "result": "false"} in (
        registers_server.requests
    )
