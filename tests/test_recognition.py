"""The board is recognised again while the client lives.

A module may be updated, and answer with other scales, weeks after the client
was created; and one odd answer must not leave a stove read only for ever.
"""

import json
import logging

import pytest
from aiohttp import web

from aiowinet import (
    PROFILES,
    PelletStove,
    PelletStoveResponseError,
    PelletStoveUnsupportedError,
    PowerResult,
    PowerState,
)
from aiowinet.testing import FakeParams079Stove, FakeParamsStove


def writes(fake):
    return [req for req in fake.requests if req.get("key") in ("002", "022")]


def update_module(fake):
    """The answers of the same stove after an update to firmware 0.79."""
    fake.answer_fields = {
        "tempDiv": 0.5,
        "setTempDiv": 1,
        "numPower": 5,
        "custom": 27436,
        "stoveName": "AIR",
    }
    fake.set_register(50, 21)


async def test_an_updated_module_is_not_written_with_the_old_scale(caplog):
    async with FakeParamsStove() as fake, PelletStove(fake.host) as stove:
        assert (await stove.async_get_state()).target_temperature == 21
        assert stove.profile is PROFILES["params_model1"]
        update_module(fake)
        assert (await stove.async_get_state()).target_temperature == 21
        assert stove.profile.name == "params_generic"
        with pytest.raises(PelletStoveUnsupportedError):
            await stove.async_set_target_temperature(20)
        await stove.async_get_state()
    assert writes(fake) == []
    # Said once, not at every read.
    assert caplog.text.count("does not answer as before") == 1
    assert caplog.text.count("not recognised") == 1


@pytest.mark.parametrize(
    "command",
    [
        lambda stove: stove.async_set_target_temperature(20),
        lambda stove: stove.async_set_power_level(2),
        lambda stove: stove.async_set_power(True),
        lambda stove: stove.async_toggle_power(),
        lambda stove: stove.async_clear_alarm(),
    ],
)
async def test_a_command_long_after_the_last_read_checks_the_board(
    monkeypatch, command
):
    # Nobody read the stove since the update: the command finds out by itself.
    monkeypatch.setattr("aiowinet.client._RECOGNITION_MAX_AGE", 0)
    async with FakeParamsStove() as fake, PelletStove(fake.host) as stove:
        fake.power_state = PowerState.OFF
        await stove.async_get_state()
        update_module(fake)
        with pytest.raises(PelletStoveUnsupportedError):
            await command(stove)
    assert writes(fake) == []


async def test_one_odd_first_answer_is_forgotten(caplog):
    caplog.set_level(logging.INFO)
    async with FakeParamsStove() as fake, PelletStove(fake.host) as stove:
        fake.answer_fields = {"unexpected": 1}
        await stove.async_get_state()
        assert stove.profile.name == "params_generic"
        fake.answer_fields = {}
        await stove.async_get_state()
        assert stove.profile is PROFILES["params_model1"]
        assert await stove.async_set_target_temperature(20) == 20
    assert "board confirmed" in caplog.text


async def test_one_answer_is_not_enough_to_write_again():
    async with FakeParamsStove() as fake, PelletStove(fake.host) as stove:
        fake.answer_fields = {"unexpected": 1}
        reg = PROFILES["params_model1"].power_state
        await stove.async_read(reg)
        fake.answer_fields = {}
        await stove.async_read(reg)  # the first good answer
        reads = len(fake.requests)
        assert await stove.async_set_power_level(3) == 3
    # The command asked for a second one before it wrote.
    keys = [req["key"] for req in fake.requests[reads:]]
    assert keys == ["020", "002", "020"]


async def test_a_board_that_keeps_changing_is_never_written():
    async with FakeParamsStove() as fake, PelletStove(fake.host) as stove:
        await stove.async_get_state()
        good, odd = fake.registers_answer(2), {**fake.registers_answer(2), "odd": 1}
        answers = 0

        async def responder(request, data):
            nonlocal answers
            if data.get("category") != "2":
                return None
            answers += 1
            return web.Response(text=json.dumps(odd if answers % 2 else good))

        fake.responder = responder
        for on in (True, False, True):
            await stove.async_get_state()
            assert not stove.profile.writable
            with pytest.raises((PelletStoveResponseError, PelletStoveUnsupportedError)):
                await stove.async_set_power(on)
    assert writes(fake) == []


async def test_scales_that_change_are_followed_and_confirmed():
    async with FakeParams079Stove() as fake, PelletStove(fake.host) as stove:
        await stove.async_get_state()
        before = stove.profile
        await stove.async_get_state()
        assert stove.profile is before  # equal answers keep the same object
        fake.answer_fields = {**fake.answer_fields, "setTempDiv": 0.5}
        fake.set_register(50, 42)
        state = await stove.async_get_state()
        assert (stove.profile.name, state.target_temperature) == ("params_model0", 21)
        assert await stove.async_set_target_temperature(20.5) == 20.5
    assert writes(fake)[-1]["value"] == "41"


async def test_a_given_profile_is_never_changed():
    async with (
        FakeParamsStove() as fake,
        PelletStove(fake.host, profile="params_model1") as stove,
    ):
        await stove.async_get_state()
        update_module(fake)
        await stove.async_get_state()
        assert stove.profile is PROFILES["params_model1"]
        requests = len(fake.requests)
        await stove.async_set_power_level(2)
        assert len(fake.requests) == requests + 2  # the write and its readback


async def test_an_answer_without_registers_changes_nothing():
    async with FakeParamsStove() as fake, PelletStove(fake.host) as stove:
        await stove.async_get_state()

        async def responder(request, data):
            if data.get("category") != "2":
                return None
            return web.Response(text='{"params": [], "cat": 2, "odd": 1}')

        fake.responder = responder
        with pytest.raises(PelletStoveResponseError, match="Missing register"):
            await stove.async_get_state()
        assert stove.profile is PROFILES["params_model1"]


async def test_a_pending_command_outlives_a_change_of_profile():
    async with FakeParamsStove() as fake, PelletStove(fake.host) as stove:
        fake.power_state = PowerState.OFF
        assert (await stove.async_set_power(True)).result is PowerResult.TOGGLED
        fake.answer_fields = {"unexpected": 1}
        await stove.async_get_state()
        fake.answer_fields = {}
        await stove.async_get_state()
        assert stove.pending_power is True
        assert (await stove.async_set_power(True)).result is PowerResult.PENDING
