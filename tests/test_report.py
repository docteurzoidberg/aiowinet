"""The read-only module report (``python -m aiowinet report``)."""

import asyncio
import errno
import json
import os

import aiohttp
import pytest

from aiowinet import PelletStoveConnectionError, PelletStoveValueError
from aiowinet.report import (
    DEFAULT_GAP,
    REDACTED,
    _describe_error,
    async_report,
    main,
    redact,
    report_requests,
)
from aiowinet.testing import (
    FAKE_MODULES,
    FakeParams079Stove,
    FakeParamsStove,
    FakeRegistersStove,
)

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


@pytest.mark.real_pauses
def test_default_rhythm_is_at_most_two_requests_per_second():
    assert DEFAULT_GAP >= 0.5


async def test_report_waits_between_two_requests():
    async with FakeParamsStove() as fake:
        await async_report(fake.host, categories=(2, 11), gap=0.2)
    # The end of an answer, then the start of the next request.
    pauses = [
        after[1] - before[2]
        for before, after in zip(fake.timings, fake.timings[1:], strict=False)
    ]
    assert len(pauses) >= 3
    assert min(pauses) >= 0.19


def test_redact_keeps_numbers_and_known_text_only():
    answer = {
        "key": "020",
        "fwVer": "0.79",
        "stoveName": "AIR",
        "ccode": "731",
        "alr": "",
        "rssi": -52,
        "isOld": False,
        "params": [[0, 46]],
        "inetTime": "2026-09-29 10:00",
        # Everything else: private, or not known.
        "name": "Smith family",
        "network": "home",
        "currentIp": "192.0.2.10",
        "currentGw": "192.0.2.1",
        "currentApIp": "192.168.10.1",
        "currentMask": "255.255.255.0",
        "wifi": {"SSID": "home", "Password": "hunter2", "apPwd": "x"},
        "sta_ssid": "home",
        "staMac": "E098060A1B2C",
        "macAddress": [224, 152, 6, 10, 27, 44],
        "email": "someone@example.com",
        "somethingNew": "home",
        "netatmo": [False, "account", 0],
    }
    assert redact(answer) == {
        "key": "020",
        "fwVer": "0.79",
        "stoveName": "AIR",
        "ccode": "731",
        "alr": "",
        "rssi": -52,
        "isOld": False,
        "params": [[0, 46]],
        "inetTime": "2026-09-29 10:00",
        "name": REDACTED,
        "network": REDACTED,
        "currentIp": REDACTED,
        "currentGw": REDACTED,
        "currentApIp": REDACTED,
        "currentMask": REDACTED,
        "wifi": {"SSID": REDACTED, "Password": REDACTED, "apPwd": REDACTED},
        "sta_ssid": REDACTED,
        "staMac": REDACTED,
        "macAddress": REDACTED,
        "email": REDACTED,
        "somethingNew": REDACTED,
        "netatmo": [False, REDACTED, 0],
    }


@pytest.mark.parametrize("address", ["192.0.2.10", "e0:98:06:0a:1b:2c", "E098060A1B2C"])
def test_an_address_is_removed_from_a_kept_text(address):
    assert redact({"stoveName": f"AIR {address}"}) == {"stoveName": f"AIR {REDACTED}"}


def test_redact_text_without_a_key():
    assert redact("home") == REDACTED
    assert redact(["home", 3]) == [REDACTED, 3]


