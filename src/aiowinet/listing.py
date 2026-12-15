"""List the dialects and profiles this version knows (``python -m aiowinet profiles``).

For each dialect, its profiles: whether a real stove confirmed the map,
whether the library writes to the board, the stoves seen answering that way
(candidates, not a promise), and the integration state of the profile: how
the board is recognised, which fake module answers like it, and which
functions the library reads or writes. Nothing is sent to any module.

The integration state is computed from the profile itself, so that it always
says what the code does.
"""

import argparse
import json
import sys
from collections.abc import Iterable, Sequence
from typing import Any, Literal

from ._profile import Profile
from ._register import Register
from .dialects import DIALECTS, PLANNED_DIALECTS
from .dialects.base import Dialect
from .testing import FAKE_MODULES

Access = Literal["read", "write"] | None

# Functions of the integration state, in display order.
FUNCTIONS = (
    "status",
    "temperatures",
    "set_point",
    "power_level",
    "on_off",
    "alarms",
    "alarm_clearing",
    "water",
    "ventilation",
    "standby",
    "counters",
)
_TEMPERATURES = ("air_temperature", "flue_temperature", "water_temperature")
_WATER = ("water_temperature", "water_target_temperature")
_VENTILATION = ("fan_speed", "room_fan", "fan_level", "fan_regulation", "enable_fan")
_COUNTERS = ("total_hours", "partial_hours", "ignition_count")


def _read_names(profile: Profile) -> set[str]:
    return {
        reg.name for reg in (*profile.state_registers, *profile.diagnostic_registers)
    }


def _writable(profile: Profile, reg: Register | None) -> bool:
    return profile.writable and reg is not None and not reg.read_only


def _access(
    profile: Profile, names: Iterable[str], writes: Iterable[Register | None] = ()
) -> Access:
    if any(_writable(profile, reg) for reg in writes):
        return "write"
    if _read_names(profile) & set(names):
        return "read"
    return None


def _values(profile: Profile, names: Sequence[str]) -> list[str]:
    read = _read_names(profile)
    return [name for name in names if name in read]


def _recognition(profile: Profile, dialect: Dialect) -> str:
    if profile.matches is not None:
        return "signature"
    if len(dialect.profiles) == 1:
        return "only_profile"
    return "fallback"


def _on_off(profile: Profile) -> dict[str, Any]:
    if profile.power_switch is not None:
        form: str | None = "register"
    elif profile.power_requests is not None:
        form = "absolute"
    elif profile.power_toggle_request is not None:
        form = "toggle"
    else:
        form = None
    if not profile.writable or form is None:
        return {"access": None, "form": None}
    return {"access": "write", "form": form}


def _alarms(profile: Profile) -> dict[str, Any]:
    if profile.alarm_bits is not None:
        form = "numbers" if profile.alarm_codes is not None else "bits"
        return {"access": "read", "form": form}
    if "last_alarm" in _read_names(profile):
        return {"access": "read", "form": "last_alarm"}
    return {"access": None, "form": None}


def _alarm_clearing(profile: Profile) -> dict[str, Any]:
    # The same choice as PelletStove.async_clear_alarm.
    switch = profile.power_switch
    if switch is not None and switch.off_clears_alarm:
        form: str | None = "power_off"
    elif profile.alarm_clear_request is not None:
        form = "request"
    else:
        form = None
    if not profile.writable or form is None:
        return {"access": None, "form": None}
    return {"access": "write", "form": form}


def _fan_regulation(profile: Profile) -> Register | None:
    return next(
        (reg for reg in profile.state_registers if reg.name == "fan_regulation"), None
    )


def functions(profile: Profile) -> dict[str, dict[str, Any]]:
    """What the library reads (``read``) or writes (``write``) with a profile.

    ``None`` for a function the profile does not have. ``write`` implies the
    value is also read, and is never given for a profile that only reads.
    """
    return {
        "status": {"access": "read", "table": profile.status.__name__},
        "temperatures": {
            "access": _access(profile, _TEMPERATURES),
            "values": _values(profile, _TEMPERATURES),
        },
        "set_point": {
            "access": _access(
                profile,
                (profile.target_temperature.name,),
                (profile.target_temperature,),
            )
        },
        "power_level": {
            "access": _access(
                profile, (profile.power_level.name,), (profile.power_level,)
            )
        },
        "on_off": _on_off(profile),
        "alarms": _alarms(profile),
        "alarm_clearing": _alarm_clearing(profile),
        "water": {
            "access": _access(profile, _WATER, (profile.water_target_temperature,)),
            "values": _values(profile, _WATER),
        },
        "ventilation": {
            "access": _access(
                profile,
                _VENTILATION,
                (profile.room_fan, profile.fan_level, _fan_regulation(profile)),
            ),
            "values": _values(profile, _VENTILATION),
        },
        "standby": {
            "access": _access(profile, ("standby_mode",), (profile.standby_mode,))
        },
        "counters": {
            "access": _access(profile, _COUNTERS),
            "values": _values(profile, _COUNTERS),
        },
    }


