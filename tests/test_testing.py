"""The fake modules shipped in aiowinet.testing."""

import asyncio

import aiohttp
import pytest

from aiowinet import (
    PelletStove,
    PelletStoveRejectedError,
    PelletStoveResponseError,
    PowerState,
)
from aiowinet.testing import FAKE_MODULES, FakeParamsStove, FakeRamEepStove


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
    profile = "params_model1" if fake_class is FakeParamsStove else "ram_eep_micronova"
    async with fake_class() as fake, PelletStove(fake.host, profile=profile) as stove:
        assert await stove.async_set_power_level(4) == 4
        assert (await stove.async_get_state()).power_level == 4


async def test_unknown_request_is_rejected():
    async with FakeParamsStove() as fake, aiohttp.ClientSession() as session:
        url = f"http://{fake.host}/ajax/get-registers"
        async with session.post(url, data={"key": "999"}) as response:
            assert await response.json() == {"result": False}


def test_set_register_refuses_what_the_module_does_not_serve():
    params, ram_eep = FakeParamsStove(), FakeRamEepStove()
    with pytest.raises(ValueError, match="No 'eep' memory"):
        params.set_register(2, 4, memory="eep")
    with pytest.raises(ValueError, match="does not serve param 999"):
        params.set_register(999, 1)
    with pytest.raises(ValueError, match="does not serve eep 33"):
        ram_eep.set_register(33, 4)  # the status is in RAM
    ram_eep.set_register(33, 0, memory="ram")
    assert ram_eep.power_state == 0


async def test_a_register_that_is_not_served_is_refused():
    async with FakeParamsStove() as fake, aiohttp.ClientSession() as session:
        form = {"key": "002", "memory": "1", "regId": "999", "value": "1"}
        url = f"http://{fake.host}/ajax/set-register"
        async with session.post(url, data=form) as response:
            assert await response.json() == {"result": False}


async def test_the_toggle_is_refused_in_standby_as_on_firmware_042():
    async with FakeParamsStove() as fake, PelletStove(fake.host) as stove:
        assert fake.power_state == PowerState.STANDBY
        with pytest.raises(PelletStoveRejectedError):
            await stove.async_toggle_power()
        fake.power_state = PowerState.OFF
        assert await stove.async_toggle_power() is True


@pytest.mark.parametrize("close_delimited", [True, False])
async def test_the_end_of_an_answer_is_the_end_of_the_connection(close_delimited):
    async with FakeParamsStove() as fake, aiohttp.ClientSession() as session:
        fake.close_delimited = close_delimited
        url = f"http://{fake.host}/ajax/get-status"
        async with session.post(url) as response:
            assert ("Content-Length" in response.headers) is not close_delimited
            assert (await response.json())["fwVer"] == "0.42"


def test_base_fields_are_those_of_each_firmware():
    # bk is part of the signature of params_model1; authLevel is absent from
    # the published capture of firmware 0.79.
    fields = {
        name: FAKE_MODULES[name].build().registers_answer(2).keys()
        for name in FAKE_MODULES
        if name.startswith("params_")
    }
    assert {name for name, keys in fields.items() if "bk" in keys} == {"params_model1"}
    assert {name for name, keys in fields.items() if "authLevel" not in keys} == {
        "params_model0"
    }


@pytest.mark.parametrize("name", FAKE_MODULES)
def test_fakes_do_not_share_their_data(name):
    changed, other = FAKE_MODULES[name].build(), FAKE_MODULES[name].build()
    before = other.registers_answer(2)
    changed.power_state = 6
    assert other.registers_answer(2) == before
    assert FAKE_MODULES[name].build().registers_answer(2) == before


async def test_concurrency_is_measured():
    async with FakeParamsStove() as fake, PelletStove(fake.host) as stove:
        fake.delay = 0.01
        await asyncio.gather(*(stove.async_get_state() for _ in range(3)))
    assert fake.peak == 1
    assert fake.in_flight == 0
