"""Status of the Wi-Fi module (/ajax/get-status)."""

import pytest

from aiopelletstove import ModuleInfo, PelletStove, PelletStoveResponseError


async def test_module_info(params_server):
    async with PelletStove(params_server.host) as stove:
        info = await stove.async_get_module_info()
        # A module read does not need, nor detect, the register dialect.
        assert stove.dialect is None
    assert info == ModuleInfo(
        firmware_version="0.42", firmware_update=False, signal=4, rssi=-52
    )
    assert params_server.bodies == [""]


def test_module_info_keeps_no_network_details():
    fields = set(ModuleInfo.__dataclass_fields__)
    assert fields == {"firmware_version", "firmware_update", "signal", "rssi"}


async def test_update_available(params_server):
    params_server.module_status["fwUpdate"] = True
    async with PelletStove(params_server.host) as stove:
        assert (await stove.async_get_module_info()).firmware_update is True


@pytest.mark.parametrize(
    "status",
    [
        {},
        {"fwVer": 42, "fwUpdate": "no", "signal": 9, "rssi": "x"},
        {"fwVer": None, "fwUpdate": 1, "signal": True, "rssi": True},
    ],
)
async def test_missing_or_malformed_fields_are_none(params_server, status):
    params_server.module_status = status
    async with PelletStove(params_server.host) as stove:
        info = await stove.async_get_module_info()
    assert info == ModuleInfo(None, None, None, None)


@pytest.mark.parametrize("body", ["[]", "not json"])
async def test_bad_answer(params_server, body):
    params_server.body = body
    async with PelletStove(params_server.host) as stove:
        with pytest.raises(PelletStoveResponseError):
            await stove.async_get_module_info()


async def test_missing_endpoint(params_server):
    params_server.status = 404
    async with PelletStove(params_server.host) as stove:
        with pytest.raises(PelletStoveResponseError, match="404"):
            await stove.async_get_module_info()