def integration(profile: Profile, dialect: Dialect) -> dict[str, Any]:
    """The integration state of a profile of ``dialect``.

    - ``recognition``: ``signature`` (recognised from the answer of its
      board), ``only_profile`` (the only profile of its dialect) or
      ``fallback`` (boards no other profile of the dialect recognises);
    - ``read_only``: nothing is written to the board;
    - ``verified_on``: the stove the map was confirmed on through this
      library, or ``None``;
    - ``fake_module``: the fake module of ``aiowinet.testing`` that answers
      like the board, and whether its answers are a published real answer or
      synthetic, or ``None``;
    - ``functions``: see ``functions``.
    """
    fake = FAKE_MODULES.get(profile.name)
    return {
        "recognition": _recognition(profile, dialect),
        "read_only": not profile.writable,
        "verified_on": profile.verified_on or None,
        "fake_module": None
        if fake is None
        else {
            "class": fake.cls.__name__,
            "args": list(fake.args),
            "frames": fake.frames,
        },
        "functions": functions(profile),
    }


def _profile_entry(profile: Profile, dialect: Dialect) -> dict[str, Any]:
    return {
        "name": profile.name,
        "verified": not profile.experimental,
        "verified_on": profile.verified_on or None,
        "writable": profile.writable,
        "stoves": list(profile.stoves),
        "integration": integration(profile, dialect),
    }


def catalog() -> dict[str, Any]:
    """The dialects this version reads, with their profiles, in selection order."""
    return {
        "dialects": [
            {
                "name": dialect.name,
                "profiles": [_profile_entry(p, dialect) for p in dialect.profiles],
            }
            for dialect in DIALECTS.values()
        ],
        "planned_dialects": [dialect.name for dialect in PLANNED_DIALECTS],
    }


_RECOGNITION_TEXT = {
    "signature": "recognised from its answers",
    "only_profile": "the only profile of its dialect",
    "fallback": "fallback for boards no other profile recognises",
}
_FUNCTION_TEXT = {
    "status": "status",
    "temperatures": "temperatures",
    "set_point": "set point",
    "power_level": "power level",
    "on_off": "on/off",
    "alarms": "alarms",
    "alarm_clearing": "alarm clearing",
    "water": "water",
    "ventilation": "ventilation",
    "standby": "stand-by",
    "counters": "counters",
}


def _function_text(name: str, entry: dict[str, Any]) -> str:
    text = _FUNCTION_TEXT[name]
    detail = entry.get("form") or entry.get("table")
    return f"{text} ({detail})" if detail else text


def _integration_lines(state: dict[str, Any]) -> list[str]:
    fake = state["fake_module"]
    if fake is None:
        fake_text = "no fake module"
    else:
        args = ", ".join(f'"{arg}"' for arg in fake["args"])
        fake_text = f"fake module {fake['class']}({args}), {fake['frames']} answers"
    lines = [f"{_RECOGNITION_TEXT[state['recognition']]}; {fake_text}"]
    by_access: dict[str, list[str]] = {"write": [], "read": []}
    for name in FUNCTIONS:
        entry = state["functions"][name]
        if entry["access"] is not None:
            by_access[entry["access"]].append(_function_text(name, entry))
    if by_access["write"]:
        lines.append("writes: " + ", ".join(by_access["write"]))
    if by_access["read"]:
        lines.append("reads: " + ", ".join(by_access["read"]))
    return lines


