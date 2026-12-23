#!/usr/bin/env python3
"""Configurador del CMF Watch 3 Pro: ajustes del sistema por BLE.

Convierte el proyecto en un configurador en vivo del reloj (además del
parcheador de firmware):
- `list`: catálogo de ajustes y su comando.
- `set <ajuste> on|off`: manda el ajuste al reloj por BLE ahora.
- `schedule set/show`: guarda/muestra el horario de un ajuste en
  ~/.config/cmf-watch/config.json.
- `apply`: aplica ahora el estado que toca según el horario guardado.
- `daemon`: bucle que espera a la próxima transición y aplica el ajuste
  (para systemd user unit / cron / ejecución continua).

Los ajustes solo cambian por BLE; hace falta el reloj anunciando, el móvil
sin Bluetooth (una sola sesión BLE) y `bleak` + `pycryptodome`.
"""
import argparse
import asyncio
import json
import os
import sys
import time
from datetime import datetime, time as dtime, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "tools"))

CONFIG_DEFECTO = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "cmf-watch" / "config.json"

# Catálogo de ajustes. Cada uno: comando (cmd1, cmd2) de Gadgetbridge y bytes.
AJUSTES = {
    "raise-to-wake": {
        "cmd": (0x0062, 0x0001),
        "desc": "Activar pantalla al levantar la muñeca (WAKE_ON_WRIST_RAISE)",
        "valores": ("on", "off"),
    },
}


# ---------------------------------------------------------------------------
# Horarios y configuración (stdlib, testeable sin reloj)
# ---------------------------------------------------------------------------
def parse_hora(texto: str) -> dtime:
    """Convierte «HH:MM» en datetime.time; lanza ValueError si no es válido."""
    hh, mm = texto.split(":")
    t = dtime(int(hh), int(mm))
    return t


def formatea_hora(t: dtime) -> str:
    return t.strftime("%H:%M")


def cargar_config(ruta=None) -> dict:
    ruta = Path(ruta) if ruta else CONFIG_DEFECTO
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError as exc:
        raise ValueError(f"configuración inválida en {ruta}: {exc}") from exc


def guardar_config(cfg: dict, ruta=None) -> Path:
    ruta = Path(ruta) if ruta else CONFIG_DEFECTO
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return ruta


def estado_programado(ahora: dtime, on_at: dtime, off_at: dtime) -> bool:
    """True si a esa hora toca «on».

    Soporta horario diurno (on < off) y nocturno (on > off, p. ej. on 07:00,
    off 23:00 también es diurno; on 20:00 off 06:00 cruza medianoche).
    """
    if on_at == off_at:
        raise ValueError("on y off no pueden ser iguales")
    if on_at < off_at:
        return on_at <= ahora < off_at
    return ahora >= on_at or ahora < off_at


def proxima_transicion(ahora: datetime, on_at: dtime, off_at: dtime):
    """Devuelve (cuándo, estado) de la siguiente transición estrictamente futura."""
    if on_at == off_at:
        raise ValueError("on y off no pueden ser iguales")
    candidatos = []
    for dias in (0, 1, 2):
        dia = (ahora + timedelta(days=dias)).date()
        for t, estado in ((on_at, True), (off_at, False)):
            cuando = datetime.combine(dia, t).replace(tzinfo=ahora.tzinfo)
            if cuando > ahora:
                candidatos.append((cuando, estado))
    return min(candidatos, key=lambda c: c[0])


# ---------------------------------------------------------------------------
# BLE (importa bleak/pycryptodome solo cuando se usa)
# ---------------------------------------------------------------------------
def _payload(ajuste: str, valor: str) -> bytes:
    if ajuste not in AJUSTES:
        raise ValueError(f"ajuste desconocido: {ajuste}")
    if valor not in AJUSTES[ajuste]["valores"]:
        raise ValueError(f"valor inválido para {ajuste}: {valor}")
    return bytes([0x01 if valor == "on" else 0x00])


async def _enviar_async(address: str, ajuste: str, valor: str, key_file=None) -> None:
    import cmf_client

    if key_file:
        cmf_client.AUTHKEY_FILE = str(key_file)
    cmd = AJUSTES[ajuste]["cmd"]
    client = cmf_client.CmfClient(address)
    await client.connect()
    try:
        await client.authenticate()
        await client.send_cmd(cmd, _payload(ajuste, valor))
        # El reloj aplica el ajuste pero (a diferencia de Gadgetbridge) no
        # siempre devuelve acuse a este cliente; esperar un poco antes de cerrar.
        try:
            await client.expect(cmd, timeout=1.5)
        except (asyncio.TimeoutError, TimeoutError):
            pass
        await asyncio.sleep(0.5)
    finally:
        await client.disconnect()


def enviar_ajuste(address: str, ajuste: str, valor: str, key_file=None) -> None:
    asyncio.run(_enviar_async(address, ajuste, valor, key_file))


def horario_de(cfg: dict, ajuste: str):
    prog = (cfg.get("schedules") or {}).get(ajuste)
    if not prog:
        raise ValueError(f"no hay horario guardado para {ajuste}")
    return parse_hora(prog["on"]), parse_hora(prog["off"])


