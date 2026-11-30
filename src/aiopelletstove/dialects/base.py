"""Interface shared by every dialect."""

from collections.abc import Mapping
from typing import Protocol

from .._register import Memory, Register, Value
from ..models import StoveState

RegisterKey = tuple[Memory, int]


class Dialect(Protocol):
    """How one answer format names, reads and writes stove registers.

    The client owns the transport (locking, request gaps, errors); a dialect
    only turns answers into register values and registers into requests.
    """

    name: str
    power_state: Register
    target_temperature: Register
    power_level: Register
    room_fan: Register | None
    # Request that clears an alarm (the stove then shuts down), if known.
    alarm_clear_request: Mapping[str, str] | None

    def matches(self, payload: Mapping[str, object]) -> bool:
        """Tell whether a get-registers answer is in this dialect."""

    def parse_registers(
        self, payload: Mapping[str, object], category: int
    ) -> dict[RegisterKey, int]:
        """Extract raw register values from the answer for one category."""

    def write_request(self, reg: Register, raw: int) -> dict[str, str]:
        """Build the set-register form fields for a raw value."""

    def state_registers(self, include_diagnostics: bool) -> tuple[Register, ...]:
        """Registers read by ``async_get_state``."""

    def build_state(
        self, values: Mapping[str, Value], include_diagnostics: bool
    ) -> StoveState:
        """Build a state snapshot from decoded register values."""
