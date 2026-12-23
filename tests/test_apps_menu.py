"""Tests stdlib de las apps del menú (parches dinámicos) y del configurador."""
import struct
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "parcheador"))
sys.path.insert(0, str(RAIZ / "configurador"))
import parcheador as P  # noqa: E402
import configurador as C  # noqa: E402


def _fake_app(cfg):
    meta = cfg["apps_menu"]
    base = cfg["firmware"]["base_va_int"]
    size = 0x220000
    app = bytearray(size)
    tab_off = int(meta["table_va"], 16) - base
    for r in range(meta["rows"]):
        bloque = bytes([r]) + bytes(range(1, 12))
        app[tab_off + r * meta["row_size"]:tab_off + (r + 1) * meta["row_size"]] = bloque
    for loop in meta["loops"]:
        off = int(loop["va"], 16) - base
        app[off:off + 2] = bytes.fromhex(loop["expect"])
    for gate in meta["gates"]:
        for kva, kexp in (("va_circle", "exp_circle"), ("va_list", "exp_list")):
            off = int(gate[kva], 16) - base
            app[off:off + 2] = bytes.fromhex(gate[kexp])
    meta_copy = dict(meta)
    meta_copy["row_keys"] = [bytes([r]) .hex() + bytes(range(1, 8)).hex() for r in range(meta["rows"])]
    cfg["apps_menu"] = meta_copy
    return app


class TestAppsMenu(unittest.TestCase):
    def setUp(self):
        self.cfg = P.load_config()
        self.cfg["apps_menu"] = dict(self.cfg["apps_menu"])

    def test_ocultar_dos_apps(self):
        cfg = self.cfg
        app = _fake_app(cfg)
        antes = bytes(app)
        changed, already = P.apply_apps_menu(app, cfg, [16, 18])
        self.assertEqual(changed, 5)   # tabla + 4 bucles
        self.assertEqual(already, 6)   # 3 gates x 2 (sin cambio de índice)
        base = cfg["firmware"]["base_va_int"]
        meta = cfg["apps_menu"]
        off_loop = int(meta["loops"][0]["va"], 16) - base
        self.assertEqual(app[off_loop], 28)  # 30 - 2 visibles
        tab_off = int(meta["table_va"], 16) - base
        filas = [app[tab_off + r * 12] for r in range(30)]
        self.assertEqual(filas[:28], [r for r in range(30) if r not in (16, 18)])
        self.assertEqual(filas[28:], [16, 18])
        self.assertNotEqual(bytes(app), antes)

    def test_gates_reindexados(self):
        cfg = self.cfg
        app = _fake_app(cfg)
        P.apply_apps_menu(app, cfg, [1])  # oculta fila 1 (antes de los gates 9/10/11)
        base = cfg["firmware"]["base_va_int"]
        meta = cfg["apps_menu"]
        gates = {g["row"]: g for g in meta["gates"]}
        for fila, esperado in ((9, 8), (10, 9), (11, 10)):
            g = gates[fila]
            off = int(g["va_circle"], 16) - base
            self.assertEqual(app[off], esperado, f"gate fila {fila}")
            off = int(g["va_list"], 16) - base
            self.assertEqual(app[off], esperado, f"gate lista fila {fila}")

    def test_gate_oculto_inalcanzable(self):
        cfg = self.cfg
        app = _fake_app(cfg)
        P.apply_apps_menu(app, cfg, [10])
        base = cfg["firmware"]["base_va_int"]
        g = [g for g in cfg["apps_menu"]["gates"] if g["row"] == 10][0]
        self.assertEqual(app[int(g["va_circle"], 16) - base], 0x1F)

    def test_filas_invalidas(self):
        cfg = self.cfg
        app = _fake_app(cfg)
        with self.assertRaises(P.ParcheadorError):
            P.apply_apps_menu(app, cfg, [30])

    def test_conflicto_con_sin_ai_apps(self):
        cfg = self.cfg
        with self.assertRaises(P.ParcheadorError):
            P.check_feature_conflicts(cfg, ["sin_ai_apps", "app_music"])

    def test_features_grupo_validas(self):
        cfg = self.cfg
        grupo = [f for f in cfg["features"] if f.get("group") == "apps_menu"]
        self.assertGreaterEqual(len(grupo), 25)
        for f in grupo:
            self.assertTrue(0 <= f["row"] < 30)


