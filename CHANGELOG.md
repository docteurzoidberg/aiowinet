# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Changed

- **"params" boards are recognised from the whole answer, not from `model`
  alone.** `params_model1` is chosen only for `model: 1` with exactly the
  answer fields of firmware 0.42 (`params`, `cat`, `signal`, `bk`,
  `authLevel`, `model`, `name`; `bk` required): a Ravelli AIR-TOUCH board
  also answers `model: 1`, with other registers and scales. An answer with
  any other field is read only, even a field never seen before, so a module
  update that adds one makes the stove read only until a new version knows
  it. Each other profile recognises its own boards (see Added); a board
  no profile recognises is read with the new `params_generic` profile instead
  of `params_model1`, with a warning.
- **A board that is not recognised is never written to.** `params_generic` is
  read only (`Profile.writable` is false): writes, power commands, the raw
  toggle and alarm clearing raise `PelletStoveUnsupportedError` without
  sending anything. Pass `profile=` to choose a profile and write anyway.
- A forced dialect (`dialect="params"`) still chooses its profile from the
  first answer of category 2; before that answer, `stove.profile` shows the
  dialect's default profile. When the first call writes, the client reads
  category 2 first. Dialects with one profile are unchanged.
- On firmware 0.79, the full state no longer fails on the preferences of
  category 11: these boards are read with `params_model0` or
  `params_generic`, which read category 2 only.
- **Breaking:** `async_get_module_id` raises `PelletStoveValueError` (a
  `PelletStoveError`) for an invalid host, instead of a bare `ValueError`,
  and applies the host rules of `PelletStove` (a path is refused).
- **Breaking:** removed unused names: `aiowinet.const.CATEGORY_COMMON`,
  `CATEGORY_DIAGNOSTICS` and `CATEGORY_PREFERENCES`,
  `aiowinet.models.POWER_STATE_LABELS` and `ON_STATES` (use
  `StoveStatus.label` and `is_on`), `aiowinet.dialects.params.decode_alarms`
  (use `Profile.decode_alarms`) and `aiowinet.dialects.PLANNED_DIALECTS`
  (always empty).
- `aiowinet.report.API_KEY_GET_SETTINGS` moved to `aiowinet.const`, with the
  request paths (`PATH_GET_REGISTERS`, `PATH_SET_REGISTER`).
- `yarl`, imported by the package, is now a declared dependency.
- **Breaking:** `Profile` has one field per concern, and refuses at
  construction a profile that does not hold together
  (`PelletStoveValueError`). Requests sent to the stove are unchanged.
  - On and off: `power`, one of `PowerToggle` (the default, with its
    request), `PowerRequests` or `PowerSwitch`, or `None` when it is not
    known; it replaces `power_switch`, `power_toggle_request` (and the
    unreleased `power_requests`). The statuses a command is sent from are
    data (`on_from`, `off_from`; Ravelli boards are lit from off only);
    alarms and unknown statuses are always left out.
  - Alarm clearing: `alarm_clear`, a request or `CLEAR_BY_POWER_OFF` (the
    off value of an absolute `power` command); it replaces
    `alarm_clear_request` and `PowerSwitch.off_clears_alarm`.
  - Alarms: `alarm_register`, an `AlarmBits` (register, names of the bits,
    `in_every_status`) or an `AlarmCodes` (register, table of numbers); it
    replaces `alarm_bits`, `alarm_names`, `alarms_in_every_status` (and the
    unreleased `alarm_codes`).
  - Checked at construction: the status, set point, power level and alarm
    registers are in `state_registers`; each register read fills one field of
    the state (a custom `params` profile without a room temperature used to
    fail with a `KeyError` when the state was read: it reads `None`); clearing by power off needs an
    absolute command; alarm bits need names.
- **Breaking:** profiles, status tables, registers and board signatures moved
  to `aiowinet.profiles`, one module per family of boards (`micronova`:
  the Micronova status table and alarms, the `ram_eep` maps and the `params`
  maps of module models 1, 0 and 5; `ravelli`; `thermorossi`; `generic`, the
  read-only fallback); `aiowinet.dialects` keeps the answer formats only.
  `PowerState`, `ALARM_STATES` and `TOGGLE_BLOCKED_STATES` moved from
  `aiowinet.models` to `aiowinet.profiles.micronova` (still importable from
  `aiowinet`). Register constants are named after their family and their
  `Register.name` (`PARAMS_AIR_TEMPERATURE`, was `dialects.params.ROOM_TEMPERATURE`;
  `RAM_EEP_*`, `RAVELLI_*`, `THERMOROSSI_*`); dialect objects are
  `RAM_EEP_DIALECT`, `PARAMS_DIALECT` and `REGISTERS_DIALECT` (were
  `RAM_EEP`, `PARAMS`, `REGISTERS`). Register names, profile names and set point bounds are unchanged;
  each bound now cites its source.
