"""The fake modules, one class per kind of module."""

import copy
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, ClassVar, Literal

from ._server import FakeStove
from .captures import (
    BESTOVE_FIELDS,
    BESTOVE_FRAMES,
    PARAMS_017_FIELDS,
    PARAMS_017_FRAMES,
    PARAMS_042_FIELDS,
    PARAMS_042_FRAMES,
    PARAMS_079_FIELDS,
    PARAMS_079_FRAMES,
    RAVELLI_BOARDS,
    SETTINGS_017,
    SETTINGS_079,
)
from .synthetic import RAM_EEP_FRAMES, REGISTERS_FRAMES


class FakeRamEepStove(FakeStove):
    """A module answering in the RAM/EEPROM dialect."""

    memories: ClassVar[tuple[str, ...]] = ("eep", "ram")
    _value_index: ClassVar[int] = 2

    def __init__(self, frames: dict[int, dict[str, list[list[int]]]] | None = None):
        super().__init__(RAM_EEP_FRAMES if frames is None else frames)

    def _rows(self, memory: str, reg_id: int) -> list[list[int]]:
        return [
            row
            for frame in self.frames.values()
            for row in frame.get(memory, [])
            if row[1] == reg_id
        ]

    @property
    def power_state(self) -> int:
        return self._rows("ram", 33)[0][2]

    @power_state.setter
    def power_state(self, value: int) -> None:
        self.set_register(33, value, memory="ram")

    def _registers_answer(self, frames: Any, category: int) -> dict[str, Any]:
        return dict(frames.get(category, {"ram": [], "eep": []}))

    def _write(self, data: dict[str, str]) -> bool:
        memory = "ram" if data["memory"] == "0" else "eep"
        return self._set_rows(memory, int(data["regId"]), int(data["value"]))


class FakeBestoveStove(FakeRamEepStove):
    """A Bestove module ("ram/eep", model 3, ``ccode`` 731).

    Category 2 is the published answer (``BESTOVE_FRAMES``); the other
    categories answer empty, since none was published.
    """

    def __init__(self, frames: dict[int, dict[str, list[list[int]]]] | None = None):
        super().__init__(BESTOVE_FRAMES if frames is None else frames)
        self.answer_fields = copy.deepcopy(BESTOVE_FIELDS)

    def _registers_answer(self, frames: Any, category: int) -> dict[str, Any]:
        return {**self.answer_fields, **super()._registers_answer(frames, category)}


class _FakeListStove(FakeStove):
    """Registers served as ``[id, value]`` pairs, by category."""

    def _rows(self, memory: str, reg_id: int) -> list[list[int]]:
        return [
            row for rows in self.frames.values() for row in rows if row[0] == reg_id
        ]

    def _write(self, data: dict[str, str]) -> bool:
        return self._set_rows(self.memories[0], int(data["regId"]), int(data["value"]))


class FakeParamsStove(_FakeListStove):
    """A module answering in the "params" dialect.

    By default the module of an Invicta Fontica 8: model 1, firmware 0.42,
    categories 2 and 11 of a real answer (``PARAMS_042_FRAMES``), taken in
    stand-by; tests set ``power_state`` to the status they need. As on that
    stove, the power toggle is refused in stand-by (status 7).

    - ``model``: module model sent with every register answer;
    - ``base_fields``: the fields this firmware sends with every register
      answer (firmwares differ: 0.42 sends ``bk``, 0.79 does not);
    - ``answer_fields``: more fields, over those, such as the scales firmware
      0.79 sends (``{"tempDiv": 0.5, "setTempDiv": 0.5, "numPower": 5}``).
    """

    memories: ClassVar[tuple[str, ...]] = ("param",)

    def __init__(
        self,
        frames: dict[int, list[list[int]]] | None = None,
        *,
        model: int = 1,
        base_fields: dict[str, Any] | None = None,
    ):
        super().__init__(PARAMS_042_FRAMES if frames is None else frames)
        self.model = model
        self.base_fields: dict[str, Any] = copy.deepcopy(
            PARAMS_042_FIELDS if base_fields is None else base_fields
        )
        self.answer_fields: dict[str, Any] = {}
        if base_fields is None:
            self.toggle_refused_in = frozenset({7})

    @property
    def power_state(self) -> int:
        return self._rows("param", 2)[0][1]

    @power_state.setter
    def power_state(self, value: int) -> None:
        self.set_register(2, value)

    def _registers_answer(self, frames: Any, category: int) -> dict[str, Any]:
        return {
            "params": frames.get(category, []),
            "cat": category,
            "model": self.model,
            **self.base_fields,
            **self.answer_fields,
        }


class FakeParams079Stove(FakeParamsStove):
    """A module model 0 with firmware 0.79, answering in the "params" dialect.

    Category 2, its other fields and the module settings (``key=019``) come
    from one capture (``PARAMS_079_FRAMES``, ``SETTINGS_079``). Other
    categories answer an empty list until a real module shows what they hold.
    """

    def __init__(self, frames: dict[int, list[list[int]]] | None = None):
        super().__init__(
            PARAMS_079_FRAMES if frames is None else frames,
            model=0,
            base_fields=PARAMS_079_FIELDS,
        )
        self.settings = copy.deepcopy(SETTINGS_079)
        self.module_status["fwVer"] = "0.79"


