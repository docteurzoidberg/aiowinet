"""Scales sent with the values by some "params" firmwares (0.79)."""

import pytest

from aiowinet import PROFILES, PelletStove, PelletStoveValueError
from aiowinet._register import encode
from aiowinet.dialects.params import with_module_scales


async def test_firmware_042_keeps_the_profile_scales(params_server):
    async with PelletStove(params_server.host) as stove:
        state = await stove.async_get_state()
        assert stove.profile is PROFILES["params_model1"]
    assert (state.air_temperature, state.target_temperature) == (21.0, 21.0)
    # No key=019 or other extra request.
    assert [req["key"] for req in params_server.requests] == ["020", "020"]


async def test_scales_from_the_answer(params_server):
    params_server.answer_fields = {"tempDiv": 0.1, "setTempDiv": 1, "numPower": 3}
    params_server.set_register(0, 195)
    params_server.set_register(50, 21)
    async with PelletStove(params_server.host) as stove:
        state = await stove.async_get_state()
        # Scales come with firmwares other than the one params_model1 was
        # verified on: the board is read with the generic profile.
        assert stove.profile is not None
        assert stove.profile.name == "params_generic"
        assert stove.profile.power_level.maximum == 3
    assert (state.air_temperature, state.target_temperature) == (19.5, 21.0)


def test_scales_apply_to_writes():
    profile = with_module_scales(
        PROFILES["params_model1"], {"setTempDiv": 1, "numPower": 3}
    )
    assert encode(profile.target_temperature, 22) == 22
    with pytest.raises(PelletStoveValueError):
        encode(profile.target_temperature, 21.5)
    with pytest.raises(PelletStoveValueError, match="maximum is 3"):
        encode(profile.power_level, 4)
    assert encode(profile.power_level, 3) == 3


@pytest.mark.parametrize("bad", [0, -1, "0.5", True, None])
async def test_invalid_scales_are_ignored(params_server, bad):
    params_server.answer_fields = {"tempDiv": bad, "setTempDiv": bad, "numPower": bad}
    async with PelletStove(params_server.host) as stove:
        state = await stove.async_get_state()
        assert stove.profile is PROFILES["params_generic"]
    assert state.target_temperature == 21.0


@pytest.mark.parametrize("custom", [12, 65535])
async def test_customisation_code_is_reported(params_server, caplog, custom):
    # Only firmware 0.79 sends a customisation code: never the verified board.
    params_server.answer_fields = {"custom": custom}
    async with PelletStove(params_server.host) as stove:
        await stove.async_get_state()
        assert stove.profile is PROFILES["params_generic"]
    assert f"customisation code {custom}" in caplog.text
