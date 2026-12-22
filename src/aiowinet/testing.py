"""Fake WiNET stove modules served over real HTTP, for tests.

Unlike HTTP mocks, a fake module runs the real aiohttp client stack, so tests
also cover HTTP framing, connection handling and concurrency, with any aiohttp
version. It reproduces quirks seen on real modules: stray data after the JSON
body, an answer for another category than the one asked for, stale values,
slow answers, HTTP errors and rejected requests.

Usage::

    async with FakeParamsStove() as fake:
        async with PelletStove(fake.host) as stove:
            fake.power_state = 4
            state = await stove.async_get_state()
        assert fake.peak == 1  # never two requests at a time

Commands change registers only through ``set-register``; the power toggle is
acknowledged but changes nothing by itself, as on a real module where the new
status appears a minute or more later: tests set ``power_state`` themselves.
"""

import asyncio
import copy
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal, Self
from urllib.parse import parse_qsl

from aiohttp import web

from .const import (
    API_KEY_GET_REGISTERS,
    API_KEY_GET_SETTINGS,
    API_KEY_SET_REGISTER,
    API_KEY_TOGGLE_POWER,
    PATH_GET_REGISTERS,
    PATH_GET_STATUS,
    PATH_SET_REGISTER,
)

# Synthetic /ajax/get-status answer; the address and network name are fake.
MODULE_STATUS: dict[str, Any] = {
    "status": 5,
    "fwUpdate": False,
    "apConnected": 0,
    "currentIp": "192.0.2.10",
    "network": "example-network",
    "signal": 4,
    "rssi": -52,
    "fwVer": "0.42",
    "boot": 2,
}

# Synthetic register values in the shape of a module model 1, firmware 0.42.
PARAMS_FRAMES: dict[int, list[list[int]]] = {
    2: [[0, 39], [1, 0], [2, 0], [3, 0], [50, 41], [51, 2], [242, 0]],
    11: [[52, 1], [53, 0], [54, 8], [55, 10], [56, 1], [57, 1], [58, 1], [242, 0]],
}

# Category 2 of a module model 0 with firmware 0.79 (customisation code 65535),
# as captured by notarobot63/thermorossi-ha (MIT) on a Thermorossi stove: the
# stove is off, room 23 C (46 x tempDiv 0.5), set point 23 C (setTempDiv 1).
# Other categories of such a module were not captured.
PARAMS_079_FRAMES: dict[int, list[list[int]]] = {
    2: [
        [0, 46],
        [2, 0],
        [3, 0],
        [4, 4],
        [50, 23],
        [51, 3],
        [59, 7],
        [60, 22],
        [61, 2],
        [62, 8],
        [63, 17],
        [64, 38],
        [300, 1],
        [301, 128],
        [302, 0],
        [303, 0],
    ],
}

# The other fields of that answer (the module name and network were removed).
PARAMS_079_FIELDS: dict[str, Any] = {
    "logTemp": 230,
    "tempDiv": 0.5,
    "setTempDiv": 1,
    "numPower": 5,
    "mode": 0,
    "modeThreeshold": 0,
    "tStart": 22,
    "tStop": 24,
    "isOld": False,
    "custom": 65535,
    "tsense": {"show": 0, "list": []},
    "inetTime": [2026, 11, 8, 15, 57, 0, 0, 7],
}

# key=019 answer of the same module, in the same capture (published in
# notarobot63/thermorossi-ha issue 4; module name removed). Firmware 0.42 and
# 0.43 answer {"result": false}.
SETTINGS_079: dict[str, Any] = {
    "key": "019",
    "fwUpdate": False,
    "tempDiv": 0.5,
    "setTempDiv": 1,
    "numPower": 5,
    "mode": 3,
    "modeThreeshold": 0,
    "model": 0,
    "localWeb": 1,
    "uart": [1200, 2],
    "isForcedOld": False,
    "isOld": False,
    "custom": 65535,
    "tStart": 22,
    "tStop": 24,
    "weekDay": 7,
    **{
        day: [8, 12, 150, 156, 52, 68, 68, 95]
        for day in ("mon", "tue", "wed", "thu", "fri")
    },
    "sat": [8, 12, 150, 164, 52, 68, 68, 95],
    "sun": [8, 12, 150, 164, 52, 68, 68, 95],
}

