# cmf-watch3pro-tools — wizard, firmware patcher & live configurator for the CMF Watch 3 Pro

🇬🇧 English | [🇪🇸 Español](README.es.md)

**CMF Watch 3 Pro Tools** is a desktop wizard for the **CMF Watch 3 Pro**
(firmware **1.0.1.77**, board `jx402_08`). From one Tkinter window you can
download the official image, hide the notifications and stock apps you don't
want, build a patched image, **flash it over Bluetooth**, and toggle/schedule
watch settings (Raise to wake, monitoring, DND…) — no vendor app required.

It ships a **CLI** (`parcheador/parcheador.py`), the **GUI wizard**
(`parcheador/gui.py`), a **live configurator** (`configurador/`) and a
declarative patch catalogue (`parcheador/features.json`). Everything is
re-verified and recomputed: `ACTH` checksums of `app.bin`, internal and external
`ota.xml`, `TEMP.bin` recompression and the `AOTA` CRC headers.

> **Status**: tested on a real CMF Watch 3 Pro with firmware 1.0.1.77
> (`jx402_08`): patched image built, flashed and verified. Flashing is
> irreversible if something goes wrong: keep a copy of the official image and
> read [Risks and recovery](#risks-and-recovery).

## Screenshots

| | |
|---|---|
| ![Step 1 — Image](docs/screenshots/en/paso1.png) | ![Step 2 — Watch](docs/screenshots/en/paso2.png) |
| **1 · Image** — download the official image or pick a local file (SHA-256 verified) | **2 · Watch** — BLE scan and pick the watch to flash |
| ![Step 3 — Features](docs/screenshots/en/paso3.png) | ![Step 4 — Build](docs/screenshots/en/paso4.png) |
| **3 · Features** — presets, collapsible details and individual checkboxes (grouped menu apps) | **4 · Build** — output path, progress bar, history and comparison with the official image |
| ![Step 5 — Flash](docs/screenshots/en/paso5.png) | ![Configurator](docs/screenshots/en/configurador.png) |
| **5 · Flash** — flash the patched image or the official one to recover | **System configurator** — settings menu with categories, watch state panel, notifications and schedules |

## Why

Back in September 2026 I emailed Nothing Support asking whether the «My Goals»
notifications could be turned off, and explaining why it matters: with ADHD,
unsolicited "goal pending" pop-ups several times a day break whatever focus I
managed to get into and add guilt about a goal I never set. Support was kind and
confirmed what I feared: unlike the water or inactivity reminders, the goal
notifications have no toggle in Nothing X or on the watch. They said they would
pass the request to the product team. Nothing had changed by 1.0.1.77, so instead
of waiting I patched the firmware myself.

## What can be removed

| Feature (`features.json`) | Effect | Sites |
|---|---|---|
| `mygoals` | **«My Goals» / daily goal reached** popup (steps, distance, calories) | 5 |
| `sedentary_reminder` | **Sedentary** reminder | 2 |
| `drink_reminder` | **Drink water** reminder | 1 |
| `hr_warning` | **Heart-rate** high/low warnings | 1 |
| `spo2_warning` | Low **SpO2** warning | 1 |
| `stress_warning` | High **stress** warning | 1 |
| `sport_detection` | Automatic **sport detection** popup | 2 |
| `app_*` (menu apps) | 18 individual checkboxes grouped as **Menu apps**: running coach, workout records, active score, Essential News, recording transcription, world clock, reminders, music, camera control, weather, breathing, voice assistant, stopwatch, timers, alarms, calculator, calendar, flashlight (dynamic: the app table is rebuilt for the ticked rows) | 1-6 |
| `sin_metas_actividad` | Activity screens stop showing goals (`/5000`, `/16`, `/90`) → goal `0` | 4 |

`sin_ai_apps` remains available for the CLI as a quick shortcut for the three AI
menu entries (voice assistant, Essential News, recording transcription); it
writes the same app table, so the patcher refuses to combine it with the
individual `app_*` checkboxes.

All patches are minimal: flip `bl` → `nop;nop`, reorder the apps table or redirect
a data pointer; `res.bin`, fonts, `sdfs_k` and the `<version>` fields in `ota.xml`
are **not** touched.

## Requirements

- Python 3 (standard library only: `lzma`, `zlib`, `struct`, `json`, `tkinter`).
  Tkinter is needed for the GUI (Fedora/Bazzite ship it; Debian/Ubuntu:
  `sudo apt install python3-tk`).
- Optional for the BLE parts (wizard scan & flash, Configurator view, `tools/`):
  `pip install bleak pycryptodome`.
- The official image `JX402_w3pro_V1.0.1.77.bin` (SHA-256
  `cf381188eb5fe26a14047a03697e68b58785bdcd01c4baf8703d4624650c6352`). Step 1
  downloads it (45 MB) from **Nothing's official CDN** (a link indexed by
  [Nothing Archive](https://nothingarchive.tech) and used by
  [cmf-watch3pro-languages](https://github.com/chrispetrou/cmf-watch3pro-languages))
  and verifies the SHA-256 automatically. If the CDN link fails it falls back to
  the community
  [cmf-watch-utils](https://github.com/fmctools/cmf-watch-utils) mirror
  (`dumps/binaries/firmware/JX402_w3pro_V1.0.1.77.bin`; AGPL-3.0, not affiliated
  with Nothing). The binary is Nothing's proprietary firmware and is not
  redistributed here. Override the source with `CMF_FIRMWARE_URL=...` or pick a
  local file.

### Cross-platform notes

- **Patcher (CLI + Tkinter GUI)**: works on Linux, Windows and macOS (Python 3 +
  Tkinter; on Windows/macOS use the python.org or Homebrew Python which ships
  Tkinter).
- **BLE parts** (`bleak` + `pycryptodome`): `pip install bleak pycryptodome`
  (Windows: `py -m pip ...`). Everything was validated on Linux/BlueZ with a real
  watch; Windows (WinRT) and macOS (CoreBluetooth) should work but flashing is
  untested there.
- The `bluetoothctl` cleanup before scanning/flashing is Linux-only and is
  skipped automatically elsewhere; the systemd unit helper is Linux-only.
- Config, profiles and history live in `~/.config/cmf-watch` on Linux,
  `~/Library/Application Support/cmf-watch` on macOS and
  `%APPDATA%\cmf-watch` on Windows. `authkey.hex` is kept next to `tools/` and
  falls back to the config dir if the repo is not writable.
- Desktop notifications use `notify-send` (Linux) or `osascript` (macOS); on
  Windows they are skipped.

Check your image first:

```bash
sha256sum JX402_w3pro_V1.0.1.77.bin
# must print: cf381188eb5fe26a14047a03697e68b58785bdcd01c4baf8703d4624650c6352
```

## Quick start (GUI wizard)

```bash
python3 parcheador/gui.py
```

The window has two views in the header: **Wizard** and **Configurator**, plus a
Spanish/English selector, night/day mode (remembered in
`~/.config/cmf-watch/parcheador-ui.json`), a link to the repository and an
**Update** button (checks `VERSION` on GitHub, downloads `main`, copies the files
without touching `.git`, `authkey.hex` or `*.bin`, and restarts the window).

### 1 · Image

![Step 1](docs/screenshots/en/paso1.png)

Press **Download official image (45 MB)** (primary source: Nothing's official CDN,
falling back to the `fmctools/cmf-watch-utils` community mirror; the SHA-256 is
verified and an error is shown if it doesn't match) or **Browse…** to pick the `.bin` you already have. Once
the image is valid the status line shows firmware, build, board, size and hash.

### 2 · Watch

![Step 2](docs/screenshots/en/paso2.png)

Put the watch on the charger, wake its screen and disconnect phone Bluetooth
(only one BLE session at a time), then press **Scan for watches** and pick your
`CMF Watch 3 Pro-XXXX`. If it doesn't appear, the wizard first drops stale
BlueZ connections to the bonded watch.

### 3 · Features

![Step 3](docs/screenshots/en/paso3.png)

Tick what you want to remove. There are presets (*Alerts only* / *All* /
*None*), every feature has a collapsible **Details** panel, and the menu apps
are grouped under **Menu apps** with one checkbox per app. Picking any subset
rebuilds the app table, loop counts and gates at build time.

### 4 · Build

![Step 4](docs/screenshots/en/paso4.png)

Choose the output path (cannot overwrite the input), press **Build patched
image** and watch the progress bar. The result is compared against the official
image, the last five builds are kept in `~/.config/cmf-watch/history.json`
(**Repeat last**), and **Open folder** / **Verify an image…** are one click
away.

### 5 · Flash

![Step 5](docs/screenshots/en/paso5.png)

Only if the built image is right. Confirm the dialog and the image is uploaded
over BLE (`tools/cmf_client.py`, needs `bleak` + `pycryptodome`). Pick saved **profiles** of your feature selection, **Save messages** to a log file
and check the latest version from the footer. The **Messages**
box shows `[BLE]` lines (MTU, version, auth, transfer, final `a041` ack). On
Linux/BlueZ notifications arrive twice; the client deduplicates them (otherwise
the watch rejects the image with `a041 = 00` and stays on the QR/update screen,
version `0.0.1.77`). Keep the official image to recover if anything goes wrong.

> Flashing from the GUI is optional: `parcheador/gui.py` never touches the
> watch unless you press the flash button, and the patcher core stays
> standard-library only.

## Quick start (CLI)

```bash
# 1. List features and their status
python3 parcheador/parcheador.py list

# 2. Generate an image without the alerts and apps you don't want
python3 parcheador/parcheador.py build \
  --image JX402_w3pro_V1.0.1.77.bin \
  --disable mygoals,sedentary_reminder,drink_reminder,hr_warning,spo2_warning,stress_warning,sport_detection,app_music \
  --out my_watch_clean.bin

# 3. Verify the generated image
python3 parcheador/parcheador.py verify my_watch_clean.bin
```

`--enable` reverts patches (restores original bytes). `build` is idempotent: if
the image is already in the requested state it is copied verbatim.

## Live configurator (BLE settings & schedules)

![Configurator](docs/screenshots/en/configurador.png)

The **Configurator** view is a three-column settings menu (collapsible categories,
selected setting, **Watch state** panel with *Read state*) — or
`python3 configurador/configurador.py` — and changes safe settings over BLE
without reflashing. Saving a schedule uses a single **Save & apply** button that
applies the current state and sends a **notification to the watch** describing
the change (requires the `TIME` sync the client now performs after auth):

| Setting | Values | Cmd | Schedulable |
|---|---|---|---|
| `raise-to-wake` | `on` / `off` | `0x0062/0x0001` | yes |
| `hr-monitoring` | `on` / `off` | `0x009b/0x0001` (type 1) | yes |
| `spo2-monitoring` | `on` / `off` | `0x009b/0x0001` (type 2) | yes |
| `stress-monitoring` | `on` / `off` | `0x009b/0x0001` (type 4) | yes |
| `dnd` | `on` / `off` | `0x0099/0x0001` | yes |
| `heart-alerts` | `on` / `off` + `low/high/active_high/spo2` (`--param k=v`) | `0xffff/0x9059` | — |
| `standing-reminder` | `on` / `off` (60 min) | `0x0060/0x0001` | yes |
| `hydration-reminder` | `on` / `off` (60 min) | `0x0061/0x0001` | yes |
| `time-format` | `24h` / `12h` | `0x005f/0x0001` | — |
| `length-unit` | `metric` / `imperial` | `0xffff/0x9067` | — |
| `temp-unit` | `celsius` / `fahrenheit` | `0xffff/0x9068` | — |
| `find-watch` | `ring` | `0x005d/0x0001` | — |

```bash
# toggle right now
python3 configurador/configurador.py set raise-to-wake on
# save a schedule per setting (several allowed) and run the daemon
python3 configurador/configurador.py schedule set --ajuste raise-to-wake --on 07:00 --off 23:00
python3 configurador/configurador.py daemon
# generate/install a user systemd unit for the daemon
python3 configurador/configurador.py systemd-unit --write
# alarms (40-byte records): overwrite the watch alarm list
python3 configurador/configurador.py alarms set --alarm 07:30 --alarm 23:00
```

Schedules live in `~/.config/cmf-watch/config.json`. A systemd user unit example
and the full guide are in [docs/configurador.md](docs/configurador.md) (English)
and [docs/programar-ajustes.md](docs/programar-ajustes.md) (Español). The daemon
applies every saved schedule at its transitions; it needs the PC awake and the
watch advertising (see Limitations in the docs).

## Safety

- **Patcher does not touch the watch**: `parcheador.py` and the wizard's build
  step only read the input image and write a new one; never overwrites the input.
- **Mandatory `expect`**: every patch checks the original bytes; if the image is
  not exactly 1.0.1.77 the build fails and nothing is written.
- **Chained verification**: recomputes ACTH, internal/external `ota.xml`, `TEMP`
  compression and `AOTA` CRCs; `verify` checks the whole chain again.
- **No binaries in the repo**: no firmware is redistributed; only patches and
  tools. `.gitignore` excludes `*.bin`.
- **Idempotent**: building twice with the same features gives the same output;
  `--enable` restores the original bytes.
- **Overlap guard**: two features writing the same address are rejected with a
  clear error.

## How it works

Each feature is a list of patches `{va, expect, new}`:

- `va`: virtual address (base `0x10000000`; offset in `app.bin` = `va - 0x10000000`).
- `expect`: bytes that **must** be there (if they don't match the patch is refused,
  so an image from another version cannot be corrupted).
- `new`: replacement bytes.

Menu-app checkboxes are dynamic (`"group": "apps_menu"` in `features.json`):
at build time the patcher rebuilds the 30-row app table (visible rows first,
hidden rows at the end), adjusts the four loop counts and reindexes the three
gates (ChatGPT, women's health, Essential News) from `apps_menu` metadata.

The patcher extracts `app.bin` from `TEMP.bin` (compressed inner AOTA), applies the
patches, recomputes the checksums and rebuilds the full image. Format details and
how the patches were found: [docs/remove-alerts.md](docs/remove-alerts.md) (English)
or [docs/quitar-avisos.md](docs/quitar-avisos.md) (Español).

## How the patches were found (short version)

Alerts are `msgbox` dialogs. Searching `app.strings` for the ids
(`GOAL_COMPLETE_MSGBOX_ID`, `SEDENTARY_MSGBOX_ID`, `DRINK_MSGBOX_ID`,
`HR_WARNING_MSGBOX_ID`, …) locates the code that shows them; the call to the common
msgbox presenter (`bl 0x101d6eba`) is replaced with `nop; nop`. Menu apps come
from the 30×12-byte table at `0x10215788`, whose rows point to views or launcher
functions.

## Risks and recovery

- A wrong patch can leave the watch boot-looping or with a black screen. **Always
  keep the official image** so you can go back.
- If the watch ends up on the QR update screen (version `0.0.1.77`), reflash the
  official image or a known-good one; the wizard detects `0.x.y.z` and uses
  `1.x.y.z` for the flash request.
- Do not change `<version>` in `ota.xml`: the watch runs `ver_chk`/`res_chk` at
  boot and stays on the update screen otherwise.
- Patches are verified for **1.0.1.77**; other versions have different addresses
  (`expect` detects that and aborts).

## Legal notice

Unofficial project, not affiliated with Nothing Technology Ltd. («CMF by Nothing»
is a trademark of its owners). No firmware is distributed here: only patch
descriptions and tools that apply them to an image you provide yourself. Purpose:
interoperability and study (reverse engineering of your own device). Modifying
your watch's firmware may void the warranty and is in no way endorsed by Nothing.
Use at your own risk.

## AI disclosure

This project was built with AI assistance: Agustín designed, tested and validated the work (firmware analysis, patches, flashing on a real watch) using **Hermes Agent**, an AI assistant, to write most of the code and docs. Every patch was verified against the official image and tested on the watch; still, review the code yourself before flashing.

## Support

If this saved you some annoyance, you can invite me to a coffee (completely optional):

[![Buy Me A Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-ffdd00?style=for-the-badge&logo=buy-me-a-coffee&logoColor=black)](https://buymeacoffee.com/awals)

## Credits and license

- License: **AGPL-3.0-or-later** (`LICENSE`), because `parcheador/repack.py` comes
  from [chrispetrou/cmf-watch3pro-languages](https://github.com/chrispetrou/cmf-watch3pro-languages)
  (AGPL-3.0), whose `repo/tools` also documents the protocol utilities.
- Related projects (not included, no code from them):
  [cmf-watch-sdk](https://github.com/cmf-tech-community/cmf-watch-sdk) (Open OS:
  stub/Loader/apps) and [cmf-watch-utils](https://github.com/fmctools/cmf-watch-utils)
  (AGPL-3.0; its `ota_client` was used to compare flashing behaviour).
- AOTA/TEMP format and the BLE protocol are documented in those projects.

## Layout

```
.
├── parcheador/
│   ├── parcheador.py   CLI: list / build / verify
│   ├── gui.py          Tkinter wizard + Configurator view
│   ├── features.json   patch catalogue (+ apps_menu metadata)
│   └── repack.py       AOTA/TEMP parse & rebuild (from cmf-watch3pro-languages, AGPL)
├── configurador/
│   ├── configurador.py CLI + BLE settings/schedules logic (daemon)
│   └── gui.py          standalone Tkinter configurator (older window)
├── tools/              optional BLE helpers (need bleak + pycryptodome)
├── docs/
│   ├── screenshots/    wizard & configurator screenshots
│   ├── remove-alerts.md / quitar-avisos.md          step-by-step guide (EN/ES)
│   ├── schedule-raise-to-wake.md / programar-raise-to-wake.md  Raise to wake BLE (EN/ES)
│   └── configurador.md / programar-ajustes.md       live configurator CLI/daemon (EN/ES)
├── tests/              stdlib unittest suite (unittest discover -s tests)
├── LICENSE             AGPL-3.0-or-later
└── README.md / README.es.md
```
