"""The fake modules shipped in aiopelletstove.testing."""

import asyncio

import pytest

from aiopelletstove import (
    PelletStove,
    PelletStoveRejectedError,
    PelletStoveResponseError,
    PowerState,
)
from aiopelletstove.testing import FakeParamsStove, FakeRamEepStove


@pytest.mark.parametrize(
    "fake_class,dialect", [(FakeRamEepStove, "ram_eep"), (FakeParamsStove, "params")]
)
async def test_default_fakes_serve_a_complete_state(fake_class, dialect):
    async with fake_class() as fake, PelletStove(fake.host) as stove:
        await stove.async_get_state()
        info = await stove.async_get_module_info()
        assert stove.dialect == dialect
    assert info.firmware_version == "0.42"


@pytest.mark.parametrize("fake_class", [FakeRamEepStove, FakeParamsStove])
async def test_stray_data_after_every_answer(fake_class):
    async with fake_class() as fake, PelletStove(fake.host) as stove:
        fake.trailing_data = "HTTP/1.1 200 OK\r\nServer: NetSoftware-httpd/0.3\r\n\r\n"
        await stove.async_get_state()
        await stove.async_get_module_info()


async def test_answer_for_another_category():
    async with FakeParamsStove() as fake, PelletStove(fake.host) as stove:
        fake.wrong_category = True
        with pytest.raises(PelletStoveResponseError, match="answered 11"):
            await stove.async_get_state()


@pytest.mark.parametrize("fake_class", [FakeRamEepStove, FakeParamsStove])
async def test_frozen_values(fake_class):
    async with fake_class() as fake, PelletStove(fake.host) as stove:
        fake.power_state = PowerState.OFF
        fake.freeze()
        fake.power_state = PowerState.LIGHTING
        assert (await stove.async_get_state()).power_state == PowerState.OFF
        fake.unfreeze()
        assert (await stove.async_get_state()).power_state == PowerState.LIGHTING


@pytest.mark.parametrize("fake_class", [FakeRamEepStove, FakeParamsStove])
async def test_writes_change_the_fake(fake_class):
    async with fake_class() as fake, PelletStove(fake.host) as stove:
        assert await stove.async_set_power_level(4) == 4
        assert (await stove.async_get_state()).power_level == 4


async def test_unknown_request_is_rejected():
    async with FakeParamsStove() as fake, PelletStove(fake.host) as stove:
        stove_post = stove._post_unlocked
        with pytest.raises(PelletStoveRejectedError):
            await stove_post("/ajax/get-registers", {"key": "999"})


async def test_concurrency_is_measured():
    async with FakeParamsStove() as fake, PelletStove(fake.host) as stove:
        fake.delay = 0.01
        await asyncio.gather(*(stove.async_get_state() for _ in range(3)))
    assert fake.peak == 1
    assert fake.in_flight == 0