def format_catalog(data: dict[str, Any]) -> str:
    """The catalog as plain text, one block per dialect."""
    lines: list[str] = []
    for dialect in data["dialects"]:
        if lines:
            lines.append("")
        lines.append(f'Dialect "{dialect["name"]}"')
        width = max(len(p["name"]) for p in dialect["profiles"])
        indent = " " * (width + 4)
        for profile in dialect["profiles"]:
            if profile["verified"]:
                status = f"verified on {profile['verified_on']}"
            else:
                status = "experimental"
            if not profile["writable"]:
                status += ", read only"
            lines.append(f"  {profile['name']:<{width}}  {status}")
            stoves = (
                ", ".join(profile["stoves"]) or "any board no other profile recognises"
            )
            lines.append(f"{indent}stoves: {stoves}")
            lines.extend(
                f"{indent}{line}" for line in _integration_lines(profile["integration"])
            )
    if data["planned_dialects"]:
        lines.append("")
        planned = ", ".join(data["planned_dialects"])
        lines.append(f"Recognised, not supported yet: {planned}")
    return "\n".join(lines) + "\n"


# Markers of the generated block in the README.
README_START = (
    "<!-- profiles:start (generated by python -m aiowinet profiles --markdown) -->"
)
README_END = "<!-- profiles:end -->"

_RECOGNITION_MARKDOWN = {
    "signature": "from its answers",
    "only_profile": "only profile of its dialect",
    "fallback": "fallback for unknown boards",
}
_FUNCTION_HEADERS = {
    "status": "Status",
    "temperatures": "Temperatures",
    "set_point": "Set point",
    "power_level": "Power",
    "on_off": "On/off",
    "alarms": "Alarms",
    "alarm_clearing": "Alarm clearing",
    "water": "Water",
    "ventilation": "Ventilation",
    "standby": "Stand-by",
    "counters": "Counters",
}


def _markdown_cell(name: str, entry: dict[str, Any]) -> str:
    if name == "status":
        return f"`{entry['table']}`"
    access = entry["access"]
    if access is None:
        return "—"
    text = "**write**" if access == "write" else "read"
    detail = entry.get("form")
    return f"{text} ({detail.replace('_', ' ')})" if detail else text


def format_markdown(data: dict[str, Any]) -> str:
    """The profile tables of the README, between its markers."""
    lines = [
        README_START,
        "",
        "| Profile | Dialect | Stoves | Recognised | Status | Fake module |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for dialect in data["dialects"]:
        for profile in dialect["profiles"]:
            state = profile["integration"]
            if profile["verified"]:
                status = f"**verified** on {profile['verified_on']}"
            else:
                status = "experimental"
            if state["read_only"]:
                status += ", **read only**"
            fake = state["fake_module"]
            if fake is None:
                fake_text = "—"
            else:
                args = ", ".join(f'"{arg}"' for arg in fake["args"])
                origin = (
                    "published answer" if fake["frames"] == "published" else "synthetic"
                )
                fake_text = f"`{fake['class']}({args})` ({origin})"
            stoves = (
                ", ".join(profile["stoves"]) or "any board no other profile recognises"
            )
            recognised = _RECOGNITION_MARKDOWN[state["recognition"]]
            lines.append(
                f"| `{profile['name']}` | `{dialect['name']}` | {stoves}"
                f" | {recognised} | {status} | {fake_text} |"
            )
    headers = " | ".join(_FUNCTION_HEADERS[name] for name in FUNCTIONS)
    lines += [
        "",
        "What each profile reads and writes:",
        "",
        f"| Profile | {headers} |",
        "| --- |" + " --- |" * len(FUNCTIONS),
    ]
    for dialect in data["dialects"]:
        for profile in dialect["profiles"]:
            functions = profile["integration"]["functions"]
            cells = " | ".join(
                _markdown_cell(name, functions[name]) for name in FUNCTIONS
            )
            lines.append(f"| `{profile['name']}` | {cells} |")
    lines += ["", README_END]
    return "\n".join(lines) + "\n"


def replace_readme_block(readme: str, block: str) -> str:
    """The README with its generated block replaced (markers included)."""
    start = readme.index(README_START)
    end = readme.index(README_END, start) + len(README_END)
    return readme[:start] + block.rstrip("\n") + readme[end:]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m aiowinet profiles",
        description=(
            "List the dialects and profiles this version knows, with the stoves"
            " seen answering the way each profile reads and the integration"
            " state of each profile. Nothing is sent to any module."
        ),
    )
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true", help="write JSON instead")
    output.add_argument(
        "--markdown",
        action="store_true",
        help="write the profile tables of the README (Markdown) instead",
    )
    args = parser.parse_args(argv)
    data = catalog()
    if args.markdown:
        sys.stdout.write(format_markdown(data))
    elif args.json:
        sys.stdout.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    else:
        sys.stdout.write(format_catalog(data))
    return 0
