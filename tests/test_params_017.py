"""A module model 5 ("AIR") with firmware 0.17, from diagnostics published in
notarobot63/thermorossi-ha issue 5 (see aiowinet.testing)."""

import pytest

from aiowinet import PelletStove, PelletStoveValueError, PowerResult, PowerState
from aiowinet.profiles.micronova import is_model5_air_board
from aiowinet.testing import FakeParams017Stove
from aiowinet.testing.captures import PARAMS_017_FIELDS, PARAMS_017_FRAMES


@pytest.fixture
async def model5_server():
    async with FakeParams017Stove() as fake:
        yield fake


def test_signature():
    answer = {
        **PARAMS_017_FIELDS,
        "params": PARAMS_017_FRAMES[2],
        "cat": 2,
        "model": 5,
    }
    assert is_model5_air_board(answer)
    assert not is_model5_air_board({**answer, "bk": 0})
    assert not is_model5_air_board({**answer, "stoveName": "OTHER"})
    assert not is_model5_air_board({**answer, "params": PARAMS_017_FRAMES[1]})


async def test_set_point_in_whole_degrees(model5_server):
    async with PelletStove(model5_server.host) as stove:
        state = await stove.async_get_state()
        assert stove.profile is not None
        assert stove.profile.name == "params_model5_air"
        assert stove.profile.experimental
        # The set point is 21 C on the stove: halving it was the bug fixed in
        # thermorossi-ha issue 5.
        assert state.target_temperature == 21.0
        assert state.air_temperature == 22.0
        assert state.power_level == 2
        assert state.power_state == PowerState.OFF
        assert await stove.async_set_target_temperature(20) == 20.0
        with pytest.raises(PelletStoveValueError, match="minimum is 7"):
            await stove.async_set_target_temperature(6)
        assert (await stove.async_set_power(True)).result == PowerResult.TOGGLED
    writes = [req for req in model5_server.requests if req["key"] != "020"]
    assert writes == [
        {"key": "002", "memory": "1", "regId": "50", "value": "20"},
        {"key": "022"},
    ]
    assert {req["category"] for req in model5_server.requests if "category" in req} == {
        "2"
    }