def aplicar_programado(cfg: dict, ahora=None, key_file=None) -> str:
    """Manda el ajuste según el horario y la hora actual (o `ahora`)."""
    ajuste = cfg.get("ajuste", "raise-to-wake")
    address = cfg.get("address")
    if not address:
        raise ValueError("falta 'address' en la configuración")
    on_at, off_at = horario_de(cfg, ajuste)
    ahora_dt = ahora or datetime.now()
    valor = "on" if estado_programado(ahora_dt.time(), on_at, off_at) else "off"
    enviar_ajuste(address, ajuste, valor, key_file)
    return valor


def esperar_y_aplicar(cfg: dict, key_file=None, dormir=time.sleep, log=print) -> None:
    """Bucle del daemon: aplica ahora y luego en cada transición."""
    ajuste = cfg.get("ajuste", "raise-to-wake")
    on_at, off_at = horario_de(cfg, ajuste)
    log(f"[{time.strftime('%H:%M:%S')}] configurador: {ajuste} on {formatea_hora(on_at)} / off {formatea_hora(off_at)}")
    try:
        aplicar_programado(cfg, key_file=key_file)
    except Exception as exc:  # noqa: BLE001 - el daemon no debe morir
        log(f"error aplicando al arrancar: {exc}")
    while True:
        cuando, estado = proxima_transicion(datetime.now(), on_at, off_at)
        segundos = max(1.0, (cuando - datetime.now()).total_seconds())
        log(f"próximo cambio: {estado and 'on' or 'off'} a las {cuando.strftime('%Y-%m-%d %H:%M')}")
        dormir(segundos)
        try:
            aplicar_programado(cfg, key_file=key_file)
        except Exception as exc:  # noqa: BLE001 - el daemon no debe morir
            log(f"error aplicando: {exc}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Configurador del CMF Watch 3 Pro (ajustes por BLE)")
    ap.add_argument("--config", help=f"ruta de config (defecto: {CONFIG_DEFECTO})")
    ap.add_argument("--address", help="dirección BLE del reloj (o en config)")
    ap.add_argument("--key-file", help="ruta de authkey.hex (defecto: tools/authkey.hex)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="lista los ajustes disponibles")

    sp = sub.add_parser("set", help="manda un ajuste al reloj ahora")
    sp.add_argument("ajuste", choices=sorted(AJUSTES))
    sp.add_argument("valor", choices=["on", "off"])
    sp.add_argument("--address", dest="sub_address", help="dirección BLE del reloj")
    sp.add_argument("--key-file", dest="sub_key_file", help="ruta de authkey.hex")

    sp = sub.add_parser("schedule", help="muestra o guarda el horario")
    sp.add_argument("accion", choices=["show", "set"])
    sp.add_argument("--ajuste", default="raise-to-wake", choices=sorted(AJUSTES))
    sp.add_argument("--on", help="hora de encender, HH:MM")
    sp.add_argument("--off", help="hora de apagar, HH:MM")
    sp.add_argument("--address", dest="sub_address", help="dirección BLE del reloj")

    sub.add_parser("apply", help="aplica ahora el estado que toca según el horario")
    sub.add_parser("daemon", help="bucle que aplica en cada transición")

    args = ap.parse_args(argv)
    ruta_cfg = args.config
    address = getattr(args, "sub_address", None) or args.address
    key_file = getattr(args, "sub_key_file", None) or args.key_file

    if args.cmd == "list":
        for nombre, info in AJUSTES.items():
            print(f"{nombre}: {info['desc']} — cmd 0x{info['cmd'][0]:04x}/0x{info['cmd'][1]:04x} ({'/'.join(info['valores'])})")
        return 0

    if args.cmd == "set":
        cfg = cargar_config(ruta_cfg)
        address = address or cfg.get("address")
        if not address:
            print("error: falta la dirección del reloj (--address o 'address' en la config)", file=sys.stderr)
            return 2
        enviar_ajuste(address, args.ajuste, args.valor, key_file)
        print(f"{args.ajuste} -> {args.valor} (enviado)")
        return 0

    if args.cmd == "schedule":
        cfg = cargar_config(ruta_cfg)
        horarios = cfg.setdefault("schedules", {})
        if args.accion == "show":
            print(json.dumps(horarios, ensure_ascii=False, indent=2) if horarios else "(sin horarios)")
            return 0
        if not args.on or not args.off:
            print("error: 'schedule set' necesita --on HH:MM y --off HH:MM", file=sys.stderr)
            return 2
        on_at, off_at = parse_hora(args.on), parse_hora(args.off)
        if on_at == off_at:
            print("error: --on y --off no pueden ser iguales", file=sys.stderr)
            return 2
        horarios[args.ajuste] = {"on": formatea_hora(on_at), "off": formatea_hora(off_at)}
        cfg["ajuste"] = args.ajuste
        if address:
            cfg["address"] = address
        ruta = guardar_config(cfg, ruta_cfg)
        print(f"horario guardado en {ruta}: {args.ajuste} on {formatea_hora(on_at)} / off {formatea_hora(off_at)}")
        return 0

    cfg = cargar_config(ruta_cfg)
    if address:
        cfg["address"] = address
    if args.cmd == "apply":
        valor = aplicar_programado(cfg, key_file=key_file)
        print(f"aplicado: {cfg.get('ajuste', 'raise-to-wake')} -> {valor}")
        return 0

    esperar_y_aplicar(cfg, key_file=key_file)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(0)
    except Exception as exc:  # noqa: BLE001 - mensaje limpio en CLI
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1)
