"""Dialect detection and dialect-specific operations."""

from collections.abc import Mapping

import pytest

from aiopelletstove import (
    PelletStove,
    PelletStoveUnsupportedDialectError,
    PelletStoveUnsupportedError,
    PelletStoveValueError,
    PowerState,
    Profile,
    StoveState,
)
from aiopelletstove import registers as r
from aiopelletstove.dialects import DIALECTS
from aiopelletstove.dialects.base import RegisterKey


async def test_dialect_is_detected_on_first_read(stove_server):
    async with PelletStove(stove_server.host) as stove:
        assert stove.dialect is None
        await stove.async_read(r.POWER_STATE)
        assert stove.dialect == "ram_eep"


async def test_detection_read_is_reused_by_get_state(stove_server):
    async with PelletStove(stove_server.host) as stove:
        await stove.async_get_state()
    assert [req["category"] for req in stove_server.requests] == ["2", "11", "5"]


async def test_known_unsupported_dialect_is_named(stove_server):
    stove_server.body = '{"registers": [[1, 0]]}'
    async with PelletStove(stove_server.host) as stove:
        with pytest.raises(PelletStoveUnsupportedDialectError, match="registers"):
            await stove.async_get_state()
        assert stove.dialect is None


async def test_unknown_answer_format(stove_server):
    stove_server.body = '{"something": 1}'
    async with PelletStove(stove_server.host) as stove:
        with pytest.raises(PelletStoveUnsupportedDialectError, match="Unknown"):
            await stove.async_read(r.POWER_STATE)


@pytest.mark.parametrize("name", ["registers", "nonsense"])
def test_only_implemented_dialects_can_be_forced(name):
    with pytest.raises(PelletStoveValueError):
        PelletStove("stove.example", dialect=name)


@pytest.mark.parametrize("name", ["ram_eep", "params"])
def test_forced_dialect_is_known_before_any_read(name):
    assert PelletStove("stove.example", dialect=name).dialect == name


_TOY_POWER_STATE = r.Register("power_state", "ram", 0, read_only=True)
_TOY_PROFILE = Profile(
    name="toy_board",
    dialect="toy",
    status=PowerState,
    power_state=_TOY_POWER_STATE,
    target_temperature=r.Register("target_temperature", "ram", 1),
    power_level=r.Register("power_level", "ram", 2),
    state_registers=(_TOY_POWER_STATE,),
)


class _ToyDialect:
    """A made-up dialect, to show that one plugs in without touching the client."""

    name = "toy"
    profiles: tuple[Profile, ...] = (_TOY_PROFILE,)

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

    def write_request(self, reg: r.Register, raw: int) -> dict[str, str]:
        return {"key": "002", "regId": str(reg.reg_id), "value": str(raw)}

    def build_state(
        self, profile: Profile, values: Mapping[str, r.Value], include_diagnostics: bool
    ) -> StoveState:
        return StoveState(
            air_temperature=0.0,
            flue_temperature=0,
            power_state=profile.status(int(values["power_state"])),
            current_power=0,
            fan_speed=0,
            target_temperature=20.5,
            power_level=1,
            standby_mode=None,
            buzzer=None,
            enable_fan=None,
            fan2_regulation=None,
            fan3_regulation=None,
        )


async def test_a_new_dialect_plugs_in(stove_server, monkeypatch):
    monkeypatch.setitem(DIALECTS, "toy", _ToyDialect())
    stove_server.body = '{"toy": [[0, 4]]}'
    async with PelletStove(stove_server.host) as stove:
        state = await stove.async_get_state()
        assert stove.dialect == "toy"
        assert stove.profile == _TOY_PROFILE
        assert state.power_state == PowerState.RUNNING
        assert state.target_temperature == 20.5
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


async def test_target_temperature_is_a_float(stove_server):
    async with PelletStove(stove_server.host) as stove:
        state = await stove.async_get_state(include_diagnostics=False)
    assert isinstance(state.target_temperature, float)
    assert state.target_temperature == 23.0
