# Schedule «Raise to wake» (off at night, on in the morning)

**Short answer:** the setting is a normal BLE command — no firmware patch
needed. This project ships a small optional tool, `tools/raise_to_wake.py`,
that sends it; schedule it with cron or a systemd timer on a Linux machine
with a Bluetooth adapter in range. The watch firmware itself has **no**
schedule (it is just a boolean setting), so the patcher can't add one.

## The command

From Gadgetbridge's `cmfwatchpro` driver (AGPL, Codeberg `master`):

- `CmfCommand.WAKE_ON_WRIST_RAISE` — `cmd1 = 0x0062`, `cmd2 = 0x0001`
  (`app/src/main/java/nodomain/freeyourgadget/gadgetbridge/service/devices/cmfwatchpro/CmfCommand.java`)
- Payload: **1 byte**, `0x01` = enabled, `0x00` = disabled
  (`CmfPreferences.setDisplayOnLift`)
- Write-only: there is no GET for this setting, so the watch does not report
  its current state.

The command goes over the normal CMF command channel (`fff2` write / `fff1`
notify), AES-128-CBC framed with authkey auth, exactly like the rest of the
protocol (see [docs/remove-alerts.md](remove-alerts.md) and the notes in the
compatibility section below).

## GUI

`python3 parcheador/gui.py` → **Configurator** view in the header lets you set
the schedule and toggle the setting without the CLI.

## Usage

Requires Python 3 with `bleak` and `pycryptodome` (`pip install bleak
pycryptodome`). The patcher itself stays standard-library only; these are
only needed for this optional tool.

1. On the watch: turn **Raise to wake / Display on lift** on manually once
   (so you know where the toggle is) — not required, but useful to check.
2. Turn **off the phone's Bluetooth** (Nothing X / Gadgetbridge) — the watch
   only accepts one BLE session at a time.
3. From the repository root:

   ```bash
   python3 tools/raise_to_wake.py AA:BB:CC:DD:EE:FF off
   python3 tools/raise_to_wake.py AA:BB:CC:DD:EE:FF on
   ```

   The first run pairs (accept the prompt on the watch; the tool speaks `AT
   GETSECRET`), saves the key in `tools/authkey.hex` (hex, mode 0600 — keep it
   private, it is in `.gitignore`). Use `--key-file PATH` to store it
   elsewhere.

## Schedule it

`crontab -e` on a Linux PC with Bluetooth near the watch:

```cron
0 23 * * * cd /path/to/cmf-watch3pro-tools && PATH=$PATH:/usr/bin python3 tools/raise_to_wake.py AA:BB:CC:DD:EE:FF off
0 7  * * * cd /path/to/cmf-watch3pro-tools && PATH=$PATH:/usr/bin python3 tools/raise_to_wake.py AA:BB:CC:DD:EE:FF on
```

Or a systemd user timer: `~/.config/systemd/user/raise-to-wake@.service` with
`ExecStart=cd %h/... && .../python3 tools/raise_to_wake.py AA:BB:CC:DD:EE:FF %i`
and two `.timer` units (`OnCalendar=*-*-* 23:00:00` / `07:00:00`).

## Caveats and open questions

- **Pairing the tool breaks other pairings**: the first run performs a fresh
  pair, which replaces the watch's authkey — Gadgetbridge (or any other
  already-paired client) then fails with an authentication error until it is
  removed and re-added (fresh pair). Re-run the tool after that and it will
  re-pair again (same breakage). Plan for one client at a time, or re-pair
  Gadgetbridge after using the tool.

- **Confirmed on a physical watch** (fw 1.0.1.77): ON lights the screen on
  wrist raise, OFF does not. The watch applies the setting even if it doesn't
  echo the command back to this client (Gadgetbridge does get the echo; the
  script waits briefly for it and continues). If you use Gadgetbridge, the
  same toggle lives in Settings → Device settings → Pantalla → «Activar
  pantalla al levantar» (Display → Lift to wake).
- **One BLE session**: if the phone is connected the tool cannot reach the
  watch. A scheduled run must happen while the phone is out of range or its
  Bluetooth is off — for most people the watch is next to the phone, which
  may make a PC-side schedule impractical; in that case run it from a phone
  automation/companion that speaks the same BLE command instead.
- **Nothing X may rewrite settings on reconnect** (like goals): verify
  whether the change survives a Nothing X reconnect; with Gadgetbridge on the
  phone there is no such rewrite, and Gadgetbridge's own device setting
  «Display on lift» exposes the same toggle manually.
- No firmware patch: the watch has no scheduler for this setting; a static
  patch could only force it always on/off, not schedule it.
