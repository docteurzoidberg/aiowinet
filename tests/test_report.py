"""The read-only module report (``python -m aiowinet report``)."""

import json

import pytest

from aiowinet import PelletStoveValueError
from aiowinet.report import (
    DEFAULT_GAP,
    REDACTED,
    async_report,
    main,
    redact,
    report_requests,
)
from aiowinet.testing import FakeParams079Stove, FakeParamsStove

# Keys of every request that may act on a stove or a module.
_COMMAND_KEYS = {"002", "022", "025", "026", "027", "098", "101"}


def test_requests_are_reads_only():
    requests = report_requests(range(256))
    for request in requests:
        assert request.method in ("GET", "POST")
        if request.method == "GET":
            assert request.path in ("/api/global", "/api/id")
        else:
            assert request.path in ("/ajax/get-status", "/ajax/get-registers")
            assert (request.form or {}).get("key") not in _COMMAND_KEYS
    assert [r.label for r in requests[:3]] == [
        "POST /ajax/get-status",
        "POST /ajax/get-registers key=019",
        "POST /ajax/get-registers key=020&category=0",
    ]


def test_default_rhythm_is_at_most_two_requests_per_second():
    assert DEFAULT_GAP >= 0.5


def test_redact_removes_secrets_and_private_details():
    answer = {
        "fwVer": "0.79",
        "network": "home",
        "currentIp": "192.0.2.10",
        "currentGw": "192.0.2.1",
        "currentApIp": "192.168.10.1",
        "wifi": {"SSID": "home", "Password": "hunter2", "apPwd": "x"},
        "params": [[0, 46]],
    }
    assert redact(answer) == {
        "fwVer": "0.79",
        "network": REDACTED,
        "currentIp": REDACTED,
        "currentGw": REDACTED,
        "currentApIp": "192.168.10.1",
        "wifi": {"SSID": REDACTED, "Password": REDACTED, "apPwd": REDACTED},
        "params": [[0, 46]],
    }


def test_redact_strict_text_keeps_only_versions_and_models():
    answer = {"mac": "E0:98:06:00:00:01", "key": "s3cret", "fwVersion": "0.79", "n": 3}
    assert redact(answer, strict_text=True) == {
        "mac": REDACTED,
        "key": REDACTED,
        "fwVersion": "0.79",
        "n": 3,
    }


async def test_report_of_a_firmware_042_module():
    async with FakeParamsStove() as fake:
        fake.module_status["network"] = "home"
        report = await async_report(fake.host, gap=0)
    assert fake.peak == 1
    # Only reads were sent.
    assert all(req.get("key") not in _COMMAND_KEYS for req in fake.requests)
    assert ("GET", "/api/id") in fake.paths
    summary = report["summary"]
    assert summary["firmware"] == "0.42"
    assert summary["dialect"] == "params"
    assert summary["model"] == 1
    assert summary["profile"] == "params_model1"
    assert summary["profile_writable"] is True
    assert summary["profile_verified"] is True
    assert summary["candidates"] == ["Invicta: Fontica 8"]
    assert summary["settings_served"] is False
    assert summary["api_global_served"] is False
    assert summary["categories"]["2"] == "7 values"
    assert summary["categories"]["11"] == "8 values"
    assert summary["categories"]["0"] == "0 values"
    status = report["reads"][0]
    assert status["request"] == "POST /ajax/get-status"
    assert status["answer"]["network"] == REDACTED
    assert "home" not in json.dumps(report)


async def test_report_of_a_firmware_079_module():
    async with FakeParams079Stove() as fake:
        fake.api_answers = {
            "/api/global": {"power": 131, "flue": 25},
            "/api/id": {"mac": "E0:98:06:00:00:01", "pwd": "s3cret", "ver": "0.79"},
        }
        report = await async_report(fake.host, categories=[2, 11], gap=0)
    summary = report["summary"]
    assert summary["firmware"] == "0.79"
    assert (summary["model"], summary["custom"], summary["isOld"]) == (0, 65535, False)
    assert summary["profile"] == "params_model0"
    assert summary["profile_writable"] is True
    assert summary["profile_verified"] is False
    assert summary["candidates"] == ["Thermorossi"]
    assert summary["settings_served"] is True
    assert summary["api_global_served"] is True
    assert summary["categories"] == {"2": "16 values", "11": "0 values"}
    api_id = report["reads"][-1]
    assert api_id["answer"] == {"mac": REDACTED, "pwd": REDACTED, "ver": "0.79"}
    assert "s3cret" not in json.dumps(report)


async def test_an_unknown_board_gets_the_read_only_profile():
    async with FakeParamsStove() as fake:
        fake.model = 9
        report = await async_report(fake.host, categories=[2], gap=0)
    summary = report["summary"]
    assert summary["profile"] == "params_generic"
    assert summary["profile_writable"] is False
    assert summary["profile_verified"] is False
    assert summary["candidates"] == []


async def test_no_profile_without_category_2():
    async with FakeParamsStove() as fake:
        report = await async_report(fake.host, categories=[11], gap=0)
    assert "profile" not in report["summary"]


async def test_a_category_answered_as_another_one_is_noted():
    async with FakeParamsStove() as fake:
        fake.wrong_category = True
        report = await async_report(fake.host, categories=[2], gap=0)
    assert report["summary"]["categories"]["2"] == "answered as category 11"


async def test_failed_reads_are_recorded():
    async with FakeParamsStove() as fake:
        fake.status = 500
        report = await async_report(fake.host, categories=[2], gap=0)
    assert {read["http_status"] for read in report["reads"]} == {500}


async def test_unreachable_module_is_recorded():
    report = await async_report("127.0.0.1:9", categories=[2], gap=0, request_timeout=1)
    assert all("error" in read for read in report["reads"])


@pytest.mark.parametrize("host", ["", "http://x/", "a/b", "user@host"])
async def test_invalid_host(host):
    with pytest.raises(PelletStoveValueError):
        await async_report(host)


def test_command_line_writes_the_report(tmp_path, capsys):
    import asyncio

    async def serve_and_run():
        async with FakeParamsStove() as fake:
            output = tmp_path / "report.json"
            code = await asyncio.to_thread(
                main, [fake.host, "-o", str(output), "--categories", "2"]
            )
            return code, output

    code, output = asyncio.run(serve_and_run())
    assert code == 0
    report = json.loads(output.read_text())
    assert report["summary"]["dialect"] == "params"
    assert '"dialect": "params"' in capsys.readouterr().err
