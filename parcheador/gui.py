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
SUBTITULO = "Firmware oficial 1.0.1.77 · board jx402_08 · genera la imagen parcheada (no flashea)"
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
    "Reloj en el cargador, cerca del PC y sin tocar; ~1 min. Comprobar despu\u00e9s con cmf_test.py -> 1.0.1.77 = normal.\n"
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

    root = tk.Tk()
    root.title(TITULO)
    root.geometry("940x760")
    root.minsize(820, 640)

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass
    bg = style.lookup("TFrame", "background") or "#f2f2f2"
    style.configure("Title.TLabel", font=("Sans", 18, "bold"))
    style.configure("Sub.TLabel", foreground="#666666")
    style.configure("Section.TLabel", font=("Sans", 11, "bold"))
    style.configure("Accent.TButton", font=("Sans", 11, "bold"), padding=(14, 8))

    outer = ttk.Frame(root, padding=14)
    outer.pack(fill="both", expand=True)

    ttk.Label(outer, text=TITULO, style="Title.TLabel").pack(anchor="w")
    ttk.Label(outer, text=SUBTITULO, style="Sub.TLabel").pack(anchor="w", pady=(0, 10))

    # --- 1. imagen de entrada ------------------------------------------------
    f1 = ttk.LabelFrame(outer, text=" 1. Imagen oficial de entrada (.bin) ", padding=8)
    f1.pack(fill="x")
    v_in = tk.StringVar()
    e_in = ttk.Entry(f1, textvariable=v_in)
    e_in.pack(side="left", fill="x", expand=True)

    datos = {"cfg": cfg, "blob_info": None, "out_auto": True, "ocupado": False}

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

    ttk.Button(f1, text="Examinar…", command=elegir_entrada).pack(side="left", padx=(8, 0))

    # --- 2. funciones a quitar ----------------------------------------------
    f2 = ttk.LabelFrame(outer, text=" 2. Funciones a quitar (marca las que quieras desactivar) ", padding=8)
    f2.pack(fill="both", expand=True, pady=(10, 0))

    canvas = tk.Canvas(f2, highlightthickness=0, height=210, background=bg)
    sbar = ttk.Scrollbar(f2, orient="vertical", command=canvas.yview)
    inner = ttk.Frame(canvas, padding=(4, 2))
    inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
    win = canvas.create_window((0, 0), window=inner, anchor="nw")
    canvas.bind("<Configure>", lambda e: canvas.itemconfig(win, width=e.width))
    canvas.configure(yscrollcommand=sbar.set)
    canvas.pack(side="left", fill="both", expand=True)
    sbar.pack(side="right", fill="y")
    canvas.bind_all("<Button-4>", lambda e: canvas.yview_scroll(-1, "units"))
    canvas.bind_all("<Button-5>", lambda e: canvas.yview_scroll(1, "units"))

    vars_feat = {}
    for feat in feats:
        fid = feat["id"]
        var = tk.BooleanVar(value=(fid == "mygoals"))
        vars_feat[fid] = var
        fila = ttk.Frame(inner)
        fila.pack(fill="x", pady=2)
        cb = ttk.Checkbutton(fila, text=feat.get("title", fid), variable=var)
        cb.pack(anchor="w")
        detalle = fid
        if feat.get("confidence"):
            detalle += f"  · confianza {feat['confidence']}"
        if feat.get("probado"):
            detalle += "  · arranque probado, efecto no comprobado"
        ttk.Label(fila, text="     " + feat.get("description", detalle), style="Sub.TLabel",
                  wraplength=780).pack(anchor="w")
        ttk.Label(fila, text="     id: " + fid, style="Sub.TLabel").pack(anchor="w")

    # --- 3. salida ------------------------------------------------------------
    f3 = ttk.LabelFrame(outer, text=" 3. Guardar imagen parcheada como ", padding=8)
    f3.pack(fill="x", pady=(10, 0))
    v_out = tk.StringVar()
    e_out = ttk.Entry(f3, textvariable=v_out)
    e_out.pack(side="left", fill="x", expand=True)
    e_out.bind("<Key>", lambda e: datos.update(out_auto=False))

    def elegir_salida():
        p = filedialog.asksaveasfilename(title="Guardar imagen parcheada", defaultextension=".bin",
                                         filetypes=[("Imagen AOTA", "*.bin")])
        if p:
            v_out.set(p)
            datos["out_auto"] = False

    ttk.Button(f3, text="Examinar…", command=elegir_salida).pack(side="left", padx=(8, 0))

    # --- botones ---------------------------------------------------------------
    fb = ttk.Frame(outer)
    fb.pack(fill="x", pady=(10, 0))
    b_gen = ttk.Button(fb, text="Generar imagen parcheada", style="Accent.TButton", command=lambda: generar_click())
    b_gen.pack(side="left")
    b_ver = ttk.Button(fb, text="Verificar una imagen…", command=lambda: verificar_click())
    b_ver.pack(side="left", padx=(8, 0))

    estado = ttk.Label(outer, text="Listo.", style="Sub.TLabel")
    estado.pack(anchor="w", pady=(8, 0))

    # --- log -------------------------------------------------------------------
    f4 = ttk.LabelFrame(outer, text=" Mensajes ", padding=6)
    f4.pack(fill="both", expand=True, pady=(6, 0))
    log_frame = ttk.Frame(f4)
    log_frame.pack(fill="both", expand=True)
    txt = tk.Text(log_frame, height=10, wrap="word", state="disabled",
                  font=("Monospace", 9), relief="flat", background=bg)
    sb2 = ttk.Scrollbar(log_frame, orient="vertical", command=txt.yview)
    txt.configure(yscrollcommand=sb2.set)
    txt.pack(side="left", fill="both", expand=True)
    sb2.pack(side="right", fill="y")

    def log(msg):
        txt.configure(state="normal")
        txt.insert("end", str(msg) + "\n")
        txt.see("end")
        txt.configure(state="disabled")

    def run_bg(work, done, busy_text="Trabajando…"):
        if datos["ocupado"]:
            return
        datos["ocupado"] = True
        b_gen.configure(state="disabled")
        b_ver.configure(state="disabled")
        estado.configure(text=busy_text)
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
                estado.configure(text="Error.")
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
            estado.configure(text=f"Imagen OK: firmware {info['version']} · board {info['board']} · "
                                  f"{info['bytes']:,} B · sha256 {info['sha256'][:16]}…")
        except Exception as exc:  # noqa: BLE001
            datos["blob_info"] = None
            estado.configure(text="La imagen no es válida (ver mensajes).")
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
            estado.configure(text=f"Hecho: {res['bytes']:,} B · sha256 {res['sha256'][:16]}…")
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
            estado.configure(text="Verificación OK." if not chk["errors"] else "Verificación con errores (ver mensajes).")
            if chk["errors"]:
                messagebox.showwarning(TITULO, "La imagen tiene errores; mira los mensajes.")
            else:
                messagebox.showinfo(TITULO, "Verificación correcta.")

        run_bg(work, done, "Verificando imagen…")

    # pie de ayuda
    ttk.Label(outer, text=AYUDA_FLASH, justify="left", style="Sub.TLabel").pack(anchor="w", pady=(8, 0))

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
