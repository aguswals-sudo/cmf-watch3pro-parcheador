#!/usr/bin/env python3
"""Interfaz gráfica (Tkinter) de CMF Watch 3 Pro Tools.

Asistente por pasos: descargar la imagen oficial, elegir el reloj por BLE,
marcar funciones a quitar, generar la imagen parcheada (con historial y
comparación) y flashearla. Incluye una vista «Configurador» para los ajustes
del reloj por BLE (horario de Raise to wake).

No usa BLE salvo en los pasos de flashear/configurar y en la detección de
dispositivos; el parcheo lo hace parcheador.py (mismo directorio).
"""
import hashlib
import json
import os
import shutil
import sys
import tarfile
import tempfile
import threading
import urllib.request
import webbrowser
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import parcheador as P  # noqa: E402

TITULO = "CMF Watch 3 Pro Tools"
REPO_URL = "https://github.com/aguswals-sudo/cmf-watch3pro-tools"
APP_VERSION = "1.0.8"
# CDN de Nothing (S3/CloudFront): enlace oficial indexado por Nothing Archive y
# usado por cmf-watch3pro-languages. Se verifica el SHA-256 tras descargar.
URL_OFICIAL = ("https://dmen2t88o28qi.cloudfront.net/ota/"
               "1779242269230JX402_08_ATS3089C_V1.0.1.77_GPS_V6_20260418.bin")
URL_MIRROR = ("https://media.githubusercontent.com/media/fmctools/cmf-watch-utils/"
              "main/dumps/binaries/firmware/JX402_w3pro_V1.0.1.77.bin")


def imagen_urls():
    """Fuentes por orden: CMF_FIRMWARE_URL, CDN oficial de Nothing, mirror comunitario."""
    override = os.environ.get("CMF_FIRMWARE_URL")
    if override:
        return [override]
    return [URL_OFICIAL, URL_MIRROR]


def imagen_url():
    return imagen_urls()[0]


_NOMBRES_IMAGEN = (
    "JX402_w3pro_V1.0.1.77.bin",
    "ORIGINAL_JX402_08_ATS3089C_V1.0.1.77.bin",
)


def _imagen_por_defecto():
    """La imagen oficial, si está junto al repo (cualquiera de los nombres usuales)."""
    for nombre in _NOMBRES_IMAGEN:
        for carpeta in (HERE.parent, HERE):
            p = carpeta / nombre
            if p.is_file():
                return p
    return Path.home() / "Descargas" / _NOMBRES_IMAGEN[0]


IMAGEN_OFICIAL = _imagen_por_defecto()


# ----------------------------------------------------------------------------
# Lógica (sin Tk, reutilizable y testeable)
# ----------------------------------------------------------------------------
def cargar_cfg(ruta=None):
    return P.load_config(ruta)


def inspeccionar(ruta_img, cfg=None, log=print):
    """Valida que la imagen es un AOTA oficial 1.0.1.77 y devuelve un resumen."""
    cfg = cfg or cargar_cfg()
    blob = Path(ruta_img).read_bytes()
    F, Fi, hdr_o, _hdr_i = P.extract_app(blob, cfg, Path(ruta_img).name)
    xml_o = F["ota.xml"].decode("utf-8")
    xml_i = Fi["ota.xml"].decode("utf-8")
    errs = P.check_version(xml_o, xml_i, hdr_o, cfg)
    if errs:
        raise P.ParcheadorError("\n".join(errs))
    sha = hashlib.sha256(blob).hexdigest()
    return {
        "bytes": len(blob),
        "sha256": sha,
        "version": cfg["firmware"]["commercial_version"],
        "build": cfg["firmware"]["version_name"],
        "board": cfg["firmware"]["board_name"],
    }


def generar(ruta_in, ruta_out, ids_disable, features_path=None, log=print):
    """Genera la imagen parcheada. `ids_disable` = features a quitar."""
    cfg = cargar_cfg(features_path)
    fmap = P.feature_map(cfg)
    for fid in ids_disable:
        if fid not in fmap:
            raise P.ParcheadorError(f"feature desconocida: {fid}")

    P.check_feature_conflicts(cfg, ids_disable)
    blob = Path(ruta_in).read_bytes()
    log(f"Imagen de entrada: {ruta_in} ({len(blob):,} B)")
    F, Fi, hdr_o, _hdr_i = P.extract_app(blob, cfg, Path(ruta_in).name)
    xml_o = F["ota.xml"].decode("utf-8")
    xml_i = Fi["ota.xml"].decode("utf-8")
    errs = P.check_version(xml_o, xml_i, hdr_o, cfg)
    if errs:
        raise P.ParcheadorError("\n".join(errs))
    log(f"Firmware verificado: {cfg['firmware']['commercial_version']} "
        f"(build {cfg['firmware']['version_name']}, board {cfg['firmware']['board_name']})")

    app = bytearray(Fi["app.bin"])
    total = 0
    grupo_apps = [fid for fid in ids_disable if fmap[fid].get("group") == "apps_menu"]
    for fid in ids_disable:
        if fid in grupo_apps:
            continue
        changed, already = P.apply_feature(app, fmap[fid], disable=True)
        total += changed
        log(f"  {fid}: {changed} sitio(s) parcheados, {already} ya estaban")
    if grupo_apps:
        rows = [int(fmap[fid]["row"]) for fid in grupo_apps]
        changed, already = P.apply_apps_menu(app, cfg, rows)
        total += changed
        log(f"  apps del menú: {len(rows)} ocultas -> {changed} sitio(s) parcheados, {already} ya estaban")
    if total == 0:
        log("Sin cambios: la salida será idéntica a la entrada.")
        result = blob
    else:
        img_ck, hdr_ck = P.update_acth_checksums(app)
        log(f"ACTH app.bin: img 0x{img_ck:08x}, hdr 0x{hdr_ck:08x}")
        result, meta = P.rebuild_image(blob, cfg, bytes(app))
        log(f"AOTA interno: {meta['inner_size']} B · TEMP: {meta['temp_size']} B "
            f"(crc32 0x{meta['crc_lz']:08x})")
        check = P.verify_blob(result, cfg)
        if check["errors"]:
            raise P.ParcheadorError("la imagen generada no pasa la verificación interna:\n  - "
                                    + "\n  - ".join(check["errors"]))

    P.write_atomic(Path(ruta_out), result)
    sha = hashlib.sha256(result).hexdigest()
    log(f"Guardada: {ruta_out} ({len(result):,} B)")
    log(f"SHA-256: {sha}")
    return {"sha256": sha, "bytes": len(result), "out": str(ruta_out)}


def verificar(ruta_img, features_path=None, log=print):
    cfg = cargar_cfg(features_path)
    blob = Path(ruta_img).read_bytes()
    log(f"Verificando {ruta_img} ({len(blob):,} B)…")
    chk = P.verify_blob(blob, cfg)
    for line in chk.get("lines", []):
        log("  " + line)
    for w in chk.get("warnings", []):
        log("  AVISO: " + w)
    for e in chk.get("errors", []):
        log("  ERROR: " + e)
    if not chk["errors"]:
        log("Resultado: OK")
    return chk


def resumen_imagen(ruta_img, cfg=None):
    """Lee una imagen y devuelve estado por feature (activa/desactivada/mixta/desconocida)."""
    cfg = cfg or cargar_cfg()
    blob = Path(ruta_img).read_bytes()
    F, Fi, _h, _i = P.extract_app(blob, cfg, Path(ruta_img).name)
    app = Fi["app.bin"]
    meta = cfg.get("apps_menu") or {}
    base = cfg["firmware"]["base_va_int"]
    tab_rows, nvis, row_keys = [], None, meta.get("row_keys") or []
    try:
        off_tab = int(meta["table_va"], 16) - base
        nrows, rsize = int(meta["rows"]), int(meta["row_size"])
        tab_rows = [bytes(app[off_tab + r * rsize:off_tab + (r + 1) * rsize]) for r in range(nrows)]
        off_loop = int(meta["loops"][0]["va"], 16) - base
        nvis = app[off_loop]
    except Exception:
        tab_rows, nvis = [], None
    filas = []
    for feat in cfg["features"]:
        if feat.get("group") == "apps_menu":
            if nvis is not None:
                r = int(feat.get("row", -1))
                key = row_keys[r] if 0 <= r < len(row_keys) else None
                pos = next((i for i, blk in enumerate(tab_rows) if blk[:8].hex() == key), None)
                est_f = "activa" if (pos is not None and pos < nvis) else "desactivada"
            else:
                est_f = "desconocida"
            filas.append((feat["id"], est_f, 0, 1))
            continue
        n_exp, n_new, unknown = P.classify_feature(app, feat)
        total = len(feat["patches"])
        if n_new == total:
            estado_f = "desactivada"
        elif n_exp == total:
            estado_f = "activa"
        elif n_new == 0 and n_exp == 0:
            estado_f = "desconocida"
        else:
            estado_f = "mixta"
        filas.append((feat["id"], estado_f, n_new, total))
    return {
        "bytes": len(blob),
        "sha256": hashlib.sha256(blob).hexdigest(),
        "features": filas,
    }


def descargar_imagen(destino, cfg=None, progreso=None, log=print):
    """Descarga la imagen oficial y verifica su SHA-256 contra features.json."""
    cfg = cfg or cargar_cfg()
    esperado = cfg["firmware"].get("official_sha256")
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(destino.suffix + ".parte")
    urls = imagen_urls()
    leido = 0
    errores = []
    for url in urls:
        log(f"Descargando: {url}")
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "cmf-watch3pro-tools"})
            with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
                total = int(r.headers.get("Content-Length") or 0)
                leido = 0
                while True:
                    trozo = r.read(64 * 1024)
                    if not trozo:
                        break
                    f.write(trozo)
                    leido += len(trozo)
                    if progreso:
                        progreso(leido, total)
        except Exception as exc:  # noqa: BLE001 - probar siguiente fuente
            errores.append(f"{url}: {exc}")
            log(f"fallo al descargar de {url}: {exc}")
            tmp.unlink(missing_ok=True)
            continue
        sha = hashlib.sha256()
        with open(tmp, "rb") as f:
            for bloque in iter(lambda: f.read(1024 * 1024), b""):
                sha.update(bloque)
        got = sha.hexdigest()
        if esperado and got != esperado:
            errores.append(f"{url}: SHA-256 no coincide ({got})")
            log(f"SHA-256 no coincide para {url}: {got} != {esperado}")
            tmp.unlink(missing_ok=True)
            continue
        tmp.replace(destino)
        break
    else:
        raise P.ParcheadorError("no se pudo descargar la imagen oficial:\n  - " + "\n  - ".join(errores))
    log(f"Descargada: {destino} ({leido:,} B), SHA-256 OK")
    return inspeccionar(destino, cfg, log=log)


