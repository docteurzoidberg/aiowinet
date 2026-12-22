"""Fake WiNET stove modules served over real HTTP, for tests.

Unlike HTTP mocks, a fake module runs the real aiohttp client stack, so tests
also cover HTTP framing, connection handling and concurrency, with any aiohttp
version. It reproduces quirks seen on real modules: stray data after the JSON
body, an answer for another category than the one asked for, stale values,
slow answers, HTTP errors and rejected requests.

Usage::

    async with FakeParamsStove() as fake:
        async with PelletStove(fake.host) as stove:
            fake.power_state = 4
            state = await stove.async_get_state()
        assert fake.peak == 1  # never two requests at a time

Commands change registers only through ``set-register``; the power toggle is
acknowledged but changes nothing by itself, as on a real module where the new
status appears a minute or more later: tests set ``power_state`` themselves.

- ``captures``: register answers of real modules, each with its source;
- ``synthetic``: answers written by hand, for boards without a published one;
- ``FAKE_MODULES``: the fake module of each profile, and which of the two it
  serves.
"""

from ._modules import (
    FAKE_MODULES,
    FakeBestoveStove,
    FakeModule,
    FakeParams017Stove,
    FakeParams079Stove,
    FakeParamsStove,
    FakeRamEepStove,
    FakeRavelliStove,
    FakeRegistersStove,
)
from ._server import FakeStove

__all__ = [
    "FAKE_MODULES",
    "FakeBestoveStove",
    "FakeModule",
    "FakeParams017Stove",
    "FakeParams079Stove",
    "FakeParamsStove",
    "FakeRamEepStove",
    "FakeRavelliStove",
    "FakeRegistersStove",
    "FakeStove",
]
