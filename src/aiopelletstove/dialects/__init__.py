"""Answer formats ("dialects") spoken by WiNET-style stove modules."""

from .base import Dialect, RegisterKey
from .ram_eep import RAM_EEP, RamEepDialect

__all__ = ["RAM_EEP", "Dialect", "RamEepDialect", "RegisterKey"]
