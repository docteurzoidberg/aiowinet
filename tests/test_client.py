"""Client behaviour against a fake RAM/EEPROM module served over real HTTP.

No HTTP mock: the fake module of aiowinet.testing runs the real aiohttp client
stack, HTTP framing included.
"""

import asyncio
import socket

import aiohttp
import pytest
from aiohttp import web

from aiowinet import (
    PelletStove,
    PelletStoveConnectionError,
    PelletStovePowerOutcomeUnknownError,
    PelletStoveRejectedError,
    PelletStoveResponseError,
    PelletStoveValueError,
    PowerResult,
    PowerState,
)
from aiowinet.profiles import micronova as m
from aiowinet.testing import FakeStove


def keys(fake):
    return [(req.get("key"), req.get("category")) for req in fake.requests]


def writes(fake):
    return [req for req in fake.requests if req.get("key") == "002"]


async def test_state_uses_one_request_per_category(ram_eep_server):
    async with PelletStove(ram_eep_server.host) as stove:
        state = await stove.async_get_state()
    assert state.air_temperature == 21.5
    assert state.flue_temperature == 118
    assert state.fan_speed == 860
    assert state.power_state == PowerState.RUNNING
    assert state.total_hours == 4660
    assert state.partial_hours == 266
    assert state.ignition_count == 766
    assert state.fan2_regulation.value == "2"
    assert state.fan3_regulation.value == "auto"
    assert ram_eep_server.requests == [
        {"key": "020", "category": str(cat)} for cat in (2, 11, 5)
    ]


async def test_status_category_is_read_last_on_later_polls(ram_eep_server):
    """The status category comes last, so the status is as fresh as possible."""
    async with PelletStove(ram_eep_server.host, profile="ram_eep_micronova") as stove:
        await stove.async_get_state()
        ram_eep_server.requests.clear()
        await stove.async_get_state()
        await stove.async_get_state(include_diagnostics=False)
    assert keys(ram_eep_server) == [("020", cat) for cat in ("11", "5", "2", "11", "2")]


@pytest.mark.real_pauses
async def test_concurrent_poll_power_and_write_never_overlap(ram_eep_server):
    ram_eep_server.power_state = PowerState.OFF
    ram_eep_server.delay = 0.01
    async with (
        PelletStove(ram_eep_server.host, profile="ram_eep_micronova") as stove,
        asyncio.timeout(5),
    ):
        await asyncio.gather(
            stove.async_get_state(),
            stove.async_set_power(True),
            stove.async_write(m.RAM_EEP_TARGET_TEMPERATURE, 24),
        )
    assert ram_eep_server.peak == 1


@pytest.mark.real_pauses
async def test_requests_observe_minimum_idle_gaps(ram_eep_server):
    ram_eep_server.delay = 0.025
    async with (
        PelletStove(ram_eep_server.host, profile="ram_eep_micronova") as stove,
        asyncio.timeout(5),
    ):
        await stove.async_read(m.RAM_EEP_POWER_STATE)
        await stove.async_write(m.RAM_EEP_TARGET_TEMPERATURE, 24)
        await stove.async_toggle_power()
        await stove.async_read(m.RAM_EEP_POWER_STATE)

    timings = ram_eep_server.timings
    assert [key for key, _, _ in timings] == ["020", "002", "020", "022", "020"]
    for (_, _, end), (_, start, _), gap in zip(
        timings[:-1], timings[1:], (0.1, 0.15, 0.1, 0.15), strict=True
    ):
        assert start - end >= gap - 0.005


@pytest.mark.parametrize(
    "command,args,expected",
    [
        (PelletStove.async_set_power, (True,), [("020", "2"), ("022", None)]),
        (
            PelletStove.async_write,
            (m.RAM_EEP_TARGET_TEMPERATURE, 24),
            [("002", None), ("020", "2")],
        ),
        (
            PelletStove.async_set_fan_regulation,
            ("fan2", "4"),
            [("020", "11"), ("002", None), ("020", "11")],
        ),
    ],
    ids=["power", "write", "fan"],
)
async def test_concurrent_read_cannot_interleave_with_command(
    ram_eep_server, command, args, expected
):
    ram_eep_server.power_state = PowerState.OFF
    command_started = asyncio.Event()
    read_started = asyncio.Event()

    async def respond(request, data):
        if len(ram_eep_server.requests) == 1:
            command_started.set()
            await read_started.wait()
        return None

    async def concurrent_read(stove):
        await command_started.wait()
        read_started.set()
        await stove.async_read(m.RAM_EEP_TOTAL_HOURS)

    ram_eep_server.responder = respond
    # The profile is given so that no detection read precedes the command.
    stove = PelletStove(ram_eep_server.host, profile="ram_eep_micronova")
    async with stove, asyncio.timeout(5):
        await asyncio.gather(command(stove, *args), concurrent_read(stove))
    assert keys(ram_eep_server) == [*expected, ("020", "5")]


