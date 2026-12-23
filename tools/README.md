# tools/ — optional BLE helpers

Python helpers that talk to the watch over BLE. They are **not** used by the
patcher (which stays standard-library only).

- `cmf_ble.py`, `cmf_client.py` — CMF BLE protocol framing/crypto and the
  connect/authenticate client, ported from Gadgetbridge / chrispetrou's
  cmf-watch3pro-languages tools (AGPL-3.0). Unchanged except for the added
  `WAKE_ON_WRIST_RAISE` opcode.
- `raise_to_wake.py` — toggle «Raise to wake» (see
  `docs/schedule-raise-to-wake.md`).

Requires `bleak` and `pycryptodome`. `authkey.hex` (created on first pair,
mode 0600) is a secret and is gitignored.
