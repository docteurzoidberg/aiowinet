"""Stove profiles: what the registers of one kind of stove board mean."""

import dataclasses
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import ClassVar, Literal

from ._register import Memory, Register
from .const import API_KEY_TOGGLE_POWER
from .exceptions import PelletStoveValueError
from .models import Activity, StoveAlarm, StoveState, StoveStatus

_ON = frozenset({Activity.STARTING, Activity.ON})
_OFF = frozenset({Activity.OFF})
# An absolute command is sent from any status but alarms and unknown ones.
_ABSOLUTE_ON_FROM = frozenset({Activity.OFF, Activity.SHUTTING_DOWN, Activity.STANDBY})
_ABSOLUTE_OFF_FROM = _ON | {Activity.SHUTTING_DOWN, Activity.STANDBY}


@dataclass(frozen=True)
class PowerToggle:
    """One request turns the stove on when off, and off when on.

    A second toggle before the stove reports the first would cancel it, so the
    client guards it (``pending``). Sent for "on" from off only, and for "off"
    from lighting or running only.
    """

    absolute: ClassVar[bool] = False
    # Sent to get-registers.
    request: Mapping[str, str] = field(
        default_factory=lambda: {"key": API_KEY_TOGGLE_POWER}, compare=False
    )
    on_from: frozenset[Activity] = field(default=_OFF, kw_only=True)
    off_from: frozenset[Activity] = field(default=_ON, kw_only=True)


@dataclass(frozen=True)
class PowerRequests:
    """Absolute on and off requests, sent to get-registers.

    An absolute command cannot cancel itself: a new one replaces a pending one.
    """

    absolute: ClassVar[bool] = True
    on: Mapping[str, str] = field(compare=False)
    off: Mapping[str, str] = field(compare=False)
    on_from: frozenset[Activity] = field(default=_ABSOLUTE_ON_FROM, kw_only=True)
    off_from: frozenset[Activity] = field(default=_ABSOLUTE_OFF_FROM, kw_only=True)


@dataclass(frozen=True)
class PowerSwitch:
    """An absolute on/off command: a register written with an on or off value.

    The values are raw: they are checked against the register (writable, from
    0 to its ``raw_max``) when the command is built.
    """

    absolute: ClassVar[bool] = True
    register: Register
    on: int
    off: int
    on_from: frozenset[Activity] = field(default=_ABSOLUTE_ON_FROM, kw_only=True)
    off_from: frozenset[Activity] = field(default=_ABSOLUTE_OFF_FROM, kw_only=True)

    def __post_init__(self) -> None:
        reg = self.register
        if reg.read_only:
            raise PelletStoveValueError(f"{reg.name} is read-only: no power switch")
        for value in (self.on, self.off):
            if not 0 <= value <= reg.raw_max:
                raise PelletStoveValueError(
                    f"Power switch value {value:#x} does not fit {reg.name}"
                    f" (0 to {reg.raw_max:#x})"
                )


PowerCommand = PowerToggle | PowerRequests | PowerSwitch


@dataclass(frozen=True)
class AlarmBits:
    """A register whose bits are alarms: the alarm of each bit, lowest first.

    Bits the table does not name are ``UNKNOWN``.
    """

    register: Register
    names: tuple[StoveAlarm, ...]
    # The bits mean something in every status (otherwise only in alarms).
    in_every_status: bool = False
    # Second register, for bits 16 and up.
    high_register: Register | None = None

    @property
    def registers(self) -> tuple[Register, ...]:
        """The registers read, 16 bits each, lowest first."""
        if self.high_register is None:
            return (self.register,)
        return (self.register, self.high_register)

    def decode(self, raw: int) -> frozenset[StoveAlarm]:
        names = self.names
        return frozenset(
            names[bit] if bit < len(names) else StoveAlarm.UNKNOWN
            for bit in range(raw.bit_length())
            if raw & (1 << bit)
        )


