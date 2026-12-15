"""When a power command is sent: the pure decisions, without HTTP."""

import pytest

from aiowinet import (
    Activity,
    PelletStoveValueError,
    PowerRequests,
    PowerResult,
    PowerState,
    PowerSwitch,
    PowerToggle,
)
from aiowinet._power import alarm_clear_decision, confirming_activities, power_decision
from aiowinet._register import Register

SEND = None
BLOCKED = PowerResult.BLOCKED
UNCHANGED = PowerResult.UNCHANGED
_SWITCH_REGISTER = Register("power_command", "register", 1, raw_max=0xFFFF)

# One status of each activity, from the Micronova table; 42 is unknown.
STATUSES = {
    Activity.OFF: PowerState.OFF,
    Activity.STARTING: PowerState.LIGHTING,
    Activity.ON: PowerState.RUNNING,
    Activity.SHUTTING_DOWN: PowerState.FINAL_CLEANING,
    Activity.STANDBY: PowerState.STANDBY,
    Activity.ALARM: PowerState.ALARM,
    Activity.UNKNOWN: PowerState(42),
}
TOGGLE = PowerToggle()
SWITCH = PowerSwitch(_SWITCH_REGISTER, on=0x5A00, off=0xA500)
# Lit from off only, as Ravelli boards.
REQUESTS = PowerRequests(
    on={"key": "022", "status": "1"},
    off={"key": "022", "status": "0"},
    on_from=frozenset({Activity.OFF}),
)

# activity: (toggle on, toggle off, absolute on, absolute off, lit from off on)
EXPECTED = {
    Activity.OFF: (SEND, UNCHANGED, SEND, UNCHANGED, SEND),
    Activity.STARTING: (UNCHANGED, SEND, UNCHANGED, SEND, UNCHANGED),
    Activity.ON: (UNCHANGED, SEND, UNCHANGED, SEND, UNCHANGED),
    Activity.SHUTTING_DOWN: (BLOCKED, BLOCKED, SEND, SEND, BLOCKED),
    Activity.STANDBY: (BLOCKED, BLOCKED, SEND, SEND, BLOCKED),
    Activity.ALARM: (BLOCKED, BLOCKED, BLOCKED, BLOCKED, BLOCKED),
    Activity.UNKNOWN: (BLOCKED, BLOCKED, BLOCKED, BLOCKED, BLOCKED),
}


@pytest.mark.parametrize("activity", list(EXPECTED))
def test_power_decision(activity):
    status = STATUSES[activity]
    got = (
        power_decision(TOGGLE, status, True, pending=False),
        power_decision(TOGGLE, status, False, pending=False),
        power_decision(SWITCH, status, True, pending=False),
        power_decision(SWITCH, status, False, pending=False),
        power_decision(REQUESTS, status, True, pending=False),
    )
    assert got == EXPECTED[activity]


@pytest.mark.parametrize("activity", list(EXPECTED))
def test_a_pending_toggle_is_never_sent_again(activity):
    status = STATUSES[activity]
    for on in (True, False):
        assert power_decision(TOGGLE, status, on, pending=True) == PowerResult.PENDING
        # An absolute command replaces a pending one: same decision as without.
        assert power_decision(SWITCH, status, on, pending=True) == power_decision(
            SWITCH, status, on, pending=False
        )


def test_alarms_and_unknown_statuses_whatever_the_profile_says():
    everywhere = frozenset(Activity)
    power = PowerToggle(on_from=everywhere, off_from=everywhere)
    for activity in (Activity.ALARM, Activity.UNKNOWN):
        for on in (True, False):
            assert (
                power_decision(power, STATUSES[activity], on, pending=False) == BLOCKED
            )


@pytest.mark.parametrize("activity", list(EXPECTED))
def test_alarm_clear_decision(activity):
    status = STATUSES[activity]
    sent = SEND if activity == Activity.ALARM else BLOCKED
    assert alarm_clear_decision(status, pending=False, absolute=False) == sent
    assert alarm_clear_decision(status, pending=False, absolute=True) == sent
    assert (
        alarm_clear_decision(status, pending=True, absolute=False)
        == PowerResult.PENDING
    )
    assert alarm_clear_decision(status, pending=True, absolute=True) == sent


def test_confirming_activities():
    assert confirming_activities(True) == {
        Activity.STARTING,
        Activity.ON,
        Activity.ALARM,
    }
    assert confirming_activities(False) == {
        Activity.SHUTTING_DOWN,
        Activity.OFF,
        Activity.ALARM,
    }


@pytest.mark.parametrize(
    ("register", "on", "off", "problem"),
    [
        (Register("power_command", "register", 1), 0x5A00, 0xA500, "does not fit"),
        (_SWITCH_REGISTER, 0x5A00, 0x10000, "does not fit"),
        (_SWITCH_REGISTER, -1, 0xA500, "does not fit"),
        (
            Register("power_command", "register", 1, read_only=True, raw_max=0xFFFF),
            1,
            0,
            "read-only",
        ),
    ],
)
def test_power_switch_values_are_checked(register, on, off, problem):
    with pytest.raises(PelletStoveValueError, match=problem):
        PowerSwitch(register, on=on, off=off)
