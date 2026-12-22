"""Register answers written by hand, for the boards without a published answer.

They have the shape of the dialect and plausible values; the source of the
register map they follow is named above each.
"""

from typing import Any

# /ajax/get-status answer, in the shape of firmware 0.42 (the fields the module web
# application reads); the address and network name are made up.
MODULE_STATUS: dict[str, Any] = {
    "status": 5,
    "fwUpdate": False,
    "apConnected": 0,
    "currentIp": "192.0.2.10",
    "network": "example-network",
    "signal": 4,
    "rssi": -52,
    "fwVer": "0.42",
    "boot": 2,
}

# Thermorossi registers ([index, value]) of an air stove, after the register map of
# notarobot63/thermorossi-ha (MIT, const.py and WINET_API.md): working (3, with
# the automatic-mode bit 2048 set), set point 21 C, room 20.5 C, power 3, fan 4,
# flue 120 C, pellets OK, no alarm, water probes absent (99). Category 2 is the
# (empty) weekly schedule, category 3 the firmware names, blank here.
REGISTERS_FRAMES: dict[int, list[list[int]]] = {
    1: [
        [0, 0x8000],
        [1, 0],
        [2, 0],
        [3, 0x2000],
        [4, 0],
        [5, 0],
        [6, 2051],
        [7, 0],
        [8, 0],
        [9, 0],
        [10, 0],
        [11, 0],
        [12, 3],
        [13, 4],
        [14, 0],
        [15, 156],
        [16, 154],
        [17, 99],
        [18, 99],
        [19, 99],
        [20, 99],
        [21, 120],
        [22, 2 * 2048 + 14 * 64 + 30],
        [23, 0],
    ],
    2: [[reg, 0] for reg in range(24, 66)],
    3: [[reg, 32] for reg in range(128, 212)],
}

# RAM/EEPROM rows, after the register map of aiopelletstove 1.x (MIT):
# [memory (0 ram, 1 eep), address, value, category].
RAM_EEP_FRAMES: dict[int, dict[str, list[list[int]]]] = {
    2: {
        "ram": [
            [0, 1, 43, 0],
            [0, 2, 88, 0],
            [0, 33, 4, 0],
            [0, 52, 3, 0],
            [0, 55, 61, 0],
        ],
        "eep": [[1, 125, 23, 0], [1, 127, 3, 0]],
    },
    5: {
        "ram": [],
        "eep": [
            [1, 224, 2, 0],
            [1, 234, 52, 0],
            [1, 235, 18, 0],
            [1, 236, 10, 0],
            [1, 237, 1, 0],
            [1, 238, 254, 0],
            [1, 239, 2, 0],
        ],
    },
    11: {
        "ram": [],
        "eep": [[1, 77, 1, 0], [1, 78, 0, 0], [1, 80, 1, 0], [1, 126, 98, 0]],
    },
}
