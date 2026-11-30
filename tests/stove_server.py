"""A small ram/eep stove served over real HTTP, for transport tests.

Unlike aioresponses, it runs the real aiohttp client stack, so the tests also
cover HTTP framing and connection handling, with any aiohttp version.
"""

import asyncio
import copy
import json
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qsl

from aiohttp import web


@dataclass
class StoveServer:
    """Answers get-registers, set-register and the power toggle like a stove."""

    frames: dict[int, dict[str, list[list[int]]]]
    requests: list[dict[str, str]] = field(default_factory=list)
    bodies: list[str] = field(default_factory=list)
    toggle_body: str = '{"result": true}'
    status: int = 200
    body: str | None = None
    delay: float = 0.0
    # Synthetic /ajax/get-status answer; addresses and network name are fake.
    module_status: dict[str, Any] = field(
        default_factory=lambda: {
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
    )
    in_flight: int = 0
    peak: int = 0
    port: int = 0
    _runner: web.AppRunner | None = None

    @property
    def host(self) -> str:
        return f"127.0.0.1:{self.port}"

    @property
    def power_state(self) -> int:
        return self._register("ram", 33)

    @power_state.setter
    def power_state(self, value: int) -> None:
        self._set_register("ram", 33, value)

    def _rows(self, memory: str, reg_id: int) -> list[list[int]]:
        return [
            row
            for frame in self.frames.values()
            for row in frame.get(memory, [])
            if row[1] == reg_id
        ]

    def _register(self, memory: str, reg_id: int) -> int:
        return self._rows(memory, reg_id)[0][2]

    def _set_register(self, memory: str, reg_id: int, value: int) -> None:
        for row in self._rows(memory, reg_id):
            row[2] = value

    async def _handle(self, request: web.Request) -> web.Response:
        body = await request.text()
        self.bodies.append(body)
        data = dict(parse_qsl(body))
        self.requests.append(data)
        self.in_flight += 1
        self.peak = max(self.peak, self.in_flight)
        try:
            await asyncio.sleep(self.delay)
            if self.status != 200:
                return web.Response(status=self.status)
            if self.body is not None:
                return web.Response(text=self.body, content_type="application/json")
            if request.path == "/ajax/get-status":
                return web.json_response(self.module_status)
            return web.Response(
                text=self._answer(data), content_type="application/json"
            )
        finally:
            self.in_flight -= 1

    def _answer(self, data: dict[str, str]) -> str:
        key = data.get("key")
        if key == "022":
            return self.toggle_body
        if key == "002":
            memory = "ram" if data["memory"] == "0" else "eep"
            self._set_register(memory, int(data["regId"]), int(data["value"]))
            return json.dumps({"result": True})
        return json.dumps(self.frames[int(data["category"])])

    async def start(self) -> None:
        app = web.Application()
        app.router.add_post("/ajax/get-registers", self._handle)
        app.router.add_post("/ajax/set-register", self._handle)
        app.router.add_post("/ajax/get-status", self._handle)
        self._runner = web.AppRunner(app)
        await self._runner.setup()
        site = web.TCPSite(self._runner, "127.0.0.1", 0)
        await site.start()
        server: Any = site._server
        self.port = server.sockets[0].getsockname()[1]

    async def stop(self) -> None:
        if self._runner is not None:
            await self._runner.cleanup()

    @classmethod
    def from_frames(cls, frames: dict[int, Any]) -> "StoveServer":
        return cls(copy.deepcopy(frames))


class ParamsStoveServer(StoveServer):
    """A stove whose module speaks the "params" dialect (module model 1)."""

    @property
    def power_state(self) -> int:
        return self._register("param", 2)

    @power_state.setter
    def power_state(self, value: int) -> None:
        self._set_register("param", 2, value)

    def _rows(self, memory: str, reg_id: int) -> list[list[int]]:
        return [
            row
            for rows in self.frames.values()
            for row in rows  # type: ignore[union-attr]
            if row[0] == reg_id
        ]

    def _register(self, memory: str, reg_id: int) -> int:
        return self._rows(memory, reg_id)[0][1]

    def _set_register(self, memory: str, reg_id: int, value: int) -> None:
        for row in self._rows(memory, reg_id):
            row[1] = value

    def _answer(self, data: dict[str, str]) -> str:
        key = data.get("key")
        if key == "022":
            return self.toggle_body
        if key == "002":
            self._set_register("param", int(data["regId"]), int(data["value"]))
            return json.dumps({"result": True})
        category = int(data["category"])
        return json.dumps(
            {
                "params": self.frames[category],
                "cat": category,
                "signal": 4,
                "bk": 0,
                "authLevel": 0,
                "model": 1,
                "name": "NO NAME",
            }
        )


# Synthetic values in the shape answered by a module model 1, firmware 0.42.
PARAMS_FRAMES = {
    2: [[0, 39], [1, 0], [2, 0], [3, 0], [50, 41], [51, 2], [242, 0]],
    11: [[52, 1], [53, 0], [54, 8], [55, 10], [56, 1], [57, 1], [58, 1], [242, 0]],
}
