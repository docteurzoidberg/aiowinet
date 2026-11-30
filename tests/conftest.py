import json
from pathlib import Path

import pytest

from aiopelletstove.testing import FakeParamsStove, FakeRamEepStove


def pytest_collection_modifyitems(items):
    """Mark the tests that mock HTTP with aioresponses (see the `http` fixture)."""
    for item in items:
        if "http" in getattr(item, "fixturenames", ()):
            item.add_marker(pytest.mark.aioresponses)


@pytest.fixture
def frames():
    return {
        category: json.loads(
            (Path(__file__).parent / f"fixtures/category_{category}.json").read_text()
        )
        for category in (2, 5, 11)
    }


@pytest.fixture
def http():
    # Imported here: aioresponses does not support aiohttp 3.14 yet
    # (pnuckowski/aioresponses#289), and the real-server tests must run without it.
    from aioresponses import aioresponses

    with aioresponses() as mocked:
        yield mocked


@pytest.fixture
async def stove_server(frames):
    async with FakeRamEepStove(frames) as fake:
        yield fake


@pytest.fixture
async def params_server():
    async with FakeParamsStove() as fake:
        yield fake
