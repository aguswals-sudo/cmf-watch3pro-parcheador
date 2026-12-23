# cmf-watch3pro-tools — CMF Watch 3 Pro firmware patcher & live configurator

🇬🇧 English | [🇪🇸 Español](README.es.md)

Tool to modify the official firmware **1.0.1.77** (board `jx402_08`) of the
**CMF Watch 3 Pro** without touching Bluetooth or the watch: it reads the official
image and writes a new one with the patches you choose.

It ships a **CLI**, a **GUI** (Tkinter) and a declarative patch catalogue
(`features.json`): where each byte is patched, what must be there before (`expect`)
and what gets written (`new`). Everything is re-verified and recomputed: `ACTH`
header checksums of `app.bin`, internal and external `ota.xml`, `TEMP.bin`
recompression and the `AOTA` container CRCs.

> **Status**: tested on a real CMF Watch 3 Pro with firmware 1.0.1.77
> (`jx402_08`). Patching and flashing firmware is irreversible if you get it
> wrong: keep a copy of the official image and read [Risks](#risks-and-recovery).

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
| `sin_ai_apps` | Hides **Voice Assistant**, **Essential News** and **Recording transcription** from the apps menu | 6 |
| `app_*` (menu apps) | 18 individual checkboxes grouped as **Menu apps**: running coach, workout records, active score, Essential News, recording transcription, world clock, reminders, music, camera control, weather, breathing, voice assistant, stopwatch, timers, alarms, calculator, calendar, flashlight (dynamic: the app table is rebuilt for the ticked rows; cannot be combined with `sin_ai_apps`) | 1-6 |
| `sin_metas_actividad` | Activity screens stop showing goals (`/5000`, `/16`, `/90`) → goal `0` | 4 |

All patches are minimal: flip `bl` → `nop;nop`, reorder the apps table or redirect
a data pointer; `res.bin`, fonts, `sdfs_k` and the `<version>` fields in `ota.xml`
are **not** touched.

## Requirements

- Python 3 (standard library only: `lzma`, `zlib`, `struct`, `json`, `tkinter`).
  The GUI needs Tkinter (Fedora/Bazzite ship it; Debian/Ubuntu: `sudo apt install python3-tk`).
- Optional for the live/BLE parts (wizard watch scan & flash, Configurator view,
  `tools/`): `pip install bleak pycryptodome`. The patcher core stays stdlib-only.
- The official image `JX402_w3pro_V1.0.1.77.bin` (SHA-256
  `cf381188eb5fe26a14047a03697e68b58785bdcd01c4baf8703d4624650c6352`). The wizard's
  step 1 downloads it (45 MB) and verifies the SHA-256 automatically; it is also on
  Nothing Archive or in the
  [cmf-watch-utils](https://github.com/fmctools/cmf-watch-utils) dumps
  (`dumps/binaries/firmware/JX402_w3pro_V1.0.1.77.bin`). That repo is an **unofficial**
  community mirror (AGPL-3.0, not affiliated with Nothing); the binary is Nothing's
  proprietary firmware and is not redistributed here. Override the mirror with
  `CMF_FIRMWARE_URL=...` or pick a local file.
- **Flashing** needs a separate BLE flasher (see
  [docs/remove-alerts.md](docs/remove-alerts.md#5-flashing)).

Check your image first:

```bash
sha256sum JX402_w3pro_V1.0.1.77.bin
# must print: cf381188eb5fe26a14047a03697e68b58785bdcd01c4baf8703d4624650c6352
```

## Safety

- **Does not touch the watch**: the patcher only reads the input image and writes a
  new one; no BLE, no subprocesses, never overwrites the input (`--out` cannot be
  the same file as `--image`).
- **Mandatory `expect`**: every patch checks the original bytes; if the image is
  not exactly 1.0.1.77 the build fails and nothing is written.
- **Chained verification**: recomputes ACTH, internal/external `ota.xml`, `TEMP`
  compression and `AOTA` CRCs; `verify` checks the whole chain again.
- **No binaries in the repo**: no firmware is redistributed; only patches and
  tools. `.gitignore` excludes `*.bin`.
- **Idempotent**: building twice with the same features gives the same output;
  `--enable` restores the original bytes.

## Quick start (CLI)

```bash
# 1. List features and their status
python3 parcheador/parcheador.py list

# 2. Generate an image without the alerts you don't want
python3 parcheador/parcheador.py build \
  --image JX402_w3pro_V1.0.1.77.bin \
  --disable mygoals,sedentary_reminder,drink_reminder,hr_warning,spo2_warning,stress_warning,sport_detection \
  --out my_watch_no_alerts.bin

# 3. Verify the generated image
python3 parcheador/parcheador.py verify my_watch_no_alerts.bin
```

`--enable` reverts patches (restores original bytes). `build` is idempotent: if
the image is already in the requested state it is copied verbatim.

## Quick start (GUI)

```bash
python3 parcheador/gui.py
```

Tkinter window: a 5-step wizard

1. **Image** — download the official image (SHA-256 verified) or browse to it.
2. **Watch** — BLE scan for CMF watches and pick the one to flash.
3. **Features** — presets (*Alerts only* / *All* / *None*), collapsible details.
4. **Build** — output path, progress bar, *Open folder*, last-build history
   (`~/.config/cmf-watch/history.json`, *Repeat last*) and a comparison with the
   official image (which features are disabled).
5. **Flash** — confirmation dialog, then BLE flashing (`tools/cmf_client.py`);
   needs `bleak` + `pycryptodome`.

The header has Spanish/English, night/day mode (remembered in
`~/.config/cmf-watch/parcheador-ui.json`), the **Configurator** view (Raise to
wake + schedule over BLE) and a link to the repository. The patcher core stays
standard-library only. For testing, `CMF_TOOLS_STEP=1..5` and
`CMF_TOOLS_VIEW=config` select the initial wizard step/view.

## How it works

Each feature is a list of patches `{va, expect, new}`:

- `va`: virtual address (base `0x10000000`; offset in `app.bin` = `va - 0x10000000`).
- `expect`: bytes that **must** be there (if they don't match the patch is refused,
  so an image from another version cannot be corrupted).
- `new`: replacement bytes.

The patcher extracts `app.bin` from `TEMP.bin` (compressed inner AOTA), applies the
patches, recomputes the checksums and rebuilds the full image. Format details and
how the patches were found: [docs/remove-alerts.md](docs/remove-alerts.md) (English)
or [docs/quitar-avisos.md](docs/quitar-avisos.md) (Español).

Not every annoyance needs a firmware patch: «Raise to wake» is a plain BLE
setting (`0x0062/0x0001`), so it can be toggled and scheduled from a PC with
`tools/raise_to_wake.py` — see
[docs/schedule-raise-to-wake.md](docs/schedule-raise-to-wake.md).

Live configuration and scheduling live in `configurador/`:
`python3 configurador/configurador.py list|set|schedule|apply|daemon` and the
Tk window `python3 configurador/gui.py` — see
[docs/configurador.md](docs/configurador.md).

## How the patches were found (short version)

Alerts are `msgbox` dialogs. Searching `app.strings` for the ids
(`GOAL_COMPLETE_MSGBOX_ID`, `SEDENTARY_MSGBOX_ID`, `DRINK_MSGBOX_ID`,
`HR_WARNING_MSGBOX_ID`, …) locates the code that shows them; the call to the common
msgbox presenter (`bl 0x101d6eba`) is replaced with `nop; nop`.

## Risks and recovery

- A wrong patch can leave the watch boot-looping or with a black screen. **Always
  keep the official image** so you can go back.
- If the watch ends up on the QR update screen (version `0.0.1.77`), reflash the
  official image or a known-good one.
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
│   ├── features.json   patch catalogue
│   └── repack.py       AOTA/TEMP parse & rebuild (from cmf-watch3pro-languages, AGPL)
├── docs/
│   ├── remove-alerts.md   step-by-step guide (English)
│   ├── quitar-avisos.md   guía paso a paso (Español)
│   ├── schedule-raise-to-wake.md  BLE «Raise to wake» + scheduling (English)
│   ├── programar-raise-to-wake.md  ídem en Español
│   ├── configurador.md / programar-ajustes.md  live configurator CLI/daemon (EN/ES)
├── tools/              optional BLE helpers (need bleak + pycryptodome)
├── configurador/
│   ├── configurador.py CLI + lógica de ajustes del reloj por BLE y horarios
│   └── gui.py          ventana Tkinter del configurador
├── tests/              tests stdlib del configurador (unittest)
├── LICENSE             AGPL-3.0-or-later
└── README.md
```
