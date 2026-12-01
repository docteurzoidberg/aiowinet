"""Interface shared by every dialect."""

from collections.abc import Mapping
from typing import Protocol

from .._profile import Profile
from .._register import Memory, Register, Value
from ..models import StoveState

RegisterKey = tuple[Memory, int]


class Dialect(Protocol):
    """How one answer format reads and writes stove registers.

    The client owns the transport (locking, request gaps, errors); a dialect
    only turns answers into register values and registers into requests. What
    the registers mean belongs to a ``Profile``.
    """

    name: str
    # Profiles known for this dialect, the default one first.
    profiles: tuple[Profile, ...]

    def matches(self, payload: Mapping[str, object]) -> bool:
        """Tell whether a get-registers answer is in this dialect."""

    def select_profile(self, payload: Mapping[str, object]) -> Profile:
        """Choose the profile of a stove from its first answer."""

    def parse_registers(
        self, payload: Mapping[str, object], category: int
    ) -> dict[RegisterKey, int]:
        """Extract raw register values from the answer for one category."""

    def write_request(self, reg: Register, raw: int) -> dict[str, str]:
        """Build the set-register form fields for a raw value."""

    def build_state(
        self, profile: Profile, values: Mapping[str, Value], include_diagnostics: bool
    ) -> StoveState:
        """Build a state snapshot from decoded register values."""
