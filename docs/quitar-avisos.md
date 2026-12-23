# Cómo quitar los avisos del CMF Watch 3 Pro

[🇬🇧 English](remove-alerts.md) | 🇪🇸 Español

Guía completa para eliminar del firmware **1.0.1.77** (`jx402_08`) los avisos
emergentes del reloj (popups/msgbox) sin perder funciones: metas, sedentarismo,
agua, frecuencia cardíaca, SpO2, estrés y detección de deporte.

> Resumen: cada aviso es una llamada `bl` (4 bytes) que muestra un `msgbox`.
> Se sustituye por dos `nop` (`00bf00bf`). El resto de la lógica (medir, contar,
> decidir) queda intacta; simplemente no aparece la ventana.

---

## 1. Qué es cada aviso en el firmware

En `app.bin` (base VA `0x10000000`) los avisos son cajas de diálogo identificadas
con un número (`*_MSGBOX_ID`). Los strings están en `app.strings`, por ejemplo:

| Aviso | String / id |
|---|---|
| Meta diaria alcanzada («My Goals») | `GOAL_COMPLETE_MSGBOX_ID` = `0x126` (`send_ui.goal_ach_data`) |
| Sedentarismo | `SEDENTARY_MSGBOX_ID` = `0x125` |
| Beber agua | `DRINK_MSGBOX_ID` = `0x124` |
| FC alta/baja | `HR_WARNING_MSGBOX_ID` = `0x123` |
| SpO2 baja | `SPO2_WARNING_MSGBOX_ID` = `0x122` |
| Estrés alto | `STRESS_WARNING_MSGBOX_ID` = `0x144` |
| Detección auto de deporte | `SPORT_DETECTION_MSGBOX_ID` = `0x13b` |

Todos acaban llamando al **mostrador común de msgbox** (`0x101d6eba` en 1.0.1.77):
la función carga el id en `r0`, rellena el payload y hace `bl 0x101d6eba`.
Quitar el aviso = anular esa llamada en los sitios de cada comprobación.

## 2. Features y parches

| Feature | Qué quita | Sitios (VA) |
|---|---|---|
| `mygoals` | Aviso de meta diaria alcanzada | `0x100bdde2`, `0x100bde34`, `0x100bde82`, `0x100bdeb6`, `0x100bdeee` |
| `sedentary_reminder` | Recordatorio de sedentarismo | `0x101ad728`, `0x101adf26` |
| `drink_reminder` | Recordatorio de beber agua | `0x100e2fd6` |
| `hr_warning` | Avisos de frecuencia cardíaca | `0x100be2fa` |
| `spo2_warning` | Aviso de SpO2 baja | `0x100be684` |
| `stress_warning` | Aviso de estrés | `0x100be794` |
| `sport_detection` | Aviso de deporte detectado | `0x100de9c6`, `0x101ad98e` |

En todos, `expect` es el `bl` original (4 bytes) y `new` es `00bf00bf`
(`nop; nop`). El catálogo exacto (bytes y notas) está en `parcheador/features.json`.

Extras que no son «avisos» pero están en el catálogo:

- Apps del menú (`app_running_coach`, `app_workout_records`, `app_active_score`,
  `app_news`, `app_recording`, `app_world_clock`, `app_reminders`, `app_music`,
  `app_camera`, `app_weather`, `app_breathing`, `app_voice`, `app_stopwatch`,
  `app_timers`, `app_alarms`, `app_calculator`, `app_calendar`,
  `app_flashlight`): casillas individuales agrupadas en *Apps del menú*.
  Cualquier subconjunto reconstruye la tabla de 30 filas (visibles primero,
  ocultas al final), ajusta los bucles y reindexa los gates. Dinámico: se
  combinan entre sí pero **no con `sin_ai_apps`** (misma tabla).
- `sin_ai_apps`: oculta del menú las apps **Asistente de voz**, **Essential News**
  y **transcripción de grabación**. Reordena la tabla de 30 apps (`0x10215788`),
  mueve las filas 12 (grabación) y 20 (voz) al final, baja los bucles del menú
  (list y circle) de 30 a 28 y fuerza el bit que oculta la fila 10 (noticias).
