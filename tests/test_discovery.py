"""UDP discovery against the fake module's responder."""

import asyncio

import pytest

from aiowinet import PelletStoveConnectionError, PelletStoveValueError
from aiowinet.discovery import (
    DiscoveredModule,
    async_discover,
    async_get_module_id,
    parse_discovery_reply,
)


def test_parse_real_answer() -> None:
    # Shape of the answer of a real module, firmware 0.42 (identifier changed).
    answer = b'WiNET 192.0.2.7 "WINET-0a1b2c3d"'
    assert parse_discovery_reply(answer) == "WINET-0A1B2C3D"


@pytest.mark.parametrize(
    "data", [b"###discover", b"", b"WiNET 192.0.2.7", b'HELLO 1.2.3.4 "WINET-1"']
)
def test_parse_other_datagrams(data: bytes) -> None:
    assert parse_discovery_reply(data) is None


async def test_module_id(params_server) -> None:
    params_server.module_id = "WINET-12345678"
    module_id = await async_get_module_id(
        params_server.host, 0.5, port=params_server.discovery_port
    )
    assert module_id == "WINET-12345678"


async def test_module_id_silent(params_server) -> None:
    params_server.discovery_answers = False
    with pytest.raises(PelletStoveConnectionError):
        await async_get_module_id(
            params_server.host, 0.2, port=params_server.discovery_port
        )


async def test_module_id_second_attempt(params_server) -> None:
    """A lost datagram is sent again."""
    params_server.discovery_answers = False

    async def answer_later() -> None:
        await asyncio.sleep(0.3)
        params_server.discovery_answers = True

    task = asyncio.create_task(answer_later())
    module_id = await async_get_module_id(
        params_server.host, 0.4, port=params_server.discovery_port, attempts=3
    )
    await task
    assert module_id == params_server.module_id


async def test_discover(params_server) -> None:
    found = await async_discover(
        0.3, target="127.0.0.1", port=params_server.discovery_port
    )
    assert found == [DiscoveredModule(host="127.0.0.1", module_id="WINET-0000F00D")]


async def test_discover_nothing(params_server) -> None:
    params_server.discovery_answers = False
    assert (
        await async_discover(0.2, target="127.0.0.1", port=params_server.discovery_port)
        == []
    )


@pytest.mark.parametrize("host", ["bad host:99999", "", "stove.example/path"])
async def test_module_id_invalid_host(host: str) -> None:
    """An invalid host is an input error, like for PelletStove: nothing is sent."""
    with pytest.raises(PelletStoveValueError):
        await async_get_module_id(host, 0.1)
