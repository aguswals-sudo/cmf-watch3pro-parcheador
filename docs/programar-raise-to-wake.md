# Programar «Raise to wake» (apagar de noche, encender de mañana)

**Respuesta corta:** el ajuste es un comando BLE normal — no hace falta
parchear el firmware. El proyecto trae una herramienta opcional,
`tools/raise_to_wake.py`, que envía ese comando; se programa con cron o un
timer de systemd en una máquina Linux con Bluetooth al alcance. El firmware
del reloj **no** tiene horario (es solo un booleano), así que el parcheador no
puede añadirlo.

## El comando

Del driver `cmfwatchpro` de Gadgetbridge (AGPL, Codeberg `master`):

- `CmfCommand.WAKE_ON_WRIST_RAISE` — `cmd1 = 0x0062`, `cmd2 = 0x0001`
  (`app/src/main/java/nodomain/freeyourgadget/gadgetbridge/service/devices/cmfwatchpro/CmfCommand.java`)
- Payload: **1 byte**, `0x01` = activado, `0x00` = desactivado
  (`CmfPreferences.setDisplayOnLift`)
- Solo escritura: no hay GET para este ajuste, el reloj no informa de su
  estado actual.

Va por el canal de comandos normal de CMF (`fff2` escritura / `fff1`
notificación), con trama AES-128-CBC y authkey, igual que el resto del
protocolo.

## GUI

`python3 parcheador/gui.py` → vista **Configurador** en la cabecera permite
guardar el horario y encender/apagar sin usar la CLI.

## Uso

Requiere Python 3 con `bleak` y `pycryptodome` (`pip install bleak
pycryptodome`). El parcheador sigue siendo solo stdlib; esto solo hace falta
para la herramienta opcional.

1. En el reloj, activa **Raise to wake** a mano una vez para saber dónde está.
2. **Apaga el Bluetooth del móvil** (Nothing X / Gadgetbridge): el reloj solo
   admite una sesión BLE a la vez.
3. Desde la raíz del repo:

   ```bash
   python3 tools/raise_to_wake.py AA:BB:CC:DD:EE:FF off
   python3 tools/raise_to_wake.py AA:BB:CC:DD:EE:FF on
   ```

   El primer uso empareja (acepta el aviso en el reloj; la herramienta usa
   `AT GETSECRET`) y guarda la clave en `tools/authkey.hex` (hex, modo 0600 —
   no la compartas, está en `.gitignore`). Usa `--key-file RUTA` para
   guardarla en otro sitio.

## Programarlo

`crontab -e` en un PC Linux con Bluetooth cerca del reloj:

```cron
0 23 * * * cd /ruta/a/cmf-watch3pro-tools && PATH=$PATH:/usr/bin python3 tools/raise_to_wake.py AA:BB:CC:DD:EE:FF off
0 7  * * * cd /ruta/a/cmf-watch3pro-tools && PATH=$PATH:/usr/bin python3 tools/raise_to_wake.py AA:BB:CC:DD:EE:FF on
```

O un timer de usuario de systemd: `~/.config/systemd/user/raise-to-wake@.service`
con `ExecStart=cd %h/... && .../python3 tools/raise_to_wake.py AA:BB:CC:DD:EE:FF %i`
y dos `.timer` (`OnCalendar=*-*-* 23:00:00` / `07:00:00`).

## Avisos y dudas abiertas

- **Emparejar con la herramienta rompe el emparejamiento con otras apps**: el
  primer uso hace un emparejamiento nuevo y cambia la authkey del reloj;
  Gadgetbridge (o cualquier cliente ya emparejado) falla con error de
  autenticación hasta quitarlo y volver a añadirlo (emparejamiento nuevo).
  Al volver a usar la herramienta se re-empareja otra vez (mismo efecto). Usar
  un cliente cada vez, o re-emparejar Gadgetbridge después.

- **Confirmado en reloj físico** (fw 1.0.1.77): ON enciende la pantalla al
  levantar la muñeca, OFF no. El reloj aplica el ajuste aunque no siempre
  devuelva acuse a este cliente (Gadgetbridge sí lo recibe; el script espera
  un poco y sigue). Si se usa Gadgetbridge, el mismo ajuste está en Ajustes
  del dispositivo → Pantalla → «Activar pantalla al levantar».
- **Una sola sesión BLE**: con el móvil conectado la herramienta no llega al
  reloj. Una ejecución programada necesita el móvil fuera de alcance o con el
  Bluetooth apagado — en el día a día el reloj está junto al móvil, así que
  un horario desde el PC puede no ser práctico; en ese caso hay que enviarlo
  desde una automatización/app en el móvil con el mismo comando BLE.
- **Nothing X puede reescribir ajustes al reconectar** (como con las metas):
  comprobar si el cambio sobrevive a reconectar Nothing X; con Gadgetbridge
  en el móvil no lo pisa, y su ajuste «Display on lift» expone el mismo
  toggle a mano.
- Sin parche de firmware: el reloj no tiene programador para este ajuste; un
  parche estático solo podría fijarlo siempre on/off, no programarlo.
