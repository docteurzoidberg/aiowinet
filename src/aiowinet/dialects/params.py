"""The "params" dialect, spoken for instance by Invicta, Ravelli and Piazzetta stoves.

Answer to ``key=020&category=N``::

    {"params": [[id, value], ...], "cat": N, "signal": 0-4, "model": 1, ...}

The boards and their register maps are in ``aiowinet.profiles``: a profile is
chosen only when the whole answer looks like the board it was verified on,
and any other board is read with ``PARAMS_GENERIC``, which never writes. Some
firmwares (0.79) send the scales of their values with every answer: they
replace those of the profile (``with_module_scales``). See WINET-API.md for
the protocol reference.
"""

import dataclasses
import logging
from collections.abc import Mapping

from .._profile import Profile
from .._register import Register
from ..const import API_KEY_SET_REGISTER
from ..exceptions import PelletStoveResponseError
from ..profiles import PARAMS_GENERIC, PARAMS_PROFILES
from .base import RegisterKey

_LOGGER = logging.getLogger(__name__)


def _positive(payload: Mapping[str, object], key: str) -> float | None:
    value = payload.get(key)
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
        return value
    return None


def with_module_scales(profile: Profile, payload: Mapping[str, object]) -> Profile:
    """Apply the scales some firmwares send along with the values.

    Firmware 0.79 answers with ``tempDiv`` (room temperature), ``setTempDiv``
    (set point) and ``numPower`` (highest power level), as the module web
    application reads them (reported by notarobot63/thermorossi-ha). Firmware
    0.42 sends none: the profile's own scales apply.
    """
    temp_div = _positive(payload, "tempDiv")
    set_temp_div = _positive(payload, "setTempDiv")
    num_power = _positive(payload, "numPower")
    if temp_div is None and set_temp_div is None and num_power is None:
        return profile
    replaced: dict[Register, Register] = {}
    room = profile.registers_by_field().get("air_temperature")
    if temp_div is not None and room is not None:
        replaced[room] = dataclasses.replace(room, scale=temp_div)
    if set_temp_div is not None:
        reg = profile.target_temperature
        replaced[reg] = dataclasses.replace(reg, scale=set_temp_div)
    if num_power is not None:
        reg = profile.power_level
        replaced[reg] = dataclasses.replace(reg, maximum=max(1, int(num_power)))

    def swap(reg: Register) -> Register:
        return replaced.get(reg, reg)

    return dataclasses.replace(
        profile,
        target_temperature=swap(profile.target_temperature),
        power_level=swap(profile.power_level),
        state_registers=tuple(swap(reg) for reg in profile.state_registers),
    )


class ParamsDialect:
    """Registers listed as ``[id, value]`` pairs, one category per request."""

    name = "params"
    # The default (first) profile, the recognised ones, then the fallback.
    profiles: tuple[Profile, ...] = PARAMS_PROFILES

    def matches(self, payload: Mapping[str, object]) -> bool:
        return isinstance(payload.get("params"), list)

    def select_profile(self, payload: Mapping[str, object]) -> Profile:
        for profile in self.profiles:
            if profile.matches is not None and profile.matches(payload):
                return with_module_scales(profile, payload)
        _LOGGER.warning(
            "Stove board not recognised (module model %r, customisation code %r):"
            " read only, with the %s profile; values may be wrong. Please report"
            " the module answers (python -m aiowinet report)",
            payload.get("model"),
            payload.get("custom"),
            PARAMS_GENERIC.name,
        )
        return with_module_scales(PARAMS_GENERIC, payload)

    def parse_registers(
        self, payload: Mapping[str, object], category: int
    ) -> dict[RegisterKey, int]:
        answered = payload.get("cat")
        if answered is not None and answered != category:
            raise PelletStoveResponseError(
                f"Asked for category {category}, the stove answered {answered}"
            )
        rows = payload.get("params")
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
            result[("param", row[0])] = row[1]
        return result

    def write_request(self, reg: Register, raw: int) -> dict[str, str]:
        # The module web application writes every register with memory=1.
        return {
            "key": API_KEY_SET_REGISTER,
            "memory": "1",
            "regId": str(reg.reg_id),
            "value": str(raw),
        }


PARAMS_DIALECT = ParamsDialect()
