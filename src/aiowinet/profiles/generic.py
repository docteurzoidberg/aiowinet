"""The read-only fallback for "params" boards no profile recognises."""

from .._profile import Profile
from .micronova import (
    PARAMS_AIR_TEMPERATURE,
    PARAMS_POWER_LEVEL,
    PARAMS_POWER_STATE,
    PARAMS_TARGET_TEMPERATURE,
    PowerState,
)

# Fallback for a board no profile recognises: the registers every "params"
# board seen so far holds (status 2, room 0, set point 50, power 51), with the
# scales of PARAMS_MODEL1 unless the module sends its own. Values may be wrong
# on such a board (several keep the room temperature elsewhere, in whole
# degrees), so nothing is ever written: no register, no power command.
PARAMS_GENERIC = Profile(
    name="params_generic",
    dialect="params",
    status=PowerState,
    power_state=PARAMS_POWER_STATE,
    target_temperature=PARAMS_TARGET_TEMPERATURE,
    power_level=PARAMS_POWER_LEVEL,
    state_registers=(
        PARAMS_AIR_TEMPERATURE,
        PARAMS_POWER_STATE,
        PARAMS_TARGET_TEMPERATURE,
        PARAMS_POWER_LEVEL,
    ),
    power=None,
    source="registers common to the params boards reported by other projects",
    verified_on="",
    writable=False,
)
