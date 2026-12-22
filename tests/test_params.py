"""The "params" dialect, against the real answers of a model 1 module."""

import pytest

from aiowinet import (
    PelletStove,
    PelletStoveResponseError,
    PelletStoveUnsupportedError,
    PelletStoveValueError,
    PowerResult,
    PowerState,
    StoveAlarm,
)
from aiowinet.profiles import micronova as p


async def test_state(params_server):
    async with PelletStove(params_server.host) as stove:
        state = await stove.async_get_state()
        assert stove.dialect == "params"
    # The real answers of an Invicta Fontica 8 in stand-by (firmware 0.42).
    assert state.air_temperature == 21.0
    assert state.power_state == PowerState.STANDBY
    assert state.target_temperature == 21.0
    assert state.power_level == 2
    assert state.standby_mode is True
    assert state.buzzer is True
    assert state.room_fan == 100
    assert state.alarms == frozenset()
    # Not available in this dialect.
    assert state.flue_temperature is None
    assert state.current_power is None
    assert state.fan_speed is None
    assert state.fan2_regulation is None


async def test_status_category_is_read_last(params_server):
    async with PelletStove(params_server.host) as stove:
        await stove.async_get_state()
        await stove.async_get_state()
    categories = [req["category"] for req in params_server.requests]
    # The first read recognises the dialect; afterwards status comes last.
    assert categories == ["2", "11", "11", "2"]


async def test_requests_match_the_module_web_application(params_server):
    params_server.power_state = PowerState.OFF
    async with PelletStove(params_server.host) as stove:
        await stove.async_set_target_temperature(21)
        await stove.async_set_power(True)
    # Bodies sent by management.html of firmware 0.42, byte for byte.
    assert params_server.bodies == [
        "key=020&category=2",
        "key=002&memory=1&regId=50&value=42",
        "key=020&category=2",
        "key=020&category=2",
        "key=022",
    ]


@pytest.mark.parametrize(
    "status,bits,alarms",
    [
        (
            PowerState.ALARM,
            0b1001,
            {StoveAlarm.SMOKE_PROBE_FAILURE, StoveAlarm.FAILED_IGNITION},
        ),
        (PowerState.ALARM_MEMORY, 0b10000, {StoveAlarm.NO_PELLETS}),
        (PowerState.ALARM, 0b10000000, {StoveAlarm.OPEN_PELLET_COMPARTMENT}),
        # Register 3 means nothing outside alarm states (it reads 25 while running).
        (PowerState.RUNNING, 25, set()),
    ],
)
async def test_alarms(params_server, status, bits, alarms):
    params_server.power_state = status
    params_server.set_register(3, bits)
    async with PelletStove(params_server.host) as stove:
        state = await stove.async_get_state()
    assert state.alarms == alarms
    assert state.power_state.is_alarm == (status in (8, 9))


async def test_wrong_category_is_rejected(params_server):
    params_server.body = '{"params": [[52, 1]], "cat": 11}'
    async with PelletStove(params_server.host, dialect="params") as stove:
        with pytest.raises(PelletStoveResponseError, match="category 2"):
            await stove.async_read(p.PARAMS_POWER_STATE)


async def test_missing_status_register_is_rejected(params_server):
    params_server.body = '{"params": [[0, 39]], "cat": 2}'
    async with PelletStove(params_server.host) as stove:
        with pytest.raises(PelletStoveResponseError, match="power_state"):
            await stove.async_read(p.PARAMS_POWER_STATE)


@pytest.mark.parametrize("body", ['{"params": [[0]]}', '{"params": [[0, "x"]]}'])
async def test_bad_rows_are_rejected(params_server, body):
    params_server.body = body
    async with PelletStove(params_server.host, dialect="params") as stove:
        with pytest.raises(PelletStoveResponseError):
            await stove.async_read(p.PARAMS_POWER_STATE)


async def test_set_target_temperature_in_half_degrees(params_server):
    async with PelletStove(params_server.host) as stove:
        assert await stove.async_set_target_temperature(21.5) == 21.5
        assert (await stove.async_get_state()).target_temperature == 21.5
        for value in (21.3, 4.5, 40.5):
            with pytest.raises(PelletStoveValueError):
                await stove.async_set_target_temperature(value)
    assert params_server.requests[1] == {
        "key": "002",
        "memory": "1",
        "regId": "50",
        "value": "43",
    }