# Categories 1 and 2 of a module model 5 ("AIR") with firmware 0.17, from
# diagnostics published in notarobot63/thermorossi-ha issue 5 (module name and
# network removed): stove off, room 22 C (44 x 0.5), set point 21 C.
PARAMS_017_FRAMES: dict[int, list[list[int]]] = {
    1: [[0, 44], [2, 0], [199, 0]],
    2: [[0, 44], [2, 0], [3, 0], [50, 21], [51, 2], [199, 0]],
}
PARAMS_017_FIELDS: dict[str, Any] = {
    "tsense": {"show": 0, "list": []},
    "mode": 0,
    "tStart": 19,
    "tStop": 21,
    "stoveName": "AIR",
    "inetTime": [2026, 12, 5, 11, 4, 0, 0, 6],
}
# key=019 answer of the same module, without scales (day schedules left out).
SETTINGS_017: dict[str, Any] = {
    "fwUpdate": False,
    "mode": 0,
    "model": 5,
    "localWeb": 1,
    "uart": [1200, 2],
    "authLevel": 0,
    "tStart": 19,
    "tStop": 21,
    "weekDay": 0,
}

# Category 2 of Ravelli boards (firmware 0.51), from answers published by
# Greite/ha-ravelli-smart-wifi (MIT) and its users: module model (the board
# code), register rows and the other fields of the answer (module names and
# network fields removed). AIR-RDS: tests/fixtures/air_rds.json, stove off;
# KTR-AIR: issue 9 (Ravelli Olympia), off; KTR-AIR BLDC: issue 1 (Ravelli
# Flexi 7), off, and issue 10 (Flexi 9), flame present; KTR-HYDRO: issue 2,
# off, water 20 C (40 x 0.5), room 19 C, water set point 70, MAX (51 = 1).
RAVELLI_BOARDS: dict[str, tuple[int, dict[int, list[list[int]]], dict[str, Any]]] = {
    "air_rds": (
        7,
        {2: [[0, 44], [2, 0], [3, 0], [4, 0], [5, 0], [37, 0], [50, 22], [51, 1]]},
        {
            "localWeb": 1,
            "authLevel": 0,
            "signal": 3,
            "flame": 255,
            "chrono": 0,
            "alr": "",
            "netatmo": [False, False, "", 0, 0],
            "tsense": {"show": 0, "list": []},
            "inetTime": [2026, 9, 29, 2, 18, 52],
        },
    ),
    "ktr_air": (
        5,
        {
            2: [
                [0, 0],
                [2, 0],
                [3, 0],
                [5, 0],
                [6, 15],
                [7, 91],
                [8, 0],
                [9, 2],
                [10, 212],
                [37, 0],
                [50, 22],
                [51, 2],
                [175, 0],
            ]
        },
        {
            "localWeb": 1,
            "authLevel": 0,
            "signal": 2,
            "flame": 1,
            "chrono": 0,
            "alr": "",
        },
    ),
    "ktr_air_bldc": (
        8,
        {
            2: [
                [0, 0],
                [2, 0],
                [3, 0],
                [5, 0],
                [6, 0],
                [7, 26],
                [8, 0],
                [9, 0],
                [10, 22],
                [37, 0],
                [50, 19],
                [51, 4],
                [175, 31],
            ]
        },
        {
            "localWeb": 1,
            "authLevel": 0,
            "signal": 2,
            "flame": 1,
            "chrono": 0,
            "alr": "",
            "inetTime": [2026, 10, 11, 0, 18, 42],
        },
    ),
    "ktr_hydro": (
        6,
        {
            2: [
                [0, 0],
                [1, 40],
                [2, 0],
                [3, 0],
                [5, 0],
                [6, 19],
                [7, 21],
                [8, 0],
                [9, 19],
                [10, 184],
                [37, 1],
                [46, 2],
                [49, 70],
                [50, 21],
                [51, 1],
                [69, 5],
                [70, 5],
            ]
        },
        {
            "localWeb": 1,
            "authLevel": 0,
            "signal": 3,
            "flame": 1,
            "chrono": 1,
            "alr": "",
        },
    ),
}
# Category 2 of the KTR-AIR BLDC of issue 10, flame present (status 4).
RAVELLI_KTR_AIR_BLDC_RUNNING: list[list[int]] = [
    [0, 0],
    [2, 4],
    [3, 0],
    [5, 142],
    [6, 17],
    [7, 139],
    [8, 1],
    [9, 0],
    [10, 100],
    [37, 0],
    [50, 20],
    [51, 4],
    [175, 4],
]

# Synthetic Thermorossi registers ([index, value]): working (3, with the
# automatic-mode bit 2048 set), set point 21 C, room 20.5 C, power 3, fan 4,
# flue 120 C, pellets OK, no alarm. Category 2 is the (empty) weekly schedule.
REGISTERS_FRAMES: dict[int, list[list[int]]] = {
    1: [
        [6, 2051],
        [7, 0],
        [8, 0],
        [9, 0],
        [10, 0],
        [12, 3],
        [13, 4],
        [15, 156],
        [16, 154],
        [21, 120],
        [22, 2 * 2048 + 14 * 64 + 30],
    ],
    2: [[reg, 0] for reg in range(24, 66)],
}