@dataclass(frozen=True)
class AlarmCodes:
    """A register holding the number of one alarm, 0 for none.

    Numbers the table does not name are ``UNKNOWN``; an empty table makes every
    alarm ``UNKNOWN``.
    """

    register: Register
    codes: Mapping[int, StoveAlarm] = field(default_factory=dict, compare=False)
    in_every_status: bool = False

    @property
    def registers(self) -> tuple[Register, ...]:
        return (self.register,)

    def decode(self, raw: int) -> frozenset[StoveAlarm]:
        if not raw:
            return frozenset()
        return frozenset({self.codes.get(raw, StoveAlarm.UNKNOWN)})


AlarmRegister = AlarmBits | AlarmCodes

# Alarm clearing by the off value of the profile's absolute power command
# (``Profile.alarm_clear``), as the stove's panel does.
CLEAR_BY_POWER_OFF: Literal["power_off"] = "power_off"

# Profile fields that name a register and fill the ``StoveState`` field of the
# same name, whatever the register is called.
_SETTINGS = (
    "target_temperature",
    "power_level",
    "room_fan",
    "standby_mode",
    "fan_level",
    "water_target_temperature",
)
# Fields of ``StoveState`` a register fills with its value. The others are
# computed: status, alarms and the two fan channels of ``fan_regulation``.
_VALUE_FIELDS = frozenset(f.name for f in dataclasses.fields(StoveState)) - {
    "power_state",
    "alarms",
    "fan2_regulation",
    "fan3_regulation",
}


