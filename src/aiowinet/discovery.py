"""UDP discovery of WiNET modules.

A module answers the datagram ``###discover`` sent to UDP port 1025 with
``WiNET <ip> "WINET-XXXXXXXX"``. The ``WINET-…`` identifier does not change
with the IP address or the module name, so applications can use it as a stable
identifier, and find a module again after its IP address changed.
"""

import asyncio
import re
from dataclasses import dataclass

from yarl import URL

from ._http import base_url
from .exceptions import PelletStoveConnectionError

DISCOVERY_PORT = 1025
DISCOVERY_MESSAGE = b"###discover"
DEFAULT_DISCOVERY_WAIT = 2.0
_BROADCAST = "255.255.255.255"
_REPLY = re.compile(rb'^\s*WiNET\s+(\S+)\s+"(WINET-[0-9A-Za-z]+)"')


@dataclass(frozen=True, slots=True)
class DiscoveredModule:
    """A module that answered the discovery datagram."""

    host: str
    """Address the answer came from."""
    module_id: str
    """Stable identifier, ``WINET-`` and 8 hexadecimal digits (upper case)."""


def parse_discovery_reply(data: bytes) -> str | None:
    """Return the ``WINET-…`` identifier of a discovery answer, if it is one."""
    match = _REPLY.match(data)
    if match is None:
        return None
    return match.group(2).decode("ascii").upper()


def _ip_of(host: str) -> str:
    """IP address or host name of ``host``, without the HTTP port.

    ``host`` follows the rules of ``PelletStove``: an invalid one raises
    ``PelletStoveValueError``.
    """
    parsed = URL(base_url(host)).host
    assert parsed is not None  # base_url refuses a URL without a host
    return parsed


class _Collector(asyncio.DatagramProtocol):
    def __init__(self) -> None:
        self.found: dict[str, DiscoveredModule] = {}
        self.first = asyncio.get_running_loop().create_future()

    def datagram_received(self, data: bytes, addr: tuple[str | object, ...]) -> None:
        module_id = parse_discovery_reply(data)
        if module_id is None or module_id in self.found:
            return
        self.found[module_id] = DiscoveredModule(host=str(addr[0]), module_id=module_id)
        if not self.first.done():
            self.first.set_result(None)

    def error_received(self, exc: Exception) -> None:
        if not self.first.done():
            self.first.set_exception(exc)


async def _exchange(
    target: str, port: int, wait: float, *, broadcast: bool, first_only: bool
) -> list[DiscoveredModule]:
    loop = asyncio.get_running_loop()
    try:
        transport, protocol = await loop.create_datagram_endpoint(
            _Collector, local_addr=("0.0.0.0", 0), allow_broadcast=broadcast
        )
    except OSError as err:
        raise PelletStoveConnectionError(f"cannot open a UDP socket: {err}") from err
    try:
        transport.sendto(DISCOVERY_MESSAGE, (target, port))
        if first_only:
            try:
                await asyncio.wait_for(asyncio.shield(protocol.first), wait)
            except (TimeoutError, OSError):
                pass
        else:
            await asyncio.sleep(wait)
        if protocol.first.done() and protocol.first.exception() is not None:
            error = protocol.first.exception()
            if not protocol.found:
                raise PelletStoveConnectionError(
                    f"discovery failed: {error}"
                ) from error
        return list(protocol.found.values())
    finally:
        transport.close()


async def async_discover(
    wait: float = DEFAULT_DISCOVERY_WAIT,
    *,
    target: str = _BROADCAST,
    port: int = DISCOVERY_PORT,
) -> list[DiscoveredModule]:
    """Broadcast the discovery datagram and return the modules that answered.

    Listens ``wait`` seconds for answers. ``target`` may be a subnet broadcast
    address (for example ``192.168.1.255``) or a single address.
    """
    return await _exchange(target, port, wait, broadcast=True, first_only=False)


async def async_get_module_id(
    host: str,
    wait: float = DEFAULT_DISCOVERY_WAIT,
    *,
    port: int = DISCOVERY_PORT,
    attempts: int = 2,
) -> str:
    """Ask the module at ``host`` for its ``WINET-…`` identifier.

    ``host`` is the address given to ``PelletStove`` (an HTTP port in it is
    ignored). The datagram is sent ``attempts`` times at most, as UDP may lose
    it. Datagrams that are not discovery answers are ignored. Raises
    ``PelletStoveValueError`` for an invalid host and
    ``PelletStoveConnectionError`` when no answer comes.
    """
    ip = _ip_of(host)
    for _ in range(max(1, attempts)):
        found = await _exchange(ip, port, wait, broadcast=False, first_only=True)
        if found:
            return found[0].module_id
    raise PelletStoveConnectionError(f"no discovery answer from {ip}")


__all__ = [
    "DEFAULT_DISCOVERY_WAIT",
    "DISCOVERY_MESSAGE",
    "DISCOVERY_PORT",
    "DiscoveredModule",
    "async_discover",
    "async_get_module_id",
    "parse_discovery_reply",
]