def test_redact_strict_keeps_only_versions_and_models():
    answer = {
        "mac": "E0:98:06:00:00:01",
        "key": "s3cret",
        "server": "home.example",
        "serverKey": "s3cret",
        "code": 12345678,
        "fwVersion": "0.79",
        "model": 3,
        "ok": True,
    }
    assert redact(answer, strict=True) == {
        "mac": REDACTED,
        "key": REDACTED,
        "server": REDACTED,
        "serverKey": REDACTED,
        "code": REDACTED,
        "fwVersion": "0.79",
        "model": 3,
        "ok": True,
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


async def test_report_of_a_firmware_073_module():
    # What the owner of a Thermorossi stove reported (thermorossi-ha issue 6).
    async with FakeRegistersStove() as fake:
        report = await async_report(fake.host, gap=0)
        port = str(fake.port)
    summary = report["summary"]
    assert summary["firmware"] == "0.73"
    assert summary["dialect"] == "registers"
    assert summary["profile"] == "thermorossi"
    assert summary["settings_served"] is False
    assert summary["api_global_served"] is False
    assert summary["api_id_served"] is False
    assert summary["categories"]["1"] == "24 values"
    assert summary["categories"]["3"] == "84 values"
    assert summary["categories"]["4"] == "0 values"
    assert [read["error"] for read in report["reads"][-2:]] == [
        "ClientResponseError: invalid HTTP answer"
    ] * 2
    text = json.dumps(report)
    assert "127.0.0.1" not in text
    assert port not in text


async def test_an_invalid_http_answer_is_not_quoted():
    async with FakeParamsStove() as fake:
        fake.invalid_http = {"/api/id": b'{"pwd": "s3cret"}\r\n\r\n'}
        report = await async_report(fake.host, categories=[2], gap=0)
    assert "s3cret" not in json.dumps(report)


@pytest.mark.parametrize(
    "body,shape",
    [
        (
            # A network name with quotes the module does not escape.
            '{"status":5,"network":"The "Smiths" 5G","currentIp":"192.0.2.10"}',
            {
                "length": 65,
                "starts_with": "{",
                "error": "Expecting ',' delimiter",
                "position": 28,
            },
        ),
        (
            # A cut answer: no key says that it holds a password.
            '{"mac":"E098060A1B2C","ap":{"key":"hunter2"',
            {
                "length": 43,
                "starts_with": "{",
                "error": "Expecting ',' delimiter",
                "position": 43,
            },
        ),
        (
            "Smiths, 192.0.2.10",
            {
                "length": 18,
                "starts_with": "other",
                "error": "Expecting value",
                "position": 0,
            },
        ),
    ],
)
async def test_an_answer_that_is_not_json_is_described_not_quoted(body, shape):
    async with FakeParamsStove() as fake:
        fake.body = body
        report = await async_report(fake.host, categories=[2], gap=0)
    assert [read["not_json"] for read in report["reads"]] == [shape] * 5
    text = json.dumps(report)
    for private in ("Smiths", "192.0.2.10", "E098060A1B2C", "hunter2"):
        assert private not in text
    assert report["summary"]["categories"] == {"2": "no JSON answer"}


async def test_nothing_private_is_left_in_the_report_of_any_fake_module():
    private = "Smith family"
    for module in FAKE_MODULES.values():
        async with module.build() as fake:
            fake.module_status["network"] = private
            fake.module_status["name"] = private
            for fields in ("base_fields", "answer_fields"):
                if hasattr(fake, fields):
                    getattr(fake, fields)["name"] = private
            report = await async_report(fake.host, gap=0)
        text = json.dumps(report)
        assert private not in text
        assert "192.0.2." not in text
        assert report["summary"]["profile"] is not None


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


async def test_an_address_where_nothing_answers_is_given_up(closed_port):
    seen = []
    with pytest.raises(PelletStoveConnectionError, match="no answer") as caught:
        await async_report(
            closed_port, gap=0, progress=lambda number, _, __: seen.append(number)
        )
    assert seen == [1, 2]
    assert "127.0.0.1" not in str(caught.value)


def test_a_system_error_keeps_its_cause_only():
    error = aiohttp.ClientOSError(errno.ECONNREFUSED, "Cannot connect to 192.0.2.10")
    assert _describe_error(error) == f"ClientOSError: {os.strerror(errno.ECONNREFUSED)}"


async def test_a_name_that_does_not_resolve_is_not_quoted(no_dns):
    with pytest.raises(PelletStoveConnectionError, match="no answer") as caught:
        await async_report("stove.invalid", gap=0)
    assert "stove.invalid" not in str(caught.value)


async def test_a_silent_module_is_given_up():
    async with FakeParamsStove() as fake:
        fake.delay = 0.3
        with pytest.raises(PelletStoveConnectionError, match="Timeout") as caught:
            await async_report(fake.host, gap=0, request_timeout=0.05)
        assert fake.host not in str(caught.value)


async def test_a_read_without_an_answer_does_not_stop_the_others():
    async def responder(request, data):
        if data.get("key") in ("019", "020"):
            return FakeParamsStove.drop(request)
        return None

    async with FakeParamsStove() as fake:
        fake.responder = responder
        report = await async_report(fake.host, categories=[2, 11], gap=0)
        host = fake.host
    assert len(report["reads"]) == 6
    assert sum("error" in read for read in report["reads"]) >= 3
    assert host not in json.dumps(report)


async def test_a_request_timeout_that_never_ends_is_refused():
    with pytest.raises(PelletStoveValueError, match="request_timeout"):
        await async_report("192.0.2.1", request_timeout=0)


@pytest.mark.parametrize("host", ["", "http://x/", "a/b", "user@host"])
async def test_invalid_host(host):
    with pytest.raises(PelletStoveValueError):
        await async_report(host)


async def _run(host, *arguments):
    return await asyncio.to_thread(main, [host, "--categories", "2", *arguments])


async def test_command_line_writes_the_report(tmp_path, capsys):
    output = tmp_path / "report.json"
    async with FakeParamsStove() as fake:
        assert await _run(fake.host, "-o", str(output)) == 0
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["summary"]["dialect"] == "params"
    err = capsys.readouterr().err
    assert '"dialect": "params"' in err
    assert "[1/5] POST /ajax/get-status" in err
    assert "[5/5] GET /api/id" in err


@pytest.mark.parametrize("before", [None, "an older report"])
async def test_command_line_without_an_answer(tmp_path, capsys, closed_port, before):
    output = tmp_path / "report.json"
    if before is not None:
        output.write_text(before)
    assert await _run(closed_port, "-o", str(output)) == 1
    assert "no answer from this address" in capsys.readouterr().err
    # Neither an empty file left behind, nor an older report lost.
    assert (output.read_text() if output.exists() else None) == before


async def test_command_line_checks_the_file_before_it_reads(tmp_path, capsys):
    async with FakeParamsStove() as fake:
        code = await _run(fake.host, "-o", str(tmp_path / "missing" / "report.json"))
        assert fake.paths == []
    assert code == 1
    assert "cannot write" in capsys.readouterr().err


async def test_command_line_shows_a_report_it_could_not_write(tmp_path, capsys):
    folder = tmp_path / "reports"
    folder.mkdir()

    async def responder(request, data):
        # The folder goes away during the reads.
        if folder.exists():
            (folder / "report.json").unlink()
            folder.rmdir()
        return None

    async with FakeParamsStove() as fake:
        fake.responder = responder
        assert await _run(fake.host, "-o", str(folder / "report.json")) == 1
    printed = capsys.readouterr()
    assert "cannot write" in printed.err
    assert json.loads(printed.out)["summary"]["dialect"] == "params"


async def test_command_line_output_fits_any_encoding(capsys):
    async with FakeParams079Stove() as fake:
        fake.answer_fields = {**fake.answer_fields, "stoveName": "Печь"}
        assert await _run(fake.host) == 0
    out = capsys.readouterr().out
    assert out.isascii()
    assert "Печь" in json.dumps(json.loads(out), ensure_ascii=False)


async def test_command_line_when_every_read_fails(capsys):
    async def responder(request, data):
        return FakeParamsStove.drop(request)

    async with FakeParamsStove() as fake:
        fake.responder = responder
        assert await _run(fake.host) == 1
    assert "answered none of the reads" in capsys.readouterr().err
