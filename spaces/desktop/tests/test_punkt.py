"""Ein Klick-Schritt laeuft nur, wenn unter dem Punkt das gepruefte aktive Fenster liegt.

Am Geraet gesehen (01.12.2026): Ein Fenster, das "immer im Vordergrund" bleibt, lag ueber dem
aktiven Fenster; Klicks auf dessen Punkte landeten im Fenster darueber. Kein Test klickt wirklich:
Desktop-Dienst und Fensterlage sind ersetzt. Titel und Namen sind erfunden.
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
AKTIV, DARUEBER = 4711, 9001


def load_server():
    spec = importlib.util.spec_from_file_location("spaces_desktop_mcp_server_punkt", SERVER_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PunktTests(unittest.TestCase):
    def setUp(self) -> None:
        self.server = load_server()
        self.ordner = tempfile.TemporaryDirectory()
        self.addCleanup(self.ordner.cleanup)
        env = mock.patch.dict(os.environ, {"VIBEMIND_DESKTOP_AUFGABEN_DIR": self.ordner.name,
                                           "VIBEMIND_DESKTOP_AUSFUEHREN": "1"}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        for name in ("VIBEMIND_DESKTOP_NUR_GETIPPT", "DESKTOP_AUTOMATION_URL"):
            os.environ.pop(name, None)
        self.posts: list = []
        self.dienst_hwnd: object = AKTIV      # was der Desktop-Dienst als aktives Fenster nennt
        self.vorn: object = None              # was Windows als Vordergrund nennt
        self.unter: object = {"hwnd": AKTIV, "titel": "Notizen", "programm": "editor"}
        self.maus: object = (50, 60)
        self.mitte: object = (700, 400)       # Mitte des aktiven Fensters
        self.verdeckt = self.server.punkt_verdeckt_meldung("anderes")
        self.gefragt: list = []

        def dienst(method, pfad, body=None, *, timeout):
            if method == "POST":
                self.posts.append((pfad, body))
                return {"success": True}
            fenster = {"title": "Notizen"}
            if self.dienst_hwnd is not None:
                fenster["hwnd"] = self.dienst_hwnd
            return {"success": True, "window": fenster, "elements": [], "text": "", "monitors": []}

        def unter_punkt(x, y):
            self.gefragt.append((x, y))
            return self.unter

        for ziel, name, wert in ((self.server, "_http", dienst),
                                 (self.server.blick, "vordergrund", lambda: self.vorn),
                                 (self.server.blick, "sichtbare_fenster", lambda: []),
                                 (self.server.blick, "programm_aus_pid", lambda pid: "editor"),
                                 (self.server.blick, "fenster_unter_punkt", unter_punkt),
                                 (self.server.blick, "mauszeiger", lambda: self.maus),
                                 (self.server.blick, "fenster_mitte", lambda hwnd: self.mitte)):
            p = mock.patch.object(ziel, name, wert)
            p.start()
            self.addCleanup(p.stop)
        self.kennung = self.server.call_tool("desktop_task_start", {"task": "Punktprobe"})["id"]

    def schritt(self, **angaben):
        self.server.call_tool("desktop_screen_read", {})
        return self.server.call_tool("desktop_task_step", {"task_id": self.kennung, **angaben})["schritt"]

    def stand(self):
        return self.server.call_tool("desktop_task_status", {"task_id": self.kennung})

    # ── Klick ───────────────────────────────────────────────────────────────

    def test_klick_ins_gepruefte_fenster_laeuft(self) -> None:
        s = self.schritt(action="click", x=100, y=200)
        self.assertEqual((s["ok"], s["echt"]), (True, True))
        self.assertEqual(self.posts, [("/api/mcp/click", {"x": 100, "y": 200})])
        self.assertEqual(self.gefragt, [(100, 200)])   # geprueft wird genau der Punkt des Klicks

    def test_liegt_ein_anderes_fenster_ueber_dem_punkt_wird_nicht_geklickt(self) -> None:
        self.unter = {"hwnd": DARUEBER, "titel": "Immer vorn", "programm": "anderes"}
        s = self.schritt(action="click", x=100, y=200)
        self.assertEqual((s["ok"], s["echt"], s["meldung"]), (False, False, self.verdeckt))
        self.assertEqual(s["meldung"], "punkt_verdeckt: unter dem Punkt liegt ein Fenster von anderes, "
                                       "nicht das geprüfte; nichts gesendet")
        self.assertEqual(self.posts, [])
        self.assertEqual(self.stand()["zustand"], "laeuft")   # der Aufrufer entscheidet, wie es weitergeht
        # der Programmname des Fensters darueber steht dabei, sein Titel nie
        alles = json.dumps(self.stand(), ensure_ascii=False) + json.dumps(s, ensure_ascii=False)
        self.assertNotIn("Immer vorn", alles)

    def test_der_programmname_im_grund_ist_nie_ein_titel_oder_freier_text(self) -> None:
        for roh, erwartet in (("Electron.EXE", "electron"), ("chrome", "chrome"), ("mein-programm_2.x", "mein-programm_2.x"),
                              ("Geheimer Titel – Bank", "einem anderen Programm"), ("", "einem anderen Programm"),
                              (None, "einem anderen Programm"), ("a" * 41, "einem anderen Programm"),
                              ("böse\nzeile", "einem anderen Programm")):
            self.unter = {"hwnd": DARUEBER, "titel": "Immer vorn", "programm": roh}
            s = self.schritt(action="click", x=1, y=2)
            self.assertEqual(s["meldung"], self.server.punkt_verdeckt_meldung(erwartet), roh)
            self.assertIn(f"ein Fenster von {erwartet},", s["meldung"])

    def test_ist_das_fenster_unter_dem_punkt_nicht_lesbar_wird_nicht_geklickt(self) -> None:
        for unter in (None, {}, {"hwnd": None}, {"hwnd": "4711"}):
            self.unter = unter
            s = self.schritt(action="click", x=1, y=2)
            self.assertEqual((s["ok"], s["echt"], s["meldung"]), (False, False, self.server.PUNKT_UNPRUEFBAR), unter)
        self.assertEqual(self.posts, [])

    def test_ist_das_aktive_fenster_nicht_bestimmbar_wird_nicht_geklickt(self) -> None:
        self.dienst_hwnd = None   # der Dienst nennt kein Fenster, Windows auch nicht
        s = self.schritt(action="click", x=1, y=2)
        self.assertEqual((s["ok"], s["meldung"]), (False, self.server.PUNKT_UNPRUEFBAR))
        self.assertEqual((self.posts, self.gefragt), ([], []))
        # nennt nur Windows das Vordergrundfenster, gilt dieses
        self.vorn = {"hwnd": AKTIV, "titel": "Notizen", "programm": "editor", "pid": 1}
        self.assertTrue(self.schritt(action="click", x=1, y=2)["ok"])

    def test_gilt_das_fenster_das_der_dienst_gelesen_hat_nicht_ein_inzwischen_anderes(self) -> None:
        # Windows nennt schon ein anderes Vordergrundfenster; geprueft wurde, was der Dienst gelesen hat.
        self.vorn = {"hwnd": DARUEBER, "titel": "Neu", "programm": "editor", "pid": 2}
        self.unter = {"hwnd": DARUEBER, "titel": "Neu", "programm": "editor"}
        s = self.schritt(action="click", x=1, y=2)
        self.assertEqual((s["ok"], s["meldung"]), (False, self.server.punkt_verdeckt_meldung("editor")))

    def test_auch_im_trockenlauf_wird_der_punkt_geprueft(self) -> None:
        del os.environ["VIBEMIND_DESKTOP_AUSFUEHREN"]
        self.server.call_tool("desktop_task_finish", {"task_id": self.kennung, "state": "abgebrochen", "result": "x"})
        import time
        time.sleep(1.1)   # Kennungen sortieren nur sekundengenau
        self.kennung = self.server.call_tool("desktop_task_start", {"task": "Punktprobe trocken"})["id"]
        self.unter = {"hwnd": DARUEBER, "titel": "Immer vorn", "programm": "anderes"}
        s = self.schritt(action="click", x=100, y=200)
        self.assertEqual((s["ok"], s["meldung"]), (False, self.verdeckt))

    # ── Scrollen geht an das Fenster unter dem Mauszeiger ───────────────────

    def test_scrollen_prueft_das_fenster_unter_dem_mauszeiger(self) -> None:
        s = self.schritt(action="scroll", direction="down", amount=2)
        self.assertTrue(s["ok"])
        self.assertEqual(self.gefragt, [(50, 60)])
        self.unter = {"hwnd": DARUEBER, "titel": "Immer vorn", "programm": "anderes"}
        s = self.schritt(action="scroll", direction="down", amount=2)
        self.assertEqual((s["ok"], s["echt"], s["meldung"]), (False, False, self.verdeckt))
        self.maus = None
        s = self.schritt(action="scroll", direction="up", amount=1)
        self.assertEqual(s["meldung"], self.server.PUNKT_UNPRUEFBAR)
        self.assertEqual([p[0] for p in self.posts], ["/api/mcp/scroll"])   # nur das erste ging hinaus

    # ── Tasten und Tippen gehen an das aktive Fenster: keine Punktpruefung ──

    def test_tippen_und_tasten_laufen_auch_unter_einem_fenster_darueber_und_sagen_es(self) -> None:
        # Tasten gehen an das aktive Fenster. Liegt ein anderes darueber, sieht niemand, was getippt wird:
        # Der Schritt laeuft, und beim Schritt steht das Programm darueber (nie sein Titel).
        self.vorn = {"hwnd": AKTIV, "titel": "Notizen", "programm": "editor", "pid": 1}
        self.unter = {"hwnd": DARUEBER, "titel": "Immer vorn", "programm": "Anderes.exe"}
        for angaben in ({"action": "type", "text": "hallo"}, {"action": "key", "key": "enter"},
                        {"action": "hotkey", "keys": ["ctrl", "s"]}):
            s = self.schritt(**angaben)
            self.assertTrue(s["ok"], angaben)
            self.assertTrue(s["meldung"].endswith("; Ziel verdeckt von anderes"), s["meldung"])
            self.assertNotIn("Immer vorn", s["meldung"])
        self.assertEqual(self.gefragt, [(700, 400)] * 3)   # geprueft wird die Mitte des aktiven Fensters
        self.assertEqual(len(self.posts), 3)

    def test_ohne_fenster_darueber_bleibt_die_meldung_wie_bisher(self) -> None:
        self.vorn = {"hwnd": AKTIV, "titel": "Notizen", "programm": "editor", "pid": 1}
        s = self.schritt(action="key", key="enter")
        self.assertEqual(s["meldung"], "ausgeführt")
        self.mitte = None   # Mitte nicht lesbar (z. B. minimiert): keine Aussage
        self.unter = {"hwnd": DARUEBER, "titel": "Immer vorn", "programm": "anderes"}
        self.assertEqual(self.schritt(action="key", key="enter")["meldung"], "ausgeführt")

    def test_warten_und_vermerk_fragen_nicht_nach_dem_punkt(self) -> None:
        self.unter = {"hwnd": DARUEBER, "titel": "Immer vorn", "programm": "anderes"}
        with mock.patch.object(self.server.time, "sleep", lambda s: None):
            for angaben in ({"action": "wait", "seconds": 0}, {"action": "note", "text": "Vermerk"}):
                s = self.schritt(**angaben)
                self.assertTrue(s["ok"], angaben)
                self.assertNotIn("verdeckt", s["meldung"])
        self.assertEqual(self.gefragt, [])

    def test_die_sperrliste_kommt_weiter_zuerst(self) -> None:
        # Ein gesperrtes aktives Fenster beendet die Aufgabe; nach dem Punkt wird dann nicht mehr gefragt.
        self.server.call_tool("desktop_screen_read", {})   # hingesehen, solange das Fenster frei war
        self.vorn = {"hwnd": AKTIV, "titel": "Tresor", "programm": "keepass", "pid": 1}
        with self.assertRaisesRegex(self.server.ToolError, "^gesperrt: "):
            self.server.call_tool("desktop_task_step", {"task_id": self.kennung, "action": "click", "x": 1, "y": 2})
        self.assertEqual((self.gefragt, self.posts), ([], []))


if __name__ == "__main__":
    unittest.main()
