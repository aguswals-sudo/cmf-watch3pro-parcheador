#!/usr/bin/env python3
"""Toggle «Raise to wake» / «Display on lift» on a CMF Watch 3 Pro over BLE.

Opcode taken from Gadgetbridge (AGPL) `cmfwatchpro`:
    CmfCommand.WAKE_ON_WRIST_RAISE = (0x0062, 0x0001)
    payload: one byte, 0x01 = enabled, 0x00 = disabled
(`CmfPreferences.setDisplayOnLift`). Write-only: the watch has no GET for it.

Requires `bleak` and `pycryptodome` (only for these optional tools; the
patcher itself stays standard-library only).

Usage:
    python3 tools/raise_to_wake.py AA:BB:CC:DD:EE:FF on
    python3 tools/raise_to_wake.py AA:BB:CC:DD:EE:FF off
    python3 tools/raise_to_wake.py AA:BB:CC:DD:EE:FF off --key-file ~/.cmf_authkey.hex

The first run pairs with the watch (accept the prompt on the watch; an
`AT GETSECRET` exchange happens over the shell channel) and saves the key
(hex, mode 0600) to `tools/authkey.hex` — or to `--key-file`.

The watch accepts one BLE session at a time: turn off the phone's Bluetooth
(or close Nothing X/Gadgetbridge on the phone) before running this, and do not
run it while another connection is open.

Schedule it with cron / a systemd user timer on a Linux machine with a
Bluetooth adapter in range, e.g. (crontab -e):
    0 23 * * *  cd ~/cmf-watch3pro-parcheador && python3 tools/raise_to_wake.py AA:BB:CC:DD:EE:FF off
    0 7  * * *  cd ~/cmf-watch3pro-parcheador && python3 tools/raise_to_wake.py AA:BB:CC:DD:EE:FF on

This tool only rewrites the watch setting; it does not patch firmware.
"""
import argparse
import asyncio
import sys

import cmf_client
from cmf_ble import WAKE_ON_WRIST_RAISE


async def set_wake_on_raise(address: str, enabled: bool) -> None:
    client = cmf_client.CmfClient(address)
    await client.connect()
    try:
        await client.authenticate()
        payload = bytes([0x01 if enabled else 0x00])
        await client.send_cmd(WAKE_ON_WRIST_RAISE, payload)
        # The watch echoes the same command back; wait for it so the value is
        # applied before disconnecting (closing right after the write can drop it).
        await client.expect(WAKE_ON_WRIST_RAISE, timeout=10.0)
    finally:
        await client.disconnect()
    print(f"Raise to wake -> {'ON' if enabled else 'OFF'} (confirmed by watch)")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Toggle Raise to wake on a CMF Watch 3 Pro")
    ap.add_argument("address", help="watch BLE address (AA:BB:CC:DD:EE:FF)")
    ap.add_argument("state", choices=["on", "off"], help="enable or disable")
    ap.add_argument("--key-file", help="path to authkey.hex (default: next to cmf_client.py)")
    args = ap.parse_args(argv)
    if args.key_file:
        cmf_client.AUTHKEY_FILE = args.key_file
    try:
        asyncio.run(set_wake_on_raise(args.address, args.state == "on"))
    except Exception as exc:  # noqa: BLE001 - CLI entry point
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