async def test_off_state_zeroes_stale_values(ram_eep_server):
    ram_eep_server.power_state = PowerState.OFF
    async with PelletStove(ram_eep_server.host, profile="ram_eep_micronova") as stove:
        state = await stove.async_get_state(include_diagnostics=False)
    assert (state.current_power, state.flue_temperature, state.fan_speed) == (0, 0, 0)
    assert state.air_temperature == 21.5
    assert state.total_hours is None


@pytest.mark.parametrize("state", range(10))
@pytest.mark.parametrize("on", [True, False])
async def test_absolute_power_only_toggles_when_needed(ram_eep_server, state, on):
    ram_eep_server.power_state = state
    blocked = state in {6, 7, 8, 9}
    should_toggle = not blocked and ((state in {1, 2, 3, 4, 5}) != on)
    async with PelletStove(ram_eep_server.host, profile="ram_eep_micronova") as stove:
        outcome = await stove.async_set_power(on)
    assert outcome.state == state
    assert outcome.result == (
        PowerResult.BLOCKED
        if blocked
        else PowerResult.TOGGLED
        if should_toggle
        else PowerResult.UNCHANGED
    )
    assert len(ram_eep_server.requests) == 1 + should_toggle
    if should_toggle:
        assert ram_eep_server.requests[-1] == {"key": "022"}


@pytest.mark.parametrize(
    "which,value,expected", [("fan2", "4", 100), ("fan3", "1", 18)]
)
async def test_fan_write_preserves_other_channel(
    ram_eep_server, which, value, expected
):
    ram_eep_server.set_register(126, 98)
    async with PelletStove(ram_eep_server.host, profile="ram_eep_micronova") as stove:
        await stove.async_set_fan_regulation(which, value)
    assert writes(ram_eep_server) == [
        {"key": "002", "memory": "1", "regId": "126", "value": str(expected)}
    ]


@pytest.mark.real_pauses
async def test_simultaneous_fan_writes_preserve_both_channels(ram_eep_server):
    ram_eep_server.set_register(126, 98)
    async with PelletStove(ram_eep_server.host, profile="ram_eep_micronova") as stove:
        await asyncio.gather(
            stove.async_set_fan_regulation("fan2", "4"),
            stove.async_set_fan_regulation("fan3", "1"),
        )
        assert await stove.async_read(m.RAM_EEP_FAN_REGULATION) == 20


@pytest.mark.parametrize(
    "body",
    [
        "broken",
        "[]",
        '{"result": false}',
        '{"ram": null}',
        '{"ram": [[0]]}',
        '{"ram": [[0, 1, "bad"]]}',
    ],
)
async def test_bad_responses_are_typed_errors(ram_eep_server, body):
    ram_eep_server.body = body
    async with PelletStove(ram_eep_server.host, profile="ram_eep_micronova") as stove:
        with pytest.raises(PelletStoveResponseError):
            await stove.async_read(m.RAM_EEP_AIR_TEMPERATURE)


async def test_transport_errors(ram_eep_server):
    ram_eep_server.delay = 0.5
    async with PelletStove(
        ram_eep_server.host, profile="ram_eep_micronova", timeout=0.1
    ) as stove:
        with pytest.raises(PelletStoveConnectionError):
            await stove.async_read(m.RAM_EEP_AIR_TEMPERATURE)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    async with PelletStove(f"127.0.0.1:{port}") as stove:
        with pytest.raises(PelletStoveConnectionError):
            await stove.async_read(m.RAM_EEP_AIR_TEMPERATURE)


async def test_missing_counter_high_byte_is_rejected(ram_eep_server):
    ram_eep_server.body = '{"eep": [[1, 234, 1]], "ram": []}'
    async with PelletStove(ram_eep_server.host, profile="ram_eep_micronova") as stove:
        with pytest.raises(PelletStoveResponseError):
            await stove.async_read(m.RAM_EEP_TOTAL_HOURS)


@pytest.mark.parametrize("operation", ["write", "toggle"])
async def test_device_rejection(ram_eep_server, operation):
    ram_eep_server.body = '{"result": false}'
    async with PelletStove(
        ram_eep_server.host, profile="ram_eep_micronova", dialect="ram_eep"
    ) as stove:
        with pytest.raises(PelletStoveRejectedError):
            if operation == "write":
                await stove.async_write(m.RAM_EEP_POWER_LEVEL, 3)
            else:
                await stove.async_toggle_power()


