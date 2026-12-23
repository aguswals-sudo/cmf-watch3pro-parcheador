"""Tests de la lógica del configurador (sin BLE ni terceros)."""
import sys
import tempfile
import unittest
from datetime import datetime, time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "configurador"))
import configurador as C  # noqa: E402


class TestHoras(unittest.TestCase):
    def test_parse_y_formatea(self):
        self.assertEqual(C.parse_hora("07:05"), time(7, 5))
        self.assertEqual(C.formatea_hora(time(23, 0)), "23:00")
        with self.assertRaises(ValueError):
            C.parse_hora("25:00")

    def test_estado_diurno(self):
        on, off = time(7, 0), time(23, 0)
        self.assertTrue(C.estado_programado(time(7, 0), on, off))
        self.assertTrue(C.estado_programado(time(12, 0), on, off))
        self.assertFalse(C.estado_programado(time(23, 0), on, off))
        self.assertFalse(C.estado_programado(time(6, 59), on, off))

    def test_estado_nocturno_cruza_medianoche(self):
        on, off = time(20, 0), time(6, 0)
        self.assertTrue(C.estado_programado(time(23, 30), on, off))
        self.assertTrue(C.estado_programado(time(5, 59), on, off))
        self.assertFalse(C.estado_programado(time(12, 0), on, off))

    def test_iguales_es_error(self):
        with self.assertRaises(ValueError):
            C.estado_programado(time(10, 0), time(8, 0), time(8, 0))


class TestTransicion(unittest.TestCase):
    def test_diurno_por_la_tarde(self):
        ahora = datetime(2026, 12, 23, 15, 0)
        cuando, estado = C.proxima_transicion(ahora, time(7, 0), time(23, 0))
        self.assertEqual(cuando, datetime(2026, 12, 23, 23, 0))
        self.assertFalse(estado)

    def test_diurno_de_madrugada(self):
        ahora = datetime(2026, 12, 23, 3, 0)
        cuando, estado = C.proxima_transicion(ahora, time(7, 0), time(23, 0))
        self.assertEqual(cuando, datetime(2026, 12, 23, 7, 0))
        self.assertTrue(estado)

    def test_nocturno_cruza_dia(self):
        ahora = datetime(2026, 12, 23, 23, 30)
        cuando, estado = C.proxima_transicion(ahora, time(20, 0), time(6, 0))
        self.assertEqual(cuando, datetime(2026, 12, 24, 6, 0))
        self.assertFalse(estado)

    def test_justo_en_la_transicion_no_es_futura(self):
        ahora = datetime(2026, 12, 23, 23, 0)
        cuando, estado = C.proxima_transicion(ahora, time(7, 0), time(23, 0))
        self.assertEqual(cuando, datetime(2026, 12, 24, 7, 0))
        self.assertTrue(estado)


class TestConfig(unittest.TestCase):
    def test_roundtrip_y_horario(self):
        with tempfile.TemporaryDirectory() as d:
            ruta = Path(d) / "config.json"
            cfg = {"address": "AA:BB:CC:DD:EE:FF", "ajuste": "raise-to-wake",
                   "schedules": {"raise-to-wake": {"on": "07:00", "off": "23:00"}}}
            C.guardar_config(cfg, ruta)
            self.assertEqual(C.cargar_config(ruta), cfg)
            on, off = C.horario_de(cfg, "raise-to-wake")
            self.assertEqual((on, off), (time(7, 0), time(23, 0)))

    def test_sin_horario(self):
        with self.assertRaises(ValueError):
            C.horario_de({}, "raise-to-wake")

    def test_payload(self):
        self.assertEqual(C._payload("raise-to-wake", "on"), b"\x01")
        self.assertEqual(C._payload("raise-to-wake", "off"), b"\x00")
        with self.assertRaises(ValueError):
            C._payload("otro", "on")


if __name__ == "__main__":
    unittest.main()
