"""The local REST ``/api``. Not implemented: documentation only.

Some module firmwares (0.79, on Piazzetta and Extraflame stoves) also serve a
REST interface, documented publicly by the reseller StufaSmart, alongside the
"params" answers of ``/ajax/get-registers``. It is not an answer format of
``get-registers``, so it cannot be recognised from a register read: it would
be a separate transport.

Firmware 0.42 does not serve it: ``GET /api/global`` and ``GET /api/id``
answer ``{"result": false}`` (verified on an Invicta Fontica 8).

Reported endpoints (not verified here):

- ``GET /api/global``: state summary; ``power`` is the level, except on
  board I023 with its timer off, where it is 128 + the level (writing
  128 + N does not change the power); a flue temperature of 30 or less means
  "not available".
- ``GET /api/id``: the module MAC address, and the Wi-Fi password of the
  module's own access point. Never log or display it.
- ``GET /api/status/1``, ``/api/status/0``, ``/api/power/N`` and the other
  endpoints that take a value: these GET requests **act on the stove**.

Sources: StufaSmart documentation, Th3ABombs/winet-ha-integration (MIT),
morenonew2/HASS_WINET (no licence: facts only). See WINET-API.md.
"""
