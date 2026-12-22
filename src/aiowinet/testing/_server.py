"""The HTTP and discovery server common to the fake modules."""

import asyncio
import copy
import json
from collections.abc import Awaitable, Callable
from typing import Any, ClassVar, Self
from urllib.parse import parse_qsl

from aiohttp import web

from ..const import (
    API_KEY_GET_REGISTERS,
    API_KEY_GET_SETTINGS,
    API_KEY_SET_REGISTER,
    API_KEY_TOGGLE_POWER,
    PATH_GET_REGISTERS,
    PATH_GET_STATUS,
    PATH_SET_REGISTER,
)
from .synthetic import MODULE_STATUS


class FakeStove:
    """Common part of the fake modules: HTTP server, faults and bookkeeping.

    Attributes a test may set:

    - ``toggle_body``: answer to the power toggle (``key=022``).
    - ``status``: HTTP status of every answer (200 by default).
    - ``body``: fixed body for every answer, instead of the computed one.
    - ``delay``: seconds before each answer.
    - ``trailing_data``: text appended after every JSON body, as some modules
      append the start of another HTTP response.
    - ``wrong_category``: answer every register read for another category.
    - ``module_status``: answer to ``/ajax/get-status``.
    - ``settings``: answer to ``key=019`` (module settings); ``None`` answers
      ``{"result": false}``, as firmware 0.42 does.
    - ``api_answers``: answers of the REST ``GET /api/...`` endpoints, by path
      (such as ``/api/global``); a missing path answers ``{"result": false}``,
      as firmware 0.42 does.
    - ``invalid_http``: raw bytes sent instead of an HTTP answer, by path; the
      connection is then closed.
    - ``frames``: the register rows served, by category; ``set_register`` changes
      a value in every category that holds it.
    - ``module_id``: identifier given in the UDP discovery answer, sent from
      ``discovery_port`` on 127.0.0.1; ``discovery_answers = False`` makes the
      fake ignore discovery.
    - ``toggle_refused_in``: status codes in which the power toggle is refused
      (``{"result": false}``).
    - ``close_delimited``: answer as the real modules do, without
      ``Content-Length``, the end of the body being the end of the connection
      (default); ``False`` sends ordinary aiohttp answers.
    - ``responder``: an async callable ``(request, fields)`` called first for
      every request; it may wait, change the fake, return its own response,
      or call ``drop(request)`` to close the connection without answering.
      Returning ``None`` lets the fake answer as usual.

    Attributes a test may read: ``requests`` (decoded form fields), ``bodies``
    (raw request bodies), ``paths`` (``(method, path)`` of every request),
    ``timings`` (``(key, received, answered)`` in event loop time),
    ``in_flight`` and ``peak`` (concurrent requests).
    """

    # Memories this module's registers live in, the default of ``set_register``
    # first.
    memories: ClassVar[tuple[str, ...]] = ()
    # Where a register row holds its value.
    _value_index: ClassVar[int] = 1

    def __init__(self, frames: Any) -> None:
        self.frames = copy.deepcopy(frames)
        self.requests: list[dict[str, str]] = []
        self.bodies: list[str] = []
        self.toggle_body = '{"result": true}'
        self.toggle_refused_in: frozenset[int] = frozenset()
        self.close_delimited = True
        self.status = 200
        self.body: str | None = None
        self.delay = 0.0
        self.trailing_data = ""
        self.wrong_category = False
        self.module_status: dict[str, Any] = dict(MODULE_STATUS)
        self.settings: dict[str, Any] | None = None
        self.api_answers: dict[str, Any] = {}
        self.invalid_http: dict[str, bytes] = {}
        self.paths: list[tuple[str, str]] = []
        self.module_id = "WINET-0000F00D"
        self.discovery_answers = True
        self.discovery_port = 0
        self._udp: asyncio.DatagramTransport | None = None
        self.responder: (
            Callable[[web.Request, dict[str, str]], Awaitable[web.Response | None]]
            | None
        ) = None
        self.timings: list[tuple[str, float, float]] = []
        self.in_flight = 0
        self.peak = 0
        self.port = 0
        self._frozen: Any = None
        self._runner: web.AppRunner | None = None

    @property
    def host(self) -> str:
        """``host:port`` to give to ``PelletStove``."""
        return f"127.0.0.1:{self.port}"

    @staticmethod
    def drop(request: web.Request) -> web.Response:
        """Close the connection without answering (for ``responder``)."""
        if request.transport is not None:
            request.transport.close()
        return web.Response()

    def freeze(self) -> None:
        """Keep answering the current values, as a module serving stale data."""
        self._frozen = copy.deepcopy(self.frames)

    def unfreeze(self) -> None:
        self._frozen = None

    @property
    def power_state(self) -> int:
        raise NotImplementedError

    @power_state.setter
    def power_state(self, value: int) -> None:
        raise NotImplementedError

    def set_register(self, reg_id: int, value: int, memory: str | None = None) -> None:
        """Change a register, in every category that holds it.

        ``memory`` tells registers of the same number apart (``"ram"`` or
        ``"eep"``). ``ValueError`` for a memory or a register this module does
        not serve: nothing would change.
        """
        memory = self.memories[0] if memory is None else memory
        if memory not in self.memories:
            raise ValueError(f"No {memory!r} memory here: {', '.join(self.memories)}")
        if not self._set_rows(memory, reg_id, value):
            raise ValueError(f"This fake module does not serve {memory} {reg_id}")

    def registers_answer(self, category: int) -> dict[str, Any]:
        """The decoded answer to a read of this category (``key=020``)."""
        frames = self._frozen if self._frozen is not None else self.frames
        return self._registers_answer(frames, category)

    def _set_rows(self, memory: str, reg_id: int, value: int) -> bool:
        """Change every row of a register; False when there is none."""
        rows = self._rows(memory, reg_id)
        for row in rows:
            row[self._value_index] = value
        return bool(rows)

    def _rows(self, memory: str, reg_id: int) -> list[list[int]]:
        raise NotImplementedError

    def _registers_answer(self, frames: Any, category: int) -> dict[str, Any]:
        raise NotImplementedError

    def _write(self, data: dict[str, str]) -> bool:
        """Change the register; False when this module does not serve it."""
        raise NotImplementedError

    async def _handle(self, request: web.Request) -> web.Response:
        loop = asyncio.get_running_loop()
        received = loop.time()
        body = await request.text()
        self.bodies.append(body)
        self.paths.append((request.method, request.path))
        data = dict(parse_qsl(body))
        self.requests.append(data)
        self.in_flight += 1
        self.peak = max(self.peak, self.in_flight)
        try:
            await asyncio.sleep(self.delay)
            if self.responder is not None:
                custom = await self.responder(request, data)
                if custom is not None:
                    return custom
            if request.path in self.invalid_http:
                if request.transport is not None:
                    request.transport.write(self.invalid_http[request.path])
                return self.drop(request)
            if self.status != 200:
                return web.Response(status=self.status)
            if self.body is not None:
                text = self.body
            elif request.path == PATH_GET_STATUS:
                text = json.dumps(self.module_status)
            elif request.path.startswith("/api/"):
                text = json.dumps(self.api_answers.get(request.path, {"result": False}))
            else:
                text = self._answer(data)
            text += self.trailing_data
            if self.close_delimited and request.transport is not None:
                request.transport.write(
                    b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n\r\n"
                    + text.encode()
                )
                return self.drop(request)
            return web.Response(text=text, content_type="application/json")
        finally:
            self.in_flight -= 1
            self.timings.append((data.get("key", ""), received, loop.time()))

    def _answer(self, data: dict[str, str]) -> str:
        key = data.get("key")
        if key == API_KEY_TOGGLE_POWER:
            if self.toggle_refused_in and self.power_state in self.toggle_refused_in:
                return json.dumps({"result": False})
            return self.toggle_body
        if key == API_KEY_GET_SETTINGS:
            return json.dumps(
                {"result": False} if self.settings is None else self.settings
            )
        if key == API_KEY_SET_REGISTER:
            return json.dumps({"result": self._write(data)})
        if key != API_KEY_GET_REGISTERS or "category" not in data:
            return json.dumps({"result": False})
        category = int(data["category"])
        if self.wrong_category:
            category = next((cat for cat in self.frames if cat != category), category)
        return json.dumps(self.registers_answer(category))

    async def start(self) -> None:
        app = web.Application()
        for path in (PATH_GET_REGISTERS, PATH_SET_REGISTER, PATH_GET_STATUS):
            app.router.add_post(path, self._handle)
        app.router.add_get("/api/{tail:.*}", self._handle)
        self._runner = web.AppRunner(app)
        await self._runner.setup()
        site = web.TCPSite(self._runner, "127.0.0.1", 0)
        await site.start()
        server: Any = site._server
        self.port = server.sockets[0].getsockname()[1]
        loop = asyncio.get_running_loop()
        self._udp, _ = await loop.create_datagram_endpoint(
            lambda: _DiscoveryResponder(self), local_addr=("127.0.0.1", 0)
        )
        self.discovery_port = self._udp.get_extra_info("sockname")[1]

    async def stop(self) -> None:
        if self._udp is not None:
            self._udp.close()
            self._udp = None
        if self._runner is not None:
            await self._runner.cleanup()
            self._runner = None

    async def __aenter__(self) -> Self:
        await self.start()
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.stop()


class _DiscoveryResponder(asyncio.DatagramProtocol):
    """Answers ``###discover`` like a module, for ``FakeStove``."""

    def __init__(self, fake: FakeStove) -> None:
        self.fake = fake
        self.transport: asyncio.DatagramTransport | None = None

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = transport  # type: ignore[assignment]

    def datagram_received(self, data: bytes, addr: tuple[Any, ...]) -> None:
        if data.strip() != b"###discover" or not self.fake.discovery_answers:
            return
        if self.transport is not None:
            answer = f'WiNET 127.0.0.1 "{self.fake.module_id}"'
            self.transport.sendto(answer.encode("ascii"), addr)
