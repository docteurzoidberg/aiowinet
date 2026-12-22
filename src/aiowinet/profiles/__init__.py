"""Stove profiles, by family of boards.

- ``micronova``: the Micronova status table and alarms, the ``ram_eep`` maps
  (aiopelletstove 1.x, Bestove) and the ``params`` maps of module models 1, 0
  and 5;
- ``ravelli``: the Ravelli boards (``params`` dialect, firmware 0.51);
- ``thermorossi``: the Thermorossi boards (``registers`` dialect);
- ``generic``: the read-only fallback of each dialect, for boards no profile
  recognises.

Each dialect tries its profiles in the order given here, its fallback last. The
first one is the profile a forced dialect shows until the first answer.
"""

from .._profile import Profile
from .generic import PARAMS_GENERIC, RAM_EEP_GENERIC, REGISTERS_GENERIC
from .micronova import (
    ALARM_STATES,
    PARAMS_MODEL0,
    PARAMS_MODEL1,
    PARAMS_MODEL5_AIR,
    RAM_EEP_BESTOVE,
    RAM_EEP_MICRONOVA,
    TOGGLE_BLOCKED_STATES,
    PowerState,
)
from .ravelli import (
    PARAMS_RAVELLI_AIR_RDS,
    PARAMS_RAVELLI_KTR_AIR,
    PARAMS_RAVELLI_KTR_AIR_BLDC,
    PARAMS_RAVELLI_KTR_HYDRO,
    RAVELLI_PROFILES,
    RavelliKtrAirStatus,
    RavelliKtrBldcStatus,
    RavelliKtrHydroStatus,
    RavelliRdsStatus,
)
from .thermorossi import THERMOROSSI, ThermorossiStatus

RAM_EEP_PROFILES: tuple[Profile, ...] = (
    RAM_EEP_MICRONOVA,
    RAM_EEP_BESTOVE,
    RAM_EEP_GENERIC,
)
PARAMS_PROFILES: tuple[Profile, ...] = (
    PARAMS_MODEL1,
    PARAMS_MODEL0,
    PARAMS_MODEL5_AIR,
    *RAVELLI_PROFILES,
    PARAMS_GENERIC,
)
REGISTERS_PROFILES: tuple[Profile, ...] = (THERMOROSSI, REGISTERS_GENERIC)

__all__ = [
    "ALARM_STATES",
    "PARAMS_GENERIC",
    "PARAMS_MODEL0",
    "PARAMS_MODEL1",
    "PARAMS_MODEL5_AIR",
    "PARAMS_PROFILES",
    "PARAMS_RAVELLI_AIR_RDS",
    "PARAMS_RAVELLI_KTR_AIR",
    "PARAMS_RAVELLI_KTR_AIR_BLDC",
    "PARAMS_RAVELLI_KTR_HYDRO",
    "RAM_EEP_BESTOVE",
    "RAM_EEP_GENERIC",
    "RAM_EEP_MICRONOVA",
    "RAM_EEP_PROFILES",
    "REGISTERS_GENERIC",
    "REGISTERS_PROFILES",
    "THERMOROSSI",
    "TOGGLE_BLOCKED_STATES",
    "PowerState",
    "RavelliKtrAirStatus",
    "RavelliKtrBldcStatus",
    "RavelliKtrHydroStatus",
    "RavelliRdsStatus",
    "ThermorossiStatus",
]
