# Live system configurator

`configurador/configurador.py` adds live watch configuration over BLE to the
project (firmware patching stays in `parcheador/`). Everything is stdlib
except the BLE layer (`tools/`, needs `bleak` + `pycryptodome`).

## Settings available

| id | Command | Payload | Notes |
|---|---|---|---|
| `raise-to-wake` | `0x0062 / 0x0001` (`WAKE_ON_WRIST_RAISE`) | 1 byte `0x01` on / `0x00` off | Confirmed on a physical watch; echoed by the watch |

New settings must be added to `AJUSTES` in `configurador/configurador.py`
only with an opcode and payload verified in Gadgetbridge
(`cmfwatchpro/CmfPreferences.java`).

## GUI

The Tk assistant (`python3 parcheador/gui.py`) has the **System configurator** tab
with the settings menu, state panel, schedules and notifications.
`configurador/gui.py` is kept only as a legacy standalone window; prefer the
main one.

## Usage

Config lives in `~/.config/cmf-watch/config.json`.

```bash
# show the catalogue
python3 configurador/configurador.py list

# send a setting now (watch must be free: phone Bluetooth off)
python3 configurador/configurador.py set raise-to-wake off --address AA:BB:CC:DD:EE:FF

# store a schedule (on at 07:00, off at 23:00)
python3 configurador/configurador.py schedule set --on 07:00 --off 23:00 --address AA:BB:CC:DD:EE:FF
python3 configurador/configurador.py schedule show

# apply whatever the schedule says right now
python3 configurador/configurador.py apply

# daemon: applies now and again at every transition
python3 configurador/configurador.py daemon
```

Example systemd user unit (`~/.config/systemd/user/cmf-configurador.service`):

```ini
[Unit]
Description=CMF Watch configurador

[Service]
ExecStart=/usr/bin/python3 %h/path/to/cmf-watch3pro-tools/configurador/configurador.py daemon
Restart=on-failure

[Install]
WantedBy=default.target
```

Then `systemctl --user enable --now cmf-configurador.service`.

## Caveats

- One BLE session: the phone's Bluetooth must be off (or the phone away) when
  a setting is sent; the daemon will capture the error and retry at the next
  transition.
- Pairing with this tool replaces the watch authkey and leaves Gadgetbridge
  unauthenticated until it is removed and re-added (same as
  `docs/schedule-raise-to-wake.md`).
- The schedule runs on the computer: if it is asleep or out of Bluetooth
  range at that hour, the change doesn't happen.
- While testing, two extra traps showed up: (1) if another host left a BLE
  connection open (even idle), the watch stops advertising and can't be found
  — `bluetoothctl disconnect AA:BB:CC:DD:EE:FF` frees it; (2) the watch can
  time out the authentication handshake when its screen is asleep, so a
  scheduled run from a PC is only reliable with the watch awake (it applies
  the setting without an echo, but it must accept the session first).

## Scheduling path decision

The shipped path is a **daemon on a Bluetooth-capable PC** (systemd user unit):
no Android app to build, and it works when the phone is away. Limits: the PC
must be awake, the watch awake and free of other BLE sessions, and the phone's
Bluetooth off at that hour. A custom Android app (or a firmware patch) would be
the "always with the phone" alternative, out of scope for this repo.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

Settings in the catalogue: `raise-to-wake`, `hr-monitoring`, `spo2-monitoring`,
`stress-monitoring`, `dnd`, `time-format` (24h/12h), `length-unit`
(metric/imperial), `temp-unit` (celsius/fahrenheit) and `find-watch` (one-shot).
Schedules accept several settings at once (the daemon applies each transition);
`find-watch` is not schedulable.

Extra settings: `standing-reminder` and `hydration-reminder` (on/off, fixed 60 min),
`systemd-unit --write` to create the user unit, and `notify-send` desktop notifications
every time the daemon applies a transition.

Also: `heart-alerts on --param low=50 --param high=120 --param active_high=150 --param spo2=90`
(thresholds stored in `params`), and `alarms set --alarm 07:30 [--repeat 127]`
to write the watch alarm list (40-byte records, same format as Gadgetbridge;
this replaces all alarms).

Note: after authenticating, the client sends `TIME (0xffff/0x8004)` like
Gadgetbridge; without it the watch silently ignores settings and notifications.
Saving a schedule from the GUI applies the current state and sends a
notification to the watch with the change.
