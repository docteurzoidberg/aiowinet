"""Register answers of real modules, for the fake modules.

Each capture names its source above its data. Module names, network names and
addresses were removed; values are otherwise as the module sent them.
"""

from typing import Any

# Categories 2 and 11 of a module model 1 with firmware 0.42, read with
# ``python -m aiowinet report`` on the Invicta Fontica 8 this library is
# verified on (2026-12-15; module name removed): the stove waits in stand-by
# (status 7), room 21 C and set point 21 C (42 x 0.5), power 2, stand-by mode
# and buzzer on, room fan 100 %.
PARAMS_042_FRAMES: dict[int, list[list[int]]] = {
    2: [[0, 42], [1, 6], [2, 7], [3, 0], [50, 42], [51, 2], [242, 0]],
    11: [[52, 1], [53, 1], [54, 8], [55, 10], [56, 1], [57, 1], [58, 1], [242, 0]],
}
# The other fields of those answers.
PARAMS_042_FIELDS: dict[str, Any] = {
    "signal": 2,
    "bk": 0,
    "authLevel": 0,
    "name": "NO NAME",
}

# Category 2 of a module model 0 with firmware 0.79 (customisation code 65535),
# captured on a Thermorossi stove: notarobot63/thermorossi-ha (MIT), issue 4
# (HAR file) and WINET_API.md, which quotes the answer. The stove is off, room
# 23 C (46 x tempDiv 0.5), set point 23 C (setTempDiv 1). Other categories of
# such a module were not captured.
PARAMS_079_FRAMES: dict[int, list[list[int]]] = {
    2: [
        [0, 46],
        [2, 0],
        [3, 0],
        [4, 4],
        [50, 23],
        [51, 3],
        [59, 7],
        [60, 22],
        [61, 2],
        [62, 8],
        [63, 17],
        [64, 38],
        [300, 1],
        [301, 128],
        [302, 0],
        [303, 0],
    ],
}

# The other fields of that answer (the network name was removed): neither ``bk``
# nor ``authLevel``, which other firmwares send.
PARAMS_079_FIELDS: dict[str, Any] = {
    "key": "020",
    "signal": 4,
    "name": "NO NAME",
    "logTemp": 230,
    "tempDiv": 0.5,
    "setTempDiv": 1,
    "numPower": 5,
    "mode": 0,
    "modeThreeshold": 0,
    "tStart": 22,
    "tStop": 24,
    "isOld": False,
    "custom": 65535,
    "tsense": {"show": 0, "list": []},
    "inetTime": [2026, 11, 8, 15, 57, 0, 0, 7],
}

# key=019 answer of the same module, in the same capture (published in
# notarobot63/thermorossi-ha issue 4; module name removed). Firmware 0.42 and
# 0.43 answer {"result": false}.
SETTINGS_079: dict[str, Any] = {
    "key": "019",
    "fwUpdate": False,
    "tempDiv": 0.5,
    "setTempDiv": 1,
    "numPower": 5,
    "mode": 3,
    "modeThreeshold": 0,
    "model": 0,
    "localWeb": 1,
    "uart": [1200, 2],
    "isForcedOld": False,
    "isOld": False,
    "custom": 65535,
    "tStart": 22,
    "tStop": 24,
    "weekDay": 7,
    **{
        day: [8, 12, 150, 156, 52, 68, 68, 95]
        for day in ("mon", "tue", "wed", "thu", "fri")
    },
    "sat": [8, 12, 150, 164, 52, 68, 68, 95],
    "sun": [8, 12, 150, 164, 52, 68, 68, 95],
}

# Categories 1 and 2 of a module model 5 ("AIR") with firmware 0.17, from
# diagnostics published in notarobot63/thermorossi-ha issue 5 (module name and
# network removed): stove off, room 22 C (44 x 0.5), set point 21 C.
PARAMS_017_FRAMES: dict[int, list[list[int]]] = {
    1: [[0, 44], [2, 0], [199, 0]],
    2: [[0, 44], [2, 0], [3, 0], [50, 21], [51, 2], [199, 0]],
}
# The other fields of those answers: no ``bk``. The signal and the module name are
# those of issue 1, the same kind of module.
PARAMS_017_FIELDS: dict[str, Any] = {
    "signal": 4,
    "authLevel": 0,
    "name": "NO NAME",
    "tsense": {"show": 0, "list": []},
    "mode": 0,
    "tStart": 19,
    "tStop": 21,
    "stoveName": "AIR",
    "inetTime": [2026, 12, 5, 11, 4, 0, 0, 6],
}
# key=019 answer of the same module, without scales (day schedules left out).
SETTINGS_017: dict[str, Any] = {
    "fwUpdate": False,
    "mode": 0,
    "model": 5,
    "localWeb": 1,
    "uart": [1200, 2],
    "authLevel": 0,
    "tStart": 19,
    "tStop": 21,
    "weekDay": 0,
}

