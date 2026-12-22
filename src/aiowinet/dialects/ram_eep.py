"""The "ram/eep" dialect: RAM and EEPROM addresses of a Micronova stove board.

Answer to ``key=020&category=N``::

    {"ram": [[0, address, value, cat], ...], "eep": [[1, address, value, cat], ...]}

The register maps are in ``aiowinet.profiles.micronova``.
"""

from collections.abc import Mapping

from .._profile import Profile
from .._register import Memory, Register
from ..const import API_KEY_SET_REGISTER
from ..exceptions import PelletStoveResponseError
from ..profiles import RAM_EEP_MICRONOVA, RAM_EEP_PROFILES
from .base import RegisterKey


class RamEepDialect:
    """Micronova RAM/EEPROM registers, as served by the module."""

    name = "ram_eep"
    # The first profile is the default one: boards no other profile recognises.
    profiles: tuple[Profile, ...] = RAM_EEP_PROFILES

    def matches(self, payload: Mapping[str, object]) -> bool:
        return isinstance(payload.get("ram"), list) or isinstance(
            payload.get("eep"), list
        )

    def select_profile(self, payload: Mapping[str, object]) -> Profile:
        for profile in self.profiles:
            if profile.matches is not None and profile.matches(payload):
                return profile
        return RAM_EEP_MICRONOVA

    def parse_registers(
        self, payload: Mapping[str, object], category: int
    ) -> dict[RegisterKey, int]:
        result: dict[RegisterKey, int] = {}
        for memory in ("ram", "eep"):
            rows = payload.get(memory, [])
            if not isinstance(rows, list):
                raise PelletStoveResponseError("Invalid register array")
            for row in rows:
                if (
                    not isinstance(row, list)
                    or len(row) < 3
                    or type(row[1]) is not int
                    or type(row[2]) is not int
                ):
                    raise PelletStoveResponseError("Invalid register row")
                mem: Memory = "ram" if memory == "ram" else "eep"
                result[(mem, row[1])] = row[2]
        return result

    def write_request(self, reg: Register, raw: int) -> dict[str, str]:
        return {
            "key": API_KEY_SET_REGISTER,
            "memory": "0" if reg.memory == "ram" else "1",
            "regId": str(reg.reg_id),
            "value": str(raw),
        }


RAM_EEP_DIALECT = RamEepDialect()
