"""Antwortet der Dienst zu spät, hat das Gehirn schon aufgegeben: Dann bleibt keine Aufgabe offen und kein Klick folgt.

Vorbild ist der 23.12.2026: Das Anlegen der Aufgabendatei dauerte bei überlasteter Platte fast drei Minuten.
Kein Test klickt, tippt oder startet etwas. Texte und Titel sind erfunden.
"""

from __future__ import annotations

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


class ZuSpaetTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