class TestConfiguradorAmpliado(unittest.TestCase):
    def test_payloads_nuevos(self):
        self.assertEqual(C._payload("hr-monitoring", "on"), b"\x01\x01")
        self.assertEqual(C._payload("hr-monitoring", "off"), b"\x01\x00")
        self.assertEqual(C._payload("spo2-monitoring", "on"), b"\x02\x01")
        self.assertEqual(C._payload("stress-monitoring", "on"), b"\x04\x01")
        self.assertEqual(C._payload("dnd", "on"), b"\x01")
        self.assertEqual(C._payload("time-format", "24h"), b"\x00")
        self.assertEqual(C._payload("time-format", "12h"), b"\x01")
        self.assertEqual(C._payload("length-unit", "imperial"), b"\x01\x01")
        self.assertEqual(C._payload("temp-unit", "fahrenheit"), b"\x01\x01")
        self.assertEqual(C._payload("find-watch", "ring"), b"")
        rem = C._payload("standing-reminder", "on")
        self.assertEqual(len(rem), 11)
        self.assertEqual((rem[0], int.from_bytes(rem[1:3], "big")), (1, 60))
        self.assertEqual(C._payload("hydration-reminder", "off")[0], 0)
        ha = C._payload("heart-alerts", "on")
        self.assertEqual(ha, bytes([1, 50, 120, 150, 90, 0, 0, 0, 0]))
        self.assertEqual(C._payload("heart-alerts", "on", {"low": 45, "high": 130}), bytes([1, 45, 130, 150, 90, 0, 0, 0, 0]))
        self.assertEqual(C._payload("heart-alerts", "off"), b"\x00")
        al = C.codificar_alarma(7, 30)
        self.assertEqual(len(al), 40)
        self.assertEqual(int.from_bytes(al[:4], "big"), 7 * 3600 + 30 * 60)
        self.assertEqual(al[4:8], bytes([0, 1, 0x7F, 0xFF]))
        self.assertEqual(len(C.codificar_alarmas(["07:30", "23:00"])), 80)
        notif = C._payload_notificacion("Prueba", "hola")
        self.assertEqual(notif[:2], b"\x00\x00")
        self.assertEqual(notif[6], 6)
        self.assertEqual(notif[7:13], b"Prueba")
        self.assertEqual(notif[13:], b"hola")
        # truncado seguro en UTF-8 (sin partir caracteres) y título <= 20 B
        notif2 = C._payload_notificacion("Configuración guardada", "é" * 100)
        titulo_len = notif2[6]
        self.assertLessEqual(titulo_len, 20)
        self.assertEqual(notif2[7:7 + titulo_len].decode("utf-8"), "Configuración guard")
        self.assertLessEqual(len(notif2) - (7 + titulo_len), 128)
        (notif2[7 + titulo_len:]).decode("utf-8")

    def test_unidad_systemd(self):
        txt = C.unidad_systemd("/tmp/cfg.json")
        self.assertIn("configurador.py", txt)
        self.assertIn("daemon", txt)
        self.assertIn("/tmp/cfg.json", txt)
        self.assertIn("[Unit]", txt)

    def test_programable_varios_horarios(self):
        cfg = {"address": "AA:BB", "schedules": {
            "raise-to-wake": {"on": "07:00", "off": "23:00"},
            "hr-monitoring": {"on": "08:00", "off": "22:00"},
        }}
        enviados = []
        orig = C.enviar_ajuste
        try:
            C.enviar_ajuste = lambda addr, aj, val, key_file=None, aviso=None: enviados.append((aj, val, aviso))
            r = C.aplicar_programado(cfg, ahora=__import__("datetime").datetime(2026, 1, 1, 12, 0), avisar=True)
        finally:
            C.enviar_ajuste = orig
        self.assertEqual(r, {"hr-monitoring": "on", "raise-to-wake": "on"})
        self.assertEqual(len(enviados), 2)
        self.assertTrue(all(av and av[0] == "Horario aplicado" for _a, _v, av in enviados))
        self.assertEqual(cfg["estado"]["raise-to-wake"]["valor"], "on")
        self.assertEqual(cfg["estado"]["hr-monitoring"]["valor"], "on")


class TestNotificacionYEstado(unittest.TestCase):
    def test_dir_config(self):
        d = C.dir_config()
        self.assertEqual(d.name, "cmf-watch")
        self.assertTrue(str(d).endswith("cmf-watch"))
    def test_titulo_notificacion_corto(self):
        n = C._payload_notificacion("Ajuste guardado", "x")
        tl = n[6]
        self.assertLessEqual(tl, 20)
        self.assertEqual(n[7:7 + tl], b"Ajuste guardado")

    def test_recortar_utf8_no_parte_caracteres(self):
        for n in range(0, 30):
            sal = C._recortar_utf8("áéíóúüñ", n)
            self.assertLessEqual(len(sal), n)
            sal.decode("utf-8")  # no debe lanzar

    def test_registrar_estado(self):
        cfg = {}
        C.registrar_estado(cfg, "raise-to-wake", "on")
        self.assertEqual(cfg["estado"]["raise-to-wake"]["valor"], "on")
        C.registrar_estado(cfg, "heart-alerts", "on", {"low": 45})
        self.assertEqual(cfg["estado"]["heart-alerts"]["params"], {"low": 45})

    def test_time_sync_payload(self):
        try:
            sys.path.insert(0, str(RAIZ / "tools"))
            import cmf_ble
        except Exception as exc:  # sin pycryptodome en este entorno
            self.skipTest(f"cmf_ble no importable: {exc}")
        from datetime import datetime, timedelta, timezone
        dt = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone(timedelta(hours=1)))
        p = cmf_ble.time_sync_payload(dt)
        self.assertEqual(len(p), 8)
        self.assertEqual(int.from_bytes(p[:4], "big"), int(dt.timestamp()))
        self.assertEqual(int.from_bytes(p[4:], "big", signed=True), 3600000)


if __name__ == "__main__":
    unittest.main()
