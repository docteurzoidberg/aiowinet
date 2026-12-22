"""Ravelli boards with firmware 0.51, from answers published by
Greite/ha-ravelli-smart-wifi and its users (see aiowinet.testing)."""

import pytest

from aiowinet import (
    Activity,
    PelletStove,
    PelletStoveReadOnlyError,
    PelletStoveResponseError,
    PelletStoveUnsupportedError,
    PelletStoveValueError,
    PowerResult,
    StoveAlarm,
)
from aiowinet.profiles.micronova import PARAMS_STANDBY_MODE
from aiowinet.profiles.ravelli import (
    RavelliKtrAirStatus,
    RavelliKtrBldcStatus,
    RavelliKtrHydroStatus,
    RavelliRdsStatus,
)
from aiowinet.testing import FakeRavelliStove
from aiowinet.testing.captures import RAVELLI_KTR_AIR_BLDC_RUNNING


@pytest.mark.parametrize(
    "board,profile,room,target,power",
    [
        ("air_rds", "params_ravelli_air_rds", 22.0, 22.0, 1),
        ("ktr_air", "params_ravelli_ktr_air", 15.0, 22.0, 2),
        ("ktr_air_bldc", "params_ravelli_ktr_air_bldc", 0.0, 19.0, 4),
        ("ktr_hydro", "params_ravelli_ktr_hydro", 19.0, 21.0, 1),
    ],
)
async def test_boards_are_recognised(board, profile, room, target, power):
    async with FakeRavelliStove(board) as fake, PelletStove(fake.host) as stove:
        state = await stove.async_get_state()
        assert stove.profile is not None
        assert stove.profile.name == profile
        assert stove.profile.writable
        assert stove.profile.experimental
    assert state.air_temperature == room
    assert state.target_temperature == target
    assert state.power_level == power
    assert state.power_state.activity == Activity.OFF
    assert state.standby_mode is None
    assert {req["category"] for req in fake.requests} == {"2"}


async def test_air_rds_extractor_speed():
    async with FakeRavelliStove("air_rds") as fake, PelletStove(fake.host) as stove:
        assert (await stove.async_get_state()).fan_speed == 0
        fake.power_state = RavelliRdsStatus.WORKING
        fake.set_register(5, 253)
        state = await stove.async_get_state()
        # Stopped while lighting: not the 250 rpm of the offset.
        fake.power_state = RavelliRdsStatus.IGNITION
        fake.set_register(5, 0)
        assert (await stove.async_get_state()).fan_speed == 0
    assert state.fan_speed == 2780  # as on the display of the stove
    assert state.power_state.label == "working"


async def test_ktr_air_bldc_with_flame():
    async with FakeRavelliStove("ktr_air_bldc") as fake:
        fake.frames[2] = [list(row) for row in RAVELLI_KTR_AIR_BLDC_RUNNING]
        async with PelletStove(fake.host) as stove:
            state = await stove.async_get_state()
    assert state.power_state == RavelliKtrBldcStatus.FLAME_PRESENT
    assert state.power_state.activity == Activity.STARTING
    assert state.air_temperature == 17.0
    assert state.alarms is None


async def test_alarm_numbers():
    async with FakeRavelliStove("ktr_air") as fake, PelletStove(fake.host) as stove:
        fake.power_state = RavelliKtrAirStatus.ALARM
        fake.set_register(3, 7)
        assert (await stove.async_get_state()).alarms == {
            StoveAlarm.OPEN_PELLET_COMPARTMENT
        }
    async with FakeRavelliStove("air_rds") as fake, PelletStove(fake.host) as stove:
        fake.power_state = RavelliRdsStatus.ALARM
        fake.set_register(3, 255)  # "01-Black-out" on the display
        assert (await stove.async_get_state()).alarms == {StoveAlarm.UNKNOWN}


async def test_on_and_off_are_absolute():
    async with FakeRavelliStove("ktr_air") as fake, PelletStove(fake.host) as stove:
        assert (await stove.async_set_power(True)).result == PowerResult.TOGGLED
        # Absolute: a second command replaces the first instead of waiting.
        fake.power_state = RavelliKtrAirStatus.WORKING
        assert (await stove.async_set_power(False)).result == PowerResult.TOGGLED
        with pytest.raises(PelletStoveUnsupportedError, match="no power toggle"):
            await stove.async_toggle_power()
    commands = [req for req in fake.requests if req["key"] == "022"]
    assert commands == [
        {"key": "022", "status": "1"},
        {"key": "022", "status": "0"},
    ]


@pytest.mark.parametrize(
    "status",
    [
        RavelliKtrAirStatus.ECO_STOP,
        RavelliKtrAirStatus.FINAL_CLEANING,
        RavelliKtrAirStatus.ALARM,
        RavelliKtrAirStatus(3),
    ],
)
async def test_lit_from_off_only(status):
    async with FakeRavelliStove("ktr_air") as fake, PelletStove(fake.host) as stove:
        fake.power_state = status
        assert (await stove.async_set_power(True)).result == PowerResult.BLOCKED
    assert all(req["key"] == "020" for req in fake.requests)


async def test_off_from_eco_stop():
    async with FakeRavelliStove("ktr_air") as fake, PelletStove(fake.host) as stove:
        fake.power_state = RavelliKtrAirStatus.ECO_STOP
        assert (await stove.async_set_power(False)).result == PowerResult.TOGGLED
    assert {"key": "022", "status": "0"} in fake.requests