- **Breaking:** `aiowinet.registers` is removed. `Register` is exported by
  `aiowinet`; the `ram_eep` registers are in `aiowinet.profiles.micronova`,
  with a `RAM_EEP_` prefix (`registers.POWER_LEVEL` is
  `RAM_EEP_POWER_LEVEL`). The encoding helpers are private.
- `Profile.fan_regulation`: the register holding fans 2 and 3
  (`ram_eep_micronova`). `async_set_fan_regulation` uses it, and raises
  `PelletStoveUnsupportedError` for any profile without it, instead of
  checking the dialect (a fresh client on a `params` stove used to raise
  `PelletStoveResponseError`). The client no longer knows any dialect or
  profile in particular.
- `Register.raw_max`: the largest raw value a write may carry (255 unless
  set; register 1 of Thermorossi boards takes a word). `PowerSwitch` checks
  its values against its register when it is built (writable, from 0 to
  `raw_max`): they used to bypass every check.
- When `async_set_power` and `async_clear_alarm` send a command is decided by
  pure functions (`aiowinet._power`), tested without HTTP; unchanged.
- **Breaking:** `StoveState` takes keyword arguments only, and every field but
  `power_state` is optional (`None` by default).
- **Breaking:** a dialect no longer builds the state (`Dialect.build_state` is
  gone): one function does, from the profile. A register fills the field of
  its name, or of the new `Register.field`; `Register.absent` lists the raw
  values that mean "no value", `Register.zero_in` the activities in which the
  board keeps a stale value; `AlarmBits.high_register` holds alarm bits 16 and
  up.
- **Breaking:** in the `params` dialect, a raw 255 (the stove board did not
  answer the module) reads as `None` for the temperatures, set points, power,
  room fan, stand-by mode and buzzer, instead of 127.5 C or power 255.
  `async_read` and `async_read_many` return `None` for such a register, and a
  write whose readback is absent raises `PelletStoveResponseError`.
- **Breaking:** `aiowinet.testing` is a package: the fake modules and
  `FAKE_MODULES` are still imported from it, the register answers moved to
  `aiowinet.testing.captures` (answers of real modules, each with its source)
  and `aiowinet.testing.synthetic` (written by hand).
  - `FakeParamsStove` serves categories 2 and 11 of a real Invicta Fontica 8
    in stand-by (`captures.PARAMS_042_FRAMES`) instead of made-up values
    (`PARAMS_FRAMES`): its status is 7 until a test sets `power_state`, the
    room and the set point are 21 C, the buzzer is on.
  - `FakeParamsStove(model=..., base_fields=...)`: the fields a firmware sends
    with every register answer. `FakeParams079Stove` no longer answers `bk`
    and `authLevel`, absent from the published capture.
  - `set_register` raises `ValueError` for a memory or a register the module
    does not serve, instead of ignoring the memory and changing nothing.
  - `registers_answer(category)`: the answer to a register read, without HTTP.

### Added

- `Profile.matches` (recognises a board from a register answer) and
  `Profile.writable`; `aiowinet.dialects.params.is_model1_board`.
- `params_model0` profile (experimental): module model 0 with firmware 0.79
  and the default customisation code (65535), from a capture published in
  notarobot63/thermorossi-ha issue 4 and the documentation of
  Th3ABombs/winet-ha-integration. Category 2 only: status, room temperature,
  flue temperature (raw + 30 C), set point and power with the module's scales,
  alarm bits in alarm states; set point, power and the toggle are written as
  the module web application does. Clearing an alarm is not known yet.
- `aiowinet.testing.SETTINGS_079` is now the real `key=019` answer of that
  module, from the same capture.
- Ravelli profiles (experimental), firmware 0.51, from
  Greite/ha-ravelli-smart-wifi (MIT) and the answers its users published:
  `params_ravelli_air_rds` (board 7), `params_ravelli_ktr_air` (board 5) and
  `params_ravelli_ktr_air_bldc` (board 8). A board is recognised from its
  model and the exact register list of category 2 (an Invicta Lodi 8 answers
  the same fields). Each has its own status table; set point in whole degrees
  (41, "MAN", is read but never written); room temperature in register 6 on
  the KTR boards; absolute on and off (`key=022&status=1|0`), sent to light
  the stove from off only; alarm numbers on KTR-AIR; extractor speed on
  AIR-RDS. `aiowinet.testing.FakeRavelliStove` answers the published
  category 2 of each board.
