import pytest

from aiopelletstove.testing import FakeParamsStove, FakeRamEepStove


@pytest.fixture
async def stove_server():
    async with FakeRamEepStove() as fake:
        yield fake


@pytest.fixture
async def params_server():
    async with FakeParamsStove() as fake:
        yield fake
