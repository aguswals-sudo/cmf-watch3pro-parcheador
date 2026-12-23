# Configurador del sistema del reloj (en vivo)

`configurador/configurador.py` añade al proyecto la configuración del reloj
por BLE (el parcheo de firmware sigue en `parcheador/`). Todo es stdlib salvo
la capa BLE (`tools/`, necesita `bleak` + `pycryptodome`).

## Ajustes disponibles

| id | Comando | Payload | Notas |
|---|---|---|---|
| `raise-to-wake` | `0x0062 / 0x0001` (`WAKE_ON_WRIST_RAISE`) | 1 byte `0x01` on / `0x00` off | Confirmado en reloj físico; el reloj devuelve acuse |

Ajustes nuevos: añadir a `AJUSTES` en `configurador/configurador.py` solo con
opcode y payload verificados en Gadgetbridge
(`cmfwatchpro/CmfPreferences.java`).

## GUI

The Tk assistant (`python3 parcheador/gui.py`) has a **Configurator** button in
the header with the same settings (address, on/off times, save schedule, apply
now) so you don't need the separate `configurador/gui.py` window.

## Uso

La config vive en `~/.config/cmf-watch/config.json`.

```bash
# ver el catálogo
python3 configurador/configurador.py list

# mandar un ajuste ahora (el reloj debe estar libre: Bluetooth del móvil apagado)
python3 configurador/configurador.py set raise-to-wake off --address AA:BB:CC:DD:EE:FF

# guardar horario (on a las 07:00, off a las 23:00)
python3 configurador/configurador.py schedule set --on 07:00 --off 23:00 --address AA:BB:CC:DD:EE:FF
python3 configurador/configurador.py schedule show

# aplicar lo que toque ahora según el horario
python3 configurador/configurador.py apply

# daemon: aplica ahora y en cada transición
python3 configurador/configurador.py daemon
```

Unidad de usuario de systemd de ejemplo
(`~/.config/systemd/user/cmf-configurador.service`):

```ini
[Unit]
Description=CMF Watch configurador

[Service]
ExecStart=/usr/bin/python3 %h/ruta/a/cmf-watch3pro-tools/configurador/configurador.py daemon
Restart=on-failure

[Install]
WantedBy=default.target
```

Luego `systemctl --user enable --now cmf-configurador.service`.

## Avisos

- Una sola sesión BLE: hay que apagar el Bluetooth del móvil (o alejarlo)
  cuando se manda un ajuste; el daemon registra el error y reintenta en la
  siguiente transición.
- Emparejar con esta herramienta cambia la authkey del reloj y deja a
  Gadgetbridge sin autenticar hasta quitarlo y volver a añadirlo (igual que en
  `docs/programar-raise-to-wake.md`).
- El horario corre en el ordenador: si está dormido o sin Bluetooth a esa
  hora, el cambio no se hace.
- En las pruebas aparecieron dos trampas más: (1) si otro equipo dejó una
  conexión BLE abierta (aunque ociosa), el reloj deja de anunciarse y no se
  encuentra — `bluetoothctl disconnect AA:BB:CC:DD:EE:FF` lo libera; (2) el
  reloj puede agotar el tiempo de la autenticación con la pantalla apagada, así
  que el horario desde un PC solo es fiable con el reloj despierto (aplica el
  ajuste sin acuse, pero primero tiene que aceptar la sesión).

## Decisión de vía de programación

La vía práctica que se entrega es **daemon en un PC con Bluetooth** (unidad
systemd), porque no requiere desarrollar app Android y funciona aunque el móvil
no esté cerca. Sus límites: el PC debe estar despierto, el reloj despierto y sin
otro cliente BLE conectado, y el móvil sin Bluetooth a esa hora. Una app Android
propia (o un parche del firmware) sería la alternativa "siempre con el móvil",
pero queda fuera de este repo.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

Ajustes del catálogo: `raise-to-wake`, `hr-monitoring`, `spo2-monitoring`,
`stress-monitoring`, `dnd`, `time-format` (24h/12h), `length-unit`
(metric/imperial), `temp-unit` (celsius/fahrenheit) y `find-watch` (puntual).
Los horarios admiten varios ajustes a la vez (el daemon aplica cada transición);
`find-watch` no se puede programar.

Ajustes extra: `standing-reminder` y `hydration-reminder` (on/off, 60 min fijos),
`systemd-unit --write` para crear la unidad de usuario, y notificaciones de
escritorio con `notify-send` cada vez que el daemon aplica una transición.

Además: `heart-alerts on --param low=50 --param high=120 --param active_high=150 --param spo2=90`
(umbrales guardados en `params`) y `alarms set --alarm 07:30 [--repeat 127]`
para escribir la lista de alarmas (registros de 40 bytes como Gadgetbridge;
sustituye todas las alarmas).

Nota: tras autenticar, el cliente envía `TIME (0xffff/0x8004)` como Gadgetbridge;
sin eso el reloj ignora en silencio ajustes y notificaciones. Al guardar un
horario desde la GUI se aplica el estado actual y se manda una notificación al
reloj con el cambio.