- `sin_metas_actividad`: las pantallas de Actividad muestran objetivo `0` en vez
  de `5000/16/90`. Redirige el literal del getter de metas (`0x100dbf44`) a un
  blob de ceros (`0x102bd1a0`) y pone a 0 los tres fallbacks (`0x100dbf2a`,
  `0x100dbf34`, `0x100dbf3c`). Alternativa: la meta se puede cambiar por BLE con
  `GOALS_SET` (0x005e/0x0001) — en el WP3 el payload es de **28 bytes big-endian**:
  `>IIIIIB7B` = pasos, distancia_m, kcal, horas_activas*60, minutos_ejercicio,
  veces_de_pie, 7 flags (rangos: 2000–50000, 1000–99000, 100–5000, 6–12 h,
  30–90, 6–16).

## 3. Procedimiento con el parcheador (recomendado)

```bash
# desde la raíz del repo
python3 parcheador/parcheador.py list                    # ver features

python3 parcheador/parcheador.py build \
  --image JX402_w3pro_V1.0.1.77.bin \
  --disable mygoals,sedentary_reminder,drink_reminder,hr_warning,spo2_warning,stress_warning,sport_detection \
  --out watch_sin_avisos.bin

python3 parcheador/parcheador.py verify watch_sin_avisos.bin
```

O con interfaz gráfica:

```bash
python3 parcheador/gui.py
```

![Paso 3 - Funciones](screenshots/es/paso3.png)

El asistente va por pasos: **1 Imagen** (descargar o elegir el .bin oficial) →
**2 Reloj** (escaneo BLE opcional para elegir el dispositivo) → **3 Funciones**
(presets, detalles, marcar lo que se quita) → **4 Generar** (salida, historial,
comparación) → **5 Flashear**. El equivalente por CLI para esta guía es marcar
las funciones de avisos en el paso 3 y generar en el 4 (saltar el paso 5 si se
flashea con otra herramienta).

Qué hace `build` por dentro:

1. Descomprime el `AOTA` externo y `TEMP.bin` (bloques `LZMA` + XZ) y saca
   `app.bin` del `AOTA` interno.
2. Comprueba `expect` en cada sitio y aplica `new` (si algo no coincide, aborta).
3. Recalcula los checksums de cabecera de `app.bin` (`ACTH`: `img_chksum` en
   `+0x1C` y `hdr_chksum` en `+0x20`), el `checksum` de `fw0_sys` en el `ota.xml`
   interno, y el `file_size`/`orig_size`/`checksum` de `TEMP.bin` en el `ota.xml`
   externo.
4. Recomprime `TEMP.bin` en bloques XZ de **2 MiB, preset 6** (igual que el SDK;
   si usas bloques más pequeños el reloj acepta el flasheo pero **no aplica** la
   imagen) y reconstruye el `AOTA` (CRC de cabecera y de datos).
5. `verify` vuelve a comprobar toda la cadena.

### Requisito importante del TEMP

El `TEMP.bin` resultante debe salir ~**1.55 MB** (no ~1.68 MB). Si sale más
grande, se está recomprimiendo en bloques pequeños y el reloj lo ignora en
silencio. El generador oficial del SDK (`wp2apps ota-image --app app.bin --model wp3`)
produce exactamente el mismo formato: sirve para contrastar.

## 4. Alternativa: imagen con Open OS (stub + Loader + apps)