@dataclass(frozen=True)
class Profile:
    """The register map of one kind of stove board, as data.

    A dialect is the shape of the module's answers; a profile says what the
    registers mean within that dialect: which register holds what, at which
    scale, which status table and which alarms apply, and how the board is
    turned on and off. Several profiles can share a dialect. Applications may
    build their own profile to try a stove the library does not know yet, then
    propose it upstream. A profile that does not hold together is refused when
    it is built (``PelletStoveValueError``).
    """

    name: str
    # Name of the dialect whose answers this profile reads.
    dialect: str
    status: type[StoveStatus]
    power_state: Register
    target_temperature: Register
    power_level: Register
    # Registers read by ``async_get_state``, in reading order. Each fills the
    # field of ``StoveState`` that has its name (or its ``Register.field``),
    # unless the profile gives it a role below.
    state_registers: tuple[Register, ...]
    # Slow counters, read only when diagnostics are requested.
    diagnostic_registers: tuple[Register, ...] = ()
    room_fan: Register | None = None
    # Stand-by mode: the stove turns itself off above the set point and lights
    # again below it. Writable through ``async_set_standby_mode``.
    standby_mode: Register | None = None
    fan_level: Register | None = None
    # Water set point of hydro boards, writable through
    # ``async_set_water_target_temperature``.
    water_target_temperature: Register | None = None
    # Two fan channels packed in one register (``aiowinet._fans``), writable
    # through ``async_set_fan_regulation``.
    fan_regulation: Register | None = None
    # The register that reports alarms, as bits or as one alarm number.
    alarm_register: AlarmRegister | None = None
    # How the board is turned on and off; None when it is not known.
    power: PowerCommand | None = field(default_factory=PowerToggle)
    # How an alarm is cleared (the stove then shuts down): a request sent to
    # get-registers, ``CLEAR_BY_POWER_OFF`` (the off value of an absolute
    # ``power`` command), or None when it is not known.
    alarm_clear: Mapping[str, str] | Literal["power_off"] | None = field(
        default=None, compare=False
    )
    # Where the map comes from, and on which hardware it was verified, if any.
    source: str = ""
    verified_on: str = ""
    # Stoves seen answering the way this profile reads, as "Brand: Model" (the
    # brand alone when the model was not reported): candidates for a module
    # read with this profile, not a promise. ``verified_on`` names the one
    # confirmed through this library, if any.
    stoves: tuple[str, ...] = ()
    # Recognises the board from its answer for the detection category of the
    # dialect. None: never chosen from an answer, except the fallback of the
    # dialect (``Dialect.fallback``); ``profile=`` chooses it by name.
    matches: Callable[[Mapping[str, object]], bool] | None = field(
        default=None, compare=False
    )
    # False for a profile that only reads: the client then sends no write and
    # no power command. A board that is not recognised gets such a profile, so
    # that a value meant for another board is never written to it.
    writable: bool = True
    # True when writing the power level could light a stove that is not burning (some
    # boards are turned on that way): ``async_set_power_level`` then reads the
    # status first and refuses unless the stove is starting or on.
    power_level_may_light: bool = False

    def __post_init__(self) -> None:
        problems = self._problems()
        if problems:
            raise PelletStoveValueError(
                f"Profile {self.name!r} does not hold together: " + "; ".join(problems)
            )

    def _filled(self) -> list[tuple[str, Register]]:
        """Each register that fills a field of ``StoveState``, with the field."""
        computed = [self.power_state, self.fan_regulation]
        if self.alarm_register is not None:
            computed += self.alarm_register.registers
        settings = {getattr(self, name): name for name in _SETTINGS}
        return [
            (settings.get(reg) or reg.field or reg.name, reg)
            for reg in self.state_registers + self.diagnostic_registers
            if reg not in computed
        ]

    def registers_by_field(self) -> dict[str, Register]:
        """The register that fills each field of ``StoveState``.

        Without the computed fields: the status, the alarms and the two fan
        channels.
        """
        return dict(self._filled())

    def memories(self) -> frozenset[Memory]:
        """The memories of every register of the profile."""
        named = [getattr(self, name) for name in (*_SETTINGS, "fan_regulation")]
        if self.alarm_register is not None:
            named += self.alarm_register.registers
        if isinstance(self.power, PowerSwitch):
            named.append(self.power.register)
        regs = [self.power_state, *self.state_registers, *self.diagnostic_registers]
        return frozenset(reg.memory for reg in regs + named if reg is not None)

    def _problems(self) -> list[str]:
        problems: list[str] = []
        needed = {
            "power_state": self.power_state,
            "target_temperature": self.target_temperature,
            "power_level": self.power_level,
        }
        if self.alarm_register is not None:
            for position, reg in enumerate(self.alarm_register.registers):
                name = "alarm_register" if position == 0 else "alarm high_register"
                needed[name] = reg
        problems += [
            f"{name} ({reg.name}) is not in state_registers"
            for name, reg in needed.items()
            if reg not in self.state_registers
        ]
        filled = self._filled()
        problems += [
            f"{reg.name} fills no field of StoveState"
            for field_name, reg in filled
            if field_name not in _VALUE_FIELDS
        ]
        names = [field_name for field_name, _ in filled]
        problems += [
            f"several registers fill {name}"
            for name in sorted(set(names))
            if names.count(name) > 1
        ]
        if self.power_state.absent or self.power_state.zero_in:
            problems.append("the status is always a value: no absent, no zero_in")
        if self.alarm_clear == CLEAR_BY_POWER_OFF and not (
            self.power is not None and self.power.absolute
        ):
            problems.append("alarm_clear by power off needs an absolute power command")
        if isinstance(self.alarm_register, AlarmBits) and not self.alarm_register.names:
            problems.append("alarm bits without names: use AlarmCodes")
        return problems

    @property
    def experimental(self) -> bool:
        """True while no real stove has confirmed the map."""
        return not self.verified_on

    def decode_alarms(self, status: StoveStatus, raw: int) -> frozenset[StoveAlarm]:
        """Alarms in the alarm register; outside alarms it may mean nothing."""
        alarms = self.alarm_register
        if alarms is None or not (status.is_alarm or alarms.in_every_status):
            return frozenset()
        return alarms.decode(raw)
