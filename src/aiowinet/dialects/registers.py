"""The "registers" dialect, spoken by Thermorossi stoves. Experimental.

Answer to ``key=020&category=N``::

    {"registers": [[index, value], ...], ...}

Category 1 holds the state, category 2 the weekly schedule (registers 24 to
65). Seen on module firmwares 0.73 and 0.81. Writes are
``key=002&regId=N&value=V&result=false``, as the module web application sends
them. The register map is in ``aiowinet.profiles.thermorossi``. See
WINET-API.md for the protocol reference.
"""

from collections.abc import Mapping

from .._profile import Profile
from .._register import Memory, Register
from ..const import API_KEY_SET_REGISTER
from ..exceptions import PelletStoveResponseError
from ..profiles import REGISTERS_GENERIC, REGISTERS_PROFILES
from .base import RegisterKey, recognise


class RegistersDialect:
    """Registers listed as ``[index, value]`` pairs, one category per request."""

    name = "registers"
    profiles: tuple[Profile, ...] = REGISTERS_PROFILES
    fallback: Profile = REGISTERS_GENERIC
    # Category 2 is the weekly schedule, the same on every board.
    detection_category = 1
    memories: frozenset[Memory] = frozenset({"register"})

    def matches(self, payload: Mapping[str, object]) -> bool:
        return isinstance(payload.get("registers"), list)

    def select_profile(self, payload: Mapping[str, object]) -> Profile:
        return recognise(self, payload)

    def parse_registers(
        self, payload: Mapping[str, object], category: int
    ) -> dict[RegisterKey, int]:
        rows = payload.get("registers")
        if not isinstance(rows, list):
            raise PelletStoveResponseError("Invalid register array")
        result: dict[RegisterKey, int] = {}
        for row in rows:
            if (
                not isinstance(row, list)
                or len(row) < 2
                or type(row[0]) is not int
                or type(row[1]) is not int
            ):
                raise PelletStoveResponseError("Invalid register row")
            result[("register", row[0])] = row[1]
        return result

    def write_request(self, reg: Register, raw: int) -> dict[str, str]:
        # As the module web application sends them, "result=false" included.
        return {
            "key": API_KEY_SET_REGISTER,
            "regId": str(reg.reg_id),
            "value": str(raw),
            "result": "false",
        }


REGISTERS_DIALECT = RegistersDialect()
