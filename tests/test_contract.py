"""The contract every profile keeps, checked against the fake module of each.

For every profile of ``PROFILES``: the board is recognised and its state is
read; a read-only profile sends nothing but reads; a write only touches the
register the profile declares for it, and a power command is one the profile
declares; every error is a ``PelletStoveError``; the module report names the
profile. The read-only fallback of each dialect has no fake module of its own: a
module no profile recognises stands for it. ``ram_eep_micronova`` is chosen by
name only.
"""

from collections.abc import Awaitable, Callable
from typing import Any

import pytest

from aiowinet import (
    CLEAR_BY_POWER_OFF,
    PROFILES,
    Activity,
    PelletStove,
    PelletStoveError,
    PelletStoveUnsupportedError,
    PowerRequests,
    PowerResult,
    PowerSwitch,
    PowerToggle,
    Profile,
    StoveState,
)
from aiowinet._register import Register
from aiowinet.const import (
    API_KEY_GET_REGISTERS,
    API_KEY_GET_SETTINGS,
    API_KEY_SET_REGISTER,
    PATH_GET_REGISTERS,
    PATH_SET_REGISTER,
)
from aiowinet.dialects import DIALECTS
from aiowinet.report import async_report
from aiowinet.testing import (
    FAKE_MODULES,
    FakeParamsStove,
    FakeRamEepStove,
    FakeRegistersStove,
    FakeStove,
)
from aiowinet.testing.synthetic import REGISTERS_FRAMES


def _unknown_registers_board() -> FakeStove:
    return FakeRegistersStove({1: [*REGISTERS_FRAMES[1], [112, 70]]})


# A module each fallback reads.
_FALLBACKS: dict[str, Callable[[], FakeStove]] = {
    "params_generic": lambda: FakeParamsStove(model=42),
    "ram_eep_generic": FakeRamEepStove,
    "registers_generic": _unknown_registers_board,
}
_BY_NAME = {"ram_eep_micronova"}


def _fake(name: str) -> FakeStove:
    if name in _FALLBACKS:
        return _FALLBACKS[name]()
    return FAKE_MODULES[name].build()


def _stove(name: str, fake: FakeStove) -> PelletStove:
    return PelletStove(fake.host, profile=name if name in _BY_NAME else None)


def _code(profile: Profile, activity: Activity) -> int | None:
    """The first status code of the profile's table with this activity."""
    return next((c for c in range(256) if profile.status(c).activity == activity), None)


def _set_status(fake: FakeStove, profile: Profile, activity: Activity) -> bool:
    """Put the fake in a status of this activity; False if the table has none."""
    code = _code(profile, activity)
    if code is not None:
        fake.power_state = code
    return code is not None


def _commands(fake: FakeStove) -> list[dict[str, str]]:
    """Every request that is not a register read."""
    return [
        req
        for req in fake.requests
        if not (req.get("key") == API_KEY_GET_REGISTERS and "category" in req)
    ]


def _writes(fake: FakeStove) -> list[dict[str, str]]:
    return [req for req in fake.requests if req.get("key") == API_KEY_SET_REGISTER]


# Setters, the profile field each writes and a value to write: the register's
# minimum, else the value given here.
Setter = Callable[[PelletStove, Any], Awaitable[Any]]
SETTERS: list[tuple[str, Setter, str, Any]] = [
    (
        "target_temperature",
        PelletStove.async_set_target_temperature,
        "target_temperature",
        20,
    ),
    ("power_level", PelletStove.async_set_power_level, "power_level", 2),
    ("room_fan", PelletStove.async_set_room_fan, "room_fan", 50),
    (
        "water_target_temperature",
        PelletStove.async_set_water_target_temperature,
        "water_target_temperature",
        40,
    ),
    ("standby_mode", PelletStove.async_set_standby_mode, "standby_mode", True),
    ("fan_level", PelletStove.async_set_fan_level, "fan_level", 1),
]

ALL_PROFILES = sorted(PROFILES)
WRITABLE = [name for name in ALL_PROFILES if PROFILES[name].writable]
READ_ONLY = [name for name in ALL_PROFILES if not PROFILES[name].writable]


def test_every_profile_has_a_fake_module() -> None:
    assert set(FAKE_MODULES) == set(PROFILES) - set(_FALLBACKS)
    assert not any(PROFILES[name].writable for name in _FALLBACKS)


@pytest.mark.parametrize("name", ALL_PROFILES)
@pytest.mark.parametrize("diagnostics", [True, False])
async def test_state_is_read(name: str, diagnostics: bool) -> None:
    async with _fake(name) as fake, _stove(name, fake) as stove:
        state = await stove.async_get_state(include_diagnostics=diagnostics)
        assert stove.profile is not None and stove.profile.name == name
    assert isinstance(state, StoveState)
    assert isinstance(state.power_state, PROFILES[name].status)
    assert _commands(fake) == []


@pytest.mark.parametrize("name", READ_ONLY)
async def test_read_only_profile_sends_nothing(name: str) -> None:
    calls: list[Callable[[PelletStove], Awaitable[Any]]] = [
        *(
            (lambda stove, setter=setter, value=value: setter(stove, value))
            for _, setter, _, value in SETTERS
        ),
        lambda stove: stove.async_set_power(True),
        lambda stove: stove.async_set_power(False),
        lambda stove: stove.async_clear_alarm(),
        lambda stove: stove.async_toggle_power(),
        lambda stove: stove.async_write(PROFILES[name].power_level, 2),
        lambda stove: stove.async_set_fan_regulation("fan2", "1"),
    ]
    for call in calls:
        async with _fake(name) as fake, _stove(name, fake) as stove:
            assert _set_status(fake, PROFILES[name], Activity.OFF)
            with pytest.raises(PelletStoveError):
                await call(stove)
        assert _commands(fake) == []


