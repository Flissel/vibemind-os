"""Antwortet der Dienst zu spät, hat das Gehirn schon aufgegeben: Dann bleibt keine Aufgabe offen und kein Klick folgt.

Vorbild ist der 23.12.2026: Das Anlegen der Aufgabendatei dauerte bei überlasteter Platte fast drei Minuten.
Kein Test klickt, tippt oder startet etwas. Texte und Titel sind erfunden.
"""

from __future__ import annotations

import contextlib
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SERVER_PATH = Path(__file__).resolve().parents[1] / "mcp_server.py"


def load_server():
    spec = importlib.util.spec_from_file_location("spaces_desktop_mcp_server_zu_spaet", SERVER_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ZuSpaetBasis(unittest.TestCase):
    def setUp(self) -> None:
        self.server = load_server()
        self.jetzt = 1000.0
        self.aufrufe: list = []
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        env = mock.patch.dict(os.environ, {"VIBEMIND_DESKTOP_AUFGABEN_DIR": ordner.name,
                                           "VIBEMIND_DESKTOP_AUSFUEHREN": "1", "VIBEMIND_DESKTOP_NUR_GETIPPT": ""})
        env.start()
        self.addCleanup(env.stop)

        def dienst(method, pfad, body=None, *, timeout):
            self.aufrufe.append(pfad.split("?")[0])
            return {"success": True}

        self.echtes_http = self.server._http
        self.ersetzen(self.server, "_uhr", lambda: self.jetzt)
        self.ersetzen(self.server, "_http", dienst)
        self.ersetzen(self.server, "_fenster_pruefen", lambda: ({"hwnd": 7}, None))
        self.ersetzen(self.server, "_punkt_pruefen", lambda aktiv, art, an_dienst: None)
        self.ersetzen(self.server.blick, "verdeckt_von", lambda hwnd: None)
        self.ersetzen(self.server.app_start, "ausfuehren", self.programm)

    def ersetzen(self, ziel, name, wert) -> None:
        p = mock.patch.object(ziel, name, wert)
        p.start()
        self.addCleanup(p.stop)

    def programm(self, schluessel, modus, **_):
        self.aufrufe.append(f"app {schluessel}")
        raise self.server.app_start.AppFehler("start_fehlgeschlagen: Attrappe")

    def dauert(self, name: str, sekunden: float):
        echt = getattr(self.server.aufgaben, name)

        def langsam(*a, **k):
            ergebnis = echt(*a, **k)
            self.jetzt += sekunden
            return ergebnis

        return mock.patch.object(self.server.aufgaben, name, langsam)

    def aufgabe(self) -> str:
        kennung = self.server.call_tool("desktop_task_start", {"task": "Öffne Word"})["id"]
        self.server.aufgaben.hingesehen()
        return kennung


class ZuSpaetTests(ZuSpaetBasis):
    def test_ein_zu_spaeter_start_laesst_keine_offene_aufgabe_zurueck(self) -> None:
        with self.dauert("beginnen", 161), self.assertRaisesRegex(self.server.ToolError, "^start_zu_spaet: "):
            self.server.call_tool("desktop_task_start", {"task": "Öffne Word"})
        self.assertEqual(self.server.aufgaben.letzte()["zustand"], "abgebrochen")
        self.assertEqual(self.server.call_tool("desktop_task_start", {"task": "Öffne Word"})["zustand"], "laeuft")

    def test_ein_langsamer_start_innerhalb_der_frist_gilt(self) -> None:
        with self.dauert("beginnen", 40):
            self.assertEqual(self.server.call_tool("desktop_task_start", {"task": "Öffne Word"})["zustand"], "laeuft")

    def test_ein_zu_spaeter_schritt_wird_gebucht_aber_nicht_ausgefuehrt(self) -> None:
        for schritt in ({"action": "click", "x": 5, "y": 5}, {"action": "oeffnen", "programm": "word"}):
            with self.subTest(schritt["action"]):
                kennung = self.aufgabe()
                with self.dauert("schritt_beginnen", 161):
                    gebucht = self.server.call_tool("desktop_task_step", {"task_id": kennung, "why": "x", **schritt})
                self.assertEqual(self.aufrufe, [])
                self.assertIs(gebucht["schritt"]["ok"], False)
                self.assertIs(gebucht["schritt"]["echt"], False)
                self.assertTrue(gebucht["schritt"]["meldung"].startswith("schritt_zu_spaet: "))
                self.server.aufgaben.beenden(kennung, zustand="abgebrochen", ergebnis="")

    def test_ein_langsamer_schritt_innerhalb_der_frist_wird_ausgefuehrt(self) -> None:
        kennung = self.aufgabe()
        with self.dauert("schritt_beginnen", 40):
            gebucht = self.server.call_tool("desktop_task_step", {"task_id": kennung, "action": "click", "x": 5, "y": 5,
                                                                  "why": "x"})
        self.assertIs(gebucht["schritt"]["ok"], True)
        self.assertEqual(len(self.aufrufe), 1)

    def test_ein_zu_spaeter_app_aufruf_startet_nichts_und_schliesst_seine_aufgabe(self) -> None:
        for modus in ("oeffnen", "vorholen"):
            for langsam in ("beginnen", "schritt_beginnen"):
                with self.subTest(modus=modus, langsam=langsam):
                    with self.dauert(langsam, 46):
                        stand = self.server.call_tool("desktop_app", {"programm": "word", "modus": modus})
                    self.assertEqual((stand["ok"], stand["echt"], stand["getan"]), (False, False, "nichts"))
                    self.assertTrue(stand["meldung"].startswith("start_zu_spaet: "), stand["meldung"])
                    self.assertEqual(self.aufrufe, [])
                    buch = self.server.aufgaben.letzte()
                    self.assertEqual((buch["zustand"], buch["schritte"][0]["ok"]), ("fehlgeschlagen", False))

    def test_ein_langsamer_app_aufruf_innerhalb_der_frist_wird_ausgefuehrt(self) -> None:
        with self.dauert("beginnen", 40):
            self.server.call_tool("desktop_app", {"programm": "word", "modus": "oeffnen"})
        self.assertEqual(self.aufrufe, ["app word"])

    def test_beim_app_aufruf_zaehlt_die_wartezeit_ab_dem_zeichen(self) -> None:
        self.ersetzen(self.server, "beleg_pruefen", lambda *a, **k: True)
        zeichen = f"{int(self.server.time.time()) - 30}.x"
        with mock.patch.dict(os.environ, {"VIBEMIND_DESKTOP_NUR_GETIPPT": "1"}), self.dauert("beginnen", 30):
            stand = self.server.call_tool("desktop_app", {"programm": "word", "modus": "oeffnen", "beleg": zeichen})
        self.assertTrue(stand["meldung"].startswith("start_zu_spaet: "), stand["meldung"])
        self.assertEqual(self.aufrufe, [])

    def hand_klick(self, **angaben) -> dict:
        """Ein Hand-Klick; unter dem Punkt liegt ein erfundenes, freies Fenster."""
        with mock.patch.object(self.server.blick, "fenster_unter_punkt",
                               lambda x, y: {"hwnd": 7, "titel": "Notizen", "programm": "editor"}):
            return self.server.call_tool("desktop_hand_klick", {"x": 5, "y": 6, **angaben})

    def hand_zu_spaet(self, stand: dict) -> None:
        self.assertEqual((stand["ok"], stand["echt"], stand["grund"]), (False, False, "klick_zu_spaet"))
        self.assertEqual(self.aufrufe, [])
        buch = self.server.aufgaben.lesen(stand["task_id"])
        self.assertEqual((buch["zustand"], buch["ergebnis"]), ("fehlgeschlagen", "Hand: Klick abgelehnt (klick_zu_spaet)"))
        self.assertEqual((buch["schritte"][0]["ok"], buch["schritte"][0]["meldung"]),
                         (False, "klick_zu_spaet: der Rechner war zu langsam; nichts geklickt"))

    def test_ein_zu_spaeter_hand_klick_klickt_nicht_und_schliesst_seine_aufgabe(self) -> None:
        for schalter in ("1", ""):   # auch im Trockenlauf: dieselbe Antwort wie im Ernstfall
            for langsam in ("not_aus", "letzte", "beginnen", "schritt_beginnen", "noch_erlaubt"):
                with self.subTest(langsam=langsam, ausfuehren=schalter), self.dauert(langsam, 46), \
                        mock.patch.dict(os.environ, {"VIBEMIND_DESKTOP_AUSFUEHREN": schalter}):
                    self.hand_zu_spaet(self.hand_klick())

    def test_ein_langsamer_hand_klick_innerhalb_der_frist_wird_ausgefuehrt(self) -> None:
        with self.dauert("beginnen", 40):
            stand = self.hand_klick()
        self.assertEqual((stand["ok"], stand["echt"], self.aufrufe), (True, True, ["/api/mcp/click"]))

    def test_beim_hand_klick_zaehlt_die_wartezeit_ab_dem_zeichen(self) -> None:
        self.ersetzen(self.server, "beleg_pruefen", lambda *a, **k: True)
        zeichen = f"{int(self.server.time.time()) - 30}.x"
        with mock.patch.dict(os.environ, {"VIBEMIND_DESKTOP_NUR_GETIPPT": "1"}):
            with self.dauert("beginnen", 30):
                self.hand_zu_spaet(self.hand_klick(beleg=zeichen))
            self.assertIs(self.hand_klick(beleg=zeichen)["ok"], True)   # dasselbe Zeichen, aber schnell
            zukunft = f"{int(self.server.time.time()) + 50}.x"
            self.aufrufe.clear()
            with self.dauert("beginnen", 50):
                self.hand_zu_spaet(self.hand_klick(beleg=zukunft))

    def test_die_wartezeit_vor_dem_dienst_zaehlt_ab_dem_zeichen_des_gehirns(self) -> None:
        # OpenFang laesst Aufrufe nacheinander durch: 30 s Warten und 30 s hier sind fuer das Gehirn 60 s.
        self.ersetzen(self.server, "beleg_pruefen", lambda *a, **k: True)
        zeichen = f"{int(self.server.time.time()) - 30}.x"
        kennung = self.aufgabe()
        with mock.patch.dict(os.environ, {"VIBEMIND_DESKTOP_NUR_GETIPPT": "1"}):
            with self.dauert("schritt_beginnen", 30):
                gebucht = self.server.call_tool("desktop_task_step", {
                    "task_id": kennung, "action": "click", "x": 5, "y": 5, "why": "x", "beleg": zeichen})
            self.assertTrue(gebucht["schritt"]["meldung"].startswith("schritt_zu_spaet: "))
            self.assertEqual(self.aufrufe, [])
            self.server.aufgaben.beenden(kennung, zustand="abgebrochen", ergebnis="")
            with self.dauert("beginnen", 30), self.assertRaisesRegex(self.server.ToolError, "^start_zu_spaet: "):
                self.server.call_tool("desktop_task_start", {"task": "Öffne Word", "beleg": zeichen})
        self.assertEqual(self.server.aufgaben.letzte()["zustand"], "abgebrochen")

    def test_ein_zeichen_aus_der_zukunft_verlaengert_die_frist_nicht(self) -> None:
        self.ersetzen(self.server, "beleg_pruefen", lambda *a, **k: True)
        zeichen = f"{int(self.server.time.time()) + 50}.x"
        with mock.patch.dict(os.environ, {"VIBEMIND_DESKTOP_NUR_GETIPPT": "1"}), self.dauert("beginnen", 50), \
                self.assertRaisesRegex(self.server.ToolError, "^start_zu_spaet: "):
            self.server.call_tool("desktop_task_start", {"task": "Öffne Word", "beleg": zeichen})

    def test_ist_die_datei_beim_schliessen_kurz_gesperrt_wird_es_noch_einmal_versucht(self) -> None:
        echt, versuche = self.server.aufgaben.beenden, []

        def beenden(*a, **k):
            versuche.append(1)
            if len(versuche) == 1:
                raise PermissionError("gesperrt")
            return echt(*a, **k)

        self.ersetzen(self.server.aufgaben, "beenden", beenden)
        self.ersetzen(self.server.time, "sleep", lambda s: None)
        with self.dauert("beginnen", 161), self.assertRaisesRegex(self.server.ToolError, "^start_zu_spaet: "):
            self.server.call_tool("desktop_task_start", {"task": "Öffne Word"})
        self.assertEqual((self.server.aufgaben.letzte()["zustand"], len(versuche)), ("abgebrochen", 2))

    def test_ist_die_datei_beim_schliessen_kurz_nicht_lesbar_wird_es_noch_einmal_versucht(self) -> None:
        echt, versuche = Path.read_text, []

        def lesen(pfad, *a, **k):
            if pfad.name.startswith("dt-"):
                versuche.append(1)
                if len(versuche) <= 2:
                    raise PermissionError("gesperrt")
            return echt(pfad, *a, **k)

        self.ersetzen(self.server.time, "sleep", lambda s: None)
        with self.dauert("beginnen", 161), mock.patch.object(Path, "read_text", lesen), \
                self.assertRaisesRegex(self.server.ToolError, "^start_zu_spaet: "):
            self.server.call_tool("desktop_task_start", {"task": "Öffne Word"})
        self.assertEqual((self.server.aufgaben.letzte()["zustand"], len(versuche)), ("abgebrochen", 3))


class SendezeitTests(ZuSpaetBasis):
    """Der handelnde Aufruf wartet nur, solange das Gehirn noch auf die Antwort wartet."""

    def setUp(self) -> None:
        super().setUp()
        self.grenzen: list = []        # (Methode, Zeitgrenze) an ``urlopen``, also hinter dem echten ``_http``
        self.wanduhr = 1_800_000_000.0
        self.ersetzen(self.server.time, "time", lambda: self.wanduhr)
        self.ersetzen(self.server, "beleg_pruefen", lambda *a, **k: True)
        self.ersetzen(self.server, "_http", self.echtes_http)
        self.ersetzen(self.server.urllib.request, "urlopen", self.urlopen)

    def urlopen(self, request, *, timeout):
        self.grenzen.append((request.get_method(), timeout))
        raise TimeoutError      # die Grenze läuft ab, ohne dass der Test wartet

    def schritt(self, vorher: float, **zeiten) -> dict:
        """Ein Klick innerhalb einer Aufgabe. ``vorher``: Sekunden vom Eingang bis zum Senden."""
        self.wanduhr += 1       # Kennungen sind sekundengenau
        kennung = self.aufgabe()
        with self.warten(vorher, **zeiten) as beleg:
            schritt = self.server.call_tool("desktop_task_step", {
                "task_id": kennung, "action": "click", "x": 5, "y": 5, "why": "x", **beleg})["schritt"]
        self.server.aufgaben.beenden(kennung, zustand="abgebrochen", ergebnis="")
        return schritt

    def hand(self, vorher: float, **zeiten) -> dict:
        self.wanduhr += 1
        with self.warten(vorher, **zeiten) as beleg:
            return self.server.call_tool("desktop_hand_klick", {"x": 5, "y": 6, **beleg})

    @contextlib.contextmanager
    def warten(self, vorher: float, *, beleg: bool = False, hier: float = 0.0, fenster: float = 0.0):
        """Ohne Beleg vergeht ``vorher`` beim Buchen; mit Beleg schon in der Schlange davor (es steht im Zeichen) und
        ``hier`` zusätzlich beim Buchen. ``fenster`` ist die Dauer der letzten Prüfung, nach der Frage nach der Frist."""
        def punkt(aktiv, art, an_dienst):
            self.jetzt += fenster

        def unter(x, y):
            self.jetzt += fenster
            return {"hwnd": 7, "titel": "Notizen", "programm": "editor"}

        with mock.patch.dict(os.environ, {"VIBEMIND_DESKTOP_NUR_GETIPPT": "1" if beleg else ""}), \
                mock.patch.object(self.server, "_punkt_pruefen", punkt), \
                mock.patch.object(self.server.blick, "fenster_unter_punkt", unter), \
                self.dauert("schritt_beginnen", hier if beleg else vorher):
            yield {"beleg": f"{int(self.wanduhr - vorher)}.x"} if beleg else {}

    def test_die_zeitgrenze_ist_der_rest_bis_55_sekunden_nach_dem_eingang(self) -> None:
        for ruf in (self.schritt, self.hand):
            for beleg in (False, True):
                for vorher, grenze in ((0, 30), (25, 30), (26, 29), (40, 15), (45, 10)):
                    with self.subTest(ruf.__name__, beleg=beleg, vorher=vorher):
                        self.grenzen.clear()
                        self.assertIs(ruf(vorher, beleg=beleg)["echt"], True)
                        self.assertEqual(self.grenzen, [("POST", grenze)])

    def test_die_schlange_davor_und_die_zeit_hier_zaehlen_zusammen(self) -> None:
        for ruf in (self.schritt, self.hand):
            with self.subTest(ruf.__name__):
                self.grenzen.clear()
                ruf(20, beleg=True, hier=20)
                self.assertEqual(self.grenzen, [("POST", 15)])

    def test_laeuft_die_kuerzere_grenze_ab_ist_der_ausgang_ungewiss(self) -> None:
        schritt = self.schritt(40)
        self.assertEqual((schritt["ok"], schritt["echt"]), (False, True))
        self.assertTrue(schritt["meldung"].startswith("schritt_ungewiss: "), schritt["meldung"])
        stand = self.hand(40)
        self.assertEqual((stand["ok"], stand["echt"], stand["grund"]), (False, True, "klick_ungewiss"))

    def test_auch_nach_einer_langsamen_letzten_pruefung_ist_die_grenze_nie_null_oder_weniger(self) -> None:
        for ruf in (self.schritt, self.hand):
            for fenster in (15, 30):       # beim Senden sind 55 oder 70 s vergangen
                with self.subTest(ruf.__name__, fenster=fenster):
                    self.grenzen.clear()
                    self.assertIs(ruf(40, fenster=fenster)["echt"], True)
                    self.assertEqual(self.grenzen, [("POST", 1)])

    def test_wer_nur_liest_behaelt_seine_zeiten(self) -> None:
        self.ersetzen(self.server, "_bildschirm_gesperrt", lambda: False)
        for werkzeug, angaben, grenze in (("desktop_find", {"text": "x"}, ("POST", self.server.SCHRITT_TIMEOUT)),
                                          ("desktop_screenshot", {}, ("GET", self.server.LESE_TIMEOUT))):
            with self.subTest(werkzeug):
                self.grenzen.clear()
                with self.assertRaises(self.server.ToolError):
                    self.server.call_tool(werkzeug, angaben)
                self.assertEqual(self.grenzen, [grenze])


if __name__ == "__main__":
    unittest.main()