# ----------------------------------------------------------------------------
# Traducciones
# ----------------------------------------------------------------------------
TEXTOS = {
    "es": {
        "title_window": "CMF Watch 3 Pro Tools",
        "sub": "Firmware oficial 1.0.1.77 · board jx402_08 · asistente: descargar, configurar, generar y flashear",
        "wizard": "Parcheador de firmware",
        "config": "Configurador del sistema",
        "step1": "1 · Imagen",
        "step2": "2 · Reloj",
        "step3": "3 · Funciones",
        "step4": "4 · Generar",
        "step5": "5 · Flashear",
        "next": "Siguiente →",
        "back": "← Atrás",
        "browse": "Examinar…",
        "s1": "Imagen oficial de entrada",
        "h1": "Descarga la imagen oficial de Nothing o elige una ya descargada",
        "dl": "Descargar imagen oficial (45 MB)",
        "dl_working": "Descargando imagen oficial…",
        "dl_done": "Imagen descargada y verificada.",
        "dl_src": "Fuente: CDN oficial de Nothing (enlace indexado por Nothing Archive), con respaldo en el mirror comunitario fmctools/cmf-watch-utils. Siempre se verifica el SHA-256; si falla, elige un archivo local o usa CMF_FIRMWARE_URL=...",
        "no_image": "Sin imagen seleccionada.",
        "s2": "Reloj a flashear",
        "h2": "Elige el dispositivo CMF por Bluetooth (solo necesario para flashear)",
        "scan": "Buscar relojes",
        "scanning": "Buscando relojes…",
        "no_devices": "No se han encontrado relojes CMF. Enciende la pantalla del reloj y que el móvil no esté conectado a él.",
        "device": "Reloj:",
        "no_device": "Ningún reloj seleccionado (puedes elegirlo más tarde).",
        "s3": "Funciones a quitar",
        "grp_apps": "Apps del menú (marca las que quieras ocultar)",
        "h3": "Marca lo que quieras desactivar del firmware",
        "mark_all": "Marcar todas",
        "unmark_all": "Quitar marcas",
        "preset_alerts": "Solo avisos",
        "preset_all": "Todo (silencioso)",
        "preset_none": "Nada",
        "n_sel": "{n} seleccionada{s}",
        "details": "Detalles",
        "hide": "Ocultar",
        "s4": "Generar imagen parcheada",
        "h4": "Elige dónde guardarla y compárala con la oficial",
        "out": "Guardar como:",
        "gen": "Generar imagen parcheada",
        "gen_working": "Generando imagen parcheada…",
        "verify": "Verificar una imagen…",
        "ver_working": "Verificando imagen…",
        "open_folder": "Abrir carpeta",
        "repeat_last": "Repetir última",
        "history_none": "Sin historial todavía.",
        "history_last": "Última: {ids} → {out}",
        "cmp_title": "Resultado:",
        "cmp_line": "· {fid}: {estado} ({n}/{total})",
        "cmp_size": "Tamaño: {a:,} B → {b:,} B · SHA-256 {sha}…",
        "s5": "Flashear el reloj",
        "h5": "Solo si la imagen generada es correcta. Flashear es irreversible si algo va mal.",
        "flash_warn": "⚠ Operación delicada: reloj en el cargador, cerca del PC, sin tocar y sin Bluetooth del móvil conectado. Asegúrate de tener la imagen oficial guardada para recuperarte.",
        "flash_btn": "Flashear imagen generada",
        "flash_working": "Flasheando el reloj… no toques nada",
        "flash_ok": "Flasheo terminado. El reloj se reinicia para verificar e instalar.",
        "flash_no_img": "Genera primero la imagen parcheada (paso 4).",
        "flash_no_dev": "Elige un reloj en el paso 2 (o pulsa Buscar relojes).",
        "flash_confirm": "¿Flashear el reloj ahora?\n\nReloj: {dev}\nImagen: {img}\n\nSi se corta a medias puede quedar inutilizable hasta reflashear la oficial.",
        "s6": "Configurador del reloj",
        "h6": "Ajustes en vivo por Bluetooth: activar/desactivar y programar",
        "cfg_addr": "Dirección BLE:",
        "cfg_setting": "Ajuste:",
        "cfg_value": "Valor:",
        "cfg_send": "Enviar",
        "cfg_on": "Encender (HH:MM):",
        "cfg_off": "Apagar (HH:MM):",
        "cfg_save": "Guardar y aplicar",
        "wi_empty": "Pulsa «Leer estado» para consultar el reloj.",
        "now": "ahora",
        "cfg_apply": "Aplicar según horario",
        "cfg_on_now": "Encender ahora",
        "cfg_off_now": "Apagar ahora",
        "cfg_saved": "Horario guardado.",
        "cfg_daemon": "Programación automática: ejecuta en el PC\n  python3 configurador/configurador.py daemon\n(o una unidad systemd; ver docs/programar-ajustes.md).",
        "prof_label": "Perfil:",
        "prof_apply": "Aplicar",
        "prof_save": "Guardar…",
        "prof_name": "Nombre del perfil:",
        "flash_official": "Flashear imagen OFICIAL",
        "flash_confirm_oficial": "¿Flashear la imagen OFICIAL ahora?\\n\\nReloj: {dev}\\nImagen: {img}\\n\\nÚsalo para recuperar el reloj si algo va mal.",
        "cfg_unit": "Generar unidad systemd",
        "cfg_unit_hint": "daemon automático en el PC",
        "cfg_unit_ok": "Unidad systemd escrita en {p}",
        "save_log": "Guardar mensajes",
        "log_saved": "Mensajes guardados en {p}",
        "check_upd": "¿Nueva versión?",
        "upd_ok": "Estás en la última versión ({v}).",
        "upd_new": "Hay versión nueva: {v} (tienes {actual}).",
        "cfg_cat_screen": "PANTALLA",
        "cfg_cat_health": "SALUD",
        "cfg_cat_notif": "NOTIFICACIONES",
        "cfg_cat_watch": "RELOJ",
        "cfg_cat_tools": "UTILIDADES",
        "cfg_name_raise_to_wake": "Levantar para encender",
        "cfg_name_hr_monitoring": "Pulso continuo",
        "cfg_name_spo2_monitoring": "Oxígeno en sangre (SpO2)",
        "cfg_name_stress_monitoring": "Estrés continuo",
        "cfg_name_dnd": "No molestar",
        "cfg_name_standing_reminder": "Recordatorio de movimiento",
        "cfg_name_hydration_reminder": "Recordatorio de agua",
        "cfg_name_time_format": "Formato de hora",
        "cfg_name_length_unit": "Unidades de distancia",
        "cfg_name_temp_unit": "Unidad de temperatura",
        "cfg_name_find_watch": "Encontrar reloj",
        "cfg_name_heart_alerts": "Avisos de pulso y SpO2",
        "cfg_sched_title": "Programación automática (daemon en el PC)",
        "cfg_id": "ajuste",
        "updating": "Actualizando…",
        "check_upd": "Actualizar",
        "upd_confirm": "Hay versión nueva: {v} (tienes {actual}).\\n¿Descargarla e instalarla ahora?",
        "upd_done": "Actualizado a {v} ({n} archivos); reiniciando…",
        "upd_done_restart": "Actualizado a {v}. La ventana se reiniciará ahora.",
        "wi_btn": "Leer estado",
        "wi_title": "Estado del reloj",
        "wi_ok": "conectado",
        "wi_hint": "El reloj no expone lectura BLE de todos los ajustes: se muestra la versión de firmware y los últimos valores aplicados desde este PC.",
        "wi_ok_log": "Estado leído: firmware {fw}",
        "notif_save_title": "Ajuste guardado",
        "notif_set_title": "Ajuste aplicado",
        "notif_sent": "Aviso enviado al reloj.",
        "sending": "Enviando…",
        "s7": "Mensajes",
        "ready": "Listo.",
        "night": "Modo nocturno / diurno",
        "repo": "Código en GitHub ↗",
        "browse_in": "Elige la imagen oficial del firmware",
        "browse_out": "Guardar imagen parcheada",
        "img_ok": "Imagen OK: firmware {v} · board {b} · {n:,} B · sha256 {s}…",
        "img_bad": "La imagen no es válida (ver mensajes).",
        "img_invalid": "Imagen no válida.",
        "error": "Error.",
        "working": "Trabajando…",
        "done": "Hecho: {n:,} B · sha256 {s}…",
        "ver_ok": "Verificación OK.",
        "ver_bad": "Verificación con errores (ver mensajes).",
        "w_choose_in": "Elige primero la imagen oficial de entrada.",
        "w_in_missing": "La imagen de entrada no existe.",
        "i_none_marked": "No hay ninguna función marcada para quitar.",
        "d_title": "Imagen parcheada generada:\n\n{out}\n\nSHA-256: {sha}",
        "d_err_title": "La imagen tiene errores; mira los mensajes.",
        "d_ok_title": "Verificación correcta.",
        "f_invalid": "Imagen de entrada no válida: ",
        "log_generating": "Generando imagen parcheada · quitar: ",
        "log_verifying": "Verificando imagen AOTA",
        "log_error": "ERROR: ",
        "log_cfg_ok": "Ajuste enviado: {ajuste} -> {valor}",
        "log_dl": "Descargando imagen oficial…",
        "log_flash": "Iniciando flasheo en {dev}…",
        "ble_unavailable": "BLE no disponible: instala bleak y pycryptodome (pip install bleak pycryptodome).",
        "cfg_missing_addr": "Falta la dirección BLE del reloj.",
    },
    "en": {
        "title_window": "CMF Watch 3 Pro Tools",
        "sub": "Official firmware 1.0.1.77 · board jx402_08 · wizard: download, configure, build and flash",
        "wizard": "Firmware patcher",
        "config": "System configurator",
        "step1": "1 · Image",
        "step2": "2 · Watch",
        "step3": "3 · Features",
        "step4": "4 · Build",
        "step5": "5 · Flash",
        "next": "Next →",
        "back": "← Back",
        "browse": "Browse…",
        "s1": "Official input image",
        "h1": "Download the official Nothing image or pick an existing one",
        "dl": "Download official image (45 MB)",
        "dl_working": "Downloading official image…",
        "dl_done": "Image downloaded and verified.",
        "dl_src": "Source: Nothing's official CDN (link indexed by Nothing Archive), with the fmctools/cmf-watch-utils community mirror as fallback. SHA-256 is always verified; if it fails, pick a local file or use CMF_FIRMWARE_URL=...",
        "no_image": "No image selected.",
        "s2": "Watch to flash",
        "h2": "Pick the CMF device over Bluetooth (only needed to flash)",
        "scan": "Scan for watches",
        "scanning": "Scanning for watches…",
        "no_devices": "No CMF watch found. Wake the watch screen and make sure the phone is not connected to it.",
        "device": "Watch:",
        "no_device": "No watch selected (you can pick it later).",
        "s3": "Features to remove",
        "grp_apps": "Menu apps (tick the ones to hide)",
        "h3": "Tick what you want disabled in the firmware",
        "mark_all": "Mark all",
        "unmark_all": "Clear all",
        "preset_alerts": "Alerts only",
        "preset_all": "All (silent)",
        "preset_none": "None",
        "n_sel": "{n} selected",
        "details": "Details",
        "hide": "Hide",
        "s4": "Build patched image",
        "h4": "Choose where to save it and compare with the official one",
        "out": "Save as:",
        "gen": "Build patched image",
        "gen_working": "Building patched image…",
        "verify": "Verify an image…",
        "ver_working": "Verifying image…",
        "open_folder": "Open folder",
        "repeat_last": "Repeat last",
        "history_none": "No history yet.",
        "history_last": "Last: {ids} → {out}",
        "cmp_title": "Result:",
        "cmp_line": "· {fid}: {estado} ({n}/{total})",
        "cmp_size": "Size: {a:,} B → {b:,} B · SHA-256 {sha}…",
        "s5": "Flash the watch",
        "h5": "Only if the generated image is right. Flashing is irreversible if something goes wrong.",
        "flash_warn": "⚠ Careful: watch on the charger, near the PC, hands off and phone Bluetooth disconnected. Keep the official image to recover.",
        "flash_btn": "Flash generated image",
        "flash_working": "Flashing the watch… do not touch it",
        "flash_ok": "Flashing done. The watch reboots to verify and install.",
        "flash_no_img": "Build the patched image first (step 4).",
        "flash_no_dev": "Pick a watch in step 2 (or press Scan for watches).",
        "flash_confirm": "Flash the watch now?\n\nWatch: {dev}\nImage: {img}\n\nIf interrupted it may become unusable until reflashed with the official image.",
        "s6": "Watch configurator",
        "h6": "Live Bluetooth settings: toggle and schedule",
        "cfg_addr": "BLE address:",
        "cfg_setting": "Setting:",
        "cfg_value": "Value:",
        "cfg_send": "Send",
        "cfg_on": "Turn on (HH:MM):",
        "cfg_off": "Turn off (HH:MM):",
        "cfg_save": "Save & apply",
        "wi_empty": "Press “Read state” to query the watch.",
        "now": "now",
        "cfg_apply": "Apply schedule now",
        "cfg_on_now": "Turn on now",
        "cfg_off_now": "Turn off now",
        "cfg_saved": "Schedule saved.",
        "cfg_daemon": "Automatic scheduling: run on the PC\n  python3 configurador/configurador.py daemon\n(or a systemd unit; see docs/configurador.md).",
        "prof_label": "Profile:",
        "prof_apply": "Apply",
        "prof_save": "Save…",
        "prof_name": "Profile name:",
        "flash_official": "Flash OFFICIAL image",
        "flash_confirm_oficial": "Flash the OFFICIAL image now?\\n\\nWatch: {dev}\\nImage: {img}\\n\\nUse it to recover the watch if something goes wrong.",
        "cfg_unit": "Generate systemd unit",
        "cfg_unit_hint": "automatic daemon on the PC",
        "cfg_unit_ok": "systemd unit written to {p}",
        "save_log": "Save messages",
        "log_saved": "Messages saved to {p}",
        "check_upd": "New version?",
        "upd_ok": "You are on the latest version ({v}).",
        "upd_new": "New version available: {v} (you have {actual}).",
        "cfg_cat_screen": "DISPLAY",
        "cfg_cat_health": "HEALTH",
        "cfg_cat_notif": "NOTIFICATIONS",
        "cfg_cat_watch": "WATCH",
        "cfg_cat_tools": "TOOLS",
        "cfg_name_raise_to_wake": "Lift to wake",
        "cfg_name_hr_monitoring": "Continuous heart rate",
        "cfg_name_spo2_monitoring": "Blood oxygen (SpO2)",
        "cfg_name_stress_monitoring": "Continuous stress",
        "cfg_name_dnd": "Do not disturb",
        "cfg_name_standing_reminder": "Move reminder",
        "cfg_name_hydration_reminder": "Drink water reminder",
        "cfg_name_time_format": "Time format",
        "cfg_name_length_unit": "Distance units",
        "cfg_name_temp_unit": "Temperature unit",
        "cfg_name_find_watch": "Find watch",
        "cfg_name_heart_alerts": "Heart rate & SpO2 alerts",
        "cfg_sched_title": "Automatic schedule (daemon on the PC)",
        "cfg_id": "setting",
        "updating": "Updating…",
        "check_upd": "Update",
        "upd_confirm": "New version available: {v} (you have {actual}).\\nDownload and install it now?",
        "upd_done": "Updated to {v} ({n} files); restarting…",
        "upd_done_restart": "Updated to {v}. The window will restart now.",
        "wi_btn": "Read state",
        "wi_title": "Watch state",
        "wi_ok": "connected",
        "wi_hint": "The watch does not expose BLE readback for every setting: firmware version and the last values applied from this PC are shown.",
        "wi_ok_log": "State read: firmware {fw}",
        "notif_save_title": "Settings saved",
        "notif_set_title": "Setting applied",
        "notif_sent": "Notification sent to the watch.",
        "sending": "Sending…",
        "s7": "Messages",
        "ready": "Ready.",
        "night": "Night / day mode",
        "repo": "Source code on GitHub ↗",
        "browse_in": "Choose the official firmware image",
        "browse_out": "Save patched image",
        "img_ok": "Image OK: firmware {v} · board {b} · {n:,} B · sha256 {s}…",
        "img_bad": "The image is not valid (see messages).",
        "img_invalid": "Invalid image.",
        "error": "Error.",
        "working": "Working…",
        "done": "Done: {n:,} B · sha256 {s}…",
        "ver_ok": "Verification OK.",
        "ver_bad": "Verification failed (see messages).",
        "w_choose_in": "Choose the official input image first.",
        "w_in_missing": "The input image does not exist.",
        "i_none_marked": "No feature is marked to be removed.",
        "d_title": "Patched image generated:\n\n{out}\n\nSHA-256: {sha}",
        "d_err_title": "The image has errors; check the messages.",
        "d_ok_title": "Verification passed.",
        "f_invalid": "Invalid input image: ",
        "log_generating": "Building patched image · remove: ",
        "log_verifying": "Verifying AOTA image",
        "log_error": "ERROR: ",
        "log_cfg_ok": "Setting sent: {ajuste} -> {valor}",
        "log_dl": "Downloading official image…",
        "log_flash": "Starting flash on {dev}…",
        "ble_unavailable": "BLE unavailable: install bleak and pycryptodome (pip install bleak pycryptodome).",
        "cfg_missing_addr": "Missing watch BLE address.",
    },
    "feat": {
        "es": {
            "mygoals": "Aviso «My Goals» (meta diaria)",
            "sedentary_reminder": "Recordatorio de sedentarismo",
            "drink_reminder": "Recordatorio de beber agua",
            "hr_warning": "Avisos de frecuencia cardiaca",
            "spo2_warning": "Avisos de SpO₂ baja",
            "stress_warning": "Avisos de estrés alto",
            "sport_detection": "Detección automática de deporte",
            "sin_ai_apps": "Apps de IA del menú (voz, noticias, transcripción)",
            "grp_apps": "Apps del menú (marca las que quieras ocultar)",
            "sin_metas_actividad": "Metas en las pantallas de Actividad",
        },
        "en": {
            "mygoals": "“My Goals” popup (daily goal)",
            "sedentary_reminder": "Sedentary reminder",
            "drink_reminder": "Drink water reminder",
            "hr_warning": "Heart-rate warnings",
            "spo2_warning": "Low SpO₂ warnings",
            "stress_warning": "High stress warnings",
            "sport_detection": "Automatic sport detection",
            "sin_ai_apps": "AI apps in the menu (voice, news, transcription)",
            "grp_apps": "Menu apps (tick the ones to hide)",
            "app_running_coach": "Running coach (personalised) — menu app",
            "app_workout_records": "Workout records — menu app",
            "app_active_score": "Active score — menu app",
            "app_news": "Essential News — menu app",
            "app_recording": "Recording transcription — menu app",
            "app_world_clock": "World clock — menu app",
            "app_reminders": "Reminders — menu app",
            "app_music": "Music — menu app",
            "app_camera": "Camera control — menu app",
            "app_weather": "Weather — menu app",
            "app_breathing": "Breathing — menu app",
            "app_voice": "Voice assistant — menu app",
            "app_stopwatch": "Stopwatch — menu app",
            "app_timers": "Timers — menu app",
            "app_alarms": "Alarms — menu app",
            "app_calculator": "Calculator — menu app",
            "app_calendar": "Calendar — menu app",
            "app_flashlight": "Flashlight — menu app",            "app_sport": "Sport (workouts) — menu app",
            "app_heart_rate": "Measure heart rate — menu app",
            "app_blood_oxygen": "Blood oxygen (SpO2) — menu app",
            "app_activity": "Activity — menu app",
            "app_sleep": "Sleep — menu app",
            "app_stress_app": "Stress — menu app",
            "app_chatgpt": "ChatGPT — menu app",
            "app_call_tag": "Tag calls — menu app",
            "app_find_phone": "Find phone — menu app",
            "app_settings": "Settings — menu app",
            "app_user_guide": "User guide — menu app",
            "standing-reminder": "Sedentary reminder (fixed 60 min)",
            "hydration-reminder": "Drink water reminder (fixed 60 min)",

            "sin_metas_actividad": "Goals on Activity screens",
        },
    },
}

