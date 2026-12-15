"""Profiles: what the registers of one kind of stove board mean."""

import dataclasses

import pytest

from aiowinet import (
    CLEAR_BY_POWER_OFF,
    PROFILES,
    Activity,
    AlarmBits,
    AlarmCodes,
    PelletStove,
    PelletStoveUnsupportedError,
    PelletStoveValueError,
    PowerResult,
    PowerState,
    StoveAlarm,
)
from aiowinet.profiles import micronova as p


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


async def test_another_module_model_is_read_only(params_server, caplog):
    params_server.answer_fields = {"model": 2}
    async with PelletStove(params_server.host) as stove:
        state = await stove.async_get_state()
        assert stove.profile is PROFILES["params_generic"]
        with pytest.raises(PelletStoveUnsupportedError, match="only reads"):
            await stove.async_set_power_level(3)
    assert state.power_level == 2
    assert "not recognised (module model 2" in caplog.text
    assert {req["key"] for req in params_server.requests} == {"020"}


# Register answer fields of the verified board (Invicta Fontica 8, firmware
# 0.42), read on 2026-12-15, and of a Ravelli AIR-TOUCH board, which also
# answers model 1 (Greite/ha-ravelli-smart-wifi, firmware 0.51).
FONTICA_FIELDS = {"cat": 2, "signal": 2, "bk": 0, "authLevel": 0, "model": 1}
RAVELLI_FIELDS = {
    "localWeb": 1,
    "cat": 2,
    "authLevel": 0,
    "signal": 2,
    "model": 1,
    "flame": 0,
    "chrono": 0,
    "alr": "",
}


def test_model1_board_signature():
    assert p.is_model1_board({**FONTICA_FIELDS, "name": "Poele salon", "params": []})
    assert not p.is_model1_board(RAVELLI_FIELDS)
    assert not p.is_model1_board({**FONTICA_FIELDS, "model": 2})
    assert not p.is_model1_board({**FONTICA_FIELDS, "tempDiv": 0.5})
    no_bk = dict(FONTICA_FIELDS)
    del no_bk["bk"]
    assert not p.is_model1_board(no_bk)
    # A field no answer of firmware 0.42 holds, even one never seen anywhere:
    # another board or another firmware, read only.
    assert not p.is_model1_board({**FONTICA_FIELDS, "params": [], "newField": 1})


def test_model1_board_signature_real_answer():
    # Category 2 of the Invicta Fontica 8 (firmware 0.42), read on 2026-12-15
    # with the module name replaced.
    answer = {
        "params": [[0, 42], [1, 6], [2, 7], [3, 0], [50, 42], [51, 2], [242, 0]],
        "cat": 2,
        "signal": 2,
        "bk": 0,
        "authLevel": 0,
        "model": 1,
        "name": "Stove",
    }
    assert p.is_model1_board(answer)


async def test_model1_answer_of_another_board_is_read_only(params_server):
    # Same model number, other registers: writing params_model1 values would
    # set a Ravelli AIR-TOUCH to twice the requested temperature.
    original = params_server._registers_answer

    def answer(frames, category):
        fields = original(frames, category)
        del fields["bk"]
        return {**fields, **RAVELLI_FIELDS, "cat": category}

    params_server._registers_answer = answer
    async with PelletStove(params_server.host) as stove:
        await stove.async_get_state()
        assert stove.profile is PROFILES["params_generic"]
        with pytest.raises(PelletStoveUnsupportedError, match="only reads"):
            await stove.async_set_target_temperature(20)
    assert {req["key"] for req in params_server.requests} == {"020"}


async def test_forced_dialect_still_recognises_the_board(params_server):
    params_server.answer_fields = {"model": 2}
    async with PelletStove(params_server.host, dialect="params") as stove:
        # Until the first answer, the default profile of the dialect.
        assert stove.profile is PROFILES["params_model1"]
        with pytest.raises(PelletStoveUnsupportedError, match="only reads"):
            await stove.async_set_target_temperature(20)
        assert stove.profile is PROFILES["params_generic"]
    assert [req["key"] for req in params_server.requests] == ["020"]


async def test_forced_dialect_on_the_verified_board(params_server):
    async with PelletStove(params_server.host, dialect="params") as stove:
        assert await stove.async_set_target_temperature(21) == 21.0
        assert stove.profile is PROFILES["params_model1"]
    # The first answer chooses the profile before anything is written.
    assert [req["key"] for req in params_server.requests] == ["020", "002", "020"]