async def test_set_point_in_whole_degrees():
    async with FakeRavelliStove("air_rds") as fake, PelletStove(fake.host) as stove:
        assert await stove.async_set_target_temperature(21) == 21.0
        with pytest.raises(PelletStoveValueError):
            await stove.async_set_target_temperature(21.5)
        # 41 is "MAN" (manual mode) on the display: read, never written.
        with pytest.raises(PelletStoveValueError, match="maximum is 40"):
            await stove.async_set_target_temperature(41)
        fake.set_register(50, 41)
        assert (await stove.async_get_state()).target_temperature == 41.0
    assert {"key": "002", "memory": "1", "regId": "50", "value": "21"} in (
        fake.requests
    )


async def test_other_register_list_is_not_recognised(caplog):
    # An Invicta Lodi 8 module answers the same fields as a Ravelli one.
    async with FakeRavelliStove("air_rds") as fake:
        fake.frames[2].append([1, 40])
        async with PelletStove(fake.host) as stove:
            await stove.async_get_state()
            assert stove.profile is not None
            assert stove.profile.name == "params_generic"
    assert "not recognised (module model 7" in caplog.text


async def test_air_touch_is_not_recognised():
    # Model 1 on Ravelli 0.51 is the AIR-TOUCH board: no published answer yet.
    async with FakeRavelliStove("air_rds") as fake:
        fake.model = 1
        async with PelletStove(fake.host) as stove:
            await stove.async_get_state()
            assert stove.profile is not None
            assert stove.profile.name == "params_generic"


async def test_profile_is_chosen_from_category_2():
    async with FakeRavelliStove("ktr_air") as fake, PelletStove(fake.host) as stove:
        # A first read of another category leaves the choice open.
        with pytest.raises(PelletStoveResponseError, match="standby_mode"):
            await stove.async_read(PARAMS_STANDBY_MODE)
        assert stove.profile is None
        await stove.async_get_state()
        assert stove.profile is not None
        assert stove.profile.name == "params_ravelli_ktr_air"


async def test_ktr_hydro_reads_the_water():
    async with FakeRavelliStove("ktr_hydro") as fake, PelletStove(fake.host) as stove:
        state = await stove.async_get_state()
    # Register 1 in half degrees, register 49 in whole degrees.
    assert state.water_temperature == 20.0
    assert state.water_target_temperature == 70.0
    assert state.power_state is RavelliKtrHydroStatus.OFF
    assert state.alarms == frozenset()


async def test_water_is_none_on_boards_without_water():
    async with FakeRavelliStove("ktr_air") as fake, PelletStove(fake.host) as stove:
        state = await stove.async_get_state()
        with pytest.raises(PelletStoveUnsupportedError, match="Water set point"):
            await stove.async_set_water_target_temperature(60)
    assert (state.water_temperature, state.water_target_temperature) == (None, None)


async def test_ktr_hydro_water_set_point():
    async with FakeRavelliStove("ktr_hydro") as fake, PelletStove(fake.host) as stove:
        assert await stove.async_set_water_target_temperature(65) == 65.0
        # 81 is "MAN" on the remote: read, never written.
        with pytest.raises(PelletStoveValueError, match="maximum is 80"):
            await stove.async_set_water_target_temperature(81)
        with pytest.raises(PelletStoveValueError, match="minimum is 30"):
            await stove.async_set_water_target_temperature(25)
    assert {"key": "002", "memory": "1", "regId": "49", "value": "65"} in (
        fake.requests
    )


async def test_ktr_hydro_min_max_is_never_written():
    async with FakeRavelliStove("ktr_hydro") as fake, PelletStove(fake.host) as stove:
        with pytest.raises(PelletStoveReadOnlyError):
            await stove.async_set_power_level(0)
    assert all(req["key"] == "020" for req in fake.requests)


@pytest.mark.parametrize(
    "status,activity",
    [
        (RavelliKtrHydroStatus.WAITING_START, Activity.STARTING),
        (RavelliKtrHydroStatus.IGNITION, Activity.STARTING),
        (RavelliKtrHydroStatus.WORKING, Activity.ON),
        (RavelliKtrHydroStatus.FINAL_CLEANING, Activity.SHUTTING_DOWN),
        (RavelliKtrHydroStatus.ECO_STOP, Activity.STANDBY),
        # Never seen on this board: unknown.
        (4, Activity.UNKNOWN),
    ],
)
async def test_ktr_hydro_statuses(status, activity):
    async with FakeRavelliStove("ktr_hydro") as fake:
        fake.power_state = status
        async with PelletStove(fake.host) as stove:
            state = await stove.async_get_state()
    assert state.power_state.activity == activity


async def test_ktr_hydro_on_and_off_are_absolute():
    async with FakeRavelliStove("ktr_hydro") as fake, PelletStove(fake.host) as stove:
        assert (await stove.async_set_power(True)).result == PowerResult.TOGGLED
        fake.power_state = RavelliKtrHydroStatus.WORKING
        assert (await stove.async_set_power(False)).result == PowerResult.TOGGLED
    commands = [req for req in fake.requests if req["key"] == "022"]
    assert commands == [
        {"key": "022", "status": "1"},
        {"key": "022", "status": "0"},
    ]
