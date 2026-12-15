"""HTTP helpers shared by the client, the report and the discovery."""

import json
import logging

from yarl import URL

from .exceptions import PelletStoveValueError

_LOGGER = logging.getLogger(__name__)
_JSON_DECODER = json.JSONDecoder()


def base_url(host: str) -> str:
    """``http://`` URL of a module given as a hostname or address, with an
    optional port. Anything else (path, query, user) is refused."""
    try:
        url = URL(f"http://{host}")
        if (
            not url.host
            or url.user is not None
            or url.path not in ("", "/")
            or url.query_string
            or url.fragment
            or "/" in host
        ):
            raise ValueError("Expected a hostname with optional port")
        _ = url.port
    except ValueError as err:
        raise PelletStoveValueError(f"Invalid stove host: {host!r}") from err
    return str(url).rstrip("/")


def parse_json(text: str) -> object:
    """Decode the first JSON value of a response body, ignoring trailing data.

    Some WiNET modules append stray bytes after the JSON document, such as the
    start of another HTTP response (seen on firmware 0.42 after a toggle).
    Raises ``ValueError`` when the body does not start with a JSON value.
    """
    stripped = text.lstrip()
    payload, end = _JSON_DECODER.raw_decode(stripped)
    if stripped[end:].strip():
        _LOGGER.debug(
            "Ignored %d characters after the JSON response body", len(stripped) - end
        )
    return payload