async def test_forced_profile_writes_on_any_board(params_server):
    # A caller who passes a profile takes responsibility for it.
    params_server.answer_fields = {"model": 2}
    async with PelletStove(params_server.host, profile="params_model1") as stove:
        assert await stove.async_set_target_temperature(21) == 21.0
        assert stove.profile is PROFILES["params_model1"]


def test_profiles_by_name():
    assert set(PROFILES) == {
        "params_model1",
        "params_model0",
        "params_model5_air",
        "params_ravelli_air_rds",
        "params_ravelli_ktr_air",
        "params_ravelli_ktr_air_bldc",
        "params_generic",
        "ram_eep_micronova",
        "ram_eep_bestove",
        "params_ravelli_ktr_hydro",
        "thermorossi",
    }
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
    target = dataclasses.replace(p.PARAMS_TARGET_TEMPERATURE, reg_id=242, scale=1.0)
    custom = dataclasses.replace(
        PROFILES["params_model1"],
        name="my_board",
        target_temperature=target,
        state_registers=(
            p.PARAMS_AIR_TEMPERATURE,
            p.PARAMS_POWER_STATE,
            target,
            p.PARAMS_POWER_LEVEL,
        ),
        room_fan=None,
        alarm_register=None,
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


def test_every_known_profile_but_the_generic_one_names_stoves():
    from aiowinet.dialects import PROFILES

    for name, profile in PROFILES.items():
        assert bool(profile.stoves) == (name != "params_generic"), name
        assert all(stove and stove == stove.strip() for stove in profile.stoves)


_MODEL1 = PROFILES["params_model1"]


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        # G1: the params dialect reads the room temperature of every state.
        (
            {
                "state_registers": (
                    p.PARAMS_POWER_STATE,
                    p.PARAMS_TARGET_TEMPERATURE,
                    p.PARAMS_POWER_LEVEL,
                )
            },
            "reads air_temperature",
        ),
        (
            {"state_registers": (p.PARAMS_AIR_TEMPERATURE, p.PARAMS_POWER_STATE)},
            "power_level",
        ),
        (
            {"state_registers": p.PARAMS_MODEL1_PREFERENCE_REGISTERS},
            r"power_state \(power_state\) is not in state_registers",
        ),
        (
            {
                "state_registers": tuple(
                    r for r in p.PARAMS_MODEL1_REGISTERS if r is not p.PARAMS_ALARM_BITS
                )
            },
            "alarm_register",
        ),
        ({"alarm_clear": CLEAR_BY_POWER_OFF}, "needs an absolute power command"),
        (
            {"power": None, "alarm_clear": CLEAR_BY_POWER_OFF},
            "needs an absolute power command",
        ),
        ({"alarm_register": AlarmBits(p.PARAMS_ALARM_BITS, ())}, "use AlarmCodes"),
    ],
)
def test_incoherent_profile_is_refused(changes, problem):
    with pytest.raises(PelletStoveValueError, match=problem):
        dataclasses.replace(_MODEL1, name="broken", **changes)


def test_ram_eep_profile_needs_what_its_dialect_reads():
    with pytest.raises(PelletStoveValueError, match="reads current_power"):
        dataclasses.replace(
            PROFILES["ram_eep_micronova"],
            state_registers=tuple(
                reg
                for reg in PROFILES["ram_eep_micronova"].state_registers
                if reg.name != "current_power"
            ),
        )


def test_alarm_codes_and_bits_are_exclusive():
    """One alarm register: bits with names, or numbers with a table."""
    codes = AlarmCodes(p.PARAMS_ALARM_BITS, {7: StoveAlarm.OPEN_PELLET_COMPARTMENT})
    status = PowerState.ALARM
    profile = dataclasses.replace(_MODEL1, alarm_register=codes)
    assert profile.decode_alarms(status, 7) == {StoveAlarm.OPEN_PELLET_COMPARTMENT}
    assert profile.decode_alarms(status, 3) == {StoveAlarm.UNKNOWN}
    assert _MODEL1.decode_alarms(status, 3) == {
        StoveAlarm.SMOKE_PROBE_FAILURE,
        StoveAlarm.SMOKE_OVERTEMPERATURE,
    }
    assert not hasattr(profile, "alarm_bits")
    assert not hasattr(profile, "alarm_codes")
