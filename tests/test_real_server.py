"""Transport tests against a real HTTP server.

These tests use no HTTP mock, so they run with every supported aiohttp
version, including 3.14 which aioresponses does not support yet.
"""

import asyncio
import socket

import aiohttp
import pytest

from aiopelletstove import (
    PelletStove,
    PelletStoveConnectionError,
    PelletStovePowerOutcomeUnknownError,
    PelletStoveRejectedError,
    PelletStoveResponseError,
    PowerResult,
    PowerState,
)
from aiopelletstove import registers as r


async def test_state_over_http(stove_server):
    async with PelletStove(stove_server.host) as stove:
        state = await stove.async_get_state()
    assert state.air_temperature == 21.5
    assert state.power_state == PowerState.RUNNING
    assert state.total_hours == 4660
    assert [req.get("category") for req in stove_server.requests] == ["2", "11", "5"]


async def test_write_returns_readback_over_http(stove_server):
    async with PelletStove(stove_server.host) as stove:
        assert await stove.async_write(r.TARGET_TEMPERATURE, 24) == 24
    # A fresh client first reads category 2 to recognise the dialect.
    assert stove_server.requests[0] == {"key": "020", "category": "2"}
    assert stove_server.requests[1] == {
        "key": "002",
        "memory": "1",
        "regId": "125",
        "value": "24",
    }


@pytest.mark.parametrize(
    "state,on,result",
    [
        (0, True, PowerResult.TOGGLED),
        (4, True, PowerResult.UNCHANGED),
        (8, False, PowerResult.BLOCKED),
    ],
)
async def test_set_power_over_http(stove_server, state, on, result):
    stove_server.power_state = state
    async with PelletStove(stove_server.host) as stove:
        outcome = await stove.async_set_power(on)
    assert outcome.result == result
    toggles = [req for req in stove_server.requests if req["key"] == "022"]
    assert len(toggles) == (result == PowerResult.TOGGLED)


async def test_stray_data_after_toggle_acknowledgement(stove_server):
    stove_server.power_state = 0
    stove_server.toggle_body = '{"result":true}HTTP/1.1 200 OK\r\nServer: x\r\n'
    async with PelletStove(stove_server.host) as stove:
        outcome = await stove.async_set_power(True)
    assert outcome.result == PowerResult.TOGGLED


async def test_rejected_toggle_over_http(stove_server):
    stove_server.power_state = 0
    stove_server.toggle_body = '{"result": false}'
    async with PelletStove(stove_server.host) as stove:
        with pytest.raises(PelletStoveRejectedError):
            await stove.async_set_power(True)


async def test_unreadable_toggle_acknowledgement_over_http(stove_server):
    stove_server.power_state = 0
    stove_server.toggle_body = "not json"
    async with PelletStove(stove_server.host) as stove:
        with pytest.raises(PelletStovePowerOutcomeUnknownError):
            await stove.async_set_power(True)


async def test_http_error_status_over_http(stove_server):
    stove_server.status = 503
    async with PelletStove(stove_server.host) as stove:
        with pytest.raises(PelletStoveResponseError, match="503"):
            await stove.async_read(r.POWER_STATE)


async def test_invalid_json_over_http(stove_server):
    stove_server.body = "broken"
    async with PelletStove(stove_server.host) as stove:
        with pytest.raises(PelletStoveResponseError):
            await stove.async_read(r.POWER_STATE)


async def test_timeout_over_http(stove_server):
    stove_server.delay = 0.5
    async with PelletStove(stove_server.host, timeout=0.1) as stove:
        with pytest.raises(PelletStoveConnectionError):
            await stove.async_read(r.POWER_STATE)


async def test_refused_connection():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    async with PelletStove(f"127.0.0.1:{port}") as stove:
        with pytest.raises(PelletStoveConnectionError):
            await stove.async_read(r.POWER_STATE)


async def test_concurrent_calls_never_overlap_over_http(stove_server):
    stove_server.power_state = 0
    stove_server.delay = 0.01
    async with PelletStove(stove_server.host) as stove, asyncio.timeout(5):
        await asyncio.gather(
            stove.async_get_state(),
            stove.async_set_power(True),
            stove.async_write(r.TARGET_TEMPERATURE, 24),
        )
    assert stove_server.peak == 1


async def test_injected_session_stays_open_over_http(stove_server):
    async with aiohttp.ClientSession() as session:
        async with PelletStove(stove_server.host, session=session) as stove:
            assert await stove.async_read(r.TARGET_TEMPERATURE) == 23
        assert not session.closed
