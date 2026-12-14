"""A module model 0 with firmware 0.79 (category 2 from a real capture)."""

import pytest

from aiowinet import PelletStove, PelletStoveResponseError
from aiowinet.dialects.params import POWER_STATE
from aiowinet.testing import FakeParams079Stove


@pytest.fixture
async def model0_server():
    async with FakeParams079Stove() as fake:
        yield fake


async def test_status_category_is_read_with_the_module_scales(model0_server, caplog):
    async with PelletStove(model0_server.host) as stove:
        await stove.async_read(POWER_STATE)
        assert stove.dialect == "params"
        assert stove.module_model == 0
        profile = stove.profile
        assert profile is not None
        assert profile.name == "params_model1"
        # The module sends its own power range and scales: the profile's
        # registers carry them, not the registers of the dialect module.
        assert profile.power_level.maximum == 5
        status = [reg for reg in profile.state_registers if reg.category == 2]
        values = await stove.async_read_many(status)
    assert values["air_temperature"] == 23.0  # 46 x tempDiv 0.5
    assert values["target_temperature"] == 23.0  # 23 x setTempDiv 1
    assert values["power_level"] == 3
    assert values["power_state"] == 0
    assert "Module model 0" in caplog.text
    assert model0_server.peak == 1


async def test_full_state_needs_the_preferences_category(model0_server):
    # The preferences of params_model1 (stand-by, buzzer, room fan) live in
    # category 11. Nobody has shown what a model 0 module answers there: until
    # a real report does, a missing preference register fails the whole read.
    async with PelletStove(model0_server.host) as stove:
        with pytest.raises(PelletStoveResponseError, match="standby_mode"):
            await stove.async_get_state()


async def test_preferences_in_category_11_complete_the_state(model0_server):
    model0_server.frames[11] = [[52, 1], [53, 0], [55, 10]]
    async with PelletStove(model0_server.host) as stove:
        state = await stove.async_get_state()
    assert state.standby_mode is True
    assert state.room_fan == 100
    assert state.air_temperature == 23.0
