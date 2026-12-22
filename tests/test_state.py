"""Building a state from what the profile says of its registers."""

import dataclasses

import pytest

from aiowinet import PROFILES, PelletStove, PowerState, StoveAlarm, StoveState
from aiowinet._state import build_state
from aiowinet.exceptions import PelletStoveResponseError
from aiowinet.testing import FAKE_MODULES, FakeParams079Stove, FakeParamsStove

_PARAMS = [name for name in PROFILES if name.startswith("params_")]


def _fake(name):
    # Only the fallback profile has no module of its own.
    if name == "params_generic":
        return FakeParamsStove(model=42)
    return FAKE_MODULES[name].build()


def test_a_state_needs_only_a_status():
    state = StoveState(power_state=PowerState.OFF)
    others = {f.name for f in dataclasses.fields(StoveState)} - {"power_state"}
    assert {getattr(state, name) for name in others} == {None}
    with pytest.raises(TypeError):
        StoveState(PowerState.OFF)


async def test_power_255_is_no_answer_from_the_board():
    """Register 51 of a 0.79 module whose board never answered (Th3ABombs)."""
    async with FakeParams079Stove() as fake, PelletStove(fake.host) as stove:
        fake.set_register(51, 255)
        state = await stove.async_get_state()
        assert state.power_level is None
        assert state.target_temperature == 23.0
        assert await stove.async_read(stove.profile.power_level) is None


@pytest.mark.parametrize("name", _PARAMS)
async def test_every_setting_at_255_reads_as_absent(name):
    async with _fake(name) as fake, PelletStove(fake.host) as stove:
        await stove.async_get_state()
        fields = {
            field: reg
            for field, reg in stove.profile.registers_by_field().items()
            if 255 in reg.absent
        }
        assert {"air_temperature", "target_temperature", "power_level"} <= set(fields)
        for reg in fields.values():
            fake.set_register(reg.reg_id, 255)
        state = await stove.async_get_state()
    assert {field: getattr(state, field) for field in fields} == dict.fromkeys(fields)


async def test_a_write_the_board_does_not_report_is_an_error():
    async with FakeParamsStove() as fake, PelletStove(fake.host) as stove:
        fake._write = lambda data: fake._set_rows("param", 51, 255)
        with pytest.raises(PelletStoveResponseError, match="does not report it"):
            await stove.async_set_power_level(3)


def test_values_not_read_are_none():
    profile = PROFILES["ram_eep_micronova"]
    values = {reg.name: 1 for reg in profile.state_registers}
    state = build_state(profile, values)
    assert (state.total_hours, state.last_alarm) == (None, None)


def test_alarm_bits_of_two_registers():
    profile = PROFILES["thermorossi"]
    values = {reg.name: 0 for reg in profile.state_registers}
    low, high = (reg.name for reg in profile.alarm_register.registers)
    assert build_state(profile, values).alarms == frozenset()
    names = profile.alarm_register.names
    first = next(alarm for alarm in names if alarm is not None)
    bit = names.index(first)
    word = {low: 1 << bit} if bit < 16 else {high: 1 << (bit - 16)}
    assert first in build_state(profile, {**values, **word}).alarms
    assert build_state(profile, {**values, high: None}).alarms is None
    assert isinstance(first, StoveAlarm)
