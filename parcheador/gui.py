#!/usr/bin/env python3
"""Interfaz gráfica (Tkinter) de CMF Watch 3 Pro Tools (parcheador).

Uso:
    python3 gui.py

Todo el trabajo lo hace parcheador.py (mismo directorio): esta ventana solo
elige la imagen oficial, marca las funciones a quitar, genera la imagen
parcheada y verifica imágenes. No usa BLE ni toca el reloj.
"""
import hashlib
import json
import os
import sys
import threading
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import parcheador as P  # noqa: E402

TITULO = "CMF Watch 3 Pro Tools"
REPO_URL = "https://github.com/aguswals-sudo/cmf-watch3pro-tools"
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
    return HERE.parent / _NOMBRES_IMAGEN[0]


IMAGEN_OFICIAL = _imagen_por_defecto()
AYUDA_FLASH = (
    "Cómo flashear (resumen):\n"
    "  Usa el flasher del proyecto cmf-watch3pro-languages (repo/tools) o cmf-watch-utils.\n"
    "Reloj en el cargador, cerca del PC y sin tocar; ~1 min. Comprobar después con cmf_test.py -> 1.0.1.77 = normal.\n"
)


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
    for fid in ids_disable:
        changed, already = P.apply_feature(app, fmap[fid], disable=True)
        total += changed
        log(f"  {fid}: {changed} sitio(s) parcheados, {already} ya estaban")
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


# ----------------------------------------------------------------------------
# Traducciones y títulos de funciones
# ----------------------------------------------------------------------------
TEXTOS = {
    "es": {
        "sub": "Firmware oficial 1.0.1.77 · board jx402_08 · genera la imagen parcheada; no flashea el reloj",
        "title_window": "CMF Watch 3 Pro Tools",
        "s1": "Imagen oficial de entrada",
        "h1": "El .bin original de Nothing (no se modifica)",
        "browse": "Examinar…",
        "no_image": "Sin imagen seleccionada.",
        "s2": "Funciones a quitar",
        "h2": "Marca lo que quieras desactivar del firmware",
        "mark_all": "Marcar todas",
        "unmark_all": "Quitar marcas",
        "n_sel": "{n} seleccionada{s}",
        "details": "Detalles",
        "hide": "Ocultar",
        "s3": "Guardar imagen parcheada como",
        "s4": "Mensajes",
        "gen": "Generar imagen parcheada",
        "verify": "Verificar una imagen…",
        "ready": "Listo.",
        "night": "Modo nocturno",
        "day": "Modo diurno",
        "help": "Cómo flashear: usa el flasher de cmf-watch3pro-languages o cmf-watch-utils; reloj en el cargador y sin tocar (~1 min).",
        "repo": "Código en GitHub ↗",
        "theme_tip": "Modo nocturno / diurno",
        "img_ok": "Imagen OK: firmware {v} · board {b} · {n:,} B · sha256 {s}…",
        "img_bad": "La imagen no es válida (ver mensajes).",
        "img_invalid": "Imagen no válida.",
        "error": "Error.",
        "working": "Trabajando…",
        "gen_working": "Generando imagen parcheada…",
        "ver_working": "Verificando imagen…",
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
    },
    "en": {
        "sub": "Official firmware 1.0.1.77 · board jx402_08 · builds the patched image; does not flash the watch",
        "title_window": "CMF Watch 3 Pro Tools",
        "s1": "Official input image",
        "h1": "The original Nothing .bin (never modified)",
        "browse": "Browse…",
        "no_image": "No image selected.",
        "s2": "Features to remove",
        "h2": "Tick what you want disabled in the firmware",
        "mark_all": "Mark all",
        "unmark_all": "Clear all",
        "n_sel": "{n} selected",
        "details": "Details",
        "hide": "Hide",
        "s3": "Save patched image as",
        "s4": "Messages",
        "gen": "Build patched image",
        "verify": "Verify an image…",
        "ready": "Ready.",
        "night": "Night mode",
        "day": "Day mode",
        "help": "How to flash: use the cmf-watch3pro-languages or cmf-watch-utils flasher; watch on the charger, hands off (~1 min).",
        "repo": "Source code on GitHub ↗",
        "theme_tip": "Night / day mode",
        "img_ok": "Image OK: firmware {v} · board {b} · {n:,} B · sha256 {s}…",
        "img_bad": "The image is not valid (see messages).",
        "img_invalid": "Invalid image.",
        "error": "Error.",
        "working": "Working…",
        "gen_working": "Building patched image…",
        "ver_working": "Verifying image…",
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
            "sin_metas_actividad": "Goals on Activity screens",
        },
    },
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
    "sin_metas_actividad": "Activity screens stop showing goals: the goal getter returns 0 (no /5000, /16, /90).",
}


