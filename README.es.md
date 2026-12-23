# cmf-watch3pro-tools — asistente, parcheador de firmware y configurador del CMF Watch 3 Pro

[🇬🇧 English](README.md) | 🇪🇸 Español

**CMF Watch 3 Pro Tools** es un asistente de escritorio para el **CMF Watch 3
Pro** (firmware **1.0.1.77**, board `jx402_08`). Desde una única ventana Tkinter
puedes descargar la imagen oficial, quitar los avisos y las apps de serie que no
quieras, generar la imagen parcheada, **flashearla por Bluetooth** y activar o
programar ajustes del reloj (Raise to wake, monitorización, DND…) — sin la app
del fabricante.

Incluye un **CLI** (`parcheador/parcheador.py`), el **asistente GUI**
(`parcheador/gui.py`), un **configurador en vivo** (`configurador/`) y un
catálogo declarativo de parches (`parcheador/features.json`). Todo se verifica
y se recalcula: checksums `ACTH` de `app.bin`, `ota.xml` interno y externo,
recompresión de `TEMP.bin` y cabeceras CRC del contenedor `AOTA`.

> **Estado**: probado en un CMF Watch 3 Pro real con firmware 1.0.1.77
> (`jx402_08`): imagen parcheada generada, flasheada y verificada. Flashear es
> irreversible si algo sale mal: guarda copia de la imagen oficial y lee
> [Riesgos y recuperación](#riesgos-y-recuperación).

## Capturas

| | |
|---|---|
| ![Paso 1 — Imagen](docs/screenshots/es/paso1.png) | ![Paso 2 — Reloj](docs/screenshots/es/paso2.png) |
| **1 · Imagen** — descarga la imagen oficial o elige un archivo local (SHA-256 verificado) | **2 · Reloj** — escaneo BLE y elección del reloj a flashear |
| ![Paso 3 — Funciones](docs/screenshots/es/paso3.png) | ![Paso 4 — Generar](docs/screenshots/es/paso4.png) |
| **3 · Funciones** — presets, detalles desplegables y casillas individuales (apps del menú agrupadas) | **4 · Generar** — ruta de salida, barra de progreso, historial y comparación con la oficial |
| ![Paso 5 — Flashear](docs/screenshots/es/paso5.png) | ![Configurador](docs/screenshots/es/configurador.png) |
| **5 · Flashear** — confirmación y flasheo por BLE con progreso | **Configurador del sistema** — menú de ajustes por categorías, estado del reloj, notificaciones y horarios |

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
| `app_*` (apps del menú) | 18 casillas individuales agrupadas como **Apps del menú**: entrenador de carrera, registros de ejercicio, puntuación activa, Essential News, transcripción de grabación, reloj mundial, recordatorios, música, control de cámara, tiempo, respiración, asistente de voz, cronómetro, temporizadores, alarmas, calculadora, calendario, linterna (dinámico: la tabla de apps se reconstruye para las filas marcadas) | 1-6 |
| `sin_metas_actividad` | Las pantallas de Actividad dejan de mostrar meta (`/5000`, `/16`, `/90`) → objetivo `0` | 4 |

`sin_ai_apps` sigue disponible para el CLI como atajo de las tres apps de IA del
menú (asistente de voz, Essential News y transcripción de grabación); escribe la
misma tabla de apps, así que el parcheador se niega a combinarla con las casillas
individuales `app_*`.

Todos los parches son cambios mínimos de instrucciones (`bl` → `nop;nop`),
reordenar la tabla del menú o redirigir un dato; **no** se toca `res.bin`, ni
fuentes, ni `sdfs_k`, ni los `<version>` de `ota.xml`.

## Requisitos

- Python 3 (solo biblioteca estándar: `lzma`, `zlib`, `struct`, `json`, `tkinter`).
  Tkinter hace falta para la GUI (en Fedora/Bazzite ya viene; en Debian/Ubuntu:
  `sudo apt install python3-tk`).
- Opcional para las partes BLE (escanear y flashear en el asistente, vista
  Configurador, `tools/`): `pip install bleak pycryptodome`.
- La imagen oficial `JX402_w3pro_V1.0.1.77.bin` (SHA-256
  `cf381188eb5fe26a14047a03697e68b58785bdcd01c4baf8703d4624650c6352`). El paso 1
  la descarga (45 MB) desde el **CDN oficial de Nothing** (enlace indexado por
  [Nothing Archive](https://nothingarchive.tech) y usado por
  [cmf-watch3pro-languages](https://github.com/chrispetrou/cmf-watch3pro-languages))
  y verifica el SHA-256 automáticamente. Si el enlace del CDN falla, usa como
  respaldo el mirror comunitario
  [cmf-watch-utils](https://github.com/fmctools/cmf-watch-utils)
  (`dumps/binaries/firmware/JX402_w3pro_V1.0.1.77.bin`; AGPL-3.0, sin relación
  con Nothing). El binario es firmware propietario de Nothing y no se
  redistribuye aquí. Cambia la fuente con `CMF_FIRMWARE_URL=...` o elige un
  archivo local.

### Compatibilidad entre sistemas

- **Parcheador (CLI + GUI Tkinter)**: funciona en Linux, Windows y macOS
  (Python 3 + Tkinter; en Windows/macOS usa el Python de python.org o Homebrew,
  que incluye Tkinter).
- **Partes BLE** (`bleak` + `pycryptodome`): `pip install bleak pycryptodome`
  (Windows: `py -m pip ...`). Todo se validó en Linux/BlueZ con reloj real;
  debería funcionar en Windows (WinRT) y macOS (CoreBluetooth), pero el flasheo
  no está probado ahí.
- La limpieza con `bluetoothctl` antes de escanear/flashear es solo Linux y se
  omite automáticamente en otros sistemas; la unidad systemd también es solo
  Linux.
- La config, perfiles e historial viven en `~/.config/cmf-watch` (Linux),
  `~/Library/Application Support/cmf-watch` (macOS) y `%APPDATA%\cmf-watch`
  (Windows). `authkey.hex` se guarda junto a `tools/` y pasa al directorio de
  config si el repo no es escribible.
- Los avisos de escritorio usan `notify-send` (Linux) u `osascript` (macOS); en
  Windows se omiten.

Comprueba que la imagen es la correcta antes de usarla:

```bash
sha256sum JX402_w3pro_V1.0.1.77.bin
# debe dar: cf381188eb5fe26a14047a03697e68b58785bdcd01c4baf8703d4624650c6352
```

## Uso rápido (asistente GUI)

```bash
python3 parcheador/gui.py
```

La cabecera tiene dos vistas: **Asistente** y **Configurador**, además del
selector Español/English, modo nocturno/diurno (se recuerda en
`~/.config/cmf-watch/parcheador-ui.json`), enlace al repositorio y botón
**Actualizar** (comprueba `VERSION` en GitHub, descarga `main`, copia los
archivos sin tocar `.git`, `authkey.hex` ni `*.bin`, y reinicia la ventana).

### 1 · Imagen

![Paso 1](docs/screenshots/es/paso1.png)

Pulsa **Descargar imagen oficial (45 MB)** (fuente principal: CDN oficial de
Nothing, con respaldo en el mirror comunitario `fmctools/cmf-watch-utils`; el
SHA-256 se verifica y avisa si no coincide) o **Examinar…** para elegir un `.bin` que ya tengas. Si la imagen es
válida, la línea de estado muestra firmware, build, board, tamaño y hash.

### 2 · Reloj

![Paso 2](docs/screenshots/es/paso2.png)

Pon el reloj en el cargador, despierta la pantalla y desconecta el Bluetooth del
móvil (una sola sesión BLE a la vez), pulsa **Buscar relojes** y elige tu
`CMF Watch 3 Pro-XXXX`. Si no aparece, el asistente desconecta antes las
conexiones BlueZ ociosas al reloj emparejado.

### 3 · Funciones

![Paso 3](docs/screenshots/es/paso3.png)

Marca lo que quieras quitar. Hay presets (*Solo avisos* / *Todo* / *Nada*), cada
función tiene **Detalles** desplegables y las apps del menú están agrupadas en
**Apps del menú** con una casilla por app. Cualquier subconjunto reconstruye la
tabla de apps, los bucles y los gates al generar.

### 4 · Generar

![Paso 4](docs/screenshots/es/paso4.png)

Elige la ruta de salida (no puede sobrescribir la entrada), pulsa **Generar
imagen parcheada** y mira la barra de progreso. El resultado se compara con la
imagen oficial, las últimas cinco generaciones quedan en
`~/.config/cmf-watch/history.json` (**Repetir última**), y **Abrir carpeta** /
**Verificar una imagen…** están a un clic.

### 5 · Flashear

![Paso 5](docs/screenshots/es/paso5.png)

Solo si la imagen generada es correcta. Confirma el diálogo y la imagen se sube
por BLE (`tools/cmf_client.py`, requiere `bleak` + `pycryptodome`). El cuadro
**Mensajes** muestra las líneas `[BLE]` (MTU, versión, auth, transferencia, acuse
final `a041`). En Linux/BlueZ las notificaciones llegan dos veces; el cliente
las deduplica (si no, el reloj rechaza la imagen con `a041 = 00` y se queda en
la pantalla QR/actualización, versión `0.0.1.77`). Guarda la imagen oficial para
recuperarte si algo va mal.

> Flashear desde la GUI es opcional: `parcheador/gui.py` no toca el reloj salvo
> que pulses el botón de flashear, y el núcleo del parcheador sigue siendo solo
> stdlib.

## Uso rápido (CLI)

```bash
# 1. Ver features y su estado
python3 parcheador/parcheador.py list

# 2. Generar una imagen sin los avisos y apps que quieras
python3 parcheador/parcheador.py build \
  --image JX402_w3pro_V1.0.1.77.bin \
  --disable mygoals,sedentary_reminder,drink_reminder,hr_warning,spo2_warning,stress_warning,sport_detection,app_music \
  --out mi_watch_limpio.bin

# 3. Verificar la imagen generada
python3 parcheador/parcheador.py verify mi_watch_limpio.bin
```

`--enable` revierte los parches (vuelve a los bytes originales). `build` es
idempotente: si la imagen ya está en el estado pedido, la copia tal cual.

## Configurador en vivo (ajustes BLE y horarios)

![Configurador](docs/screenshots/es/configurador.png)

La vista **Configurador** es un menú de ajustes en tres columnas (categorías
desplegables, ajuste seleccionado y panel **Estado del reloj** con *Leer estado*)
— o `python3 configurador/configurador.py` — y cambia ajustes seguros por BLE sin
reflashear. Guardar un horario usa un único botón **Guardar y aplicar** que aplica
el estado actual y manda una **notificación al reloj** con el cambio (requiere la
sincronización `TIME` que el cliente hace ahora tras autenticar):

| Ajuste | Valores | Cmd | Programable |
|---|---|---|---|
| `raise-to-wake` | `on` / `off` | `0x0062/0x0001` | sí |
| `hr-monitoring` | `on` / `off` | `0x009b/0x0001` (tipo 1) | sí |
| `spo2-monitoring` | `on` / `off` | `0x009b/0x0001` (tipo 2) | sí |
| `stress-monitoring` | `on` / `off` | `0x009b/0x0001` (tipo 4) | sí |
| `dnd` | `on` / `off` | `0x0099/0x0001` | sí |
| `heart-alerts` | `on` / `off` + `low/high/active_high/spo2` (`--param k=v`) | `0xffff/0x9059` | — |
| `standing-reminder` | `on` / `off` (60 min) | `0x0060/0x0001` | sí |
| `hydration-reminder` | `on` / `off` (60 min) | `0x0061/0x0001` | sí |
| `time-format` | `24h` / `12h` | `0x005f/0x0001` | — |
| `length-unit` | `metric` / `imperial` | `0xffff/0x9067` | — |
| `temp-unit` | `celsius` / `fahrenheit` | `0xffff/0x9068` | — |
| `find-watch` | `ring` | `0x005d/0x0001` | — |

```bash
# togglear ahora mismo
python3 configurador/configurador.py set raise-to-wake on
# guardar un horario por ajuste (varios permitidos) y arrancar el daemon
python3 configurador/configurador.py schedule set --ajuste raise-to-wake --on 07:00 --off 23:00
python3 configurador/configurador.py daemon
# genera/instala una unidad systemd de usuario para el daemon
python3 configurador/configurador.py systemd-unit --write
# alarmas (registros de 40 bytes): sobrescribe la lista de alarmas del reloj
python3 configurador/configurador.py alarms set --alarm 07:30 --alarm 23:00
```

Los horarios viven en `~/.config/cmf-watch/config.json`. Hay ejemplo de unidad
systemd de usuario y guía completa en [docs/programar-ajustes.md](docs/programar-ajustes.md)
(Español) y [docs/configurador.md](docs/configurador.md) (inglés). El daemon
aplica todos los horarios guardados en sus transiciones; necesita el PC despierto
y el reloj anunciando (ver Limitaciones en los docs).

## Seguridad

- **El parcheador no toca el reloj**: `parcheador.py` y el paso de generar del
  asistente solo leen la imagen de entrada y escriben una nueva; nunca
  sobrescriben la entrada.
- **`expect` obligatorio**: cada parche comprueba los bytes originales; si la
  imagen no es exactamente la 1.0.1.77 descarga error y no escribe nada.
- **Verificación en cadena**: tras parchear recalcula ACTH, `ota.xml` interno y
  externo, recomprime `TEMP` y los CRC del `AOTA`; `verify` lo vuelve a
  comprobar todo.
- **Sin binarios en el repo**: no se redistribuye firmware; solo parches y
  herramientas. El `.gitignore` excluye `*.bin`.
- **Idempotente**: construir dos veces con las mismas features da el mismo
  resultado; `--enable` vuelve a los bytes originales.
- **Aviso de solapes**: dos features que escriben la misma dirección se rechazan
  con un error claro.

## Cómo funciona

Cada feature es una lista de parches `{va, expect, new}`:

- `va`: dirección virtual (base `0x10000000`; offset en `app.bin` = `va - 0x10000000`).
- `expect`: bytes que **deben** estar ahí (si no coinciden, el parche se rechaza:
  así una imagen de otra versión no se corrompe).
- `new`: bytes nuevos.

Las casillas de apps del menú son dinámicas (`"group": "apps_menu"` en
`features.json`): al generar se reconstruye la tabla de apps de 30 filas
(visibles primero, ocultas al final), se ajustan los cuatro bucles y se
reindexan los tres gates (ChatGPT, salud femenina, Essential News) con los
metadatos de `apps_menu`.

El parcheador extrae `app.bin` de `TEMP.bin` (AOTA interno comprimido), aplica
los parches, recalcula los checksums y reconstruye la imagen completa. Detalles
del formato y del método de búsqueda de parches en
[docs/quitar-avisos.md](docs/quitar-avisos.md) y
[docs/remove-alerts.md](docs/remove-alerts.md).

## ¿Cómo se encontraron los parches? (en breve)

Los avisos son cajas de diálogo (`msgbox`) del firmware. Buscando en
`app.strings` los identificadores (`GOAL_COMPLETE_MSGBOX_ID`, `SEDENTARY_MSGBOX_ID`,
`DRINK_MSGBOX_ID`, `HR_WARNING_MSGBOX_ID`, …) se localiza el código que las muestra
y se sustituye la llamada al mostrador común (`bl 0x101d6eba`) por `nop; nop`.
Las apps del menú salen de la tabla de 30×12 bytes en `0x10215788`, cuyas filas
apuntan a vistas o funciones lanzadoras.

## Riesgos y recuperación

- Un parche incorrecto puede dejar el reloj en bucle de reinicio o sin pantalla.
  **Guarda siempre la imagen oficial** para poder volver atrás.
- Si el reloj queda en la pantalla QR de actualización (versión `0.0.1.77`),
  reflashea la imagen oficial o una imagen buena; el asistente detecta `0.x.y.z`
  y usa `1.x.y.z` para la petición de flasheo.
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
│   ├── features.json   catálogo de parches (+ metadatos apps_menu)
│   └── repack.py       parsea y reconstruye AOTA/TEMP (de cmf-watch3pro-languages, AGPL)
├── configurador/
│   ├── configurador.py CLI + lógica de ajustes BLE y horarios (daemon)
│   └── gui.py          ventana Tkinter independiente del configurador (antigua)
├── tools/              helpers BLE opcionales (requieren bleak + pycryptodome)
├── docs/
│   ├── screenshots/    capturas del asistente y del configurador
│   ├── quitar-avisos.md / remove-alerts.md            guía paso a paso (ES/EN)
│   ├── programar-raise-to-wake.md / schedule-raise-to-wake.md  Raise to wake BLE (ES/EN)
│   └── programar-ajustes.md / configurador.md         configurador CLI/daemon (ES/EN)
├── tests/              tests stdlib (unittest discover -s tests)
├── LICENSE             AGPL-3.0-or-later
└── README.md / README.es.md
```