Si quieres además el **Open OS** de [cmf-watch-sdk](https://github.com/cmf-tech-community/cmf-watch-sdk)
(stub + Loader + apps en NAND), parte de su imagen base (`target/fw-wp3.bin`,
construida con `wp2apps firmware --model wp3`) y apila encima los parches del
parcheador:

```bash
python3 parcheador/parcheador.py build --image target/fw-wp3.bin \
  --disable mygoals,sin_ai_apps --out fw_wp3_final.bin
```

El resultado es byte a byte idéntico a
`wp2apps ota-image --app <app.bin parcheado> --model wp3`. El stub, el Loader
(slot `L`) y las apps instaladas en NAND se conservan al flashear.

## 5. Flashear

El parcheador **no** flashea. Opciones:

- Repo [cmf-watch3pro-languages](https://github.com/chrispetrou/cmf-watch3pro-languages)
  → `tools/` (`flash_with_agent.py` / `cmf_flash.py` con `cmf_client.py`).
- [cmf-watch-utils](https://github.com/fmctools/cmf-watch-utils) → `cmf_watch_utils.ota_client`
  (necesita `pair` antes: `python -m cmf_watch_utils.cmf_watch --address <MAC> pair`).

Ejemplo con `cmf-watch-utils`:

```bash
cd cmf-watch-utils
uv run --locked python -m cmf_watch_utils.cmf_watch --address <MAC> pair   # empareja y guarda la clave
uv run --locked python -m cmf_watch_utils.ota_client \
  --image ../mi_watch_sin_avisos.bin --address <MAC> --version 0100014d
```

Pasos:

1. Reloj en el cargador, cerca del PC, **Bluetooth del móvil apagado**
   (si Gadgetbridge está conectado, el reloj no anuncia). Pantalla del reloj
   encendida; no tocarlo durante la subida (`~1 min`).
2. Lanza el flasheo con la imagen generada.
   En Linux/BlueZ **cada notificación BLE llega duplicada**; si el cliente
   responde a las dos copias, el reloj rechaza la imagen (`a041 00`, se queda en
   QR / versión `0.0.1.77`). Usa un cliente con deduplicación (<0.2 s), o el
   `ota_client` de cmf-watch-utils. Véase fmctools/cmf-watch-utils#35.
3. Tras `transfer complete` (a041 = 01) el reloj verifica, instala y reinicia
   (~1 min). Comprueba con `cmf_test.py`: `1.0.1.77` = normal; `0.0.1.77` = modo
   actualización (refleshea).
4. Si se pierde la authkey de tu PC tras un emparejamiento nuevo (cambia en cada
   bind), vuelve a emparejar y continúa.

## 6. Añadir un aviso nuevo (metodología)

1. Busca el id/nombre en `app.strings` (p.ej. `grep -i MSGBOX_ID app.strings`) o
   el texto del popup.
2. Localiza las referencias al id: en el código, `movw r0, #0xNNN` seguido de
   `bl 0x101d6eba` (mostrador de msgbox).
3. Desensambla con capstone (`armdis.py`/`refs.py`, Thumb-2, base `0x10000000`)
   y confirma cada sitio: qué función lo llama y con qué condición.
4. Anota `va`, los 4 bytes originales (`expect`) y el reemplazo `new`
   (`00bf00bf` para `bl` → `nop; nop`).
5. Añade la feature a `features.json`, construye una imagen y **pruébala en el
   reloj**. Si no hace efecto, revisa que el TEMP salga ~1.55 MB.

No parchees por patrón «a ciegas»: si `expect` no coincide, la imagen es de otra
versión.

## 7. Comprobaciones y errores típicos

- **La versión no prueba el parche**: `1.0.1.77` sale igual con stock que con
  imagen parcheada. Comprueba el efecto visible (avisos, menú).
- `finish ack error: 00` → el reloj rechazó la imagen (casi siempre notificaciones
  duplicadas o interrupción). Espera 20 s y mira la versión; si está en
  `0.0.1.77`, reflashea.
- El reloj no aparece en el escaneo → pantalla apagada, QR de emparejamiento, o
  conectado al móvil. Gira la pantalla / apaga BT del móvil / `bluetoothctl power off/on`.
- Imagen generada pero sin efecto → revisa el tamaño del `TEMP.bin` (debe ser
  ~1.55 MB) y rebuild con XZ 2 MiB; o genera con `wp2apps ota-image`.
- `ota.xml` `<version>`: no lo toques nunca.
