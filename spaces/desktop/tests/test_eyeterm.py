"""EyeTerm E1/E2: Blickpunkt, Kalibrierung, Referenzpunkt, Kamerabild-Server.

Kein Test oeffnet die echte Kamera, laedt mediapipe oder zeigt ein Fenster: Kamera, Schaetzer,
Referenzpunkt und Klick-Sammler sind Attrappen. Bilder sind Zahlen-Felder ohne Gesicht.
"""

from __future__ import annotations

import builtins
import http.client
import io
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eyeterm import EyeTermHeadless, eingeschaltet  # noqa: E402
from eyeterm.config import AppConfig  # noqa: E402
from eyeterm.cursor.click_collector import ClickSample  # noqa: E402
from eyeterm.stream.camera_server import CameraStreamServer  # noqa: E402
from eyeterm.vision.gaze import GazeResult  # noqa: E402

AN = {"EYETERM_ENABLED": "1"}
MONITORE = [(0, 0, 1920, 1080), (1920, 0, 1280, 1024)]
BREITE, HOEHE = 3200, 1080


class Kamera:
    def __init__(self, bilder=True, start_dauer=0.0):
        self.bilder = bilder
        self.start_dauer = start_dauer
        self.offen = False

    def start(self):
        time.sleep(self.start_dauer)
        self.offen = True

    def stop(self):
        self.offen = False

    @property
    def is_open(self):
        return self.offen

    def read(self):
        if not self.offen or not self.bilder:
            return None
        return np.zeros((48, 64, 3), dtype=np.uint8)


class Schaetzer:
    """Blick als feste Zahl oder passend zum aktuellen Kalibrier-Ziel."""

    def __init__(self, punkt=None, x=0.5, y=0.5):
        self.punkt = punkt
        self.x, self.y = x, y
        self.geschlossen = False
        self.weg = False  # True: kein Gesicht im Bild

    def estimate(self, rgb):
        if self.weg:
            return None
        if self.punkt is not None and self.punkt.letztes_ziel is not None:
            tx, ty = self.punkt.letztes_ziel
            return GazeResult(x=0.3 + 0.4 * tx / BREITE, y=0.3 + 0.4 * ty / HOEHE)
        return GazeResult(x=self.x, y=self.y)

    def close(self):
        self.geschlossen = True


class Server:
    def __init__(self, port, blick):
        self.blick = blick
        self.bilder = 0
        self.laeuft = False
        self.basis = "http://127.0.0.1:1/schluessel"

    def start(self):
        self.laeuft = True

    def stop(self):
        self.laeuft = False

    def update_frame(self, bild):
        self.bilder += 1


class Punkt:
    def __init__(self):
        self.an = False
        self.pos = None
        self.ziel_jetzt = None
        self.letztes_ziel = None
        self.gestoppt = False

    def sichtbar(self, an):
        self.an = an

    def setze(self, x, y):
        self.pos = (x, y)

    def ziel(self, p):
        self.ziel_jetzt = p
        if p is not None:
            self.letztes_ziel = p

    def stop(self):
        self.gestoppt = True


class Klicks:
    def __init__(self, cfg, max_abstand):
        self.proben = []
        self.vorhersage = None
        self.laeuft = False

    def start(self):
        self.laeuft = True

    def stop(self):
        self.laeuft = False

    def update_prediction(self, x, y, gueltig):
        self.vorhersage = (x, y, gueltig)

    def get_recent(self, n):
        return self.proben[-n:]


def warte(bedingung, zeit=5.0):
    ende = time.time() + zeit
    while time.time() < ende:
        if bedingung():
            return True
        time.sleep(0.02)
    return False


class EyeTermTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ordner = Path(self.tmp.name)
        self.punkt = Punkt()
        self.server = None
        self.klicks = None

    def tearDown(self):
        self.tmp.cleanup()

    def bauen(self, kamera=None, schaetzer=None, env=AN, cfg=None):
        def server_fabrik(port, blick):
            self.server = Server(port, blick)
            return self.server

        def klick_fabrik(c, m):
            self.klicks = Klicks(c, m)
            return self.klicks

        return EyeTermHeadless(
            cfg or AppConfig(), env=env,
            kamera_fabrik=lambda c: kamera or Kamera(),
            schaetzer_fabrik=lambda c: schaetzer or Schaetzer(),
            server_fabrik=server_fabrik, punkt_fabrik=lambda: self.punkt,
            klick_fabrik=klick_fabrik, monitore=lambda: list(MONITORE),
            kalibrier_datei=self.ordner / "kalibrierung.json",
        )

    def test_standardmaessig_aus(self):
        self.assertFalse(eingeschaltet({}))
        self.assertFalse(eingeschaltet({"EYETERM_ENABLED": "0"}))
        self.assertTrue(eingeschaltet(AN))
        e = self.bauen(env={})
        antwort = e.start()
        self.assertFalse(antwort["ok"])
        self.assertIsNone(self.server)  # nichts gestartet
        self.assertFalse(e.status()["laeuft"])

    def test_letzter_blick_hat_genau_fuenf_felder(self):
        e = self.bauen()
        self.assertEqual(e.letzter_blick(),
                         {"x": None, "y": None, "gueltig": False, "monitor": None, "zeit": None})
        self.assertTrue(e.start()["ok"])
        try:
            self.assertTrue(warte(lambda: e.letzter_blick()["gueltig"]))
            b = e.letzter_blick()
            self.assertEqual(set(b), {"x", "y", "gueltig", "monitor", "zeit"})
            self.assertTrue(0 <= b["x"] < BREITE and 0 <= b["y"] < HOEHE)
            self.assertIn(b["monitor"], (0, 1))
            self.assertEqual(set(e.gaze()), set(b))  # alter Name, gleiche Form
            self.assertTrue(self.server.bilder > 0)
            self.assertTrue(self.klicks.vorhersage[2])
        finally:
            e.stop()
        self.assertFalse(e.letzter_blick()["gueltig"])
        self.assertFalse(self.server.laeuft)
        self.assertFalse(self.klicks.laeuft)

    def test_blick_veraltet_wird_ungueltig(self):
        cfg = AppConfig()
        cfg.blick_haltbar_s = 0.1
        kamera = Kamera()
        e = self.bauen(kamera=kamera, cfg=cfg)
        e.start()
        try:
            self.assertTrue(warte(lambda: e.letzter_blick()["gueltig"]))
            kamera.bilder = False  # keine neuen Bilder mehr
            self.assertTrue(warte(lambda: not e.letzter_blick()["gueltig"], 2))
        finally:
            e.stop()

    def test_kein_gesicht_kein_gueltiger_blick(self):
        schaetzer = Schaetzer()
        schaetzer.estimate = lambda rgb: None
        e = self.bauen(schaetzer=schaetzer)
        e.start()
        try:
            self.assertTrue(warte(lambda: self.server is not None and self.server.bilder > 3))
            self.assertFalse(e.letzter_blick()["gueltig"])
            self.assertFalse(e.status()["gesicht"])
            self.assertFalse(self.klicks.vorhersage[2])
        finally:
            e.stop()

    def test_ohne_kalibrierung_wird_keine_datei_geschrieben(self):
        geschrieben = []
        echt_open, echt_io_open = builtins.open, io.open

        def beobachten(original):
            def oeffnen(datei, mode="r", *a, **k):
                if any(z in mode for z in "wax+"):
                    geschrieben.append(str(datei))
                return original(datei, mode, *a, **k)
            return oeffnen

        with mock.patch("builtins.open", beobachten(echt_open)), \
                mock.patch("io.open", beobachten(echt_io_open)):
            e = self.bauen()
            e.start()
            try:
                self.assertTrue(warte(lambda: e.letzter_blick()["gueltig"]))
                e.toggle_punkt(True)
                time.sleep(0.6)  # >15 Bilder: auch das Klick-Lernen lief
            finally:
                e.stop()
        self.assertEqual(geschrieben, [])
        self.assertEqual(list(self.ordner.iterdir()), [])

    def test_referenzpunkt_schaltbar_und_folgt_dem_blick(self):
        e = self.bauen()
        self.assertTrue(e.toggle_punkt()["punkt"])
        self.assertFalse(e.toggle_punkt()["punkt"])
        e.start()
        try:
            self.assertFalse(self.punkt.an)
            self.assertIsNone(self.punkt.pos)  # aus: wird nicht bewegt
            e.toggle_punkt(True)
            self.assertTrue(self.punkt.an)
            self.assertTrue(warte(lambda: self.punkt.pos is not None))
            self.assertEqual(e.toggle_cursor(False)["punkt"], False)  # alter Name
        finally:
            e.stop()
        self.assertTrue(self.punkt.gestoppt)

    def test_kalibrierung_speichert_nur_die_matrix(self):
        kamera = Kamera(bilder=False)  # Schleife wartet; Bilder gibt der Test selbst
        schaetzer = Schaetzer(punkt=self.punkt)
        gemeldet = []
        e = self.bauen(kamera=kamera, schaetzer=schaetzer)
        e._broadcast = gemeldet.append
        e.start()
        try:
            self.assertTrue(warte(lambda: e.status()["kamera_offen"]))
            self.assertTrue(warte(lambda: e._schaetzer is not None))
            bild = np.zeros((48, 64, 3), dtype=np.uint8)
            e._schritt(bild)  # Gesicht erkannt: erst dann darf kalibriert werden
            self.assertTrue(e.calibrate()["ok"])
            self.assertEqual(self.punkt.ziel_jetzt, (int(0.1 * BREITE), int(0.1 * HOEHE)))
            for _ in range(9 * 91 + 5):
                if not e.status()["kalibrierung_aktiv"]:
                    break
                e._schritt(bild)
            self.assertFalse(e.status()["kalibrierung_aktiv"])
            self.assertTrue(e.status()["kalibriert"])
            self.assertIsNone(self.punkt.ziel_jetzt)
            self.assertEqual([n["type"] for n in gemeldet].count("calibration_target"), 9)
            self.assertEqual(gemeldet[-1]["type"], "calibration_done")
            # danach landet ein Blick auf ein Ziel ungefaehr dort
            self.punkt.letztes_ziel = (BREITE // 2, HOEHE // 2)
            for _ in range(60):
                e._schritt(bild)
            b = e.letzter_blick()
            self.assertLess(abs(b["x"] - BREITE // 2), 60)
            self.assertLess(abs(b["y"] - HOEHE // 2), 60)
        finally:
            e.stop()
        dateien = list(self.ordner.iterdir())
        self.assertEqual([d.name for d in dateien], ["kalibrierung.json"])
        inhalt = json.loads(dateien[0].read_text(encoding="utf-8"))
        self.assertEqual(list(inhalt), ["matrix"])
        self.assertEqual(np.array(inhalt["matrix"]).shape, (2, 3))

    def test_klicks_verbessern_die_korrektur_nur_im_speicher(self):
        kamera = Kamera(bilder=False)
        e = self.bauen(kamera=kamera)
        e.start()
        try:
            self.assertTrue(warte(lambda: e._schaetzer is not None))
            bild = np.zeros((48, 64, 3), dtype=np.uint8)
            e._schritt(bild)
            x, y = e.letzter_blick()["x"], e.letzter_blick()["y"]
            jetzt = time.time() + 1
            self.klicks.proben = [ClickSample(jetzt + i, x + 40, y, x, y) for i in range(5)]
            for _ in range(15):
                e._schritt(bild)
            dx, _ = e._raster.interpolate(x, y)
            self.assertGreater(dx, 10)
        finally:
            e.stop()
        self.assertEqual(list(self.ordner.iterdir()), [])

    def test_kamera_zeitgrenze_raeumt_auf(self):
        cfg = AppConfig()
        cfg.kamera_zeitgrenze_s = 0.3
        e = self.bauen(kamera=Kamera(start_dauer=2.0), cfg=cfg)
        e.start()
        self.assertTrue(warte(lambda: not e.status()["laeuft"], 3))
        self.assertIn("Kamera", e.status()["fehler"])
        self.assertFalse(self.server.laeuft)
        e.stop()


class EinstellungenUndMonitoreTest(unittest.TestCase):
    def test_kameranummer_aus_der_root_env(self):
        self.assertEqual(AppConfig.from_env({"EYETERM_CAMERA_INDEX": "2"}).camera_index, 2)
        self.assertEqual(AppConfig.from_env({"EYETERM_CAMERA": "1"}).camera_index, 1)
        self.assertEqual(AppConfig.from_env({}).camera_index, 0)

    @unittest.skipUnless(sys.platform == "win32", "nur Windows")
    def test_monitore_ueber_user32_ohne_zusatzpaket(self):
        from eyeterm.ablauf import monitore_lesen
        with mock.patch.dict(sys.modules, {"screeninfo": None}):
            liste = monitore_lesen()
        self.assertTrue(liste)
        for links, oben, breite, hoehe in liste:
            self.assertGreater(breite, 0)
            self.assertGreater(hoehe, 0)
        l, o, b, h = liste[0]
        self.assertTrue(l <= 0 < l + b and o <= 0 < o + h)  # Hauptmonitor zuerst


class KalibrierungEndeTest(unittest.TestCase):
    """Lauf 44: Nach "Stopp" stand die Ansicht "Punkt 1/9" weiter, nichts beendete sie."""

    setUp = EyeTermTest.setUp
    tearDown = EyeTermTest.tearDown
    bauen = EyeTermTest.bauen

    BILD = np.zeros((48, 64, 3), dtype=np.uint8)

    def gestartet(self, cfg=None, kamera=None):
        self.kamera = kamera or Kamera(bilder=False)
        self.oeffnungen = 0
        self.gemeldet = []
        self.schaetzer = Schaetzer(punkt=self.punkt)

        def kamera_fabrik(c):
            self.oeffnungen += 1
            return self.kamera

        e = self.bauen(schaetzer=self.schaetzer, cfg=cfg)
        e._kamera_fabrik = kamera_fabrik
        e._broadcast = self.gemeldet.append
        e.start()
        return e

    def gestartet_mit_kalibrierung(self, cfg=None):
        e = self.gestartet(cfg)
        self.assertTrue(warte(lambda: e.status()["kamera_offen"]))
        self.assertTrue(warte(lambda: e._schaetzer is not None))
        e._schritt(self.BILD)
        self.assertTrue(e.calibrate()["ok"])
        return e

    def test_ohne_gesicht_klarer_hinweis_statt_stehender_ansicht(self):
        e = self.gestartet()
        try:
            self.assertTrue(warte(lambda: e._schaetzer is not None))
            self.schaetzer.weg = True
            e._schritt(self.BILD)
            antwort = e.calibrate()
            self.assertFalse(antwort["ok"])
            self.assertIn("Kein Gesicht", antwort["grund"])
            self.assertEqual(e.status()["hinweis"], antwort["grund"])
            self.assertFalse(e.status()["kalibrierung_aktiv"])
            self.assertNotIn("calibration_target", [n["type"] for n in self.gemeldet])
        finally:
            e.stop()

    def test_ohne_offene_kamera_klarer_hinweis(self):
        e = self.gestartet(kamera=Kamera(start_dauer=1.0))
        try:
            antwort = e.calibrate()
            self.assertFalse(antwort["ok"])
            self.assertIn("Kamera ist noch nicht offen", antwort["grund"])
        finally:
            e.stop()

    def test_gesicht_weg_bricht_nach_zeitgrenze_ab(self):
        cfg = AppConfig()
        cfg.kalibrierung_ohne_gesicht_s = 0.2
        e = self.gestartet_mit_kalibrierung(cfg)
        try:
            self.schaetzer.weg = True
            e._schritt(self.BILD)
            self.assertTrue(e.status()["kalibrierung_aktiv"])  # kurz weg: weiter warten
            time.sleep(0.3)
            e._schritt(self.BILD)
            s = e.status()
            self.assertFalse(s["kalibrierung_aktiv"])
            self.assertEqual(s["hinweis"], "Kalibrierung abgebrochen: kein Gesicht im Bild")
            self.assertEqual(self.gemeldet[-1]["type"], "calibration_done")
        finally:
            e.stop()

    def test_ziel_steht_auf_dem_referenzpunkt_auch_wenn_punkt_aus(self):
        e = self.gestartet_mit_kalibrierung()
        try:
            self.assertFalse(e.status()["punkt"])
            self.assertTrue(self.punkt.an)  # Ziel sichtbar ueber alle Monitore
            self.assertIsNotNone(self.punkt.ziel_jetzt)
            e.kalibrierung_abbrechen()
            self.assertFalse(self.punkt.an)  # zurueck wie vorher: Punkt aus
            self.assertIsNone(self.punkt.ziel_jetzt)
        finally:
            e.stop()

    def test_stopp_beendet_die_kalibrierung_und_die_kamera_bleibt_zu(self):
        e = self.gestartet_mit_kalibrierung()
        # zweiter Klick beginnt nicht von vorn und schickt kein neues Ziel
        self.assertTrue(e.calibrate().get("schon_aktiv"))
        self.assertEqual([n["type"] for n in self.gemeldet].count("calibration_target"), 1)
        e.stop()
        self.assertEqual(self.gemeldet[-1], {"type": "calibration_done", "abgebrochen": True})
        s = e.status()
        self.assertFalse(s["kalibrierung_aktiv"])
        self.assertFalse(s["laeuft"])
        self.assertFalse(s["kamera_offen"])
        self.assertFalse(self.kamera.offen)
        self.assertIsNone(self.punkt.ziel_jetzt)
        # ohne Start keine neue Kalibrierung und keine neue Kamera
        self.assertFalse(e.calibrate()["ok"])
        self.assertEqual(e.kalibrierung_abbrechen(), {"ok": True, "abgebrochen": False})
        self.assertEqual(self.oeffnungen, 1)
        self.assertFalse((self.ordner / "kalibrierung.json").exists())

    def test_abbrechen_ohne_neue_matrix(self):
        e = self.gestartet_mit_kalibrierung()
        try:
            bild = np.zeros((48, 64, 3), dtype=np.uint8)
            for _ in range(200):  # gut zwei Punkte weit
                e._schritt(bild)
            self.assertTrue(e.status()["kalibrierung_aktiv"])
            self.assertEqual(e.kalibrierung_abbrechen(), {"ok": True, "abgebrochen": True})
            self.assertEqual(e.kalibrierung_abbrechen()["abgebrochen"], False)
            self.assertFalse(e.status()["kalibrierung_aktiv"])
            self.assertFalse(e.status()["kalibriert"])
            self.assertEqual(self.gemeldet[-1]["type"], "calibration_done")
            self.assertIsNone(self.punkt.ziel_jetzt)
            # Blick laeuft danach normal weiter, die Kamera ist noch an
            self.assertTrue(e.status()["kamera_offen"])
            for _ in range(5):
                e._schritt(bild)
            self.assertTrue(e.letzter_blick()["gueltig"])
        finally:
            e.stop()
        self.assertFalse((self.ordner / "kalibrierung.json").exists())


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.blick = {"x": 5, "y": 6, "gueltig": True, "monitor": 0, "zeit": 1.0}
        self.server = CameraStreamServer(0, blick=lambda: dict(self.blick))
        self.server.start()

    def tearDown(self):
        self.server.stop()

    def holen(self, pfad, host=None):
        v = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=3)
        kopf = {"Host": host} if host else {}
        v.request("GET", pfad, headers=kopf)
        antwort = v.getresponse()
        daten = antwort.read()
        v.close()
        return antwort, daten

    def test_ohne_oder_mit_falschem_schluessel_403(self):
        for pfad in ("/blick", "/stream", "/status", "/falsch/blick", "/", f"/{self.server.schluessel}"):
            antwort, _ = self.holen(pfad)
            self.assertEqual(antwort.status, 403, pfad)

    def test_blick_mit_schluessel_ohne_cors(self):
        antwort, daten = self.holen(f"/{self.server.schluessel}/blick")
        self.assertEqual(antwort.status, 200)
        self.assertEqual(json.loads(daten), self.blick)
        self.assertIsNone(antwort.getheader("Access-Control-Allow-Origin"))
        self.assertEqual(antwort.getheader("Cache-Control"), "no-store")

    def test_fremder_host_403(self):
        antwort, _ = self.holen(f"/{self.server.schluessel}/blick", host="boese.example:8099")
        self.assertEqual(antwort.status, 403)
        antwort, _ = self.holen(f"/{self.server.schluessel}/blick", host="localhost:1")
        self.assertEqual(antwort.status, 200)

    def test_belegter_port_nimmt_einen_freien_ohne_fremde_prozesse(self):
        with mock.patch("subprocess.run") as run, mock.patch("os.kill") as kill:
            zweiter = CameraStreamServer(self.server.port)
            try:
                self.assertNotEqual(zweiter.port, self.server.port)
                self.assertTrue(zweiter.basis.startswith("http://127.0.0.1:"))
                self.assertNotEqual(zweiter.schluessel, self.server.schluessel)
            finally:
                zweiter.server_close()
        run.assert_not_called()
        kill.assert_not_called()

    def test_bindet_nur_an_localhost(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")


if __name__ == "__main__":
    unittest.main()
