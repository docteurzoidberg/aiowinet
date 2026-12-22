"""Read-only report of a WiNET module, to support a new stove.

``python -m aiowinet report HOST`` reads what the module serves and writes it
as one JSON document: the module status, the module settings (``key=019``),
every register category (``key=020``) and the two read-only REST endpoints
(``GET /api/global`` and ``GET /api/id``). Nothing is ever written, and no
command is ever sent: the requests are a fixed list, chosen among the reads
known to be harmless. One request at a time, at most two per second, as the
module web application does.

Secrets and private details are removed before anything is written. Numbers are
kept, and text only under a few known keys (firmware version, stove name, codes):
Wi-Fi passwords, network names, addresses, the name given to the module and any
text of an unknown key are replaced by ``<redacted>``. ``/api/id`` holds the
password of the module's own access point: its numbers are removed too. An answer
that is not JSON is described by its length and the place of the error, and a
failed read by the kind of error: neither is quoted.
"""

import argparse
import asyncio
import json
import logging
import os
import re
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version
from typing import Any

import aiohttp

from ._http import base_url, parse_json
from .const import (
    API_KEY_GET_REGISTERS,
    API_KEY_GET_SETTINGS,
    PATH_GET_REGISTERS,
    PATH_GET_STATUS,
)
from .dialects import DIALECTS, Dialect
from .exceptions import (
    PelletStoveConnectionError,
    PelletStoveError,
    PelletStoveValueError,
)

