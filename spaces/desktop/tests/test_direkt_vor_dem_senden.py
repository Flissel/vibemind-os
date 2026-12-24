"""Unmittelbar vor dem Senden wird noch einmal gelesen, was sich während der Fensterprüfung geändert haben kann.

Die Prüfung des aktiven Fensters dauert bis zu 45 s. In dieser Zeit kann der Not-Aus gesetzt, die Aufgabe beendet oder
das Fenster gewechselt worden sein. Kein Test klickt, tippt oder startet etwas: Desktop-Dienst und Fensterlage sind
ersetzt. Titel und Namen sind erfunden.
"""

from __future__ import annotations

import contextlib
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SERVER_PATH = Path(__file__).resolve().parents[1] / "mcp_server.py"
GEPRUEFT, ANDERES = 4711, 9001
TASTATUR = ({"action": "type", "text": "hallo"}, {"action": "key", "key": "enter"},
            {"action": "hotkey", "keys": ["ctrl", "s"]})
MAUS = ({"action": "click", "x": 1, "y": 2}, {"action": "scroll", "direction": "down", "amount": 1})
APPS = ({"action": "vorholen", "programm": "editor"}, {"action": "oeffnen", "programm": "editor"})


def load_server():
    spec = importlib.util.spec_from_file_location("spaces_desktop_mcp_server_direkt", SERVER_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Aufbau(unittest.TestCase):
    def setUp(self) -> None:
        self.server = load_server()
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.ordner = Path(ordner.name)
        env = mock.patch.dict(os.environ, {"VIBEMIND_DESKTOP_AUFGABEN_DIR": ordner.name,
                                           "VIBEMIND_DESKTOP_AUSFUEHREN": "1", "VIBEMIND_DESKTOP_NUR_GETIPPT": ""})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("DESKTOP_AUTOMATION_URL", None)
        self.posts: list = []
        self.gestartet: list = []
        self.waehrend = lambda: None      # geschieht, während die Prüfung läuft
        self.dienst_hwnd: object = GEPRUEFT
        self.dienst_titel, self.elemente = "Notizen", []
        self.vorn: object = self.fenster()
        self.unter: object = self.fenster()

        def dienst(method, pfad, body=None, *, timeout):
            if method == "POST":
                self.posts.append((pfad, body))
                return {"success": True}
            self.waehrend()
            return {"success": True, "window": {"title": self.dienst_titel, "hwnd": self.dienst_hwnd},
                    "elements": self.elemente}

        def ausfuehren(programm, modus, **_):
            self.gestartet.append((programm, modus))
            return {"getan": "vorgeholt", "fenster_da": True, "vorn": True, "gesperrt_uebersprungen": 0}

        for ziel, name, wert in ((self.server, "_http", dienst),
                                 (self.server.app_start, "ausfuehren", ausfuehren),
                                 (self.server.blick, "vordergrund", lambda: self.vorn),
                                 (self.server.blick, "sichtbare_fenster", lambda: []),
                                 (self.server.blick, "programm_aus_pid", lambda pid: "editor"),
                                 (self.server.blick, "fenster_unter_punkt", lambda x, y: self.unter),
                                 (self.server.blick, "mauszeiger", lambda: (5, 6)),
                                 (self.server.blick, "verdeckt_von", lambda hwnd: None)):
            self.ersetzen(ziel, name, wert)

    def ersetzen(self, ziel, name, wert) -> None:
        p = mock.patch.object(ziel, name, wert)
        p.start()
        self.addCleanup(p.stop)

    @staticmethod
    def fenster(hwnd: object = GEPRUEFT, titel: str = "Notizen", programm: str = "editor") -> dict:
        return {"hwnd": hwnd, "titel": titel, "programm": programm, "pid": 1, "monitor": 1}

    def aufgabe(self) -> str:
        """Eine neue Aufgabe, in der eben hingesehen wurde; die vorige verschwindet (Kennungen sind sekundengenau)."""
        for alt in self.ordner.glob("dt-*.json"):
            alt.unlink()
        self.stop_weg()
        kennung = self.server.call_tool("desktop_task_start", {"task": "Probe"})["id"]
        self.server.aufgaben.hingesehen()
        self.posts.clear()
        self.gestartet.clear()
        return kennung

    def stop(self) -> None:
        (self.ordner / "STOP").write_text("", encoding="utf-8")

    def stop_weg(self) -> None:
        (self.ordner / "STOP").unlink(missing_ok=True)

    def buch(self, kennung: str) -> dict:
        return json.loads((self.ordner / f"{kennung}.json").read_text(encoding="utf-8"))

    def schritt(self, kennung: str, angaben: dict) -> dict:
        return self.server.call_tool("desktop_task_step", {"task_id": kennung, **angaben})["schritt"]

    def nach(self, ziel, name: str):
        """Lässt ``waehrend`` nach dieser Funktion laufen (für Wege ohne Fensterprüfung)."""
        echt = getattr(ziel, name)

        def danach(*a, **k):
            ergebnis = echt(*a, **k)
            self.waehrend()
            return ergebnis

        return mock.patch.object(ziel, name, danach)

    def dabei(self, angaben: dict):
        """``waehrend`` läuft bei der Fensterprüfung; App-Schritte haben keine, dort nach dem Buchen."""
        return self.nach(self.server.aufgaben, "schritt_beginnen") if angaben in APPS else contextlib.nullcontext()

    def nichts_gesendet(self, kennung: str, meldung: str) -> None:
        self.assertEqual((self.posts, self.gestartet), ([], []))
        letzter = self.buch(kennung)["schritte"][-1]
        self.assertEqual((letzter["ok"], letzter["echt"]), (False, False))
        self.assertTrue(letzter["meldung"].startswith(meldung), letzter["meldung"])


class NotAusTests(Aufbau):
    """Punkt 3: Not-Aus, Zustand und Laufzeit gelten im Moment des Sendens."""

    def test_not_aus_waehrend_der_pruefung_haelt_jede_handelnde_art_an(self) -> None:
        self.waehrend = self.stop
        for angaben in TASTATUR + MAUS:
            with self.subTest(angaben["action"]):
                kennung = self.aufgabe()
                with self.assertRaisesRegex(self.server.ToolError, "^not_aus: die Datei STOP"):
                    self.schritt(kennung, angaben)
                self.nichts_gesendet(kennung, "not_aus: ")
                self.assertEqual(self.buch(kennung)["zustand"], "laeuft")   # beendet wird sie vom Gehirn

    def test_not_aus_nach_dem_buchen_haelt_auch_die_app_schritte_an(self) -> None:
        self.waehrend = self.stop
        for angaben in APPS:
            with self.subTest(angaben["action"]):
                kennung = self.aufgabe()
                with self.dabei(angaben), \
                        self.assertRaisesRegex(self.server.ToolError, "^not_aus: "):
                    self.schritt(kennung, angaben)
                self.nichts_gesendet(kennung, "not_aus: ")

    def test_auch_im_trockenlauf(self) -> None:
        self.waehrend = self.stop
        with mock.patch.dict(os.environ, {"VIBEMIND_DESKTOP_AUSFUEHREN": ""}):
            for angaben in TASTATUR + MAUS + APPS:
                with self.subTest(angaben["action"]):
                    kennung = self.aufgabe()
                    with self.dabei(angaben), \
                            self.assertRaisesRegex(self.server.ToolError, "^not_aus: "):
                        self.schritt(kennung, angaben)
                    self.nichts_gesendet(kennung, "not_aus: ")

    def test_wurde_die_aufgabe_waehrend_der_pruefung_beendet_geht_nichts_hinaus(self) -> None:
        for angaben in TASTATUR + MAUS + APPS:
            with self.subTest(angaben["action"]):
                kennung = self.aufgabe()
                self.waehrend = lambda kennung=kennung: (
                    self.server.aufgaben.lesen(kennung)["zustand"] == "laeuft"
                    and self.server.aufgaben.beenden(kennung, zustand="abgebrochen", ergebnis="von Hand"))
                with self.dabei(angaben), \
                        self.assertRaisesRegex(self.server.ToolError, "^aufgabe_beendet: Zustand ist abgebrochen"):
                    self.schritt(kennung, angaben)
                self.nichts_gesendet(kennung, "aufgabe_beendet: ")
                self.assertEqual(self.buch(kennung)["ergebnis"], "von Hand")

    def test_laeuft_die_zeit_waehrend_der_pruefung_ab_geht_nichts_hinaus(self) -> None:
        for angaben in TASTATUR + MAUS:
            with self.subTest(angaben["action"]):
                kennung = self.aufgabe()
                with mock.patch.object(self.server.aufgaben, "LAUFZEIT_SEKUNDEN", 600):
                    def ablaufen():
                        self.server.aufgaben.LAUFZEIT_SEKUNDEN = -1
                        self.stop()   # Beendet geht vor Not-Aus
                    self.waehrend = ablaufen
                    with self.assertRaisesRegex(self.server.ToolError, "^aufgabe_beendet: Zustand ist abgelaufen"):
                        self.schritt(kennung, angaben)
                self.nichts_gesendet(kennung, "aufgabe_beendet: ")

    def test_ist_das_aufgabenbuch_unlesbar_geht_nichts_hinaus(self) -> None:
        kennung = self.aufgabe()
        self.waehrend = lambda: (self.ordner / f"{kennung}.json").write_text("{kaputt", encoding="utf-8")
        with self.assertRaisesRegex(self.server.ToolError, "^aufgabenbuch_unlesbar"):
            self.schritt(kennung, {"action": "key", "key": "enter"})
        self.assertEqual(self.posts, [])

    def test_laesst_sich_der_zustand_wegen_der_platte_nicht_lesen_geht_nichts_hinaus(self) -> None:
        for angaben in ({"action": "key", "key": "enter"}, APPS[0]):
            kennung = self.aufgabe()
            with mock.patch.object(self.server.aufgaben, "noch_erlaubt", side_effect=PermissionError("belegt")), \
                    self.assertRaisesRegex(self.server.ToolError, "^aufgabenbuch_unlesbar"):
                self.schritt(kennung, angaben)
            self.nichts_gesendet(kennung, "aufgabenbuch_unlesbar")

    def test_warten_und_vermerk_bleiben_wie_sie_waren(self) -> None:
        self.waehrend = self.stop
        self.ersetzen(self.server.time, "sleep", lambda s: self.stop())
        for angaben in ({"action": "wait", "seconds": 0}, {"action": "note", "text": "Vermerk"}):
            kennung = self.aufgabe()
            with self.nach(self.server.aufgaben, "schritt_beginnen"):
                s = self.schritt(kennung, angaben)
            self.assertEqual((s["ok"], s["echt"]), (True, False), angaben)

    def test_ohne_aenderung_geht_jeder_schritt_genau_einmal_hinaus(self) -> None:
        for angaben in TASTATUR + MAUS + APPS:
            with self.subTest(angaben["action"]):
                s = self.schritt(self.aufgabe(), angaben)
                self.assertEqual((s["ok"], s["echt"]), (True, True), s["meldung"])
                self.assertEqual(len(self.posts) + len(self.gestartet), 1)

    def test_dauert_das_lesen_des_zustands_zu_lang_geht_nichts_hinaus(self) -> None:
        # Bei ueberlasteter Platte dauert auch das Lesen: Die Frist gilt danach, nicht davor.
        zeit = [1000.0]
        self.ersetzen(self.server, "_uhr", lambda: zeit[0])
        for angaben in ({"action": "click", "x": 1, "y": 2}, APPS[0]):
            kennung = self.aufgabe()
            echt = self.server.aufgaben.noch_erlaubt

            def langsam(*a, **k):
                echt(*a, **k)
                zeit[0] += 161

            with mock.patch.object(self.server.aufgaben, "noch_erlaubt", langsam):
                s = self.schritt(kennung, angaben)
            self.assertTrue(s["meldung"].startswith("schritt_zu_spaet: "), s["meldung"])
            self.nichts_gesendet(kennung, "schritt_zu_spaet: ")

    def test_der_punkt_wird_nach_dem_lesen_des_zustands_geprueft(self) -> None:
        # Sonst laege zwischen der Pruefung des Punkts und dem Klick das Lesen von der Platte.
        kennung = self.aufgabe()
        echt = self.server.aufgaben.noch_erlaubt

        def dabei_wechselt_das_fenster(*a, **k):
            echt(*a, **k)
            self.unter = self.fenster(ANDERES)

        with mock.patch.object(self.server.aufgaben, "noch_erlaubt", dabei_wechselt_das_fenster):
            self.schritt(kennung, {"action": "click", "x": 1, "y": 2})
        self.nichts_gesendet(kennung, "punkt_verdeckt: ")

    # ── Hand-Klick und App-Start ────────────────────────────────────────────

    def test_hand_klick_not_aus_unmittelbar_vor_dem_senden(self) -> None:
        self.waehrend = self.stop
        with self.nach(self.server.aufgaben, "schritt_beginnen"):
            stand = self.server.call_tool("desktop_hand_klick", {"x": 1, "y": 2})
        self.assertEqual((stand["ok"], stand["echt"], stand["grund"]), (False, False, "not_aus"))
        self.nichts_gesendet(stand["task_id"], "not_aus: ")
        buch = self.buch(stand["task_id"])
        self.assertEqual((buch["zustand"], buch["ergebnis"]), ("fehlgeschlagen", "Hand: Klick abgelehnt (not_aus)"))

    def hand_klick(self, ziel, name: str, waehrend) -> tuple[dict, dict]:
        """Ein Hand-Klick, bei dem nach ``name`` etwas geschieht: (Antwort, Buch). Vorige Aufgaben verschwinden."""
        self.stop_weg()
        for alt in self.ordner.glob("dt-*.json"):  # Kennungen sind sekundengenau
            alt.unlink()
        self.waehrend = waehrend
        with self.nach(ziel, name):
            stand = self.server.call_tool("desktop_hand_klick", {"x": 1, "y": 2})
        return stand, self.buch(stand["task_id"])

    def von_aussen_beenden(self) -> None:
        self.server.aufgaben.beenden(self.server.aufgaben.letzte()["id"], zustand="abgebrochen", ergebnis="von Hand")

    def test_hand_klick_wird_die_aufgabe_nach_dem_buchen_beendet_geht_nichts_hinaus(self) -> None:
        for schalter in ("1", ""):
            with self.subTest(ausfuehren=schalter), mock.patch.dict(os.environ, {"VIBEMIND_DESKTOP_AUSFUEHREN": schalter}):
                stand, buch = self.hand_klick(self.server.aufgaben, "schritt_beginnen", self.von_aussen_beenden)
                self.assertEqual((stand["ok"], stand["echt"], stand["grund"]), (False, False, "aufgabe_beendet"))
                self.nichts_gesendet(stand["task_id"], "aufgabe_beendet: Zustand ist abgebrochen")
                self.assertEqual((buch["zustand"], buch["ergebnis"]), ("abgebrochen", "von Hand"))  # fremdes Ende gilt

    def test_hand_klick_laeuft_die_aufgabe_nach_dem_buchen_ab_geht_nichts_hinaus(self) -> None:
        self.ersetzen(self.server.aufgaben, "LAUFZEIT_SEKUNDEN", 600)
        stand, buch = self.hand_klick(self.server.aufgaben, "schritt_beginnen",
                                      lambda: setattr(self.server.aufgaben, "LAUFZEIT_SEKUNDEN", -1))
        self.assertEqual((stand["ok"], stand["echt"], stand["grund"]), (False, False, "aufgabe_beendet"))
        self.nichts_gesendet(stand["task_id"], "aufgabe_beendet: Zustand ist abgelaufen")
        self.assertEqual(buch["zustand"], "abgelaufen")

    def test_hand_klick_ist_die_aufgabendatei_vor_dem_senden_nicht_lesbar_geht_nichts_hinaus(self) -> None:
        for fehler in (PermissionError("C:/geheim"),
                       self.server.aufgaben.AufgabenFehler("aufgabenbuch_unlesbar: die Datei der Aufgabe ist nicht lesbar")):
            with self.subTest(type(fehler).__name__), \
                    mock.patch.object(self.server.aufgaben, "noch_erlaubt", side_effect=fehler):
                stand, buch = self.hand_klick(self.server.aufgaben, "schritt_beginnen", lambda: None)
                self.assertEqual((stand["ok"], stand["echt"], stand["grund"]), (False, False, "aufgabenbuch_unlesbar"))
                self.nichts_gesendet(stand["task_id"], "aufgabenbuch_unlesbar: ")
                self.assertEqual(buch["zustand"], "fehlgeschlagen")
                self.assertNotIn("geheim", json.dumps([stand, buch]))

    def test_hand_klick_wechselt_das_fenster_waehrend_stop_gelesen_wird_geht_nichts_hinaus(self) -> None:
        # Bei ueberlasteter Platte dauert das Lesen lange: Das Fenster zaehlt danach, nicht davor.
        for unter, grund in ((self.fenster(ANDERES, "Beispielbank - Banking"), "gesperrt"), (None, "fenster_unlesbar")):
            with self.subTest(grund):
                self.unter = self.fenster()
                stand, buch = self.hand_klick(self.server.aufgaben, "noch_erlaubt",
                                              lambda unter=unter: setattr(self, "unter", unter))
                self.assertEqual((stand["ok"], stand["echt"], stand["grund"]), (False, False, grund))
                self.nichts_gesendet(stand["task_id"], f"{grund}: ")
                self.assertEqual(buch["zustand"], "fehlgeschlagen")
                self.assertNotIn("Beispielbank", json.dumps([stand, buch]))

    def test_hand_klick_prueft_erst_das_buch_dann_die_frist_zuletzt_das_fenster(self) -> None:
        folge: list = []
        for ziel, name in ((self.server.aufgaben, "noch_erlaubt"), (self.server, "_zu_spaet"),
                           (self.server.blick, "fenster_unter_punkt"), (self.server, "_http")):
            echt = getattr(ziel, name)
            self.ersetzen(ziel, name, lambda *a, echt=echt, name=name, **k: (folge.append(name), echt(*a, **k))[1])
        self.assertIs(self.server.call_tool("desktop_hand_klick", {"x": 1, "y": 2})["ok"], True)
        self.assertEqual(folge, ["noch_erlaubt", "_zu_spaet", "fenster_unter_punkt", "_http"])

    def test_app_not_aus_unmittelbar_vor_dem_start(self) -> None:
        self.waehrend = self.stop
        with self.nach(self.server.aufgaben, "schritt_beginnen"):
            stand = self.server.call_tool("desktop_app", {"programm": "editor", "modus": "oeffnen"})
        self.assertEqual((stand["ok"], stand["echt"], stand["meldung"]), (False, False, self.server.aufgaben.NOT_AUS))
        self.nichts_gesendet(stand["task_id"], "not_aus: ")
        self.assertEqual(self.buch(stand["task_id"])["zustand"], "fehlgeschlagen")

    def test_app_mit_not_aus_heisst_nur_im_trockenlauf_trocken(self) -> None:
        # Das Gehirn versteht trocken, vorgeholt und gestartet; bei ok=False nimmt es den Grund aus der Meldung.
        self.waehrend = self.stop
        for schalter, getan in (("1", "nichts"), ("", "trocken")):
            self.stop_weg()
            for alt in self.ordner.glob("dt-*.json"):  # Kennungen sind sekundengenau
                alt.unlink()
            with mock.patch.dict(os.environ, {"VIBEMIND_DESKTOP_AUSFUEHREN": schalter}), \
                    self.nach(self.server.aufgaben, "schritt_beginnen"):
                stand = self.server.call_tool("desktop_app", {"programm": "editor", "modus": "oeffnen"})
            self.assertEqual((stand["ok"], stand["getan"]), (False, getan))
            self.assertEqual(self.gestartet, [])

    def stop_unlesbar(self) -> None:
        self.ersetzen(self.server.aufgaben, "not_aus", mock.Mock(side_effect=PermissionError("belegt")))

    def test_ist_stop_beim_zweiten_lesen_nicht_lesbar_wird_nicht_geklickt_und_nichts_bleibt_offen(self) -> None:
        self.waehrend = self.stop_unlesbar
        with self.nach(self.server.aufgaben, "schritt_beginnen"):
            stand = self.server.call_tool("desktop_hand_klick", {"x": 1, "y": 2})
        self.assertEqual((stand["ok"], stand["echt"], stand["grund"]), (False, False, "aufgabenbuch_unlesbar"))
        self.nichts_gesendet(stand["task_id"], "aufgabenbuch_unlesbar: ")
        self.assertEqual(self.buch(stand["task_id"])["zustand"], "fehlgeschlagen")

    def test_ist_stop_beim_zweiten_lesen_nicht_lesbar_startet_keine_app_und_die_meldung_stimmt(self) -> None:
        self.waehrend = self.stop_unlesbar
        with self.nach(self.server.aufgaben, "schritt_beginnen"):
            stand = self.server.call_tool("desktop_app", {"programm": "editor", "modus": "oeffnen"})
        self.assertEqual((stand["ok"], stand["echt"], stand["meldung"]), (False, False, self.server.BUCH_UNLESBAR))
        self.nichts_gesendet(stand["task_id"], "aufgabenbuch_unlesbar: ")
        self.assertEqual(self.buch(stand["task_id"])["zustand"], "fehlgeschlagen")


class BuchUnlesbarTests(Aufbau):
    """Ist STOP beim Buchen des Schritts nicht lesbar, wird nicht gehandelt, und die Aufgabe bleibt nicht offen."""

    AUFRUFE = (("desktop_app", {"programm": "editor", "modus": "oeffnen"}),
               ("desktop_hand_klick", {"x": 1, "y": 2}))

    def setUp(self) -> None:
        super().setUp()
        self.ersetzen(self.server.time, "sleep", lambda s: None)

    def ruf(self, werkzeug: str, angaben: dict) -> dict:
        """STOP ist beim Anlegen der Aufgabe lesbar, danach nicht mehr."""
        for alt in self.ordner.glob("dt-*.json"):
            alt.unlink()
        with mock.patch.object(self.server.aufgaben, "not_aus", side_effect=self.stop_lesen):
            return self.server.call_tool(werkzeug, angaben)

    def stop_lesen(self, env=None) -> bool:
        if list(self.ordner.glob("dt-*.json")):
            raise PermissionError("C:/geheim/STOP")
        return False

    def grund(self, stand: dict) -> str:
        return stand.get("grund") or stand["meldung"]

    def test_es_wird_nicht_gehandelt_und_die_aufgabe_ist_fehlgeschlagen(self) -> None:
        for werkzeug, angaben in self.AUFRUFE:
            with self.subTest(werkzeug):
                stand = self.ruf(werkzeug, angaben)
                self.assertEqual((stand["ok"], stand["echt"]), (False, False))
                self.assertTrue(self.grund(stand).startswith("aufgabenbuch_unlesbar"), stand)
                self.assertEqual((self.posts, self.gestartet), ([], []))
                buch = self.buch(stand["task_id"])
                self.assertEqual((buch["zustand"], buch["schritte"]), ("fehlgeschlagen", []))
                self.assertIn("aufgabenbuch_unlesbar", buch["ergebnis"])
                self.assertNotIn("geheim", json.dumps([stand, buch]))
        self.assertEqual(self.ruf("desktop_app", self.AUFRUFE[0][1])["meldung"], self.server.BUCH_UNLESBAR)

    def test_haelt_nur_kurz_jemand_die_datei_wird_das_beenden_wiederholt(self) -> None:
        for werkzeug, angaben in self.AUFRUFE:
            with self.subTest(werkzeug):
                echt, versuche = self.server.aufgaben.beenden, []

                def beenden(*a, **k):
                    versuche.append(1)
                    if len(versuche) < 3:
                        raise PermissionError("C:/geheim")
                    return echt(*a, **k)

                with mock.patch.object(self.server.aufgaben, "beenden", beenden):
                    stand = self.ruf(werkzeug, angaben)
                self.assertEqual((len(versuche), self.buch(stand["task_id"])["zustand"]), (3, "fehlgeschlagen"))

    def test_scheitert_auch_das_beenden_kommt_nur_die_eigene_meldung_an(self) -> None:
        for werkzeug, angaben in self.AUFRUFE:
            with self.subTest(werkzeug), \
                    mock.patch.object(self.server.aufgaben, "beenden", side_effect=PermissionError("C:/geheim")):
                stand = self.ruf(werkzeug, angaben)
                self.assertEqual((stand["ok"], stand["echt"]), (False, False))
                self.assertTrue(self.grund(stand).startswith("aufgabenbuch_unlesbar"), stand)
                self.assertNotIn("geheim", json.dumps(stand))
                self.assertEqual((self.posts, self.gestartet), ([], []))

    def test_ist_das_buch_erst_nach_dem_handeln_unlesbar_heisst_es_nicht_es_sei_nichts_geschehen(self) -> None:
        for werkzeug, angaben in self.AUFRUFE:
            with self.subTest(werkzeug), \
                    mock.patch.object(self.server.aufgaben, "schritt_abschliessen", side_effect=PermissionError("C:/geheim")):
                for alt in self.ordner.glob("dt-*.json"):
                    alt.unlink()
                stand = self.server.call_tool(werkzeug, angaben)
                self.assertEqual((stand["ok"], stand["echt"]), (True, True))
                self.assertNotIn("aufgabenbuch_unlesbar", json.dumps(stand))
                self.assertEqual(self.buch(stand["task_id"])["zustand"], "fertig")
        self.assertEqual((len(self.gestartet), len(self.posts)), (1, 1))

    def lesen_scheitert(self, mal: int) -> list:
        """Die nächsten ``mal`` Leseversuche an einer Aufgabendatei scheitern, als hielte sie jemand fest."""
        echt, noch = Path.read_text, [mal]

        def lesen(pfad, *a, **k):
            if pfad.name.startswith("dt-") and noch[0] > 0:
                noch[0] -= 1
                raise PermissionError("C:/geheim")
            return echt(pfad, *a, **k)

        self.ersetzen(Path, "read_text", lesen)
        return noch

    def neu(self) -> None:
        for alt in self.ordner.glob("dt-*.json"):
            alt.unlink()
        self.stop_weg()

    def test_ist_die_datei_beim_beenden_kurz_nicht_lesbar_wird_es_wiederholt(self) -> None:
        for werkzeug, angaben in self.AUFRUFE:
            with self.subTest(werkzeug):
                self.neu()
                noch: list = []
                self.waehrend = lambda: noch.append(self.lesen_scheitert(2))
                with self.nach(self.server.aufgaben, "schritt_abschliessen"):
                    stand = self.server.call_tool(werkzeug, angaben)
                self.assertEqual((stand["ok"], stand["echt"], noch), (True, True, [[0]]))
                self.assertEqual(self.buch(stand["task_id"])["zustand"], "fertig")

    def test_bleibt_die_datei_beim_beenden_unlesbar_endet_es_nach_fuenf_versuchen(self) -> None:
        for werkzeug, angaben in self.AUFRUFE:
            with self.subTest(werkzeug):
                self.neu()
                noch: list = []
                self.waehrend = lambda: noch.append(self.lesen_scheitert(9))
                with self.nach(self.server.aufgaben, "schritt_abschliessen"):
                    stand = self.server.call_tool(werkzeug, angaben)
                self.assertEqual((stand["ok"], stand["echt"], noch), (True, True, [[4]]))
                self.assertNotIn("aufgabenbuch_unlesbar", json.dumps(stand))
                noch[0][0] = 0

    def test_eine_schon_beendete_oder_unbekannte_aufgabe_wird_nicht_wiederholt(self) -> None:
        def beendet() -> None:
            kennung = self.server.aufgaben.letzte()["id"]
            self.server.aufgaben.beenden(kennung, zustand="abgebrochen", ergebnis="Stopp")

        def weg() -> None:
            next(self.ordner.glob("dt-*.json")).unlink()

        schlaf = mock.Mock()
        self.ersetzen(self.server.time, "sleep", schlaf)
        for werkzeug, angaben in self.AUFRUFE:
            for dazwischen in (beendet, weg):
                with self.subTest(werkzeug, dazwischen=dazwischen.__name__):
                    self.neu()
                    self.waehrend = dazwischen
                    with self.nach(self.server.aufgaben, "schritt_abschliessen"):
                        stand = self.server.call_tool(werkzeug, angaben)
                    self.assertEqual((stand["ok"], stand["echt"]), (True, True))
                    schlaf.assert_not_called()
                    if dazwischen is beendet:
                        self.assertEqual(self.buch(stand["task_id"])["ergebnis"], "Stopp")

    ENDE = {"state": "fertig", "result": "Erledigt."}

    def test_das_werkzeug_zum_beenden_wiederholt_bei_kurzem_lesefehler(self) -> None:
        kennung = self.aufgabe()
        noch = self.lesen_scheitert(2)
        stand = self.server.call_tool("desktop_task_finish", {"task_id": kennung, **self.ENDE})
        self.assertEqual(noch, [0])
        self.assertEqual(stand, self.buch(kennung))
        self.assertEqual((stand["zustand"], stand["ergebnis"]), ("fertig", "Erledigt."))

    def test_das_werkzeug_zum_beenden_behaelt_seine_fehlermeldungen(self) -> None:
        schlaf = mock.Mock()
        self.ersetzen(self.server.time, "sleep", schlaf)
        kennung = self.aufgabe()
        for angaben, meldung in (({"task_id": "dt-20260101-000000-abcdef"}, "aufgabe_unbekannt: keine Aufgabe mit dieser Kennung"),
                                 ({"task_id": kennung, "state": "offen"},
                                  "eingabe_ungueltig: zustand muss fertig, fehlgeschlagen oder abgebrochen sein"),
                                 ({"task_id": kennung}, None),
                                 ({"task_id": kennung}, "aufgabe_beendet: Zustand ist fertig")):
            with self.subTest(meldung):
                if meldung is None:
                    self.server.call_tool("desktop_task_finish", {**self.ENDE, **angaben})
                    continue
                with self.assertRaises(self.server.ToolError) as fehler:
                    self.server.call_tool("desktop_task_finish", {**self.ENDE, **angaben})
                self.assertEqual(str(fehler.exception), meldung)
        schlaf.assert_not_called()
        kennung = self.aufgabe()
        noch = self.lesen_scheitert(9)
        with self.assertRaises(self.server.ToolError) as fehler:
            self.server.call_tool("desktop_task_finish", {"task_id": kennung, **self.ENDE})
        self.assertEqual((str(fehler.exception), noch, schlaf.call_count),
                         ("aufgabenbuch_unlesbar: die Datei der Aufgabe ist nicht lesbar", [4], 4))
        noch[0] = 0
        with mock.patch.object(self.server.aufgaben.os, "replace", side_effect=PermissionError("C:/geheim")), \
                self.assertRaises(self.server.ToolError) as fehler:
            self.server.call_tool("desktop_task_finish", {"task_id": kennung, **self.ENDE})
        self.assertEqual(str(fehler.exception), self.server.BUCH_UNLESBAR)

    def gesperrter_schritt(self, nach: str, dazwischen) -> str:
        """Ein Klick auf ein gesperrtes Fenster; ``dazwischen`` geschieht direkt nach der Buchfunktion ``nach``."""
        kennung = self.aufgabe()
        self.waehrend = dazwischen
        with mock.patch.object(self.server, "_fenster_pruefen", lambda: (None, {"grund": "fenster"})), \
                self.nach(self.server.aufgaben, nach), self.assertRaises(self.server.ToolError) as fehler:
            self.schritt(kennung, MAUS[0])
        self.assertEqual(str(fehler.exception), f"gesperrt: {self.server.SCHRITT_GESPERRT} [grund=fenster]")
        self.assertEqual(self.posts, [])
        return kennung

    def test_ein_gesperrter_schritt_schliesst_die_aufgabe_auch_nach_kurzem_lesefehler(self) -> None:
        for nach in ("schritt_beginnen", "schritt_abschliessen"):   # trifft erst das Nachtragen oder nur das Beenden
            with self.subTest(nach):
                noch: list = []
                kennung = self.gesperrter_schritt(nach, lambda: noch.append(self.lesen_scheitert(3)))
                self.assertEqual(noch, [[0]])
                buch = self.buch(kennung)
                self.assertEqual((buch["zustand"], buch["ergebnis"]), ("abgebrochen", self.server.SCHRITT_GESPERRT))

    def test_scheitert_beim_gesperrten_schritt_das_beenden_ganz_bleibt_der_grund(self) -> None:
        for fehler in (PermissionError("C:/geheim"),
                       self.server.aufgaben.AufgabenFehler("aufgabenbuch_unlesbar: belegt")):
            with self.subTest(type(fehler).__name__):
                with mock.patch.object(self.server.aufgaben, "beenden", side_effect=fehler) as beenden:
                    self.gesperrter_schritt("schritt_abschliessen", lambda: None)
                self.assertEqual(beenden.call_count, 5)

    def test_ist_die_aufgabe_beim_gesperrten_schritt_schon_beendet_gilt_das_fremde_ende(self) -> None:
        schlaf = mock.Mock()
        self.ersetzen(self.server.time, "sleep", schlaf)
        kennung = self.gesperrter_schritt("schritt_abschliessen", lambda: self.server.aufgaben.beenden(
            self.server.aufgaben.letzte()["id"], zustand="abgebrochen", ergebnis="Stopp"))
        self.assertEqual(self.buch(kennung)["ergebnis"], "Stopp")
        schlaf.assert_not_called()

    def test_scheitert_nach_dem_handeln_das_lesen_beim_nachtragen_bleibt_der_wahre_ausgang(self) -> None:
        wege = {"desktop_app": (self.server.app_start, "ausfuehren"), "desktop_hand_klick": (self.server, "_http")}
        for werkzeug, angaben in self.AUFRUFE:
            with self.subTest(werkzeug):
                self.neu()
                self.waehrend = lambda: self.lesen_scheitert(1)
                with self.nach(*wege[werkzeug]):
                    stand = self.server.call_tool(werkzeug, angaben)
                self.assertEqual((stand["ok"], stand["echt"]), (True, True))
                self.assertEqual((stand.get("meldung"), stand.get("grund")),
                                 ("vorgeholt" if werkzeug == "desktop_app" else None, None))
                buch = self.buch(stand["task_id"])
                self.assertEqual(buch["zustand"], "fertig")
                self.assertNotIn("aufgabenbuch_unlesbar", json.dumps([stand, buch]))

    def test_scheitert_das_nachtragen_bleibt_der_genauere_grund_der_ablehnung(self) -> None:
        """Nichts getan, aber der Grund steht fest: Ein Fehler beim Nachtragen ersetzt ihn nicht."""
        app, klick = self.AUFRUFE
        fehler = (PermissionError("C:/geheim"),
                  self.server.aufgaben.AufgabenFehler("aufgabenbuch_unlesbar: die Datei der Aufgabe ist nicht lesbar"))
        stop = mock.Mock()      # erst beim zweiten Lesen da: nach dem Buchen, direkt vor dem Handeln
        faelle = (("not_aus", app, (self.server.aufgaben, "not_aus", stop)),
                  ("start_zu_spaet", app, (self.server, "_zu_spaet", lambda eingang: True)),
                  ("not_aus", klick, (self.server.aufgaben, "not_aus", stop)),
                  ("fenster_unlesbar", klick, (self.server.blick, "fenster_unter_punkt", lambda x, y: None)),
                  ("gesperrt", klick, (self.server.blick, "gesperrt", lambda programm, titel: True)))
        for grund, (werkzeug, angaben), (ziel, name, ersatz) in faelle:
            for ausnahme in fehler:
                with self.subTest(werkzeug, grund=grund, ausnahme=type(ausnahme).__name__):
                    self.neu()
                    stop.side_effect = [False] * (2 if werkzeug == "desktop_app" else 3) + [True]
                    with mock.patch.object(ziel, name, ersatz), \
                            mock.patch.object(self.server.aufgaben, "schritt_abschliessen", side_effect=ausnahme):
                        stand = self.server.call_tool(werkzeug, angaben)
                    self.assertEqual((stand["ok"], stand["echt"]), (False, False))
                    self.assertTrue(self.grund(stand).startswith(grund), stand)
                    buch = self.buch(stand["task_id"])
                    self.assertEqual(buch["zustand"], "fehlgeschlagen")
                    self.assertIn(grund, buch["ergebnis"])
                    self.assertNotIn("aufgabenbuch_unlesbar", json.dumps([stand, buch["ergebnis"]]))
        self.assertEqual((self.posts, self.gestartet), ([], []))


class NachtragenTests(Aufbau):
    """Ist gehandelt, steht der Ausgang fest: Ein Buch, das sich danach nicht schreiben lässt, macht daraus keine Ablehnung."""

    FORM = {"nr", "zeit", "art", "angaben", "ok", "echt", "meldung", "dauer_ms"}

    def setUp(self) -> None:
        super().setUp()
        self.schlaf = mock.Mock()
        self.ersetzen(self.server.time, "sleep", self.schlaf)
        self.noch = 0                  # so viele Schreibversuche scheitern noch
        self.stoerung = lambda: None   # geschieht, sobald der Schritt beim Desktop-Dienst (oder Programm) ist
        self.antwort: object = {"success": True}
        ersetzen, dienst, ausfuehren = os.replace, self.server._http, self.server.app_start.ausfuehren

        def tauschen(*a, **k):
            if self.noch > 0:
                self.noch -= 1
                raise PermissionError("C:/geheim")
            return ersetzen(*a, **k)

        def senden(method, pfad, body=None, *, timeout):
            ergebnis = dienst(method, pfad, body, timeout=timeout)
            if method != "POST":
                return ergebnis
            self.stoerung()
            if isinstance(self.antwort, Exception):
                raise self.antwort
            return self.antwort

        def starten(*a, **k):
            ergebnis = ausfuehren(*a, **k)
            self.stoerung()
            return ergebnis

        self.ersetzen(self.server.aufgaben.os, "replace", tauschen)
        self.ersetzen(self.server, "_http", senden)
        self.ersetzen(self.server.app_start, "ausfuehren", starten)

    def halten(self, mal: int):
        def stoerung() -> None:
            self.noch = mal
        return stoerung

    def test_haelt_nur_kurz_jemand_die_datei_steht_der_schritt_im_buch(self) -> None:
        self.stoerung = self.halten(4)
        for angaben in TASTATUR + MAUS + APPS:
            with self.subTest(angaben["action"]):
                kennung = self.aufgabe()
                self.schlaf.reset_mock()
                schritt = self.schritt(kennung, angaben)
                self.assertEqual(self.buch(kennung)["schritte"], [schritt])
                self.assertEqual((schritt["ok"], schritt["echt"], set(schritt)), (True, True, self.FORM))
                self.assertEqual(self.schlaf.call_args_list, [mock.call(0.2)] * 4)

    def test_bleibt_die_datei_gesperrt_kommt_der_feststehende_ausgang_trotzdem_an(self) -> None:
        for angaben in TASTATUR + MAUS + APPS:
            with self.subTest(angaben["action"]):
                kennung = self.aufgabe()
                self.stoerung = self.halten(9)
                antwort = self.server.call_tool("desktop_task_step", {"task_id": kennung, "why": "Grund", **angaben})
                self.assertEqual(self.noch, 4)      # fünf Versuche
                self.noch = 0
                schritt, [im_buch] = antwort["schritt"], self.buch(kennung)["schritte"]
                self.assertEqual((set(antwort), antwort["task_id"]), ({"task_id", "schritt"}, kennung))
                self.assertEqual(set(schritt), self.FORM | {"nicht_im_buch"})
                self.assertEqual((schritt["ok"], schritt["echt"], schritt["nicht_im_buch"]), (True, True, True))
                self.assertIsInstance(schritt["dauer_ms"], int)
                self.assertEqual((im_buch["ok"], im_buch["meldung"]), (None, "läuft"))
                for feld in ("nr", "zeit", "art", "angaben"):
                    self.assertEqual(schritt[feld], im_buch[feld])
                self.assertEqual(len(self.posts) + len(self.gestartet), 1)
                self.assertNotIn("geheim", json.dumps(antwort))

    def test_auch_ohne_datei_oder_mit_kaputtem_buch_bleibt_der_ausgang(self) -> None:
        def weg() -> None:
            next(self.ordner.glob("dt-*.json")).unlink()

        def inhalt(text: str):
            return lambda: next(self.ordner.glob("dt-*.json")).write_text(text, encoding="utf-8")

        faelle = {"weg": (weg, 0), "kaputt": (inhalt("{kaputt"), 4),
                  "ohne Schritte": (inhalt('{"zustand": "laeuft", "schritte": []}'), 0)}
        for fall, (stoerung, pausen) in faelle.items():
            with self.subTest(fall):
                kennung = self.aufgabe()
                self.stoerung = stoerung
                self.schlaf.reset_mock()
                schritt = self.schritt(kennung, MAUS[0])
                self.assertEqual((schritt["ok"], schritt["echt"], schritt["meldung"], schritt["nicht_im_buch"]),
                                 (True, True, "ausgeführt", True))
                self.assertEqual((len(self.posts), self.schlaf.call_count), (1, pausen))

    def test_die_meldung_ist_dieselbe_wie_mit_buch(self) -> None:
        ungewiss = self.server.AusgangUngewiss("dienst_nicht_erreichbar: der Desktop-Dienst antwortet nicht")
        faelle = ((MAUS[0], ungewiss, None), (MAUS[0], {"success": False}, None),
                  (MAUS[0], self.server.ToolError("dienst_fehler: " + "x" * 300), None),
                  (TASTATUR[0], {"success": False, "error": "nicht_angekommen"}, None),
                  (TASTATUR[1], {"success": True}, "anderes"))
        for angaben, self.antwort, darueber in faelle:
            with self.subTest(self.antwort), \
                    mock.patch.object(self.server.blick, "verdeckt_von", lambda hwnd, darueber=darueber: darueber):
                self.stoerung = lambda: None
                mit_buch = self.schritt(self.aufgabe(), angaben)
                kennung = self.aufgabe()
                self.stoerung = self.halten(9)
                ohne_buch = self.schritt(kennung, angaben)
                self.noch = 0
                for feld in ("ok", "echt", "meldung"):
                    self.assertEqual(ohne_buch[feld], mit_buch[feld])
                self.assertIs(ohne_buch["nicht_im_buch"], True)
                self.assertLessEqual(len(ohne_buch["meldung"]), 200)
                if darueber:
                    self.assertTrue(ohne_buch["meldung"].endswith(self.server.VERDECKT_HINWEIS + darueber))

    def test_wurde_nichts_gesendet_bleibt_es_beim_fehler(self) -> None:
        with self.subTest("der Dienst hat ausdrücklich nichts gesendet"):
            kennung = self.aufgabe()
            self.antwort = {"success": False, "sent": False, "error": "kein_textziel"}
            self.stoerung = self.halten(9)
            with self.assertRaises(self.server.ToolError) as fehler:
                self.schritt(kennung, TASTATUR[0])
            self.assertEqual((str(fehler.exception), self.noch), (self.server.BUCH_UNLESBAR, 4))
        with self.subTest("trocken"), mock.patch.dict(os.environ, {"VIBEMIND_DESKTOP_AUSFUEHREN": ""}):
            self.noch = 0
            kennung = self.aufgabe()
            self.waehrend = self.halten(10)     # erst nach dem Buchen, bei der Fensterprüfung
            with self.assertRaises(self.server.ToolError) as fehler:
                self.schritt(kennung, MAUS[0])
            self.assertEqual((str(fehler.exception), self.noch, self.posts), (self.server.BUCH_UNLESBAR, 5, []))

    def test_auch_eine_ablehnung_wird_eher_noch_nachgetragen(self) -> None:
        self.unter = self.fenster(ANDERES, programm="anderes")
        self.waehrend = self.halten(4)
        kennung = self.aufgabe()
        schritt = self.schritt(kennung, MAUS[0])
        self.assertTrue(schritt["meldung"].startswith("punkt_verdeckt: "))
        self.assertEqual((self.buch(kennung)["schritte"], self.noch, self.posts), ([schritt], 0, []))

    def test_hand_klick_und_app_tragen_den_schritt_eher_noch_nach(self) -> None:
        self.stoerung = self.halten(4)
        for werkzeug, angaben in BuchUnlesbarTests.AUFRUFE:
            with self.subTest(werkzeug):
                for alt in self.ordner.glob("dt-*.json"):
                    alt.unlink()
                stand = self.server.call_tool(werkzeug, angaben)
                buch = self.buch(stand["task_id"])
                [schritt] = buch["schritte"]
                self.assertEqual((stand["ok"], stand["echt"], buch["zustand"]), (True, True, "fertig"))
                self.assertEqual((schritt["ok"], schritt["echt"]), (True, True))
                self.assertNotIn("nicht_im_buch", json.dumps([stand, buch]))

    def test_hand_klick_und_app_behalten_den_ausgang_auch_bei_veraendertem_buch(self) -> None:
        def buch_mit(**felder):
            def stoerung() -> None:
                [pfad] = self.ordner.glob("dt-*.json")
                pfad.write_text(json.dumps({**json.loads(pfad.read_text(encoding="utf-8")), **felder}), encoding="utf-8")
            return stoerung

        for werkzeug, angaben in BuchUnlesbarTests.AUFRUFE:
            for felder in ({"schritte": []}, {"schritte": ["x"]}, {"begonnen": "x"}):
                with self.subTest(werkzeug, **felder):
                    for alt in self.ordner.glob("dt-*.json"):
                        alt.unlink()
                    self.posts.clear()
                    self.gestartet.clear()
                    self.stoerung = buch_mit(**felder)
                    stand = self.server.call_tool(werkzeug, angaben)
                    self.assertEqual((stand["ok"], stand["echt"], stand["grund"] if "grund" in stand else None),
                                     (True, True, None))
                    self.assertEqual(len(self.posts) + len(self.gestartet), 1)
                    if "schritte" in felder:
                        self.assertEqual(self.buch(stand["task_id"])["zustand"], "fertig")

    def test_scheitert_schon_das_buchen_an_etwas_unerwartetem_bleibt_es_ein_fehler(self) -> None:
        for werkzeug, angaben in BuchUnlesbarTests.AUFRUFE:
            for alt in self.ordner.glob("dt-*.json"):
                alt.unlink()
            with self.subTest(werkzeug), self.assertRaises(IndexError), \
                    mock.patch.object(self.server.aufgaben, "schritt_beginnen", side_effect=IndexError):
                self.server.call_tool(werkzeug, angaben)
        self.assertEqual((self.posts, self.gestartet), ([], []))

    def nicht_gebucht(self) -> str:
        """Eine Aufgabe, deren Klick hinausging und nicht ins Buch kam; die Datei ist noch gesperrt."""
        self.noch = 0
        kennung = self.aufgabe()
        self.stoerung = self.halten(10**6)
        self.assertIs(self.schritt(kennung, MAUS[0])["nicht_im_buch"], True)
        self.assertIsNone(self.buch(kennung)["schritte"][0]["ok"])
        self.stoerung = lambda: None
        return kennung

    def test_der_stand_traegt_den_schritt_nach_sobald_die_datei_frei_ist(self) -> None:
        for angaben in ("mit Kennung", "ohne"):
            with self.subTest(angaben):
                kennung = self.nicht_gebucht()
                self.noch = 0
                stand = self.server.call_tool("desktop_task_status", {"task_id": kennung} if angaben != "ohne" else {})
                [schritt] = stand["schritte"]
                self.assertEqual((schritt["ok"], schritt["echt"], schritt["meldung"]), (True, True, "ausgeführt"))
                self.assertEqual(set(schritt), self.FORM)
                self.assertEqual((self.buch(kennung)["schritte"], stand["zustand"]), ([schritt], "laeuft"))
                self.assertEqual(self.server._NACHZUTRAGEN, {})

    def test_solange_die_datei_gesperrt_ist_nennt_der_stand_den_wahren_ausgang(self) -> None:
        for angaben in ("mit Kennung", "ohne"):
            with self.subTest(angaben):
                kennung = self.nicht_gebucht()
                self.schlaf.reset_mock()
                frage = {"task_id": kennung} if angaben != "ohne" else {}
                for _ in range(2):      # der Merker bleibt, bis das Nachtragen gelingt
                    stand = self.server.call_tool("desktop_task_status", frage)
                    [schritt] = stand["schritte"]
                    self.assertEqual((schritt["ok"], schritt["echt"], schritt["meldung"], schritt["nicht_im_buch"]),
                                     (True, True, "ausgeführt", True))
                    self.assertEqual(stand["zustand"], "laeuft")
                self.assertIsNone(self.buch(kennung)["schritte"][0]["ok"])
                self.schlaf.assert_not_called()     # der Stand wartet nicht auf die Datei
                self.noch = 0
                self.server.call_tool("desktop_task_status", frage)
                self.assertIs(self.buch(kennung)["schritte"][0]["ok"], True)

    def test_vor_dem_naechsten_schritt_wird_nachgetragen(self) -> None:
        kennung = self.nicht_gebucht()
        self.noch = 0
        self.server.aufgaben.hingesehen()
        beim_buchen: list = []
        beginnen = self.server.aufgaben.schritt_beginnen

        def buchen(*a, **k):
            beim_buchen.append(self.buch(kennung)["schritte"][0]["ok"])
            return beginnen(*a, **k)

        with mock.patch.object(self.server.aufgaben, "schritt_beginnen", buchen):
            self.schritt(kennung, TASTATUR[1])
        self.assertEqual(beim_buchen, [True])
        self.assertEqual([(s["nr"], s["art"], s["ok"], s["echt"]) for s in self.buch(kennung)["schritte"]],
                         [(1, "click", True, True), (2, "key", True, True)])

    def test_vor_dem_beenden_wird_nachgetragen(self) -> None:
        for noch in (0, 5):     # auch wenn die Datei erst während der Versuche frei wird (je Versuch zwei Schreibzugriffe)
            with self.subTest(noch=noch):
                kennung = self.nicht_gebucht()
                self.noch = noch
                self.server.call_tool("desktop_task_finish", {"task_id": kennung, **BuchUnlesbarTests.ENDE})
                buch = self.buch(kennung)
                self.server.call_tool("desktop_task_status", {"task_id": kennung})
                self.assertEqual((buch["zustand"], buch["ergebnis"]), ("fertig", "Erledigt."))
                self.assertIs(self.buch(kennung)["schritte"][0]["ok"], True)
                if noch == 0:
                    self.assertIs(buch["schritte"][0]["ok"], True)

    def test_das_nachtragen_aendert_ein_fremdes_ende_nicht(self) -> None:
        kennung = self.nicht_gebucht()
        self.noch = 0
        with mock.patch.object(self.server.aufgaben, "schritt_abschliessen", side_effect=PermissionError("belegt")):
            self.server.aufgaben.beenden(kennung, zustand="abgebrochen", ergebnis="Stopp")
            stand = self.server.call_tool("desktop_task_status", {"task_id": kennung})
        self.assertEqual((stand["zustand"], stand["schritte"][0]["ok"]), ("abgebrochen", True))
        stand = self.server.call_tool("desktop_task_status", {"task_id": kennung})
        self.assertEqual((stand["zustand"], stand["ergebnis"], stand["schritte"][0]["ok"]), ("abgebrochen", "Stopp", True))

    def test_wird_das_nachtragen_endgueltig_abgelehnt_ist_es_vergessen_und_der_stand_kommt_trotzdem(self) -> None:
        kennung = self.nicht_gebucht()
        self.noch = 0
        with mock.patch.object(self.server.aufgaben, "schritt_abschliessen", side_effect=RuntimeError("Attrappe")):
            stand = self.server.call_tool("desktop_task_status", {"task_id": kennung})
        self.assertEqual((stand["zustand"], self.server._NACHZUTRAGEN), ("laeuft", {}))
        kennung = self.nicht_gebucht()
        (self.ordner / f"{kennung}.json").unlink()
        with self.assertRaisesRegex(self.server.ToolError, "^aufgabe_unbekannt"):
            self.server.call_tool("desktop_task_status", {"task_id": kennung})
        self.assertEqual(self.server._NACHZUTRAGEN, {})

    def test_ein_veraendertes_buch_verhindert_den_stand_nicht(self) -> None:
        for schritte in ([], ["x"], [None], [{"nr": [1]}]):
            with self.subTest(schritte):
                kennung = self.nicht_gebucht()
                (self.ordner / f"{kennung}.json").write_text(
                    json.dumps({**self.buch(kennung), "schritte": schritte}), encoding="utf-8")
                with mock.patch.object(self.server.aufgaben, "schritt_abschliessen", side_effect=PermissionError("belegt")):
                    stand = self.server.call_tool("desktop_task_status", {"task_id": kennung})
                self.assertEqual(stand["schritte"], schritte)

    def test_gemerkt_wird_nur_die_letzte_aufgabe(self) -> None:
        for _ in range(3):
            kennung = self.nicht_gebucht()
            self.assertEqual([k for k, _ in self.server._NACHZUTRAGEN], [kennung])

    def test_bleibt_das_buch_gesperrt_geht_der_naechste_schritt_nicht_hinaus(self) -> None:
        kennung = self.aufgabe()
        self.stoerung = self.halten(10**6)
        self.assertIs(self.schritt(kennung, MAUS[0])["echt"], True)
        # Hingesehen ist: Sonst hielte schon der fehlende Blick Maus und Tastatur auf, nicht das gesperrte Buch.
        (self.ordner / f"{kennung}.json").write_text(json.dumps({**self.buch(kennung), "blick": True}), encoding="utf-8")
        for angaben in TASTATUR + MAUS + APPS:
            with self.subTest(angaben["action"]):
                with self.assertRaises(self.server.ToolError) as fehler:
                    self.schritt(kennung, angaben)
                self.assertEqual(str(fehler.exception), self.server.BUCH_UNLESBAR)
        self.assertEqual((len(self.posts), self.gestartet), (1, []))


class VordergrundTests(Aufbau):
    """Punkt 2: Tippen, Taste und Tastenkürzel gehen nur in das geprüfte Fenster."""

    def vorn_wird(self, fenster: object) -> None:
        self.waehrend = lambda: setattr(self, "vorn", fenster)

    def abgelehnt(self, angaben: dict, meldung: str) -> None:
        kennung = self.aufgabe()
        s = self.schritt(kennung, angaben)
        self.assertEqual(s["meldung"], meldung)
        self.nichts_gesendet(kennung, meldung)
        self.assertEqual(self.buch(kennung)["zustand"], "laeuft")   # der Aufrufer entscheidet

    def test_wechselt_das_fenster_waehrend_der_pruefung_geht_nichts_hinaus(self) -> None:
        for angaben in TASTATUR:
            with self.subTest(angaben["action"]):
                self.vorn = self.fenster()
                self.vorn_wird(self.fenster(ANDERES, "Geheimer Titel", "geheimprogramm"))
                self.abgelehnt(angaben, "fenster_gewechselt: das aktive Fenster ist nicht mehr das geprüfte; "
                                        "nichts gesendet")
                alles = "".join(d.read_text(encoding="utf-8") for d in self.ordner.glob("dt-*.json"))
                self.assertNotIn("eheim", alles)

    def test_ist_das_fenster_nicht_lesbar_geht_nichts_hinaus(self) -> None:
        meldung = "fenster_nicht_pruefbar: das aktive Fenster ist nicht bestimmbar; nichts gesendet"
        for vorn in (None, {}, "Fenster", *(self.fenster(h) for h in (None, "4711", 4711.0, True, 0))):
            with self.subTest(vorn=vorn):
                self.vorn = self.fenster()
                self.vorn_wird(vorn)
                self.abgelehnt(TASTATUR[0], meldung)

    def test_kommt_der_titel_direkt_vor_dem_senden_nicht_an_geht_nichts_hinaus(self) -> None:
        for angaben in TASTATUR:
            with self.subTest(angaben["action"]):
                self.vorn = self.fenster()
                self.vorn_wird({**self.fenster(titel=""), "unlesbar": True})
                self.abgelehnt(angaben, self.server.FENSTER_UNPRUEFBAR)

    def test_ein_gesperrtes_programm_ohne_gelesenen_titel_bricht_die_aufgabe_ab(self) -> None:
        self.vorn_wird({**self.fenster(titel="", programm="keepass"), "unlesbar": True})
        kennung = self.aufgabe()
        with self.assertRaisesRegex(self.server.ToolError, "^gesperrt: "):
            self.schritt(kennung, TASTATUR[0])
        self.nichts_gesendet(kennung, "gesperrt: ")
        self.assertEqual(self.buch(kennung)["zustand"], "abgebrochen")

    def test_nennt_niemand_das_gepruefte_fenster_geht_nichts_hinaus(self) -> None:
        self.dienst_hwnd = None
        for angaben in TASTATUR:
            self.vorn = None
            self.vorn_wird(self.fenster())   # jetzt lesbar, aber geprüft wurde ein unbekanntes
            self.abgelehnt(angaben, "fenster_nicht_pruefbar: das aktive Fenster ist nicht bestimmbar; nichts gesendet")
        self.dienst_hwnd = True   # kein Fenster, auch wenn True == 1 ist
        self.vorn = None
        self.vorn_wird(self.fenster(1))
        self.abgelehnt(TASTATUR[0], "fenster_nicht_pruefbar: das aktive Fenster ist nicht bestimmbar; nichts gesendet")

    def test_im_geprueften_fenster_geht_genau_ein_aufruf_hinaus_auch_mit_neuem_titel(self) -> None:
        for angaben in TASTATUR:
            with self.subTest(angaben["action"]):
                self.vorn = self.fenster()
                self.vorn_wird(self.fenster(titel="*Notizen"))
                s = self.schritt(self.aufgabe(), angaben)
                self.assertEqual((s["ok"], s["echt"], len(self.posts)), (True, True, 1), s["meldung"])

    def test_dasselbe_fenster_in_anderer_schreibweise_ist_dasselbe(self) -> None:
        # Der Desktop-Dienst liest die Kennung als 32-Bit-Zahl mit Vorzeichen, Windows hier als Zeiger ohne: Ab
        # 0x80000000 sind es verschiedene Zahlen fuer dasselbe Fenster. Tippen waere dort sonst immer zu.
        for dienst, hier in ((-2147415492, 0x80010A3C), (-2147415492, 0xFFFFFFFF80010A3C), (0x120A3C, 0x120A3C)):
            with self.subTest(hier=hex(hier)):
                self.dienst_hwnd, self.vorn = dienst, self.fenster(hier)
                s = self.schritt(self.aufgabe(), TASTATUR[0])
                self.assertEqual((s["ok"], len(self.posts)), (True, 1), s["meldung"])
        self.dienst_hwnd, self.vorn = -2147415492, self.fenster(0x80010A3D)
        self.assertTrue(self.schritt(self.aufgabe(), TASTATUR[0])["meldung"].startswith("fenster_gewechselt"))

    def test_steht_im_selben_fenster_jetzt_etwas_gesperrtes_bricht_die_aufgabe_ab(self) -> None:
        for angaben in TASTATUR:
            with self.subTest(angaben["action"]):
                self.vorn = self.fenster()
                self.vorn_wird(self.fenster(titel="Beispielbank - Banking"))
                kennung = self.aufgabe()
                with self.assertRaises(self.server.ToolError) as fehler:
                    self.schritt(kennung, angaben)
                self.assertEqual(str(fehler.exception), f"gesperrt: {self.server.SCHRITT_GESPERRT} [grund=fenster]")
                self.nichts_gesendet(kennung, "gesperrt: ")
                buch = self.buch(kennung)
                self.assertEqual((buch["zustand"], buch["ergebnis"]), ("abgebrochen", self.server.SCHRITT_GESPERRT))
                self.assertNotIn("Beispielbank", json.dumps(buch))

    def test_auch_im_trockenlauf_wird_das_fenster_geprueft(self) -> None:
        with mock.patch.dict(os.environ, {"VIBEMIND_DESKTOP_AUSFUEHREN": ""}):
            self.vorn_wird(self.fenster(ANDERES))
            self.abgelehnt(TASTATUR[1], self.server.FENSTER_GEWECHSELT)
            self.vorn, self.waehrend = self.fenster(), lambda: None
            s = self.schritt(self.aufgabe(), TASTATUR[1])
            self.assertEqual((s["ok"], s["echt"]), (True, False))

    def test_klick_und_scrollen_fragen_nicht_nach_dem_vordergrund(self) -> None:
        # Fuer sie zaehlt das Fenster unter dem Punkt (test_punkt.py), nicht der Vordergrund.
        for angaben in MAUS:
            self.vorn = self.fenster()
            self.vorn_wird(self.fenster(ANDERES))
            s = self.schritt(self.aufgabe(), angaben)
            self.assertEqual((s["ok"], len(self.posts)), (True, 1), s["meldung"])

    def test_steht_unter_dem_punkt_im_selben_fenster_jetzt_etwas_gesperrtes_bricht_die_aufgabe_ab(self) -> None:
        for angaben in MAUS:
            with self.subTest(angaben["action"]):
                self.unter = self.fenster()
                self.waehrend = lambda: setattr(self, "unter", self.fenster(titel="Beispielbank - Banking"))
                kennung = self.aufgabe()
                with self.assertRaises(self.server.ToolError) as fehler:
                    self.schritt(kennung, angaben)
                self.assertEqual(str(fehler.exception), f"gesperrt: {self.server.SCHRITT_GESPERRT} [grund=fenster]")
                self.nichts_gesendet(kennung, "gesperrt: ")
                self.assertEqual(self.buch(kennung)["zustand"], "abgebrochen")
                self.assertNotIn("Beispielbank", json.dumps(self.buch(kennung)))

    def test_ein_anderes_gesperrtes_fenster_unter_dem_punkt_bleibt_punkt_verdeckt(self) -> None:
        for angaben in MAUS:
            self.unter = self.fenster(ANDERES, "Beispielbank - Banking")
            kennung = self.aufgabe()
            self.assertTrue(self.schritt(kennung, angaben)["meldung"].startswith("punkt_verdeckt: "))
            self.nichts_gesendet(kennung, "punkt_verdeckt: ")
            self.assertEqual(self.buch(kennung)["zustand"], "laeuft")

    def test_zuletzt_das_fenster_erst_danach_wird_gesendet(self) -> None:
        folge: list = []
        for ziel, name in ((self.server.aufgaben, "noch_erlaubt"), (self.server, "_zu_spaet"),
                           (self.server, "_vordergrund_pruefen")):
            echt = getattr(ziel, name)
            self.ersetzen(ziel, name, lambda *a, echt=echt, name=name, **k: (folge.append(name), echt(*a, **k))[1])
        dienst = self.server._http
        self.ersetzen(self.server, "_http", lambda *a, **k: (folge.append(a[0]), dienst(*a, **k))[1])
        kennung = self.aufgabe()
        folge.clear()
        self.schritt(kennung, TASTATUR[0])
        self.assertEqual(folge, ["GET", "noch_erlaubt", "_zu_spaet", "_vordergrund_pruefen", "POST"])


class OhneProgrammTests(Aufbau):
    """Nennt Windows das Programm nicht, ist die halbe Sperrliste ungeprüft: Dann wird dort nicht gehandelt."""

    UNPRUEFBAR = "fenster_nicht_pruefbar: "
    KENNWORTFELD = {"name": "", "control_type": "EditControl", "is_password": True}

    def namenlos(self, hwnd: object = GEPRUEFT, titel: str = "Mein Fenstertitel") -> list[dict]:
        """Dasselbe Fenster ohne Programmnamen in jeder Form: leer, ``None``, nur Leerraum, Angabe fehlt."""
        fehlt = self.fenster(hwnd, titel)
        del fehlt["programm"]
        return [*({**fehlt, "programm": p} for p in ("", None, " \t ")), fehlt]

    def lesen(self, werkzeug: str) -> str:
        with self.assertRaises(self.server.ToolError) as fehler:
            self.server.call_tool(werkzeug, {"text": "Speichern"} if werkzeug == "desktop_find" else {})
        self.assertNotIn("Fenstertitel", str(fehler.exception))
        return str(fehler.exception)

    # ── aktives Fenster ─────────────────────────────────────────────────────

    def ohne_inhalt(self, liste: list) -> dict:
        return {"gesperrt": False, "programm_unbekannt": True, "fenster": "", "programm": "", "elemente": [],
                "elemente_gekuerzt": False, "sichtbare_fenster": liste}

    def test_die_elemente_kommen_ohne_jeden_inhalt_und_zaehlen_nicht_als_hinsehen(self) -> None:
        # Kein Fehler: Das Gehirn muss weiterlaufen koennen, um das Zielprogramm nach vorn zu holen.
        self.dienst_titel = "Mein Fenstertitel"
        self.elemente = [{"name": "Mein Elementname", "control_type": "ButtonControl",
                          "bounds": {"left": 0, "top": 0, "width": 20, "height": 20}}]
        self.ersetzen(self.server.blick, "sichtbare_fenster", lambda: [self.fenster(ANDERES, "Rechner", "rechner")])
        kennung = self.server.call_tool("desktop_task_start", {"task": "Probe"})["id"]
        for vorn in self.namenlos():
            with self.subTest(vorn=vorn):
                self.vorn = vorn
                self.assertEqual(self.server.call_tool("desktop_elements", {}), self.ohne_inhalt(
                    [{"gesperrt": False, "programm": "rechner", "titel": "Rechner"}]))
                self.assertIs(self.buch(kennung)["blick"], False)
                with self.assertRaisesRegex(self.server.ToolError, "^nicht_hingesehen"):
                    self.schritt(kennung, MAUS[0])
        self.assertEqual((self.posts, self.buch(kennung)["schritte"]), ([], []))
        self.vorn = self.fenster()
        bekannt = self.server.call_tool("desktop_elements", {})
        self.assertEqual((bekannt["fenster"], len(bekannt["elemente"])), ("Mein Fenstertitel", 1))
        self.assertNotIn("programm_unbekannt", bekannt)
        self.assertIs(self.buch(kennung)["blick"], True)

    def test_liefert_der_dienst_keine_elemente_bleibt_es_ein_fehler(self) -> None:
        self.vorn = self.fenster(programm="")
        with mock.patch.object(self.server, "_http", lambda *a, **k: {"success": False}):
            self.assertTrue(self.lesen("desktop_elements").startswith("dienst_fehler: "))

    def test_kein_text_kein_foto_keine_suche_und_kein_hinsehen(self) -> None:
        self.dienst_titel = "Mein Fenstertitel"
        self.ersetzen(self.server.blick, "sichtbare_fenster", lambda: [self.fenster()])   # die Liste allein ist frei
        kennung = self.aufgabe()
        self.schritt(kennung, TASTATUR[1])   # verbraucht den Blick
        self.posts.clear()
        for vorn in self.namenlos():
            self.vorn = vorn
            for werkzeug in ("desktop_screen_read", "desktop_find", "desktop_screenshot"):
                with self.subTest(werkzeug, vorn=vorn):
                    self.assertTrue(self.lesen(werkzeug).startswith(self.UNPRUEFBAR))
        self.vorn = self.fenster()
        with self.assertRaisesRegex(self.server.ToolError, "^nicht_hingesehen"):
            self.schritt(kennung, TASTATUR[1])
        self.assertEqual((self.posts, list(self.ordner.glob("bilder/*"))), ([], []))

    def test_auch_wenn_der_dienst_ein_anderes_fenster_gelesen_hat(self) -> None:
        self.dienst_hwnd = ANDERES
        for vorn in (self.fenster(), None):
            self.vorn = vorn
            with mock.patch.object(self.server.blick, "programm_aus_pid", lambda pid: ""):
                self.assertEqual(self.server.call_tool("desktop_elements", {}), self.ohne_inhalt([]))
            self.assertEqual(self.server.call_tool("desktop_elements", {})["fenster"], "Notizen")

    def test_kein_schritt_und_die_aufgabe_laeuft_weiter(self) -> None:
        for angaben in TASTATUR + MAUS:
            for vorn in self.namenlos():
                with self.subTest(angaben["action"], vorn=vorn):
                    kennung = self.aufgabe()
                    self.vorn, self.dienst_titel = vorn, "Mein Fenstertitel"
                    self.schritt(kennung, angaben)
                    self.nichts_gesendet(kennung, self.UNPRUEFBAR)
                    self.assertEqual(self.buch(kennung)["zustand"], "laeuft")   # der Aufrufer entscheidet
                    self.assertNotIn("Fenstertitel", json.dumps(self.buch(kennung)))

    def test_titel_oder_element_auf_der_sperrliste_bleiben_gesperrt_mit_ihrem_grund(self) -> None:
        for titel, elemente, sperre in (("Beispielbank - Banking", [], {"grund": "fenster"}),
                                        ("Notizen", [self.KENNWORTFELD],
                                         {"grund": "inhalt", "programm": "einem anderen Programm"})):
            for vorn_titel in (titel, "Notizen"):   # die Sperre kommt von Windows oder erst vom Dienst
                with self.subTest(titel=titel, vorn=vorn_titel):
                    self.dienst_titel, self.elemente = titel, elemente
                    self.vorn = self.fenster(titel=vorn_titel, programm="")
                    stand = self.server.call_tool("desktop_elements", {})
                    self.assertEqual((stand["gesperrt"], stand["sperre"]), (True, sperre))
                    kennung = self.aufgabe()
                    with self.assertRaisesRegex(self.server.ToolError, "^gesperrt: "):
                        self.schritt(kennung, TASTATUR[0])
                    self.nichts_gesendet(kennung, "gesperrt: ")
                    self.assertEqual(self.buch(kennung)["zustand"], "abgebrochen")

    # ── direkt vor dem Senden ───────────────────────────────────────────────

    def test_verschwindet_der_name_waehrend_der_pruefung_geht_keine_taste_hinaus(self) -> None:
        for angaben in TASTATUR:
            for vorn in self.namenlos():
                with self.subTest(angaben["action"], vorn=vorn):
                    self.vorn = self.fenster()
                    self.waehrend = lambda vorn=vorn: setattr(self, "vorn", vorn)
                    kennung = self.aufgabe()
                    self.assertEqual(self.schritt(kennung, angaben)["meldung"], self.server.FENSTER_UNPRUEFBAR)
                    self.nichts_gesendet(kennung, self.server.FENSTER_UNPRUEFBAR)
                    self.assertEqual(self.buch(kennung)["zustand"], "laeuft")

    def test_verschwindet_der_name_unter_dem_punkt_wird_nicht_geklickt_und_nicht_gescrollt(self) -> None:
        for angaben in MAUS:
            for unter in self.namenlos():
                with self.subTest(angaben["action"], unter=unter):
                    self.unter = unter
                    kennung = self.aufgabe()
                    self.assertEqual(self.schritt(kennung, angaben)["meldung"], self.server.PUNKT_UNPRUEFBAR)
                    self.nichts_gesendet(kennung, self.server.PUNKT_UNPRUEFBAR)
                    self.assertEqual(self.buch(kennung)["zustand"], "laeuft")

    def test_ein_anderes_fenster_ohne_namen_ueber_dem_punkt_bleibt_verdeckt(self) -> None:
        for unter in self.namenlos(ANDERES):
            self.unter = unter
            kennung = self.aufgabe()
            self.assertEqual(self.schritt(kennung, MAUS[0])["meldung"], self.server.punkt_verdeckt_meldung(""))
            self.nichts_gesendet(kennung, "punkt_verdeckt: ")

    def test_ein_gesperrter_titel_ohne_programmnamen_geht_auch_direkt_vor_dem_senden_vor(self) -> None:
        bank = self.fenster(titel="Beispielbank - Banking", programm="")
        for angaben, name in ((TASTATUR[0], "vorn"), (MAUS[0], "unter")):
            with self.subTest(angaben["action"]):
                self.vorn = self.unter = self.fenster()
                self.waehrend = lambda name=name: setattr(self, name, bank)
                kennung = self.aufgabe()
                with self.assertRaisesRegex(self.server.ToolError, "^gesperrt: "):
                    self.schritt(kennung, angaben)
                self.nichts_gesendet(kennung, "gesperrt: ")
                self.assertEqual(self.buch(kennung)["zustand"], "abgebrochen")

    def test_hand_klick_auf_ein_fenster_ohne_programmnamen(self) -> None:
        for schalter in ("1", ""):
            for unter, grund in (*((u, "fenster_unlesbar") for u in self.namenlos()),
                                 (self.fenster(titel="Beispielbank - Banking", programm=""), "gesperrt")):
                with self.subTest(ausfuehren=schalter, unter=unter), \
                        mock.patch.dict(os.environ, {"VIBEMIND_DESKTOP_AUSFUEHREN": schalter}):
                    self.unter = unter
                    stand = self.server.call_tool("desktop_hand_klick", {"x": 1, "y": 2})
                    self.assertEqual((stand["ok"], stand["echt"], stand["grund"]), (False, False, grund))
                    self.nichts_gesendet(stand["task_id"], f"{grund}: ")
                    self.assertEqual(self.buch(stand["task_id"])["zustand"], "fehlgeschlagen")
                    for teil in ("Fenstertitel", "Beispielbank"):
                        self.assertNotIn(teil, json.dumps([stand, self.buch(stand["task_id"])]))


if __name__ == "__main__":
    unittest.main()
