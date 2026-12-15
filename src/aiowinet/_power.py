"""When a power command is sent: pure decisions, without any request.

``PelletStove.async_set_power`` and ``async_clear_alarm`` read the status
under the request lock, then follow these decisions.
"""

from ._profile import PowerCommand
from .models import Activity, PowerResult, StoveStatus

# Activities that confirm a pending command to turn on, or off (every shutdown
# ends with final cleaning, then off).
CONFIRMS_ON = frozenset({Activity.STARTING, Activity.ON})
CONFIRMS_OFF = frozenset({Activity.SHUTTING_DOWN, Activity.OFF})
# Power commands are never sent in these, whatever the profile says: an alarm
# is cleared by async_clear_alarm, and an unknown status may be anything.
NEVER_SENT_FROM = frozenset({Activity.ALARM, Activity.UNKNOWN})


def power_decision(
    power: PowerCommand, status: StoveStatus, on: bool, *, pending: bool
) -> PowerResult | None:
    """What ``async_set_power(on)`` does in this status.

    None: send the profile's command. Otherwise, the result returned without
    sending anything. ``pending`` tells that an earlier command is not
    confirmed yet and still guarded: a second toggle would cancel the first,
    while an absolute command simply replaces it.
    """
    if pending and not power.absolute:
        return PowerResult.PENDING
    if status.is_on if on else status.is_off:
        return PowerResult.UNCHANGED
    sent_from = power.on_from if on else power.off_from
    if status.activity not in sent_from or status.activity in NEVER_SENT_FROM:
        return PowerResult.BLOCKED
    return None


def alarm_clear_decision(
    status: StoveStatus, *, pending: bool, absolute: bool
) -> PowerResult | None:
    """What ``async_clear_alarm`` does in this status.

    None: send the profile's clearing command. It is sent in alarms only;
    ``absolute`` tells that it is the off value of an absolute command, which
    replaces a pending command instead of waiting for it.
    """
    if pending and not absolute:
        return PowerResult.PENDING
    if not status.is_alarm:
        return PowerResult.BLOCKED
    return None


def confirming_activities(on: bool) -> frozenset[Activity]:
    """Activities that confirm a command to turn on, or off; an alarm ends both."""
    return (CONFIRMS_ON if on else CONFIRMS_OFF) | {Activity.ALARM}
