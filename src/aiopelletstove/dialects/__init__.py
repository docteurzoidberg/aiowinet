"""Answer formats ("dialects") spoken by WiNET-style stove modules."""

from .._profile import Profile
from .base import Dialect, RegisterKey
from .params import PARAMS, ParamsDialect
from .ram_eep import RAM_EEP, RamEepDialect
from .registers import REGISTERS, RegistersDialect

# Dialects this version can read, by name.
DIALECTS: dict[str, Dialect] = {RAM_EEP.name: RAM_EEP, PARAMS.name: PARAMS}
# Answer formats that are recognised but not implemented yet.
PLANNED_DIALECTS = (REGISTERS,)
# Profiles known for the implemented dialects, by name.
PROFILES: dict[str, Profile] = {
    profile.name: profile
    for dialect in DIALECTS.values()
    for profile in dialect.profiles
}

__all__ = [
    "DIALECTS",
    "PARAMS",
    "PLANNED_DIALECTS",
    "PROFILES",
    "RAM_EEP",
    "REGISTERS",
    "Dialect",
    "ParamsDialect",
    "RamEepDialect",
    "RegistersDialect",
    "RegisterKey",
]
