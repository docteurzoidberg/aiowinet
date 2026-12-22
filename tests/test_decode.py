import dataclasses
from dataclasses import replace

import pytest

from aiowinet import PROFILES, PelletStoveReadOnlyError, PelletStoveValueError
from aiowinet._fans import pack_fans, unpack_fans
from aiowinet._profile import _SETTINGS
from aiowinet._register import Register, decode, encode
from aiowinet.models import FanRegulation
from aiowinet.profiles import micronova as m
from aiowinet.profiles.thermorossi import THERMOROSSI_TARGET_TEMPERATURE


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


def _writable_registers():
    for profile in PROFILES.values():
        for reg in dict.fromkeys(getattr(profile, name) for name in _SETTINGS):
            if reg is not None and not reg.read_only:
                yield pytest.param(reg, id=f"{profile.name}-{reg.name}")


@pytest.mark.parametrize("reg", list(_writable_registers()))
def test_every_value_read_can_be_written_back(reg):
    checked = 0
    for raw in range(reg.raw_max + 1):
        value = decode(reg, raw)
        if reg.fmt is bool and raw > 1:
            continue
        if reg.minimum is not None and value < reg.minimum:
            continue
        if reg.maximum is not None and value > reg.maximum:
            continue
        assert encode(reg, value) == raw
        checked += 1
    assert checked > 1


@pytest.mark.parametrize("scale", [0.1, 0.2, 0.25, 0.5, 1])
def test_scales_a_module_may_send_go_both_ways(scale):
    reg = dataclasses.replace(m.PARAMS_TARGET_TEMPERATURE, scale=scale, minimum=0)
    for raw in range(int(40 / scale) + 1):
        if raw <= reg.raw_max:
            assert encode(reg, decode(reg, raw)) == raw
    with pytest.raises(PelletStoveValueError, match="cannot be encoded"):
        encode(reg, 20 + scale / 3)


def test_quarter_degrees():
    assert decode(THERMOROSSI_TARGET_TEMPERATURE, 153) == 20.25
    assert encode(THERMOROSSI_TARGET_TEMPERATURE, 20.25) == 153
