"""Async HTTP client for the register protocol."""

import asyncio
import json
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from types import TracebackType
from typing import Literal, Self

import aiohttp
from yarl import URL

from . import registers as r
from ._profile import PowerSwitch, Profile
from .const import (
    API_KEY_GET_REGISTERS,
    API_KEY_SET_REGISTER,
    API_KEY_TOGGLE_POWER,
    PATH_GET_STATUS,
)
from .dialects import DIALECTS, PLANNED_DIALECTS, PROFILES, Dialect, RegisterKey
from .exceptions import (
    PelletStoveConnectionError,
    PelletStovePowerOutcomeUnknownError,
    PelletStoveRejectedError,
    PelletStoveResponseError,
    PelletStoveUnsupportedDialectError,
    PelletStoveUnsupportedError,
    PelletStoveValueError,
)
from .models import (
    BLOCKED_ACTIVITIES,
    Activity,
    FanRegulation,
    ModuleInfo,
    PowerCommandOutcome,
    PowerResult,
    StoveState,
    StoveStatus,
)

_LOGGER = logging.getLogger(__name__)
_READ_GAP = 0.1
_WRITE_GAP = 0.15
_JSON_DECODER = json.JSONDecoder()
# Category read first to recognise the dialect: every dialect serves it.
_DETECTION_CATEGORY = 2
# Activities that confirm a pending power command (a shutdown always ends with
# final cleaning, then off). An alarm ends an on or off attempt either way.
_CONFIRMS_ON = frozenset({Activity.STARTING, Activity.ON})
_CONFIRMS_OFF = frozenset({Activity.SHUTTING_DOWN, Activity.OFF})


@dataclass(frozen=True, slots=True)
class _PendingPower:
    """A power command sent to the stove and not confirmed by a read yet."""

    on: bool
    since: float
    confirms: frozenset[Activity]


DEFAULT_POWER_GUARD = 900.0


def _parse_json(text: str) -> object:
    """Decode the first JSON value of a response body, ignoring trailing data.

    Some WiNET modules append stray bytes after the JSON document, such as the
    start of another HTTP response (seen on firmware 0.42 after a toggle).
    """
    stripped = text.lstrip()
    payload, end = _JSON_DECODER.raw_decode(stripped)
    if stripped[end:].strip():
        _LOGGER.debug(
            "Ignored %d characters after the JSON response body", len(stripped) - end
        )
    return payload


