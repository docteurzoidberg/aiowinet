"""A module model 0 with firmware 0.79 and the default customisation code.

Category 2 and the module settings come from a capture published in
notarobot63/thermorossi-ha issue 4: the stove lights (0, 1, 2), register 3
reads 4 once right after the toggle, then the stove is turned off during the
wait for the flame (6); set point and power writes are read back at once.
"""

import pytest

from aiowinet import (
    PelletStove,
    PelletStoveUnsupportedError,
    PowerResult,
    PowerState,
)
from aiowinet.profiles.micronova import is_model0_default_board
from aiowinet.testing import FakeParams079Stove


@pytest.fixture
async def model0_server():
    async with FakeParams079Stove() as fake:
        yield fake


def test_signature():
    fields = FakeParams079Stove().registers_answer(2)
    assert is_model0_default_board(fields)
    assert not is_model0_default_board({**fields, "custom": 27436})
    assert not is_model0_default_board({**fields, "model": 1})
    no_scales = dict(fields)
    del no_scales["setTempDiv"]
    assert not is_model0_default_board(no_scales)
    # "isOld" was false on the only board seen, and its meaning is not known.
    assert not is_model0_default_board({**fields, "isOld": True})
    no_old = dict(fields)
    del no_old["isOld"]
    assert not is_model0_default_board(no_old)
    rows = fields["params"]
    assert not is_model0_default_board({**fields, "params": [*rows, [900, 0]]})
    assert not is_model0_default_board({**fields, "params": rows[:-1]})


async def test_state_with_the_module_scales(model0_server, caplog):
    async with PelletStove(model0_server.host) as stove:
        state = await stove.async_get_state()
        assert stove.dialect == "params"
        assert stove.module_model == 0
        profile = stove.profile
        assert profile is not None
        assert profile.name == "params_model0"
        assert profile.writable
        assert profile.experimental
        assert profile.power_level.maximum == 5  # numPower
    assert state.air_temperature == 23.0  # 46 x tempDiv 0.5
    assert state.target_temperature == 23.0  # 23 x setTempDiv 1
    assert state.power_level == 3
    assert state.power_state == PowerState.OFF
    assert state.flue_temperature == 34  # 4 + 30
    assert state.alarms == frozenset()
    # Category 11 holds the preferences of the Invicta board; nobody has shown
    # what a model 0 module answers there, so it is not read.
    assert state.standby_mode is None
    assert state.room_fan is None
    assert {req["category"] for req in model0_server.requests} == {"2"}
    assert "not recognised" not in caplog.text
    assert model0_server.peak == 1


async def test_register_3_while_lighting_is_no_alarm(model0_server):
    model0_server.power_state = PowerState.AWAITING_FLAME_1
    model0_server.set_register(3, 4)
    async with PelletStove(model0_server.host) as stove:
        state = await stove.async_get_state()
    assert state.alarms == frozenset()


async def test_writes_as_in_the_capture(model0_server):
    async with PelletStove(model0_server.host) as stove:
        assert await stove.async_set_target_temperature(24) == 24.0
        assert await stove.async_set_power_level(2) == 2
        outcome = await stove.async_set_power(True)
        assert outcome.result == PowerResult.TOGGLED
        with pytest.raises(PelletStoveUnsupportedError, match="params_model0"):
            await stove.async_clear_alarm()
    writes = [req for req in model0_server.requests if req["key"] != "020"]
    assert writes == [
        {"key": "002", "memory": "1", "regId": "50", "value": "24"},
        {"key": "002", "memory": "1", "regId": "51", "value": "2"},
        {"key": "022"},
    ]


async def test_another_customisation_code_is_read_only(model0_server, caplog):
    model0_server.answer_fields["custom"] = 27436
    async with PelletStove(model0_server.host) as stove:
        state = await stove.async_get_state()
        assert stove.profile is not None
        assert stove.profile.name == "params_generic"
        with pytest.raises(PelletStoveUnsupportedError, match="only reads"):
            await stove.async_set_target_temperature(21)
    assert state.target_temperature == 23.0  # the module's setTempDiv applies
    assert "not recognised (module model 0, customisation code 27436)" in caplog.text
    assert {req["key"] for req in model0_server.requests} == {"020"}
