"""Dialect detection and dialect-specific operations."""

from collections.abc import Mapping

import pytest

from aiowinet import (
    PelletStove,
    PelletStoveUnsupportedDialectError,
    PelletStoveUnsupportedError,
    PelletStoveValueError,
    PowerState,
    Profile,
)
from aiowinet._register import Register
from aiowinet.dialects import DIALECTS
from aiowinet.dialects.base import RegisterKey
from aiowinet.profiles import micronova as m


async def test_dialect_is_detected_on_first_read(ram_eep_server):
    async with PelletStove(ram_eep_server.host) as stove:
        assert stove.dialect is None
        await stove.async_read(m.RAM_EEP_POWER_STATE)
        assert stove.dialect == "ram_eep"


async def test_detection_read_is_reused_by_get_state(ram_eep_server):
    async with PelletStove(ram_eep_server.host) as stove:
        await stove.async_get_state()
    assert [req["category"] for req in ram_eep_server.requests] == ["2", "11", "5"]


async def test_unknown_answer_format(ram_eep_server):
    ram_eep_server.body = '{"something": 1}'
    async with PelletStove(ram_eep_server.host) as stove:
        with pytest.raises(PelletStoveUnsupportedDialectError, match="Unknown"):
            await stove.async_read(m.RAM_EEP_POWER_STATE)


@pytest.mark.parametrize("name", ["rest_api", "nonsense"])
def test_only_implemented_dialects_can_be_forced(name):
    with pytest.raises(PelletStoveValueError):
        PelletStove("stove.example", dialect=name)


@pytest.mark.parametrize("name", ["ram_eep", "params", "registers"])
def test_forced_dialect_is_known_before_any_read(name):
    assert PelletStove("stove.example", dialect=name).dialect == name


_TOY_POWER_STATE = Register("power_state", "ram", 0, read_only=True)
# Register names are free: the profile says what each setting is.
_TOY_SET_POINT = Register("wanted", "ram", 1, fmt=float, scale=0.5)
_TOY_POWER = Register("heat", "ram", 2)
# Stands for the profile and for the fallback of the made-up dialect.
_TOY_PROFILE = Profile(
    name="toy_board",
    dialect="toy",
    status=PowerState,
    power_state=_TOY_POWER_STATE,
    target_temperature=_TOY_SET_POINT,
    power_level=_TOY_POWER,
    state_registers=(_TOY_POWER_STATE, _TOY_SET_POINT, _TOY_POWER),
)


class _ToyDialect:
    """A made-up dialect, to show that one plugs in without touching the client."""

    name = "toy"
    profiles: tuple[Profile, ...] = (_TOY_PROFILE,)
    fallback: Profile = _TOY_PROFILE
    detection_category = 2

    def matches(self, payload: Mapping[str, object]) -> bool:
        return isinstance(payload.get("toy"), list)

    def select_profile(self, payload: Mapping[str, object]) -> Profile:
        return _TOY_PROFILE

    def parse_registers(
        self, payload: Mapping[str, object], category: int
    ) -> dict[RegisterKey, int]:
        rows = payload["toy"]
        assert isinstance(rows, list)
        return {("ram", reg_id): value for reg_id, value in rows}

    def write_request(self, reg: Register, raw: int) -> dict[str, str]:
        return {"key": "002", "regId": str(reg.reg_id), "value": str(raw)}


async def test_a_new_dialect_plugs_in(ram_eep_server, monkeypatch):
    monkeypatch.setitem(DIALECTS, "toy", _ToyDialect())
    ram_eep_server.body = '{"toy": [[0, 4], [1, 41], [2, 3]]}'
    async with PelletStove(ram_eep_server.host) as stove:
        state = await stove.async_get_state()
        assert stove.dialect == "toy"
        assert stove.profile == _TOY_PROFILE
        assert state.power_state == PowerState.RUNNING
        assert state.target_temperature == 20.5
        assert state.power_level == 3
        assert state.air_temperature is None
        assert state.buzzer is None
        with pytest.raises(PelletStoveUnsupportedError):
            await stove.async_set_fan_regulation("fan2", "4")
        with pytest.raises(PelletStoveUnsupportedError):
            await stove.async_set_room_fan(80)


@pytest.mark.parametrize(
    "state,is_on,is_off,is_alarm",
    [
        (PowerState.OFF, False, True, False),
        (PowerState.RUNNING, True, False, False),
        (PowerState.FINAL_CLEANING, False, False, False),
        (PowerState.ALARM, False, False, True),
        (PowerState.ALARM_MEMORY, False, False, True),
        (PowerState(42), False, False, False),
    ],
)
def test_alarm_is_neither_on_nor_off(state, is_on, is_off, is_alarm):
    assert (state.is_on, state.is_off, state.is_alarm) == (is_on, is_off, is_alarm)


async def test_target_temperature_is_a_float(ram_eep_server):
    async with PelletStove(ram_eep_server.host) as stove:
        state = await stove.async_get_state(include_diagnostics=False)
    assert isinstance(state.target_temperature, float)
    assert state.target_temperature == 23.0
