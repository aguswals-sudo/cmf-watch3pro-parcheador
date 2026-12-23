# cmf-watch3pro-tools — parcheador y configurador del CMF Watch 3 Pro

[🇬🇧 English](README.md) | 🇪🇸 Español

Herramienta para modificar el firmware oficial **1.0.1.77** (board `jx402_08`) del
**CMF Watch 3 Pro** sin tocar Bluetooth ni el reloj: lee la imagen oficial y
escribe una nueva con los parches que elijas.

Incluye un **CLI**, una **GUI** (Tkinter) y un catálogo declarativo de parches
(`features.json`): dónde se parchea cada byte, qué debe haber antes (`expect`) y
qué se escribe (`new`). Todo se verifica y se recalcula: checksums `ACTH` de
`app.bin`, `ota.xml` interno y externo, recompresión de `TEMP.bin` y cabeceras
CRC del contenedor `AOTA`.

> **Estado**: probado en un CMF Watch 3 Pro real con firmware 1.0.1.77
> (`jx402_08`). Parchear y flashear firmware es irreversible si te equivocas:
> haz copia de la imagen oficial y lee [Riesgos](#riesgos-y-recuperación).

## Por qué

En septiembre de 2026 escribí a Nothing Support preguntando si se podían apagar
las notificaciones «My Goals» y explicando por qué me importa: con TDAH, los
popups no pedidos de «meta pendiente» varias veces al día cortan el foco que
conseguí y añaden culpa por una meta que ni me había propuesto. El soporte fue
amable y confirmó lo que temía: a diferencia de los recordatorios de agua o de
inactividad, las notificaciones de metas no tienen interruptor ni en Nothing X
ni en el reloj. Dijeron que pasarían la petición al equipo de producto. En la
1.0.1.77 seguía igual, así que en vez de esperar parcheé el firmware yo mismo.

## Qué se puede quitar

| Feature (`features.json`) | Efecto | Sitios |
|---|---|---|
| `mygoals` | Aviso **«My Goals» / meta diaria alcanzada** (pasos, distancia, calorías) | 5 |
| `sedentary_reminder` | Recordatorio de **sedentarismo** («muévete») | 2 |
| `drink_reminder` | Recordatorio de **beber agua** | 1 |
| `hr_warning` | Avisos de **frecuencia cardíaca** alta/baja | 1 |
| `spo2_warning` | Aviso de **SpO2** baja | 1 |
| `stress_warning` | Aviso de **estrés** alto | 1 |
| `sport_detection` | Aviso de **detección automática de deporte** | 2 |
| `sin_ai_apps` | Quita del menú **Asistente de voz**, **Essential News** y **transcripción de grabación** | 6 |
| `app_*` (apps del menú) | 18 casillas individuales agrupadas como **Apps del menú**: entrenador de carrera, registros de ejercicio, puntuación activa, Essential News, transcripción de grabación, reloj mundial, recordatorios, música, control de cámara, tiempo, respiración, asistente de voz, cronómetro, temporizadores, alarmas, calculadora, calendario, linterna (dinámico: la tabla de apps se reconstruye para las filas marcadas; no se combina con `sin_ai_apps`) | 1-6 |
| `sin_metas_actividad` | Las pantallas de Actividad dejan de mostrar meta (`/5000`, `/16`, `/90`) → objetivo `0` | 4 |

Todos los parches son cambios mínimos de instrucciones (`bl` → `nop;nop`),
reordenar la tabla del menú o redirigir un dato; **no** se toca `res.bin`, ni
fuentes, ni `sdfs_k`, ni los `<version>` de `ota.xml`.

## Requisitos

- Python 3 (solo biblioteca estándar: `lzma`, `zlib`, `struct`, `json`, `tkinter`).
  La GUI necesita Tkinter (en Fedora/Bazzite ya viene; en Debian/Ubuntu: `sudo apt install python3-tk`).
- Opcional para las partes en vivo/BLE (escanear y flashear en el asistente,
  vista Configurador, `tools/`): `pip install bleak pycryptodome`. El núcleo del
  parcheador sigue siendo solo stdlib.
- La imagen oficial `JX402_w3pro_V1.0.1.77.bin` (SHA-256
  `cf381188eb5fe26a14047a03697e68b58785bdcd01c4baf8703d4624650c6352`). El paso 1
  del asistente la descarga (45 MB) y verifica el SHA-256 automáticamente; también
  está en Nothing Archive o en los dumps de
  [cmf-watch-utils](https://github.com/fmctools/cmf-watch-utils)
  (`dumps/binaries/firmware/JX402_w3pro_V1.0.1.77.bin`). Ese repo es un **mirror
  comunitario no oficial** (AGPL-3.0, sin relación con Nothing); el binario es
  firmware propietario de Nothing y no se redistribuye aquí. Cambia el mirror con
  `CMF_FIRMWARE_URL=...` o elige un archivo local.
- Para **flashear** hace falta un flasher BLE aparte (ver
  [docs/quitar-avisos.md](docs/quitar-avisos.md#5-flashear)).

Comprueba que la imagen es la correcta antes de usarla:

```bash
sha256sum JX402_w3pro_V1.0.1.77.bin
# debe dar: cf381188eb5fe26a14047a03697e68b58785bdcd01c4baf8703d4624650c6352
```

## Seguridad

- **No toca el reloj**: el parcheador solo lee la imagen de entrada y escribe una
  imagen nueva; no abre BLE, ni lanza procesos, ni sobrescribe la entrada
  (`--out` no puede ser igual a `--image`).
- **`expect` obligatorio**: cada parche comprueba los bytes originales; si la
  imagen no es exactamente la 1.0.1.77 descarga error y no escribe nada.
- **Verificación en cadena**: tras parchear recalcula ACTH, `ota.xml` interno y
  externo, recomprime `TEMP` y los CRC del `AOTA`; `verify` lo vuelve a
  comprobar todo.
- **Sin binarios en el repo**: no se redistribuye firmware; solo parches y
  herramientas. El `.gitignore` excluye `*.bin`.
- **Idempotente**: construir dos veces con las mismas features da el mismo
  resultado; `--enable` vuelve a los bytes originales.

## Uso rápido (CLI)

```bash
# 1. Ver features y su estado
python3 parcheador/parcheador.py list

# 2. Generar una imagen sin los avisos que quieras
python3 parcheador/parcheador.py build \
  --image JX402_w3pro_V1.0.1.77.bin \
  --disable mygoals,sedentary_reminder,drink_reminder,hr_warning,spo2_warning,stress_warning,sport_detection \
  --out mi_watch_sin_avisos.bin

# 3. Verificar la imagen generada
python3 parcheador/parcheador.py verify mi_watch_sin_avisos.bin
```

`--enable` revierte los parches (vuelve a los bytes originales). `build` es
idempotente: si la imagen ya está en el estado pedido, la copia tal cual.

## Uso rápido (GUI)

```bash
python3 parcheador/gui.py
```

Ventana Tkinter: asistente en 5 pasos

1. **Imagen** — descarga la oficial (SHA-256 verificado) o elige un archivo.
2. **Reloj** — escaneo BLE de relojes CMF y selección del que se va a flashear.
3. **Funciones** — presets (*Solo avisos* / *Todo* / *Nada*) y detalles desplegables.
4. **Generar** — ruta de salida, barra de progreso, *Abrir carpeta*, historial de
   las últimas 5 generaciones (`~/.config/cmf-watch/history.json`, *Repetir última*)
   y comparación con la oficial (qué funciones quedan desactivadas).
5. **Flashear** — confirmación y flasheo por BLE (`tools/cmf_client.py`);
   requiere `bleak` + `pycryptodome`.

La cabecera tiene Español/English, modo nocturno/diurno (se recuerda en
`~/.config/cmf-watch/parcheador-ui.json`), la vista **Configurador** (Raise to
wake + horario por BLE) y enlace al repositorio. El núcleo del parcheador sigue
siendo solo stdlib. Para pruebas, `CMF_TOOLS_STEP=1..5` y
`CMF_TOOLS_VIEW=config` eligen el paso/vista inicial.

## Cómo funciona

Cada feature es una lista de parches `{va, expect, new}`:

- `va`: dirección virtual (base `0x10000000`; offset en `app.bin` = `va - 0x10000000`).
- `expect`: bytes que **deben** estar ahí (si no coinciden, el parche se rechaza:
  así una imagen de otra versión no se corrompe).
- `new`: bytes nuevos.

El parcheador extrae `app.bin` de `TEMP.bin` (AOTA interno comprimido), aplica
los parches, recalcula los checksums y reconstruye la imagen completa. Detalles
del formato y del método de búsqueda de parches en
[docs/quitar-avisos.md](docs/quitar-avisos.md).

No todo necesita parche de firmware: «Raise to wake» es un ajuste BLE normal
(`0x0062/0x0001`), se puede togglear y programar desde un PC con
`tools/raise_to_wake.py` — ver
[docs/programar-raise-to-wake.md](docs/programar-raise-to-wake.md).

La configuración en vivo y los horarios están en `configurador/`:
`python3 configurador/configurador.py list|set|schedule|apply|daemon` y la
ventana Tk `python3 configurador/gui.py` — ver
[docs/programar-ajustes.md](docs/programar-ajustes.md).

## ¿Cómo se encontraron los parches? (en breve)

Los avisos son cajas de diálogo (`msgbox`) del firmware. Buscando en
`app.strings` los identificadores (`GOAL_COMPLETE_MSGBOX_ID`, `SEDENTARY_MSGBOX_ID`,
`DRINK_MSGBOX_ID`, `HR_WARNING_MSGBOX_ID`, …) se localiza el código que las muestra
y se sustituye la llamada al mostrador común (`bl 0x101d6eba`) por `nop; nop`.
El detalle completo, con las direcciones, está en
[docs/quitar-avisos.md](docs/quitar-avisos.md).

## Riesgos y recuperación

- Un parche incorrecto puede dejar el reloj en bucle de reinicio o sin pantalla.
  **Guarda siempre la imagen oficial** para poder volver atrás.
- Si el reloj queda en la pantalla QR de actualización (versión `0.0.1.77`),
  reflashea la imagen oficial o una imagen buena.
- No cambies `<version>` de `ota.xml`: el reloj hace `ver_chk`/`res_chk` al
  arrancar y se queda en la pantalla de actualización.
- Los parches están verificados para **1.0.1.77**; otras versiones tienen otras
  direcciones (`expect` lo detecta y aborta el parche).

## Aviso legal

Proyecto no oficial, sin relación con Nothing Technology Ltd. («CMF by Nothing»
es marca de sus titulares). Aquí no se distribuye firmware: solo se describen
parches y se incluyen herramientas que aplican esos parches sobre la imagen que
tú mismo consigas. El fin es de interoperabilidad y estudio (reverse engineering
de firmware propio). Modificar el firmware de tu reloj puede anular la garantía
y en ningún caso está avalado por Nothing. Úsalo bajo tu responsabilidad.

## Uso de IA

Este proyecto se ha hecho con ayuda de IA: Agustín diseñó, probó y validó el trabajo (análisis del firmware, parches y flasheo en un reloj real) usando **Hermes Agent**, un asistente de IA, para escribir la mayor parte del código y la documentación. Cada parche se comprobó contra la imagen oficial y se probó en el reloj; aun así, revisa el código antes de flashear.

## Apoyo

Si esto te ha ahorrado alguna molestia, puedes invitarme a un café (100 % opcional):

[![Buy Me A Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-ffdd00?style=for-the-badge&logo=buy-me-a-coffee&logoColor=black)](https://buymeacoffee.com/awals)

## Créditos y licencia

- Licencia: **AGPL-3.0-or-later** (`LICENSE`), porque `parcheador/repack.py`
  proviene de [chrispetrou/cmf-watch3pro-languages](https://github.com/chrispetrou/cmf-watch3pro-languages)
  (AGPL-3.0), de cuyo `repo/tools` también salen las utilidades de protocolo
  documentadas allí.
- Proyectos relacionados (no incluidos aquí y sin código suyo): 
  [cmf-watch-sdk](https://github.com/cmf-tech-community/cmf-watch-sdk) (Open OS:
  stub/Loader/apps) y [cmf-watch-utils](https://github.com/fmctools/cmf-watch-utils)
  (AGPL-3.0; su `ota_client` sirvió para comparar comportamiento de flasheo).
- El formato AOTA/TEMP y el protocolo BLE están documentados en esos proyectos.

## Estructura

```
.
├── parcheador/
│   ├── parcheador.py   CLI: list / build / verify
│   ├── gui.py          asistente Tkinter + vista Configurador
│   ├── features.json   catálogo de features y parches
│   └── repack.py       parsea y reconstruye AOTA/TEMP (de cmf-watch3pro-languages, AGPL)
├── docs/
│   ├── quitar-avisos.md   guía paso a paso (avisos, búsqueda de parches, flasheo)
│   ├── programar-raise-to-wake.md  Raise to wake por BLE y cómo programarlo
│   ├── schedule-raise-to-wake.md   ídem en inglés
│   ├── programar-ajustes.md / configurador.md  configurador CLI/daemon (ES/EN)
├── tools/              helpers BLE opcionales (requieren bleak + pycryptodome)
├── configurador/
│   ├── configurador.py CLI + lógica de ajustes del reloj por BLE y horarios
│   └── gui.py          ventana Tkinter del configurador
├── tests/              tests stdlib del configurador (unittest)
├── LICENSE             AGPL-3.0-or-later
└── README.md
```