async def test_set_power_level(params_server):
    async with PelletStove(params_server.host) as stove:
        assert await stove.async_set_power_level(3) == 3
        with pytest.raises(PelletStoveValueError):
            await stove.async_set_power_level(6)
    assert params_server.requests[1]["regId"] == "51"


async def test_set_room_fan_in_steps_of_five_percent(params_server):
    async with PelletStove(params_server.host) as stove:
        assert await stove.async_set_room_fan(80) == 80
        # The bounds of the module page, 50 to 100 %.
        for value in (50, 100):
            assert await stove.async_set_room_fan(value) == value
        for value in (83, 45, 105):
            with pytest.raises(PelletStoveValueError):
                await stove.async_set_room_fan(value)
    assert params_server.requests[1] == {
        "key": "002",
        "memory": "1",
        "regId": "55",
        "value": "6",
    }


async def test_set_standby_mode(params_server):
    async with PelletStove(params_server.host) as stove:
        assert await stove.async_set_standby_mode(False) is False
        assert (await stove.async_get_state()).standby_mode is False
        assert await stove.async_set_standby_mode(True) is True
        with pytest.raises(PelletStoveValueError):
            await stove.async_set_standby_mode(1)  # type: ignore[arg-type]
    assert params_server.requests[1] == {
        "key": "002",
        "memory": "1",
        "regId": "52",
        "value": "0",
    }


async def test_standby_mode_does_not_exist_in_ram_eep(ram_eep_server):
    async with PelletStove(ram_eep_server.host, profile="ram_eep_micronova") as stove:
        with pytest.raises(PelletStoveUnsupportedError):
            await stove.async_set_standby_mode(True)


async def test_fan_regulation_does_not_exist(params_server):
    async with PelletStove(params_server.host) as stove:
        await stove.async_get_state()
        with pytest.raises(PelletStoveUnsupportedError):
            await stove.async_set_fan_regulation("fan2", "4")


async def test_room_fan_does_not_exist_in_ram_eep(ram_eep_server):
    async with PelletStove(ram_eep_server.host, profile="ram_eep_micronova") as stove:
        with pytest.raises(PelletStoveUnsupportedError):
            await stove.async_set_room_fan(80)


async def test_power_toggle_and_guard(params_server):
    params_server.power_state = PowerState.RUNNING
    async with PelletStove(params_server.host) as stove:
        assert (await stove.async_set_power(False)).result == PowerResult.TOGGLED
        assert (await stove.async_set_power(False)).result == PowerResult.PENDING
        params_server.power_state = PowerState.FINAL_CLEANING
        await stove.async_get_state()
        assert stove.pending_power is None
    assert [req for req in params_server.requests if req["key"] == "022"] == [
        {"key": "022"}
    ]


async def test_ram_eep_target_temperature_stays_in_whole_degrees(ram_eep_server):
    async with PelletStove(ram_eep_server.host, profile="ram_eep_micronova") as stove:
        assert await stove.async_set_target_temperature(22) == 22
        with pytest.raises(PelletStoveValueError):
            await stove.async_set_target_temperature(21.5)


async def test_read_many_reads_each_category_once(params_server) -> None:
    """Registers of the same category share one request, in first-seen order."""
    regs = (
        p.PARAMS_AIR_TEMPERATURE,
        p.PARAMS_STANDBY_MODE,
        p.PARAMS_TARGET_TEMPERATURE,
        p.PARAMS_BUZZER,
    )
    async with PelletStove(params_server.host, dialect="params") as stove:
        values = await stove.async_read_many(regs)
    assert values == {
        "air_temperature": 21.0,
        "standby_mode": True,
        "target_temperature": 21.0,
        "buzzer": True,
    }
    assert [req["category"] for req in params_server.requests] == ["2", "11"]


async def test_read_many_rejects_an_incomplete_answer(params_server) -> None:
    params_server.frames[11] = [row for row in params_server.frames[11] if row[0] != 53]
    async with PelletStove(params_server.host, dialect="params") as stove:
        with pytest.raises(PelletStoveResponseError, match="buzzer"):
            await stove.async_read_many((p.PARAMS_AIR_TEMPERATURE, p.PARAMS_BUZZER))