CFG_DESC_EN = {
    "raise-to-wake": "Light the screen when you raise your wrist (WAKE_ON_WRIST_RAISE).",
    "hr-monitoring": "Continuous heart-rate monitoring (type 1).",
    "spo2-monitoring": "Continuous blood oxygen (SpO2) monitoring (type 2).",
    "stress-monitoring": "Continuous stress monitoring (type 4).",
    "dnd": "Do not disturb mode (DO_NOT_DISTURB).",
    "standing-reminder": "Sedentary reminder (\u00abmove\u00bb); fixed 60 min threshold.",
    "hydration-reminder": "Drink water reminder; fixed 60 min period.",
    "time-format": "Clock format (24h or 12h).",
    "length-unit": "Distance units (metric or imperial).",
    "temp-unit": "Temperature unit (\u00b0C or \u00b0F).",
    "find-watch": "Make the watch vibrate so you can find it.",
    "heart-alerts": "High/low heart-rate and low SpO2 alerts; thresholds low, high, active_high, spo2.",
}


FEAT_DESC_EN = {
    "mygoals": "Neutralises the 5 sends of the goal-achieved event (steps, distance, calories) with nop;nop.",
    "sedentary_reminder": "Neutralises the two msgbox presentation calls (SEDENTARY_MSGBOX_ID 0x125) with nop;nop.",
    "drink_reminder": "Neutralises the msgbox presentation call (DRINK_MSGBOX_ID 0x124) in the periodic _drinkTask_process task.",
    "hr_warning": "Neutralises the high/low heart-rate warning msgbox (HR_WARNING_MSGBOX_ID 0x123).",
    "spo2_warning": "Neutralises the low SpO2 warning msgbox (SPO2_WARNING_MSGBOX_ID 0x122).",
    "stress_warning": "Neutralises the high stress warning msgbox (STRESS_WARNING_MSGBOX_ID 0x144).",
    "sport_detection": "Neutralises the automatic sport detection msgbox (SPORT_DETECTION_MSGBOX_ID 0x13b).",
    "sin_ai_apps": "Reorders the 30-app table so Voice Assistant, Essential News and recording transcription are hidden at the end.",
    "app_running_coach": "Hides row 1 of the app table (ai_coach_guide_view) from the apps menu.",
    "app_workout_records": "Hides row 2 of the app table (sport_record_view) from the apps menu.",
    "app_active_score": "Hides row 5 of the app table (vitality_view) from the apps menu.",
    "app_news": "Hides row 10 of the app table (ai_news_main_view) from the apps menu.",
    "app_recording": "Hides row 12 of the app table (ai_recording) from the apps menu.",
    "app_world_clock": "Hides row 13 of the app table (world clock) from the apps menu.",
    "app_reminders": "Hides row 14 of the app table (todo_list_view) from the apps menu.",
    "app_music": "Hides row 16 of the app table (music_main_view) from the apps menu.",
    "app_camera": "Hides row 17 of the app table (photograph_view) from the apps menu.",
    "app_weather": "Hides row 18 of the app table (weather_main_view) from the apps menu.",
    "app_breathing": "Hides row 19 of the app table (breath_view) from the apps menu.",
    "app_voice": "Hides row 20 of the app table (voice_assistant_view) from the apps menu.",
    "app_stopwatch": "Hides row 21 of the app table (stopwatch_view) from the apps menu.",
    "app_timers": "Hides row 22 of the app table (timer_home_view) from the apps menu.",
    "app_alarms": "Hides row 23 of the app table (alarm_clock_view) from the apps menu.",
    "app_calculator": "Hides row 24 of the app table (calc_view) from the apps menu.",
    "app_calendar": "Hides row 25 of the app table (calendar_view) from the apps menu.",
    "app_flashlight": "Hides row 26 of the app table (flash_light_view) from the apps menu.",
    "app_sport": "Hides row 0 of the app table (sportlist_view).",
    "app_heart_rate": "Hides row 3 of the app table (heart_measure_view).",
    "app_blood_oxygen": "Hides row 4 of the app table (bloodoxygen_main_view).",
    "app_activity": "Hides row 6 of the app table (appactivity_record_view).",
    "app_sleep": "Hides row 7 of the app table (sleep_data_view).",
    "app_stress_app": "Hides row 8 of the app table (pressure_detecting_view).",
    "app_chatgpt": "Hides row 11 of the app table (chatgpt_deal_view).",
    "app_call_tag": "Hides row 15 of the app table (call_tag_view).",
    "app_find_phone": "Hides row 27 of the app table (findphone_view).",
    "app_settings": "Hides row 28 of the app table (setlist_view).",
    "app_user_guide": "Hides row 29 of the app table (userguid_view).",

    "sin_metas_actividad": "Activity screens stop showing goals: the goal getter returns 0 (no /5000, /16, /90).",
}


