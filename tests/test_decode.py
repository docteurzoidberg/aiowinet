from dataclasses import replace

import pytest

from aiowinet import PelletStoveReadOnlyError, PelletStoveValueError
from aiowinet._fans import pack_fans, unpack_fans
from aiowinet._register import Register, decode, encode
from aiowinet.models import FanRegulation
from aiowinet.profiles import micronova as m


@pytest.mark.parametrize(
    "reg,raw,expected",
    [
        (m.RAM_EEP_AIR_TEMPERATURE, 43, 21.5),
        (m.RAM_EEP_FLUE_TEMPERATURE, 88, 118),
        (m.RAM_EEP_FAN_SPEED, 61, 860),
        (m.RAM_EEP_STANDBY_MODE, 1, True),
        (m.RAM_EEP_BUZZER, 0, False),
        (m.RAM_EEP_BUZZER, 2, True),
    ],
)
def test_decode_transforms(reg, raw, expected):
    assert decode(reg, raw) == expected


@pytest.mark.parametrize(
    "reg,value",
    [
        (m.RAM_EEP_TARGET_TEMPERATURE, 6),
        (m.RAM_EEP_TARGET_TEMPERATURE, 41),
        (m.RAM_EEP_POWER_LEVEL, 0),
        (m.RAM_EEP_POWER_LEVEL, 6),
        (m.RAM_EEP_POWER_LEVEL, 1.5),
        (m.RAM_EEP_POWER_LEVEL, float("nan")),
        (m.RAM_EEP_BUZZER, 2),
        (m.RAM_EEP_FAN_REGULATION, 256),
        (m.RAM_EEP_FAN_REGULATION, 7),
    ],
)
def test_invalid_write_values(reg, value):
    with pytest.raises(PelletStoveValueError):
        encode(reg, value)


def test_read_only_rejection():
    with pytest.raises(PelletStoveReadOnlyError):
        encode(m.RAM_EEP_AIR_TEMPERATURE, 20)


def test_inverse_transform():
    register = replace(m.RAM_EEP_FAN_SPEED, read_only=False)
    assert encode(register, 860) == 61


@pytest.mark.parametrize("fan2", list(FanRegulation))
@pytest.mark.parametrize("fan3", list(FanRegulation))
def test_packed_fans_round_trip(fan2, fan3):
    assert unpack_fans(pack_fans(fan2, fan3)) == (fan2, fan3)


def test_raw_value_is_limited_per_register():
    """One byte by default; a register may take a whole word."""
    byte = Register("level", "register", 1)
    word = Register("command", "register", 1, raw_max=0xFFFF)
    with pytest.raises(PelletStoveValueError, match="cannot be encoded"):
        encode(byte, 256)
    assert encode(byte, 255) == 255
    assert encode(word, 0x5A00) == 0x5A00
    with pytest.raises(PelletStoveValueError, match="cannot be encoded"):
        encode(word, 0x10000)
