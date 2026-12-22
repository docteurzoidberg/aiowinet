"""Async HTTP client for the register protocol."""

import asyncio
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from types import TracebackType
from typing import Literal, Self

import aiohttp

from ._fans import pack_fans, unpack_fans
from ._http import base_url, parse_json
from ._power import (
    CONFIRMS_OFF,
    alarm_clear_decision,
    confirming_activities,
    power_decision,
)
from ._profile import (
    CLEAR_BY_POWER_OFF,
    PowerCommand,
    PowerRequests,
    PowerSwitch,
    PowerToggle,
    Profile,
)
from ._register import Register, Value, combine_bytes, decode, encode
from ._state import build_state
from .const import (
    API_KEY_GET_REGISTERS,
    API_KEY_SET_REGISTER,
    API_KEY_TOGGLE_POWER,
    PATH_GET_REGISTERS,
    PATH_GET_STATUS,
    PATH_SET_REGISTER,
)
from .dialects import DIALECTS, PROFILES, Dialect, RegisterKey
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
# Category read first to recognise the dialect: every dialect serves it. The board
# is then recognised from the ``detection_category`` of the dialect.
_DIALECT_CATEGORY = 2
# Before a write or a power command, the board is recognised again when its last
# answer is older than this (seconds): after an update, a module may answer with
# other scales or registers.
_RECOGNITION_MAX_AGE = 60.0
# How many times an operation starts again when the board changes under it: one
# odd answer takes three (the odd one, the good one, its confirmation).
_RECOGNITION_ATTEMPTS = 4


@dataclass(frozen=True, slots=True)
class _PendingPower:
    """A power command sent to the stove and not confirmed by a read yet.

    ``on`` is None for the raw toggle, whose direction is not known: it is
    confirmed by a change from the first activity read after it.
    """

    on: bool | None
    since: float
    confirms: frozenset[Activity] = frozenset()
    seen: Activity | None = None