DEFAULT_CATEGORIES = tuple(range(13))
# Reads without any answer after which the address is given up.
_SILENT_READS = 2
DEFAULT_GAP = 0.5
DEFAULT_TIMEOUT = 5.0
REDACTED = "<redacted>"
# Keys whose value is removed whatever it is, wherever they appear (lower case):
# parts of a key, then endings of a key.
_PRIVATE_KEY_PARTS = (
    "pass",
    "pwd",
    "psk",
    "wpa",
    "secret",
    "token",
    "ssid",
    "network",
    "addr",
    "mail",
    "serial",
)
_PRIVATE_KEY_ENDINGS = ("ip", "mac", "gw", "gateway", "dns", "mask")
# The only keys whose text is kept (lower case, exact). Any other text is removed
# and its key stays: a firmware nobody has seen may send anything.
_KEPT_TEXT_KEYS = frozenset({"key", "fwver", "stovename", "ccode", "alr", "inettime"})
# In /api/id, the only keys whose text or number is kept (lower case, exact).
_API_ID_KEPT_KEYS = frozenset(
    {"ver", "version", "fw", "fwver", "fwversion", "model", "type"}
)
# IPv4 and MAC addresses, removed from the text that is kept.
_ADDRESS = re.compile(
    r"\b(?:\d{1,3}(?:\.\d{1,3}){3}|[0-9a-f]{2}(?:[:-]?[0-9a-f]{2}){5})\b",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class ReportRequest:
    """One read of the report."""

    method: str
    path: str
    form: Mapping[str, str] | None = None

    @property
    def label(self) -> str:
        if not self.form:
            return f"{self.method} {self.path}"
        fields = "&".join(f"{key}={value}" for key, value in self.form.items())
        return f"{self.method} {self.path} {fields}"


def report_requests(
    categories: Sequence[int] = DEFAULT_CATEGORIES,
) -> list[ReportRequest]:
    """The reads of a report, in order. Only reads: never a command."""
    requests = [
        ReportRequest("POST", PATH_GET_STATUS, {}),
        ReportRequest("POST", PATH_GET_REGISTERS, {"key": API_KEY_GET_SETTINGS}),
    ]
    requests += [
        ReportRequest(
            "POST",
            PATH_GET_REGISTERS,
            {"key": API_KEY_GET_REGISTERS, "category": str(category)},
        )
        for category in dict.fromkeys(categories)
    ]
    requests += [
        ReportRequest("GET", "/api/global"),
        ReportRequest("GET", "/api/id"),
    ]
    return requests


def redact(value: Any, *, strict: bool = False) -> Any:
    """Remove secrets and private details from a decoded answer.

    Numbers are kept, and text only under the few keys known to hold a version,
    a model or a code: the name given to the module, the names of networks and
    whatever an unknown firmware sends are removed, their keys stay. With
    ``strict`` (``/api/id``), numbers are removed too, except under keys that
    name a version, a firmware, a model or a type.
    """
    return _redact(value, kept=False, strict=strict)


def _redact(value: Any, *, kept: bool, strict: bool) -> Any:
    if isinstance(value, dict):
        return {
            key: REDACTED
            if _is_private(str(key).lower())
            else _redact(
                item,
                kept=str(key).lower()
                in (_API_ID_KEPT_KEYS if strict else _KEPT_TEXT_KEYS),
                strict=strict,
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_redact(item, kept=kept, strict=strict) for item in value]
    if isinstance(value, str) and value:
        return _ADDRESS.sub(REDACTED, value) if kept else REDACTED
    if strict and not kept and type(value) in (int, float):
        return REDACTED
    return value


def _is_private(key: str) -> bool:
    return any(part in key for part in _PRIVATE_KEY_PARTS) or key.endswith(
        _PRIVATE_KEY_ENDINGS
    )


def _describe_text(text: str, err: ValueError) -> dict[str, Any]:
    """The shape of an answer that is not JSON, without any of its text.

    A malformed answer may hold anything, under names nobody expects: the
    network name of ``get-status``, the password of ``/api/id``.
    """
    stripped = text.lstrip()
    first = stripped[:1]
    shape: dict[str, Any] = {
        "length": len(text),
        "starts_with": first if first in ("{", "[", "<", '"', "") else "other",
    }
    if isinstance(err, json.JSONDecodeError):
        shape["error"] = err.msg
        shape["position"] = err.pos
    return shape


def _describe_error(err: Exception) -> str:
    """A failed read, without the text of the exception.

    aiohttp quotes the address of the module in it and, for an invalid HTTP
    answer, the bytes received: from ``/api/id``, possibly a password.
    """
    name = type(err).__name__
    if isinstance(err, aiohttp.ClientResponseError):
        return f"{name}: invalid HTTP answer"
    # Name resolution errors are negative numbers of another table.
    if isinstance(err, OSError) and err.errno is not None and err.errno > 0:
        return f"{name}: {os.strerror(err.errno)}"
    return name


async def _read(
    session: aiohttp.ClientSession,
    base: str,
    request: ReportRequest,
    client_timeout: aiohttp.ClientTimeout,
) -> tuple[dict[str, Any], bool]:
    """The entry of one read, and whether something answered at this address."""
    entry: dict[str, Any] = {"request": request.label}
    started = time.monotonic()
    try:
        if request.method == "GET":
            context = session.get(base + request.path, timeout=client_timeout)
        else:
            context = session.post(
                base + request.path,
                data=dict(request.form or {}),
                timeout=client_timeout,
            )
        async with context as response:
            entry["http_status"] = response.status
            text = await response.text(errors="replace")
    except (aiohttp.ClientError, TimeoutError) as err:
        entry["error"] = _describe_error(err)
        silent = isinstance(err, (aiohttp.ClientConnectorError, TimeoutError))
        return entry, not silent
    finally:
        entry["elapsed_ms"] = round((time.monotonic() - started) * 1000)
    try:
        answer = parse_json(text)
    except ValueError as err:
        entry["not_json"] = _describe_text(text, err)
        return entry, True
    entry["answer"] = redact(answer, strict=request.path == "/api/id")
    return entry, True


def summarize(entries: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """What the answers say about the module, for a first look."""
    by_request = {entry["request"]: entry.get("answer") for entry in entries}
    summary: dict[str, Any] = {}
    status = by_request.get(f"POST {PATH_GET_STATUS}")
    if isinstance(status, dict):
        summary["firmware"] = status.get("fwVer")
    settings = by_request.get(f"POST {PATH_GET_REGISTERS} key={API_KEY_GET_SETTINGS}")
    summary["settings_served"] = (
        isinstance(settings, dict) and settings.get("result") is not False
    )
    detection = by_request.get(
        f"POST {PATH_GET_REGISTERS} key={API_KEY_GET_REGISTERS}&category=2"
    )
    if isinstance(detection, dict):
        dialect = next((d for d in DIALECTS.values() if d.matches(detection)), None)
        summary["dialect"] = None if dialect is None else dialect.name
        if dialect is not None:
            board = by_request.get(
                f"POST {PATH_GET_REGISTERS} key={API_KEY_GET_REGISTERS}"
                f"&category={dialect.detection_category}"
            )
            if isinstance(board, dict):
                summary.update(_profile_summary(dialect, board))
        for field in ("model", "custom", "isOld"):
            if field in detection:
                summary[field] = detection[field]
    categories: dict[str, str] = {}
    for entry in entries:
        label = entry["request"]
        if "&category=" not in label:
            continue
        asked = label.rsplit("=", 1)[1]
        answer = entry.get("answer")
        if not isinstance(answer, dict):
            categories[asked] = "no JSON answer"
        elif answer.get("result") is False:
            categories[asked] = "refused"
        elif "cat" in answer and str(answer["cat"]) != asked:
            categories[asked] = f"answered as category {answer['cat']}"
        else:
            rows = next(
                (answer[key] for key in ("params", "registers") if key in answer),
                None,
            )
            categories[asked] = (
                f"{len(rows)} values" if isinstance(rows, list) else "answered"
            )
    summary["categories"] = categories
    for path in ("/api/global", "/api/id"):
        answer = by_request.get(f"GET {path}")
        summary[f"api_{path.rsplit('/', 1)[1]}_served"] = (
            isinstance(answer, dict) and answer.get("result") is not False
        )
    return summary


def _profile_summary(dialect: Dialect, detection: Mapping[str, Any]) -> dict[str, Any]:
    """The profile the client would read the stove with."""
    try:
        profile = dialect.select_profile(detection)
    except PelletStoveError as err:
        return {"profile": None, "profile_error": str(err)}
    return {
        "profile": profile.name,
        # False for a board that is not recognised: the client only reads it.
        "profile_writable": profile.writable,
        "profile_verified": not profile.experimental,
        # Stoves seen answering this way: candidates, not a promise.
        "candidates": list(profile.stoves),
    }


async def async_report(
    host: str,
    *,
    categories: Sequence[int] = DEFAULT_CATEGORIES,
    gap: float = DEFAULT_GAP,
    request_timeout: float = DEFAULT_TIMEOUT,
    session: aiohttp.ClientSession | None = None,
    progress: Callable[[int, int, str], None] | None = None,
) -> dict[str, Any]:
    """Read the module and return the report (secrets already removed).

    ``gap`` is the pause between the end of an answer and the next request;
    ``request_timeout`` applies to each request.
    A failed read is recorded in the report and does not stop the others, but
    when nothing answers the first two reads (connection refused or timeout),
    ``PelletStoveConnectionError`` is raised instead of trying the others.
    ``progress`` is called before each read with its number, the number of
    reads and what is read.
    """
    if not request_timeout > 0:
        raise PelletStoveValueError("request_timeout must be positive")
    if not gap >= 0:
        raise PelletStoveValueError("gap must be zero or positive")
    base = base_url(host)
    client_timeout = aiohttp.ClientTimeout(total=request_timeout)
    owned = session is None
    session = session or aiohttp.ClientSession()
    entries: list[dict[str, Any]] = []
    requests = report_requests(categories)
    answered = False
    try:
        for index, request in enumerate(requests):
            if index:
                await asyncio.sleep(gap)
            if progress is not None:
                progress(index + 1, len(requests), request.label)
            entry, heard = await _read(session, base, request, client_timeout)
            entries.append(entry)
            answered |= heard
            if not answered and len(entries) == _SILENT_READS:
                raise PelletStoveConnectionError(
                    "no answer from this address: check it, and that the stove has"
                    f" power and is on the network ({entry['error']})"
                )
    finally:
        if owned:
            await session.close()
    try:
        package_version = version("aiowinet")
    except PackageNotFoundError:
        package_version = None
    return {
        "report": "aiowinet module report",
        "aiowinet": package_version,
        "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "summary": summarize(entries),
        "reads": entries,
    }


def _parse_categories(text: str) -> list[int]:
    categories: list[int] = []
    for part in text.split(","):
        first, _, last = part.strip().partition("-")
        try:
            start, end = int(first), int(last or first)
        except ValueError as err:
            raise argparse.ArgumentTypeError(f"invalid categories: {text}") from err
        if not 0 <= start <= end <= 255:
            raise argparse.ArgumentTypeError(f"invalid categories: {text}")
        categories.extend(range(start, end + 1))
    return categories


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m aiowinet report",
        description=(
            "Read a WiNET module (read-only: no command is sent) and write a"
            " JSON report, with passwords, network names, addresses and the name of"
            " the module removed."
        ),
    )
    parser.add_argument("host", help="address of the module, such as 192.168.1.40")
    parser.add_argument(
        "-o", "--output", help="file to write the report to (default: standard output)"
    )
    parser.add_argument(
        "--categories",
        type=_parse_categories,
        default=list(DEFAULT_CATEGORIES),
        help="register categories to read, such as 0-12 or 2,11 (default: 0-12)",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING)
    # Before the reads: a file that cannot be written must not waste them.
    created = args.output is not None and not os.path.exists(args.output)
    if args.output is not None:
        try:
            with open(args.output, "a", encoding="utf-8"):
                pass
        except OSError as err:
            print(f"error: {_cannot_write(args.output, err)}", file=sys.stderr)
            return 1
    done = False
    try:
        report = asyncio.run(
            async_report(
                args.host,
                categories=args.categories,
                gap=DEFAULT_GAP,
                progress=_show,
            )
        )
        done = True
    except PelletStoveConnectionError as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    except PelletStoveError as err:
        print(f"error: {err}", file=sys.stderr)
        return 2
    finally:
        if created and not done:
            os.unlink(args.output)  # the empty file made above
    code = 0
    if args.output is None:
        _print_report(report)
    else:
        try:
            with open(args.output, "w", encoding="utf-8") as file:
                json.dump(report, file, indent=2, ensure_ascii=False)
                file.write("\n")
            print(f"Report written to {args.output}", file=sys.stderr)
        except OSError as err:
            # The reads are done: show the report rather than lose it.
            print(f"error: {_cannot_write(args.output, err)}", file=sys.stderr)
            _print_report(report)
            code = 1
    print(json.dumps(report["summary"], indent=2), file=sys.stderr)
    if not any("http_status" in read for read in report["reads"]):
        print("error: the module answered none of the reads", file=sys.stderr)
        code = 1
    return code


def _show(number: int, total: int, label: str) -> None:
    print(f"[{number}/{total}] {label}", file=sys.stderr, flush=True)


def _cannot_write(path: str, err: OSError) -> str:
    return f"cannot write {path}: {err.strerror or type(err).__name__}"


def _print_report(report: Mapping[str, Any]) -> None:
    # Escaped: the encoding of a redirected output may not have every character.
    print(json.dumps(report, indent=2))
