"""Scales sent with the values by some "params" firmwares (0.79)."""

import pytest

from aiopelletstove import PROFILES, PelletStove, PelletStoveValueError


async def test_firmware_042_keeps_the_profile_scales(params_server):
    async with PelletStove(params_server.host) as stove:
        state = await stove.async_get_state()
        assert stove.profile is PROFILES["params_model1"]
    assert (state.air_temperature, state.target_temperature) == (19.5, 20.5)
    # No key=019 or other extra request.
    assert [req["key"] for req in params_server.requests] == ["020", "020"]


async def test_scales_from_the_answer(params_server):
    params_server.answer_fields = {"tempDiv": 0.1, "setTempDiv": 1, "numPower": 3}
    params_server.set_register(0, 195)
    params_server.set_register(50, 21)
    async with PelletStove(params_server.host) as stove:
        state = await stove.async_get_state()
        assert stove.profile is not None
        assert stove.profile.name == "params_model1"
        assert (state.air_temperature, state.target_temperature) == (19.5, 21.0)
        assert await stove.async_set_target_temperature(22) == 22.0
        with pytest.raises(PelletStoveValueError):
            await stove.async_set_target_temperature(21.5)
        with pytest.raises(PelletStoveValueError, match="maximum is 3"):
            await stove.async_set_power_level(4)
        assert await stove.async_set_power_level(3) == 3
    assert {"key": "002", "memory": "1", "regId": "50", "value": "22"} in (
        params_server.requests
    )


@pytest.mark.parametrize("bad", [0, -1, "0.5", True, None])
async def test_invalid_scales_are_ignored(params_server, bad):
    params_server.answer_fields = {"tempDiv": bad, "setTempDiv": bad, "numPower": bad}
    async with PelletStove(params_server.host) as stove:
        state = await stove.async_get_state()
        assert stove.profile is PROFILES["params_model1"]
    assert state.target_temperature == 20.5


async def test_unknown_customisation_code_is_warned(params_server, caplog):
    params_server.answer_fields = {"custom": 12}
    async with PelletStove(params_server.host) as stove:
        await stove.async_get_state()
    assert "customisation code 12" in caplog.text


async def test_default_customisation_code_is_silent(params_server, caplog):
    params_server.answer_fields = {"custom": 65535}
    async with PelletStove(params_server.host) as stove:
        await stove.async_get_state()
    assert "customisation" not in caplog.text
