"""Bestove boards ("ram/eep", model 3, customisation code 731), read only."""

import pytest

from aiowinet import (
    PROFILES,
    PelletStove,
    PelletStoveUnsupportedError,
    PowerState,
    StoveAlarm,
)
from aiowinet.report import async_report
from aiowinet.testing import FakeBestoveStove, FakeRamEepStove


async def test_bestove_board_is_recognised_and_read():
    async with FakeBestoveStove() as fake, PelletStove(fake.host) as stove:
        state = await stove.async_get_state()
        assert stove.dialect == "ram_eep"
        assert stove.profile is PROFILES["ram_eep_bestove"]
    assert state.power_state is PowerState.RUNNING
    assert state.air_temperature == 17.5
    assert state.flue_temperature == 108
    assert state.target_temperature == 18
    assert state.power_level == 3
    assert state.current_power == 1
    assert state.fan_speed == 1300
    assert state.alarms == frozenset()
    # Neither preferences nor diagnostics: never published for this board.
    assert (state.standby_mode, state.fan2_regulation, state.last_alarm) == (
        None,
        None,
        None,
    )
    # Category 2 only.
    assert {req.get("category") for req in fake.requests} == {"2"}


async def test_bestove_alarm_bits():
    async with FakeBestoveStove() as fake:
        fake.power_state = 8
        fake.set_register(51, 16 | 128, memory="ram")
        async with PelletStove(fake.host) as stove:
            state = await stove.async_get_state()
    assert state.power_state is PowerState.ALARM
    assert state.alarms == {StoveAlarm.NO_PELLETS, StoveAlarm.OPEN_PELLET_COMPARTMENT}


@pytest.mark.parametrize(
    "command",
    [
        lambda stove: stove.async_set_target_temperature(20),
        lambda stove: stove.async_set_power_level(2),
        lambda stove: stove.async_toggle_power(),
    ],
)
async def test_bestove_board_is_never_written(command):
    async with FakeBestoveStove() as fake, PelletStove(fake.host) as stove:
        await stove.async_get_state()
        with pytest.raises(PelletStoveUnsupportedError, match="only reads"):
            await command(stove)
    assert {req["key"] for req in fake.requests} == {"020"}


async def test_other_ram_eep_boards_are_read_and_never_written(caplog):
    async with FakeRamEepStove() as fake, PelletStove(fake.host) as stove:
        state = await stove.async_get_state()
        assert stove.profile is PROFILES["ram_eep_generic"]
        for command in (
            stove.async_set_target_temperature(20),
            stove.async_set_power_level(2),
            stove.async_set_fan_regulation("fan2", "1"),
            stove.async_set_power(False),
            stove.async_toggle_power(),
        ):
            with pytest.raises(PelletStoveUnsupportedError):
                await command
    # Read as with the aiopelletstove 1.x map.
    assert state.alarms is None
    assert state.standby_mode is True
    assert state.ignition_count is not None
    assert "not recognised" in caplog.text
    assert {req["key"] for req in fake.requests} == {"020"}


async def test_the_micronova_map_writes_when_it_is_chosen_by_name():
    async with (
        FakeRamEepStove() as fake,
        PelletStove(fake.host, profile="ram_eep_micronova") as stove,
    ):
        assert await stove.async_set_target_temperature(20) == 20


@pytest.mark.parametrize("fields", [{"ccode": "999"}, {"model": 4}])
async def test_another_board_is_not_a_bestove(fields):
    async with FakeBestoveStove() as fake:
        fake.answer_fields.update(fields)
        report = await async_report(fake.host, categories=[2], gap=0)
    assert report["summary"]["profile"] == "ram_eep_generic"
    assert report["summary"]["profile_writable"] is False
    assert report["summary"]["profile_verified"] is False


async def test_report_of_a_bestove_module():
    async with FakeBestoveStove() as fake:
        report = await async_report(fake.host, categories=[2], gap=0)
    summary = report["summary"]
    assert summary["dialect"] == "ram_eep"
    assert summary["profile"] == "ram_eep_bestove"
    assert summary["profile_writable"] is False
    assert summary["profile_verified"] is False
    assert summary["candidates"] == ["Bestove"]