@pytest.mark.parametrize("name", WRITABLE)
@pytest.mark.parametrize(("field", "setter", "attr", "value"), SETTERS)
async def test_write_touches_only_its_register(
    name: str, field: str, setter: Setter, attr: str, value: Any
) -> None:
    reg: Register | None = getattr(PROFILES[name], attr)
    async with _fake(name) as fake, _stove(name, fake) as stove:
        if reg is None:
            with pytest.raises(PelletStoveUnsupportedError):
                await setter(stove, value)
        elif reg.read_only:
            with pytest.raises(PelletStoveError):
                await setter(stove, value)
        else:
            await setter(stove, reg.minimum if reg.minimum is not None else value)
    expected = [] if reg is None or reg.read_only else [str(reg.reg_id)]
    assert [req["regId"] for req in _writes(fake)] == expected
    assert _commands(fake) == _writes(fake)


@pytest.mark.parametrize("name", WRITABLE)
async def test_fan_regulation_touches_only_its_register(name: str) -> None:
    reg = PROFILES[name].fan_regulation
    async with _fake(name) as fake, _stove(name, fake) as stove:
        if reg is None:
            with pytest.raises(PelletStoveUnsupportedError):
                await stove.async_set_fan_regulation("fan2", "1")
        else:
            await stove.async_set_fan_regulation("fan2", "1")
    expected = [] if reg is None else [str(reg.reg_id)]
    assert [req["regId"] for req in _writes(fake)] == expected
    assert _commands(fake) == _writes(fake)


@pytest.mark.parametrize("name", WRITABLE)
@pytest.mark.parametrize("on", [True, False])
async def test_power_command_is_declared(name: str, on: bool) -> None:
    profile = PROFILES[name]
    async with _fake(name) as fake, _stove(name, fake) as stove:
        assert _set_status(fake, profile, Activity.OFF if on else Activity.ON)
        outcome = await stove.async_set_power(on)
    assert outcome.result == PowerResult.TOGGLED
    sent = _commands(fake)
    assert len(sent) == 1
    assert sent == [_declared_power_request(profile, on)]
    switch = isinstance(profile.power, PowerSwitch)
    path = PATH_SET_REGISTER if switch else PATH_GET_REGISTERS
    assert fake.paths[-1] == ("POST", path)


def _declared_power_request(profile: Profile, on: bool) -> dict[str, str]:
    """The on or off request the profile declares."""
    power = profile.power
    if isinstance(power, PowerSwitch):
        dialect = DIALECTS[profile.dialect]
        return dialect.write_request(power.register, power.on if on else power.off)
    if isinstance(power, PowerRequests):
        return dict(power.on if on else power.off)
    assert isinstance(power, PowerToggle)
    return dict(power.request)


@pytest.mark.parametrize("name", WRITABLE)
async def test_alarm_clearing_is_declared(name: str) -> None:
    profile = PROFILES[name]
    async with _fake(name) as fake, _stove(name, fake) as stove:
        # A board whose table has no alarm status is left off: nothing to clear.
        in_alarm = _set_status(fake, profile, Activity.ALARM)
        clear = profile.alarm_clear
        if clear == CLEAR_BY_POWER_OFF:
            expected = _declared_power_request(profile, False)
        elif clear is not None and not isinstance(clear, str):
            expected = dict(clear)
        else:
            with pytest.raises(PelletStoveUnsupportedError):
                await stove.async_clear_alarm()
            assert _commands(fake) == []
            return
        outcome = await stove.async_clear_alarm()
    if not in_alarm:
        assert outcome.result == PowerResult.BLOCKED
        assert _commands(fake) == []
        return
    assert outcome.result == PowerResult.TOGGLED
    assert _commands(fake) == [expected]


# Answers a module may send after the board was recognised.
BAD_ANSWERS = [
    "broken",
    "[]",
    "null",
    '{"result": false}',
    "{}",
    '{"params": null, "ram": null, "registers": null}',
    '{"params": [[0]], "ram": [[0]], "registers": [[0]]}',
    '{"params": [["a", "b"]], "ram": [[0, "a", "b"]], "registers": [["a", 1]]}',
]


@pytest.mark.parametrize("name", ALL_PROFILES)
@pytest.mark.parametrize("body", BAD_ANSWERS)
async def test_every_error_is_a_stove_error(name: str, body: str) -> None:
    async with _fake(name) as fake, _stove(name, fake) as stove:
        await stove.async_get_state(include_diagnostics=False)
        fake.body = body
        with pytest.raises(PelletStoveError):
            await stove.async_get_state()
    assert _writes(fake) == []


@pytest.mark.parametrize("name", ALL_PROFILES)
@pytest.mark.parametrize("status", [404, 500])
async def test_http_errors_are_stove_errors(name: str, status: int) -> None:
    async with _fake(name) as fake, _stove(name, fake) as stove:
        fake.status = status
        with pytest.raises(PelletStoveError):
            await stove.async_get_state()


@pytest.mark.parametrize("name", ALL_PROFILES)
async def test_report_names_the_profile(name: str) -> None:
    # A report cannot tell a board that is chosen by name.
    profile = PROFILES["ram_eep_generic" if name in _BY_NAME else name]
    async with _fake(name) as fake:
        report = await async_report(fake.host, gap=0)
    summary = report["summary"]
    assert summary["dialect"] == profile.dialect
    assert summary["profile"] == profile.name
    assert summary["profile_writable"] is profile.writable
    assert summary["candidates"] == list(profile.stoves)
    # Reads only: register categories, settings, status and REST GETs.
    assert {req.get("key") for req in fake.requests} <= {
        API_KEY_GET_REGISTERS,
        API_KEY_GET_SETTINGS,
        None,
    }
