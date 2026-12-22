"""The "registers" dialect and the thermorossi profile (experimental)."""

import pytest

from aiowinet import (
    PROFILES,
    Activity,
    PelletStove,
    PelletStoveRejectedError,
    PelletStoveUnsupportedError,
    PelletStoveValueError,
    PowerResult,
    PowerState,
    StoveAlarm,
)
from aiowinet.profiles import THERMOROSSI, ThermorossiStatus
from aiowinet.profiles.thermorossi import is_thermorossi_air_board
from aiowinet.report import async_report
from aiowinet.testing import FakeRegistersStove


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


async def test_state_of_a_stove_that_is_off(registers_server):
    # The values an owner read with aiowinet 0.3.0 on firmware 0.73, the same
    # as in thermorossi-ha (issue 6): power level 0, which is never written.
    for reg_id, value in {6: 1, 12: 0, 13: 2, 15: 156, 21: 23}.items():
        registers_server.set_register(reg_id, value)
    async with PelletStove(registers_server.host) as stove:
        state = await stove.async_get_state()
    assert state.power_state is ThermorossiStatus.OFF_1
    assert state.power_state.is_off
    assert state.flue_temperature == 23
    assert state.target_temperature == 21.0
    assert state.power_level == 0
    assert state.fan_level == 2
    assert state.alarms == frozenset()
    assert state.low_pellets is False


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


ON = {"key": "002", "regId": "1", "value": "23040", "result": "false"}
OFF = {"key": "002", "regId": "1", "value": "42240", "result": "false"}


def commands(server):
    return [req for req in server.requests if req.get("key") != "020"]


@pytest.mark.parametrize(
    "code,on,sent",
    [
        (0, True, ON),
        (1, True, ON),
        (7, True, ON),  # waiting for the schedule: an absolute "on" is safe
        (2, True, None),  # already starting
        (3, True, None),
        (3, False, OFF),
        (6, False, OFF),
        (7, False, OFF),  # waiting for the schedule is not off
        (0, False, None),
        (1, False, None),
    ],
)
async def test_absolute_on_and_off(registers_server, code, on, sent):
    registers_server.power_state = code
    async with PelletStove(registers_server.host) as stove:
        outcome = await stove.async_set_power(on)
    assert outcome.result == (PowerResult.TOGGLED if sent else PowerResult.UNCHANGED)
    assert commands(registers_server) == ([sent] if sent else [])
    if sent:
        # As the module web application sends it, at set-register.
        assert registers_server.bodies[-1] == (
            f"key=002&regId=1&value={sent['value']}&result=false"
        )


@pytest.mark.parametrize("code", [8, 9, 42])
async def test_nothing_is_sent_in_alarm_or_unknown_status(registers_server, code):
    registers_server.power_state = code
    async with PelletStove(registers_server.host) as stove:
        for on in (True, False):
            assert (await stove.async_set_power(on)).result == PowerResult.BLOCKED
    assert commands(registers_server) == []


async def test_a_new_command_replaces_a_pending_one(registers_server):
    registers_server.power_state = 0
    async with PelletStove(registers_server.host) as stove:
        assert (await stove.async_set_power(True)).result == PowerResult.TOGGLED
        assert stove.pending_power is True
        # Still reported off: the user changes their mind at once.
        assert (await stove.async_set_power(False)).result == PowerResult.UNCHANGED
        assert (await stove.async_set_power(True)).result == PowerResult.TOGGLED
        registers_server.power_state = 2
        await stove.async_get_state()
        assert stove.pending_power is None
    assert commands(registers_server) == [ON, ON]


async def test_clear_alarm_by_turning_off(registers_server):
    registers_server.power_state = 8
    async with PelletStove(registers_server.host) as stove:
        assert (await stove.async_clear_alarm()).result == PowerResult.TOGGLED
        assert stove.pending_power is False
        registers_server.power_state = 0
        await stove.async_get_state()
        assert stove.pending_power is None
        assert (await stove.async_clear_alarm()).result == PowerResult.BLOCKED
    assert commands(registers_server) == [OFF]


async def test_rejected_command(registers_server):
    registers_server.power_state = 0
    registers_server.body = '{"result": false}'
    async with PelletStove(registers_server.host, profile="thermorossi") as stove:
        with pytest.raises(PelletStoveRejectedError):
            await stove.async_set_power(True)
        assert stove.pending_power is None


async def test_no_toggle_on_these_boards(registers_server):
    async with PelletStove(registers_server.host) as stove:
        await stove.async_get_state()
        with pytest.raises(PelletStoveUnsupportedError, match="thermorossi"):
            await stove.async_toggle_power()
    assert commands(registers_server) == []


