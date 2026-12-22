import socket

import aiohttp
import pytest

from aiowinet.testing import (
    FakeParamsStove,
    FakeRamEepStove,
    FakeRegistersStove,
)


@pytest.fixture(autouse=True)
def pauses(request, monkeypatch):
    """No pause between two requests, except in the tests marked ``real_pauses``.

    The pauses are what a real module needs: more than half of the time of the
    suite. The tests that measure or use them keep them.
    """
    if request.node.get_closest_marker("real_pauses") is None:
        monkeypatch.setattr("aiowinet.client._READ_GAP", 0.0)
        monkeypatch.setattr("aiowinet.client._WRITE_GAP", 0.0)
        monkeypatch.setattr("aiowinet.report.DEFAULT_GAP", 0.0)


@pytest.fixture
def closed_port():
    """An address of this computer where nothing listens."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        # Bound and not listening: refused, and nobody else can take the port.
        yield f"127.0.0.1:{sock.getsockname()[1]}"


@pytest.fixture
async def ram_eep_server():
    async with FakeRamEepStove() as fake:
        yield fake


@pytest.fixture
async def params_server():
    async with FakeParamsStove() as fake:
        yield fake


@pytest.fixture
async def registers_server():
    async with FakeRegistersStove() as fake:
        yield fake


@pytest.fixture
def no_dns(monkeypatch):
    """Host names do not resolve, without asking the network."""

    async def resolve(self, host, port=0, family=socket.AF_INET):
        raise OSError(None, "no name resolution in tests")

    monkeypatch.setattr(aiohttp.ThreadedResolver, "resolve", resolve)
    monkeypatch.setattr(aiohttp.AsyncResolver, "resolve", resolve)
