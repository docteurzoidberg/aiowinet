"""Interface shared by every dialect."""

import logging
from collections.abc import Mapping
from typing import Protocol

from .._profile import Profile
from .._register import Memory, Register

_LOGGER = logging.getLogger(__name__)

RegisterKey = tuple[Memory, int]


class Dialect(Protocol):
    """How one answer format reads and writes stove registers.

    The client owns the transport (locking, request gaps, errors); a dialect
    only turns answers into register values and registers into requests. What
    the registers mean belongs to a ``Profile``.
    """

    name: str
    # Profiles known for this dialect; a forced dialect shows the first one until
    # the first answer.
    profiles: tuple[Profile, ...]
    # The profile of the boards no other one recognises: it only reads.
    fallback: Profile
    # Category whose answer tells the boards of this dialect apart.
    detection_category: int

    def matches(self, payload: Mapping[str, object]) -> bool:
        """Tell whether a get-registers answer is in this dialect."""

    def select_profile(self, payload: Mapping[str, object]) -> Profile:
        """Choose the profile from the answer for ``detection_category``."""

    def parse_registers(
        self, payload: Mapping[str, object], category: int
    ) -> dict[RegisterKey, int]:
        """Extract raw register values from the answer for one category."""

    def write_request(self, reg: Register, raw: int) -> dict[str, str]:
        """Build the set-register form fields for a raw value."""


def recognise(dialect: Dialect, payload: Mapping[str, object]) -> Profile:
    """The profile of ``dialect`` whose board sends this answer, or its fallback."""
    for profile in dialect.profiles:
        if profile.matches is not None and profile.matches(payload):
            return profile
    _LOGGER.warning(
        "Stove board not recognised (module model %r, customisation code %r): read"
        " only, with the %s profile; values may be wrong. Please report the module"
        " answers (python -m aiowinet report)",
        payload.get("model"),
        payload.get("custom", payload.get("ccode")),
        dialect.fallback.name,
    )
    return dialect.fallback