class PelletStove:
    """A stove client; injected sessions remain owned by their caller."""

    def __init__(
        self,
        host: str,
        *,
        session: aiohttp.ClientSession | None = None,
        timeout: float = 5.0,
        dialect: str | None = None,
        profile: str | Profile | None = None,
        power_guard: float = DEFAULT_POWER_GUARD,
    ) -> None:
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
            raise PelletStoveValueError("Invalid stove host") from err
        self._base_url = str(url).rstrip("/")
        self._session = session
        self._owns_session = session is None
        self._timeout = aiohttp.ClientTimeout(total=timeout)
        self._dialect: Dialect | None = None
        self._profile: Profile | None = None
        # A profile passed by the caller is kept; otherwise one is chosen from
        # the first register answer, even when the dialect is forced.
        self._profile_chosen = profile is not None
        if isinstance(profile, str):
            if profile not in PROFILES:
                raise PelletStoveValueError(f"Unknown profile: {profile}")
            profile = PROFILES[profile]
        if profile is not None:
            if dialect is not None and dialect != profile.dialect:
                raise PelletStoveValueError(
                    f"Profile {profile.name} is for the {profile.dialect} dialect"
                )
            dialect = profile.dialect
            self._profile = profile
        if dialect is not None:
            if dialect not in DIALECTS:
                raise PelletStoveValueError(f"Unsupported dialect: {dialect}")
            self._dialect = DIALECTS[dialect]
            # Until the first answer, a forced dialect shows its default
            # (first) profile; the answer may replace it.
            self._profile = self._profile or self._dialect.profiles[0]
            # A dialect with a single profile leaves nothing to choose.
            self._profile_chosen |= len(self._dialect.profiles) == 1
        if not power_guard > 0:
            raise PelletStoveValueError("power_guard must be positive")
        self._power_guard = power_guard
        self._pending_power: _PendingPower | None = None
        self._answer_fields: dict[str, object] = {}
        self._request_lock = asyncio.Lock()
        self._next_request_at = float("-inf")

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.async_close()

    async def async_close(self) -> None:
        """Close only a session created by this client."""
        if self._owns_session and self._session is not None:
            await self._session.close()
            self._session = None

    async def _post_unlocked(
        self, path: str, data: dict[str, str]
    ) -> dict[str, object]:
        loop = asyncio.get_running_loop()
        while (now := loop.time()) < self._next_request_at:
            remaining = self._next_request_at - now
            await asyncio.sleep(remaining)
        if self._session is None:
            self._session = aiohttp.ClientSession()
        try:
            async with self._session.post(
                self._base_url + path,
                data=data,
                timeout=self._timeout,
            ) as response:
                if response.status >= 400:
                    raise PelletStoveResponseError(
                        f"Stove answered HTTP {response.status}"
                    )
                try:
                    payload = _parse_json(await response.text())
                except (ValueError, UnicodeError) as err:
                    raise PelletStoveResponseError("Invalid JSON response") from err
        except (aiohttp.ClientError, TimeoutError) as err:
            raise PelletStoveConnectionError("Stove request failed") from err
        finally:
            gap = (
                _WRITE_GAP
                if data.get("key") in (API_KEY_SET_REGISTER, API_KEY_TOGGLE_POWER)
                else _READ_GAP
            )
            self._next_request_at = loop.time() + gap
        if not isinstance(payload, dict):
            raise PelletStoveResponseError("Invalid stove response")
        if payload.get("result") is False:
            raise PelletStoveRejectedError("Stove rejected the request")
        return payload

    async def _fetch_category_unlocked(self, category: int) -> dict[RegisterKey, int]:
        payload = await self._post_unlocked(
            "/ajax/get-registers",
            {
                "key": API_KEY_GET_REGISTERS,
                "category": str(category),
            },
        )
        dialect = self._dialect or self._detect(payload)
        raw = dialect.parse_registers(payload, category)
        self._answer_fields = {
            key: payload[key] for key in ("model", "name", "signal") if key in payload
        }
        self._dialect = dialect
        if not self._profile_chosen and category == _DETECTION_CATEGORY:
            # Boards are recognised from category 2, whose register list is
            # specific to each board; any other read leaves the choice open.
            self._profile = dialect.select_profile(payload)
            self._profile_chosen = True
            _LOGGER.debug(
                "Stove registers read with the %s profile", self._profile.name
            )
        profile = self._profile
        if profile is None:
            return raw
        reg = profile.power_state
        if (reg.memory, reg.reg_id) in raw:
            code = int(self._decode_register(reg, raw))
            self._observe_power_state(profile.status(code))
        return raw

    @staticmethod
    def _detect(payload: dict[str, object]) -> Dialect:
        for dialect in DIALECTS.values():
            if dialect.matches(payload):
                _LOGGER.debug("Stove answers in the %s dialect", dialect.name)
                return dialect
        for planned in PLANNED_DIALECTS:
            if planned.matches(payload):
                raise PelletStoveUnsupportedDialectError(
                    f"The stove answers in the {planned.name} dialect,"
                    " not supported yet"
                )
        raise PelletStoveUnsupportedDialectError("Unknown stove answer format")

    async def _dialect_unlocked(
        self,
    ) -> tuple[Dialect, Profile, dict[int, dict[RegisterKey, int]]]:
        """Return the dialect and profile, and the category read to find them."""
        if (
            self._dialect is not None
            and self._profile is not None
            and self._profile_chosen
        ):
            return self._dialect, self._profile, {}
        raw = await self._fetch_category_unlocked(_DETECTION_CATEGORY)
        assert self._dialect is not None and self._profile is not None
        return self._dialect, self._profile, {_DETECTION_CATEGORY: raw}

    @property
    def dialect(self) -> str | None:
        """Name of the dialect the stove speaks, or None before the first read."""
        return None if self._dialect is None else self._dialect.name

    @property
    def module_model(self) -> int | None:
        """Module model number sent with the last register answer, if any.

        The module web application names models from it (1 is "L023 - 1").
        """
        model = self._answer_fields.get("model")
        return model if type(model) is int else None

    @property
    def module_name(self) -> str | None:
        """Name of the module sent with the last register answer, if any."""
        name = self._answer_fields.get("name")
        return name if isinstance(name, str) else None

    @property
    def module_signal(self) -> int | None:
        """Wi-Fi level (0 to 4) sent with the last register answer, if any."""
        signal = self._answer_fields.get("signal")
        return signal if type(signal) is int and 0 <= signal <= 4 else None

    @property
    def profile(self) -> Profile | None:
        """Profile the stove is read with, or None before the first read."""
        return self._profile

    def _observe_power_state(self, state: StoveStatus) -> None:
        if self._pending_power is None:
            return
        if state.activity in self._pending_power.confirms:
            self._pending_power = None

    @property
    def pending_power(self) -> bool | None:
        """Requested state of a power command the stove has not confirmed yet."""
        return None if self._pending_power is None else self._pending_power.on

    def clear_pending_power(self) -> None:
        """Forget an unconfirmed power command; check the stove first."""
        self._pending_power = None

    @staticmethod
    def _decode_register(reg: r.Register, raw: dict[RegisterKey, int]) -> r.Value:
        try:
            value = raw[(reg.memory, reg.reg_id)]
            if reg.high_byte_reg_id is not None:
                value = r.combine_bytes(value, raw[(reg.memory, reg.high_byte_reg_id)])
        except KeyError as err:
            raise PelletStoveResponseError(f"Missing register: {reg.name}") from err
        return r.decode(reg, value)

    async def async_read_many(self, regs: Sequence[r.Register]) -> dict[str, r.Value]:
        """Fetch each distinct category once, rejecting incomplete responses."""
        return await self._read_many(regs, {})

    async def _read_many(
        self,
        regs: Sequence[r.Register],
        fetched: dict[int, dict[RegisterKey, int]],
    ) -> dict[str, r.Value]:
        raw: dict[RegisterKey, int] = {}
        for category in dict.fromkeys(reg.category for reg in regs):
            if category in fetched:
                raw.update(fetched[category])
                continue
            async with self._request_lock:
                raw.update(await self._fetch_category_unlocked(category))
        return {reg.name: self._decode_register(reg, raw) for reg in regs}

    async def async_read(self, reg: r.Register) -> r.Value:
        async with self._request_lock:
            return await self._read_unlocked(reg)

    async def _read_unlocked(self, reg: r.Register) -> r.Value:
        return self._decode_register(
            reg, await self._fetch_category_unlocked(reg.category)
        )

    @staticmethod
    def _require_writable(profile: Profile) -> None:
        if not profile.writable:
            raise PelletStoveUnsupportedError(
                f"The {profile.name} profile only reads: the stove board is not"
                " recognised, so nothing is written to it (pass profile= to"
                " choose one)"
            )

    async def _write_unlocked(self, reg: r.Register, value: r.Value) -> r.Value:
        raw = r.encode(reg, value)
        dialect, profile, _ = await self._dialect_unlocked()
        self._require_writable(profile)
        response = await self._post_unlocked(
            "/ajax/set-register", dialect.write_request(reg, raw)
        )
        if response.get("result") is not True:
            raise PelletStoveResponseError("Write was not acknowledged")
        return await self._read_unlocked(reg)

    async def async_write(self, reg: r.Register, value: r.Value) -> r.Value:
        """Write and return the decoded readback."""
        async with self._request_lock:
            return await self._write_unlocked(reg, value)

    def _toggle_request(self, profile: Profile | None) -> dict[str, str]:
        if profile is None:
            return {"key": API_KEY_TOGGLE_POWER}
        if profile.power_toggle_request is None:
            raise PelletStoveUnsupportedError(
                f"The {profile.name} profile has no power toggle"
            )
        return dict(profile.power_toggle_request)

    async def _toggle_unlocked(self) -> bool:
        _, profile, _ = await self._dialect_unlocked()
        self._require_writable(profile)
        response = await self._post_unlocked(
            "/ajax/get-registers", self._toggle_request(profile)
        )
        if response.get("result") is not True:
            raise PelletStoveResponseError("Toggle was not acknowledged")
        return True

    async def async_toggle_power(self) -> bool:
        """Send the raw toggle command; prefer async_set_power for controls.

        The raw toggle bypasses every guard of ``async_set_power``.
        """
        async with self._request_lock:
            return await self._toggle_unlocked()

    async def async_set_power(self, on: bool) -> PowerCommandOutcome:
        """Turn the stove on or off when needed, judged from a read under the lock.

        Boards with an absolute on/off command (``Profile.power_switch``, such
        as Thermorossi boards, or ``Profile.power_requests``, such as Ravelli
        boards) get it; it is sent in every status but alarms (clear them with
        ``async_clear_alarm``) and unknown statuses, and on Ravelli boards "on"
        is sent from off only, not during final cleaning or eco stop. "Off" is
        unchanged only when the stove is off; "on" when it is on or starting.
        It is tracked as pending like a toggle, but a new command replaces a
        pending one instead of being refused: it cannot cancel it by mistake.

        Other boards get the power toggle, which is not sent for unknown
        states, final cleaning, standby or alarms (``BLOCKED_ACTIVITIES``).
        ``TOGGLED`` means the stove acknowledged the command; it typically
        reports the new power state a minute or more later, and the register
        keeps the old state until then. A second toggle in that window would
        cancel the first, so the client returns ``PENDING`` without sending
        anything until a read confirms the command: lighting or running for
        "on", final cleaning or off for "off" (every shutdown ends with final
        cleaning), or an alarm. Other statuses on the way keep it pending. The
        guard is dropped after ``power_guard`` seconds without confirmation,
        or by ``clear_pending_power``.

        Raises ``PelletStovePowerOutcomeUnknownError`` when the toggle was sent
        but its acknowledgement was lost or unreadable, and
        ``PelletStoveRejectedError`` when the stove explicitly rejected it.
        Other errors mean no toggle was sent.
        """
        async with self._request_lock:
            dialect, profile, state = await self._read_power_state_unlocked()
            self._require_writable(profile)
            switch = profile.power_switch
            requests = profile.power_requests
            if switch is not None:
                raw = switch.on if on else switch.off
                path = "/ajax/set-register"
                request = dialect.write_request(switch.register, raw)
            elif requests is not None:
                path, request = "/ajax/get-registers", dict(requests[0 if on else 1])
            else:
                path, request = "/ajax/get-registers", self._toggle_request(profile)
            absolute = switch is not None or requests is not None
            # A second toggle would cancel the first; an absolute command
            # simply replaces a pending one.
            pending = self._pending_outcome(state)
            if pending is not None and not absolute:
                return pending
            if not absolute:
                if state.activity in BLOCKED_ACTIVITIES:
                    return PowerCommandOutcome(PowerResult.BLOCKED, state)
                unchanged = state.is_on == on
            else:
                if state.activity in (Activity.ALARM, Activity.UNKNOWN):
                    return PowerCommandOutcome(PowerResult.BLOCKED, state)
                # Boards with on and off requests are lit from off only, as
                # the projects that verified them do (not from final cleaning
                # or eco stop, which restarts by itself).
                if (
                    requests is not None
                    and on
                    and state.activity in (Activity.SHUTTING_DOWN, Activity.STANDBY)
                ):
                    return PowerCommandOutcome(PowerResult.BLOCKED, state)
                unchanged = state.is_on if on else state.is_off
            if unchanged:
                return PowerCommandOutcome(PowerResult.UNCHANGED, state)
            confirms = (_CONFIRMS_ON if on else _CONFIRMS_OFF) | {Activity.ALARM}
            await self._send_power_command_unlocked(
                _PendingPower(on, self._now(), confirms), path, request
            )
            return PowerCommandOutcome(PowerResult.TOGGLED, state)

    async def async_clear_alarm(self) -> PowerCommandOutcome:
        """Clear an alarm the way the stove's own panel does: by turning it off.

        In alarm (``PowerState.is_alarm``) the stove is neither on nor off: it
        stopped burning and waits for the user. The only way out is to turn it
        off, which clears the alarm and starts the final cleaning; the stove
        then goes to off and can be lit again. ``async_set_power`` keeps
        refusing alarm states (``blocked``), so that nothing is turned off by
        mistake; this method states the intent explicitly and sends nothing
        unless the status read under the request lock is an alarm.

        Returns ``toggled`` when the command was sent, ``blocked`` outside alarm
        states, and ``pending`` while a previous power command is unconfirmed.
        The command stays pending until the stove reports final cleaning or
        off, like a shutdown. Raises ``PelletStoveUnsupportedError`` when the
        stove's profile has no known way to clear an alarm, and the errors of
        ``async_set_power`` otherwise. The command is the profile's
        ``alarm_clear_request`` (the toggle, on Micronova boards), or the off
        value of its ``power_switch`` when that clears alarms (Thermorossi).
        """
        async with self._request_lock:
            dialect, profile, state = await self._read_power_state_unlocked()
            self._require_writable(profile)
            switch: PowerSwitch | None = profile.power_switch
            if switch is not None and switch.off_clears_alarm:
                path = "/ajax/set-register"
                request = dialect.write_request(switch.register, switch.off)
            elif profile.alarm_clear_request is not None:
                path, request = "/ajax/get-registers", dict(profile.alarm_clear_request)
            else:
                raise PelletStoveUnsupportedError(
                    f"Clearing an alarm is not known for the {profile.name} profile"
                )
            pending = self._pending_outcome(state)
            if pending is not None and switch is None:
                return pending
            if not state.is_alarm:
                return PowerCommandOutcome(PowerResult.BLOCKED, state)
            await self._send_power_command_unlocked(
                _PendingPower(False, self._now(), _CONFIRMS_OFF), path, request
            )
            return PowerCommandOutcome(PowerResult.TOGGLED, state)

    @staticmethod
    def _now() -> float:
        return asyncio.get_running_loop().time()

    async def _read_power_state_unlocked(
        self,
    ) -> tuple[Dialect, Profile, StoveStatus]:
        dialect, profile, fetched = await self._dialect_unlocked()
        reg = profile.power_state
        raw = fetched.get(reg.category)
        if raw is None:
            raw = await self._fetch_category_unlocked(reg.category)
        return dialect, profile, profile.status(int(self._decode_register(reg, raw)))

    def _pending_outcome(self, state: StoveStatus) -> PowerCommandOutcome | None:
        """``pending`` while an unconfirmed command is guarded, else None."""
        if self._pending_power is None:
            return None
        if self._now() - self._pending_power.since < self._power_guard:
            return PowerCommandOutcome(PowerResult.PENDING, state)
        _LOGGER.warning(
            "Power command still unconfirmed after %.0f s; guard released",
            self._power_guard,
        )
        self._pending_power = None
        return None

    async def _send_power_command_unlocked(
        self, pending: _PendingPower, path: str, request: dict[str, str]
    ) -> None:
        self._pending_power = pending
        try:
            response = await self._post_unlocked(path, request)
            if response.get("result") is not True:
                raise PelletStoveResponseError("Power command was not acknowledged")
        except PelletStoveRejectedError:
            self._pending_power = None
            raise
        except (PelletStoveConnectionError, PelletStoveResponseError) as err:
            raise PelletStovePowerOutcomeUnknownError(
                "Power command sent without a readable acknowledgement"
            ) from err

    async def async_set_fan_regulation(
        self,
        which: Literal["fan2", "fan3"],
        value: str,
    ) -> None:
        try:
            selected = FanRegulation(value)
        except ValueError as err:
            raise PelletStoveValueError("Invalid fan regulation") from err
        if which not in ("fan2", "fan3"):
            raise PelletStoveValueError("Unknown fan channel")
        async with self._request_lock:
            self._require_ram_eep()
            fan_regulation = await self._read_unlocked(r.FAN_REGULATION)
            self._require_ram_eep()
            fan2, fan3 = r.unpack_fans(int(fan_regulation))
            fan2 = selected if which == "fan2" else fan2
            fan3 = selected if which == "fan3" else fan3
            if fan2 is None or fan3 is None:
                raise PelletStoveValueError("Cannot preserve unknown fan regulation")
            packed = r.pack_fans(fan2, fan3)
            await self._write_unlocked(r.FAN_REGULATION, packed)

    async def _write_dialect_register(
        self, pick: Callable[[Profile], r.Register | None], what: str, value: r.Value
    ) -> r.Value:
        async with self._request_lock:
            _, profile, _ = await self._dialect_unlocked()
            reg = pick(profile)
            if reg is None:
                raise PelletStoveUnsupportedError(
                    f"{what} does not exist in the {profile.name} profile"
                )
            return await self._write_unlocked(reg, value)

    async def async_set_target_temperature(self, value: float) -> float:
        """Set the room temperature set point and return the readback."""
        return float(
            await self._write_dialect_register(
                lambda p: p.target_temperature, "Target temperature", value
            )
        )

    async def async_set_power_level(self, level: int) -> int:
        """Set the heating power level and return the readback."""
        return int(
            await self._write_dialect_register(
                lambda p: p.power_level, "Power level", level
            )
        )

    async def async_set_room_fan(self, percent: int) -> int:
        """Set the room fan in percent ("params" dialect) and return the readback."""
        return int(
            await self._write_dialect_register(
                lambda p: p.room_fan, "Room fan", percent
            )
        )

    async def async_set_water_target_temperature(self, value: float) -> float:
        """Set the water set point of a hydro stove and return the readback."""
        return float(
            await self._write_dialect_register(
                lambda p: p.water_target_temperature, "Water set point", value
            )
        )

    async def async_set_standby_mode(self, enabled: bool) -> bool:
        """Enable or disable the stand-by mode and return the readback.

        In stand-by mode the stove turns itself off when the room is warm enough
        and lights again when it cools down; while it waits to light again, it
        refuses the power toggle. Without it, the stove keeps burning at its
        lowest power above the set point.
        """
        if not isinstance(enabled, bool):
            raise PelletStoveValueError("Stand-by mode must be True or False")
        return bool(
            await self._write_dialect_register(
                lambda p: p.standby_mode, "Stand-by mode", enabled
            )
        )

    async def async_set_fan_level(self, level: int) -> int:
        """Set the room fan level (Thermorossi: 1 to 6) and return the readback."""
        return int(
            await self._write_dialect_register(
                lambda p: p.fan_level, "Fan level", level
            )
        )

    async def async_get_module_info(self) -> ModuleInfo:
        """Read the status of the Wi-Fi module: firmware, update, Wi-Fi level.

        A separate request from the register reads, so that a slow or missing
        answer never delays the stove state. Unknown or malformed fields are
        ``None``.
        """
        async with self._request_lock:
            payload = await self._post_unlocked(PATH_GET_STATUS, {})

        version = payload.get("fwVer")
        update = payload.get("fwUpdate")
        signal = payload.get("signal")
        rssi = payload.get("rssi")
        return ModuleInfo(
            firmware_version=version if isinstance(version, str) else None,
            firmware_update=update if isinstance(update, bool) else None,
            signal=signal if type(signal) is int and 0 <= signal <= 4 else None,
            rssi=rssi if type(rssi) is int else None,
        )

    def _require_ram_eep(self) -> None:
        if self._dialect is not None and self._dialect.name != "ram_eep":
            raise PelletStoveUnsupportedError(
                f"Fan regulation does not exist in the {self._dialect.name} dialect"
            )

    async def async_get_state(self, *, include_diagnostics: bool = True) -> StoveState:
        """Fetch common/preferences and optionally the slow diagnostic counters.

        The category of the status is read last, so that the status is as fresh
        as possible: modules refresh from the stove board the categories they are
        asked for, and may serve stale values for the others.
        """
        async with self._request_lock:
            dialect, profile, fetched = await self._dialect_unlocked()
        regs = profile.state_registers
        if include_diagnostics:
            regs += profile.diagnostic_registers
        status_category = profile.power_state.category
        # On the first call, the category read to detect the dialect is reused.
        regs = tuple(sorted(regs, key=lambda reg: reg.category == status_category))
        values = await self._read_many(regs, fetched)
        return dialect.build_state(profile, values, include_diagnostics)
