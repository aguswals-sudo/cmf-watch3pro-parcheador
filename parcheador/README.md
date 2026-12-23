# parcheador — CLI y GUI

- `parcheador.py`: CLI (`list`, `build`, `verify`).
- `gui.py`: asistente Tkinter en 5 pasos (descargar imagen, reloj BLE, funciones con
  presets, generar con historial/comparación, flashear) + vista Configurador.
  Tkinter y stdlib para el parcheo; escanear/flashear/configurar requieren
  `bleak` + `pycryptodome`.
- `features.json`: catálogo de features y parches (`va`, `expect`, `new`, notas).
- `repack.py`: lectura/construcción de AOTA, TEMP (LZMA/XZ) y SDFS
  (procedente de [cmf-watch3pro-languages](https://github.com/chrispetrou/cmf-watch3pro-languages), AGPL-3.0).

## Uso

```bash
python3 parcheador.py list
python3 parcheador.py list --image IMAGEN.bin        # estado real de una imagen
python3 parcheador.py build --image IMAGEN.bin --disable mygoals,drink_reminder --out SALIDA.bin
python3 parcheador.py build --image IMAGEN.bin --enable mygoals --out SALIDA.bin
python3 parcheador.py verify SALIDA.bin [--json]
python3 gui.py
```

Opciones: `--features RUTA` (otro catálogo), `--json` (salida procesable).
`build` es idempotente; `--out` no puede ser el mismo fichero que `--image`.

Guía completa (qué avisos hay, dónde están los parches, cómo flashear):
[../docs/quitar-avisos.md](../docs/quitar-avisos.md).
