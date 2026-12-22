"""Build the state of a stove from its decoded registers, as its profile says.

Nothing here depends on a dialect or a board: which register fills which field
of ``StoveState``, which raw values mean "no value" and which values are stale
when the stove is off are all data of the profile.
"""

from collections.abc import Mapping
from typing import Any

from ._fans import unpack_fans
from ._profile import Profile
from ._register import Value
from .models import StoveAlarm, StoveState, StoveStatus


def _alarms(
    profile: Profile, status: StoveStatus, values: Mapping[str, Value | None]
) -> frozenset[StoveAlarm] | None:
    if profile.alarm_register is None:
        return None
    raw = 0
    for position, reg in enumerate(profile.alarm_register.registers):
        value = values[reg.name]
        if value is None:
            return None
        raw |= int(value) << (16 * position)
    return profile.decode_alarms(status, raw)


def build_state(profile: Profile, values: Mapping[str, Value | None]) -> StoveState:
    """The state, from decoded values by register name (``None``: no value).

    A field whose register was not read, or is not in the profile, is ``None``.
    """
    status = profile.status(int(values[profile.power_state.name] or 0))
    fields: dict[str, Any] = {}
    for field, reg in profile.registers_by_field().items():
        if reg.name in values:
            stale = status.activity in reg.zero_in
            fields[field] = 0 if stale else values[reg.name]
    fans = profile.fan_regulation
    packed = None if fans is None else values.get(fans.name)
    if packed is not None:
        fields["fan2_regulation"], fields["fan3_regulation"] = unpack_fans(int(packed))
    return StoveState(
        power_state=status, alarms=_alarms(profile, status, values), **fields
    )
