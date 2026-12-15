"""A module model 0 with firmware 0.79 (category 2 from a real capture).

No profile is verified for it yet: it is read with ``params_generic``, which
applies the scales the module sends and never writes.
"""

import pytest

from aiowinet import PelletStove, PelletStoveUnsupportedError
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
        assert profile.name == "params_generic"
        assert not profile.writable
        assert profile.experimental
        # The module sends its own power range and scales: the profile's
        # registers carry them.
        assert profile.power_level.maximum == 5
        values = await stove.async_read_many(profile.state_registers)
    assert values["air_temperature"] == 23.0  # 46 x tempDiv 0.5
    assert values["target_temperature"] == 23.0  # 23 x setTempDiv 1
    assert values["power_level"] == 3
    assert values["power_state"] == 0
    assert "not recognised (module model 0, customisation code 65535)" in caplog.text
    assert model0_server.peak == 1


async def test_full_state_reads_category_2_only(model0_server):
    # Category 11 holds the preferences of the Invicta board; nobody has shown
    # what a model 0 module answers there, so it is not read.
    async with PelletStove(model0_server.host) as stove:
        state = await stove.async_get_state()
    assert state.air_temperature == 23.0
    assert state.standby_mode is None
    assert state.room_fan is None
    assert state.alarms is None
    assert {req["category"] for req in model0_server.requests} == {"2"}


async def test_nothing_is_written(model0_server):
    async with PelletStove(model0_server.host) as stove:
        with pytest.raises(PelletStoveUnsupportedError, match="only reads"):
            await stove.async_set_target_temperature(21)
        with pytest.raises(PelletStoveUnsupportedError, match="only reads"):
            await stove.async_set_power(True)
        with pytest.raises(PelletStoveUnsupportedError, match="only reads"):
            await stove.async_toggle_power()
        with pytest.raises(PelletStoveUnsupportedError, match="only reads"):
            await stove.async_clear_alarm()
    assert {req["key"] for req in model0_server.requests} == {"020"}