async def test_injected_session_remains_open(ram_eep_server):
    async with aiohttp.ClientSession() as session:
        async with PelletStove(
            ram_eep_server.host, profile="ram_eep_micronova", session=session
        ) as stove:
            assert await stove.async_read(m.RAM_EEP_TARGET_TEMPERATURE) == 23
        assert not session.closed


@pytest.mark.parametrize(
    "register,value,raw",
    [(m.RAM_EEP_TARGET_TEMPERATURE, 24, 24), (m.RAM_EEP_STANDBY_MODE, False, 0)],
)
async def test_write_returns_confirmed_readback(ram_eep_server, register, value, raw):
    async with PelletStove(
        ram_eep_server.host, profile="ram_eep_micronova", dialect="ram_eep"
    ) as stove:
        assert await stove.async_write(register, value) == value
    assert writes(ram_eep_server) == [
        {
            "key": "002",
            "memory": "0" if register.memory == "ram" else "1",
            "regId": str(register.reg_id),
            "value": str(raw),
        }
    ]


@pytest.mark.real_pauses
async def test_concurrent_power_commands_serialise_when_readback_is_immediate(
    ram_eep_server,
):
    # The real stove keeps the old state for a minute or more after a toggle;
    # here the state changes at once, and a single toggle must still be sent.
    ram_eep_server.power_state = PowerState.OFF

    async def respond(request, data):
        if data.get("key") == "022":
            ram_eep_server.power_state = PowerState.LIGHTING
        return None

    ram_eep_server.responder = respond
    async with PelletStove(ram_eep_server.host, profile="ram_eep_micronova") as stove:
        await asyncio.gather(stove.async_set_power(True), stove.async_set_power(True))
    assert sum(req.get("key") == "022" for req in ram_eep_server.requests) == 1


@pytest.mark.parametrize("status", [404, 500, 503])
async def test_http_status_failure_is_a_response_error(ram_eep_server, status):
    ram_eep_server.status = status
    async with PelletStove(ram_eep_server.host, profile="ram_eep_micronova") as stove:
        with pytest.raises(PelletStoveResponseError, match=str(status)) as err:
            await stove.async_read(m.RAM_EEP_POWER_STATE)
    assert not isinstance(err.value, PelletStoveConnectionError)


@pytest.mark.parametrize("raw", [-1, 10, 42])
@pytest.mark.parametrize("on", [False, True])
async def test_unknown_power_state_never_auto_toggles(ram_eep_server, raw, on):
    ram_eep_server.power_state = raw
    async with PelletStove(ram_eep_server.host, profile="ram_eep_micronova") as stove:
        outcome = await stove.async_set_power(on)
    assert outcome.result == PowerResult.BLOCKED
    assert len(ram_eep_server.requests) == 1


@pytest.mark.parametrize(
    "host", ["http://stove.example", "stove.example/path", "", "stove.example:invalid"]
)
def test_invalid_host_is_rejected(host):
    with pytest.raises(PelletStoveValueError):
        PelletStove(host)


async def test_unknown_power_state_preserves_poll(ram_eep_server):
    ram_eep_server.power_state = 42
    async with PelletStove(ram_eep_server.host, profile="ram_eep_micronova") as stove:
        state = await stove.async_get_state(include_diagnostics=False)
    assert state.power_state.label == "unknown_42"
    assert not state.power_state.is_on
    assert (state.current_power, state.flue_temperature, state.fan_speed) == (0, 0, 0)
    assert state.air_temperature == 21.5


@pytest.mark.parametrize(
    "raw,fan2,fan3", [(103, None, "auto"), (114, "2", None), (119, None, None)]
)
async def test_unknown_fan_channels_preserve_poll(ram_eep_server, raw, fan2, fan3):
    ram_eep_server.set_register(126, raw)
    async with PelletStove(ram_eep_server.host, profile="ram_eep_micronova") as stove:
        state = await stove.async_get_state(include_diagnostics=False)
    assert state.fan2_regulation == fan2
    assert state.fan3_regulation == fan3
    assert state.power_state == PowerState.RUNNING
    assert state.air_temperature == 21.5


async def test_nonzero_boolean_preserves_poll(ram_eep_server):
    ram_eep_server.set_register(78, 2)
    async with PelletStove(ram_eep_server.host, profile="ram_eep_micronova") as stove:
        state = await stove.async_get_state(include_diagnostics=False)
    assert state.buzzer is True
    assert state.air_temperature == 21.5