- `params_model5_air` profile (experimental): module model 5 with `stoveName`
  "AIR" and firmware 0.17, from diagnostics published in
  notarobot63/thermorossi-ha (issues 1 and 5) and WieserJulian/WINET-Stove:
  set point in whole degrees (the module sends no scale), room in half
  degrees, toggle. `aiowinet.testing.FakeParams017Stove`.
- `PowerRequests` (absolute on and off requests) and `AlarmCodes` (an alarm
  register holding one alarm number), for `Profile.power` and
  `Profile.alarm_register` (see Changed).
- The module report names the profile the client would read the stove with
  (`profile`, chosen from category 2), whether it may write to the board
  (`profile_writable`: false for a board that is not recognised) and whether
  a real stove confirmed its map (`profile_verified`), with the stoves seen
  answering that way (`candidates`).
- `Profile.stoves`: the stoves seen answering the way a profile reads, as
  "Brand: Model" (the brand alone when the model was not reported).
- `ram_eep_bestove` profile (experimental, **read only**): Bestove boards,
  recognised from `model: 3` with `ccode` "731", from the category 2 answer
  published in renebigot/homebridge-plugin-bestove-winet and
  cesar7delta/homebridge-bestove (Apache-2.0). Category 2 only, alarm bits in
  RAM 51; nothing is written until a Bestove owner confirms the writes of
  those plugins. `aiowinet.testing.FakeBestoveStove`. Other `ram_eep` boards
  keep `ram_eep_micronova`; the `ram_eep` dialect, now with two profiles,
  reads category 2 before its first write, like `params`.
- `params_ravelli_ktr_hydro` profile (experimental): Ravelli KTR-HYDRO board
  (`model` 6, firmware 0.51), from the categories 0 to 12 posted in
  Greite/ha-ravelli-smart-wifi issue 2 and the readings its users compared
  with the remote control: status table, room in register 6, water in
  register 1 (half degrees), water set point in register 49 (81, "MAN", read
  and never written), absolute on and off. Register 51 is MIN (0) or MAX (1),
  read as the power level and never written. `FakeRavelliStove("ktr_hydro")`.
- Water of hydro stoves: `StoveState.water_temperature` and
  `StoveState.water_target_temperature` (`None` without water),
  `Profile.water_target_temperature` and
  `PelletStove.async_set_water_target_temperature()`.
- `python -m aiowinet profiles` (`--json`): the dialects and profiles this
  version knows, whether each is verified and writable, and its stoves.
- The integration state of each profile in `python -m aiowinet profiles`
  (`integration` in `--json`): recognition (`signature`, `only_profile` or
  `fallback`), read only, the stove it was verified on, its fake module, and
  for each function (status, temperatures, set point, power level, on/off,
  alarms, alarm clearing, water, ventilation, stand-by, counters) whether it
  is read or written, with its form. Computed from the profile fields
  (`aiowinet.listing.integration`).
- `aiowinet.testing.FAKE_MODULES`: the fake module of each profile, and
  whether its register answers are a published real answer or synthetic.
- `python -m aiowinet profiles --markdown`: the profile tables of the README
  (which profile for which stove, integration state, what each profile reads
  and writes). The README tables are now generated between two markers
  (`python scripts/update_readme.py`), and a test fails when they are out of
  date; the per-profile details that were in the hand-written tables are kept
  as notes below them.

### Fixed

- **The module report no longer leaks what it promises to remove.** The
  `error` of a failed read was the text of the aiohttp exception, which quotes
  the address of the module and, when the answer is not valid HTTP, the start
  of that answer (for `/api/id`, possibly a Wi-Fi password). It now gives the
  kind of error only. Addresses are also removed from answers that are not
  JSON. Reports made with 0.3.0 that hold an `error` should be checked before
  they are shared. Reported by notarobot63 (thermorossi-ha issue 6).
- `aiowinet.testing.FakeRegistersStove` answers like the module of that report:
  firmware 0.73, invalid HTTP from `/api/global` and `/api/id`
  (`FakeStove.invalid_http`, usable with every fake module).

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

[0.3.0]: https://github.com/docteurzoidberg/aiowinet/releases/tag/v0.3.0
[0.2.0]: https://github.com/docteurzoidberg/aiowinet/releases/tag/v0.2.0
[0.1.0]: https://github.com/docteurzoidberg/aiowinet/releases/tag/v0.1.0
[1.1.0]: https://github.com/voluzi/aiopelletstove/tree/v1.1.0
[1.0.0]: https://github.com/voluzi/aiopelletstove/tree/v1.0.0
