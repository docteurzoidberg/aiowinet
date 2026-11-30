"""Answer formats ("dialects") spoken by WiNET-style stove modules."""

from .base import Dialect, RegisterKey
from .params import PARAMS, ParamsDialect
from .ram_eep import RAM_EEP, RamEepDialect

# Dialects this version can read, by name.
DIALECTS: dict[str, Dialect] = {RAM_EEP.name: RAM_EEP, PARAMS.name: PARAMS}
# Answer formats that are known but not implemented yet, by the key that marks them.
PLANNED_DIALECTS = {"registers": "registers"}

__all__ = [
    "DIALECTS",
    "PARAMS",
    "PLANNED_DIALECTS",
    "RAM_EEP",
    "Dialect",
    "ParamsDialect",
    "RamEepDialect",
    "RegisterKey",
]
