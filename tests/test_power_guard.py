"""The guard against a second power toggle before the stove confirms the first."""

import asyncio
import logging

import pytest

from aiowinet import (
    DEFAULT_POWER_GUARD,
    PelletStove,
    PelletStovePowerOutcomeUnknownError,
    PelletStoveRejectedError,
    PowerResult,
    PowerState,
)


def toggles(server):
    return sum(1 for req in server.requests if req["key"] == "022")


async def test_shutdown_stays_pending_until_final_cleaning(ram_eep_server):
    ram_eep_server.power_state = PowerState.RUNNING
    async with PelletStove(ram_eep_server.host, profile="ram_eep_micronova") as stove:
        assert (await stove.async_set_power(False)).result == PowerResult.TOGGLED
        assert stove.pending_power is False
        # The stove still reports the old status, then other statuses on its way.
        for status in (PowerState.RUNNING, PowerState.ASHPAN_CLEANING):
            ram_eep_server.power_state = status
            assert (await stove.async_set_power(False)).result == PowerResult.PENDING
            assert (await stove.async_set_power(True)).result == PowerResult.PENDING
        # Every shutdown ends with final cleaning: that confirms it.
        ram_eep_server.power_state = PowerState.FINAL_CLEANING
        outcome = await stove.async_set_power(False)
        assert outcome.result == PowerResult.BLOCKED
        assert stove.pending_power is None
        ram_eep_server.power_state = PowerState.OFF
        assert (await stove.async_set_power(True)).result == PowerResult.TOGGLED
    assert toggles(ram_eep_server) == 2


async def test_start_stays_pending_until_the_stove_lights(ram_eep_server):
    ram_eep_server.power_state = PowerState.OFF
    async with PelletStove(ram_eep_server.host, profile="ram_eep_micronova") as stove:
        assert (await stove.async_set_power(True)).result == PowerResult.TOGGLED
        assert (await stove.async_set_power(True)).result == PowerResult.PENDING
        assert (await stove.async_set_power(False)).result == PowerResult.PENDING
        ram_eep_server.power_state = PowerState.AWAITING_FLAME_1
        await stove.async_get_state(include_diagnostics=False)
        assert stove.pending_power is None
        # Back to stand-by later does not bring the old command back.
        ram_eep_server.power_state = PowerState.STANDBY
        assert (await stove.async_set_power(True)).result == PowerResult.BLOCKED
    assert toggles(ram_eep_server) == 1


async def test_any_read_confirms_a_pending_command(ram_eep_server):
    ram_eep_server.power_state = PowerState.OFF
    async with PelletStove(ram_eep_server.host, profile="ram_eep_micronova") as stove:
        await stove.async_set_power(True)
        ram_eep_server.power_state = PowerState.LIGHTING
        await stove.async_get_state()
        assert stove.pending_power is None


@pytest.mark.parametrize("alarm", [PowerState.ALARM, PowerState.ALARM_MEMORY])
async def test_an_alarm_ends_the_pending_command(ram_eep_server, alarm):
    ram_eep_server.power_state = PowerState.OFF
    async with PelletStove(ram_eep_server.host, profile="ram_eep_micronova") as stove:
        await stove.async_set_power(True)
        ram_eep_server.power_state = alarm
        outcome = await stove.async_set_power(True)
        assert outcome.result == PowerResult.BLOCKED
        assert stove.pending_power is None


async def test_guard_is_released_after_power_guard_seconds(ram_eep_server, caplog):
    ram_eep_server.power_state = PowerState.OFF
    async with PelletStove(
        ram_eep_server.host, profile="ram_eep_micronova", power_guard=0.05
    ) as stove:
        await stove.async_set_power(True)
        await asyncio.sleep(0.1)
        with caplog.at_level(logging.WARNING, logger="aiowinet.client"):
            assert (await stove.async_set_power(True)).result == PowerResult.TOGGLED
    assert "unconfirmed" in caplog.text
    assert toggles(ram_eep_server) == 2


async def test_pending_command_can_be_cleared(ram_eep_server):
    ram_eep_server.power_state = PowerState.OFF
    async with PelletStove(ram_eep_server.host, profile="ram_eep_micronova") as stove:
        await stove.async_set_power(True)
        stove.clear_pending_power()
        assert (await stove.async_set_power(True)).result == PowerResult.TOGGLED


async def test_lost_acknowledgement_keeps_the_guard(ram_eep_server):
    ram_eep_server.power_state = PowerState.OFF
    ram_eep_server.toggle_body = "not json"
    async with PelletStove(ram_eep_server.host, profile="ram_eep_micronova") as stove:
        with pytest.raises(PelletStovePowerOutcomeUnknownError):
            await stove.async_set_power(True)
        assert stove.pending_power is True
        assert (await stove.async_set_power(True)).result == PowerResult.PENDING
    assert toggles(ram_eep_server) == 1


async def test_rejected_toggle_clears_the_guard(ram_eep_server):
    ram_eep_server.power_state = PowerState.OFF
    ram_eep_server.toggle_body = '{"result": false}'
    async with PelletStove(ram_eep_server.host, profile="ram_eep_micronova") as stove:
        with pytest.raises(PelletStoveRejectedError):
            await stove.async_set_power(True)
        assert stove.pending_power is None


@pytest.mark.parametrize("value", [0, -1.0])
def test_power_guard_must_be_positive(value):
    from aiowinet import PelletStoveValueError

    with pytest.raises(PelletStoveValueError):
        PelletStove("stove.example", power_guard=value)


def test_default_guard_lasts_a_whole_lighting():
    # A second toggle cancels the first one, and a stove may take most of a
    # quarter of an hour to report a new status: never shorten this lightly.
    assert DEFAULT_POWER_GUARD == 900
    assert PelletStove("192.0.2.1")._power_guard == 900