@pytest.mark.parametrize("which,raw", [("fan2", 114), ("fan3", 103)])
async def test_fan_write_rejects_unknown_other_channel(ram_eep_server, which, raw):
    ram_eep_server.set_register(126, raw)
    async with PelletStove(ram_eep_server.host, profile="ram_eep_micronova") as stove:
        with pytest.raises(PelletStoveValueError):
            await stove.async_set_fan_regulation(which, "4")
    assert writes(ram_eep_server) == []


def _toggle_reply(kind):
    async def respond(request, data):
        if data.get("key") != "022":
            return None
        if kind == "drop":
            return FakeStove.drop(request)
        if kind == "status":
            return web.Response(status=503)
        return web.Response(text=kind, content_type="application/json")

    return respond


@pytest.mark.parametrize("kind", ["drop", "not json", '{"ok": 1}', "status"])
async def test_lost_toggle_acknowledgement_is_unknown_outcome(ram_eep_server, kind):
    ram_eep_server.power_state = PowerState.OFF
    ram_eep_server.responder = _toggle_reply(kind)
    async with PelletStove(ram_eep_server.host, profile="ram_eep_micronova") as stove:
        with pytest.raises(PelletStovePowerOutcomeUnknownError):
            await stove.async_set_power(True)


async def test_failed_power_read_sends_no_toggle(ram_eep_server):
    async def respond(request, data):
        return ram_eep_server.drop(request)

    ram_eep_server.responder = respond
    async with PelletStove(ram_eep_server.host, profile="ram_eep_micronova") as stove:
        with pytest.raises(PelletStoveConnectionError):
            await stove.async_set_power(True)
    assert len(ram_eep_server.requests) == 1


@pytest.mark.parametrize(
    "trailing",
    [
        "HTTP/1.1 200 OK\r\nServer: NetSoftware-httpd/0.3\r\n\r\n",
        "\r\n\r\n",
        '{"ram": []}',
    ],
    ids=["stray-http-response", "whitespace", "second-document"],
)
async def test_trailing_data_after_json_is_ignored(ram_eep_server, trailing):
    ram_eep_server.trailing_data = trailing
    async with PelletStove(ram_eep_server.host, profile="ram_eep_micronova") as stove:
        assert await stove.async_read(m.RAM_EEP_TARGET_TEMPERATURE) == 23


async def test_trailing_data_after_toggle_acknowledgement_is_ignored(ram_eep_server):
    ram_eep_server.power_state = PowerState.OFF
    ram_eep_server.toggle_body = '{"result":true}HTTP/1.1 200 OK\r\n'
    async with PelletStove(ram_eep_server.host, profile="ram_eep_micronova") as stove:
        outcome = await stove.async_set_power(True)
    assert outcome.result == PowerResult.TOGGLED


@pytest.mark.parametrize("answer", ["{}", '{"result": null}', '{"result": 1}'])
async def test_a_write_needs_an_explicit_acknowledgement(params_server, answer):
    async with PelletStove(params_server.host) as stove:
        await stove.async_get_state()

        async def responder(request, data):
            if data.get("key") == "002":
                return web.Response(text=answer, content_type="application/json")
            return None

        params_server.responder = responder
        with pytest.raises(PelletStoveResponseError, match="not acknowledged"):
            await stove.async_set_power_level(3)


@pytest.mark.parametrize("timeout", [0, -1, float("nan")])
def test_a_timeout_that_never_ends_is_refused(timeout):
    with pytest.raises(PelletStoveValueError, match="timeout"):
        PelletStove("192.0.2.1", timeout=timeout)


async def test_a_closed_session_is_a_connection_error(params_server):
    session = aiohttp.ClientSession()
    stove = PelletStove(params_server.host, session=session)
    params_server.power_state = PowerState.OFF
    await stove.async_get_state()
    await session.close()
    for call in (stove.async_get_state(), stove.async_set_power(True)):
        with pytest.raises(PelletStoveConnectionError, match="session is closed"):
            await call
    assert stove.pending_power is None


@pytest.mark.real_pauses
async def test_a_session_closed_just_before_a_command_leaves_no_guard(params_server):
    params_server.power_state = PowerState.OFF
    session = aiohttp.ClientSession()
    stove = PelletStove(params_server.host, session=session)
    task = asyncio.create_task(stove.async_set_power(True))
    while not params_server.timings:  # noqa: ASYNC110
        await asyncio.sleep(0.005)
    await asyncio.sleep(0.03)
    await session.close()
    with pytest.raises(PelletStoveConnectionError):
        await task
    assert stove.pending_power is None
