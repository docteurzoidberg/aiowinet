"""Answer formats ("dialects") spoken by WiNET-style stove modules."""

from .base import Dialect, RegisterKey
from .params import PARAMS, ParamsDialect
from .ram_eep import RAM_EEP, RamEepDialect
from .registers import REGISTERS, RegistersDialect

# Dialects this version can read, by name.
DIALECTS: dict[str, Dialect] = {RAM_EEP.name: RAM_EEP, PARAMS.name: PARAMS}
# Answer formats that are recognised but not implemented yet.
PLANNED_DIALECTS = (REGISTERS,)

__all__ = [
    "DIALECTS",
    "PARAMS",
    "PLANNED_DIALECTS",
    "RAM_EEP",
    "REGISTERS",
    "Dialect",
    "ParamsDialect",
    "RamEepDialect",
    "RegistersDialect",
    "RegisterKey",
]
