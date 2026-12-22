# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this project uses
[Semantic Versioning](https://semver.org/).

## [0.5.0] - 2026-12-23

The client follows a board that changes its answers, and a power command that
could not leave no longer blocks the next one. Most programs need no change;
check yours if it keeps `PelletStove.profile` in a variable, passes `timeout=0`,
catches `RuntimeError` for a closed session, or calls `async_report`.

### Added

- `async_report(progress=...)`: a function called before each read.
- `Register.zero_is_zero`: a raw 0 is the value 0, whatever the offset.

### Changed

- **The board is recognised again while the client lives**, from the answers it
  already reads. After a module update that changes the scales or the
  registers, the client used to keep the old profile, and could have written a
  set point twice too high; it now changes profile at the next read, and
  before a write or a power command when the last answer is more than a
  minute old (one more read). Conversely, one odd first answer no longer
  leaves the stove read only until a new client is made. One answer is enough to
  stop writing, two that agree are needed to write again. `PelletStove.profile`
  may therefore change between two reads; a profile given with `profile=` never
  does.
- After `async_toggle_power`, `async_set_power` returns `PENDING` until the
  activity of the stove changes (or `power_guard` seconds pass): a second toggle
  would have cancelled the first one.
- Redirects are no longer followed: an answer 3xx is a `PelletStoveResponseError`.
  A command is never sent again to another address.
- `timeout` must be positive (`PelletStoveValueError`): 0 meant no limit at all.
- A closed session raises `PelletStoveConnectionError`, not `RuntimeError`.
- `async_report` raises `PelletStoveConnectionError` when nothing answers its first
  two reads; it used to return a report made of errors only.
- `Dialect` has one more attribute, `memories`.

### Fixed

- A connection refused by the module while a power command is sent raises
  `PelletStoveConnectionError` and leaves no guard: nothing was sent. It used to
  raise `PelletStovePowerOutcomeUnknownError` and to block the next power
  command for 15 minutes. The same goes for a command cancelled before it was
  sent.
- `async_write` refuses a register of another dialect
  (`PelletStoveValueError`) before sending anything, and `PelletStove` a profile
  that has one: the number of an EEPROM register was written as the setting that
  has this number on a `params` board.
- Quarter degrees (Thermorossi) read with two decimals: 20.25 used to read 20.2,
  a value the library then refused to write back. Scales such as 0.1, which a
  module may send, are written back as well.
- The extractor of a Ravelli AIR-RDS board reads 0 when it is stopped in any
  status, not 250 rpm while lighting.
- `async_get_module_id` and `async_discover` no longer block the event loop while
  a host name is looked up.
- `ram_eep_micronova` says where it comes from: aiopelletstove 1.x, by Voluzi.
- `python -m aiowinet report` shows each read, gives up after two reads when
  nothing answers at the address (exit code 1) instead of writing an empty report
  a minute and a half later, and checks that the output file can be written before
  it reads. Its standard output is plain ASCII, for Windows consoles.

### Documentation

- README: a table of the fields of `StoveState`, and full links, which also work on
  the PyPI page.
- An issue form for a new stove, or for a value read wrong.
- A profile is "verified" only once a running stove was read right and a write of
  each kind was confirmed by its owner.

## [0.4.1] - 2026-12-23

A safety release: reports made to be shared no longer carry private details,
and a stove the library does not know is never written to, whatever its dialect.
**Upgrade before you make a report.** Two boards lose their commands: see "Boards
nobody reported" if your stove answers with RAM/EEPROM addresses, or if it is a
module model 0 with `isOld: true`.

### Security

- `python -m aiowinet report` could still leave private details in the file: the
  text of an answer that is not valid JSON (a network name with a quote in it,
  or a cut `/api/id` answer with a password), the name given to the module, the
  address of its access point, and any text under a key the library does not
  know. The report now keeps numbers, and text only under a few known keys; an
  answer that is not JSON is described (`not_json`: length, first character,
  place of the error) instead of quoted (`text`). Check the reports made with
  0.4.0 and older before sharing them.
- **Boards nobody reported could be written to** in the `registers` and `ram_eep`
  dialects, against what 0.4.0 announced. On a Thermorossi IDRA 21 (hydro),
  `async_set_power_level` would have lit a stove that is off. Every dialect now
  has a read-only fallback:
  - `registers`: `thermorossi` is recognised from its category 1 registers (0 to
    23, air stoves); any other board gets `registers_generic`.
  - `ram_eep`: a board that is not a Bestove gets `ram_eep_generic`, which reads
    what `ram_eep_micronova` reads. **To keep writing to such a stove, pass
    `profile="ram_eep_micronova"`.**
  - `params_model0` also needs `isOld: false` and the exact register list of the
    board it is known from; other model 0 boards get `params_generic`.

### Changed

- With the `thermorossi` profile, `async_set_power_level` reads the status first
  and raises `PelletStoveUnsupportedError` unless the stove is starting or on
  (`Profile.power_level_may_light`).
- `Dialect` has two more attributes, `fallback` and `detection_category`; a
  dialect with a single profile no longer skips recognition.
- `python -m aiowinet profiles --json`: `recognition` is `signature`, `by_name`
  or `fallback` (`only_profile` is gone).
- The fake modules are closer to the real ones: answers without
  `Content-Length` (`close_delimited`), a write to a register that is not served
  is refused, the toggle is refused in stand-by on firmware 0.42
  (`toggle_refused_in`), and `FakeRegistersStove` serves the 24 registers of an
  air stove.
- A release is published only when its tag matches the version and the whole
  suite passes on every supported Python.

## [0.4.0] - 2026-12-22

New stoves are supported (Ravelli, module models 0 and 5, Bestove read only),
and a board the library does not recognise is never written to. Several names
moved: see Breaking changes before upgrading.

### Breaking changes

What the client does:

- **A board that is not recognised is only read.** It used to get
  `params_model1`; it now gets `params_generic`, with a warning, and writes,
  power commands, the raw toggle and alarm clearing raise
  `PelletStoveUnsupportedError` without sending anything. Pass `profile=` to
  choose a profile and write anyway.
- **`params_model1` is recognised from the whole answer, not from `model: 1`
  alone**: exactly the fields of firmware 0.42 (`params`, `cat`, `signal`,
  `bk`, `authLevel`, `model`, `name`). A Ravelli AIR-TOUCH also answers
  `model: 1`, with other registers and scales. A module update that adds a
  field makes the stove read only until a new version knows it.
- In the `params` dialect, a raw 255 (the stove board did not answer the
  module) reads as `None` for the temperatures, set points, power, room fan,
  stand-by mode and buzzer, instead of 127.5 °C or power 255. `async_read` and
  `async_read_many` may return `None`, and a write whose readback is absent
  raises `PelletStoveResponseError`.
- `async_set_fan_regulation` raises `PelletStoveUnsupportedError` for every
  profile without fans 2 and 3; a new client on a `params` stove used to raise
  `PelletStoveResponseError`.
- `async_get_module_id` raises `PelletStoveValueError` for an invalid host
  instead of a bare `ValueError`, and refuses a path, like `PelletStove`.

Names and types:

- `StoveState` takes keyword arguments only, and every field but `power_state`
  is optional (`None` by default).
- `aiowinet.registers` is removed. `Register` is exported by `aiowinet`; the
  `ram_eep` registers are in `aiowinet.profiles.micronova` with a `RAM_EEP_`
  prefix (`registers.POWER_LEVEL` is now `RAM_EEP_POWER_LEVEL`); the encoding
  helpers are private.
- Profiles, status tables and registers moved from `aiowinet.dialects` and
  `aiowinet.models` to `aiowinet.profiles`, one module per family of boards
  (`micronova`, `ravelli`, `thermorossi`, `generic`). `PowerState`,
  `ALARM_STATES` and `TOGGLE_BLOCKED_STATES` are still importable from
  `aiowinet`. Register constants are named after their family and register
  (`PARAMS_AIR_TEMPERATURE`, was `dialects.params.ROOM_TEMPERATURE`). Profile
  names and `Register.name` values are unchanged.
- The dialect objects are `RAM_EEP_DIALECT`, `PARAMS_DIALECT` and
  `REGISTERS_DIALECT` (were `RAM_EEP`, `PARAMS`, `REGISTERS`), and a dialect no
  longer builds the state (`build_state`): the profile says how.
- `Profile` has one field per concern:
  - `power` (`PowerToggle`, `PowerRequests`, `PowerSwitch` or `None`) replaces
    `power_switch` and `power_toggle_request`;
  - `alarm_clear` (a request or `CLEAR_BY_POWER_OFF`) replaces
    `alarm_clear_request` and `PowerSwitch.off_clears_alarm`;
  - `alarm_register` (`AlarmBits` or `AlarmCodes`) replaces `alarm_bits`,
    `alarm_names` and `alarms_in_every_status`.
- A profile that does not hold together is refused when it is built
  (`PelletStoveValueError`): the status, set point, power or alarm register is
  not read, a register fills no field of the state or the same one as another,
  alarms are cleared by power off without an absolute command, alarm bits have
  no names.
- Removed: `aiowinet.const.CATEGORY_COMMON`, `CATEGORY_DIAGNOSTICS` and
  `CATEGORY_PREFERENCES`; `aiowinet.models.POWER_STATE_LABELS` and `ON_STATES`
  (use `StoveStatus.label` and `is_on`); `aiowinet.dialects.params.decode_alarms`
  (use `Profile.decode_alarms`); `aiowinet.dialects.PLANNED_DIALECTS`.
  `aiowinet.report.API_KEY_GET_SETTINGS` moved to `aiowinet.const`.

Fake modules (`aiowinet.testing`):

- The register answers moved to `aiowinet.testing.captures` (answers of real
  modules, each with its source) and `aiowinet.testing.synthetic` (written by
  hand); the fake modules are still imported from `aiowinet.testing`.
- `FakeParamsStove` answers what a real Invicta Fontica 8 answered in stand-by,
  instead of made-up values: status 7 until a test sets `power_state`, room and
  set point at 21 °C, buzzer on.
- `FakeParams079Stove` no longer answers `bk` and `authLevel`, and its settings
  are the real `key=019` answer of the same module.
- `set_register` raises `ValueError` for a memory or a register the module does
  not serve; it used to change nothing.

### Added

- Ravelli profiles (experimental), firmware 0.51, from
  Greite/ha-ravelli-smart-wifi (MIT) and the answers its users published:
  - `params_ravelli_air_rds` (board 7), `params_ravelli_ktr_air` (board 5,
    Olympia) and `params_ravelli_ktr_air_bldc` (board 8, Flexi 7 and 9);
  - `params_ravelli_ktr_hydro` (board 6): water temperature and set point;
    its power level is read and never written.

  Set points in whole degrees (81 and 41, "MAN", are read and never written);
  absolute on and off, sent to light the stove from off only.
- `params_model0` profile (experimental): module model 0 with firmware 0.79 and
  the default customisation code (65535), from a capture published in
  notarobot63/thermorossi-ha issue 4 and the documentation of
  Th3ABombs/winet-ha-integration. How to clear an alarm is not known yet.
- `params_model5_air` profile (experimental): module model 5 with `stoveName`
  "AIR" and firmware 0.17, from diagnostics published in
  notarobot63/thermorossi-ha and WieserJulian/WINET-Stove.
- `ram_eep_bestove` profile (experimental, **read only**): recognised from
  `model: 3` with `ccode` "731", from renebigot/homebridge-plugin-bestove-winet
  and cesar7delta/homebridge-bestove (Apache-2.0). Nothing is written until a
  Bestove owner confirms the writes of those plugins.
- Water of hydro stoves: `StoveState.water_temperature` and
  `water_target_temperature`, `PelletStove.async_set_water_target_temperature()`.
- `python -m aiowinet profiles` (`--json`, `--markdown`): the profiles this
  version knows, the stoves seen answering that way, how each board is
  recognised, what is read or written, and whether a real stove confirmed it.
  The profile tables of the README are generated from it.
- The module report names the profile the stove would be read with (`profile`),
  whether it may be written to (`profile_writable`), whether a real stove
  confirmed it (`profile_verified`) and the stoves answering that way
  (`candidates`).
- To describe a board: `Profile.matches`, `writable`, `stoves` and
  `fan_regulation`; `Register.field`, `absent` (raw values that mean "no
  value"), `zero_in` (when the board keeps a stale value) and `raw_max`;
  `AlarmBits.high_register`.
- `aiowinet.testing`: `FakeRavelliStove`, `FakeParams017Stove`,
  `FakeBestoveStove`, `FAKE_MODULES` (the fake module of each profile),
  `FakeStove.registers_answer()` and `invalid_http`, and
  `FakeParamsStove(base_fields=...)`.

### Changed

- A forced dialect (`dialect="params"`) still chooses its profile from the first
  answer of category 2. When the first call writes, the client reads that
  category first, for the dialects with several profiles.
- `PowerSwitch` checks its values against its register when it is built; they
  used to bypass every check.
- `yarl`, imported by the package, is now a declared dependency.

### Fixed

- **The module report no longer leaks what it promises to remove.** The `error`
  of a failed read quoted the address of the module and, when the answer was
  not valid HTTP, the start of that answer (for `/api/id`, possibly a Wi-Fi
  password). It now gives the kind of error only. Addresses are also removed
  from answers that are not JSON. **Check the `error` fields of a report made
  with 0.3.0 before you share it.** Reported by notarobot63 (thermorossi-ha
  issue 6).
- On firmware 0.79, reading the full state no longer fails on the preferences
  of category 11, which these modules do not answer.
- `FakeRegistersStove` answers like a real module with firmware 0.73: invalid
  HTTP from `/api/global` and `/api/id`.

## [0.3.0] - 2026-12-14

### Added

- `python -m aiowinet report HOST`: a read-only report of a module (status,
  settings, register categories, REST endpoints) as one JSON file, with
  passwords, network names and addresses removed, to support new stoves
  (`aiowinet.report`).
- `aiowinet.testing.FakeParams079Stove`: a module model 0 with firmware 0.79
  (category 2 from a capture by notarobot63/thermorossi-ha). Every fake answers
  the module settings (`settings`, `key=019`) and the REST endpoints
  (`api_answers`, `GET /api/...`), and records the method and path of every
  request (`paths`).

## [0.2.0] - 2026-12-02

### Added

- `async_set_standby_mode(enabled)` and `Profile.standby_mode`: enable or disable the
  stand-by mode (register 52 of `params_model1`, written like the module's own web
  application; verified on an Invicta Fontica 8 with module firmware 0.42).

## [0.1.0] - 2026-12-01

First release under the name **aiowinet** (`pip install aiowinet`, `import aiowinet`), a fork
of aiopelletstove 1.1.0. Changes since aiopelletstove 1.1.0 are listed below; the breaking ones
are marked **Breaking**.

Not included yet from aiopelletstove 1.2.0: reading each category twice with a settle delay,
and the cache of preferences and diagnostics. They are planned with a measurement of how WiNET
modules refresh their categories, for every dialect. The status category is read last, as in
1.2.0.

### Added

- The `params` dialect (`aiowinet.dialects.params`), spoken by WiNET
  modules of Invicta, Ravelli, Piazzetta and other stoves: room temperature,
  status, set point in half degrees, power level, stand-by mode, buzzer, room
  fan in percent, and the alarms decoded from register 3 (`StoveAlarm`,
  `StoveState.alarms`). Register map of module model 1, verified on an Invicta
  Fontica 8 with module firmware 0.42; request bodies are identical to the module's
  own web application. The status category is read last. An answer for
  another category than the one asked for is rejected.
- Profiles: the register map of one kind of stove board, as data (`Profile`,
  `PROFILES`), separate from the dialect (the shape of the answers). The
  existing maps become the `ram_eep_micronova` and `params_model1` profiles,
  chosen automatically; `PelletStove(profile=...)` forces one by name or takes
  a profile built by the caller, to try a new stove without a new release.
- `StoveStatus` and `Activity`: each profile has its own status table, whose
  codes map to a common activity; `PowerState` is the Micronova table. Power
  commands and the guard reason on activities, so that boards with another
  numbering need no change in the client. A start is now also confirmed by
  ashpan cleaning (activity "on"), not only by the lighting and running
  statuses.
- The `registers` dialect and the `thermorossi` profile, **experimental**:
  Thermorossi boards, from the register map of notarobot63/thermorossi-ha
  (MIT). Reads the status (`ThermorossiStatus`, its own 0-9 table), set point,
  room temperature (`None` without a room probe), power level, fan level, flue
  temperature, low pellets and 17 alarms over registers 8 and 9.
  `FakeRegistersStove` in `aiowinet.testing`.
- `PowerSwitch`: boards with an absolute on/off command instead of the toggle.
  Thermorossi boards write `0x5A00` (on) or `0xA500` (off) to register 1, as
  thermorossi-ha does; turning off also clears an alarm, so
  `async_clear_alarm` uses it there. `async_set_power` sends it in every
  status but alarms and unknown statuses; the command is tracked as pending
  like a toggle, but a new command replaces a pending one instead of being
  refused, since it cannot cancel it by mistake. Boards without a toggle
  refuse `async_toggle_power` (`PelletStoveUnsupportedError`).
- `params` dialect: the scales some firmwares (0.79) send with the values,
  `tempDiv`, `setTempDiv` and `numPower`, are applied to the room
  temperature, the set point and the highest power level, as the module web
  application does (reported by notarobot63/thermorossi-ha). Without them
  (firmware 0.42), the profile's own scales apply. `key=019` is not read:
  firmwares 0.42 and 0.43 answer it with `{"result": false}`. A customisation
  code other than the default 65535 is logged as a warning, since statuses
  and alarms may then be named wrongly.
- `async_set_fan_level()` (Thermorossi fan level 1 to 6). The Thermorossi
  power level is written from 1 to 5 only: on some of these boards 0 stops the
  stove, and a level setting must not double as an off command.
- `StoveState.fan_level` and `StoveState.low_pellets`; `StoveAlarm` gains the
  Thermorossi alarms and `UNKNOWN`, reported for a set bit a profile does not
  name.
- `aiowinet.dialects.rest_api` documents the local REST `/api` of some
  firmwares (a separate transport, not served by firmware 0.42).
- `aiowinet.testing`: fake RAM/EEPROM and `params` modules served over
  real HTTP, for tests of the library and of the applications that use it.
  They record requests and reproduce quirks of real modules: stray data after
  the JSON body, an answer for another category, stale values, slow answers,
  HTTP errors and rejected commands.
- `module_model`, `module_name` and `module_signal`: the module model number,
  name and Wi-Fi level sent along with register answers (`params` dialect).
- `async_get_module_info()` and `ModuleInfo`: firmware version, firmware update
  availability, Wi-Fi level and RSSI of the module, from `/ajax/get-status`.
  The IP addresses and network name of that answer are not kept.
- `async_clear_alarm()`. In alarm the stove is neither on nor off: it stopped
  burning and waits for the user, and the only way out is to turn it off,
  which clears the alarm and starts the final cleaning; the stove then goes to
  off and can be lit again. Version 1 refuses every power command in alarm, so
  a user had to walk to the stove. Allowing `async_set_power(False)` in alarm
  would blur two intents, "stop heating" and "acknowledge this alarm", so a
  dedicated method keeps `async_set_power` unchanged (still `blocked` in
  alarm), makes the intent explicit, sends nothing unless the status read under
  the request lock is an alarm, and lets each dialect use its own mechanism:
  the power toggle in the `params` dialect, verified on an Invicta Fontica 8
  with module firmware 0.42. The mechanism of the `ram_eep` dialect is not
  established yet: it raises `PelletStoveUnsupportedError` for now.
- `async_set_target_temperature`, `async_set_power_level` and
  `async_set_room_fan`, which use the registers of the stove's dialect.
- Dialect detection: the answer format is recognised on the first read, and
  `PelletStove.dialect` names it. `PelletStove(..., dialect="ram_eep")` skips
  detection. A module that answers in a known format not supported yet
  (`registers`) raises `PelletStoveUnsupportedDialectError` naming it.
- `PowerState.is_off` and `PowerState.is_alarm`, and `ALARM_STATES`: an alarm
  is neither on nor off.
- **Breaking:** `PowerResult.PENDING`. After a toggle, `async_set_power`
  returns `pending` and sends nothing until a read confirms the command:
  lighting or running confirms "on"; final cleaning or off confirms "off",
  since every shutdown ends with final cleaning; an alarm ends the attempt.
  Intermediate statuses keep the command pending. The guard is dropped after
  `power_guard` seconds (default 900) without confirmation, or by
  `clear_pending_power()`; `pending_power` tells what is pending. A lost
  acknowledgement keeps the guard. Version 1 left this to every caller, and a
  second toggle cancels the first.
- `PelletStoveUnsupportedError` for operations a dialect does not have, such
  as the fan regulation outside the RAM/EEPROM dialect.
- `aiowinet.dialects`: the answer format of the module ("dialect") is now
  a separate layer. The current RAM/EEPROM register map moves to
  `aiowinet.dialects.ram_eep`; `aiowinet.registers` still exports
  every name it exported before, so existing imports keep working. This
  prepares support for the other formats spoken by WiNET modules.
- `Register.raw_check`, an optional check on the raw value to write, used by
  the packed fan regulation register.

### Changed

- `async_get_state` reads the category of the status last (from the second call: the
  first one reuses the category read to detect the dialect).
- **Breaking:** `StoveState.target_temperature` is a `float`: other dialects
  set it in half degrees.
- **Breaking:** `StoveState.flue_temperature`, `current_power`, `fan_speed`,
  `standby_mode`, `buzzer` and `enable_fan` may be `None`, for dialects that
  do not have them. The RAM/EEPROM dialect always sets them.
- A client that does not know its dialect yet reads category 2 before its
  first write, to recognise it.
- **Breaking:** `StoveState.air_temperature` may be `None`, for stoves
  without a room probe.
- **Breaking:** `StoveState.power_state` and `PowerCommandOutcome.state` are
  typed `StoveStatus`, the base of every status table; with the existing
  profiles they are still `PowerState` members. Dialect objects no longer carry
  registers (`power_state`, `target_temperature`, `power_level`, `room_fan`,
  `alarm_clear_request`, `state_registers`): profiles do, and `build_state`
  takes the profile.
- Development: every test runs against the fake modules of
  `aiowinet.testing` instead of aioresponses, which does not support
  aiohttp 3.14 (pnuckowski/aioresponses#289). The development extra no longer
  holds aiohttp below 3.14, so CI tests the aiohttp version Home Assistant
  ships.
- An HTTP error status (4xx or 5xx) now raises `PelletStoveResponseError`
  instead of `PelletStoveConnectionError`, with the status in the message. The
  stove was reached and answered; only transport failures and timeouts remain
  connection errors. Callers that retry on connection errors no longer retry a
  request the stove refused. A power toggle answered with an HTTP error still
  raises `PelletStovePowerOutcomeUnknownError`.

### Fixed

- Accept a response whose JSON body is followed by stray data. Some WiNET
  modules append bytes after the JSON document, such as the start of another
  HTTP response; the first JSON value is now used and the rest is ignored
  (logged at debug level). Previously the request failed with
  `PelletStoveResponseError`.

## [1.1.0] - 2026-11-19

### Changed

- Each client sends one request at a time and waits at least 100 ms after a read
  or 150 ms after a write or toggle before sending the next request. Polling
  cannot interleave with a command's requests.
- `async_set_power` returns a `PowerCommandOutcome` with the result and the
  power state read under the request lock.
- `async_set_power` no longer toggles in standby or alarm states, where the
  effect of the toggle is undocumented.
- `async_set_power` raises `PelletStovePowerOutcomeUnknownError` when the
  toggle was sent but its acknowledgement was lost or unreadable, and
  `PelletStoveRejectedError` (a `PelletStoveResponseError`) when the stove
  rejects a request.

## [1.0.0] - 2026-11-18

### Added

- Typed async register reads, validated writes, and power and fan controls.
- Immutable state snapshots, optional diagnostics, and specific exception types.
- Keep supported readings available when a power code, fan code, or Boolean
  reading is outside the usual range. Writes still validate their inputs.
- Block absolute power toggles for unknown power states and zero stale readings.

[0.5.0]: https://github.com/docteurzoidberg/aiowinet/releases/tag/v0.5.0
[0.4.1]: https://github.com/docteurzoidberg/aiowinet/releases/tag/v0.4.1
[0.4.0]: https://github.com/docteurzoidberg/aiowinet/releases/tag/v0.4.0
[0.3.0]: https://github.com/docteurzoidberg/aiowinet/releases/tag/v0.3.0
[0.2.0]: https://github.com/docteurzoidberg/aiowinet/releases/tag/v0.2.0
[0.1.0]: https://github.com/docteurzoidberg/aiowinet/releases/tag/v0.1.0
[1.1.0]: https://github.com/voluzi/aiopelletstove/tree/v1.1.0
[1.0.0]: https://github.com/voluzi/aiopelletstove/tree/v1.0.0
