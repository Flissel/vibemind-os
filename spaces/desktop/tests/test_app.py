"""desktop_app: Programm starten oder nach vorn holen, nur aus der festen Liste.

Kein Test beruehrt den echten Bildschirm oder startet ein Programm: Fensterliste, Vorholen und
Starten sind ersetzt. Alle Titel sind erfunden.
"""

from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SERVER_PATH = Path(__file__).resolve().parents[1] / "mcp_server.py"


def load_server():
    spec = importlib.util.spec_from_file_location("spaces_desktop_mcp_server_app", SERVER_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class AppTests(unittest.TestCase):
    def setUp(self) -> None:
        self.server = load_server()
        self.app = self.server.app_start
        self.ausfuehren = self.app.ausfuehren
        self.ordner = tempfile.TemporaryDirectory()
        self.addCleanup(self.ordner.cleanup)
        self.env = {"VIBEMIND_DESKTOP_AUFGABEN_DIR": self.ordner.name, "VIBEMIND_DESKTOP_AUSFUEHREN": "1"}
        env = mock.patch.dict(os.environ, self.env, clear=False)
        env.start()
        self.addCleanup(env.stop)
        self.liste = [
            {"hwnd": 11, "titel": "Bei Beispielbank anmelden", "programm": "chrome"},
            {"hwnd": 12, "titel": "Neuer Tab - Google Chrome", "programm": "chrome"},
            {"hwnd": 13, "titel": "Taskleiste", "programm": "explorer"},
        ]
        self.vorgeholt: list[int] = []
        self.gestartet: list[str] = []
        self.vorn_klappt = True
        self.darueber = None   # Programm eines Fensters, das ueber dem gestarteten liegt
        self.klassen = {13: "Shell_TrayWnd"}
        ersatz = {
            (self.server.blick, "sichtbare_fenster"): lambda: list(self.liste),
            (self.app, "nach_vorn"): self._nach_vorn,
            (self.app, "starten"): self._starten,
            (self.app, "fensterklasse"): lambda hwnd: self.klassen.get(hwnd, ""),
            (self.app, "vordergrund_hwnd"): lambda: self.vorgeholt[-1] if self.vorgeholt else 0,
            (self.app, "programmdatei"): lambda s: Path(f"C:/fest/{self.app.PROGRAMME[s]['programm']}.exe"),
            (self.server.blick, "verdeckt_von"): lambda hwnd: self.darueber,
            (self.server, "_http"): mock.Mock(side_effect=AssertionError("kein Dienst")),
        }
        for (ziel, name), wert in ersatz.items():
            p = mock.patch.object(ziel, name, wert)
            p.start()
            self.addCleanup(p.stop)
        self.schlafen = mock.patch.object(self.app.time, "sleep", lambda s: None)
        self.schlafen.start()
        self.addCleanup(self.schlafen.stop)

    def _nach_vorn(self, hwnd: int) -> bool:
        self.vorgeholt.append(hwnd)
        return self.vorn_klappt

    def _starten(self, pfad: Path) -> int:
        self.gestartet.append(str(pfad))
        # Nach dem Start erscheint ein Fenster des Programms.
        programm = Path(pfad).stem
        self.liste.insert(0, {"hwnd": 99, "titel": "Neu", "programm": programm})
        if programm == "explorer":
            self.klassen[99] = "CabinetWClass"
        return 4242

    def app_aufruf(self, **argumente):
        return self.server.call_tool("desktop_app", argumente)

    def buch(self, kennung: str) -> dict:
        return json.loads((Path(self.ordner.name) / f"{kennung}.json").read_text(encoding="utf-8"))

    # ─── Vorholen ────────────────────────────────────────────────────────────

    def test_offenes_fenster_wird_vorgeholt_gesperrtes_uebersprungen(self) -> None:
        stand = self.app_aufruf(programm="chrome", modus="oeffnen")
        self.assertEqual((stand["ok"], stand["echt"], stand["getan"]), (True, True, "vorgeholt"))
        self.assertEqual(self.vorgeholt, [12])  # nie das Anmeldefenster
        self.assertEqual(stand["gesperrt_uebersprungen"], 1)
        self.assertEqual(self.gestartet, [])
        self.assertNotIn("Google Chrome", json.dumps(stand))  # kein Titel im Ergebnis

    def test_vorholen_ohne_offenes_fenster_startet_nichts(self) -> None:
        stand = self.app_aufruf(programm="editor", modus="vorholen")
        self.assertEqual((stand["ok"], stand["getan"]), (False, "nicht_offen"))
        self.assertEqual((self.vorgeholt, self.gestartet), ([], []))
        self.assertEqual(self.buch(stand["task_id"])["zustand"], "fehlgeschlagen")

    def test_nur_gesperrte_fenster_werden_nie_vorgeholt(self) -> None:
        self.liste = [{"hwnd": 11, "titel": "Bei Beispielbank anmelden", "programm": "chrome"}]
        stand = self.app_aufruf(programm="chrome", modus="vorholen")
        self.assertEqual((stand["getan"], stand["gesperrt_uebersprungen"]), ("nicht_offen", 1))
        self.assertEqual(self.vorgeholt, [])

    def test_windows_laesst_nicht_nach_vorn(self) -> None:
        self.vorn_klappt = False
        stand = self.app_aufruf(programm="chrome", modus="vorholen")
        self.assertEqual((stand["ok"], stand["getan"]), (False, "nicht_vorn"))

    # ─── Starten ─────────────────────────────────────────────────────────────

    def test_editor_wird_ohne_argumente_gestartet_und_sein_fenster_gesehen(self) -> None:
        stand = self.app_aufruf(programm="editor", modus="oeffnen")
        self.assertEqual((stand["ok"], stand["getan"], stand["fenster_da"]), (True, "gestartet", True))
        self.assertEqual(self.gestartet, ["C:\\fest\\notepad.exe" if os.sep == "\\" else "C:/fest/notepad.exe"])

    def test_nach_dem_start_steht_dabei_ob_das_fenster_vorn_ist(self) -> None:
        stand = self.app_aufruf(programm="editor", modus="oeffnen")
        self.assertEqual((stand["getan"], stand["fenster_da"], stand["vorn"]), ("gestartet", True, True))
        self.assertEqual(stand["meldung"], "gestartet")

    def test_gestartet_aber_windows_laesst_das_fenster_nicht_nach_vorn(self) -> None:
        self.vorn_klappt = False
        with mock.patch.object(self.app, "vordergrund_hwnd", lambda: 0):  # vorn bleibt ein anderes Fenster
            stand = self.app_aufruf(programm="editor", modus="oeffnen")
        self.assertEqual((stand["ok"], stand["getan"], stand["fenster_da"], stand["vorn"]), (True, "gestartet", True, False))
        self.assertEqual(self.vorgeholt, [99, 99])  # zweimal versucht
        self.assertEqual(stand["meldung"], "gestartet, Fenster nicht vorn")
        schritt = self.buch(stand["task_id"])["schritte"][0]
        self.assertEqual(schritt["meldung"], "gestartet, Fenster nicht vorn")

    def test_vorholen_meldet_vorn(self) -> None:
        self.assertIs(self.app_aufruf(programm="chrome", modus="vorholen")["vorn"], True)
        self.vorn_klappt = False
        self.assertIs(self.app_aufruf(programm="chrome", modus="vorholen")["vorn"], False)

    # ─── Beleg des Gehirns (nur getippte Saetze bedienen den Rechner) ────────

    SCHLUESSEL = "erfundener-testschluessel-mit-mehr-als-32-zeichen"

    def _zeichen(self, programm="editor", modus="oeffnen", zeit=None, schluessel=None):
        import hashlib
        import hmac
        import time
        zeit = int(time.time()) if zeit is None else int(zeit)
        stoff = f"{zeit}\n{self.server.beleg_satz(programm, modus)}".encode("utf-8")
        unter = hmac.new((schluessel or self.SCHLUESSEL).encode("utf-8"), b"desktop-app-beleg-v1", hashlib.sha256).digest()
        return f"{zeit}." + hmac.new(unter, stoff, hashlib.sha256).hexdigest()

    def _app_zeichen(self, satz, zeit=None):
        """So zeichnet die App einen getippten Satz: mit dem Schluessel selbst."""
        import hashlib
        import hmac
        import time
        zeit = int(time.time()) if zeit is None else int(zeit)
        return f"{zeit}." + hmac.new(self.SCHLUESSEL.encode("utf-8"), f"{zeit}\n{satz}".encode("utf-8"),
                                     hashlib.sha256).hexdigest()

    def _mit_schalter(self, schluessel=True):
        werte = {"VIBEMIND_DESKTOP_NUR_GETIPPT": "1"}
        if schluessel:
            werte["VIBEMIND_EINGABE_SCHLUESSEL"] = self.SCHLUESSEL
        p = mock.patch.dict(os.environ, werte, clear=False)
        p.start()
        self.addCleanup(p.stop)
        if not schluessel:
            os.environ.pop("VIBEMIND_EINGABE_SCHLUESSEL", None)
        os.environ.pop("VIBEMIND_EINGABE_SCHLUESSEL_FILE", None)

    def _abgelehnt(self, **argumente):
        with self.assertRaisesRegex(self.server.ToolError, "^nur_getippt: "):
            self.app_aufruf(**argumente)
        self.assertEqual((self.gestartet, self.vorgeholt), ([], []))
        self.assertEqual(list(Path(self.ordner.name).glob("dt-*.json")), [])  # nichts gebucht

    def test_mit_schalter_ohne_beleg_ist_der_start_zu(self) -> None:
        self._mit_schalter()
        self._abgelehnt(programm="editor", modus="oeffnen")
        self._abgelehnt(programm="chrome", modus="vorholen")
        self._abgelehnt(programm="editor", modus="oeffnen", beleg="")
        self._abgelehnt(programm="editor", modus="oeffnen", beleg=7)

    def test_mit_schalter_und_gueltigem_beleg_laeuft_der_start(self) -> None:
        self._mit_schalter()
        stand = self.app_aufruf(programm="editor", modus="oeffnen", beleg=self._zeichen())
        self.assertEqual((stand["ok"], stand["getan"]), (True, "gestartet"))

    def test_ein_beleg_gilt_nur_fuer_sein_programm_seinen_modus_und_einmal(self) -> None:
        self._mit_schalter()
        self._abgelehnt(programm="chrome", modus="oeffnen", beleg=self._zeichen("editor", "oeffnen"))
        self._abgelehnt(programm="editor", modus="vorholen", beleg=self._zeichen("editor", "oeffnen"))
        zeichen = self._zeichen("chrome", "vorholen")
        self.assertEqual(self.app_aufruf(programm="chrome", modus="vorholen", beleg=zeichen)["getan"], "vorgeholt")
        with self.assertRaisesRegex(self.server.ToolError, "^nur_getippt: "):
            self.app_aufruf(programm="chrome", modus="vorholen", beleg=zeichen)  # zweites Mal

    def test_alter_gefaelschter_oder_fremd_gezeichneter_beleg_ist_ungueltig(self) -> None:
        import time
        self._mit_schalter()
        jetzt = int(time.time())
        self._abgelehnt(programm="editor", modus="oeffnen", beleg=self._zeichen(zeit=jetzt - 61))
        self._abgelehnt(programm="editor", modus="oeffnen", beleg=self._zeichen(zeit=jetzt + 61))
        self._abgelehnt(programm="editor", modus="oeffnen", beleg=self._zeichen(schluessel="ein-anderer-schluessel-mit-mehr-als-32-zeichen"))
        self._abgelehnt(programm="editor", modus="oeffnen", beleg=f"{jetzt}." + "0" * 64)
        self._abgelehnt(programm="editor", modus="oeffnen", beleg="kein-zeichen")

    def test_ein_zeichen_der_app_ueber_denselben_wortlaut_ist_kein_beleg(self) -> None:
        # Tippt jemand woertlich den Beleg-Satz, zeichnet die App ihn mit dem Schluessel selbst.
        self._mit_schalter()
        self._abgelehnt(programm="editor", modus="oeffnen",
                        beleg=self._app_zeichen(self.server.beleg_satz("editor", "oeffnen")))
        self._abgelehnt(programm="editor", modus="oeffnen", beleg=self._app_zeichen("desktop-app editor oeffnen"))

    def test_ein_beleg_gilt_auch_in_einem_zweiten_prozess_und_nach_neustart_nur_einmal(self) -> None:
        self._mit_schalter()
        zeichen = self._zeichen("chrome", "vorholen")
        self.assertEqual(self.app_aufruf(programm="chrome", modus="vorholen", beleg=zeichen)["getan"], "vorgeholt")
        zweiter = load_server()   # frisch geladenes Modul: eigener Speicher, wie ein zweiter Prozess
        self.assertIs(zweiter.beleg_gueltig("chrome", "vorholen", zeichen, os.environ), False)
        frisch = self._zeichen("chrome", "vorholen", zeit=__import__("time").time() - 1)
        self.assertIs(zweiter.beleg_gueltig("chrome", "vorholen", frisch, os.environ), True)
        self.assertIs(self.server.beleg_gueltig("chrome", "vorholen", frisch, os.environ), False)

    def test_der_beleg_steht_nicht_im_aufgabenbuch_und_nicht_im_dateinamen(self) -> None:
        self._mit_schalter()
        zeichen = self._zeichen()
        stand = self.app_aufruf(programm="editor", modus="oeffnen", beleg=zeichen)
        self.assertNotIn(zeichen, json.dumps(stand))
        geheim = zeichen.split(".", 1)[1]
        for datei in Path(self.ordner.name).rglob("*"):
            self.assertNotIn(geheim, datei.name)
            if datei.is_file():
                self.assertNotIn(geheim, datei.read_text(encoding="utf-8"))
        self.assertEqual(len(list((Path(self.ordner.name) / "belege").iterdir())), 1)

    def test_alte_verbrauchsmarken_werden_aufgeraeumt(self) -> None:
        self._mit_schalter()
        ordner = Path(self.ordner.name) / "belege"
        ordner.mkdir()
        alt = ordner / "alt"
        alt.write_text("", encoding="utf-8")
        frueher = __import__("time").time() - 600
        os.utime(alt, (frueher, frueher))
        self.app_aufruf(programm="editor", modus="oeffnen", beleg=self._zeichen())
        self.assertFalse(alt.exists())

    def test_ist_der_ordner_fuer_verbrauchte_belege_nicht_anlegbar_ist_der_start_zu(self) -> None:
        self._mit_schalter()
        (Path(self.ordner.name) / "belege").write_text("keine Mappe", encoding="utf-8")
        with self.assertRaisesRegex(self.server.ToolError, "^nur_getippt: "):
            self.app_aufruf(programm="editor", modus="oeffnen", beleg=self._zeichen())
        self.assertEqual(self.gestartet, [])

    def test_mit_schalter_aber_ohne_schluessel_ist_der_start_zu(self) -> None:
        self._mit_schalter(schluessel=False)
        self._abgelehnt(programm="editor", modus="oeffnen", beleg=self._zeichen())
        os.environ["VIBEMIND_EINGABE_SCHLUESSEL"] = "zu-kurz"
        self._abgelehnt(programm="editor", modus="oeffnen", beleg=self._zeichen(schluessel="zu-kurz"))
        # genannte, aber nicht lesbare Schluesseldatei: nie still auf die Umgebung ausweichen
        os.environ["VIBEMIND_EINGABE_SCHLUESSEL"] = self.SCHLUESSEL
        os.environ["VIBEMIND_EINGABE_SCHLUESSEL_FILE"] = str(Path(self.ordner.name) / "gibt-es-nicht")
        self._abgelehnt(programm="editor", modus="oeffnen", beleg=self._zeichen())
        os.environ.pop("VIBEMIND_EINGABE_SCHLUESSEL_FILE", None)

    def test_ohne_schalter_wird_kein_beleg_verlangt_und_einer_stoert_nicht(self) -> None:
        os.environ.pop("VIBEMIND_DESKTOP_NUR_GETIPPT", None)
        self.assertEqual(self.app_aufruf(programm="editor", modus="oeffnen")["getan"], "gestartet")
        self.liste = [f for f in self.liste if f["hwnd"] != 99]
        Path(self.ordner.name).joinpath(self.server.aufgaben.letzte()["id"] + ".json").unlink()
        self.assertEqual(self.app_aufruf(programm="editor", modus="oeffnen", beleg="egal")["getan"], "gestartet")

    def test_liegt_ein_fenster_ueber_dem_gestarteten_steht_das_programm_dabei(self) -> None:
        self.assertIsNone(self.app_aufruf(programm="chrome", modus="vorholen")["verdeckt_von"])
        self.darueber = "electron"
        stand = self.app_aufruf(programm="chrome", modus="vorholen")
        self.assertEqual((stand["ok"], stand["getan"], stand["vorn"], stand["verdeckt_von"]),
                         (True, "vorgeholt", True, "electron"))
        self.assertEqual(stand["meldung"], "vorgeholt, verdeckt von electron")
        self.liste = [f for f in self.liste if f["programm"] != "notepad"]
        stand = self.app_aufruf(programm="editor", modus="oeffnen")
        self.assertEqual((stand["getan"], stand["verdeckt_von"], stand["meldung"]),
                         ("gestartet", "electron", "gestartet, verdeckt von electron"))
        # ein Titel kaeme nie durch: nur einfache Programmnamen
        self.darueber = "Geheimer Titel – Bank"
        self.assertEqual(self.app_aufruf(programm="chrome", modus="vorholen")["verdeckt_von"], "einem anderen Programm")

    # ─── "vorholen" als Schritt einer laufenden Aufgabe (die Schleife holt ihr Zielprogramm nach vorn) ──

    def _aufgabe(self) -> str:
        return self.server.call_tool("desktop_task_start", {"task": "Zielprogramm"})["id"]

    def _vorholen(self, kennung, programm="chrome", **mehr):
        return self.server.call_tool(
            "desktop_task_step", {"task_id": kennung, "action": "vorholen", "programm": programm, **mehr})["schritt"]

    def test_schritt_vorholen_holt_ein_offenes_fenster_nach_vorn_ohne_blick(self) -> None:
        kennung = self._aufgabe()
        s = self._vorholen(kennung, why="Zielprogramm nach vorn holen")
        self.assertEqual((s["art"], s["ok"], s["echt"], s["meldung"]), ("vorholen", True, True, "vorgeholt"))
        self.assertEqual(s["angaben"], {"programm": "chrome", "warum": "Zielprogramm nach vorn holen"})
        self.assertEqual((self.vorgeholt, self.gestartet), ([12], []))   # das freie Fenster, nicht das gesperrte
        self.assertEqual(self.buch(kennung)["zustand"], "laeuft")

    def test_schritt_vorholen_startet_nie(self) -> None:
        kennung = self._aufgabe()
        s = self._vorholen(kennung, programm="editor")   # kein Editor-Fenster offen
        self.assertEqual((s["ok"], s["echt"], s["meldung"]), (False, True, "nicht_offen"))
        self.assertEqual((self.vorgeholt, self.gestartet), ([], []))

    def test_schritt_vorholen_holt_kein_gesperrtes_fenster_nach_vorn(self) -> None:
        self.liste = [{"hwnd": 11, "titel": "Bei Beispielbank anmelden", "programm": "chrome"}]
        kennung = self._aufgabe()
        s = self._vorholen(kennung)
        self.assertEqual((s["ok"], s["meldung"]), (False, "nicht_offen"))
        self.assertEqual(self.vorgeholt, [])

    def test_schritt_vorholen_meldet_wenn_windows_es_nicht_laesst_und_wenn_etwas_darueber_liegt(self) -> None:
        kennung = self._aufgabe()
        self.vorn_klappt = False
        s = self._vorholen(kennung)
        self.assertEqual((s["ok"], s["meldung"]), (False, "nicht_vorn"))
        self.vorn_klappt, self.darueber = True, "electron"
        s = self._vorholen(kennung)
        self.assertEqual((s["ok"], s["meldung"]), (True, "vorgeholt, verdeckt von electron"))

    def _oeffnen(self, kennung: str, programm: str = "word") -> dict:
        return self.server.call_tool(
            "desktop_task_step", {"task_id": kennung, "action": "oeffnen", "programm": programm})["schritt"]

    def test_schritt_oeffnen_startet_ein_programm_der_festen_liste_ohne_blick(self) -> None:
        self.klassen[99] = "OpusApp"
        kennung = self._aufgabe()
        s = self._oeffnen(kennung)
        self.assertEqual((s["art"], s["ok"], s["echt"], s["meldung"]), ("oeffnen", True, True, "gestartet"))
        self.assertEqual(s["angaben"], {"programm": "word"})
        self.assertEqual(len(self.gestartet), 1)
        self.assertEqual(self.buch(kennung)["zustand"], "laeuft")

    def test_schritt_oeffnen_holt_ein_offenes_fenster_statt_noch_einmal_zu_starten(self) -> None:
        s = self._oeffnen(self._aufgabe(), "chrome")
        self.assertEqual((s["meldung"], self.vorgeholt, self.gestartet), ("vorgeholt", [12], []))

    def test_schritt_oeffnen_sagt_wenn_das_fenster_nicht_vorn_liegt(self) -> None:
        self.klassen[99], self.vorn_klappt = "OpusApp", False
        with mock.patch.object(self.app, "vordergrund_hwnd", lambda: 0):
            s = self._oeffnen(self._aufgabe())
        self.assertEqual((s["ok"], s["meldung"]), (True, "gestartet, Fenster nicht vorn"))

    def test_schritt_oeffnen_meldet_was_fehlt_und_nie_einen_pfad(self) -> None:
        kennung = self._aufgabe()
        with mock.patch.object(self.app, "programmdatei", lambda s: None):
            s = self._oeffnen(kennung)
        self.assertEqual((s["ok"], s["meldung"].split(":")[0]), (False, "programm_fehlt"))
        with mock.patch.object(self.app, "starten", mock.Mock(side_effect=OSError("C:/geheim"))):
            s = self._oeffnen(kennung)
        self.assertEqual((s["ok"], s["meldung"].split(":")[0]), (False, "start_fehlgeschlagen"))
        self.assertNotIn("geheim", json.dumps(self.buch(kennung)))

    def test_schritt_oeffnen_im_trockenlauf_mit_not_aus_mit_falschem_programm_und_ohne_beleg(self) -> None:
        kennung = self._aufgabe()
        with self.assertRaisesRegex(self.server.ToolError, "^eingabe_ungueltig"):
            self._oeffnen(kennung, "cmd")
        with mock.patch.dict(os.environ, {"VIBEMIND_DESKTOP_AUSFUEHREN": ""}):
            s = self._oeffnen(kennung)
        self.assertEqual((s["ok"], s["echt"]), (True, False))
        self.assertTrue(s["meldung"].startswith("trocken"))
        Path(self.ordner.name, "STOP").write_text("", encoding="utf-8")
        with self.assertRaisesRegex(self.server.ToolError, "^not_aus"):
            self._oeffnen(kennung)
        Path(self.ordner.name, "STOP").unlink()
        self._mit_schalter()
        with self.assertRaisesRegex(self.server.ToolError, "^nur_getippt: "):
            self._oeffnen(kennung)
        self.assertEqual((self.vorgeholt, self.gestartet), ([], []))

    def test_der_ladebildschirm_von_office_gilt_nicht_als_fenster(self) -> None:
        self.liste = [{"hwnd": 21, "titel": "Wird geöffnet - Word", "programm": "winword"},
                      {"hwnd": 22, "titel": "Dokument1 - Word", "programm": "winword"}]
        self.klassen.update({21: "Ladebild", 22: "OpusApp"})
        self.assertEqual(self.app.fenster_von("word"), (22, 0))

    def test_schritt_vorholen_im_trockenlauf_und_mit_falschen_angaben(self) -> None:
        kennung = self._aufgabe()
        for angaben in ({"programm": "rechner"}, {"programm": None}, {}, {"programm": "chrome", "x": 1}):
            with self.assertRaisesRegex(self.server.ToolError, "^eingabe_ungueltig"):
                self.server.call_tool("desktop_task_step", {"task_id": kennung, "action": "vorholen", **angaben})
        self.assertEqual(self.buch(kennung)["schritte"], [])
        del os.environ["VIBEMIND_DESKTOP_AUSFUEHREN"]
        s = self._vorholen(kennung)
        self.assertEqual((s["ok"], s["echt"]), (True, False))
        self.assertTrue(s["meldung"].startswith("trocken"))
        self.assertEqual(self.vorgeholt, [])

    def test_schritt_vorholen_braucht_mit_schalter_einen_beleg_und_haelt_bei_not_aus(self) -> None:
        kennung = self._aufgabe()
        Path(self.ordner.name, "STOP").write_text("", encoding="utf-8")
        with self.assertRaisesRegex(self.server.ToolError, "^not_aus"):
            self._vorholen(kennung)
        Path(self.ordner.name, "STOP").unlink()
        self._mit_schalter()
        with self.assertRaisesRegex(self.server.ToolError, "^nur_getippt: "):
            self._vorholen(kennung)
        self.assertEqual(self.vorgeholt, [])

    def test_taskleiste_zaehlt_nicht_als_explorer_fenster(self) -> None:
        stand = self.app_aufruf(programm="explorer", modus="oeffnen")
        self.assertEqual(stand["getan"], "gestartet")
        self.assertNotIn(13, self.vorgeholt)

    def test_kein_fenster_nach_dem_start_wird_ehrlich_gemeldet(self) -> None:
        with mock.patch.object(self.app, "starten", lambda pfad: 1), \
                mock.patch.object(self.app.time, "monotonic", side_effect=[0.0, 100.0, 100.0, 100.0]):
            ergebnis = self.app.ausfuehren("editor", "oeffnen", schlafen=lambda s: None)
        self.assertEqual((ergebnis["getan"], ergebnis["fenster_da"]), ("gestartet", False))

    # ─── Warten auf das Fenster (falsche Uhr) ────────────────────────────────

    def _uhr_stellen(self, *ereignisse) -> None:
        """Ab hier vergeht Zeit nur im Schlafen. ``ereignisse``: (Sekunde, Funktion)."""
        self.jetzt, offen = 1000.0, sorted(ereignisse, key=lambda e: e[0])

        def schlafen(s: float) -> None:
            self.jetzt += s
            while offen and self.jetzt - 1000.0 >= offen[0][0]:
                offen.pop(0)[1]()

        for ziel, name, wert in ((self.app.time, "monotonic", lambda: self.jetzt), (self.server, "_uhr", lambda: self.jetzt),
                                 (self.app, "starten", lambda pfad: self.gestartet.append(str(pfad)) or 4242),
                                 (self.app, "ausfuehren", lambda *a, **k: self.ausfuehren(*a, schlafen=schlafen, **k))):
            p = mock.patch.object(ziel, name, wert)
            p.start()
            self.addCleanup(p.stop)

    def _fenster(self, programm: str) -> None:
        eintrag = self.app.PROGRAMME[programm]
        self.klassen[99] = eintrag["klasse"] or ""
        self.liste.insert(0, {"hwnd": 99, "titel": "Neu", "programm": eintrag["programm"]})

    def _stop(self) -> None:
        Path(self.ordner.name, "STOP").write_text("", encoding="utf-8")

    def _gewartet(self) -> float:
        return self.jetzt - 1000.0

    def test_auf_office_wird_laenger_gewartet_und_das_fenster_dann_vorgeholt(self) -> None:
        for programm in ("word", "excel", "powerpoint"):
            with self.subTest(programm):
                self.liste, self.vorgeholt = [], []
                self._uhr_stellen((20, lambda: self._fenster(programm)))
                stand = self.app_aufruf(programm=programm, modus="oeffnen")
                self.assertEqual((stand["getan"], stand["fenster_da"], stand["vorn"]), ("gestartet", True, True))
                self.assertEqual(self.vorgeholt, [99])
                # Die Zeit bis zum Fenster steht beim Schritt.
                self.assertEqual(self.buch(stand["task_id"])["schritte"][0]["dauer_ms"], 20000)
                self.assertEqual(stand["dauer_ms"], 20000)

    def test_auch_das_warten_auf_office_hat_ein_ende(self) -> None:
        self._uhr_stellen((26, lambda: self._fenster("word")))
        stand = self.app_aufruf(programm="word", modus="oeffnen")
        self.assertEqual((stand["ok"], stand["fenster_da"], self.vorgeholt), (True, False, []))
        self.assertEqual(stand["meldung"], "gestartet, kein Fenster erschienen")
        self.assertEqual(self._gewartet(), 25.0)

    def test_auf_die_anderen_wird_wie_bisher_gewartet(self) -> None:
        self._uhr_stellen((9, lambda: self._fenster("editor")))
        self.assertIs(self.app_aufruf(programm="editor", modus="oeffnen")["fenster_da"], False)
        self.assertEqual(self._gewartet(), 8.0)

    def test_das_warten_endet_bevor_das_gehirn_aufgibt(self) -> None:
        # Der Aufruf stand schon 30 s in der Warteschlange: Von den 45 s bleiben 15.
        def oeffnen():
            return self.app_aufruf(programm="word", modus="oeffnen", beleg=zeichen)

        def schritt():
            kennung = self.server.aufgaben.beginnen("Probe", trocken=False)["id"]
            stand = self.server.call_tool("desktop_task_step", {
                "task_id": kennung, "action": "oeffnen", "programm": "word", "beleg": zeichen})
            self.server.aufgaben.beenden(kennung, zustand="fertig", ergebnis="")
            return stand["schritt"]

        for ruf in (schritt, oeffnen):
            with self.subTest(ruf.__name__), mock.patch.object(self.server, "beleg_pruefen", lambda *a, **k: True), \
                    mock.patch.dict(os.environ, {"VIBEMIND_DESKTOP_NUR_GETIPPT": "1"}):
                self._uhr_stellen()
                zeichen = f"{int(self.server.time.time()) - 30}.x"
                stand = ruf()
                self.assertEqual(stand["meldung"], "gestartet, kein Fenster erschienen")
                self.assertTrue(13 <= self._gewartet() <= 15.25, self._gewartet())

    def test_stop_beendet_das_warten_und_holt_nichts_mehr_nach_vorn(self) -> None:
        self._uhr_stellen((3, self._stop))
        stand = self.app_aufruf(programm="word", modus="oeffnen")
        self.assertEqual((stand["ok"], stand["echt"], stand["getan"], stand["fenster_da"]), (True, True, "gestartet", False))
        self.assertEqual((self._gewartet(), self.vorgeholt), (3.0, []))
        self.assertEqual(self.buch(stand["task_id"])["zustand"], "fertig")

    def test_liegt_stop_beim_erscheinen_des_fensters_bleibt_es_hinten(self) -> None:
        self._uhr_stellen((3, lambda: (self._fenster("word"), self._stop())))
        stand = self.app_aufruf(programm="word", modus="oeffnen")
        self.assertEqual((stand["ok"], stand["getan"], stand["fenster_da"], stand["vorn"]), (True, "gestartet", True, False))
        self.assertEqual((stand["meldung"], self.vorgeholt), ("gestartet, Fenster nicht vorn", []))

    def test_stop_zwischen_den_beiden_versuchen_verhindert_den_zweiten(self) -> None:
        def nach_vorn(hwnd: int) -> bool:
            self.vorgeholt.append(hwnd)
            self._stop()
            return False

        self._uhr_stellen((3, lambda: self._fenster("word")))
        with mock.patch.object(self.app, "nach_vorn", nach_vorn), mock.patch.object(self.app, "vordergrund_hwnd", lambda: 0):
            stand = self.app_aufruf(programm="word", modus="oeffnen")
        self.assertEqual((stand["getan"], stand["vorn"], self.vorgeholt), ("gestartet", False, [99]))

    def test_ist_stop_beim_warten_nicht_lesbar_gilt_das_als_halt(self) -> None:
        def unlesbar() -> None:
            self.server.aufgaben.not_aus = mock.Mock(side_effect=PermissionError("C:/geheim"))

        with mock.patch.object(self.server.aufgaben, "not_aus", self.server.aufgaben.not_aus):
            self._uhr_stellen((3, lambda: (self._fenster("word"), unlesbar())))
            stand = self.app_aufruf(programm="word", modus="oeffnen")
        self.assertEqual((stand["getan"], stand["vorn"], self.vorgeholt), ("gestartet", False, []))
        self.assertNotIn("geheim", json.dumps(stand))

    def test_wird_die_aufgabe_beim_warten_von_aussen_beendet_bleibt_das_ergebnis_ehrlich(self) -> None:
        def beenden() -> None:
            self.server.aufgaben.beenden(self.server.aufgaben.letzte()["id"], zustand="abgebrochen", ergebnis="Von außen")

        self._uhr_stellen((3, beenden), (5, lambda: self._fenster("word")))
        stand = self.app_aufruf(programm="word", modus="oeffnen")
        self.assertEqual((stand["ok"], stand["getan"], stand["fenster_da"]), (True, "gestartet", False))
        self.assertEqual((self._gewartet(), self.vorgeholt), (3.0, []))
        buch = self.buch(stand["task_id"])
        self.assertEqual((buch["zustand"], buch["ergebnis"], buch["schritte"][0]["ok"]), ("abgebrochen", "Von außen", True))

    def test_auch_im_schritt_beendet_stop_das_warten(self) -> None:
        kennung = self._aufgabe()
        self._uhr_stellen((3, lambda: (self._fenster("word"), self._stop())))
        self.assertEqual((self._oeffnen(kennung)["meldung"], self.vorgeholt), ("gestartet, Fenster nicht vorn", []))

    def test_eine_kurz_unlesbare_fensterliste_nach_dem_start_heisst_nicht_nichts_angefasst(self) -> None:
        roh = self.server.blick.sichtbare_fenster
        self._uhr_stellen((5, lambda: self._fenster("word")))
        with mock.patch.object(self.server.blick, "sichtbare_fenster",
                               lambda: None if 0 < self._gewartet() < 5 else roh()):
            stand = self.app_aufruf(programm="word", modus="oeffnen")
        self.assertEqual((stand["ok"], stand["getan"], stand["vorn"]), (True, "gestartet", True))

    # ─── Liste, Buch, Not-Aus, Trockenlauf ───────────────────────────────────

    def test_nur_die_feste_liste_und_keine_weiteren_angaben(self) -> None:
        for argumente in ({"programm": "cmd", "modus": "oeffnen"}, {"programm": "C:/x/notepad.exe", "modus": "oeffnen"},
                          {"programm": "editor", "modus": "schliessen"},
                          {"programm": "editor", "modus": "oeffnen", "argumente": "datei.txt"}):
            with self.assertRaises(self.server.ToolError) as fehler:
                self.server.call_tool("desktop_app", argumente)
            self.assertTrue(str(fehler.exception).startswith("eingabe_ungueltig"))
        self.assertEqual((self.vorgeholt, self.gestartet), ([], []))
        self.assertEqual(list(Path(self.ordner.name).glob("*.json")), [])  # nichts gebucht

    def test_jede_aktion_steht_im_aufgabenbuch(self) -> None:
        stand = self.app_aufruf(programm="chrome", modus="vorholen")
        buch = self.buch(stand["task_id"])
        self.assertEqual((buch["aufgabe"], buch["zustand"]), ("App: Chrome nach vorn holen", "fertig"))
        self.assertEqual([(s["art"], s["angaben"], s["ok"], s["echt"]) for s in buch["schritte"]],
                         [("app", {"programm": "chrome", "modus": "vorholen"}, True, True)])
        self.assertIn("vorgeholt", buch["ergebnis"])
        self.assertNotIn("Google Chrome", json.dumps(buch))

    def test_not_aus_lehnt_ab_bevor_etwas_geschieht(self) -> None:
        (Path(self.ordner.name) / "STOP").write_text("", encoding="utf-8")
        with self.assertRaises(self.server.ToolError) as fehler:
            self.app_aufruf(programm="editor", modus="oeffnen")
        self.assertTrue(str(fehler.exception).startswith("not_aus"))
        self.assertEqual((self.vorgeholt, self.gestartet), ([], []))

    def test_laufende_aufgabe_lehnt_ab(self) -> None:
        self.server.call_tool("desktop_task_start", {"task": "Etwas anderes"})
        with self.assertRaises(self.server.ToolError) as fehler:
            self.app_aufruf(programm="editor", modus="oeffnen")
        self.assertTrue(str(fehler.exception).startswith("aufgabe_laeuft"))
        self.assertEqual(self.gestartet, [])

    def test_trockenlauf_bucht_aber_tut_nichts(self) -> None:
        with mock.patch.dict(os.environ, {"VIBEMIND_DESKTOP_AUSFUEHREN": ""}):
            stand = self.app_aufruf(programm="editor", modus="oeffnen")
        self.assertEqual((stand["ok"], stand["echt"], stand["trocken"], stand["getan"]), (True, False, True, "trocken"))
        self.assertEqual((self.vorgeholt, self.gestartet), ([], []))
        buch = self.buch(stand["task_id"])
        self.assertTrue(buch["trocken"])
        self.assertEqual(buch["schritte"][0]["meldung"], "trocken: gebucht, nicht ausgeführt")

    def test_werkzeug_steht_in_der_liste_und_zaehlt_nicht_als_blick(self) -> None:
        namen = [t["name"] for t in self.server.TOOLS]
        self.assertIn("desktop_app", namen)
        schema = next(t for t in self.server.TOOLS if t["name"] == "desktop_app")["inputSchema"]
        self.assertEqual(schema["properties"]["programm"]["enum"],
                         ["editor", "chrome", "explorer", "word", "excel", "powerpoint"])
        self.assertNotIn("desktop_app", self.server.BLICK_WERKZEUGE)


class EchteHelferTests(unittest.TestCase):
    """Die echten Funktionen starten() und programmdatei(); nur Popen und Orte sind ersetzt."""

    def setUp(self) -> None:
        self.app = load_server().app_start

    def test_starten_ohne_shell_und_ohne_argumente(self) -> None:
        with mock.patch.object(self.app.subprocess, "Popen") as popen:
            popen.return_value.pid = 7
            self.assertEqual(self.app.starten(Path("C:/fest/notepad.exe")), 7)
        args, kwargs = popen.call_args
        self.assertEqual(len(args[0]), 1)
        self.assertNotIn("shell", kwargs)

    def test_programmdatei_nur_mit_erwartetem_namen(self) -> None:
        with tempfile.TemporaryDirectory() as wurzel:
            falsch = Path(wurzel) / "boese.exe"
            falsch.write_bytes(b"")
            with mock.patch.object(self.app, "_app_pfad_aus_registry", lambda d: falsch), \
                    mock.patch.dict(os.environ, {"ProgramFiles": wurzel, "ProgramFiles(x86)": wurzel,
                                                 "LocalAppData": wurzel}):
                self.assertIsNone(self.app.programmdatei("chrome"))
                richtig = Path(wurzel) / "Google" / "Chrome" / "Application" / "chrome.exe"
                richtig.parent.mkdir(parents=True)
                richtig.write_bytes(b"")
                self.assertEqual(self.app.programmdatei("chrome"), richtig)
        self.assertIsNone(self.app.programmdatei("cmd"))

    def test_office_nur_vom_festen_ort_oder_aus_dem_programmeintrag(self) -> None:
        with tempfile.TemporaryDirectory() as wurzel:
            leer = {"ProgramFiles": wurzel, "ProgramFiles(x86)": wurzel, "LocalAppData": wurzel}
            with mock.patch.object(self.app, "_app_pfad_aus_registry", lambda d: Path(wurzel) / "boese.exe"), \
                    mock.patch.dict(os.environ, leer):
                for schluessel, datei in (("word", "WINWORD.EXE"), ("excel", "EXCEL.EXE"), ("powerpoint", "POWERPNT.EXE")):
                    self.assertIsNone(self.app.programmdatei(schluessel))
                    pfad = Path(wurzel) / "Microsoft Office" / "root" / "Office16" / datei
                    pfad.parent.mkdir(parents=True, exist_ok=True)
                    pfad.write_bytes(b"")
                    self.assertEqual(str(self.app.programmdatei(schluessel)).lower(), str(pfad).lower())


if __name__ == "__main__":
    unittest.main()
