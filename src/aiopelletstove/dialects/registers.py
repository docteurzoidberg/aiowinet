"""The "registers" dialect, spoken by Thermorossi stoves. Not implemented yet.

Answer to ``key=020&category=1``::

    {"registers": [[index, value], ...], ...}

Seen on module firmwares 0.73 and 0.81. The client recognises this answer and
raises ``PelletStoveUnsupportedDialectError`` naming it, instead of guessing.

What other projects report (facts only, not verified here; register meanings
differ between stove models, so an implementation needs one map per model and
a stove to test on):

- Power on and off by writing register 1: ``0x5A00`` on, ``0xA500`` off
  (an absolute command, no toggle).
- Thermorossi IDRA 21 (hydro), firmware 0.81: register 6 is the status (low
  byte phase, bit 256 pump, bit 2048 automatic mode); register 12 is the power
  level 0 to 5 (0 off, 5 automatic); water temperature register 18; flue
  temperature register 21; clock register 22 = day x 2048 + hours x 64 +
  minutes; water set point register 112 (65 to 73). Writes use ``memory=1``;
  answers carry ``rssi``.
- Thermorossi Slimquadro 9 Evo: room temperature register 16 / 4 - 18; set
  point register 15 = (degrees + 18) x 4; power register 12; fan register 13;
  chrono 3 or 128 in register 7; alarms in registers 8 and 9 (32 bits).

Sources: notarobot63/thermorossi-ha and superzu/hydrostove-thermorossi-ha
(MIT), igorsko/winnet_stove (GPL-3.0: facts only, no code). See WINET-API.md.
Contributions from owners of these stoves are welcome.
"""

from collections.abc import Mapping


class RegistersDialect:
    """Recognises the answer format; reading and writing are not written yet."""

    name = "registers"

    def matches(self, payload: Mapping[str, object]) -> bool:
        return isinstance(payload.get("registers"), list)


REGISTERS = RegistersDialect()
