"""Two fan channels packed in one register (Micronova boards, RAM/EEPROM).

The low nibble is fan 2, the high nibble fan 3; each holds the index of a
``FanRegulation`` member (off, levels 1 to 5, auto).
"""

from .models import FanRegulation

_OPTIONS = tuple(FanRegulation)


def unpack_fans(raw: int) -> tuple[FanRegulation | None, FanRegulation | None]:
    """The setting of fan 2 and fan 3; None for a code with no meaning."""
    low, high = raw % 16, raw // 16
    return (
        _OPTIONS[low] if 0 <= low < len(_OPTIONS) else None,
        _OPTIONS[high] if 0 <= high < len(_OPTIONS) else None,
    )


def pack_fans(fan2: FanRegulation, fan3: FanRegulation) -> int:
    """The raw value that sets fan 2 and fan 3."""
    return _OPTIONS.index(fan2) + 16 * _OPTIONS.index(fan3)


def valid_packed_fans(raw: int) -> bool:
    """Tell whether both channels of a raw value have a meaning."""
    return None not in unpack_fans(raw)