# ----------------------------------------------------------------------------
# Interfaz Tk
# ----------------------------------------------------------------------------
def lanzar_gui():
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    cfg = cargar_cfg()
    feats = cfg["features"]

    TEMAS = {
        "claro": {
            "BG": "#f2f3f5", "CARD": "#ffffff", "INK": "#14161a", "MUTED": "#4b5563",
            "BORDER": "#e3e5e9", "ACCENT": "#e0002a", "ACCENT_DARK": "#b00122",
            "OK": "#0f9d58",
            "HEADER": "#101216", "HEADER_FG": "#ffffff", "HEADER_MUTED": "#9aa1ad",
            "CONSOLE_BG": "#14161a", "CONSOLE_FG": "#d7dae0",
            "ENTRY_BG": "#ffffff", "BTN_BG": "#ffffff", "BTN_ACTIVE": "#e9eaec",
            "CHIP_BG": "#eef0f3", "CHIP_FG": "#4b5563",
        },
        "oscuro": {
            "BG": "#15171c", "CARD": "#1e2128", "INK": "#eef0f4", "MUTED": "#9aa1ad",
            "BORDER": "#2c3039", "ACCENT": "#ff3350", "ACCENT_DARK": "#d91c3b",
            "OK": "#35c98a",
            "HEADER": "#0c0d10", "HEADER_FG": "#ffffff", "HEADER_MUTED": "#8b919c",
            "CONSOLE_BG": "#0e1014", "CONSOLE_FG": "#d7dae0",
            "ENTRY_BG": "#14161b", "BTN_BG": "#272b33", "BTN_ACTIVE": "#333843",
            "CHIP_BG": "#272b33", "CHIP_FG": "#b3bac5",
        },
    }

    estado = {
        "lang": "es",
        "tema": "claro",
        "in": str(IMAGEN_OFICIAL) if IMAGEN_OFICIAL.is_file() else "",
        "out": str(IMAGEN_OFICIAL.with_name(IMAGEN_OFICIAL.stem + "_parcheada.bin")) if IMAGEN_OFICIAL.is_file() else "",
        "out_auto": True,
        "sel": {"mygoals"},
        "exp": set(),
        "log": [],
        "status": None,
        "busy": False,
    }
    PREFS = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / "cmf-watch" / "parcheador-ui.json"

    def cargar_prefs():
        try:
            d = json.loads(PREFS.read_text(encoding="utf-8"))
        except Exception:
            return
        if d.get("lang") in ("es", "en"):
            estado["lang"] = d["lang"]
        if d.get("tema") in TEMAS:
            estado["tema"] = d["tema"]

    def guardar_prefs():
        try:
            PREFS.parent.mkdir(parents=True, exist_ok=True)
            PREFS.write_text(json.dumps({"lang": estado["lang"], "tema": estado["tema"]}) + "\n",
                             encoding="utf-8")
        except Exception:
            pass

    cargar_prefs()
    datos = {"cfg": cfg, "blob_info": None}
    widgets = {"canvas": None, "txt": None, "estado": None, "dot": None, "dot_id": None,
               "count": None, "info": None, "b_gen": None, "b_ver": None,
               "v_in": None, "v_out": None, "vars_feat": {}, "root": None}

    root = tk.Tk()
    root.geometry("1000x900")
    root.minsize(880, 760)
    widgets["root"] = root

    def t(clave, **kw):
        s = TEXTOS[estado["lang"]].get(clave, clave)
        return s.format(**kw) if kw else s

    def pal(clave):
        return TEMAS[estado["tema"]][clave]

    # ---------------- rueda del ratón (sobre cualquier hijo del listado) ----
    def _rueda(event):
        canvas = widgets.get("canvas")
        if canvas is None or not canvas.winfo_exists():
            return
        px, py = root.winfo_pointerxy()
        cx, cy = canvas.winfo_rootx(), canvas.winfo_rooty()
        if not (cx <= px < cx + canvas.winfo_width() and cy <= py < cy + canvas.winfo_height()):
            return
        num = getattr(event, "num", None)
        if num == 4:
            d = -1
        elif num == 5:
            d = 1
        else:
            d = -1 if getattr(event, "delta", 0) > 0 else 1
        canvas.yview_scroll(d * 2, "units")

    root.bind_all("<Button-4>", _rueda)
    root.bind_all("<Button-5>", _rueda)
    root.bind_all("<MouseWheel>", _rueda)

    # ---------------- estado ---------------------------------------------------
    def log(msg):
        estado["log"].append(str(msg))
        txt = widgets.get("txt")
        if txt is not None and txt.winfo_exists():
            txt.configure(state="normal")
            txt.insert("end", str(msg) + "\n")
            txt.see("end")
            txt.configure(state="disabled")

    def set_estado(texto, color_clave=None):
        estado["status"] = (texto, color_clave)
        if widgets.get("estado") is not None and widgets["estado"].winfo_exists():
            widgets["estado"].configure(text=texto)
            fill = pal(color_clave) if color_clave else pal("MUTED")
            widgets["dot"].itemconfigure(widgets["dot_id"], fill=fill)

    def guardar_campos():
        if widgets.get("v_in") is not None:
            estado["in"] = widgets["v_in"].get()
        if widgets.get("v_out") is not None:
            estado["out"] = widgets["v_out"].get()

    # ---------------- acciones -------------------------------------------------
    def revisar_entrada():
        ruta = estado["in"].strip()
        if not ruta:
            if widgets.get("info"):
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
                if widgets.get("info"):
                    widgets["info"].configure(text=t("img_invalid"))
                log(t("f_invalid") + str(exc))
                return
        set_estado(t("img_ok", v=info["version"], b=info["board"], n=info["bytes"],
                     s=info["sha256"][:16]), "OK")
        if widgets.get("info"):
            widgets["info"].configure(
                text=f"{info['version']} · build {info['build']} · {info['board']} · "
                     f"{info['bytes']:,} B · sha256 {info['sha256'][:16]}…")

    def elegir_entrada():
        p = filedialog.askopenfilename(
            title=t("s1"),
            filetypes=[("AOTA image", "*.bin"), ("All", "*")],
            initialdir=str(IMAGEN_OFICIAL.parent),
        )
        if p:
            estado["in"] = p
            if widgets.get("v_in"):
                widgets["v_in"].set(p)
            if estado["out_auto"] or not estado["out"]:
                estado["out"] = str(Path(p).with_name(Path(p).stem + "_parcheada.bin"))
                if widgets.get("v_out"):
                    widgets["v_out"].set(estado["out"])
            revisar_entrada()

    def elegir_salida():
        p = filedialog.asksaveasfilename(title=t("s3"), defaultextension=".bin",
                                         filetypes=[("AOTA image", "*.bin")])
        if p:
            estado["out"] = p
            estado["out_auto"] = False
            if widgets.get("v_out"):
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

    def marcar(valor):
        estado["sel"] = {f["id"] for f in feats} if valor else set()
        for fid, var in widgets.get("vars_feat", {}).items():
            var.set(fid in estado["sel"])
        actualizar_contador()

    def run_bg(work, done, busy_key="working"):
        if estado["busy"]:
            return
        estado["busy"] = True
        if widgets.get("b_gen"):
            widgets["b_gen"].configure(state="disabled")
        if widgets.get("b_ver"):
            widgets["b_ver"].configure(state="disabled")
        set_estado(t(busy_key), "ACCENT")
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
            if widgets.get("b_gen"):
                widgets["b_gen"].configure(state="normal")
            if widgets.get("b_ver"):
                widgets["b_ver"].configure(state="normal")
            if "err" in res:
                set_estado(t("error"), "ACCENT")
                log(t("log_error") + str(res["err"]))
                messagebox.showerror(t("title_window"), str(res["err"]))
            else:
                done(res.get("ok"))

        root.after(120, poll)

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
            if widgets.get("v_out"):
                widgets["v_out"].set(ruta_out)
        ids = [f["id"] for f in feats if f["id"] in estado["sel"]]
        if not ids:
            messagebox.showinfo(t("title_window"), t("i_none_marked"))
            return
        log("—" * 60)
        log(t("log_generating") + ", ".join(ids))
        res_holder = {}

        def work():
            res_holder.update(generar(ruta_in, ruta_out, ids, log=log))
            return res_holder

        def done(res):
            set_estado(t("done", n=res["bytes"], s=res["sha256"][:16]), "OK")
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

    # ---------------- construcción de la interfaz --------------------------------
    def construir():
        for w in root.winfo_children():
            w.destroy()
        widgets["canvas"] = None
        widgets["txt"] = None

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
        style.map("TCheckbutton",
                  background=[("active", CARD)],
                  foreground=[("disabled", MUTED)])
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
        root.option_add("*TCombobox*Listbox.background", HEADER)
        root.option_add("*TCombobox*Listbox.foreground", HEADER_FG)
        root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
        root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")

        def flat_button(parent, text, command, primary=False, small=False):
            padx_, pady_ = (10, 4) if small else (16, 9)
            f = (FONT, 9, "bold") if small else (FONT, 10, "bold")
            b = tk.Button(parent, text=text, command=command, font=f, relief="flat", bd=0,
                          padx=padx_, pady=pady_, cursor="hand2",
                          bg=ACCENT if primary else BTN_BG,
                          fg="#ffffff" if primary else INK,
                          activebackground=ACCENT_DARK if primary else BTN_ACTIVE,
                          activeforeground="#ffffff" if primary else INK,
                          disabledforeground=MUTED,
                          highlightthickness=0)
            if not primary:
                b.configure(highlightthickness=1, highlightbackground=BORDER)
            return b

        def card(parent, num, title, hint=None, expand=False):
            wrap = tk.Frame(parent, bg=CARD, highlightthickness=1, highlightbackground=BORDER)
            wrap.pack(fill="both" if expand else "x", expand=expand, pady=(0, 12))
            head = tk.Frame(wrap, bg=CARD)
            head.pack(fill="x", padx=16, pady=(12, 8))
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
        hinner.pack(fill="x", padx=22, pady=14)
        logo = tk.Canvas(hinner, width=42, height=42, bg=HEADER, highlightthickness=0)
        logo.pack(side="left", padx=(0, 12))
        logo.create_rectangle(3, 3, 39, 39, fill=ACCENT, outline="")
        logo.create_text(21, 21, text="CMF", fill="#ffffff", font=(FONT, 9, "bold"))
        htext = tk.Frame(hinner, bg=HEADER)
        htext.pack(side="left", fill="x", expand=True)
        tk.Label(htext, text=t("title_window"), bg=HEADER, fg=HEADER_FG,
                 font=(FONT, 18, "bold")).pack(anchor="w")
        tk.Label(htext, text=t("sub"), bg=HEADER, fg=HEADER_MUTED, font=(FONT, 9),
                 wraplength=560, justify="left").pack(anchor="w")

        hctl = tk.Frame(hinner, bg=HEADER)
        hctl.pack(side="right")
        ids = ["Español", "English"]
        v_lang = tk.StringVar(value=ids[0] if estado["lang"] == "es" else ids[1])
        lang_cb = ttk.Combobox(hctl, textvariable=v_lang, values=ids, state="readonly",
                               width=9, font=(FONT, 9), style="Header.TCombobox")
        lang_cb.pack(side="left", padx=(0, 8))
        lang_cb.bind("<<ComboboxSelected>>", lambda e: cambiar_idioma(v_lang.get()))
        tema_btn = tk.Canvas(hctl, width=36, height=30, bg="#22252c", highlightthickness=0,
                             cursor="hand2")
        if estado["tema"] == "oscuro":
            # sol: círculo + rayos
            tema_btn.create_oval(12, 9, 24, 21, fill="#ffd166", outline="")
            for (x1, y1, x2, y2) in ((18, 3, 18, 7), (18, 23, 18, 27), (8, 15, 12, 15),
                                     (24, 15, 28, 15), (11, 8, 13, 10), (23, 20, 25, 22),
                                     (23, 10, 25, 8), (11, 22, 13, 20)):
                tema_btn.create_line(x1, y1, x2, y2, fill="#ffd166", width=2)
        else:
            # luna: círculo recortado
            tema_btn.create_oval(9, 6, 25, 22, fill="#ffffff", outline="")
            tema_btn.create_oval(14, 4, 30, 20, fill="#22252c", outline="")
        tema_btn.bind("<Button-1>", lambda e: cambiar_tema())
        tema_btn.pack(side="left", ipady=6)

        def _tip(ev):
            tl = tk.Toplevel(root)
            tl.wm_overrideredirect(True)
            tl.wm_geometry(f"+{ev.x_root + 10}+{ev.y_root + 12}")
            tk.Label(tl, text=t("theme_tip"), bg="#22252c", fg="#ffffff", font=(FONT, 8),
                     padx=6, pady=2).pack()
            tema_btn._tip = tl

        def _untip(_ev):
            tl = getattr(tema_btn, "_tip", None)
            if tl is not None:
                tl.destroy()
                tema_btn._tip = None

        tema_btn.bind("<Enter>", _tip)
        tema_btn.bind("<Leave>", _untip)

        outer = tk.Frame(root, bg=BG)
        outer.pack(fill="both", expand=True, padx=22, pady=14)

        # ---- 1. imagen -------------------------------------------------------------
        b1 = card(outer, 1, t("s1"), t("h1"))
        row = tk.Frame(b1, bg=CARD)
        row.pack(fill="x")
        v_in = tk.StringVar(value=estado["in"])
        widgets["v_in"] = v_in
        ttk.Entry(row, textvariable=v_in, font=(FONT, 10)).pack(side="left", fill="x", expand=True)
        flat_button(row, t("browse"), elegir_entrada).pack(side="left", padx=(8, 0))
        info_lbl = tk.Label(b1, text=t("no_image"), bg=CARD, fg=MUTED, font=(FONT, 9))
        info_lbl.pack(anchor="w", pady=(8, 0))
        widgets["info"] = info_lbl

        # ---- 2. funciones ------------------------------------------------------------
        b2 = card(outer, 2, t("s2"), t("h2"), expand=True)
        tb = tk.Frame(b2, bg=CARD)
        tb.pack(fill="x", pady=(0, 6))
        flat_button(tb, t("mark_all"), lambda: marcar(True), small=True).pack(side="left")
        flat_button(tb, t("unmark_all"), lambda: marcar(False), small=True).pack(side="left", padx=(6, 0))
        count_lbl = tk.Label(tb, text="", bg=CARD, fg=MUTED, font=(FONT, 9))
        count_lbl.pack(side="right")
        widgets["count"] = count_lbl

        list_wrap = tk.Frame(b2, bg=CARD)
        list_wrap.pack(fill="both", expand=True)
        canvas = tk.Canvas(list_wrap, highlightthickness=0, background=CARD, height=220)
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
        for feat in feats:
            fid = feat["id"]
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

        # ---- 3. salida ------------------------------------------------------------------
        b3 = card(outer, 3, t("s3"))
        row3 = tk.Frame(b3, bg=CARD)
        row3.pack(fill="x")
        v_out = tk.StringVar(value=estado["out"])
        widgets["v_out"] = v_out
        e_out = ttk.Entry(row3, textvariable=v_out, font=(FONT, 10))
        e_out.pack(side="left", fill="x", expand=True)
        e_out.bind("<Key>", lambda e: estado.update(out_auto=False))
        flat_button(row3, t("browse"), elegir_salida).pack(side="left", padx=(8, 0))

        # ---- acciones ---------------------------------------------------------------------
        fb = tk.Frame(outer, bg=BG)
        fb.pack(fill="x", pady=(0, 8))
        b_gen = flat_button(fb, t("gen"), generar_click, primary=True)
        b_gen.pack(side="left")
        b_ver = flat_button(fb, t("verify"), verificar_click)
        b_ver.pack(side="left", padx=(10, 0))
        widgets["b_gen"], widgets["b_ver"] = b_gen, b_ver

        # ---- estado ------------------------------------------------------------------------
        sb = tk.Frame(outer, bg=BG)
        sb.pack(fill="x", pady=(0, 8))
        dot = tk.Canvas(sb, width=12, height=12, bg=BG, highlightthickness=0)
        dot.pack(side="left", padx=(2, 6))
        dot_id = dot.create_oval(1, 1, 11, 11, fill=MUTED, outline="")
        estado_lbl = tk.Label(sb, text=t("ready"), bg=BG, fg=INK, font=(FONT, 10, "bold"))
        estado_lbl.pack(side="left")
        widgets["dot"], widgets["dot_id"], widgets["estado"] = dot, dot_id, estado_lbl

        # ---- 4. mensajes ---------------------------------------------------------------------
        b4 = card(outer, 4, t("s4"), expand=True)
        log_frame = tk.Frame(b4, bg=CARD)
        log_frame.pack(fill="both", expand=True)
        txt = tk.Text(log_frame, height=6, wrap="word", state="disabled",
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

        pie = tk.Frame(outer, bg=BG)
        pie.pack(fill="x", pady=(2, 0))
        tk.Label(pie, text=t("help"), bg=BG, fg=MUTED, font=(FONT, 8)).pack(anchor="w")
        repo_lbl = tk.Label(pie, text=t("repo"), bg=BG, fg=ACCENT, font=(FONT, 9, "underline"),
                            cursor="hand2")
        repo_lbl.pack(anchor="w", pady=(4, 0))
        repo_lbl.bind("<Button-1>", lambda e: webbrowser.open(REPO_URL))

        actualizar_contador()
        if estado["status"]:
            set_estado(*estado["status"])
        if estado["in"]:
            root.after(80, revisar_entrada)

    construir()
    root.mainloop()


def main():
    if "--version" in sys.argv:
        print("CMF Watch 3 Pro Tools (GUI) — ", HERE)
        return
    lanzar_gui()


if __name__ == "__main__":
    main()
