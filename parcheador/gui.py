#!/usr/bin/env python3
"""Interfaz gráfica (Tkinter) del Parcheador CMF Watch 3 Pro.

Uso:
    python3 gui.py

Todo el trabajo lo hace parcheador.py (mismo directorio): esta ventana solo
elige la imagen oficial, marca las funciones a quitar, genera la imagen
parcheada y verifica imágenes. No usa BLE ni toca el reloj.
"""
import hashlib
import sys
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import parcheador as P  # noqa: E402

TITULO = "Parcheador CMF Watch 3 Pro"
SUBTITULO = "Firmware oficial 1.0.1.77 · board jx402_08 · genera la imagen parcheada; no flashea el reloj"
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
# Interfaz Tk
# ----------------------------------------------------------------------------
def lanzar_gui():
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    cfg = cargar_cfg()
    feats = cfg["features"]

    # Paleta (inspirada en CMF / Nothing: negro, gris y rojo acento)
    BG = "#f2f3f5"
    CARD = "#ffffff"
    INK = "#14161a"
    MUTED = "#4b5563"
    BORDER = "#e3e5e9"
    ACCENT = "#e0002a"
    ACCENT_DARK = "#b00122"
    OK = "#0f9d58"
    CONSOLE_BG = "#14161a"
    CONSOLE_FG = "#d7dae0"
    FONT = "Cantarell"

    root = tk.Tk()
    root.title(TITULO)
    root.geometry("1000x820")
    root.minsize(880, 700)
    root.configure(background=BG)

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass
    style.configure("TFrame", background=BG)
    style.configure("Card.TFrame", background=CARD)
    style.configure("TLabel", background=CARD, foreground=INK, font=(FONT, 10))
    style.configure("Muted.TLabel", background=CARD, foreground=MUTED, font=(FONT, 9))
    style.configure("Step.TLabel", background=CARD, foreground=MUTED, font=(FONT, 10, "bold"))
    style.configure("H2.TLabel", background=CARD, foreground=INK, font=(FONT, 12, "bold"))
    style.configure("TCheckbutton", background=CARD, foreground=INK, font=(FONT, 10))
    style.map("TCheckbutton", background=[("active", CARD)])
    style.configure("TEntry", fieldbackground="#ffffff", bordercolor=BORDER, lightcolor=BORDER,
                    darkcolor=BORDER, padding=6, font=(FONT, 10))
    style.configure("Ghost.TButton", font=(FONT, 10), padding=(12, 6), background="#ffffff",
                    foreground=INK, bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER)
    style.map("Ghost.TButton", background=[("active", "#f0f1f3")])

    def flat_button(parent, text, command, primary=False, small=False):
        pad = (10, 4) if small else (16, 9)
        f = (FONT, 9, "bold") if small else (FONT, 10, "bold")
        b = tk.Button(parent, text=text, command=command, font=f, relief="flat", bd=0,
                      padx=pad[0], pady=pad[1], cursor="hand2",
                      bg=ACCENT if primary else "#ffffff",
                      fg="#ffffff" if primary else INK,
                      activebackground=ACCENT_DARK if primary else "#e9eaec",
                      activeforeground="#ffffff" if primary else INK,
                      highlightthickness=0)
        if not primary:
            b.configure(highlightthickness=1, highlightbackground=BORDER)
        return b

    def card(parent, num, title, hint=None, expand=False):
        wrap = tk.Frame(parent, bg=CARD, highlightthickness=1, highlightbackground=BORDER)
        wrap.pack(fill="both" if expand else "x", expand=expand, pady=(0, 12))
        head = ttk.Frame(wrap, style="Card.TFrame")
        head.pack(fill="x", padx=16, pady=(12, 8))
        badge = tk.Label(head, text=str(num), bg=ACCENT, fg="#ffffff",
                         font=(FONT, 9, "bold"), width=2, pady=1)
        badge.pack(side="left", padx=(0, 10))
        ttk.Label(head, text=title, style="H2.TLabel").pack(side="left")
        if hint:
            ttk.Label(head, text=hint, style="Muted.TLabel").pack(side="left", padx=(10, 0))
        body = ttk.Frame(wrap, style="Card.TFrame")
        body.pack(fill="both", expand=expand, padx=16, pady=(0, 14))
        return body

    # ---- cabecera (banda oscura) -------------------------------------------
    header = tk.Frame(root, bg="#101216")
    header.pack(fill="x")
    hinner = tk.Frame(header, bg="#101216")
    hinner.pack(fill="x", padx=22, pady=16)
    logo = tk.Canvas(hinner, width=40, height=40, bg="#101216", highlightthickness=0)
    logo.pack(side="left", padx=(0, 12))
    logo.create_rectangle(4, 4, 36, 36, fill=ACCENT, outline="")
    logo.create_text(20, 20, text="CMF", fill="#ffffff", font=(FONT, 10, "bold"))
    htext = tk.Frame(hinner, bg="#101216")
    htext.pack(side="left", fill="x", expand=True)
    tk.Label(htext, text=TITULO, bg="#101216", fg="#ffffff", font=(FONT, 19, "bold")).pack(anchor="w")
    tk.Label(htext, text=SUBTITULO, bg="#101216", fg="#9aa1ad", font=(FONT, 9)).pack(anchor="w")

    outer = tk.Frame(root, bg=BG)
    outer.pack(fill="both", expand=True, padx=22, pady=16)

    datos = {"cfg": cfg, "blob_info": None, "out_auto": True, "ocupado": False}

    # ---- 1. imagen de entrada ------------------------------------------------
    b1 = card(outer, 1, "Imagen oficial de entrada", "El .bin original de Nothing (no se modifica)")
    row = ttk.Frame(b1, style="Card.TFrame")
    row.pack(fill="x")
    v_in = tk.StringVar()
    e_in = ttk.Entry(row, textvariable=v_in, font=(FONT, 10))
    e_in.pack(side="left", fill="x", expand=True)

    def elegir_entrada():
        p = filedialog.askopenfilename(
            title="Elige la imagen oficial del firmware",
            filetypes=[("Imagen AOTA", "*.bin"), ("Todos", "*")],
            initialdir=str(IMAGEN_OFICIAL.parent),
        )
        if p:
            v_in.set(p)
            if datos["out_auto"]:
                v_out.set(str(Path(p).with_name(Path(p).stem + "_parcheada.bin")))
            revisar_entrada()

    flat_button(row, "Examinar…", elegir_entrada).pack(side="left", padx=(8, 0))
    info_lbl = ttk.Label(b1, text="Sin imagen seleccionada.", style="Muted.TLabel")
    info_lbl.pack(anchor="w", pady=(8, 0))

    # ---- 2. funciones a quitar ----------------------------------------------
    b2 = card(outer, 2, "Funciones a quitar", "Marca lo que quieras desactivar del firmware", expand=True)
    tb = ttk.Frame(b2, style="Card.TFrame")
    tb.pack(fill="x", pady=(0, 8))
    count_lbl = ttk.Label(tb, text="", style="Muted.TLabel")
    count_lbl.pack(side="right")

    list_wrap = tk.Frame(b2, bg=CARD)
    list_wrap.pack(fill="both", expand=True)
    canvas = tk.Canvas(list_wrap, highlightthickness=0, background=CARD, height=230)
    sbar = ttk.Scrollbar(list_wrap, orient="vertical", command=canvas.yview)
    inner = ttk.Frame(canvas, style="Card.TFrame", padding=(2, 2))
    inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
    win = canvas.create_window((0, 0), window=inner, anchor="nw")
    canvas.bind("<Configure>", lambda e: canvas.itemconfig(win, width=e.width))
    canvas.configure(yscrollcommand=sbar.set)
    canvas.pack(side="left", fill="both", expand=True)
    sbar.pack(side="right", fill="y")
    canvas.bind("<Button-4>", lambda e: canvas.yview_scroll(-1, "units"))
    canvas.bind("<Button-5>", lambda e: canvas.yview_scroll(1, "units"))

    vars_feat = {}
    for feat in feats:
        fid = feat["id"]
        var = tk.BooleanVar(value=(fid == "mygoals"))
        vars_feat[fid] = var
        fila = tk.Frame(inner, bg=CARD, highlightthickness=0)
        fila.pack(fill="x", pady=1)
        cb = ttk.Checkbutton(fila, text=feat.get("title", fid), variable=var,
                             command=lambda: actualizar_contador())
        cb.pack(anchor="w")
        detalle = fid
        if feat.get("confidence"):
            detalle += f"  · confianza {feat['confidence']}"
        if feat.get("probado"):
            detalle += "  · arranque probado, efecto no comprobado"
        ttk.Label(fila, text="     " + feat.get("description", detalle), style="Muted.TLabel",
                  wraplength=800).pack(anchor="w")
        ttk.Label(fila, text="     id: " + fid, style="Muted.TLabel").pack(anchor="w")

    def actualizar_contador():
        n = sum(1 for v in vars_feat.values() if v.get())
        count_lbl.configure(text=f"{n} seleccionada{'s' if n != 1 else ''}")

    def marcar(valor):
        for v in vars_feat.values():
            v.set(valor)
        actualizar_contador()

    flat_button(tb, "Marcar todas", lambda: marcar(True), small=True).pack(side="left")
    flat_button(tb, "Quitar marcas", lambda: marcar(False), small=True).pack(side="left", padx=(6, 0))

    # ---- 3. salida ------------------------------------------------------------
    b3 = card(outer, 3, "Guardar imagen parcheada como")
    row3 = ttk.Frame(b3, style="Card.TFrame")
    row3.pack(fill="x")
    v_out = tk.StringVar()
    e_out = ttk.Entry(row3, textvariable=v_out, font=(FONT, 10))
    e_out.pack(side="left", fill="x", expand=True)
    e_out.bind("<Key>", lambda e: datos.update(out_auto=False))

    def elegir_salida():
        p = filedialog.asksaveasfilename(title="Guardar imagen parcheada", defaultextension=".bin",
                                         filetypes=[("Imagen AOTA", "*.bin")])
        if p:
            v_out.set(p)
            datos["out_auto"] = False

    flat_button(row3, "Examinar…", elegir_salida).pack(side="left", padx=(8, 0))

    # ---- acciones ---------------------------------------------------------------
    fb = ttk.Frame(outer, style="TFrame")
    fb.pack(fill="x", pady=(0, 10))
    b_gen = flat_button(fb, "Generar imagen parcheada", lambda: generar_click(), primary=True)
    b_gen.pack(side="left")
    b_ver = flat_button(fb, "Verificar una imagen…", lambda: verificar_click())
    b_ver.pack(side="left", padx=(10, 0))

    # ---- estado -----------------------------------------------------------------
    sb = ttk.Frame(outer, style="TFrame")
    sb.pack(fill="x", pady=(0, 10))
    dot = tk.Canvas(sb, width=12, height=12, bg=BG, highlightthickness=0)
    dot.pack(side="left", padx=(2, 6))
    dot_id = dot.create_oval(1, 1, 11, 11, fill=MUTED, outline="")
    estado = tk.Label(sb, text="Listo.", bg=BG, fg=INK, font=(FONT, 10, "bold"))
    estado.pack(side="left")

    # ---- mensajes ---------------------------------------------------------------
    b4 = card(outer, 4, "Mensajes", expand=True)
    log_frame = tk.Frame(b4, bg=CARD)
    log_frame.pack(fill="both", expand=True)
    txt = tk.Text(log_frame, height=9, wrap="word", state="disabled",
                  font=("Monospace", 9), relief="flat", background=CONSOLE_BG, foreground=CONSOLE_FG,
                  insertbackground=CONSOLE_FG, padx=10, pady=8)
    sb2 = ttk.Scrollbar(log_frame, orient="vertical", command=txt.yview)
    txt.configure(yscrollcommand=sb2.set)
    txt.pack(side="left", fill="both", expand=True)
    sb2.pack(side="right", fill="y")

    def log(msg):
        txt.configure(state="normal")
        txt.insert("end", str(msg) + "\n")
        txt.see("end")
        txt.configure(state="disabled")

    def set_estado(texto, color=None):
        estado.configure(text=texto)
        dot.itemconfigure(dot_id, fill=color or MUTED)

    def run_bg(work, done, busy_text="Trabajando…"):
        if datos["ocupado"]:
            return
        datos["ocupado"] = True
        b_gen.configure(state="disabled")
        b_ver.configure(state="disabled")
        set_estado(busy_text, ACCENT)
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
            datos["ocupado"] = False
            b_gen.configure(state="normal")
            b_ver.configure(state="normal")
            if "err" in res:
                set_estado("Error.", ACCENT)
                log("ERROR: " + str(res["err"]))
                messagebox.showerror(TITULO, str(res["err"]))
            else:
                done(res.get("ok"))

        root.after(120, poll)

    def revisar_entrada():
        ruta = v_in.get().strip()
        if not ruta:
            return
        try:
            info = inspeccionar(ruta, datos["cfg"])
            datos["blob_info"] = info
            set_estado(f"Imagen OK: firmware {info['version']} · board {info['board']} · "
                       f"{info['bytes']:,} B · sha256 {info['sha256'][:16]}…", OK)
            info_lbl.configure(text=f"{info['version']} · build {info['build']} · {info['board']} · "
                                    f"{info['bytes']:,} B · sha256 {info['sha256'][:16]}…")
        except Exception as exc:  # noqa: BLE001
            datos["blob_info"] = None
            set_estado("La imagen no es válida (ver mensajes).", ACCENT)
            info_lbl.configure(text="Imagen no válida.")
            log("Imagen de entrada no válida: " + str(exc))

    def generar_click():
        ruta_in = v_in.get().strip()
        ruta_out = v_out.get().strip()
        if not ruta_in:
            messagebox.showwarning(TITULO, "Elige primero la imagen oficial de entrada.")
            return
        if not Path(ruta_in).is_file():
            messagebox.showwarning(TITULO, "La imagen de entrada no existe.")
            return
        if not ruta_out:
            ruta_out = str(Path(ruta_in).with_name(Path(ruta_in).stem + "_parcheada.bin"))
            v_out.set(ruta_out)
        ids = [fid for fid, var in vars_feat.items() if var.get()]
        if not ids:
            messagebox.showinfo(TITULO, "No hay ninguna función marcada para quitar.")
            return
        log("—" * 60)
        log("Generando imagen parcheada · quitar: " + ", ".join(ids))
        res_holder = {}

        def work():
            res_holder.update(generar(ruta_in, ruta_out, ids, log=log))
            return res_holder

        def done(res):
            set_estado(f"Hecho: {res['bytes']:,} B · sha256 {res['sha256'][:16]}…", OK)
            messagebox.showinfo(TITULO, "Imagen parcheada generada:\n\n" + res["out"] +
                                "\n\nSHA-256: " + res["sha256"])

        run_bg(work, done, "Generando imagen parcheada…")

    def verificar_click():
        p = filedialog.askopenfilename(title="Verificar imagen AOTA", filetypes=[("Imagen AOTA", "*.bin"), ("Todos", "*")])
        if not p:
            return
        log("—" * 60)

        def work():
            return verificar(p, log=log)

        def done(chk):
            if chk["errors"]:
                set_estado("Verificación con errores (ver mensajes).", ACCENT)
                messagebox.showwarning(TITULO, "La imagen tiene errores; mira los mensajes.")
            else:
                set_estado("Verificación OK.", OK)
                messagebox.showinfo(TITULO, "Verificación correcta.")

        run_bg(work, done, "Verificando imagen…")

    # pie de ayuda
    ttk.Label(outer, text="Cómo flashear: usa el flasher de cmf-watch3pro-languages o cmf-watch-utils; "
                          "reloj en el cargador y sin tocar (~1 min).",
              background=BG, foreground=MUTED, font=(FONT, 8)).pack(anchor="w")

    actualizar_contador()

    # valores iniciales
    if IMAGEN_OFICIAL.is_file():
        v_in.set(str(IMAGEN_OFICIAL))
        v_out.set(str(IMAGEN_OFICIAL.with_name(IMAGEN_OFICIAL.stem + "_parcheada.bin")))
        root.after(100, revisar_entrada)

    root.mainloop()


def main():
    if "--version" in sys.argv:
        print("Parcheador CMF Watch 3 Pro (GUI) — ", HERE)
        return
    lanzar_gui()


if __name__ == "__main__":
    main()
