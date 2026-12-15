"""Answer formats ("dialects") spoken by WiNET-style stove modules.

A dialect turns answers into register values and registers into requests;
what the registers mean belongs to the profiles (``aiowinet.profiles``).
"""

from .._profile import Profile
from .base import Dialect, RegisterKey
from .params import PARAMS_DIALECT, ParamsDialect
from .ram_eep import RAM_EEP_DIALECT, RamEepDialect
from .registers import REGISTERS_DIALECT, RegistersDialect

# Dialects this version can read, by name.
DIALECTS: dict[str, Dialect] = {
    RAM_EEP_DIALECT.name: RAM_EEP_DIALECT,
    PARAMS_DIALECT.name: PARAMS_DIALECT,
    REGISTERS_DIALECT.name: REGISTERS_DIALECT,
}
# Profiles known for the implemented dialects, by name.
PROFILES: dict[str, Profile] = {
    profile.name: profile
    for dialect in DIALECTS.values()
    for profile in dialect.profiles
}

__all__ = [
    "DIALECTS",
    "PARAMS_DIALECT",
    "PROFILES",
    "RAM_EEP_DIALECT",
    "REGISTERS_DIALECT",
    "Dialect",
    "ParamsDialect",
    "RamEepDialect",
    "RegisterKey",
    "RegistersDialect",
]
