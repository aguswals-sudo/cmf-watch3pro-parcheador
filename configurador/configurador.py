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
import shutil
import subprocess
import sys
import time
from datetime import datetime, time as dtime, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "tools"))

def dir_config() -> Path:
    """Directorio de configuración según el sistema (Linux/macOS/Windows)."""
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
        return base / "cmf-watch"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "cmf-watch"
    return Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / "cmf-watch"


CONFIG_DEFECTO = dir_config() / "config.json"

# Catálogo de ajustes. Cada uno: comando (cmd1, cmd2) de Gadgetbridge y bytes.
AJUSTES = {
    "raise-to-wake": {
        "label": "Levantar para encender",
        "cmd": (0x0062, 0x0001),
        "desc": "Activar pantalla al levantar la muñeca (WAKE_ON_WRIST_RAISE)",
        "valores": ("on", "off"),
        "payload": lambda v, p=None: bytes([1 if v == "on" else 0]),
        "programable": True,
    },
    "hr-monitoring": {
        "label": "Pulso continuo",
        "cmd": (0x009b, 0x0001),
        "desc": "Monitorización continua de frecuencia cardiaca (tipo 1)",
        "valores": ("on", "off"),
        "payload": lambda v, p=None: bytes([0x01, 1 if v == "on" else 0]),
        "programable": True,
    },
    "spo2-monitoring": {
        "label": "Oxígeno en sangre (SpO2)",
        "cmd": (0x009b, 0x0001),
        "desc": "Monitorización continua de SpO2 (tipo 2)",
        "valores": ("on", "off"),
        "payload": lambda v, p=None: bytes([0x02, 1 if v == "on" else 0]),
        "programable": True,
    },
    "stress-monitoring": {
        "label": "Estrés continuo",
        "cmd": (0x009b, 0x0001),
        "desc": "Monitorización continua de estrés (tipo 4)",
        "valores": ("on", "off"),
        "payload": lambda v, p=None: bytes([0x04, 1 if v == "on" else 0]),
        "programable": True,
    },
    "dnd": {
        "label": "No molestar",
        "cmd": (0x0099, 0x0001),
        "desc": "No molestar (DO_NOT_DISTURB)",
        "valores": ("on", "off"),
        "payload": lambda v, p=None: bytes([1 if v == "on" else 0]),
        "programable": True,
    },
    "heart-alerts": {
        "label": "Avisos de pulso y SpO2",
        "cmd": (0xffff, 0x9059),
        "desc": "Avisos de pulso alto/bajo y SpO2 baja; umbrales configurables (low, high, active_high, spo2)",
        "valores": ("on", "off"),
        "params": {"low": 50, "high": 120, "active_high": 150, "spo2": 90},
        "payload": lambda v, p=None: bytes([0x00]) if v == "off" else bytes([
            0x01,
            int((p or {}).get("low", 50)) & 0xFF,
            (int((p or {}).get("high", 120)) or 255) & 0xFF,
            (int((p or {}).get("active_high", 150)) or 255) & 0xFF,
            int((p or {}).get("spo2", 90)) & 0xFF,
            0, 0, 0, 0,
        ]),
        "programable": False,
    },
    "standing-reminder": {
        "label": "Recordatorio de movimiento",
        "cmd": (0x0060, 0x0001),
        "desc": "Recordatorio de sedentarismo («muévete»); umbral fijo 60 min",
        "valores": ("on", "off"),
        "payload": lambda v, p=None: bytes([1 if v == "on" else 0]) + (60).to_bytes(2, "big") + b"\x00" * 8,
        "programable": True,
    },
    "hydration-reminder": {
        "label": "Recordatorio de agua",
        "cmd": (0x0061, 0x0001),
        "desc": "Recordatorio de beber agua; periodo fijo 60 min",
        "valores": ("on", "off"),
        "payload": lambda v, p=None: bytes([1 if v == "on" else 0]) + (60).to_bytes(2, "big") + b"\x00" * 8,
        "programable": True,
    },
    "time-format": {
        "label": "Formato de hora",
        "cmd": (0x005f, 0x0001),
        "desc": "Formato de hora (24h o 12h)",
        "valores": ("24h", "12h"),
        "payload": lambda v, p=None: bytes([0 if v == "24h" else 1]),
    },
    "length-unit": {
        "label": "Unidades de distancia",
        "cmd": (0xffff, 0x9067),
        "desc": "Unidad de distancia (métrico o imperial)",
        "valores": ("metric", "imperial"),
        "payload": lambda v, p=None: bytes([0x01, 0 if v == "metric" else 1]),
    },
    "temp-unit": {
        "label": "Unidad de temperatura",
        "cmd": (0xffff, 0x9068),
        "desc": "Unidad de temperatura (°C o °F)",
        "valores": ("celsius", "fahrenheit"),
        "payload": lambda v, p=None: bytes([0x01, 0 if v == "celsius" else 1]),
    },
    "find-watch": {
        "label": "Encontrar reloj",
        "cmd": (0x005d, 0x0001),
        "desc": "Hace vibrar el reloj para encontrarlo",
        "valores": ("ring",),
        "payload": lambda v, p=None: b"",
        "programable": False,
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
def _payload(ajuste: str, valor: str, params=None) -> bytes:
    if ajuste not in AJUSTES:
        raise ValueError(f"ajuste desconocido: {ajuste}")
    info = AJUSTES[ajuste]
    if valor not in info["valores"]:
        raise ValueError(f"valor inválido para {ajuste}: {valor}")
    p = dict(info.get("params") or {})
    for k, v in (params or {}).items():
        p[k] = int(v)
    return info["payload"](valor, p)


def _recortar_utf8(texto: str, max_bytes: int) -> bytes:
    """Codifica en UTF-8 sin partir un carácter por la mitad."""
    datos = texto.encode("utf-8")
    if len(datos) <= max_bytes:
        return datos
    return datos[:max_bytes].decode("utf-8", "ignore").encode("utf-8")


def _payload_notificacion(titulo: str, cuerpo: str, icono: int = 0) -> bytes:
    """Payload de APP_NOTIFICATION (0x0065/0x0001) como Gadgetbridge."""
    tb = _recortar_utf8(titulo, 20)
    bb = _recortar_utf8(cuerpo, 128)
    return (bytes([icono & 0xFF, 0x00]) + int(time.time()).to_bytes(4, "big")
            + bytes([len(tb)]) + tb + bb)


def registrar_estado(cfg: dict, ajuste: str, valor: str, params=None) -> None:
    """Guarda en la config local el último valor aplicado desde este PC."""
    est = cfg.setdefault("estado", {})
    entrada = {"valor": valor, "cuando": datetime.now().isoformat(timespec="seconds")}
    if params:
        entrada["params"] = {k: int(v) for k, v in params.items()}
    est[ajuste] = entrada


def codificar_alarma(hh: int, mm: int, enabled: bool = True, repeticion: int = 0x7F,
                     etiqueta: str = "", indice: int = 0) -> bytes:
    """Codifica una alarma de 40 bytes como Gadgetbridge (CmfWatchProSupport.onSetAlarms)."""
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        raise ValueError(f"hora de alarma inválida: {hh:02d}:{mm:02d}")
    seg = hh * 3600 + mm * 60
    lbl = etiqueta.encode("utf-8")[:8]
    return (seg.to_bytes(4, "big") + bytes([indice & 0xFF, 1 if enabled else 0,
                                           repeticion & 0xFF, 0xFF]) + bytes(24)
            + bytes(8 - len(lbl)) + lbl)


def codificar_alarmas(horas, repeticion: int = 0x7F, enabled: bool = True) -> bytes:
    """`horas` = iterable de tuplas (hh, mm) o cadenas «HH:MM»."""
    out = b""
    for i, h in enumerate(horas):
        if isinstance(h, str):
            t = parse_hora(h)
            hh, mm = t.hour, t.minute
        else:
            hh, mm = h
        out += codificar_alarma(hh, mm, enabled=enabled, repeticion=repeticion, indice=i)
    return out


async def _enviar_async(address: str, ajuste: str, valor: str, key_file=None, params=None, aviso=None) -> None:
    import cmf_client

    if key_file:
        cmf_client.AUTHKEY_FILE = str(key_file)
    cmd = AJUSTES[ajuste]["cmd"]
    client = cmf_client.CmfClient(address)
    await client.connect()
    try:
        await client.authenticate()
        await client.send_cmd(cmd, _payload(ajuste, valor, params))
        # El reloj aplica el ajuste pero (a diferencia de Gadgetbridge) no
        # siempre devuelve acuse a este cliente; esperar un poco antes de cerrar.
        try:
            await client.expect(cmd, timeout=1.5)
        except (asyncio.TimeoutError, TimeoutError):
            pass
        if aviso:
            titulo, cuerpo = aviso
            await client.send_cmd((0x0065, 0x0001), _payload_notificacion(titulo, cuerpo))
            await asyncio.sleep(0.6)
        else:
            await asyncio.sleep(0.5)
    finally:
        await client.disconnect()


def enviar_ajuste(address: str, ajuste: str, valor: str, key_file=None, params=None, aviso=None) -> None:
    asyncio.run(_enviar_async(address, ajuste, valor, key_file, params, aviso))


async def _notificar_async(address: str, titulo: str, cuerpo: str, key_file=None) -> None:
    import cmf_client
    if key_file:
        cmf_client.AUTHKEY_FILE = str(key_file)
    client = cmf_client.CmfClient(address)
    await client.connect()
    try:
        await client.authenticate()
        await client.send_cmd((0x0065, 0x0001), _payload_notificacion(titulo, cuerpo))
        await asyncio.sleep(0.6)
    finally:
        await client.disconnect()


def enviar_notificacion(address: str, titulo: str, cuerpo: str, key_file=None) -> None:
    asyncio.run(_notificar_async(address, titulo, cuerpo, key_file))


async def _leer_estado_async(address: str, key_file=None) -> dict:
    """Conecta, autentica y devuelve lo que el reloj sí expone por BLE."""
    import cmf_client
    if key_file:
        cmf_client.AUTHKEY_FILE = str(key_file)
    client = cmf_client.CmfClient(address)
    await client.connect()
    try:
        await client.authenticate()
        firmware = await client.get_firmware_version()
        return {"address": address, "firmware": firmware,
                "hora": datetime.now().isoformat(timespec="seconds")}
    finally:
        await client.disconnect()


def leer_estado(address: str, key_file=None) -> dict:
    return asyncio.run(_leer_estado_async(address, key_file))


async def _enviar_cmd_async(address: str, cmd, payload: bytes, key_file=None) -> None:
    import cmf_client
    if key_file:
        cmf_client.AUTHKEY_FILE = str(key_file)
    client = cmf_client.CmfClient(address)
    await client.connect()
    try:
        await client.authenticate()
        await client.send_cmd(cmd, payload)
        try:
            await client.expect(cmd, timeout=1.5)
        except (asyncio.TimeoutError, TimeoutError):
            pass
        await asyncio.sleep(0.4)
    finally:
        await client.disconnect()


def enviar_cmd(address: str, cmd, payload: bytes, key_file=None) -> None:
    asyncio.run(_enviar_cmd_async(address, cmd, payload, key_file))


def horario_de(cfg: dict, ajuste: str):
    prog = (cfg.get("schedules") or {}).get(ajuste)
    if not prog:
        raise ValueError(f"no hay horario guardado para {ajuste}")
    return parse_hora(prog["on"]), parse_hora(prog["off"])


def aplicar_programado(cfg: dict, ahora=None, key_file=None, ajuste=None, avisar=False):
    """Manda el/los ajuste(s) según su horario y la hora actual (o `ahora`).

    Con `ajuste=None` aplica todos los que tengan horario guardado (o el campo
    antiguo `ajuste` si no hay `schedules`). Devuelve el valor si es uno solo,
    o un dict {ajuste: valor} si son varios.
    """
    address = cfg.get("address")
    if not address:
        raise ValueError("falta 'address' en la configuración")
    sched = cfg.get("schedules") or {}
    if ajuste:
        nombres = [ajuste]
    elif sched:
        nombres = sorted(sched)
    else:
        nombres = [cfg.get("ajuste", "raise-to-wake")]
    ahora_dt = ahora or datetime.now()
    resultados = {}
    for nombre in nombres:
        if AJUSTES.get(nombre, {}).get("programable") is False:
            continue
        on_at, off_at = horario_de(cfg, nombre)
        valor = "on" if estado_programado(ahora_dt.time(), on_at, off_at) else "off"
        aviso = None
        if avisar:
            etiqueta = AJUSTES.get(nombre, {}).get("label", nombre)
            aviso = ("Horario aplicado", f"{etiqueta}: {valor}")
        enviar_ajuste(address, nombre, valor, key_file, aviso=aviso)
        registrar_estado(cfg, nombre, valor)
        resultados[nombre] = valor
    if len(resultados) == 1:
        return next(iter(resultados.values()))
    return resultados


def esperar_y_aplicar(cfg: dict, key_file=None, dormir=time.sleep, log=print) -> None:
    """Bucle del daemon: aplica los horarios ahora y en cada transición."""
    sched = cfg.get("schedules") or {}
    if not sched:
        raise ValueError("no hay horarios guardados en la configuración")
    log(f"[{time.strftime('%H:%M:%S')}] configurador: {len(sched)} horario(s)")
    try:
        aplicar_programado(cfg, key_file=key_file, avisar=True)
        try:
            guardar_config(cfg)
        except Exception:
            pass
        _notificar("CMF Watch: horarios aplicados al arrancar")
    except Exception as exc:  # noqa: BLE001 - el daemon no debe morir
        log(f"error aplicando al arrancar: {exc}")
    while True:
        ahora = datetime.now()
        proximos = []
        for nombre in sorted(sched):
            if AJUSTES.get(nombre, {}).get("programable") is False:
                continue
            on_at, off_at = horario_de(cfg, nombre)
            cuando, estado = proxima_transicion(ahora, on_at, off_at)
            proximos.append((cuando, nombre, estado))
        if not proximos:
            raise ValueError("no hay ajustes programables con horario")
        cuando, nombre, estado = min(proximos, key=lambda x: x[0])
        segundos = max(1.0, (cuando - datetime.now()).total_seconds())
        log(f"próximo cambio: {nombre} -> {estado and 'on' or 'off'} a las {cuando.strftime('%Y-%m-%d %H:%M')}")
        dormir(segundos)
        try:
            valor = aplicar_programado(cfg, key_file=key_file, ajuste=nombre, avisar=True)
            try:
                guardar_config(cfg)
            except Exception:
                pass
            log(f"aplicado: {nombre} -> {valor}")
            _notificar(f"CMF Watch: {nombre} -> {valor}")
        except Exception as exc:  # noqa: BLE001 - el daemon no debe morir
            log(f"error aplicando {nombre}: {exc}")

def _notificar(texto: str) -> None:
    """Aviso de escritorio opcional (notify-send) si está disponible."""
    try:
        if sys.platform == "darwin":
            script = f'display notification {json.dumps(texto)} with title "CMF Watch 3 Pro Tools"'
            subprocess.run(["osascript", "-e", script], timeout=5,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        exe = shutil.which("notify-send")
        if not exe:
            return
        subprocess.run([exe, "CMF Watch 3 Pro Tools", texto], timeout=5,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


def unidad_systemd(config_path=None) -> str:
    """Texto de una unidad systemd de usuario para el daemon del configurador."""
    cfg = str(Path(config_path) if config_path else CONFIG_DEFECTO)
    script = RAIZ / "configurador" / "configurador.py"
    return (
        "[Unit]\n"
        "Description=CMF Watch 3 Pro configurador (horarios por BLE)\n"
        "After=bluetooth.target\n\n"
        "[Service]\n"
        "Type=simple\n"
        f"ExecStart=/usr/bin/env python3 {script} --config {cfg} daemon\n"
        "Restart=on-failure\n"
        "RestartSec=10\n\n"
        "[Install]\n"
        "WantedBy=default.target\n"
    )


def escribir_unidad_systemd(config_path=None, destino=None) -> Path:
    ruta = Path(destino) if destino else Path.home() / ".config" / "systemd" / "user" / "cmf-watch-configurador.service"
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(unidad_systemd(config_path), encoding="utf-8")
    return ruta


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Configurador del CMF Watch 3 Pro (ajustes por BLE)")
    ap.add_argument("--config", help=f"ruta de config (defecto: {CONFIG_DEFECTO})")
    ap.add_argument("--address", help="dirección BLE del reloj (o en config)")
    ap.add_argument("--key-file", help="ruta de authkey.hex (defecto: tools/authkey.hex)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sp_list = sub.add_parser("list", help="lista los ajustes disponibles")
    sp_list.add_argument("--json", action="store_true", dest="as_json", help="salida JSON")
    sp_unit = sub.add_parser("systemd-unit", help="muestra o escribe una unidad systemd de usuario para el daemon")
    sp_unit.add_argument("--write", action="store_true", help="escribe la unidad en ~/.config/systemd/user/")

    sp = sub.add_parser("set", help="manda un ajuste al reloj ahora")
    sp.add_argument("ajuste", choices=sorted(AJUSTES))
    sp.add_argument("valor", choices=sorted({v for info in AJUSTES.values() for v in info["valores"]}))
    sp.add_argument("--param", action="append", default=[], metavar="K=V",
                    help="parámetro del ajuste (p. ej. --param low=50 --param high=120)")
    sp.add_argument("--address", dest="sub_address", help="dirección BLE del reloj")
    sp.add_argument("--key-file", dest="sub_key_file", help="ruta de authkey.hex")

    sp = sub.add_parser("schedule", help="muestra o guarda el horario")
    sp.add_argument("accion", choices=["show", "set"])
    sp.add_argument("--ajuste", default="raise-to-wake", choices=sorted(AJUSTES))
    sp.add_argument("--on", help="hora de encender, HH:MM")
    sp.add_argument("--off", help="hora de apagar, HH:MM")
    sp.add_argument("--address", dest="sub_address", help="dirección BLE del reloj")

    sp_al = sub.add_parser("alarms", help="escribe alarmas en el reloj (formato Gadgetbridge)")
    sp_al.add_argument("accion", choices=["set"])
    sp_al.add_argument("--alarm", action="append", required=True, metavar="HH:MM",
                       help="hora de alarma; repite --alarm para varias")
    sp_al.add_argument("--repeat", default="127", help="máscara de repetición (defecto 127 = diaria)")
    sp_al.add_argument("--address", dest="sub_address", help="dirección BLE del reloj")
    sp_al.add_argument("--key-file", dest="sub_key_file", help="ruta de authkey.hex")

    sub.add_parser("apply", help="aplica ahora el estado que toca según el horario")
    sub.add_parser("daemon", help="bucle que aplica en cada transición")

    args = ap.parse_args(argv)
    ruta_cfg = args.config
    address = getattr(args, "sub_address", None) or args.address
    key_file = getattr(args, "sub_key_file", None) or args.key_file

    if args.cmd == "list":
        if getattr(args, "as_json", False):
            out = {n: {"desc": i["desc"], "cmd": list(i["cmd"]), "valores": list(i["valores"]),
                       "programable": i.get("programable", True)} for n, i in AJUSTES.items()}
            print(json.dumps(out, ensure_ascii=False, indent=2))
        else:
            for nombre, info in AJUSTES.items():
                print(f"{nombre}: {info['desc']} — cmd 0x{info['cmd'][0]:04x}/0x{info['cmd'][1]:04x} ({'/'.join(info['valores'])})")
        return 0

    if args.cmd == "systemd-unit":
        if args.write:
            ruta = escribir_unidad_systemd(ruta_cfg)
            print(f"unidad escrita en {ruta}\n  systemctl --user daemon-reload\n  systemctl --user enable --now cmf-watch-configurador.service")
        else:
            print(unidad_systemd(ruta_cfg), end="")
        return 0

    if args.cmd == "set":
        cfg = cargar_config(ruta_cfg)
        address = address or cfg.get("address")
        if not address:
            print("error: falta la dirección del reloj (--address o 'address' en la config)", file=sys.stderr)
            return 2
        params = {}
        for item in getattr(args, "param", []) or []:
            if "=" not in item:
                print(f"error: --param debe ser K=V (recibido: {item!r})", file=sys.stderr)
                return 2
            k, v = item.split("=", 1)
            try:
                params[k.strip()] = int(v)
            except ValueError:
                print(f"error: --param {k} debe ser entero", file=sys.stderr)
                return 2
        enviar_ajuste(address, args.ajuste, args.valor, key_file, params or None)
        if params:
            cfg.setdefault("params", {})[args.ajuste] = params
        registrar_estado(cfg, args.ajuste, args.valor, params)
        cfg["address"] = address
        try:
            guardar_config(cfg, ruta_cfg)
        except Exception:
            pass
        print(f"{args.ajuste} -> {args.valor} (enviado)")
        return 0

    if args.cmd == "alarms":
        cfg = cargar_config(ruta_cfg)
        address = address or cfg.get("address")
        if not address:
            print("error: falta la dirección del reloj (--address o 'address' en la config)", file=sys.stderr)
            return 2
        horas = []
        for h in args.alarm:
            try:
                t = parse_hora(h)
            except Exception:
                print(f"error: alarma inválida: {h!r} (usa HH:MM)", file=sys.stderr)
                return 2
            horas.append((t.hour, t.minute))
        payload = codificar_alarmas(horas, repeticion=int(args.repeat, 0))
        enviar_cmd(address, (0x0063, 0x0001), payload, key_file)
        print(f"alarmas enviadas: {', '.join(args.alarm)}")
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
        if AJUSTES[args.ajuste].get("programable") is False:
            print(f"error: {args.ajuste} no se puede programar", file=sys.stderr)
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
        try:
            guardar_config(cfg, ruta_cfg)
        except Exception:
            pass
        print(f"aplicado: {valor}")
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