async def test_set_point_write(registers_server):
    async with PelletStove(registers_server.host) as stove:
        assert await stove.async_set_target_temperature(22.5) == 22.5
        with pytest.raises(PelletStoveValueError):
            await stove.async_set_target_temperature(31)
    assert {"key": "002", "regId": "15", "value": "162", "result": "false"} in (
        registers_server.requests
    )


async def test_power_and_fan_levels(registers_server):
    async with PelletStove(registers_server.host) as stove:
        assert await stove.async_set_power_level(5) == 5
        assert await stove.async_set_fan_level(6) == 6
        state = await stove.async_get_state()
        assert (state.power_level, state.fan_level) == (5, 6)
        for level in (0, 6):
            with pytest.raises(PelletStoveValueError):
                await stove.async_set_power_level(level)
        for level in (0, 7):
            with pytest.raises(PelletStoveValueError):
                await stove.async_set_fan_level(level)
    assert commands(registers_server) == [
        {"key": "002", "regId": "12", "value": "5", "result": "false"},
        {"key": "002", "regId": "13", "value": "6", "result": "false"},
    ]


async def test_level_zero_is_still_read(registers_server):
    registers_server.set_register(12, 0)
    async with PelletStove(registers_server.host) as stove:
        assert (await stove.async_get_state()).power_level == 0


async def test_fan_level_needs_a_profile_that_has_it(params_server):
    async with PelletStove(params_server.host) as stove:
        with pytest.raises(PelletStoveUnsupportedError, match="params_model1"):
            await stove.async_set_fan_level(3)


# The IDRA 21 hydro of superzu/hydrostove-thermorossi-ha (MIT, docs/registri.md),
# off: power 0, and writing 1 to 5 there lights the stove; register 15 is a
# constant, register 112 the water set point.
IDRA21_OFF = {
    0: 0x8000, 1: 0, 3: 8198, 6: 1, 7: 0, 12: 0, 15: 160, 18: 24, 21: 22, 22: 5000,
    23: 0, 112: 70,
}  # fmt: skip


@pytest.mark.parametrize("extra", [range(0), range(24)])
async def test_an_idra_21_is_read_and_never_written(extra, caplog):
    values = {reg: 0 for reg in extra} | IDRA21_OFF
    async with (
        FakeRegistersStove({1: [[reg, raw] for reg, raw in values.items()]}) as fake,
        PelletStove(fake.host) as stove,
    ):
        state = await stove.async_get_state()
        assert stove.profile is PROFILES["registers_generic"]
        for command in (
            stove.async_set_power_level(3),
            stove.async_set_power(True),
            stove.async_set_power(False),
            stove.async_set_target_temperature(20),
            stove.async_set_fan_level(2),
            stove.async_clear_alarm(),
        ):
            with pytest.raises(PelletStoveUnsupportedError):
                await command
        report = await async_report(fake.host, gap=0)
    assert state.power_state is ThermorossiStatus.OFF_1
    assert (state.power_level, state.flue_temperature) == (0, 22)
    # The report also reads the settings (019) and the status (no key).
    assert {req.get("key") for req in fake.requests} == {"020", "019", None}
    assert "not recognised" in caplog.text
    assert report["summary"]["profile"] == "registers_generic"
    assert report["summary"]["profile_writable"] is False


@pytest.mark.parametrize("dialect", [None, "registers"])
async def test_the_first_command_recognises_the_board_first(dialect):
    # Nothing was read yet: the profile a forced dialect shows is not trusted.
    async with (
        FakeRegistersStove({1: [list(row) for row in IDRA21_OFF.items()]}) as fake,
        PelletStove(fake.host, dialect=dialect) as stove,
    ):
        with pytest.raises(PelletStoveUnsupportedError, match="only reads"):
            await stove.async_set_power_level(3)
    assert commands(fake) == []


def test_signature():
    answer = FakeRegistersStove().registers_answer(1)
    assert is_thermorossi_air_board(answer)
    rows = answer["registers"]
    assert not is_thermorossi_air_board({"registers": [*rows, [112, 70]]})
    assert not is_thermorossi_air_board({"registers": rows[:-1]})
    assert not is_thermorossi_air_board({"registers": []})


@pytest.mark.parametrize("code", [0, 1, 7, 8, 9, 42])
async def test_the_power_level_never_lights_the_stove(registers_server, code):
    registers_server.power_state = code
    async with PelletStove(registers_server.host) as stove:
        with pytest.raises(PelletStoveUnsupportedError, match="could light"):
            await stove.async_set_power_level(3)
        # The status is read again for each command.
        registers_server.power_state = 3
        assert await stove.async_set_power_level(2) == 2
        registers_server.power_state = code
        with pytest.raises(PelletStoveUnsupportedError, match="could light"):
            await stove.async_set_power_level(3)
    assert [req["value"] for req in commands(registers_server)] == ["2"]