# ----------------------------------------------------------------------------
# Interfaz Tk
# ----------------------------------------------------------------------------
def lanzar_gui():
    import tkinter as tk
    from tkinter import filedialog, messagebox, simpledialog, ttk

    cfg = cargar_cfg()
    # sin_ai_apps queda solo para CLI/compatibilidad: en la GUI sus 3 apps son
    # casillas individuales dentro de «Apps del menú» (no se puede combinar con ellas)
    feats = [f for f in cfg["features"] if f["id"] != "sin_ai_apps"]

    def normalizar_sel(ids):
        ids = set(ids)
        if "sin_ai_apps" in ids:
            ids.discard("sin_ai_apps")
            ids.update({"app_news", "app_voice", "app_recording"})
        return ids

    try:
        sys.path.insert(0, str(HERE.parent / "configurador"))
        import configurador as CFG  # noqa: E402
    except Exception:  # pragma: no cover
        CFG = None

    TEMAS = {
        "claro": {
            "BG": "#f2f3f5", "CARD": "#ffffff", "INK": "#14161a", "MUTED": "#4b5563",
            "BORDER": "#e3e5e9", "ACCENT": "#e0002a", "ACCENT_DARK": "#b00122",
            "OK": "#0f9d58", "WARN": "#b45309",
            "HEADER": "#101216", "HEADER_FG": "#ffffff", "HEADER_MUTED": "#9aa1ad",
            "CONSOLE_BG": "#14161a", "CONSOLE_FG": "#d7dae0",
            "ENTRY_BG": "#ffffff", "BTN_BG": "#ffffff", "BTN_ACTIVE": "#e9eaec",
            "CHIP_BG": "#eef0f3", "CHIP_FG": "#4b5563", "STEP_OFF": "#334155",
        },
        "oscuro": {
            "BG": "#15171c", "CARD": "#1e2128", "INK": "#eef0f4", "MUTED": "#9aa1ad",
            "BORDER": "#2c3039", "ACCENT": "#ff3350", "ACCENT_DARK": "#d91c3b",
            "OK": "#35c98a", "WARN": "#f0b429",
            "HEADER": "#0c0d10", "HEADER_FG": "#ffffff", "HEADER_MUTED": "#8b919c",
            "CONSOLE_BG": "#0e1014", "CONSOLE_FG": "#d7dae0",
            "ENTRY_BG": "#14161b", "BTN_BG": "#272b33", "BTN_ACTIVE": "#333843",
            "CHIP_BG": "#272b33", "CHIP_FG": "#b3bac5", "STEP_OFF": "#2a303c",
        },
    }

    def _prefs_path(nombre):
        if CFG is not None and hasattr(CFG, "dir_config"):
            return CFG.dir_config() / nombre
        if os.name == "nt":
            base = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
            return base / "cmf-watch" / nombre
        if sys.platform == "darwin":
            return Path.home() / "Library" / "Application Support" / "cmf-watch" / nombre
        return Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / "cmf-watch" / nombre

    PREFS = _prefs_path("parcheador-ui.json")
    HIST = _prefs_path("history.json")
    PROF = _prefs_path("profiles.json")

    estado = {
        "lang": "es", "tema": "claro", "vista": "wizard", "paso": 1,
        "in": str(IMAGEN_OFICIAL) if IMAGEN_OFICIAL.is_file() else "",
        "out": str(IMAGEN_OFICIAL.with_name(IMAGEN_OFICIAL.stem + "_parcheada.bin")) if IMAGEN_OFICIAL.is_file() else "",
        "out_auto": True, "sel": {"mygoals"}, "exp": set(),
        "log": [], "status": None, "busy": False,
        "device": "", "devices": [],
        "cmp": None, "historial": [],
        "prog": {"mode": "none", "val": 0, "text": ""},
        "cfg_sel": "raise-to-wake", "cfg_addr_val": "",
        "profiles": {}, "log_saved": False, "cfg_open": set(), "watch_info": None,
    }
    datos = {"cfg": cfg, "blob_info": None}
    widgets = {"canvas": None, "txt": None, "estado": None, "dot": None, "dot_id": None,
               "count": None, "info": None, "b_gen": None, "b_ver": None,
               "v_in": None, "v_out": None, "v_dev": None, "vars_feat": {}, "root": None,
               "pbar": None, "pvar": None, "prog_lbl": None,
               "cfg_addr": None, "cfg_on": None, "cfg_off": None}

    def cargar_prefs():
        try:
            d = json.loads(PREFS.read_text(encoding="utf-8"))
            if d.get("lang") in ("es", "en"):
                estado["lang"] = d["lang"]
            if d.get("tema") in TEMAS:
                estado["tema"] = d["tema"]
        except Exception:
            pass
        try:
            h = json.loads(HIST.read_text(encoding="utf-8"))
            if isinstance(h, list):
                estado["historial"] = h[-5:]
        except Exception:
            pass
        try:
            pr = json.loads(PROF.read_text(encoding="utf-8"))
            if isinstance(pr, dict):
                estado["profiles"] = pr
        except Exception:
            pass

    def guardar_prefs():
        try:
            PREFS.parent.mkdir(parents=True, exist_ok=True)
            PREFS.write_text(json.dumps({"lang": estado["lang"], "tema": estado["tema"]}) + "\n",
                             encoding="utf-8")
        except Exception:
            pass

    def guardar_perfiles():
        try:
            PROF.parent.mkdir(parents=True, exist_ok=True)
            PROF.write_text(json.dumps(estado["profiles"], ensure_ascii=False, indent=1) + "\n",
                            encoding="utf-8")
        except Exception:
            pass

    def guardar_perfil():
        nombre = simpledialog.askstring(t("title_window"), t("prof_name"), parent=root)
        if not nombre:
            return
        estado["profiles"][nombre.strip()] = {
            "sel": sorted(estado["sel"]),
            "ps": {k: v.get() for k, v in widgets.get("vars_feat", {}).items()},
        }
        guardar_perfiles()
        log(f"perfil guardado: {nombre}")
        construir()

    def aplicar_perfil(nombre):
        pr = estado["profiles"].get(nombre)
        if not pr:
            return
        estado["sel"] = set(pr.get("sel") or [k for k, v in (pr.get("ps") or {}).items() if v and k in {f["id"] for f in feats}])
        construir()

    def guardar_log():
        ruta = filedialog.asksaveasfilename(title=t("save_log"), defaultextension=".txt",
                                            initialfile="cmf-watch3pro-log.txt",
                                            filetypes=[("Texto", "*.txt"), ("Todos", "*")])
        if not ruta:
            return
        try:
            Path(ruta).write_text("\n".join(estado["log"]) + "\n", encoding="utf-8")
            set_estado(t("log_saved", p=ruta), "OK")
        except Exception as exc:  # noqa: BLE001
            set_estado(t("error"), "ACCENT")
            log(t("log_error") + str(exc))

    def aplicar_actualizacion(version):
        """Descarga main del repo, copia los archivos (sin .git, authkey, *.bin) y se reinicia."""
        def work():
            import urllib.request
            url = "https://codeload.github.com/aguswals-sudo/cmf-watch3pro-tools/tar.gz/refs/heads/main"
            with tempfile.TemporaryDirectory() as td:
                tgz = Path(td) / "repo.tar.gz"
                req = urllib.request.Request(url, headers={"User-Agent": "cmf-watch3pro-tools"})
                with urllib.request.urlopen(req, timeout=90) as r, open(tgz, "wb") as f:
                    shutil.copyfileobj(r, f)
                with tarfile.open(tgz, "r:gz") as tf:
                    try:
                        tf.extractall(td, filter="data")
                    except TypeError:
                        tf.extractall(td)
                roots = [q for q in Path(td).iterdir()
                         if q.is_dir() and q.name.startswith("cmf-watch3pro-tools-")]
                if not roots:
                    raise RuntimeError("archivo de actualización inesperado")
                src, dest_root = roots[0], HERE.parent
                copiados = 0
                for item in src.rglob("*"):
                    rel = item.relative_to(src)
                    if ".git" in rel.parts or "__pycache__" in rel.parts:
                        continue
                    if "authkey" in item.name.lower() or item.suffix == ".bin":
                        continue
                    dest = dest_root / rel
                    if item.is_dir():
                        dest.mkdir(parents=True, exist_ok=True)
                    else:
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(item, dest)
                        copiados += 1
                return copiados

        def done(n):
            msg = t("upd_done", v=version, n=n)
            log(msg)
            set_estado(msg, "OK")
            messagebox.showinfo(t("title_window"), t("upd_done_restart", v=version))
            try:
                os.execv(sys.executable, [sys.executable] + sys.argv)
            except Exception as exc:  # noqa: BLE001
                log(t("log_error") + str(exc))

        run_bg(work, done, "updating")

    def comprobar_version():
        def work():
            import urllib.request
            url = "https://raw.githubusercontent.com/aguswals-sudo/cmf-watch3pro-tools/main/VERSION"
            with urllib.request.urlopen(url, timeout=10) as r:
                return r.read().decode("utf-8").strip()

        def done(remota):
            if remota == APP_VERSION:
                msg = t("upd_ok", v=remota)
                set_estado(msg, "OK")
                log(msg)
                return
            if messagebox.askyesno(t("title_window"),
                                   t("upd_confirm", v=remota, actual=APP_VERSION)):
                aplicar_actualizacion(remota)

        run_bg(work, done)

    def guardar_historial():
        try:
            HIST.parent.mkdir(parents=True, exist_ok=True)
            HIST.write_text(json.dumps(estado["historial"], ensure_ascii=False, indent=1) + "\n",
                            encoding="utf-8")
        except Exception:
            pass

    cargar_prefs()
    if os.environ.get("CMF_TOOLS_STEP"):
        try:
            estado["paso"] = max(1, min(5, int(os.environ["CMF_TOOLS_STEP"])))
        except ValueError:
            pass
    if os.environ.get("CMF_TOOLS_VIEW") in ("wizard", "config"):
        estado["vista"] = os.environ["CMF_TOOLS_VIEW"]
    root = tk.Tk()
    root.geometry("1000x900")
    root.minsize(900, 780)
    widgets["root"] = root

    def t(clave, **kw):
        s = TEXTOS[estado["lang"]].get(clave, clave)
        return s.format(**kw) if kw else s

    def pal(clave):
        return TEMAS[estado["tema"]][clave]

    # ---------------- rueda del ratón (sobre cualquier hijo del listado) ----
    def _rueda(event):
        px, py = root.winfo_pointerxy()
        num = getattr(event, "num", None)
        if num == 4:
            d = -1
        elif num == 5:
            d = 1
        else:
            d = -1 if getattr(event, "delta", 0) > 0 else 1
        for clave in ("canvas", "side_canvas"):
            canvas = widgets.get(clave)
            if canvas is None or not canvas.winfo_exists():
                continue
            cx, cy = canvas.winfo_rootx(), canvas.winfo_rooty()
            if cx <= px < cx + canvas.winfo_width() and cy <= py < cy + canvas.winfo_height():
                canvas.yview_scroll(d * 2, "units")
                return

    root.bind_all("<Button-4>", _rueda)
    root.bind_all("<Button-5>", _rueda)
    root.bind_all("<MouseWheel>", _rueda)

    def _liberar_ble(addr=None):
        """Desconecta conexiones BLE ociosas del PC (BlueZ autoreconecta al reloj
        emparejado y entonces deja de anunciarse y el escaneo no lo encuentra)."""
        try:
            import subprocess
            if addr:
                out = subprocess.run(["bluetoothctl", "info", addr], capture_output=True, text=True, timeout=5).stdout
                if "Connected: yes" in out:
                    subprocess.run(["bluetoothctl", "disconnect", addr], capture_output=True, timeout=5)
                return
            out = subprocess.run(["bluetoothctl", "devices", "Paired"], capture_output=True, text=True, timeout=5).stdout
            for line in out.splitlines():
                parts = line.split()
                if len(parts) >= 2 and ("CMF" in line or "Watch" in line):
                    subprocess.run(["bluetoothctl", "disconnect", parts[1]], capture_output=True, timeout=5)
        except Exception:
            pass

    # ---------------- estado ---------------------------------------------------
    log_pend = []

    def log(msg):
        texto = str(msg)
        estado["log"].append(texto)
        if threading.current_thread() is not threading.main_thread():
            log_pend.append(texto)
            return
        txt = widgets.get("txt")
        if txt is not None and txt.winfo_exists():
            txt.configure(state="normal")
            txt.insert("end", texto + "\n")
            txt.see("end")
            txt.configure(state="disabled")

    def set_estado(texto, color_clave=None):
        estado["status"] = (texto, color_clave)
        if widgets.get("estado") is not None and widgets["estado"].winfo_exists():
            widgets["estado"].configure(text=texto)
            fill = pal(color_clave) if color_clave else pal("MUTED")
            widgets["dot"].itemconfigure(widgets["dot_id"], fill=fill)

    def set_prog(mode="none", val=0, text=""):
        estado["prog"] = {"mode": mode, "val": val, "text": text}
        _aplicar_prog()

    def _aplicar_prog():
        pbar, pvar, lbl = widgets.get("pbar"), widgets.get("pvar"), widgets.get("prog_lbl")
        if pbar is None or not pbar.winfo_exists():
            return
        p = estado["prog"]
        if p["mode"] == "none":
            if str(pbar.cget("mode")) == "indeterminate":
                pbar.stop()
                pbar.configure(mode="determinate")
            if pvar is not None:
                pvar.set(0)
            if lbl:
                lbl.configure(text="")
        elif p["mode"] == "det":
            if str(pbar.cget("mode")) == "indeterminate":
                pbar.stop()
                pbar.configure(mode="determinate")
            if pvar is not None:
                pvar.set(p["val"])
            if lbl:
                lbl.configure(text=p.get("text") or "")
        else:
            if str(pbar.cget("mode")) != "indeterminate":
                pbar.configure(mode="indeterminate")
                pbar.start(12)
            if lbl:
                lbl.configure(text=p.get("text") or "")

    def _tick_prog():
        _aplicar_prog()
        if log_pend:
            txt = widgets.get("txt")
            if txt is not None and txt.winfo_exists():
                txt.configure(state="normal")
                for linea in log_pend:
                    txt.insert("end", linea + "\n")
                log_pend.clear()
                txt.see("end")
                txt.configure(state="disabled")
        root.after(200, _tick_prog)

    def guardar_campos():
        for clave in ("v_in", "v_out", "v_dev"):
            var = widgets.get(clave)
            if var is not None:
                estado[clave[2:]] = var.get() if clave != "v_dev" else var.get()
        if widgets.get("v_in") is not None:
            estado["in"] = widgets["v_in"].get()
        if widgets.get("v_out") is not None:
            estado["out"] = widgets["v_out"].get()
        if widgets.get("v_dev") is not None:
            estado["device"] = widgets["v_dev"].get()

    def hacer_pbar(parent, pady=(8, 0)):
        px = tk.Frame(parent, bg=pal("CARD"))
        px.pack(fill="x", pady=pady)
        pbar = ttk.Progressbar(px, orient="horizontal", length=400, maximum=100,
                               style="Accent.Horizontal.TProgressbar")
        pbar.pack(side="left", fill="x", expand=True)
        widgets["pbar"] = pbar
        widgets["pvar"] = tk.DoubleVar(value=0)
        pbar.configure(variable=widgets["pvar"])
        widgets["prog_lbl"] = tk.Label(px, text="", bg=pal("CARD"), fg=pal("MUTED"), font=("Cantarell", 9))
        widgets["prog_lbl"].pack(side="left", padx=(8, 0))

    # ---------------- acciones -------------------------------------------------
    def revisar_entrada():
        ruta = estado["in"].strip()
        if not ruta:
            if widgets.get("info") is not None and widgets["info"].winfo_exists():
                widgets["info"].configure(text=t("no_image"))
            return
        if datos["blob_info"] and datos["blob_info"].get("path") == ruta:
            info = datos["blob_info"]
        else:
            try:
                info = inspeccionar(ruta, datos["cfg"])
                info["path"] = ruta
                datos["blob_info"] = info
            except Exception as exc:  # noqa: BLE001
                datos["blob_info"] = None
                set_estado(t("img_bad"), "ACCENT")
                if widgets.get("info") is not None and widgets["info"].winfo_exists():
                    widgets["info"].configure(text=t("img_invalid"))
                log(t("f_invalid") + str(exc))
                return
        set_estado(t("img_ok", v=info["version"], b=info["board"], n=info["bytes"],
                     s=info["sha256"][:16]), "OK")
        if widgets.get("info") is not None and widgets["info"].winfo_exists():
            widgets["info"].configure(
                text=f"{info['version']} · build {info['build']} · {info['board']} · "
                     f"{info['bytes']:,} B · sha256 {info['sha256'][:16]}…")

    def elegir_entrada():
        p = filedialog.askopenfilename(
            title=t("browse_in"),
            filetypes=[("AOTA image", "*.bin"), ("All", "*")],
            initialdir=str(Path(estado["in"]).parent if estado["in"] else Path.home()),
        )
        if p:
            estado["in"] = p
            if widgets.get("v_in") is not None:
                widgets["v_in"].set(p)
            if estado["out_auto"] or not estado["out"]:
                estado["out"] = str(Path(p).with_name(Path(p).stem + "_parcheada.bin"))
                if widgets.get("v_out") is not None:
                    widgets["v_out"].set(estado["out"])
            revisar_entrada()

    def elegir_salida():
        p = filedialog.asksaveasfilename(title=t("browse_out"), defaultextension=".bin",
                                         filetypes=[("AOTA image", "*.bin")])
        if p:
            estado["out"] = p
            estado["out_auto"] = False
            if widgets.get("v_out") is not None:
                widgets["v_out"].set(p)

    def actualizar_contador():
        n = len(estado["sel"])
        if widgets.get("count") is not None and widgets["count"].winfo_exists():
            widgets["count"].configure(text=t("n_sel", n=n, s="" if estado["lang"] == "en" or n == 1 else "s"))

    def alternar_var(var, fid):
        def cb():
            if var.get():
                estado["sel"].add(fid)
            else:
                estado["sel"].discard(fid)
            actualizar_contador()
        return cb

    def marcar(ids):
        estado["sel"] = set(ids)
        for fid, var in widgets.get("vars_feat", {}).items():
            var.set(fid in estado["sel"])
        actualizar_contador()

    def ir_paso(paso):
        guardar_campos()
        estado["paso"] = max(1, min(5, paso))
        construir()

    def ir_vista(vista):
        guardar_campos()
        estado["vista"] = vista
        construir()

    def run_bg(work, done, busy_key="working", indet=True):
        if estado["busy"]:
            return
        estado["busy"] = True
        for clave in ("b_gen", "b_ver"):
            w = widgets.get(clave)
            if w is not None and w.winfo_exists():
                w.configure(state="disabled")
        set_estado(t(busy_key), "ACCENT")
        if indet:
            set_prog("indet", 0, t(busy_key))
        res = {}

        def worker():
            try:
                res["ok"] = work()
            except Exception as exc:  # noqa: BLE001
                res["err"] = exc

        th = threading.Thread(target=worker, daemon=True)
        th.start()

        def poll():
            if th.is_alive():
                root.after(120, poll)
                return
            estado["busy"] = False
            set_prog("none")
            for clave in ("b_gen", "b_ver"):
                w = widgets.get(clave)
                if w is not None and w.winfo_exists():
                    w.configure(state="normal")
            if "err" in res:
                set_estado(t("error"), "ACCENT")
                log(t("log_error") + str(res["err"]))
                messagebox.showerror(t("title_window"), str(res["err"]))
            else:
                done(res.get("ok"))

        root.after(120, poll)

    def descargar_click():
        guardar_campos()
        destino = estado["in"].strip() or str(Path.home() / "Descargas" / _NOMBRES_IMAGEN[0])
        set_estado(t("dl_working"), "ACCENT")
        log(t("log_dl"))

        def progreso(leido, total):
            pct = int(leido * 100 / total) if total else 0
            estado["prog"] = {"mode": "det", "val": pct,
                              "text": (f"{leido/1e6:.1f} / {total/1e6:.1f} MB" if total
                                       else f"{leido/1e6:.1f} MB")}

        def work():
            info = descargar_imagen(destino, datos["cfg"], progreso=progreso, log=log)
            info["path"] = destino
            return info

        def done(info):
            estado["in"] = destino
            datos["blob_info"] = info
            if estado["out_auto"] or not estado["out"]:
                estado["out"] = str(Path(destino).with_name(Path(destino).stem + "_parcheada.bin"))
            log(t("dl_done"))
            construir()
            set_estado(t("dl_done"), "OK")

        run_bg(work, done, "dl_working", indet=False)

    def escanear_click():
        set_estado(t("scanning"), "ACCENT")
        guardar_campos()

        def work():
            _liberar_ble()
            try:
                import asyncio as _aio
                from bleak import BleakScanner
            except Exception as exc:  # noqa: BLE001
                raise RuntimeError(t("ble_unavailable")) from exc

            async def scan():
                found = {}

                def cb(d, a):
                    n = a.local_name or d.name or ""
                    if "CMF" in n.upper() or "WATCH" in n.upper():
                        found[f"{n} ({d.address})"] = d.address

                s = BleakScanner(detection_callback=cb)
                await s.start()
                await _aio.sleep(10)
                await s.stop()
                return list(found.items())

            return _aio.run(scan())

        def done(rows):
            estado["devices"] = rows
            if rows:
                estado["device"] = rows[0][0]
            log(f"Dispositivos: {rows}" if rows else t("no_devices"))
            construir()
            set_estado(t("scanning") if rows else t("no_devices"), "OK" if rows else "WARN")

        run_bg(work, done, "scanning")

    def generar_click():
        guardar_campos()
        ruta_in = estado["in"].strip()
        ruta_out = estado["out"].strip()
        if not ruta_in:
            messagebox.showwarning(t("title_window"), t("w_choose_in"))
            return
        if not Path(ruta_in).is_file():
            messagebox.showwarning(t("title_window"), t("w_in_missing"))
            return
        if not ruta_out:
            ruta_out = str(Path(ruta_in).with_name(Path(ruta_in).stem + "_parcheada.bin"))
            estado["out"] = ruta_out
        ids = [f["id"] for f in feats if f["id"] in estado["sel"]]
        if not ids:
            messagebox.showinfo(t("title_window"), t("i_none_marked"))
            return
        log("—" * 60)
        log(t("log_generating") + ", ".join(ids))

        def work():
            res = generar(ruta_in, ruta_out, ids, log=log)
            res["cmp"] = resumen_imagen(ruta_out, datos["cfg"])
            res["in_bytes"] = Path(ruta_in).stat().st_size
            return res

        def done(res):
            datos["blob_info"] = None
            estado["cmp"] = res
            estado["historial"].append({
                "ts": datetime.now().isoformat(timespec="seconds"),
                "in": ruta_in, "out": ruta_out, "sel": ids,
            })
            estado["historial"] = estado["historial"][-5:]
            guardar_historial()
            set_estado(t("done", n=res["bytes"], s=res["sha256"][:16]), "OK")
            construir()
            messagebox.showinfo(t("title_window"), t("d_title", out=res["out"], sha=res["sha256"]))

        run_bg(work, done, "gen_working")

    def verificar_click():
        p = filedialog.askopenfilename(title=t("log_verifying"),
                                       filetypes=[("AOTA image", "*.bin"), ("All", "*")])
        if not p:
            return
        log("—" * 60)

        def work():
            return verificar(p, log=log)

        def done(chk):
            if chk["errors"]:
                set_estado(t("ver_bad"), "ACCENT")
                messagebox.showwarning(t("title_window"), t("d_err_title"))
            else:
                set_estado(t("ver_ok"), "OK")
                messagebox.showinfo(t("title_window"), t("d_ok_title"))

        run_bg(work, done, "ver_working")

    def flashear_click(img=None, oficial=False):
        guardar_campos()
        img = (img if img is not None else estado["out"]).strip()
        if not img or not Path(img).is_file():
            messagebox.showwarning(t("title_window"), t("flash_no_img"))
            return
        dev_sel = estado["device"]
        if not dev_sel:
            messagebox.showwarning(t("title_window"), t("flash_no_dev"))
            return
        address = dev_sel
        if "(" in dev_sel and dev_sel.endswith(")"):
            address = dev_sel[dev_sel.rfind("(") + 1:-1]
        clave = "flash_confirm_oficial" if oficial else "flash_confirm"
        if not messagebox.askyesno(t("title_window"), t(clave, dev=dev_sel, img=img)):
            return
        log(t("log_flash", dev=dev_sel))

        def work():
            _liberar_ble(address)
            try:
                import asyncio as _aio
                sys.path.insert(0, str(HERE.parent / "tools"))
                import cmf_client
            except Exception as exc:  # noqa: BLE001
                raise RuntimeError(t("ble_unavailable")) from exc

            cmf_client.log = lambda m: log("[BLE] " + str(m))

            def progress(pct):
                estado["prog"] = {"mode": "det", "val": int(pct),
                                  "text": f"{int(pct)}% — {t('flash_working')}"}

            async def go():
                c = cmf_client.CmfClient(address)
                await c.connect()
                try:
                    await c.authenticate()
                    ver = None
                    try:
                        actual = await c.get_firmware_version()
                        log(f"[BLE] firmware actual: {actual}")
                        v = tuple(int(x) for x in actual.split("."))
                        # en modo actualización/QR el reloj reporta 0.x.y.z
                        ver = v if v[0] != 0 else (1,) + v[1:]
                    except Exception as exc:  # noqa: BLE001
                        log(f"[BLE] no se pudo leer versión actual: {exc}")
                    await c.flash_firmware(img, progress_cb=progress, version=ver or (1, 0, 1, 77))
                finally:
                    await c.disconnect()

            _aio.run(go())

        def done(_):
            set_estado(t("flash_ok"), "OK")
            log(t("flash_ok"))

        run_bg(work, done, "flash_working")

    def cambiar_idioma(valor):
        guardar_campos()
        estado["lang"] = "en" if valor.startswith("English") else "es"
        guardar_prefs()
        construir()

    def cambiar_tema():
        guardar_campos()
        estado["tema"] = "oscuro" if estado["tema"] == "claro" else "claro"
        guardar_prefs()
        construir()

    def abrir_carpeta():
        ruta = Path(estado["out"]).parent if estado["out"] else Path.home()
        try:
            webbrowser.open(ruta.as_uri())
        except Exception:
            pass

    def repetir_ultima():
        if not estado["historial"]:
            return
        h = estado["historial"][-1]
        estado["in"] = h["in"]
        estado["out"] = h["out"]
        estado["out_auto"] = False
        estado["sel"] = normalizar_sel(h["sel"])
        estado["paso"] = 4
        construir()

    # -------- configurador (usa configurador/configurador.py) ---------------
    def cfg_guardar_horario(ajuste):
        if CFG is None:
            return
        v_addr = widgets["cfg_addr"].get().strip() if widgets.get("cfg_addr") else ""
        v_on = widgets["cfg_on"].get().strip() if widgets.get("cfg_on") else ""
        v_off = widgets["cfg_off"].get().strip() if widgets.get("cfg_off") else ""
        try:
            on_t, off_t = CFG.parse_hora(v_on), CFG.parse_hora(v_off)
            on, off = CFG.formatea_hora(on_t), CFG.formatea_hora(off_t)
            if on == off:
                raise ValueError("on == off")
            c = CFG.cargar_config()
            c.setdefault("schedules", {})[ajuste] = {"on": on, "off": off}
            c["ajuste"] = ajuste
            if v_addr:
                c["address"] = v_addr
                estado["cfg_addr_val"] = v_addr
            CFG.guardar_config(c)
            log(f"horario guardado: {ajuste} on {on} / off {off}")
        except Exception as exc:  # noqa: BLE001
            set_estado(t("error"), "ACCENT")
            log(t("log_error") + str(exc))
            return
        addr_n = (v_addr or estado["device"] or "").strip()
        if "(" in addr_n and addr_n.endswith(")"):
            addr_n = addr_n[addr_n.rfind("(") + 1:-1]
        if not addr_n:
            set_estado(t("cfg_saved"), "OK")
            return
        etiqueta = t("cfg_name_" + ajuste.replace("-", "_")).replace("_", " ")
        valor_ahora = "on" if CFG.estado_programado(datetime.now().time(), on_t, off_t) else "off"
        cuerpo = f"{etiqueta}: {on} - {off} ({t('now')}: {valor_ahora})"

        def work2():
            CFG.enviar_ajuste(addr_n, ajuste, valor_ahora,
                              aviso=(t("notif_save_title"), cuerpo))
            c2 = CFG.cargar_config()
            CFG.registrar_estado(c2, ajuste, valor_ahora)
            c2["address"] = addr_n
            CFG.guardar_config(c2)
            return valor_ahora

        def done2(val):
            msg = t("log_cfg_ok", ajuste=ajuste, valor=val)
            set_estado(msg, "OK")
            log(msg)
            if estado.get("watch_info"):
                construir()

        run_bg(work2, done2, "working")

    def cfg_systemd():
        if CFG is None:
            return
        try:
            ruta = CFG.escribir_unidad_systemd()
            msg = t("cfg_unit_ok", p=ruta)
            set_estado(msg, "OK")
            log(msg)
        except Exception as exc:  # noqa: BLE001
            set_estado(t("error"), "ACCENT")
            log(t("log_error") + str(exc))

    def cfg_leer_estado():
        if CFG is None:
            log(t("ble_unavailable"))
            return
        v_addr = (widgets["cfg_addr"].get().strip() if widgets.get("cfg_addr") else "") or estado["device"]
        if "(" in v_addr and v_addr.endswith(")"):
            v_addr = v_addr[v_addr.rfind("(") + 1:-1]
        if not v_addr:
            set_estado(t("error"), "ACCENT")
            log(t("log_error") + t("cfg_missing_addr"))
            return
        estado["cfg_addr_val"] = v_addr

        def work():
            return CFG.leer_estado(v_addr)

        def done(r):
            estado["watch_info"] = r
            log(t("wi_ok_log", fw=r.get("firmware", "?")))
            set_estado(t("wi_ok"), "OK")
            construir()

        run_bg(work, done)

    def cfg_enviar(ajuste, valor=None, params=None):
        if CFG is None:
            log(t("ble_unavailable"))
            return
        v_addr = (widgets["cfg_addr"].get().strip() if widgets.get("cfg_addr") else "") or estado["device"]
        if "(" in v_addr and v_addr.endswith(")"):
            v_addr = v_addr[v_addr.rfind("(") + 1:-1]
        if not v_addr:
            set_estado(t("error"), "ACCENT")
            log(t("log_error") + t("cfg_missing_addr"))
            return
        estado["cfg_addr_val"] = v_addr

        etiqueta = t("cfg_name_" + ajuste.replace("-", "_")).replace("_", " ")

        def work():
            c = CFG.cargar_config()
            c["address"] = v_addr
            if valor is None:
                return CFG.aplicar_programado(c, ajuste=ajuste)
            if params:
                c.setdefault("params", {})[ajuste] = params
            cuerpo = f"{etiqueta}: {valor}"
            if params:
                cuerpo += " (" + ", ".join(f"{k}={v}" for k, v in params.items()) + ")"
            CFG.enviar_ajuste(v_addr, ajuste, valor, params=params,
                              aviso=(t("notif_set_title"), cuerpo))
            CFG.registrar_estado(c, ajuste, valor, params)
            c["address"] = v_addr
            CFG.guardar_config(c)
            return valor

        def done(r):
            set_estado(t("log_cfg_ok", ajuste=ajuste, valor=r), "OK")
            log(t("log_cfg_ok", ajuste=ajuste, valor=r))
            if estado.get("watch_info"):
                construir()

        run_bg(work, done, "working")

    # ---------------- construcción ----------------------------------------------
    def construir():
        for w in root.winfo_children():
            w.destroy()
        for clave in ("canvas", "txt", "pbar", "pvar", "prog_lbl", "count", "info",
                      "v_in", "v_out", "v_dev", "dict_cfg"):
            widgets[clave] = None
        widgets["vars_feat"] = {}
        widgets["cfg_addr"] = widgets["cfg_on"] = widgets["cfg_off"] = None
        widgets["b_gen"] = widgets["b_ver"] = None

        BG, CARD, INK, MUTED = pal("BG"), pal("CARD"), pal("INK"), pal("MUTED")
        BORDER, ACCENT, ACCENT_DARK = pal("BORDER"), pal("ACCENT"), pal("ACCENT_DARK")
        HEADER, HEADER_FG, HEADER_MUTED = pal("HEADER"), pal("HEADER_FG"), pal("HEADER_MUTED")
        ENTRY_BG, BTN_BG, BTN_ACTIVE = pal("ENTRY_BG"), pal("BTN_BG"), pal("BTN_ACTIVE")
        FONT = "Cantarell"

        root.configure(background=BG)
        root.title(t("title_window"))

        style = ttk.Style(root)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("TFrame", background=BG)
        style.configure("TLabel", background=CARD, foreground=INK, font=(FONT, 10))
        style.configure("TCheckbutton", background=CARD, foreground=INK, font=(FONT, 10))
        style.map("TCheckbutton", background=[("active", CARD)], foreground=[("disabled", MUTED)])
        style.configure("TEntry", fieldbackground=ENTRY_BG, foreground=INK, insertcolor=INK,
                        bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER,
                        padding=6, font=(FONT, 10))
        style.configure("TScrollbar", background=CARD, troughcolor=CARD, bordercolor=CARD,
                        arrowcolor=MUTED, lightcolor=CARD, darkcolor=CARD)
        style.configure("Header.TCombobox", fieldbackground=HEADER, background=HEADER,
                        foreground=HEADER_FG, arrowcolor=HEADER_FG, bordercolor=BORDER,
                        lightcolor=BORDER, darkcolor=BORDER, padding=4, font=(FONT, 9))
        style.map("Header.TCombobox",
                  fieldbackground=[("readonly", HEADER), ("disabled", HEADER)],
                  foreground=[("readonly", HEADER_FG)],
                  selectbackground=[("readonly", HEADER)],
                  selectforeground=[("readonly", HEADER_FG)],
                  background=[("active", "#22252c"), ("pressed", "#22252c")])
        style.configure("Body.TCombobox", fieldbackground=ENTRY_BG, background=BTN_BG,
                        foreground=INK, arrowcolor=INK, bordercolor=BORDER,
                        lightcolor=BORDER, darkcolor=BORDER, padding=4, font=(FONT, 10))
        style.configure("Accent.Horizontal.TProgressbar", background=ACCENT, troughcolor=BORDER,
                        bordercolor=BORDER, lightcolor=ACCENT, darkcolor=ACCENT)
        root.option_add("*TCombobox*Listbox.background", HEADER)
        root.option_add("*TCombobox*Listbox.foreground", HEADER_FG)
        root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
        root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")

        def flat_button(parent, text, command, primary=False, small=False, danger=False):
            padx_, pady_ = (10, 4) if small else (16, 9)
            f = (FONT, 9, "bold") if small else (FONT, 10, "bold")
            b = tk.Button(parent, text=text, command=command, font=f, relief="flat", bd=0,
                          padx=padx_, pady=pady_, cursor="hand2",
                          bg=ACCENT if primary else (pal("WARN") if danger else BTN_BG),
                          fg="#ffffff" if primary else INK,
                          activebackground=ACCENT_DARK if primary else BTN_ACTIVE,
                          activeforeground="#ffffff" if primary else INK,
                          disabledforeground=MUTED, highlightthickness=0)
            if not primary and not danger:
                b.configure(highlightthickness=1, highlightbackground=BORDER)
            return b

        def card(parent, num, title, hint=None, expand=False):
            wrap = tk.Frame(parent, bg=CARD, highlightthickness=1, highlightbackground=BORDER)
            wrap.pack(fill="both" if expand else "x", expand=expand, pady=(0, 12))
            head = tk.Frame(wrap, bg=CARD)
            head.pack(fill="x", padx=16, pady=(12, 8))
            if num is not None:
                tk.Label(head, text=str(num), bg=ACCENT, fg="#ffffff",
                         font=(FONT, 9, "bold"), width=2, pady=1).pack(side="left", padx=(0, 10))
            tk.Label(head, text=title, bg=CARD, fg=INK, font=(FONT, 12, "bold")).pack(side="left")
            if hint:
                tk.Label(head, text=hint, bg=CARD, fg=MUTED, font=(FONT, 9)).pack(side="left", padx=(10, 0))
            body = tk.Frame(wrap, bg=CARD)
            body.pack(fill="both", expand=expand, padx=16, pady=(0, 14))
            return body

        # ---- cabecera -----------------------------------------------------------
        header = tk.Frame(root, bg=HEADER)
        header.pack(fill="x")
        hinner = tk.Frame(header, bg=HEADER)
        hinner.pack(fill="x", padx=22, pady=12)
        logo = tk.Canvas(hinner, width=42, height=42, bg=HEADER, highlightthickness=0)
        logo.pack(side="left", padx=(0, 12))
        logo.create_rectangle(3, 3, 39, 39, fill=ACCENT, outline="")
        logo.create_text(21, 21, text="CMF", fill="#ffffff", font=(FONT, 9, "bold"))
        htext = tk.Frame(hinner, bg=HEADER)
        htext.pack(side="left", fill="x", expand=True)
        tk.Label(htext, text=t("title_window"), bg=HEADER, fg=HEADER_FG,
                 font=(FONT, 18, "bold")).pack(anchor="w")
        tk.Label(htext, text=t("sub"), bg=HEADER, fg=HEADER_MUTED, font=(FONT, 9),
                 wraplength=440, justify="left").pack(anchor="w")

        hctl = tk.Frame(hinner, bg=HEADER)
        hctl.pack(side="right")
        for clave in ("wizard", "config"):
            tk.Button(hctl, text=t(clave), command=lambda v=clave: ir_vista(v),
                      font=(FONT, 9, "bold"), relief="flat", bd=0, padx=10, pady=6, cursor="hand2",
                      bg=ACCENT if estado["vista"] == clave else "#22252c", fg="#ffffff",
                      activebackground=ACCENT_DARK, activeforeground="#ffffff",
                      highlightthickness=0).pack(side="left", padx=(0, 6))
        ids = ["Español", "English"]
        v_lang = tk.StringVar(value=ids[0] if estado["lang"] == "es" else ids[1])
        lang_cb = ttk.Combobox(hctl, textvariable=v_lang, values=ids, state="readonly",
                               width=9, font=(FONT, 9), style="Header.TCombobox")
        lang_cb.pack(side="left", padx=(0, 8))
        lang_cb.bind("<<ComboboxSelected>>", lambda e: cambiar_idioma(v_lang.get()))
        tema_btn = tk.Canvas(hctl, width=36, height=30, bg="#22252c", highlightthickness=0,
                             cursor="hand2")
        if estado["tema"] == "oscuro":
            tema_btn.create_oval(12, 9, 24, 21, fill="#ffd166", outline="")
            for (x1, y1, x2, y2) in ((18, 3, 18, 7), (18, 23, 18, 27), (8, 15, 12, 15),
                                     (24, 15, 28, 15), (11, 8, 13, 10), (23, 20, 25, 22),
                                     (23, 10, 25, 8), (11, 22, 13, 20)):
                tema_btn.create_line(x1, y1, x2, y2, fill="#ffd166", width=2)
        else:
            tema_btn.create_oval(9, 6, 25, 22, fill="#ffffff", outline="")
            tema_btn.create_oval(14, 4, 30, 20, fill="#22252c", outline="")
        tema_btn.bind("<Button-1>", lambda e: cambiar_tema())
        tema_btn.pack(side="left", ipady=6)

        def _tip(ev):
            tl = tk.Toplevel(root)
            tl.wm_overrideredirect(True)
            tl.wm_geometry(f"+{ev.x_root + 10}+{ev.y_root + 12}")
            tk.Label(tl, text=t("night"), bg="#22252c", fg="#ffffff", font=(FONT, 8),
                     padx=6, pady=2).pack()
            tema_btn._tip = tl

        def _untip(_ev):
            tl = getattr(tema_btn, "_tip", None)
            if tl is not None:
                tl.destroy()
                tema_btn._tip = None

        tema_btn.bind("<Enter>", _tip)
        tema_btn.bind("<Leave>", _untip)

        paned = tk.PanedWindow(root, orient="vertical", bg=BG, sashwidth=8, bd=0,
                               sashrelief="flat", showhandle=False)
        paned.pack(fill="both", expand=True)
        outer = tk.Frame(paned, bg=BG)
        bottom = tk.Frame(paned, bg=BG)
        paned.add(outer, stretch="always", minsize=280, padx=22, pady=8)
        paned.add(bottom, minsize=90, height=165, padx=22, pady=8)

        # ---- vista configurador (menú de ajustes) ------------------------------
        if estado["vista"] == "config":
            b6 = card(outer, None, t("s6"), t("h6"), expand=True)
            ccfg = CFG.cargar_config() if CFG is not None else {}
            nombres = list(CFG.AJUSTES) if CFG is not None else ["raise-to-wake"]
            if estado.get("cfg_sel") not in nombres:
                estado["cfg_sel"] = nombres[0]
            sel = estado["cfg_sel"]
            info = (CFG.AJUSTES.get(sel) if CFG is not None else None) or {
                "label": sel, "desc": "", "valores": ("on", "off"), "programable": True}

            # --- fila del dispositivo (igual que el asistente) ------------------
            drow = tk.Frame(b6, bg=CARD)
            drow.pack(fill="x", pady=(0, 10))
            flat_button(drow, t("scan"), escanear_click).pack(side="left")
            v_cdev = tk.StringVar(value=estado.get("cfg_dev_sel", ""))
            dev_cb = ttk.Combobox(drow, textvariable=v_cdev, values=[x[0] for x in estado["devices"]],
                                  font=(FONT, 10), style="Body.TCombobox", width=30)
            dev_cb.pack(side="left", padx=(8, 0))
            tk.Label(drow, text=t("cfg_addr"), bg=CARD, fg=INK, font=(FONT, 10)).pack(side="left", padx=(10, 4))
            v_addr = tk.StringVar(value=estado.get("cfg_addr_val") or ccfg.get("address") or estado["device"])
            addr_lbl = tk.Label(drow, textvariable=v_addr, bg=CARD, fg=MUTED, font=("Monospace", 9))
            addr_lbl.pack(side="left", padx=(0, 4))
            v_addr.trace_add("write", lambda *a: estado.__setitem__("cfg_addr_val", v_addr.get()))
            widgets["cfg_addr"] = v_addr

            def elegir_dev(_e=None):
                val = v_cdev.get()
                addr = val
                if "(" in val and val.endswith(")"):
                    addr = val[val.rfind("(") + 1:-1]
                estado["cfg_dev_sel"] = val
                estado["device"] = val
                v_addr.set(addr)

            dev_cb.bind("<<ComboboxSelected>>", elegir_dev)
            if estado["devices"] and not estado.get("cfg_dev_sel"):
                v_cdev.set(estado["devices"][0][0])
                elegir_dev()
            flat_button(drow, t("cfg_unit"), cfg_systemd, small=True).pack(side="right")

            # --- cuerpo: barra lateral de ajustes + panel de detalle ------------
            body = tk.Frame(b6, bg=CARD)
            body.pack(fill="both", expand=True)
            side_wrap = tk.Frame(body, bg=pal("CHIP_BG"), width=250)
            side_wrap.pack(side="left", fill="y")
            side_wrap.pack_propagate(False)
            syc = tk.Canvas(side_wrap, bg=pal("CHIP_BG"), highlightthickness=0)
            ssb = ttk.Scrollbar(side_wrap, orient="vertical", command=syc.yview)
            syc.configure(yscrollcommand=ssb.set)
            ssb.pack(side="right", fill="y")
            syc.pack(side="left", fill="both", expand=True)
            side = tk.Frame(syc, bg=pal("CHIP_BG"))
            win_s = syc.create_window((0, 0), window=side, anchor="nw")
            side.bind("<Configure>", lambda e: syc.configure(scrollregion=syc.bbox("all")))
            syc.bind("<Configure>", lambda e: syc.itemconfig(win_s, width=e.width))
            widgets["side_canvas"] = syc
            det = tk.Frame(body, bg=CARD)
            det.pack(side="left", fill="both", expand=True, padx=(16, 0))
            rcol = tk.Frame(body, bg=pal("CHIP_BG"), width=255)
            rcol.pack(side="left", fill="y", padx=(16, 0))
            rcol.pack_propagate(False)

            tk.Label(rcol, text=t("wi_title"), bg=pal("CHIP_BG"), fg=INK,
                     font=(FONT, 11, "bold"), anchor="w", padx=10, pady=4).pack(fill="x")
            wbtn_frame = tk.Frame(rcol, bg=pal("CHIP_BG"))
            wbtn_frame.pack(fill="x", padx=10, pady=(0, 6))
            flat_button(wbtn_frame, t("wi_btn"), cfg_leer_estado, small=True).pack(side="left")
            wi = estado.get("watch_info")
            if not wi:
                tk.Label(rcol, text=t("wi_empty"), bg=pal("CHIP_BG"), fg=pal("CHIP_FG"),
                         font=(FONT, 9), anchor="w", justify="left", wraplength=225,
                         padx=10, pady=4).pack(fill="x")
            else:
                tk.Label(rcol, text=f"● {t('wi_ok')} · fw {wi.get('firmware', '?')}",
                         bg=pal("CHIP_BG"), fg=pal("OK"), font=(FONT, 9, "bold"),
                         anchor="w", padx=10).pack(fill="x")
                tk.Label(rcol, text=wi.get("address", ""), bg=pal("CHIP_BG"), fg=pal("CHIP_FG"),
                         font=("Monospace", 8), anchor="w", padx=10).pack(fill="x")
                est_local = ccfg.get("estado") or {}
                scheds = ccfg.get("schedules") or {}
                lw = tk.Frame(rcol, bg=pal("CHIP_BG"))
                lw.pack(fill="both", expand=True, padx=10, pady=(6, 2))
                for nombre in nombres:
                    nm = t("cfg_name_" + nombre.replace("-", "_")).replace("_", " ")
                    val = (est_local.get(nombre) or {}).get("valor", "—")
                    sc = scheds.get(nombre)
                    extra = f" [{sc.get('on')}-{sc.get('off')}]" if sc else ""
                    tk.Label(lw, text=f"· {nm}: {val}{extra}", bg=pal("CHIP_BG"), fg=INK,
                             font=(FONT, 8), anchor="w", justify="left", wraplength=225).pack(fill="x", pady=1)
                tk.Label(rcol, text=t("wi_hint"), bg=pal("CHIP_BG"), fg=pal("CHIP_FG"),
                         font=(FONT, 7), anchor="w", justify="left", wraplength=225,
                         padx=10, pady=2).pack(fill="x")

            def seleccionar(fid):
                if widgets.get("cfg_addr") is not None:
                    estado["cfg_addr_val"] = widgets["cfg_addr"].get().strip()
                estado["cfg_sel"] = fid
                construir()

            cats = [
                ("cfg_cat_screen", ["raise-to-wake"]),
                ("cfg_cat_health", ["hr-monitoring", "spo2-monitoring", "stress-monitoring", "heart-alerts"]),
                ("cfg_cat_notif", ["dnd", "standing-reminder", "hydration-reminder"]),
                ("cfg_cat_watch", ["time-format", "length-unit", "temp-unit"]),
                ("cfg_cat_tools", ["find-watch"]),
            ]
            abiertos = estado.setdefault("cfg_open", set())

            def alternar_cat(clave):
                if widgets.get("cfg_addr") is not None:
                    estado["cfg_addr_val"] = widgets["cfg_addr"].get().strip()
                if clave in abiertos:
                    abiertos.discard(clave)
                else:
                    abiertos.add(clave)
                construir()

            puestas = set()
            for cab_key, ids in cats:
                ids = [i for i in ids if i in nombres]
                if not ids:
                    continue
                if sel in ids:
                    abiertos.add(cab_key)
                abierto = cab_key in abiertos
                hdr = tk.Label(side, text=("▾ " if abierto else "▸ ") + t(cab_key),
                               bg=pal("STEP_OFF"), fg="#dfe6f2",
                               font=(FONT, 8, "bold"), anchor="w", padx=8, pady=4, cursor="hand2")
                hdr.pack(fill="x", pady=(6, 0))
                hdr.bind("<Button-1>", lambda e, k=cab_key: alternar_cat(k))
                puestas.update(ids)
                if not abierto:
                    continue
                for fid in ids:
                    activo = fid == sel
                    nm = t("cfg_name_" + fid.replace("-", "_")).replace("_", " ")
                    tk.Button(side, text=nm, command=lambda f=fid: seleccionar(f), anchor="w",
                              font=(FONT, 10, "bold" if activo else "normal"), relief="flat", bd=0,
                              padx=12, pady=6, cursor="hand2",
                              bg=ACCENT if activo else pal("CHIP_BG"),
                              fg="#ffffff" if activo else INK,
                              activebackground=ACCENT_DARK if activo else pal("CHIP_BG"),
                              activeforeground="#ffffff" if activo else INK,
                              highlightthickness=0).pack(fill="x", padx=6, pady=1)
                    puestas.add(fid)
            resto = [n for n in nombres if n not in puestas]
            for fid in resto:
                activo = fid == sel
                tk.Button(side, text=fid, command=lambda f=fid: seleccionar(f), anchor="w",
                          font=(FONT, 10, "bold" if activo else "normal"), relief="flat", bd=0,
                          padx=12, pady=6, cursor="hand2",
                          bg=ACCENT if activo else pal("CHIP_BG"),
                          fg="#ffffff" if activo else INK,
                          activebackground=ACCENT_DARK if activo else pal("CHIP_BG"),
                          activeforeground="#ffffff" if activo else INK,
                          highlightthickness=0).pack(fill="x", padx=6, pady=1)

            # --- panel de detalle ----------------------------------------------
            titulo_aj = t("cfg_name_" + sel.replace("-", "_")).replace("_", " ")
            tk.Label(det, text=titulo_aj, bg=CARD, fg=INK, font=(FONT, 15, "bold")).pack(anchor="w")
            desc = (CFG_DESC_EN.get(sel) or info.get("desc", "")) if estado["lang"] == "en" else info.get("desc", "")
            tk.Label(det, text=desc, bg=CARD, fg=MUTED, font=(FONT, 9),
                     wraplength=500, justify="left").pack(anchor="w", pady=(2, 8))
            tk.Label(det, text=f"{t('cfg_id')}: {sel} · 0x{info['cmd'][0]:04x}/0x{info['cmd'][1]:04x}"
                     if "cmd" in info else sel, bg=CARD, fg=MUTED,
                     font=("Monospace", 8)).pack(anchor="w", pady=(0, 10))

            prog = (ccfg.get("schedules") or {}).get(sel, {})
            widgets["cfg_on"] = widgets["cfg_off"] = None
            es_toggle = info.get("programable") is not False and set(info.get("valores", ())) == {"on", "off"}

            if es_toggle:
                bf = tk.Frame(det, bg=CARD)
                bf.pack(anchor="w", pady=(0, 10))
                flat_button(bf, t("cfg_on_now"), lambda: cfg_enviar(sel, "on"), primary=True).pack(side="left")
                flat_button(bf, t("cfg_off_now"), lambda: cfg_enviar(sel, "off")).pack(side="left", padx=(8, 0))

                sched = tk.Frame(det, bg=CARD, highlightthickness=1, highlightbackground=BORDER)
                sched.pack(fill="x", pady=(0, 8))
                tk.Label(sched, text=t("cfg_sched_title"), bg=CARD, fg=INK,
                         font=(FONT, 10, "bold")).grid(row=0, column=0, columnspan=4, sticky="w", padx=10, pady=(8, 4))
                tk.Label(sched, text=t("cfg_on"), bg=CARD, fg=INK, font=(FONT, 10)).grid(row=1, column=0, sticky="w", padx=(10, 4), pady=3)
                v_on = tk.StringVar(value=prog.get("on", "07:00"))
                ttk.Entry(sched, textvariable=v_on, width=8, font=(FONT, 10)).grid(row=1, column=1, sticky="w", pady=3)
                tk.Label(sched, text=t("cfg_off"), bg=CARD, fg=INK, font=(FONT, 10)).grid(row=1, column=2, sticky="w", padx=(14, 4), pady=3)
                v_off = tk.StringVar(value=prog.get("off", "23:00"))
                ttk.Entry(sched, textvariable=v_off, width=8, font=(FONT, 10)).grid(row=1, column=3, sticky="w", pady=3)
                widgets["cfg_on"], widgets["cfg_off"] = v_on, v_off
                sb = tk.Frame(sched, bg=CARD)
                sb.grid(row=2, column=0, columnspan=4, sticky="w", padx=10, pady=(6, 10))
                flat_button(sb, t("cfg_save"), lambda: cfg_guardar_horario(sel), primary=True, small=True).pack(side="left")
            else:
                vals = list(info.get("valores", ()))
                bf = tk.Frame(det, bg=CARD)
                bf.pack(anchor="w", pady=(0, 8))
                v_val = tk.StringVar(value=vals[0] if vals else "")
                if len(vals) > 1:
                    tk.Label(bf, text=t("cfg_value"), bg=CARD, fg=INK, font=(FONT, 10)).pack(side="left")
                    ttk.Combobox(bf, textvariable=v_val, values=vals, state="readonly",
                                 font=(FONT, 10), style="Body.TCombobox", width=16).pack(side="left", padx=(6, 10))
                pvars = {}
                pdefaults = dict(info.get("params") or {})
                pguard = dict((ccfg.get("params") or {}).get(sel, {}))
                if pdefaults:
                    pframe = tk.Frame(det, bg=CARD)
                    pframe.pack(fill="x", pady=(0, 8))
                    for i, (k, dv) in enumerate(pdefaults.items()):
                        tk.Label(pframe, text=f"{k}:", bg=CARD, fg=INK, font=(FONT, 10)).grid(row=i, column=0, sticky="w", pady=3)
                        pv = tk.StringVar(value=str(pguard.get(k, dv)))
                        ttk.Entry(pframe, textvariable=pv, width=8, font=(FONT, 10)).grid(row=i, column=1, sticky="w", padx=6, pady=3)
                        pvars[k] = pv

                def enviar_con_params():
                    vals_p = {}
                    for k, pv in pvars.items():
                        try:
                            vals_p[k] = int(pv.get())
                        except ValueError:
                            log(t("log_error") + f"parámetro {k} no es entero")
                            set_estado(t("error"), "ACCENT")
                            return
                    cfg_enviar(sel, v_val.get(), vals_p or None)

                flat_button(bf, t("cfg_send"), enviar_con_params, primary=True).pack(side="left")

            tk.Label(det, text=t("cfg_daemon"), bg=CARD, fg=MUTED, font=(FONT, 8),
                     justify="left").pack(anchor="w", pady=(6, 0))
            if CFG is None:
                tk.Label(det, text=t("ble_unavailable"), bg=CARD, fg=pal("WARN"),
                         font=(FONT, 9)).pack(anchor="w", pady=(6, 0))

        else:
            # ---- pasos del asistente --------------------------------------------
            pasos_txt = [t("step1"), t("step2"), t("step3"), t("step4"), t("step5")]
            nav = tk.Frame(outer, bg=BG)
            nav.pack(fill="x", pady=(0, 10))
            for i, txt in enumerate(pasos_txt, start=1):
                actual = estado["paso"] == i
                fg = "#ffffff" if actual else ("#e2e8f0" if i < estado["paso"] else "#b6c2d4")
                tk.Label(nav, text=txt, bg=ACCENT if actual else pal("STEP_OFF"), fg=fg,
                         font=(FONT, 9, "bold"), padx=10, pady=4).pack(side="left", padx=(0, 6))

            paso = estado["paso"]

            if paso == 1:
                b1 = card(outer, 1, t("s1"), t("h1"))
                row = tk.Frame(b1, bg=CARD)
                row.pack(fill="x")
                v_in = tk.StringVar(value=estado["in"])
                widgets["v_in"] = v_in
                ttk.Entry(row, textvariable=v_in, font=(FONT, 10)).pack(side="left", fill="x", expand=True)
                flat_button(row, t("browse"), elegir_entrada).pack(side="left", padx=(8, 0))
                row2 = tk.Frame(b1, bg=CARD)
                row2.pack(fill="x", pady=(8, 0))
                flat_button(row2, t("dl"), descargar_click, primary=True).pack(side="left")
                tk.Label(b1, text=t("dl_src"), bg=CARD, fg=MUTED, font=(FONT, 8),
                         wraplength=820, justify="left").pack(anchor="w", pady=(8, 0))
                info_lbl = tk.Label(b1, text=t("no_image"), bg=CARD, fg=MUTED, font=(FONT, 9))
                info_lbl.pack(anchor="w", pady=(8, 0))
                widgets["info"] = info_lbl
                hacer_pbar(b1, pady=(8, 0))

            elif paso == 2:
                b2 = card(outer, 2, t("s2"), t("h2"))
                row = tk.Frame(b2, bg=CARD)
                row.pack(fill="x")
                flat_button(row, t("scan"), escanear_click, primary=True).pack(side="left")
                v_dev = tk.StringVar(value=estado["device"])
                widgets["v_dev"] = v_dev
                ttk.Combobox(row, textvariable=v_dev, values=[x[0] for x in estado["devices"]],
                             font=(FONT, 10), style="Body.TCombobox", width=42).pack(side="left", padx=(8, 0))
                if estado["devices"]:
                    for nombre, addr in estado["devices"]:
                        tk.Label(b2, text=f"· {nombre}  —  {addr}", bg=CARD, fg=INK,
                                 font=(FONT, 9)).pack(anchor="w", pady=1)
                else:
                    tk.Label(b2, text=t("no_device"), bg=CARD, fg=MUTED, font=(FONT, 9)).pack(anchor="w", pady=(8, 0))
                hacer_pbar(b2, pady=(10, 0))

            elif paso == 3:
                b3 = card(outer, 3, t("s3"), t("h3"), expand=True)
                tb = tk.Frame(b3, bg=CARD)
                tb.pack(fill="x", pady=(0, 6))
                alerts = [f["id"] for f in feats
                          if f["id"] not in ("sin_ai_apps", "sin_metas_actividad")
                          and f.get("group") != "apps_menu"]
                flat_button(tb, t("preset_alerts"), lambda: marcar(alerts), small=True).pack(side="left")
                flat_button(tb, t("preset_all"), lambda: marcar([f["id"] for f in feats]),
                            small=True).pack(side="left", padx=(6, 0))
                flat_button(tb, t("preset_none"), lambda: marcar([]), small=True).pack(side="left", padx=(6, 0))
                flat_button(tb, t("mark_all"), lambda: marcar([f["id"] for f in feats]),
                            small=True).pack(side="left", padx=(6, 0))
                count_lbl = tk.Label(tb, text="", bg=CARD, fg=MUTED, font=(FONT, 9))
                count_lbl.pack(side="right")
                widgets["count"] = count_lbl

                pfr = tk.Frame(b3, bg=CARD)
                pfr.pack(fill="x", pady=(0, 6))
                tk.Label(pfr, text=t("prof_label"), bg=CARD, fg=INK, font=(FONT, 10)).pack(side="left")
                v_prof = tk.StringVar()
                ttk.Combobox(pfr, textvariable=v_prof, values=sorted(estado["profiles"]),
                             state="readonly", width=16, font=(FONT, 9),
                             style="Body.TCombobox").pack(side="left", padx=(6, 0))
                flat_button(pfr, t("prof_apply"), lambda: aplicar_perfil(v_prof.get()), small=True).pack(side="left", padx=(6, 0))
                flat_button(pfr, t("prof_save"), guardar_perfil, small=True).pack(side="left", padx=(6, 0))

                list_wrap = tk.Frame(b3, bg=CARD)
                list_wrap.pack(fill="both", expand=True)
                canvas = tk.Canvas(list_wrap, highlightthickness=0, background=CARD, height=250)
                widgets["canvas"] = canvas
                sbar = ttk.Scrollbar(list_wrap, orient="vertical", command=canvas.yview)
                inner = tk.Frame(canvas, bg=CARD)
                inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
                win = canvas.create_window((0, 0), window=inner, anchor="nw")
                canvas.bind("<Configure>", lambda e: canvas.itemconfig(win, width=e.width))
                canvas.configure(yscrollcommand=sbar.set)
                canvas.pack(side="left", fill="both", expand=True)
                sbar.pack(side="right", fill="y")

                vars_feat = {}
                grupo_visto = None
                for feat in feats:
                    fid = feat["id"]
                    g = feat.get("group")
                    if g and g != grupo_visto:
                        cab = tk.Frame(inner, bg=pal("CHIP_BG"))
                        cab.pack(fill="x", pady=(8, 2))
                        tk.Label(cab, text=t("grp_apps"), bg=pal("CHIP_BG"), fg=pal("CHIP_FG"),
                                 font=(FONT, 9, "bold"), anchor="w", padx=8, pady=3).pack(fill="x")
                    grupo_visto = g
                    titulo = TEXTOS["feat"][estado["lang"]].get(fid) or feat.get("title", fid)
                    desc = (FEAT_DESC_EN.get(fid, feat.get("description", ""))
                            if estado["lang"] == "en" else feat.get("description", ""))
                    var = tk.BooleanVar(value=(fid in estado["sel"]))
                    vars_feat[fid] = var

                    fila = tk.Frame(inner, bg=CARD)
                    fila.pack(fill="x", pady=2)
                    top = tk.Frame(fila, bg=CARD)
                    top.pack(fill="x")
                    ttk.Checkbutton(top, variable=var, command=alternar_var(var, fid)).pack(side="left", anchor="n")
                    tk.Label(top, text=titulo, bg=CARD, fg=INK, font=(FONT, 10, "bold")).pack(side="left", anchor="w")
                    toggle = tk.Label(top, text="▸ " + t("details"), bg=CARD, fg=ACCENT,
                                      font=(FONT, 9, "bold"), cursor="hand2")
                    toggle.pack(side="right", padx=(0, 4))

                    detalle = tk.Frame(fila, bg=CARD)
                    tk.Label(detalle, text=desc, bg=CARD, fg=MUTED, font=(FONT, 9),
                             wraplength=780, justify="left").pack(anchor="w", padx=(26, 0), pady=(2, 0))
                    tk.Label(detalle, text="id: " + fid, bg=pal("CHIP_BG"), fg=pal("CHIP_FG"),
                             font=("Monospace", 8), padx=6, pady=1).pack(anchor="w", padx=(26, 0), pady=(4, 2))

                    def alternar_detalle(det=detalle, tg=toggle, _fid=fid):
                        if det.winfo_manager():
                            det.pack_forget()
                            estado["exp"].discard(_fid)
                            tg.configure(text="▸ " + t("details"))
                        else:
                            det.pack(fill="x")
                            estado["exp"].add(_fid)
                            tg.configure(text="▾ " + t("hide"))
                        canvas.update_idletasks()
                        canvas.configure(scrollregion=canvas.bbox("all"))

                    toggle.bind("<Button-1>", lambda e, f=alternar_detalle: f())
                    if fid in estado["exp"]:
                        detalle.pack(fill="x")
                        toggle.configure(text="▾ " + t("hide"))
                widgets["vars_feat"] = vars_feat

            elif paso == 4:
                b4 = card(outer, 4, t("s4"), t("h4"), expand=True)
                row = tk.Frame(b4, bg=CARD)
                row.pack(fill="x")
                tk.Label(row, text=t("out"), bg=CARD, fg=INK, font=(FONT, 10)).pack(side="left")
                v_out = tk.StringVar(value=estado["out"])
                widgets["v_out"] = v_out
                e_out = ttk.Entry(row, textvariable=v_out, font=(FONT, 10))
                e_out.pack(side="left", fill="x", expand=True, padx=(8, 0))
                e_out.bind("<Key>", lambda e: estado.update(out_auto=False))
                flat_button(row, t("browse"), elegir_salida).pack(side="left", padx=(8, 0))

                fb = tk.Frame(b4, bg=CARD)
                fb.pack(fill="x", pady=(12, 0))
                b_gen = flat_button(fb, t("gen"), generar_click, primary=True)
                b_gen.pack(side="left")
                b_ver = flat_button(fb, t("verify"), verificar_click)
                b_ver.pack(side="left", padx=(10, 0))
                flat_button(fb, t("open_folder"), abrir_carpeta).pack(side="left", padx=(10, 0))
                if estado["historial"]:
                    flat_button(fb, t("repeat_last"), repetir_ultima).pack(side="left", padx=(10, 0))
                widgets["b_gen"], widgets["b_ver"] = b_gen, b_ver

                hacer_pbar(b4, pady=(10, 0))

                if estado["historial"]:
                    h = estado["historial"][-1]
                    tk.Label(b4, text=t("history_last", ids=", ".join(h.get("sel", [])), out=h.get("out", "")),
                             bg=CARD, fg=MUTED, font=(FONT, 8), wraplength=820,
                             justify="left").pack(anchor="w", pady=(8, 0))
                else:
                    tk.Label(b4, text=t("history_none"), bg=CARD, fg=MUTED, font=(FONT, 8)).pack(anchor="w", pady=(8, 0))

                if estado["cmp"]:
                    c = estado["cmp"]
                    box = tk.Frame(b4, bg=CARD)
                    box.pack(fill="x", pady=(10, 0))
                    tk.Label(box, text=t("cmp_title"), bg=CARD, fg=INK, font=(FONT, 10, "bold")).pack(anchor="w")
                    tk.Label(box, text=t("cmp_size", a=min(c.get("in_bytes", c["bytes"]), c["bytes"]),
                                         b=c["bytes"], sha=c["sha256"][:16]),
                             bg=CARD, fg=MUTED, font=(FONT, 9)).pack(anchor="w")
                    for fid, est, n, total in c["cmp"]["features"]:
                        if est != "activa":
                            tk.Label(box, text=t("cmp_line", fid=fid, estado=est, n=n, total=total),
                                     bg=CARD, fg=INK, font=(FONT, 9)).pack(anchor="w")

            elif paso == 5:
                b5 = card(outer, 5, t("s5"), t("h5"))
                tk.Label(b5, text=t("flash_warn"), bg=CARD, fg=pal("WARN"), font=(FONT, 9),
                         wraplength=820, justify="left").pack(anchor="w", pady=(0, 8))
                row = tk.Frame(b5, bg=CARD)
                row.pack(fill="x")
                tk.Label(row, text=t("device"), bg=CARD, fg=INK, font=(FONT, 10)).pack(side="left")
                v_dev = tk.StringVar(value=estado["device"])
                widgets["v_dev"] = v_dev
                ttk.Combobox(row, textvariable=v_dev, values=[x[0] for x in estado["devices"]],
                             font=(FONT, 10), style="Body.TCombobox", width=42).pack(side="left", padx=(8, 0))
                flat_button(row, t("scan"), escanear_click).pack(side="left", padx=(8, 0))
                fb = tk.Frame(b5, bg=CARD)
                fb.pack(fill="x", pady=(12, 0))
                flat_button(fb, t("flash_btn"), flashear_click, primary=True).pack(side="left")
                flat_button(fb, t("flash_official"),
                            lambda: flashear_click(estado["in"], oficial=True), danger=True).pack(side="left", padx=(10, 0))
                hacer_pbar(b5, pady=(10, 0))

            # ---- navegación entre pasos ---------------------------------------
            navb = tk.Frame(outer, bg=BG)
            navb.pack(fill="x", pady=(0, 10))
            if estado["paso"] > 1:
                flat_button(navb, t("back"), lambda: ir_paso(estado["paso"] - 1)).pack(side="left")
            if estado["paso"] < 5:
                flat_button(navb, t("next"), lambda: ir_paso(estado["paso"] + 1), primary=True).pack(side="right")

        # ---- estado + mensajes + pie (común) -------------------------------------
        sb = tk.Frame(bottom, bg=BG)
        sb.pack(fill="x", pady=(0, 4))
        dot = tk.Canvas(sb, width=12, height=12, bg=BG, highlightthickness=0)
        dot.pack(side="left", padx=(2, 6))
        dot_id = dot.create_oval(1, 1, 11, 11, fill=MUTED, outline="")
        estado_lbl = tk.Label(sb, text=t("ready"), bg=BG, fg=INK, font=(FONT, 10, "bold"))
        estado_lbl.pack(side="left")
        widgets["dot"], widgets["dot_id"], widgets["estado"] = dot, dot_id, estado_lbl

        b7 = card(bottom, None, t("s7"), expand=True)
        log_frame = tk.Frame(b7, bg=CARD)
        log_frame.pack(fill="both", expand=True)
        txt = tk.Text(log_frame, height=3, wrap="word", state="disabled",
                      font=("Monospace", 9), relief="flat", bd=0, highlightthickness=0,
                      background=pal("CONSOLE_BG"),
                      foreground=pal("CONSOLE_FG"), insertbackground=pal("CONSOLE_FG"),
                      padx=10, pady=8)
        sb2 = ttk.Scrollbar(log_frame, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb2.set)
        txt.pack(side="left", fill="both", expand=True)
        sb2.pack(side="right", fill="y")
        widgets["txt"] = txt
        if estado["log"]:
            txt.configure(state="normal")
            txt.insert("end", "\n".join(estado["log"]) + "\n")
            txt.see("end")
            txt.configure(state="disabled")

        pie = tk.Frame(bottom, bg=BG)
        pie.pack(fill="x", pady=(2, 0))
        repo_lbl = tk.Label(pie, text=t("repo"), bg=BG, fg=ACCENT, font=(FONT, 9, "underline"),
                            cursor="hand2")
        repo_lbl.pack(side="left")
        repo_lbl.bind("<Button-1>", lambda e: webbrowser.open(REPO_URL))
        flat_button(pie, t("check_upd"), comprobar_version, small=True).pack(side="right")
        flat_button(pie, t("save_log"), guardar_log, small=True).pack(side="right", padx=(0, 6))

        actualizar_contador()
        if estado["status"]:
            set_estado(*estado["status"])
        if widgets.get("v_in") is not None and estado["in"]:
            root.after(80, revisar_entrada)
        _aplicar_prog()

    construir()
    root.after(200, _tick_prog)
    root.mainloop()


def main():
    if "--version" in sys.argv:
        print("CMF Watch 3 Pro Tools (GUI) — ", HERE)
        return
    lanzar_gui()


if __name__ == "__main__":
    main()