class FakeParams017Stove(FakeParamsStove):
    """A module model 5 ("AIR") with firmware 0.17, answering in "params".

    Categories 1 and 2 and the module settings come from published
    diagnostics (``PARAMS_017_FRAMES``, ``SETTINGS_017``).
    """

    def __init__(self, frames: dict[int, list[list[int]]] | None = None):
        super().__init__(
            PARAMS_017_FRAMES if frames is None else frames,
            model=5,
            base_fields=PARAMS_017_FIELDS,
        )
        self.settings = copy.deepcopy(SETTINGS_017)
        self.module_status["fwVer"] = "0.17"


class FakeRavelliStove(FakeParamsStove):
    """A Ravelli module with firmware 0.51 ("params" dialect).

    ``board`` is a key of ``RAVELLI_BOARDS``: ``"air_rds"``, ``"ktr_air"``,
    ``"ktr_air_bldc"`` or ``"ktr_hydro"``. Category 2 comes from a published
    answer; other categories answer an empty list.
    """

    def __init__(self, board: str = "air_rds"):
        model, frames, fields = RAVELLI_BOARDS[board]
        super().__init__(frames, model=model, base_fields={"name": "NO NAME", **fields})
        self.settings = {"fwUpdate": False, "localWeb": 1, "model": model}
        self.module_status["fwVer"] = "0.51"
        self.module_status["board"] = [model, 0, 0, 0]


class FakeRegistersStove(_FakeListStove):
    """A module answering in the "registers" dialect (Thermorossi boards).

    The register values are synthetic: no owner published a raw answer. The
    registers served are those of an air stove (0 to 23, 24 to 65 and 128 to 211
    in categories 1, 2 and 3), and the other fields of each answer those
    WINET_API.md of notarobot63/thermorossi-ha names. As on a real module with
    firmware 0.73 (same project, issue 6), the module settings are refused and
    the REST endpoints answer invalid HTTP; the bytes sent here are made up.
    """

    memories: ClassVar[tuple[str, ...]] = ("register",)

    def __init__(self, frames: dict[int, list[list[int]]] | None = None):
        super().__init__(REGISTERS_FRAMES if frames is None else frames)
        self.base_fields: dict[str, Any] = {
            "key": "020",
            "rssi": -52,
            "authLevel": 0,
            "localWeb": 1,
            "name": "NO NAME",
        }
        self.module_status["fwVer"] = "0.73"
        self.invalid_http = {
            "/api/global": b"not found\r\n\r\n",
            "/api/id": b"not found\r\n\r\n",
        }

    @property
    def power_state(self) -> int:
        """Status code (low byte of register 6); the high bits are kept."""
        return self._rows("register", 6)[0][1] & 0xFF

    @power_state.setter
    def power_state(self, value: int) -> None:
        for row in self._rows("register", 6):
            row[1] = (row[1] & ~0xFF) | value

    def _registers_answer(self, frames: Any, category: int) -> dict[str, Any]:
        return {
            **self.base_fields,
            "cat": category,
            "registers": frames.get(category, []),
        }


@dataclass(frozen=True)
class FakeModule:
    """The fake module that answers like the board of one profile.

    ``frames`` says where its register answers come from: ``"published"``
    when they are an answer of a real module, published by its owner, another
    project or this one (``captures``), ``"synthetic"`` when they were written
    by hand in the shape of the dialect (``synthetic``).
    """

    cls: type[FakeStove]
    args: tuple[str, ...]
    frames: Literal["published", "synthetic"]

    @property
    def label(self) -> str:
        """How to build it, as Python: ``FakeRavelliStove("air_rds")``."""
        args = ", ".join(f'"{arg}"' for arg in self.args)
        return f"{self.cls.__name__}({args})"

    def build(self) -> FakeStove:
        """A new fake module (not started)."""
        factory: Callable[..., FakeStove] = self.cls
        return factory(*self.args)


# The fake module of each profile, by profile name. A profile missing here has
# none (the read-only fallbacks for unknown boards).
FAKE_MODULES: dict[str, FakeModule] = {
    "params_model1": FakeModule(FakeParamsStove, (), "published"),
    "params_model0": FakeModule(FakeParams079Stove, (), "published"),
    "params_model5_air": FakeModule(FakeParams017Stove, (), "published"),
    "params_ravelli_air_rds": FakeModule(FakeRavelliStove, ("air_rds",), "published"),
    "params_ravelli_ktr_air": FakeModule(FakeRavelliStove, ("ktr_air",), "published"),
    "params_ravelli_ktr_air_bldc": FakeModule(
        FakeRavelliStove, ("ktr_air_bldc",), "published"
    ),
    "params_ravelli_ktr_hydro": FakeModule(
        FakeRavelliStove, ("ktr_hydro",), "published"
    ),
    "thermorossi": FakeModule(FakeRegistersStove, (), "synthetic"),
    "ram_eep_micronova": FakeModule(FakeRamEepStove, (), "synthetic"),
    "ram_eep_bestove": FakeModule(FakeBestoveStove, (), "published"),
}
