# How to remove the CMF Watch 3 Pro alerts

🇬🇧 English | [🇪🇸 Español](quitar-avisos.md)

Complete guide to strip the watch's pop-up alerts (msgbox) from firmware
**1.0.1.77** (`jx402_08`) without losing functionality: daily goals, sedentary,
water, heart rate, SpO2, stress and automatic sport detection.

> In short: every alert is a `bl` instruction (4 bytes) that shows a `msgbox`.
> Replace it with two `nop` (`00bf00bf`). All the rest of the logic (measuring,
> counting, deciding) stays; the dialog simply never appears.

---

## 1. What each alert is in the firmware

In `app.bin` (VA base `0x10000000`) alerts are dialog boxes identified by a
number (`*_MSGBOX_ID`). Strings live in `app.strings`, for example:

| Alert | String / id |
|---|---|
| Daily goal reached («My Goals») | `GOAL_COMPLETE_MSGBOX_ID` = `0x126` (`send_ui.goal_ach_data`) |
| Sedentary | `SEDENTARY_MSGBOX_ID` = `0x125` |
| Drink water | `DRINK_MSGBOX_ID` = `0x124` |
| High/low heart rate | `HR_WARNING_MSGBOX_ID` = `0x123` |
| Low SpO2 | `SPO2_WARNING_MSGBOX_ID` = `0x122` |
| High stress | `STRESS_WARNING_MSGBOX_ID` = `0x144` |
| Automatic sport detection | `SPORT_DETECTION_MSGBOX_ID` = `0x13b` |

They all end up calling the **common msgbox presenter** (`0x101d6eba` in
1.0.1.77): the code loads the id into `r0`, fills the payload and does
`bl 0x101d6eba`. Removing the alert = neutralising that call at each check.

## 2. Features and patches

| Feature | What it removes | Sites (VA) |
|---|---|---|
| `mygoals` | Daily goal reached popup | `0x100bdde2`, `0x100bde34`, `0x100bde82`, `0x100bdeb6`, `0x100bdeee` |
| `sedentary_reminder` | Sedentary reminder | `0x101ad728`, `0x101adf26` |
| `drink_reminder` | Drink-water reminder | `0x100e2fd6` |
| `hr_warning` | Heart-rate warnings | `0x100be2fa` |
| `spo2_warning` | Low SpO2 warning | `0x100be684` |
| `stress_warning` | Stress warning | `0x100be794` |
| `sport_detection` | Sport detected popup | `0x100de9c6`, `0x101ad98e` |

For all of them `expect` is the original `bl` (4 bytes) and `new` is `00bf00bf`
(`nop; nop`). Exact catalogue (bytes and notes) is in `parcheador/features.json`.

Extras that are not "alerts" but ship in the catalogue:

- Menu apps (`app_running_coach`, `app_workout_records`, `app_active_score`,
  `app_news`, `app_recording`, `app_world_clock`, `app_reminders`, `app_music`,
  `app_camera`, `app_weather`, `app_breathing`, `app_voice`, `app_stopwatch`,
  `app_timers`, `app_alarms`, `app_calculator`, `app_calendar`,
  `app_flashlight`): individual checkboxes grouped under *Menu apps*. Any
  subset rebuilds the 30-row app table (visible rows first, hidden rows at the
  end), adjusts the loops and reindexes the gates. Dynamic, so they combine
  with each other but **not with `sin_ai_apps`** (same table).
- `sin_ai_apps`: hides **Voice Assistant**, **Essential News** and **Recording
  transcription** from the apps menu. Reorders the 30-row apps table
  (`0x10215788`), moves rows 12 (recording) and 20 (voice) to the end, shrinks
  the menu loops (list and circle) from 30 to 28 and forces the bit that hides
  row 10 (news).
- `sin_metas_actividad`: Activity screens show goal `0` instead of `5000/16/90`.
  Redirects the goals getter literal (`0x100dbf44`) to a zero blob
  (`0x102bd1a0`) and zeroes the three fallbacks (`0x100dbf2a`, `0x100dbf34`,
  `0x100dbf3c`). Alternative: the goals can be changed over BLE with
  `GOALS_SET` (0x005e/0x0001) — on the WP3 the payload is **28 bytes big-endian**:
  `>IIIIIB7B` = steps, distance_m, kcal, active_hours*60, exercise_minutes,
  stand_count, 7 flags (ranges: 2000–50000, 1000–99000, 100–5000, 6–12 h,
  30–90, 6–16).

## 3. With the patcher (recommended)

```bash
# from the repo root
python3 parcheador/parcheador.py list                    # list features

python3 parcheador/parcheador.py build \
  --image JX402_w3pro_V1.0.1.77.bin \
  --disable mygoals,sedentary_reminder,drink_reminder,hr_warning,spo2_warning,stress_warning,sport_detection \
  --out watch_no_alerts.bin

python3 parcheador/parcheador.py verify watch_no_alerts.bin
```

Or with the GUI:

```bash
python3 parcheador/gui.py
```

![Step 3 - Features](screenshots/en/paso3.png)

The wizard walks through: **1 Image** (download or pick the official .bin) →
**2 Watch** (optional BLE scan to pick the device) → **3 Features** (presets,
details, tick what to remove) → **4 Build** (output, history, comparison) →
**5 Flash**. The equivalent CLI step for this guide is ticking the alert
features in step 3 and building in step 4 (skip step 5 if you flash with
another tool).