# Category 2 of Ravelli boards (firmware 0.51), from answers published by
# Greite/ha-ravelli-smart-wifi (MIT) and its users: module model (the board
# code), register rows and the other fields of the answer (module names and
# network fields removed), none of which has ``bk``. AIR-RDS:
# tests/fixtures/air_rds.json, stove off;
# KTR-AIR: issue 9 (Ravelli Olympia), off; KTR-AIR BLDC: issue 1 (Ravelli
# Flexi 7), off, and issue 10 (Flexi 9), flame present; KTR-HYDRO: issue 2,
# off, water 20 C (40 x 0.5), room 19 C, water set point 70, MAX (51 = 1).
RAVELLI_BOARDS: dict[str, tuple[int, dict[int, list[list[int]]], dict[str, Any]]] = {
    "air_rds": (
        7,
        {2: [[0, 44], [2, 0], [3, 0], [4, 0], [5, 0], [37, 0], [50, 22], [51, 1]]},
        {
            "localWeb": 1,
            "authLevel": 0,
            "signal": 3,
            "flame": 255,
            "chrono": 0,
            "alr": "",
            "netatmo": [False, False, "", 0, 0],
            "tsense": {"show": 0, "list": []},
            "inetTime": [2026, 9, 29, 2, 18, 52],
        },
    ),
    "ktr_air": (
        5,
        {
            2: [
                [0, 0],
                [2, 0],
                [3, 0],
                [5, 0],
                [6, 15],
                [7, 91],
                [8, 0],
                [9, 2],
                [10, 212],
                [37, 0],
                [50, 22],
                [51, 2],
                [175, 0],
            ]
        },
        {
            "localWeb": 1,
            "authLevel": 0,
            "signal": 2,
            "flame": 1,
            "chrono": 0,
            "alr": "",
        },
    ),
    "ktr_air_bldc": (
        8,
        {
            2: [
                [0, 0],
                [2, 0],
                [3, 0],
                [5, 0],
                [6, 0],
                [7, 26],
                [8, 0],
                [9, 0],
                [10, 22],
                [37, 0],
                [50, 19],
                [51, 4],
                [175, 31],
            ]
        },
        {
            "localWeb": 1,
            "authLevel": 0,
            "signal": 2,
            "flame": 1,
            "chrono": 0,
            "alr": "",
            "inetTime": [2026, 10, 11, 0, 18, 42],
        },
    ),
    "ktr_hydro": (
        6,
        {
            2: [
                [0, 0],
                [1, 40],
                [2, 0],
                [3, 0],
                [5, 0],
                [6, 19],
                [7, 21],
                [8, 0],
                [9, 19],
                [10, 184],
                [37, 1],
                [46, 2],
                [49, 70],
                [50, 21],
                [51, 1],
                [69, 5],
                [70, 5],
            ]
        },
        {
            "localWeb": 1,
            "authLevel": 0,
            "signal": 3,
            "flame": 1,
            "chrono": 1,
            "alr": "",
        },
    ),
}
# Category 2 of the KTR-AIR BLDC of Greite/ha-ravelli-smart-wifi issue 10, flame
# present (status 4).
RAVELLI_KTR_AIR_BLDC_RUNNING: list[list[int]] = [
    [0, 0],
    [2, 4],
    [3, 0],
    [5, 142],
    [6, 17],
    [7, 139],
    [8, 1],
    [9, 0],
    [10, 100],
    [37, 0],
    [50, 20],
    [51, 4],
    [175, 4],
]

# Category 2 answer of a Bestove module (model 3, customisation code 731),
# published in renebigot/homebridge-plugin-bestove-winet and
# cesar7delta/homebridge-bestove (Apache-2.0), bestove_api.md: running, room
# 17.5 C (35 x 0.5), flue 108 C (78 + 30), water 20 C, set point 18 C, power 3.
# The fourth column is the category (2), where other modules send 0.
BESTOVE_FRAMES: dict[int, dict[str, list[list[int]]]] = {
    2: {
        "eep": [[1, 125, 18, 2], [1, 127, 3, 2]],
        "ram": [
            [0, 1, 35, 2],
            [0, 2, 78, 2],
            [0, 3, 20, 2],
            [0, 33, 4, 2],
            [0, 51, 0, 2],
            [0, 52, 1, 2],
            [0, 55, 105, 2],
        ],
    },
}
BESTOVE_FIELDS: dict[str, Any] = {
    "localWeb": True,
    "bk": 8,
    "authLevel": 0,
    "model": 3,
    "ccode": "731",
}