DEFAULT_POWER_GUARD = 900.0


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
        self._base_url = base_url(host)
        self._session = session
        self._owns_session = session is None
        if not timeout > 0:
            # aiohttp takes 0 for "no limit": a silent module would then hold
            # every command back.
            raise PelletStoveValueError("timeout must be positive")
        self._timeout = aiohttp.ClientTimeout(total=timeout)
        self._dialect: Dialect | None = None
        self._profile: Profile | None = None
        # A profile passed by the caller is kept; otherwise one is chosen from
        # the register answers, even when the dialect is forced, and checked
        # again at each answer for the detection category.
        self._profile_fixed = profile is not None
        # When the board was last recognised, in event loop time.
        self._recognised_at: float | None = None
        # The board changed to a writable profile, on the word of one answer only:
        # nothing is written until a second one agrees.
        self._unconfirmed = False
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
            foreign = self._profile.memories() - self._dialect.memories
            if foreign:
                raise PelletStoveValueError(
                    f"Profile {self._profile.name} has registers of another dialect:"
                    f" {', '.join(sorted(foreign))}"
                )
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

    async def _wait_for_turn_unlocked(self) -> None:
        """Leave the module the pause it needs since its last answer.

        Raises when nothing can be sent: the session of the caller is closed.
        """
        while (now := self._now()) < self._next_request_at:
            remaining = self._next_request_at - now
            await asyncio.sleep(remaining)
        if self._session is not None and self._session.closed:
            raise PelletStoveConnectionError("Nothing sent: the session is closed")

    async def _post_unlocked(
        self, path: str, data: dict[str, str]
    ) -> dict[str, object]:
        loop = asyncio.get_running_loop()
        await self._wait_for_turn_unlocked()
        if self._session is None:
            self._session = aiohttp.ClientSession()
        try:
            async with self._session.post(
                self._base_url + path,
                data=data,
                timeout=self._timeout,
                # A request that acts must never be sent again somewhere else, and
                # a refused connection must mean that nothing was sent.
                allow_redirects=False,
            ) as response:
                if response.status >= 300:
                    raise PelletStoveResponseError(
                        f"Stove answered HTTP {response.status}"
                    )
                try:
                    payload = parse_json(await response.text())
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
            PATH_GET_REGISTERS,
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
        if not self._profile_fixed and category == dialect.detection_category:
            # An answer without any register says nothing about a known board.
            if raw or self._recognised_at is None:
                self._recognise(dialect, payload)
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
        raise PelletStoveUnsupportedDialectError("Unknown stove answer format")

    def _recognise(self, dialect: Dialect, payload: dict[str, object]) -> None:
        """Choose the profile, or check that it still is the right one.

        One answer is enough to choose the first profile, and to stop writing to a
        board that changed; two are needed to write to it again.
        """
        found = dialect.select_profile(payload)
        first = self._recognised_at is None
        self._recognised_at = self._now()
        known = self._profile
        if first:
            _LOGGER.debug("Stove registers read with the %s profile", found.name)
        elif found == known:
            if self._unconfirmed:
                _LOGGER.info("Stove board confirmed: %s profile", found.name)
            self._unconfirmed = False
            return
        else:
            assert known is not None  # set by the first answer
            _LOGGER.warning(
                "The stove board does not answer as before (module update?): read"
                " with the %s profile%s instead of %s",
                found.name,
                " and other scales" if found.name == known.name else "",
                known.name,
            )
            self._unconfirmed = found.writable
        self._profile = found
        if found.name == dialect.fallback.name and not found.writable:
            _LOGGER.warning(
                "Stove board not recognised (module model %r, customisation code"
                " %r): read only, with the %s profile; values may be wrong. Please"
                " report the module answers (python -m aiowinet report)",
                payload.get("model"),
                payload.get("custom", payload.get("ccode")),
                found.name,
            )

    async def _dialect_unlocked(
        self, *, writing: bool = False
    ) -> tuple[Dialect, Profile, dict[int, dict[RegisterKey, int]]]:
        """Return the dialect and profile, and the categories read to find them.

        ``writing``: something is about to be sent for this board, so it must have
        been recognised recently.
        """
        fetched: dict[int, dict[RegisterKey, int]] = {}
        if self._dialect is None:
            fetched[_DIALECT_CATEGORY] = await self._fetch_category_unlocked(
                _DIALECT_CATEGORY
            )
        assert self._dialect is not None
        if self._needs_recognition(writing):
            category = self._dialect.detection_category
            fetched[category] = await self._fetch_category_unlocked(category)
        assert self._profile is not None
        return self._dialect, self._profile, fetched

    def _needs_recognition(self, writing: bool) -> bool:
        if self._profile_fixed:
            return False
        if self._recognised_at is None or self._unconfirmed:
            return True
        return writing and self._now() - self._recognised_at > _RECOGNITION_MAX_AGE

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
        """Profile the stove is read with, or None before the first read.

        It may change later: unless it was given by the caller, the board is
        recognised again at each state read, since a module update may change its
        answers. Do not keep its registers from one read to the next.
        """
        return self._profile

    def _observe_power_state(self, state: StoveStatus) -> None:
        pending = self._pending_power
        if pending is None:
            return
        if pending.on is not None:
            if state.activity in pending.confirms:
                self._pending_power = None
        elif pending.seen is None:
            self._pending_power = replace(pending, seen=state.activity)
        elif state.activity is not pending.seen:
            self._pending_power = None

    @property
    def pending_power(self) -> bool | None:
        """Requested state of a power command the stove has not confirmed yet.

        None as well after ``async_toggle_power``, whose direction is not known,
        although ``async_set_power`` then returns ``PENDING`` too.
        """
        return None if self._pending_power is None else self._pending_power.on

    def clear_pending_power(self) -> None:
        """Forget an unconfirmed power command; check the stove first."""
        self._pending_power = None

    @staticmethod
    def _decode_register(reg: Register, raw: dict[RegisterKey, int]) -> Value:
        try:
            value = raw[(reg.memory, reg.reg_id)]
            if reg.high_byte_reg_id is not None:
                value = combine_bytes(value, raw[(reg.memory, reg.high_byte_reg_id)])
        except KeyError as err:
            raise PelletStoveResponseError(f"Missing register: {reg.name}") from err
        return decode(reg, value)

    @staticmethod
    def _decode_present(reg: Register, raw: dict[RegisterKey, int]) -> Value | None:
        """Decode a register, or None when it holds no value (``absent``)."""
        value = PelletStove._decode_register(reg, raw)
        return None if raw[(reg.memory, reg.reg_id)] in reg.absent else value

    async def async_read_many(
        self, regs: Sequence[Register]
    ) -> dict[str, Value | None]:
        """Read registers by name, each distinct category fetched once.

        ``None`` for a register that holds no value (``Register.absent``). An
        answer without one of the registers is refused.
        """
        return await self._read_many(regs, {})

    async def _read_many(
        self,
        regs: Sequence[Register],
        fetched: dict[int, dict[RegisterKey, int]],
    ) -> dict[str, Value | None]:
        raw: dict[RegisterKey, int] = {}
        for category in dict.fromkeys(reg.category for reg in regs):
            if category in fetched:
                raw.update(fetched[category])
                continue
            async with self._request_lock:
                raw.update(await self._fetch_category_unlocked(category))
        return {reg.name: self._decode_present(reg, raw) for reg in regs}

    async def async_read(self, reg: Register) -> Value | None:
        """Read a register; None when it holds no value (``Register.absent``)."""
        async with self._request_lock:
            return await self._read_unlocked(reg)

    async def _read_unlocked(self, reg: Register) -> Value | None:
        return self._decode_present(
            reg, await self._fetch_category_unlocked(reg.category)
        )

    @staticmethod
    def _board_changed(what: str) -> PelletStoveResponseError:
        return PelletStoveResponseError(
            f"{what}: the stove board does not answer as before (module update?);"
            " read the stove again"
        )

    def _require_writable(self, profile: Profile) -> None:
        if self._unconfirmed:
            raise self._board_changed("Nothing sent")
        if not profile.writable:
            raise PelletStoveUnsupportedError(
                f"The {profile.name} profile only reads: the stove board is not"
                " recognised, so nothing is written to it (pass profile= to"
                " choose one)"
            )

    async def _write_unlocked(
        self, reg: Register, value: Value, chosen_for: Profile | None = None
    ) -> Value:
        """Write a register; ``chosen_for``: the profile it was taken from."""
        raw = encode(reg, value)
        dialect, profile, _ = await self._dialect_unlocked(writing=True)
        self._require_writable(profile)
        if reg.memory not in dialect.memories:
            raise PelletStoveValueError(
                f"{reg.name} is a {reg.memory!r} register: this stove answers in the"
                f" {dialect.name} dialect, where its number means something else"
            )
        if chosen_for is not None and chosen_for is not profile:
            raise self._board_changed(f"{reg.name} not written")
        response = await self._post_unlocked(
            PATH_SET_REGISTER, dialect.write_request(reg, raw)
        )
        if response.get("result") is not True:
            raise PelletStoveResponseError("Write was not acknowledged")
        readback = await self._read_unlocked(reg)
        if self._profile is not profile:
            raise self._board_changed(f"{reg.name} was written, but cannot be checked")
        if readback is None:
            raise PelletStoveResponseError(
                f"{reg.name} was written, but the stove board does not report it"
            )
        return readback

    async def async_write(self, reg: Register, value: Value) -> Value:
        """Write and return the decoded readback.

        A register of another dialect is refused (``PelletStoveValueError``): its
        number would be another setting on this stove.
        """
        async with self._request_lock:
            return await self._write_unlocked(reg, value)

    @staticmethod
    def _require_power(profile: Profile) -> PowerCommand:
        if profile.power is None:
            raise PelletStoveUnsupportedError(
                f"Turning the stove on and off is not known for the {profile.name}"
                " profile"
            )
        return profile.power

    @staticmethod
    def _power_request(
        dialect: Dialect, power: PowerCommand, on: bool
    ) -> tuple[str, dict[str, str]]:
        """Path and form fields of the profile's on or off command."""
        if isinstance(power, PowerSwitch):
            raw = power.on if on else power.off
            return PATH_SET_REGISTER, dialect.write_request(power.register, raw)
        if isinstance(power, PowerRequests):
            return PATH_GET_REGISTERS, dict(power.on if on else power.off)
        return PATH_GET_REGISTERS, dict(power.request)

    async def _toggle_unlocked(self) -> bool:
        _, profile, _ = await self._dialect_unlocked(writing=True)
        self._require_writable(profile)
        if not isinstance(profile.power, PowerToggle):
            raise PelletStoveUnsupportedError(
                f"The {profile.name} profile has no power toggle"
            )
        await self._post_guarded_unlocked(
            _PendingPower(None, self._now()),
            PATH_GET_REGISTERS,
            dict(profile.power.request),
        )
        return True

    async def async_toggle_power(self) -> bool:
        """Send the raw toggle command; prefer async_set_power for controls.

        The raw toggle bypasses every guard of ``async_set_power``, but sets one:
        the stove keeps its old status for a minute or more, and a second toggle
        would cancel this one. ``async_set_power`` therefore returns ``PENDING``
        until the activity read from the stove changes, ``power_guard`` seconds
        pass, or ``clear_pending_power`` is called.
        """
        async with self._request_lock:
            return await self._toggle_unlocked()

    async def async_set_power(self, on: bool) -> PowerCommandOutcome:
        """Turn the stove on or off when needed, judged from a read under the lock.

        The profile's ``power`` command says what is sent and from which
        activities (``on_from``, ``off_from``): "on" is ``UNCHANGED`` when the
        stove is starting or on, "off" when it is off, and the command is
        ``BLOCKED`` from any activity its ``on_from`` or ``off_from`` leaves
        out. Alarms and unknown statuses are always left out (clear alarms with
        ``async_clear_alarm``).

        Boards with an absolute command (``PowerSwitch``, such as Thermorossi
        boards, or ``PowerRequests``, such as Ravelli boards) get it in every
        other status by default; Ravelli boards are lit from off only, not
        during final cleaning or eco stop. It is tracked as pending like a
        toggle, but a new command replaces a pending one instead of being
        refused: it cannot cancel it by mistake.

        Other boards get the power toggle (``PowerToggle``), sent for "on" from
        off only and for "off" from lighting or running only.
        ``TOGGLED`` means the stove acknowledged the command; it typically
        reports the new power state a minute or more later, and the register
        keeps the old state until then. A second toggle in that window would
        cancel the first, so the client returns ``PENDING`` without sending
        anything until a read confirms the command: lighting or running for
        "on", final cleaning or off for "off" (every shutdown ends with final
        cleaning), or an alarm. Other statuses on the way keep it pending. The
        guard is dropped after ``power_guard`` seconds without confirmation,
        or by ``clear_pending_power``.

        ``TOGGLED`` is returned for every command sent and acknowledged, toggle
        or absolute. Raises ``PelletStovePowerOutcomeUnknownError`` when the
        command was sent but its acknowledgement was lost or unreadable, and
        ``PelletStoveRejectedError`` when the stove explicitly rejected it.
        Other errors mean no command was sent, a refused connection included:
        they leave no guard behind.
        """
        async with self._request_lock:
            dialect, profile, state = await self._read_power_state_unlocked()
            self._require_writable(profile)
            power = self._require_power(profile)
            path, request = self._power_request(dialect, power, on)
            pending = self._pending_guarded()
            result = power_decision(power, state, on, pending=pending)
            if result is not None:
                return PowerCommandOutcome(result, state)
            await self._send_power_command_unlocked(
                _PendingPower(on, self._now(), confirming_activities(on)), path, request
            )
            return PowerCommandOutcome(PowerResult.TOGGLED, state)

    async def async_clear_alarm(self) -> PowerCommandOutcome:
        """Clear an alarm the way the stove's own panel does: by turning it off.

        In alarm (``StoveStatus.is_alarm``) the stove is neither on nor off: it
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
        ``alarm_clear``: a request (the toggle, on Micronova boards), or the
        off value of its absolute ``power`` command (``CLEAR_BY_POWER_OFF``,
        Thermorossi), which replaces a pending command instead of waiting.
        """
        async with self._request_lock:
            dialect, profile, state = await self._read_power_state_unlocked()
            self._require_writable(profile)
            clear = profile.alarm_clear
            if clear == CLEAR_BY_POWER_OFF:
                power = self._require_power(profile)
                path, request = self._power_request(dialect, power, False)
                absolute = power.absolute
            elif clear is not None and not isinstance(clear, str):
                path, request = PATH_GET_REGISTERS, dict(clear)
                absolute = False
            else:
                raise PelletStoveUnsupportedError(
                    f"Clearing an alarm is not known for the {profile.name} profile"
                )
            pending = self._pending_guarded()
            result = alarm_clear_decision(state, pending=pending, absolute=absolute)
            if result is not None:
                return PowerCommandOutcome(result, state)
            await self._send_power_command_unlocked(
                _PendingPower(False, self._now(), CONFIRMS_OFF), path, request
            )
            return PowerCommandOutcome(PowerResult.TOGGLED, state)

    @staticmethod
    def _now() -> float:
        return asyncio.get_running_loop().time()

    async def _read_power_state_unlocked(
        self,
    ) -> tuple[Dialect, Profile, StoveStatus]:
        """The status, read with the profile of the board that answered it."""
        for _ in range(_RECOGNITION_ATTEMPTS):
            dialect, profile, fetched = await self._dialect_unlocked(writing=True)
            status = await self._status_unlocked(profile, fetched)
            if self._profile is profile and not self._unconfirmed:
                return dialect, profile, status
        raise self._board_changed("Nothing sent")

    async def _status_unlocked(
        self, profile: Profile, fetched: dict[int, dict[RegisterKey, int]]
    ) -> StoveStatus:
        """The status, from a category just read or a new read."""
        reg = profile.power_state
        raw = fetched.get(reg.category)
        if raw is None:
            raw = await self._fetch_category_unlocked(reg.category)
        return profile.status(int(self._decode_register(reg, raw)))

    def _pending_guarded(self) -> bool:
        """Tell whether an unconfirmed command is still guarded.

        The guard is released, with a warning, after ``power_guard`` seconds.
        """
        if self._pending_power is None:
            return False
        if self._now() - self._pending_power.since < self._power_guard:
            return True
        _LOGGER.warning(
            "Power command still unconfirmed after %.0f s; guard released",
            self._power_guard,
        )
        self._pending_power = None
        return False

    async def _post_guarded_unlocked(
        self, pending: _PendingPower, path: str, request: dict[str, str]
    ) -> None:
        """Send a power command, guarded from the moment it may have been sent.

        A command the stove refused, or that could not leave (no connection),
        leaves the guard as it was before.
        """
        # A caller that gives up during this pause has sent nothing.
        await self._wait_for_turn_unlocked()
        before = self._pending_power
        self._pending_power = pending
        try:
            response = await self._post_unlocked(path, request)
        except PelletStoveRejectedError:
            self._pending_power = before
            raise
        except PelletStoveConnectionError as err:
            if isinstance(err.__cause__, aiohttp.ClientConnectorError):
                self._pending_power = before
            raise
        if response.get("result") is not True:
            raise PelletStoveResponseError("Power command was not acknowledged")

    async def _send_power_command_unlocked(
        self, pending: _PendingPower, path: str, request: dict[str, str]
    ) -> None:
        try:
            await self._post_guarded_unlocked(pending, path, request)
        except PelletStoveRejectedError:
            raise
        except (PelletStoveConnectionError, PelletStoveResponseError) as err:
            if self._pending_power is not pending:
                raise  # nothing was sent
            raise PelletStovePowerOutcomeUnknownError(
                "Power command sent without a readable acknowledgement"
            ) from err

    async def async_set_fan_regulation(
        self,
        which: Literal["fan2", "fan3"],
        value: str,
    ) -> None:
        """Set fan 2 or fan 3 to ``off``, ``1`` to ``5`` or ``auto``.

        Both channels share one register (``Profile.fan_regulation``): the
        other channel is read and kept, and an unknown setting on it is never
        overwritten. Raises ``PelletStoveUnsupportedError`` for a profile
        without that register.
        """
        try:
            selected = FanRegulation(value)
        except ValueError as err:
            raise PelletStoveValueError("Invalid fan regulation") from err
        if which not in ("fan2", "fan3"):
            raise PelletStoveValueError("Unknown fan channel")
        async with self._request_lock:
            _, profile, _ = await self._dialect_unlocked(writing=True)
            reg = profile.fan_regulation
            if reg is None:
                raise PelletStoveUnsupportedError(
                    f"Fan regulation does not exist in the {profile.name} profile"
                )
            packed = await self._read_unlocked(reg)
            fan2, fan3 = (None, None) if packed is None else unpack_fans(int(packed))
            fan2 = selected if which == "fan2" else fan2
            fan3 = selected if which == "fan3" else fan3
            if fan2 is None or fan3 is None:
                raise PelletStoveValueError("Cannot preserve unknown fan regulation")
            await self._write_unlocked(reg, pack_fans(fan2, fan3), profile)

    async def _write_dialect_register(
        self, pick: Callable[[Profile], Register | None], what: str, value: Value
    ) -> Value:
        async with self._request_lock:
            _, profile, _ = await self._dialect_unlocked(writing=True)
            reg = pick(profile)
            if reg is None:
                raise PelletStoveUnsupportedError(
                    f"{what} does not exist in the {profile.name} profile"
                )
            return await self._write_unlocked(reg, value, profile)

    async def async_set_target_temperature(self, value: float) -> float:
        """Set the room temperature set point and return the readback."""
        return float(
            await self._write_dialect_register(
                lambda p: p.target_temperature, "Target temperature", value
            )
        )

    async def async_set_power_level(self, level: int) -> int:
        """Set the heating power level and return the readback.

        On a board where writing the level could light the stove
        (``Profile.power_level_may_light``), it is refused with
        ``PelletStoveUnsupportedError`` unless the stove is starting or on.
        """
        async with self._request_lock:
            _, profile, fetched = await self._dialect_unlocked(writing=True)
            self._require_writable(profile)
            if profile.power_level_may_light:
                encode(profile.power_level, level)  # refuse a bad level first
                status = await self._status_unlocked(profile, fetched)
                if status.activity not in (Activity.STARTING, Activity.ON):
                    raise PelletStoveUnsupportedError(
                        f"Power level not sent: with the {profile.name} profile it"
                        f" could light the stove, which is not on ({status.label})"
                    )
            return int(await self._write_unlocked(profile.power_level, level, profile))

    async def async_set_room_fan(self, percent: int) -> int:
        """Set the room fan in percent and return the readback.

        Only for profiles that have a room fan setting (``Profile.room_fan``).
        """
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

    async def async_get_state(self, *, include_diagnostics: bool = True) -> StoveState:
        """Read the profile's state registers and, optionally, its diagnostics.

        ``include_diagnostics`` adds the profile's ``diagnostic_registers``
        (slow counters and alarm history, where the profile has them). The
        category of the status is read last, so that the status is as fresh
        as possible: modules refresh from the stove board the categories they are
        asked for, and may serve stale values for the others. The first call
        reuses the category read to recognise the board instead of reading it
        again.

        The board is recognised again from the answers, without any other request
        while they stay the same. When they changed (a module update, or one odd
        answer), the state is read again with the right profile.
        """
        for _ in range(_RECOGNITION_ATTEMPTS):
            async with self._request_lock:
                _, profile, fetched = await self._dialect_unlocked()
            try:
                values = await self._read_state_registers(
                    profile, fetched, include_diagnostics
                )
            except PelletStoveResponseError:
                if self._profile is profile:
                    raise
                continue  # the registers of a board that changed
            if self._profile is profile:
                return build_state(profile, values)
        raise self._board_changed("State not read")

    async def _read_state_registers(
        self,
        profile: Profile,
        fetched: dict[int, dict[RegisterKey, int]],
        include_diagnostics: bool,
    ) -> dict[str, Value | None]:
        regs = profile.state_registers
        if include_diagnostics:
            regs += profile.diagnostic_registers
        status_category = profile.power_state.category
        # On the first call, the category read to detect the dialect is reused.
        regs = tuple(sorted(regs, key=lambda reg: reg.category == status_category))
        return await self._read_many(regs, fetched)