What `build` does internally:

1. Unpacks the outer `AOTA` and `TEMP.bin` (`LZMA` chunks + XZ) and extracts
   `app.bin` from the inner `AOTA`.
2. Checks `expect` at every site and applies `new` (aborts if anything mismatches).
3. Recomputes `app.bin` header checksums (`ACTH`: `img_chksum` at `+0x1C`,
   `hdr_chksum` at `+0x20`), the `fw0_sys` `checksum` in the inner `ota.xml`, and
   `TEMP.bin`'s `file_size`/`orig_size`/`checksum` in the outer `ota.xml`.
4. Recompresses `TEMP.bin` in **2 MiB XZ chunks, preset 6** (same as the SDK; with
   smaller chunks the watch accepts the flash but **does not apply** the image)
   and rebuilds the `AOTA` (header and data CRCs).
5. `verify` re-checks the whole chain.

### Important TEMP requirement

The resulting `TEMP.bin` must be ~**1.55 MB** (not ~1.68 MB). If it comes out
bigger it is being recompressed in small chunks and the watch silently ignores
it. The official SDK builder (`wp2apps ota-image --app app.bin --model wp3`)
produces exactly the same format and can be used to cross-check.

## 4. Alternative: image with Open OS (stub + Loader + apps)

If you also want the **Open OS** from [cmf-watch-sdk](https://github.com/cmf-tech-community/cmf-watch-sdk)
(stub + Loader + apps on NAND), start from its base image (`target/fw-wp3.bin`,
built with `wp2apps firmware --model wp3`) and stack the patcher features on top:

```bash
python3 parcheador/parcheador.py build --image target/fw-wp3.bin \
  --disable mygoals,sin_ai_apps --out fw_wp3_final.bin
```

The result is byte-for-byte identical to
`wp2apps ota-image --app <patched app.bin> --model wp3`. The stub, the Loader
(slot `L`) and the apps installed on NAND survive flashing.

## 5. Flashing

The patcher **does not** flash. Options:

- [cmf-watch3pro-languages](https://github.com/chrispetrou/cmf-watch3pro-languages)
  → `tools/` (`flash_with_agent.py` / `cmf_flash.py` with `cmf_client.py`).
- [cmf-watch-utils](https://github.com/fmctools/cmf-watch-utils) → `cmf_watch_utils.ota_client`
  (needs `pair` first: `python -m cmf_watch_utils.cmf_watch --address <MAC> pair`).

Example with `cmf-watch-utils`:

```bash
cd cmf-watch-utils
uv run --locked python -m cmf_watch_utils.cmf_watch --address <MAC> pair   # bind and save the key
uv run --locked python -m cmf_watch_utils.ota_client \
  --image ../my_watch_no_alerts.bin --address <MAC> --version 0100014d
```

Steps:

1. Watch on the charger, close to the PC, **phone Bluetooth off** (if Gadgetbridge
   is connected the watch does not advertise). Watch screen awake; don't touch it
   while uploading (~1 min).
2. Start the flash with the generated image.
   On Linux/BlueZ **every BLE notification arrives twice**; if the client answers
   both copies the watch rejects the image (`a041 00`, it stays in QR mode /
   version `0.0.1.77`). Use a client with deduplication (<0.2 s), or the
   `ota_client` from cmf-watch-utils. See fmctools/cmf-watch-utils#35.
3. After `transfer complete` (a041 = 01) the watch verifies, installs and reboots
   (~1 min). Check with `cmf_test.py`: `1.0.1.77` = normal; `0.0.1.77` = update
   mode (reflash).
4. If your PC's authkey is lost after a new pairing (it changes on every bind),
   just pair again and continue.

## 6. Adding a new alert (method)

1. Find the id/name in `app.strings` (e.g. `grep -i MSGBOX_ID app.strings`) or the
   popup text.
2. Locate references to the id: in code, `movw r0, #0xNNN` followed by
   `bl 0x101d6eba` (msgbox presenter).
3. Disassemble with capstone (`armdis.py`/`refs.py`, Thumb-2, base `0x10000000`)
   and confirm each site: which function calls it and under which condition.
4. Record `va`, the 4 original bytes (`expect`) and the replacement `new`
   (`00bf00bf` for `bl` → `nop; nop`).
5. Add the feature to `features.json`, build an image and **test it on the
   watch**. If nothing changes, check that `TEMP.bin` is ~1.55 MB.

Do not patch "blindly" by pattern: if `expect` does not match, the image is from
another version.

## 7. Checks and typical errors

- **The version does not prove the patch**: `1.0.1.77` reads the same on stock
  and patched firmware. Check the visible effect (alerts, menu).
- `finish ack error: 00` → the watch rejected the image (almost always duplicate
  notifications or an interruption). Wait 20 s and check the version; if it says
  `0.0.1.77`, reflash.
- The watch doesn't show up in a scan → screen off, pairing QR, or connected to
  the phone. Wake the screen / turn off phone BT / `bluetoothctl power off/on`.
- Image built but no effect → check `TEMP.bin` size (~1.55 MB) and rebuild with
  2 MiB XZ chunks; or build with `wp2apps ota-image`.
- `ota.xml` `<version>`: never touch it.
