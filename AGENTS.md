# AGENTS.md

## Overview

This repository is a declarative firmware patcher for the CMF Watch 3 Pro
firmware 1.0.1.77 (board `jx402_08`). It reads the official AOTA image and
writes a modified one according to `features.json`: each patch declares a
virtual address, expected original bytes and replacement bytes. The CLI and
Tkinter GUI only read/write files; they never use BLE or touch the watch.

## Layout

```
parcheador/
  parcheador.py   CLI: list / build / verify
  gui.py          Tkinter GUI wrapping parcheador.py
  features.json   declarative feature and patch catalogue
  repack.py       AOTA/TEMP/LZMA/SDFS parse & rebuild (from cmf-watch3pro-languages, AGPL)
docs/
  remove-alerts.md  English guide (primary)
  quitar-avisos.md  Spanish mirror
  schedule-raise-to-wake.md / programar-raise-to-wake.md  BLE Raise to wake guide (EN/ES)
tools/
  cmf_ble.py, cmf_client.py  BLE protocol helpers (from chrispetrou tools / Gadgetbridge, AGPL)
  raise_to_wake.py  toggle WAKE_ON_WRIST_RAISE (0x0062, 0x0001) over BLE; optional, needs bleak + pycryptodome
README.md            English primary README
README.es.md         Spanish mirror
LICENSE              AGPL-3.0-or-later
```

## Environment

- Python 3 with standard library only (`lzma`, `zlib`, `struct`, `json`, `tkinter`).
  There is no `pyproject.toml`, virtualenv or lockfile; do not add dependencies to
  the patcher. Optional BLE helpers in `tools/` are the only exception and need
  `bleak` + `pycryptodome` (`tools/raise_to_wake.py`, see `docs/schedule-raise-to-wake.md`).
- The official image `JX402_w3pro_V1.0.1.77.bin` is **not included** (`.gitignore`
  excludes `*.bin`). Its SHA-256 is:
  `cf381188eb5fe26a14047a03697e68b58785bdcd01c4baf8703d4624650c6352`.
- Verify the input before building:
  `sha256sum JX402_w3pro_V1.0.1.77.bin`
- Tkinter is required for the GUI; on a headless shell it needs a valid `DISPLAY`
  and an X server (`python3 parcheador/gui.py --version` works without one).

## Commands (verified)

Run from the repository root with the official image downloaded separately:

```bash
python3 parcheador/parcheador.py list
python3 parcheador/parcheador.py build \
  --image JX402_w3pro_V1.0.1.77.bin \
  --disable mygoals --out /tmp/opencode/smoke_mygoals.bin
python3 parcheador/parcheador.py verify /tmp/opencode/smoke_mygoals.bin
python3 parcheador/gui.py
```

`build` must exit 0, print `TEMP.bin recomprimido: ~1539552 B`, and `verify`
must print `Resultado: OK`. Use `--enable <feature>` to restore original bytes;
never edit outputs in place (`--out` cannot equal `--image`).

## Conventions

- User-facing code, messages and formatted text in the project use Spanish;
  commit messages are Spanish. Keep new public docs bilingual: English primary
  (`README.md`, `docs/remove-alerts.md`) plus Spanish mirror (`README.es.md`,
  `docs/quitar-avisos.md`).
- Feature ids in `features.json` are `snake_case`.
- `va` values are full virtual addresses like `"0x100bxxxx"`; `expect` and `new`
  are lowercase hex bytes **without** the `0x` prefix and must have equal,
  even length (Thumb instruction alignment).
- Alert patches replace `bl` call sites with `"00bf00bf"` (`nop; nop`). Keep
  `expect` mandatory and change only minimal bytes; never touch `res.bin`,
  fonts, `sdfs_k`, or `<version>` in `ota.xml`.
- Never commit firmware binaries, output images, MACs, personal data, secrets
  or logs. `.gitignore` already covers `*.bin`, `*.patch`, `*.log`, `__pycache__`.
- License is **AGPL-3.0-or-later**; `parcheador/repack.py` comes from
  `chrispetrou/cmf-watch3pro-languages` (AGPL-3.0). Preserve attribution.

## Pitfalls

- After a build `TEMP.bin` must be **~1.55 MB** (~1,539,552 B). If it comes out
  ~1.68 MB the watch silently ignores the image: `repack.py::lzma_chunks` must
  keep `chunk=0x200000` with XZ `preset=6`.
- Never change `<version>` in `ota.xml`; the watch checks it at boot.
- The rebuilt internal AOTA must keep its exact size; `rebuild_image` fails if
  it changes. Rebuild `ota.xml` checksums and ACTH checksums as the code does.
- `--disable` applies a patch; `--enable` reverts it. `expect` must match before
  any write: an image from another firmware version fails safely.
- `repack.py` must be next to `parcheador.py` (or in `CMF_REPO_TOOLS` /
  `repo/tools`); otherwise `parcheador.py` exits with an error.
- `gui.py` requires `tkinter` and `DISPLAY`; it never flashes the watch.

## AI transparency

This project was developed with AI assistance: Agustín designed, tested and
validated the work (firmware analysis, patches and flashing on a real watch)
using **Hermes Agent**, an AI assistant, to write most of the code and docs.
Every patch was verified against the official image and tested on the watch;
still review the code yourself before flashing. The READMEs contain an
`AI disclosure` / `Uso de IA` section; keep it in both READMEs.
