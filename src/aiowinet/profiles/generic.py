"""The read-only fallback of each dialect, for boards no profile recognises.

Values may be wrong on such a board, so nothing is ever written: no register, no
power command.
"""

import dataclasses

from .._profile import Profile
from .micronova import (
    PARAMS_AIR_TEMPERATURE,
    PARAMS_POWER_LEVEL,
    PARAMS_POWER_STATE,
    PARAMS_TARGET_TEMPERATURE,
    RAM_EEP_MICRONOVA,
    PowerState,
)
from .thermorossi import (
    THERMOROSSI_FLUE_TEMPERATURE,
    THERMOROSSI_POWER_LEVEL,
    THERMOROSSI_POWER_STATE,
    THERMOROSSI_TARGET_TEMPERATURE,
    ThermorossiStatus,
)

# Fallback for a board no profile recognises: the registers every "params"
# board seen so far holds (status 2, room 0, set point 50, power 51), with the
# scales of PARAMS_MODEL1 unless the module sends its own. Several such boards
# keep the room temperature elsewhere, in whole degrees.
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

# The registers of the aiopelletstove 1.x map, read as before and never written:
# boards of this dialect differ (alarms in RAM 51 or EEPROM 224, power by the
# toggle or by RAM 33).
RAM_EEP_GENERIC = dataclasses.replace(
    RAM_EEP_MICRONOVA,
    name="ram_eep_generic",
    power=None,
    source="aiopelletstove 1.x register map, read only",
    verified_on="",
    stoves=(),
    writable=False,
)

# The registers the Thermorossi maps published so far share (air stoves and the
# IDRA 21 hydro). On the IDRA 21, register 15 is a constant, not the set point,
# and writing the power level lights the stove.
REGISTERS_GENERIC = Profile(
    name="registers_generic",
    dialect="registers",
    status=ThermorossiStatus,
    power_state=THERMOROSSI_POWER_STATE,
    target_temperature=THERMOROSSI_TARGET_TEMPERATURE,
    power_level=THERMOROSSI_POWER_LEVEL,
    state_registers=(
        THERMOROSSI_POWER_STATE,
        THERMOROSSI_TARGET_TEMPERATURE,
        THERMOROSSI_POWER_LEVEL,
        THERMOROSSI_FLUE_TEMPERATURE,
    ),
    power=None,
    source=(
        "registers common to notarobot63/thermorossi-ha (MIT) and"
        " superzu/hydrostove-thermorossi-ha (MIT)"
    ),
    verified_on="",
    writable=False,
)
