"""Clearing an alarm from Home Assistant instead of walking to the stove."""

import pytest

from aiowinet import (
    PelletStove,
    PelletStovePowerOutcomeUnknownError,
    PelletStoveRejectedError,
    PelletStoveUnsupportedError,
    PowerResult,
    PowerState,
)


def toggles(server):
    return [req for req in server.requests if req["key"] == "022"]


@pytest.mark.parametrize("alarm", [PowerState.ALARM, PowerState.ALARM_MEMORY])
async def test_clear_alarm_then_final_cleaning_then_off(params_server, alarm):
    params_server.power_state = alarm
    async with PelletStove(params_server.host) as stove:
        assert (await stove.async_clear_alarm()).result == PowerResult.TOGGLED
        assert stove.pending_power is False
        # The stove still reports the alarm for a while: nothing more is sent.
        assert (await stove.async_clear_alarm()).result == PowerResult.PENDING
        assert (await stove.async_set_power(True)).result == PowerResult.PENDING
        # Final cleaning confirms it, like any shutdown.
        params_server.power_state = PowerState.FINAL_CLEANING
        await stove.async_get_state()
        assert stove.pending_power is None
        params_server.power_state = PowerState.OFF
        assert (await stove.async_set_power(True)).result == PowerResult.TOGGLED
    assert len(toggles(params_server)) == 2


@pytest.mark.parametrize(
    "status",
    [PowerState.OFF, PowerState.RUNNING, PowerState.FINAL_CLEANING, PowerState(42)],
)
async def test_nothing_is_sent_outside_alarms(params_server, status):
    params_server.power_state = status
    async with PelletStove(params_server.host) as stove:
        outcome = await stove.async_clear_alarm()
    assert outcome.result == PowerResult.BLOCKED
    assert outcome.state == status
    assert toggles(params_server) == []


async def test_set_power_still_refuses_alarms(params_server):
    params_server.power_state = PowerState.ALARM
    async with PelletStove(params_server.host) as stove:
        assert (await stove.async_set_power(False)).result == PowerResult.BLOCKED
        assert (await stove.async_set_power(True)).result == PowerResult.BLOCKED
    assert toggles(params_server) == []


async def test_unknown_in_ram_eep_dialect(ram_eep_server):
    ram_eep_server.power_state = PowerState.ALARM
    async with PelletStove(ram_eep_server.host) as stove:
        with pytest.raises(PelletStoveUnsupportedError):
            await stove.async_clear_alarm()
    assert toggles(ram_eep_server) == []


async def test_rejected_clear_drops_the_guard(params_server):
    params_server.power_state = PowerState.ALARM
    params_server.toggle_body = '{"result": false}'
    async with PelletStove(params_server.host) as stove:
        with pytest.raises(PelletStoveRejectedError):
            await stove.async_clear_alarm()
        assert stove.pending_power is None


async def test_lost_acknowledgement_keeps_the_guard(params_server):
    params_server.power_state = PowerState.ALARM
    params_server.toggle_body = "not json"
    async with PelletStove(params_server.host) as stove:
        with pytest.raises(PelletStovePowerOutcomeUnknownError):
            await stove.async_clear_alarm()
        assert (await stove.async_clear_alarm()).result == PowerResult.PENDING
    assert len(toggles(params_server)) == 1


async def test_request_matches_the_web_application(params_server):
    params_server.power_state = PowerState.ALARM
    async with PelletStove(params_server.host) as stove:
        await stove.async_clear_alarm()
    assert params_server.bodies == ["key=020&category=2", "key=022"]