# Synthetic RAM/EEPROM rows: [memory (0 ram, 1 eep), address, value, category].
RAM_EEP_FRAMES: dict[int, dict[str, list[list[int]]]] = {
    2: {
        "ram": [
            [0, 1, 43, 0],
            [0, 2, 88, 0],
            [0, 33, 4, 0],
            [0, 52, 3, 0],
            [0, 55, 61, 0],
        ],
        "eep": [[1, 125, 23, 0], [1, 127, 3, 0]],
    },
    5: {
        "ram": [],
        "eep": [
            [1, 224, 2, 0],
            [1, 234, 52, 0],
            [1, 235, 18, 0],
            [1, 236, 10, 0],
            [1, 237, 1, 0],
            [1, 238, 254, 0],
            [1, 239, 2, 0],
        ],
    },
    11: {
        "ram": [],
        "eep": [[1, 77, 1, 0], [1, 78, 0, 0], [1, 80, 1, 0], [1, 126, 98, 0]],
    },
}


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
    - ``module_id``: identifier given in the UDP discovery answer, sent from
      ``discovery_port`` on 127.0.0.1; ``discovery_answers = False`` makes the
      fake ignore discovery.
    - ``responder``: an async callable ``(request, fields)`` called first for
      every request; it may wait, change the fake, return its own response,
      or call ``drop(request)`` to close the connection without answering.
      Returning ``None`` lets the fake answer as usual.

    Attributes a test may read: ``requests`` (decoded form fields), ``bodies``
    (raw request bodies), ``paths`` (``(method, path)`` of every request),
    ``timings`` (``(key, received, answered)`` in event loop time),
    ``in_flight`` and ``peak`` (concurrent requests).
    """

    def __init__(self, frames: Any) -> None:
        self.frames = copy.deepcopy(frames)
        self.requests: list[dict[str, str]] = []
        self.bodies: list[str] = []
        self.toggle_body = '{"result": true}'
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

    def set_register(self, reg_id: int, value: int, memory: str = "eep") -> None:
        raise NotImplementedError

    def _registers_answer(self, frames: Any, category: int) -> dict[str, Any]:
        raise NotImplementedError

    def _write(self, data: dict[str, str]) -> None:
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
            return web.Response(
                text=text + self.trailing_data, content_type="application/json"
            )
        finally:
            self.in_flight -= 1
            self.timings.append((data.get("key", ""), received, loop.time()))

    def _answer(self, data: dict[str, str]) -> str:
        key = data.get("key")
        if key == API_KEY_TOGGLE_POWER:
            return self.toggle_body
        if key == API_KEY_GET_SETTINGS:
            return json.dumps(
                {"result": False} if self.settings is None else self.settings
            )
        if key == API_KEY_SET_REGISTER:
            self._write(data)
            return json.dumps({"result": True})
        if key != API_KEY_GET_REGISTERS or "category" not in data:
            return json.dumps({"result": False})
        category = int(data["category"])
        frames = self._frozen if self._frozen is not None else self.frames
        if self.wrong_category:
            category = next((cat for cat in frames if cat != category), category)
        return json.dumps(self._registers_answer(frames, category))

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


class FakeRamEepStove(FakeStove):
    """A module answering in the RAM/EEPROM dialect."""

    def __init__(self, frames: dict[int, dict[str, list[list[int]]]] | None = None):
        super().__init__(RAM_EEP_FRAMES if frames is None else frames)

    def _rows(self, memory: str, reg_id: int) -> list[list[int]]:
        return [
            row
            for frame in self.frames.values()
            for row in frame.get(memory, [])
            if row[1] == reg_id
        ]

    @property
    def power_state(self) -> int:
        return self._rows("ram", 33)[0][2]

    @power_state.setter
    def power_state(self, value: int) -> None:
        self.set_register(33, value, memory="ram")

    def set_register(self, reg_id: int, value: int, memory: str = "eep") -> None:
        for row in self._rows(memory, reg_id):
            row[2] = value

    def _registers_answer(self, frames: Any, category: int) -> dict[str, Any]:
        return dict(frames.get(category, {"ram": [], "eep": []}))

    def _write(self, data: dict[str, str]) -> None:
        memory = "ram" if data["memory"] == "0" else "eep"
        self.set_register(int(data["regId"]), int(data["value"]), memory=memory)


# Category 2 answer of a Bestove module (model 3, customisation code 731),
# published in renebigot/homebridge-plugin-bestove-winet and
# cesar7delta/homebridge-bestove (Apache-2.0), bestove_api.md: running, room
# 17.5 C (35 x 0.5), flue 108 C (78 + 30), water 20 C, set point 18 C, power 3.
# The fourth column is the category (2), where other modules send 0.
BESTOVE_FRAMES: dict[int, dict[str, list[list[int]]]] = {
    2: {
        "eep": [[1, 125, 18, 2], [1, 127, 3, 2]],
        "ram": [
            [0, 1, 35, 2],
            [0, 2, 78, 2],
            [0, 3, 20, 2],
            [0, 33, 4, 2],
            [0, 51, 0, 2],
            [0, 52, 1, 2],
            [0, 55, 105, 2],
        ],
    },
}
BESTOVE_FIELDS: dict[str, Any] = {
    "localWeb": True,
    "bk": 8,
    "authLevel": 0,
    "model": 3,
    "ccode": "731",
}


class FakeBestoveStove(FakeRamEepStove):
    """A Bestove module ("ram/eep", model 3, ``ccode`` 731).

    Category 2 is the published answer (``BESTOVE_FRAMES``); the other
    categories answer empty, since none was published.
    """

    def __init__(self, frames: dict[int, dict[str, list[list[int]]]] | None = None):
        super().__init__(copy.deepcopy(BESTOVE_FRAMES) if frames is None else frames)
        self.answer_fields = copy.deepcopy(BESTOVE_FIELDS)

    def _registers_answer(self, frames: Any, category: int) -> dict[str, Any]:
        return {**self.answer_fields, **super()._registers_answer(frames, category)}


class FakeParamsStove(FakeStove):
    """A module answering in the "params" dialect (module model 1)."""

    def __init__(self, frames: dict[int, list[list[int]]] | None = None):
        super().__init__(PARAMS_FRAMES if frames is None else frames)
        # Module model sent with every register answer.
        self.model = 1
        # Extra fields of every register answer, such as the scales firmware
        # 0.79 sends ({"tempDiv": 0.5, "setTempDiv": 0.5, "numPower": 5}).
        self.answer_fields: dict[str, Any] = {}

    def _rows(self, reg_id: int) -> list[list[int]]:
        return [
            row for rows in self.frames.values() for row in rows if row[0] == reg_id
        ]

    @property
    def power_state(self) -> int:
        return self._rows(2)[0][1]

    @power_state.setter
    def power_state(self, value: int) -> None:
        self.set_register(2, value)

    def set_register(self, reg_id: int, value: int, memory: str = "param") -> None:
        for row in self._rows(reg_id):
            row[1] = value

    def _registers_answer(self, frames: Any, category: int) -> dict[str, Any]:
        return {
            "params": frames.get(category, []),
            "cat": category,
            "signal": 4,
            "bk": 0,
            "authLevel": 0,
            "model": self.model,
            "name": "NO NAME",
            **self.answer_fields,
        }

    def _write(self, data: dict[str, str]) -> None:
        self.set_register(int(data["regId"]), int(data["value"]))


class FakeParams079Stove(FakeParamsStove):
    """A module model 0 with firmware 0.79, answering in the "params" dialect.

    Category 2, its extra fields and the module settings (``key=019``) come
    from one capture (``PARAMS_079_FRAMES``, ``SETTINGS_079``). Other
    categories answer an empty list until a real module shows what they hold.
    """

    def __init__(self, frames: dict[int, list[list[int]]] | None = None):
        super().__init__(PARAMS_079_FRAMES if frames is None else frames)
        self.model = 0
        self.answer_fields = copy.deepcopy(PARAMS_079_FIELDS)
        self.settings = copy.deepcopy(SETTINGS_079)
        self.module_status["fwVer"] = "0.79"


class FakeParams017Stove(FakeParamsStove):
    """A module model 5 ("AIR") with firmware 0.17 ("params", no ``bk``).

    Categories 1 and 2 and the module settings come from published
    diagnostics (``PARAMS_017_FRAMES``, ``SETTINGS_017``).
    """

    def __init__(self, frames: dict[int, list[list[int]]] | None = None):
        super().__init__(PARAMS_017_FRAMES if frames is None else frames)
        self.model = 5
        self.answer_fields = copy.deepcopy(PARAMS_017_FIELDS)
        self.settings = copy.deepcopy(SETTINGS_017)
        self.module_status["fwVer"] = "0.17"

    def _registers_answer(self, frames: Any, category: int) -> dict[str, Any]:
        answer = super()._registers_answer(frames, category)
        del answer["bk"]
        return answer


class FakeRavelliStove(FakeParamsStove):
    """A Ravelli module with firmware 0.51 ("params" dialect, no ``bk`` field).

    ``board`` is a key of ``RAVELLI_BOARDS``: ``"air_rds"``, ``"ktr_air"``,
    ``"ktr_air_bldc"`` or ``"ktr_hydro"``. Category 2 comes from a published
    answer; other categories answer an empty list.
    """

    def __init__(self, board: str = "air_rds"):
        model, frames, fields = RAVELLI_BOARDS[board]
        super().__init__(frames)
        self.model = model
        self.answer_fields = copy.deepcopy(fields)
        self.settings = {"fwUpdate": False, "localWeb": 1, "model": model}
        self.module_status["fwVer"] = "0.51"
        self.module_status["board"] = [model, 0, 0, 0]

    def _registers_answer(self, frames: Any, category: int) -> dict[str, Any]:
        answer = super()._registers_answer(frames, category)
        del answer["bk"]
        return answer


class FakeRegistersStove(FakeStove):
    """A module answering in the "registers" dialect (Thermorossi boards).

    The register map comes from other projects, not from a real stove seen
    through this library: see ``aiowinet.profiles.thermorossi``. As on a real
    module with firmware 0.73 (notarobot63/thermorossi-ha, issue 6), the
    module settings are refused and the REST endpoints answer invalid HTTP;
    the bytes sent here are made up.
    """

    def __init__(self, frames: dict[int, list[list[int]]] | None = None):
        super().__init__(REGISTERS_FRAMES if frames is None else frames)
        self.module_status["fwVer"] = "0.73"
        self.invalid_http = {
            "/api/global": b"not found\r\n\r\n",
            "/api/id": b"not found\r\n\r\n",
        }

    def _rows(self, reg_id: int) -> list[list[int]]:
        return [
            row for rows in self.frames.values() for row in rows if row[0] == reg_id
        ]

    @property
    def power_state(self) -> int:
        """Status code (low byte of register 6); the high bits are kept."""
        return self._rows(6)[0][1] & 0xFF

    @power_state.setter
    def power_state(self, value: int) -> None:
        for row in self._rows(6):
            row[1] = (row[1] & ~0xFF) | value

    def set_register(self, reg_id: int, value: int, memory: str = "register") -> None:
        for row in self._rows(reg_id):
            row[1] = value

    def _registers_answer(self, frames: Any, category: int) -> dict[str, Any]:
        return {"registers": frames.get(category, [])}

    def _write(self, data: dict[str, str]) -> None:
        self.set_register(int(data["regId"]), int(data["value"]))


@dataclass(frozen=True)
class FakeModule:
    """The fake module that answers like the board of one profile.

    ``frames`` says where its register answers come from: ``"published"``
    when they are an answer of a real module, published by its owner or
    another project (names and network fields removed), ``"synthetic"`` when
    they were written by hand in the shape of the dialect.
    """

    cls: type[FakeStove]
    args: tuple[str, ...]
    frames: Literal["published", "synthetic"]

    @property
    def label(self) -> str:
        """How to build it, as Python: ``FakeRavelliStove("air_rds")``."""
        args = ", ".join(f'"{arg}"' for arg in self.args)
        return f"{self.cls.__name__}({args})"

    def build(self) -> FakeStove:
        """A new fake module (not started)."""
        factory: Callable[..., FakeStove] = self.cls
        return factory(*self.args)


# The fake module of each profile, by profile name. A profile missing here has
# none (the read-only fallback for unknown boards).
FAKE_MODULES: dict[str, FakeModule] = {
    "params_model1": FakeModule(FakeParamsStove, (), "synthetic"),
    "params_model0": FakeModule(FakeParams079Stove, (), "published"),
    "params_model5_air": FakeModule(FakeParams017Stove, (), "published"),
    "params_ravelli_air_rds": FakeModule(FakeRavelliStove, ("air_rds",), "published"),
    "params_ravelli_ktr_air": FakeModule(FakeRavelliStove, ("ktr_air",), "published"),
    "params_ravelli_ktr_air_bldc": FakeModule(
        FakeRavelliStove, ("ktr_air_bldc",), "published"
    ),
    "params_ravelli_ktr_hydro": FakeModule(
        FakeRavelliStove, ("ktr_hydro",), "published"
    ),
    "thermorossi": FakeModule(FakeRegistersStove, (), "synthetic"),
    "ram_eep_micronova": FakeModule(FakeRamEepStove, (), "synthetic"),
    "ram_eep_bestove": FakeModule(FakeBestoveStove, (), "published"),
}
