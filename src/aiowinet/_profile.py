"""Stove profiles: what the registers of one kind of stove board mean."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from ._register import Register
from .const import API_KEY_TOGGLE_POWER
from .models import StoveAlarm, StoveStatus


@dataclass(frozen=True)
class PowerSwitch:
    """An absolute on/off command: a register written with an on or off value."""

    register: Register
    on: int
    off: int
    # Turning off also clears an alarm (the stove's panel does the same).
    off_clears_alarm: bool = False


@dataclass(frozen=True)
class Profile:
    """The register map of one kind of stove board, as data.

    A dialect is the shape of the module's answers; a profile says what the
    registers mean within that dialect: which register holds what, at which
    scale, which status table and which alarms apply. Several profiles can
    share a dialect. Applications may build their own profile to try a stove
    the library does not know yet, then propose it upstream.

    Registers are named after the ``StoveState`` fields they fill; a field
    with no register is ``None`` in the state.
    """

    name: str
    # Name of the dialect whose answers this profile reads.
    dialect: str
    status: type[StoveStatus]
    power_state: Register
    target_temperature: Register
    power_level: Register
    # Registers read by ``async_get_state``, in reading order.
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
    # Register holding alarm bits, and the alarm of each bit, lowest first.
    alarm_bits: Register | None = None
    alarm_names: tuple[StoveAlarm, ...] = ()
    # When set, the alarm register holds the number of one alarm instead of
    # bits: the alarm of each known number (others are ``UNKNOWN``).
    alarm_codes: Mapping[int, StoveAlarm] | None = field(default=None, compare=False)
    # Alarm bits mean something in every status (otherwise only in alarms).
    alarms_in_every_status: bool = False
    # Absolute on/off command, for boards that have one instead of the toggle.
    power_switch: PowerSwitch | None = None
    # Absolute on and off requests (sent to get-registers), for boards that
    # take them instead of a register write or the toggle.
    power_requests: tuple[Mapping[str, str], Mapping[str, str]] | None = field(
        default=None, compare=False
    )
    # The power toggle request, or None when the board has no toggle.
    power_toggle_request: Mapping[str, str] | None = field(
        default_factory=lambda: {"key": API_KEY_TOGGLE_POWER}, compare=False
    )
    # Request that clears an alarm (the stove then shuts down), if known.
    alarm_clear_request: Mapping[str, str] | None = field(default=None, compare=False)
    # Where the map comes from, and on which hardware it was verified, if any.
    source: str = ""
    verified_on: str = ""
    # Stoves seen answering the way this profile reads, as "Brand: Model" (the
    # brand alone when the model was not reported): candidates for a module
    # read with this profile, not a promise. ``verified_on`` names the one
    # confirmed through this library, if any.
    stoves: tuple[str, ...] = ()
    # Recognises the board from a register answer (the first one read), when
    # its dialect has several profiles. None: any answer of the dialect.
    matches: Callable[[Mapping[str, object]], bool] | None = field(
        default=None, compare=False
    )
    # False for a profile that only reads: the client then sends no write and
    # no power command. A board that is not recognised gets such a profile, so
    # that a value meant for another board is never written to it.
    writable: bool = True

    @property
    def experimental(self) -> bool:
        """True while no real stove has confirmed the map."""
        return not self.verified_on

    def decode_alarms(self, status: StoveStatus, bits: int) -> frozenset[StoveAlarm]:
        """Alarms set in the alarm register; it means nothing outside alarms."""
        if not (status.is_alarm or self.alarms_in_every_status):
            return frozenset()
        if self.alarm_codes is not None:
            if not bits:
                return frozenset()
            return frozenset({self.alarm_codes.get(bits, StoveAlarm.UNKNOWN)})
        names = self.alarm_names
        return frozenset(
            names[bit] if bit < len(names) else StoveAlarm.UNKNOWN
            for bit in range(bits.bit_length())
            if bits & (1 << bit)
        )
