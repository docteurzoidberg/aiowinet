"""Read-only report of a WiNET module, to support a new stove.

``python -m aiowinet report HOST`` reads what the module serves and writes it
as one JSON document: the module status, the module settings (``key=019``),
every register category (``key=020``) and the two read-only REST endpoints
(``GET /api/global`` and ``GET /api/id``). Nothing is ever written, and no
command is ever sent: the requests are a fixed list, chosen among the reads
known to be harmless. One request at a time, at most two per second, as the
module web application does.

Secrets and private details are removed before anything is written: Wi-Fi
passwords and network names, addresses, and every text value of
``/api/id`` (it holds the password of the module's own access point). A failed
read is described without the text of the exception, which quotes the address
of the module and the start of its answer.
"""

import argparse
import asyncio
import json
import logging
import os
import re
import sys
import time
from collections.abc import Mapping, Sequence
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
from .exceptions import PelletStoveError, PelletStoveValueError

DEFAULT_CATEGORIES = tuple(range(13))
DEFAULT_GAP = 0.5
DEFAULT_TIMEOUT = 5.0
REDACTED = "<redacted>"
_MAX_TEXT = 4000
# Keys whose value is removed wherever they appear (lower case, substrings).
_SECRET_KEY_PARTS = ("pass", "pwd", "psk", "wpa", "secret", "token")
# Keys whose value is removed wherever they appear (lower case, exact).
_PRIVATE_KEYS = frozenset(
    {
        "ssid",
        "network",
        "currentip",
        "currentgw",
        "ip",
        "ipaddress",
        "mac",
        "bssid",
        "gateway",
        "gw",
        "dns",
    }
)
# In /api/id, text values are kept only under these keys (lower case, substrings).
_API_ID_KEPT_KEY_PARTS = ("ver", "fw", "model", "type")
# IPv4 and MAC addresses in an answer that is not JSON.
_ADDRESS = re.compile(
    r"\b(?:\d{1,3}(?:\.\d{1,3}){3}|[0-9a-f]{2}(?:[:-][0-9a-f]{2}){5})\b",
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


def redact(value: Any, *, strict_text: bool = False) -> Any:
    """Remove secrets and private details from a decoded answer.

    With ``strict_text``, every text value is removed too, except under keys
    that name a version, a firmware, a model or a type.
    """
    if isinstance(value, list):
        return [redact(item, strict_text=strict_text) for item in value]
    if not isinstance(value, dict):
        return REDACTED if strict_text and isinstance(value, str) else value
    result: dict[str, Any] = {}
    for key, item in value.items():
        lowered = str(key).lower()
        if lowered in _PRIVATE_KEYS or any(p in lowered for p in _SECRET_KEY_PARTS):
            result[key] = REDACTED
        elif (
            strict_text
            and isinstance(item, str)
            and any(part in lowered for part in _API_ID_KEPT_KEY_PARTS)
        ):
            result[key] = item
        else:
            result[key] = redact(item, strict_text=strict_text)
    return result


def _redact_text(text: str) -> str:
    """Raw text that is not JSON: kept short, without addresses, and dropped if
    it may hold a secret."""
    lowered = text.lower()
    if any(part in lowered for part in _SECRET_KEY_PARTS + ("ssid",)):
        return REDACTED
    return _ADDRESS.sub(REDACTED, text)[:_MAX_TEXT]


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
) -> dict[str, Any]:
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
        return entry
    finally:
        entry["elapsed_ms"] = round((time.monotonic() - started) * 1000)
    try:
        answer = parse_json(text)
    except ValueError:
        entry["text"] = _redact_text(text)
        return entry
    entry["answer"] = redact(answer, strict_text=request.path == "/api/id")
    return entry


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
            summary.update(_profile_summary(dialect, detection))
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
    """The profile the client would read the stove with, from category 2."""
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
) -> dict[str, Any]:
    """Read the module and return the report (secrets already removed).

    ``gap`` is the pause between the end of an answer and the next request;
    ``request_timeout`` applies to each request.
    A failed read is recorded in the report and does not stop the others.
    """
    if not gap >= 0:
        raise PelletStoveValueError("gap must be zero or positive")
    base = base_url(host)
    client_timeout = aiohttp.ClientTimeout(total=request_timeout)
    owned = session is None
    session = session or aiohttp.ClientSession()
    entries: list[dict[str, Any]] = []
    try:
        for index, request in enumerate(report_requests(categories)):
            if index:
                await asyncio.sleep(gap)
            entries.append(await _read(session, base, request, client_timeout))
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
            " JSON report, with passwords, network names and addresses removed."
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
    try:
        report = asyncio.run(async_report(args.host, categories=args.categories))
    except PelletStoveError as err:
        print(f"error: {err}", file=sys.stderr)
        return 2
    text = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    if args.output:
        with open(args.output, "w", encoding="utf-8") as file:
            file.write(text)
        print(f"Report written to {args.output}", file=sys.stderr)
    else:
        sys.stdout.write(text)
    print(json.dumps(report["summary"], indent=2), file=sys.stderr)
    return 0
