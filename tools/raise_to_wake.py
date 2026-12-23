#!/usr/bin/env python3
"""Compatibilidad: toggle «Raise to wake» delegando en configurador/configurador.py.

Uso:
    python3 tools/raise_to_wake.py AA:BB:CC:DD:EE:FF on|off [--key-file RUTA]

La lógica, el catálogo de ajustes y los horarios viven en
configurador/configurador.py (ver docs/configurador.md).
"""
import argparse
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "configurador"))
import configurador as C  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Toggle Raise to wake on a CMF Watch 3 Pro")
    ap.add_argument("address", help="watch BLE address (AA:BB:CC:DD:EE:FF)")
    ap.add_argument("state", choices=["on", "off"], help="enable or disable")
    ap.add_argument("--key-file", help="path to authkey.hex (default: next to cmf_client.py)")
    args = ap.parse_args(argv)
    try:
        C.enviar_ajuste(args.address, "raise-to-wake", args.state, args.key_file)
    except Exception as exc:  # noqa: BLE001 - CLI entry point
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"Raise to wake -> {args.state.upper()} (confirmed by watch)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
