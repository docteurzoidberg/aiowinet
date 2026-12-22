# aiowinet

[![PyPI version](https://img.shields.io/pypi/v/aiowinet)](https://pypi.org/project/aiowinet/)
[![Python versions](https://img.shields.io/badge/Python-3.11%20%7C%203.12%20%7C%203.13%20%7C%203.14-3776AB)](https://pypi.org/project/aiowinet/)
[![Latest GitHub release](https://img.shields.io/github/v/release/docteurzoidberg/aiowinet)](https://github.com/docteurzoidberg/aiowinet/releases/latest)
[![CI](https://github.com/docteurzoidberg/aiowinet/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/docteurzoidberg/aiowinet/actions/workflows/ci.yml)
[![MIT license](https://img.shields.io/badge/license-MIT-blue)](https://github.com/docteurzoidberg/aiowinet/blob/main/LICENSE)

A typed asyncio client for reading and controlling Wi-Fi pellet stoves over
the local Micronova-style HTTP register interface of WiNET-style modules. It
speaks three of the module's answer formats ("dialects"): RAM/EEPROM
addresses (`ram_eep`), parameter lists (`params`) and register lists
(`registers`, experimental); see [which profile for which stove](#profiles).
What is known about the local REST `/api` of some firmwares is documented in
`aiowinet.dialects.rest_api`. Read a complete stove state, write
individual settings, or use the higher level power and fan controls.


## Origin

aiowinet started as a fork of [aiopelletstove](https://github.com/voluzi/aiopelletstove) by Voluzi (MIT), which
spoke the RAM/EEPROM dialect of Micronova boards. It adds the other answer formats of WiNET Control modules, stove
profiles, discovery and the module identifier. The `ram_eep_micronova` profile keeps the aiopelletstove 1.x map.

## Install

```sh
python -m pip install aiowinet
```

## Quick start

Set `PELLET_STOVE_HOST` to your stove's local hostname or address before
running the example.

```python
import asyncio
import os

from aiowinet import PelletStove, StoveState


async def read_stove() -> StoveState:
    async with PelletStove(os.environ["PELLET_STOVE_HOST"]) as stove:
        return await stove.async_get_state()


state = asyncio.run(read_stove())
print(f"Room temperature: {state.air_temperature} °C")  # None without a probe
print(f"Power state: {state.power_state.label}")
```

## API

| API | Purpose |
| --- | --- |
| `PelletStove(host, *, session=None, timeout=5.0, dialect=None, profile=None, power_guard=900.0)` | Create a client for a hostname or address with optional port. The answer format (dialect) and the register map (profile) are recognised on the first read; force them with `dialect="ram_eep"`, `profile="params_model1"` or your own `Profile`. A forced dialect still chooses its profile from the first answer; a forced profile is used as is, writes included. `timeout`, in seconds, applies to each request and must be positive. `power_guard` is explained under `async_set_power`. |
| `module_model`, `module_name`, `module_signal` | Module model number, name and Wi-Fi level (0–4) sent along with the last register answer, or `None` when the module does not send them (the `params` dialect does). |
| `dialect`, `profile` | Name of the dialect the stove speaks (`"ram_eep"`, `"params"` or `"registers"`), and the `Profile` it is read with, or `None` before the first read. Both may change between two reads (see [Profiles](#profiles)). |
| `async_set_target_temperature(value)`, `async_set_power_level(level)` | Set the room set point or the power level, and return the readback. The set point scale depends on the profile: half degrees with `params_model1`, whole degrees with `ram_eep` and most other `params` boards (see [Profiles](#profiles)). |
| `async_set_room_fan(percent)` | Set the room fan from 50 to 100 % in steps of 5 (`params_model1`). |
| `async_set_water_target_temperature(value)` | Set the water set point of a hydro stove, in whole degrees from 30 to 80 (`params_ravelli_ktr_hydro`), and return the readback. |
| `async_set_standby_mode(enabled)` | Enable or disable the stand-by mode (the stove turns itself off above the set point and lights again below it) and return the readback (`params_model1`). |
| `async_set_fan_level(level)` | Set the room fan level from 1 to 6 (`thermorossi`). |
| `async_get_state(include_diagnostics=True)` | Read the profile's state registers into an immutable `StoveState`. Set `include_diagnostics=False` to skip the profile's diagnostic registers (usage counters and last alarm, where it has them); those fields will be `None`. |
| `async_read(register)`, `async_read_many(registers)` | Read and decode registers; `None` for one that holds no value (`Register.absent`). Batch reads issue one request per register category. |
| `async_write(register, value)` | Validate and write a register, then return the decoded readback. A register of another dialect is refused (`PelletStoveValueError`). |
| `async_set_power(on)` | Send the absolute on or off command of boards that have one (Thermorossi and Ravelli: refused only in alarms and unknown statuses, Ravelli boards lit from off only; a new command replaces a pending one). Otherwise, toggle only when the reported state requires it and return a `PowerCommandOutcome` (`toggled`, `unchanged`, `blocked` or `pending`, plus the state read under the request lock). Unknown states and `TOGGLE_BLOCKED_STATES` (final cleaning, standby, alarms) block toggles. The stove typically reports the new power state a minute or more after a toggle and keeps the old state until then, and a second toggle would cancel the first: until a read confirms the command, `async_set_power` returns `pending` and sends nothing. Lighting or running confirms "on"; final cleaning or off confirms "off" (every shutdown ends with final cleaning); an alarm ends the attempt. The guard is dropped after `power_guard` seconds without confirmation. `toggled` means a command was sent and acknowledged, toggle or absolute. `PelletStovePowerOutcomeUnknownError` means the command was sent without a readable acknowledgement; the guard stays in place. A command that could not leave (connection refused, session closed) raises `PelletStoveConnectionError` and leaves no guard. |
| `async_clear_alarm()` | Clear an alarm as the stove's panel does, by turning it off: the alarm is cleared, the stove runs its final cleaning, then is off and can be lit again. Sends nothing outside alarm states (`blocked`); guarded like a shutdown (`pending` until final cleaning or off). `params_model1` and `thermorossi` profiles; how to clear an alarm on the other boards is not established yet. |
| `pending_power`, `clear_pending_power()` | The requested state of an unconfirmed power command (`True`, `False` or `None`), and a way to forget it after checking the stove. |
| `async_toggle_power()` | Send the raw toggle command, whatever the state of the stove. `async_set_power` then returns `pending` until the activity of the stove changes, or `power_guard` seconds pass. Prefer `async_set_power` when you know the desired state. |
| `async_set_fan_regulation(channel, value)` | Set `fan2` or `fan3` to `off`, `1`–`5`, or `auto` while preserving the other channel, for profiles with a `fan_regulation` register (`ram_eep_micronova`). |
| `async_get_module_info()` | Read the Wi-Fi module's own status (`/ajax/get-status`) into a `ModuleInfo`: firmware version, whether a firmware update is available, Wi-Fi level (0–4) and RSSI. A separate request, never mixed with register reads. Network details of the answer (addresses, network name) are not kept. |
| `async_close()` | Close the client-owned session. The async context manager also closes it. |

A `Register` (exported by `aiowinet`) describes one register: where it is, its
scale and its limits. The registers of each board are in
[`aiowinet.profiles`](https://github.com/docteurzoidberg/aiowinet/tree/main/src/aiowinet/profiles), and those of the stove in use in
`stove.profile`.
The caller remains responsible for an injected `aiohttp.ClientSession`.
Each client sends one request at a time, with an idle gap of at least 100 ms
after a read and 150 ms after a write or power toggle. Polling cannot interrupt
a command's sequence of requests. Use one client per stove to share the queue.

Each profile has its own status table (`StoveStatus`); every code maps to an
`Activity`, and `is_on`, `is_off` and `is_alarm` follow from it. Unknown codes
retain their integer value with a label of `unknown_<code>`, `is_known=False`
and the `unknown` activity. Active heating and ashpan cleaning are both `on`.
An alarm is neither on nor off: the stove stopped and waits for the user.
Every field of `StoveState` but the status is `None` when there is no value:
the profile does not read it (see [Profiles](#profiles)), the stove has no
such probe, or its board did not answer the module (a raw 255 in the `params`
dialect). Hydro stoves fill `water_temperature` and
`water_target_temperature`. In the `ram_eep_micronova` profile, off and unknown
states zero stale power, flue temperature, and fan speed; a fan channel with an
unsupported code is `None`, and the client refuses a write that would
overwrite an unknown setting on the other channel.

Fields of `StoveState`; the [profile tables](#which-profile-for-which-stove) tell
which boards give them:

<!-- state-fields:start (generated by scripts/update_readme.py) -->

| Field | Type | Holds | Column of the profile table |
| --- | --- | --- | --- |
| `power_state` | `StoveStatus` | status, with its `label` and `activity` | Status |
| `alarms` | set of `StoveAlarm` | alarms in progress, empty when there is none | Alarms |
| `last_alarm` | `int` | number of the last alarm, kept after it | Alarms (last alarm) |
| `air_temperature` | `float` | room temperature, °C | Temperatures |
| `target_temperature` | `float` | room set point, °C | Set point |
| `flue_temperature` | `int` | flue gas temperature, °C | Temperatures |
| `water_temperature` | `float` | water temperature, °C | Water |
| `water_target_temperature` | `float` | water set point, °C | Water |
| `power_level` | `int` | heating power asked for (level) | Power |
| `current_power` | `int` | heating power the stove is at (level) | Power |
| `fan_speed` | `int` | flue gas extractor, revolutions per minute | Ventilation |
| `room_fan` | `int` | room fan, % | Ventilation |
| `fan_level` | `int` | room fan (level) | Ventilation |
| `enable_fan` | `bool` | room fan on or off | Ventilation |
| `fan2_regulation` | `FanRegulation` | fan 2: off, level 1–5 or auto | Ventilation |
| `fan3_regulation` | `FanRegulation` | fan 3: off, level 1–5 or auto | Ventilation |
| `standby_mode` | `bool` | stand-by mode enabled | Stand-by |
| `buzzer` | `bool` | buzzer enabled | — |
| `low_pellets` | `bool` | pellet reserve low or empty | — |
| `total_hours` | `int` | hours of use, in total | Counters |
| `partial_hours` | `int` | hours of use since the last reset | Counters |
| `ignition_count` | `int` | number of ignitions | Counters |

<!-- state-fields:end -->

`StoveAlarm` names the alarms, `ALARM_STATES` holds the alarm statuses of
Micronova boards, `FanRegulation` the settings of fans 2 and 3, and
`PowerResult` the outcomes of the power commands; all are exported by
`aiowinet`.

## Discovery

A WiNET module answers the UDP datagram `###discover` (port 1025) with its
address and a stable identifier, `WINET-` followed by 8 hexadecimal digits. The
identifier does not change with the IP address or the module name, so it can
identify a stove, and find it again after its address changed:

```python
from aiowinet import async_discover, async_get_module_id

modules = await async_discover()  # broadcast, listens 2 s
# [DiscoveredModule(host='192.168.1.40', module_id='WINET-0A1B2C3D')]
module_id = await async_get_module_id("192.168.1.40")  # one module
```

`async_get_module_id` sends the datagram again when no answer comes (UDP may
lose it), then raises `PelletStoveConnectionError`, as it does for a host name
that does not resolve. It takes the host given to
`PelletStove` (an HTTP port in it is ignored); an invalid host raises
`PelletStoveValueError`.

## Profiles

A dialect is the shape of the module's answers; a **profile** says what the
registers mean for one kind of stove board: which register holds what, at
which scale, which status table and which alarms apply. Profiles are data
(`Profile`), listed by name in `PROFILES` and defined by family of boards in
`aiowinet.profiles` (`micronova`, `ravelli`, `thermorossi`, and the
`generic` fallback). The client recognises the dialect
and chooses the profile on its first read; `stove.profile` tells which one. It
checks the board again in the answers of the next reads, and before a command
when the last answer is more than a minute old: after an update of the Wi-Fi
module that changes its answers, the profile changes too. One answer that no
longer fits stops the writes; two that agree are needed to write again. A
profile given with `profile=` never changes.

A profile is chosen only when the whole answer looks like the board it was
verified on, not from the `model` number alone: other boards reuse the same
numbers with other registers (a Ravelli AIR-TOUCH answers `model: 1` and keeps
its set point in whole degrees, where the Invicta board uses half degrees). A
board no profile recognises is read with the fallback of its dialect
(`params_generic`, `ram_eep_generic` or `registers_generic`) and a warning: the
values may be wrong, and **nothing is written** (writes and power commands
raise `PelletStoveUnsupportedError`). Pass `profile=` to write anyway, at your
own risk, and please report the board (see [Reporting a new
stove](#reporting-a-new-stove)). Users of aiopelletstove 1.x whose stove answers
with RAM/EEPROM addresses pass `profile="ram_eep_micronova"`: nothing in the
answer of such a stove tells that this map is the right one.

### Which profile for which stove

`python -m aiowinet profiles` lists the dialects and profiles of the installed
version, with the stoves seen answering the way each profile reads
(`--json` for a machine-readable list). It sends nothing to any module. For
each profile it also gives its integration state, computed from the profile
itself: how the board is recognised (from its answers, by name only with
`profile=`, or as the fallback for unknown boards), whether it only reads,
the stove it was verified on, the fake module of `aiowinet.testing` that
answers like the board (`FAKE_MODULES`; from a published real answer or
synthetic), and which functions it reads or writes: status, temperatures, set
point, power level, on/off (toggle, absolute request or register), alarms
(bits, numbers or last alarm) and their clearing, water, ventilation,
stand-by and counters.

<!-- profiles:start (generated by python -m aiowinet profiles --markdown) -->

| Profile | Dialect | Stoves | Recognised | Status | Fake module |
| --- | --- | --- | --- | --- | --- |
| `ram_eep_micronova` | `ram_eep` | Duepi: EVO | by name only (`profile=`) | **verified** on the aiopelletstove 1.x author's stove (model not documented) | `FakeRamEepStove()` (synthetic) |
| `ram_eep_bestove` | `ram_eep` | Bestove | from its answers | experimental, **read only** | `FakeBestoveStove()` (published answer) |
| `ram_eep_generic` | `ram_eep` | any board no other profile recognises | fallback for unknown boards | experimental, **read only** | — |
| `params_model1` | `params` | Invicta: Fontica 8 | from its answers | **verified** on Invicta Fontica 8, module firmware 0.42 | `FakeParamsStove()` (published answer) |
| `params_model0` | `params` | Thermorossi | from its answers | experimental | `FakeParams079Stove()` (published answer) |
| `params_model5_air` | `params` | Stufe a Pellet Italia | from its answers | experimental | `FakeParams017Stove()` (published answer) |
| `params_ravelli_air_rds` | `params` | Ravelli: AIR-RDS board | from its answers | experimental | `FakeRavelliStove("air_rds")` (published answer) |
| `params_ravelli_ktr_air` | `params` | Ravelli: Olympia | from its answers | experimental | `FakeRavelliStove("ktr_air")` (published answer) |
| `params_ravelli_ktr_air_bldc` | `params` | Ravelli: Flexi 7, Ravelli: Flexi 9 | from its answers | experimental | `FakeRavelliStove("ktr_air_bldc")` (published answer) |
| `params_ravelli_ktr_hydro` | `params` | Ravelli: KTR-HYDRO board | from its answers | experimental | `FakeRavelliStove("ktr_hydro")` (published answer) |
| `params_generic` | `params` | any board no other profile recognises | fallback for unknown boards | experimental, **read only** | — |
| `thermorossi` | `registers` | Thermorossi: Slimquadro 9 Evo | from its answers | experimental | `FakeRegistersStove()` (synthetic) |
| `registers_generic` | `registers` | any board no other profile recognises | fallback for unknown boards | experimental, **read only** | — |

What each profile reads and writes:

| Profile | Status | Temperatures | Set point | Power | On/off | Alarms | Alarm clearing | Water | Ventilation | Stand-by | Counters |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `ram_eep_micronova` | `PowerState` | read | **write** | **write** | **write** (toggle) | read (last alarm) | — | — | **write** | read | read |
| `ram_eep_bestove` | `PowerState` | read | read | read | — | read (bits) | — | — | read | — | — |
| `ram_eep_generic` | `PowerState` | read | read | read | — | read (last alarm) | — | — | read | read | read |
| `params_model1` | `PowerState` | read | **write** | **write** | **write** (toggle) | read (bits) | **write** (request) | — | **write** | **write** | — |
| `params_model0` | `PowerState` | read | **write** | **write** | **write** (toggle) | read (bits) | — | — | — | — | — |
| `params_model5_air` | `PowerState` | read | **write** | **write** | **write** (toggle) | read (bits) | — | — | — | — | — |
| `params_ravelli_air_rds` | `RavelliRdsStatus` | read | **write** | **write** | **write** (absolute) | read (numbers) | — | — | read | — | — |
| `params_ravelli_ktr_air` | `RavelliKtrAirStatus` | read | **write** | **write** | **write** (absolute) | read (numbers) | — | — | — | — | — |
| `params_ravelli_ktr_air_bldc` | `RavelliKtrBldcStatus` | read | **write** | **write** | **write** (absolute) | — | — | — | — | — | — |
| `params_ravelli_ktr_hydro` | `RavelliKtrHydroStatus` | read | **write** | read | **write** (absolute) | read (numbers) | — | **write** | — | — | — |
| `params_generic` | `PowerState` | read | read | read | — | — | — | — | — | — | — |
| `thermorossi` | `ThermorossiStatus` | read | **write** | **write** | **write** (register) | read (bits) | **write** (power off) | — | **write** | — | — |
| `registers_generic` | `ThermorossiStatus` | read | read | read | — | — | — | — | — | — | — |

<!-- profiles:end -->

The tables above are generated from the profiles themselves; a test fails when
they are out of date (`python scripts/update_readme.py` rewrites them).
"Verified" means that the map was tried on a real stove of this kind, running,
and that the stove obeyed the commands; a report alone is not enough. Notes per
profile:

- `params_model1`: recognised from `model: 1` with exactly the answer fields
  of firmware 0.42 (`params`, `cat`, `signal`, `bk`, `authLevel`, `model`,
  `name`): an answer with any other field is read only. Room and set
  point in half degrees; room fan 50–100 %, stand-by, buzzer; in alarm, the
  toggle clears the alarm, as the stove's panel does.
- `params_model0`: module model 0 with the default customisation code (65535),
  `isOld` false and the exact register list of category 2, firmware 0.79, from
  a published capture (notarobot63/thermorossi-ha issue 4) and
  Th3ABombs/winet-ha-integration. Scales sent by the module (half degrees
  for the room, whole degrees for the set point); flue temperature read as
  Th3ABombs does, not confirmed (the module's own page does not show it for
  this code); set point, power and the toggle written as the module web
  application does; how to clear an alarm is not established.
- `params_model5_air`: module model 5 with `stoveName` "AIR", firmware 0.17,
  recognised from its exact register list, from diagnostics published in
  notarobot63/thermorossi-ha (set point written from Home Assistant) and
  WieserJulian/WINET-Stove; set point in whole degrees, toggle.
- Ravelli profiles (firmware 0.51): boards AIR-RDS (`model` 7), KTR-AIR (5,
  Olympia), KTR-AIR BLDC (8, Flexi 7 and 9) and KTR-HYDRO (6, hydro),
  recognised from the model and the exact register list of category 2, from
  Greite/ha-ravelli-smart-wifi, whose stoves confirmed the registers and
  commands used here. Set point in whole degrees (41, "MAN", is read and
  never written); room in register 6 on the KTR boards; absolute on and off
  (`key=022&status=1|0`), lit from off only; alarm numbers on KTR-AIR (7 =
  open hatch); extractor speed on AIR-RDS. On KTR-HYDRO, water temperature
  and set point; `power_level` is 0 (MIN) or 1 (MAX) and is never written.
  Not yet: AIR-TOUCH (it also answers `model: 1`) and the other boards.
- `params_generic`: any "params" board no other profile recognises (Ravelli
  AIR-TOUCH and other Ravelli boards, Piazzetta, Extraflame, Stufe a Pellet
  Italia, other firmwares): status, room temperature, set point and power,
  with the scales the module sends (0.79); values may be wrong, and nothing is
  written.
- `thermorossi`: air stoves, recognised from the exact register list of
  category 1 (0 to 23); map from other projects (thermorossi-ha; the
  Slimquadro 9 Evo shares the main registers), firmwares 0.73 and 0.81 reported; status (off),
  set point, power, fan levels 1–5 and flue temperature seen on real stoves by
  other projects, alarms never. One stove was read with aiowinet 0.3.0
  (firmware 0.73, stove off), with the same values as thermorossi-ha; a
  running stove and the commands are still to be tried. Quarter degrees; no
  room probe reads `None`; power written 1–5, since 0 stops some boards, and
  only while the stove is starting or on, since writing it lights some boards;
  low pellets; 17 named alarms, in every status; turning off clears an alarm.
- `registers_generic`: any other "registers" board, such as the IDRA 21 hydro,
  which is turned on and off through the power register (12) and keeps its
  water set point in register 112: status, power and flue temperature; the set
  point read may be wrong, and nothing is written.
- `ram_eep_micronova`: the aiopelletstove 1.x map, for Micronova boards
  answering with RAM/EEPROM addresses (reported: Duepi EVO), chosen with
  `profile="ram_eep_micronova"` only; `ram_eep_generic` reads the same registers
  on any board nobody reported, and writes nothing. Flue
  temperature, current power, fan speed, fans 2 and 3, counters and the last
  alarm code (diagnostics).
- `ram_eep_bestove`: Bestove, recognised from `model: 3` with `ccode` "731";
  category 2 only (alarm bits in RAM 51), from the answer published in
  renebigot/homebridge-plugin-bestove-winet and cesar7delta/homebridge-bestove;
  their writes (set point, power, toggle) are not sent until a Bestove owner
  confirms them through this library.

A stove "reported" in the table was seen by another project with the same
answers; the library has not been tried on it. If the stove you use is
missing, or a value looks wrong, please open an issue with a module report
(see [Reporting a new stove](#reporting-a-new-stove)).

Each board numbers its statuses its own way: a profile's status table
(`StoveStatus`, `PowerState` for Micronova boards) gives each code a label and
an `Activity` (off, starting, on, shutting down, standby, alarm, unknown), and
the power commands reason on activities only. A profile also says how the
board is turned on and off (`power`: `PowerToggle`, `PowerRequests` or
`PowerSwitch`, each with the activities it is sent from), how an alarm is
cleared (`alarm_clear`: a request, or `CLEAR_BY_POWER_OFF`) and how alarms
are reported (`alarm_register`: `AlarmBits` or `AlarmCodes`).

To try a stove the library does not know yet, build a `Profile` (for
instance with `dataclasses.replace` on a close one) and pass it as
`profile=`; each register it reads fills the `StoveState` field of its name (or
of its `field`), `absent` lists the raw values that mean "no value". A profile
that does not hold together (the status, set point or power is not read, a
register fills no field, clearing by power off without an absolute command...) is
refused when it is built, with `PelletStoveValueError`. Once it works, please
propose it upstream.

## Testing your code

`aiowinet.testing` serves fake modules over real HTTP on a local port,
so integration tests run the real client stack without a stove:

```python
from aiowinet import PelletStove
from aiowinet.testing import FakeParamsStove


async def test_reads_the_stove() -> None:
    async with FakeParamsStove() as fake, PelletStove(fake.host) as stove:
        fake.power_state = 4
        state = await stove.async_get_state()
        assert state.power_state.is_on
```

There is one fake module per profile; `aiowinet.testing.FAKE_MODULES` gives,
for each profile name, its class, its arguments and whether its register
answers are a published real answer (`aiowinet.testing.captures`, with their
sources) or synthetic (`aiowinet.testing.synthetic`):

| Fake module | Profile | Register answers |
| --- | --- | --- |
| `FakeParamsStove` | `params_model1` | categories 2 and 11 of an Invicta Fontica 8, taken in stand-by |
| `FakeParams079Stove` | `params_model0` (module model 0, firmware 0.79) | category 2 and settings of a published capture |
| `FakeParams017Stove` | `params_model5_air` (module model 5, firmware 0.17) | published |
| `FakeRavelliStove(board)` | Ravelli profiles; `board` is `"air_rds"`, `"ktr_air"`, `"ktr_air_bldc"` or `"ktr_hydro"` | published |
| `FakeRegistersStove` | `thermorossi` | synthetic |
| `FakeRamEepStove` | `ram_eep_micronova` | synthetic |
| `FakeBestoveStove` | `ram_eep_bestove` | published |

They record the requests they receive and can reproduce quirks of real
modules: stray data after the JSON body
(`trailing_data`), an answer for another category (`wrong_category`), stale
values (`freeze()`), slow answers (`delay`), HTTP errors (`status`), answers
that are not valid HTTP (`invalid_http`) and rejected commands
(`toggle_body`).
The fakes also answer discovery on 127.0.0.1, port `fake.discovery_port`,
with `fake.module_id`; `discovery_answers = False` makes them silent. They
answer the module settings (`key=019`) with `fake.settings` and the REST
endpoints with `fake.api_answers` (by path, such as `/api/global`); both
answer `{"result": false}` by default, as firmware 0.42 does.

## Reporting a new stove

To help support a stove that does not work yet, run a module report and attach
the file to a ["New stove" issue](https://github.com/docteurzoidberg/aiowinet/issues/new?template=new-stove.yml),
with the stove brand and model and what its panel showed:

```sh
pip install -U "aiowinet>=0.4.1"
python -m aiowinet report 192.168.1.40 -o winet-report.json
```

The report only reads: the module status, its settings (`key=019`), register
categories 0 to 12 (`key=020`) and the two read-only REST endpoints
(`GET /api/global`, `GET /api/id`). It never sends a command, and sends one
request at a time, at most two per second. The file keeps numbers, and text
only under a few known keys (firmware version, stove name, codes, module clock):
Wi-Fi passwords, network names, addresses, the name given to the module and any
text the library does not know are replaced by `<redacted>`. Check the file
before you share it all the same. Do not share a report made with an older
version: 0.3.0 could leave the module's address or part of an answer in it, and
0.4.0 the name of the module, or part of an answer that is not valid JSON
(possibly a network name or a password).
`--categories 2,11` reads fewer categories. Each read is shown as it is made;
when nothing answers the first two, the command stops with exit code 1. For a
stove in operation, a second report taken while it runs helps too.

The summary at the top of the report, also printed when the command ends,
names the dialect and the profile the library would read the stove with:
a name ending in `_generic`, with `profile_writable` false, means the board is
not recognised yet and would only be read. `candidates` lists the stoves seen
answering the same way (`Profile.stoves`): your stove is likely one of them,
or a close relative, but only `profile_verified` means the library was tried
on a real stove.

## Errors

| Error | Meaning |
| --- | --- |
| `PelletStoveError` | Base class for client and protocol errors |
| `PelletStoveConnectionError` | Transport failure or timeout: the stove could not be reached, or nothing could be sent (session closed) |
| `PelletStoveResponseError` | HTTP error status, redirect (never followed), or malformed, incomplete, or rejected response |
| `PelletStoveRejectedError` | Explicit rejection by the stove; a `PelletStoveResponseError` |
| `PelletStovePowerOutcomeUnknownError` | A power command was sent but its acknowledgement was lost or unreadable |
| `PelletStoveReadOnlyError` | Attempted write to a read-only register |
| `PelletStoveUnsupportedDialectError` | The stove answers in a format this version cannot read; a `PelletStoveResponseError` |
| `PelletStoveUnsupportedError` | The operation is not available with the stove's profile, or the profile only reads (a board that is not recognised) |
| `PelletStoveValueError` | Invalid host, unsupported or out-of-range input, or a register of another dialect; also a `ValueError` |

## Compatibility

Requires Python **3.11 or later**, `aiohttp>=3.9,<4` and `yarl>=1.9,<2`. CI tests Python 3.11,
3.12, 3.13, and 3.14. The package includes type information.

The stove's Wi-Fi module and firmware must expose the local HTTP form API
and answer in one of the dialects of this package (`ram_eep`, `params`,
`registers`). The board is recognised from its answers, never from a model
name: each profile has a signature (fields of the answer, register list) or
is chosen by name, and in every dialect a board no profile recognises is only
read (see [Profiles](#profiles)).
`params_model1` was verified on a real stove (Invicta Fontica 8, module
firmware 0.42) and `ram_eep_micronova` is the map of aiopelletstove 1.x; the
other profiles come from answers published by other projects. The status
category is read last, because these modules seem to refresh from the stove
only the categories they are asked for; the first state read reuses the
categories read to recognise the board (category 2, and 1 in `registers`).
Requests use plain HTTP with no login handshake or internal retries. A
timeout applies to each request, so operations spanning several categories
can take longer than one timeout.

## Contributing

See [CONTRIBUTING.md](https://github.com/docteurzoidberg/aiowinet/blob/main/CONTRIBUTING.md) for development and test instructions,
[CHANGELOG.md](https://github.com/docteurzoidberg/aiowinet/blob/main/CHANGELOG.md) for release notes, and
[SECURITY.md](https://github.com/docteurzoidberg/aiowinet/blob/main/SECURITY.md) for private vulnerability reporting.

## License

[MIT](https://github.com/docteurzoidberg/aiowinet/blob/main/LICENSE).
