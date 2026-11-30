"""Profiles: what the registers of one kind of stove board mean."""

import dataclasses

import pytest

from aiopelletstove import (
    PROFILES,
    Activity,
    PelletStove,
    PelletStoveUnsupportedError,
    PelletStoveValueError,
    PowerResult,
    PowerState,
)
from aiopelletstove.dialects import params as p


async def test_profile_is_chosen_with_the_dialect(stove_server, params_server):
    async with PelletStove(params_server.host) as stove:
        assert stove.profile is None
        await stove.async_get_state()
        assert stove.profile is not None
        assert stove.profile.name == "params_model1"
        assert not stove.profile.experimental
    async with PelletStove(stove_server.host) as stove:
        await stove.async_get_state()
        assert stove.profile is not None
        assert stove.profile.name == "ram_eep_micronova"


async def test_another_module_model_is_read_with_a_warning(params_server, caplog):
    params_server.body = None
    original = params_server._registers_answer

    def answer(frames, category):
        return {**original(frames, category), "model": 2}

    params_server._registers_answer = answer
    async with PelletStove(params_server.host) as stove:
        await stove.async_get_state()
        assert stove.profile is not None
        assert stove.profile.name == "params_model1"
    assert "Module model 2" in caplog.text


def test_profiles_by_name():
    assert set(PROFILES) == {"params_model1", "ram_eep_micronova", "thermorossi"}
    for name, profile in PROFILES.items():
        assert profile.name == name
        assert profile.source


@pytest.mark.parametrize("name", ["params_model1", "ram_eep_micronova"])
def test_forced_profile_fixes_the_dialect(name):
    stove = PelletStove("stove.example", profile=name)
    assert stove.profile is PROFILES[name]
    assert stove.dialect == PROFILES[name].dialect


def test_forced_dialect_uses_its_default_profile():
    assert (
        PelletStove("stove.example", dialect="params").profile
        is PROFILES["params_model1"]
    )


def test_profile_errors():
    with pytest.raises(PelletStoveValueError, match="Unknown profile"):
        PelletStove("stove.example", profile="nope")
    with pytest.raises(PelletStoveValueError, match="for the params dialect"):
        PelletStove("stove.example", dialect="ram_eep", profile="params_model1")


async def test_caller_provided_profile(params_server):
    # A stove whose board keeps the set point in register 242, in whole degrees,
    # and has no room fan: tried without a new library version.
    target = dataclasses.replace(p.TARGET_TEMPERATURE, reg_id=242, scale=1.0)
    custom = dataclasses.replace(
        PROFILES["params_model1"],
        name="my_board",
        target_temperature=target,
        state_registers=(p.ROOM_TEMPERATURE, p.POWER_STATE, target, p.POWER_LEVEL),
        room_fan=None,
        alarm_bits=None,
        verified_on="",
    )
    params_server.set_register(242, 21)
    async with PelletStove(params_server.host, profile=custom) as stove:
        state = await stove.async_get_state()
        assert state.target_temperature == 21.0
        assert state.alarms is None
        assert state.room_fan is None
        assert state.buzzer is None
        assert await stove.async_set_target_temperature(22) == 22.0
        with pytest.raises(PelletStoveUnsupportedError, match="my_board"):
            await stove.async_set_room_fan(80)
    assert custom.experimental
    assert params_server.requests[-2] == {
        "key": "002",
        "memory": "1",
        "regId": "242",
        "value": "22",
    }


@pytest.mark.parametrize(
    "status,activity",
    [
        (PowerState.OFF, Activity.OFF),
        (PowerState.AWAITING_FLAME_1, Activity.STARTING),
        (PowerState.LIGHTING, Activity.STARTING),
        (PowerState.RUNNING, Activity.ON),
        (PowerState.ASHPAN_CLEANING, Activity.ON),
        (PowerState.FINAL_CLEANING, Activity.SHUTTING_DOWN),
        (PowerState.STANDBY, Activity.STANDBY),
        (PowerState.ALARM, Activity.ALARM),
        (PowerState.ALARM_MEMORY, Activity.ALARM),
        (PowerState(42), Activity.UNKNOWN),
    ],
)
def test_micronova_activities(status, activity):
    assert status.activity == activity


async def test_ashpan_cleaning_confirms_a_start(params_server):
    params_server.power_state = PowerState.OFF
    async with PelletStove(params_server.host) as stove:
        assert (await stove.async_set_power(True)).result == PowerResult.TOGGLED
        params_server.power_state = PowerState.ASHPAN_CLEANING
        await stove.async_get_state()
        assert stove.pending_power is None
