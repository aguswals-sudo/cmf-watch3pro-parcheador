#!/usr/bin/env python3
"""LEGACY: ventana Tk antigua del configurador (4 botones, sin notificaciones ni
estado). Usa la ventana principal `parcheador/gui.py` -> vista Configurador.

GUI del configurador del CMF Watch 3 Pro (Tkinter, stdlib).

Permite guardar el horario de «Activar pantalla al levantar» y aplicarlo al
reloj ahora mismo por BLE (en un hilo aparte para no congelar la ventana).
El daemon (configurador.py daemon) sigue siendo el que aplica los cambios
programados; esta ventana solo guarda el horario y lanza «apply» manual.
"""
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import configurador as C  # noqa: E402

TITULO = "Configurador CMF Watch 3 Pro"


def lanzar_gui():
    cfg = C.cargar_config()
    prog = (cfg.get("schedules") or {}).get("raise-to-wake", {})

    root = tk.Tk()
    root.title(TITULO)
    root.geometry("560x360")
    root.minsize(500, 320)

    outer = ttk.Frame(root, padding=14)
    outer.pack(fill="both", expand=True)
    ttk.Label(outer, text=TITULO, font=("Sans", 16, "bold")).pack(anchor="w")
    ttk.Label(outer, text="Ajustes del reloj por BLE (necesita el Bluetooth del móvil apagado)",
              foreground="#666666").pack(anchor="w", pady=(0, 10))

    f1 = ttk.LabelFrame(outer, text=" Reloj ", padding=8)
    f1.pack(fill="x")
    v_addr = tk.StringVar(value=cfg.get("address", ""))
    ttk.Label(f1, text="Dirección BLE:").grid(row=0, column=0, sticky="w")
    ttk.Entry(f1, textvariable=v_addr, width=24).grid(row=0, column=1, sticky="w", padx=6)

    f2 = ttk.LabelFrame(outer, text=" Activar pantalla al levantar (Raise to wake) ", padding=8)
    f2.pack(fill="x", pady=(10, 0))
    v_on = tk.StringVar(value=prog.get("on", "07:00"))
    v_off = tk.StringVar(value=prog.get("off", "23:00"))
    ttk.Label(f2, text="Encender (HH:MM):").grid(row=0, column=0, sticky="w")
    ttk.Entry(f2, textvariable=v_on, width=8).grid(row=0, column=1, padx=6)
    ttk.Label(f2, text="Apagar (HH:MM):").grid(row=0, column=2, sticky="w")
    ttk.Entry(f2, textvariable=v_off, width=8).grid(row=0, column=3, padx=6)

    v_log = tk.StringVar(value="")
    lbl = ttk.Label(outer, textvariable=v_log, wraplength=500, justify="left")
    lbl.pack(anchor="w", pady=8)

    def guardar():
        try:
            on = C.formatea_hora(C.parse_hora(v_on.get().strip()))
            off = C.formatea_hora(C.parse_hora(v_off.get().strip()))
            if C.parse_hora(on) == C.parse_hora(off):
                raise ValueError("las horas no pueden ser iguales")
            c = C.cargar_config()
            c.setdefault("schedules", {})["raise-to-wake"] = {"on": on, "off": off}
            c["ajuste"] = "raise-to-wake"
            if v_addr.get().strip():
                c["address"] = v_addr.get().strip()
            ruta = C.guardar_config(c)
            v_log.set(f"Guardado en {ruta}: on {on} / off {off}")
        except Exception as exc:  # noqa: BLE001 - mensaje en la GUI
            messagebox.showerror(TITULO, str(exc))

    def aplicar(valor=None):
        def tarea():
            try:
                c = C.cargar_config()
                if v_addr.get().strip():
                    c["address"] = v_addr.get().strip()
                if valor is None:
                    r = C.aplicar_programado(c)
                else:
                    if not c.get("address"):
                        raise ValueError("falta la dirección del reloj")
                    C.enviar_ajuste(c["address"], "raise-to-wake", valor)
                    r = valor
                v_log.set(f"Aplicado: raise-to-wake -> {r}")
            except Exception as exc:  # noqa: BLE001
                v_log.set(f"Error: {exc}")

        v_log.set("Conectando al reloj…")
        threading.Thread(target=tarea, daemon=True).start()

    bf = ttk.Frame(outer)
    bf.pack(anchor="w", pady=(4, 0))
    ttk.Button(bf, text="Guardar horario", command=guardar).pack(side="left", padx=(0, 6))
    ttk.Button(bf, text="Aplicar según horario", command=lambda: aplicar()).pack(side="left", padx=6)
    ttk.Button(bf, text="Encender ahora", command=lambda: aplicar("on")).pack(side="left", padx=6)
    ttk.Button(bf, text="Apagar ahora", command=lambda: aplicar("off")).pack(side="left", padx=6)

    root.mainloop()


if __name__ == "__main__":
    lanzar_gui()
