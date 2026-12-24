"""Vertragstests für den Werkzeug-Dienst des Desktop-Space.

Kein Test bewegt Maus oder Tastatur: Der Desktop-Dienst ist durch ein Double ersetzt,
das nur mitschreibt, was es bekommen hätte.
"""

from __future__ import annotations

import base64
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SERVER_PATH = Path(__file__).resolve().parents[1] / "mcp_server.py"


def load_server():
    spec = importlib.util.spec_from_file_location("spaces_desktop_mcp_server", SERVER_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DesktopMcpServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.server = load_server()
        self.ordner = tempfile.TemporaryDirectory()
        self.addCleanup(self.ordner.cleanup)
        self.env = mock.patch.dict(
            os.environ, {"VIBEMIND_DESKTOP_AUFGABEN_DIR": self.ordner.name}, clear=False
        )
        self.env.start()
        self.addCleanup(self.env.stop)
        os.environ.pop("VIBEMIND_DESKTOP_AUSFUEHREN", None)
        os.environ.pop("DESKTOP_AUTOMATION_URL", None)
        self.aufrufe: list[tuple[str, str, object]] = []

        def dienst(method, pfad, body=None, *, timeout):
            self.aufrufe.append((method, pfad, body))
            return {"success": True}

        self.http = mock.patch.object(self.server, "_http", side_effect=dienst)
        self.http.start()
        self.addCleanup(self.http.stop)
        # Unter jedem Punkt liegt hier das gepruefte Fenster; die Pruefung selbst steht in test_punkt.py.
        punkt = mock.patch.object(self.server, "_punkt_pruefen", lambda aktiv, art, an_dienst: None)
        punkt.start()
        self.addCleanup(punkt.stop)
        # Vorn liegt hier noch das gepruefte Fenster; die Pruefung selbst steht in test_direkt_vor_dem_senden.py.
        vorn = mock.patch.object(self.server, "_vordergrund_pruefen", lambda aktiv, art: None)
        vorn.start()
        self.addCleanup(vorn.stop)
        # Die Fenster dieses Rechners gehoeren nicht in den Test: erfundene Lage, nichts gesperrt.
        self.vorn = None
        self.sichtbar: list = []
        for name, wert in (("vordergrund", lambda: self.vorn), ("sichtbare_fenster", lambda: self.sichtbar),
                           ("programm_aus_pid", lambda pid: "editor.exe")):
            flicken = mock.patch.object(self.server.blick, name, side_effect=wert)
            flicken.start()
            self.addCleanup(flicken.stop)

    def start(self, text="Editor öffnen") -> str:
        kennung = self.server.call_tool("desktop_task_start", {"task": text})["id"]
        self.blick()
        return kennung

    def blick(self) -> None:
        self.server.call_tool("desktop_screen_read", {})
        self.aufrufe.clear()

    def test_a_step_without_a_fresh_look_is_refused_by_the_tool(self) -> None:
        os.environ["VIBEMIND_DESKTOP_AUSFUEHREN"] = "1"
        kennung = self.server.call_tool("desktop_task_start", {"task": "ohne Blick"})["id"]
        klick = {"task_id": kennung, "action": "click", "x": 1, "y": 1}
        with self.assertRaisesRegex(self.server.ToolError, "^nicht_hingesehen"):
            self.server.call_tool("desktop_task_step", klick)
        self.server.call_tool("desktop_elements", {})  # zählt als Blick
        self.server.call_tool("desktop_task_step", klick)
        with self.assertRaisesRegex(self.server.ToolError, "^nicht_hingesehen"):
            self.server.call_tool("desktop_task_step", klick)  # ein Blick reicht für einen Schritt
        self.server.call_tool("desktop_task_step", {"task_id": kennung, "action": "wait", "seconds": 0})
        with self.assertRaisesRegex(self.server.ToolError, "^nicht_hingesehen"):
            self.server.call_tool("desktop_task_step", klick)  # Warten ist kein Blick
        posts = [a for a in self.aufrufe if a[0] == "POST"]
        self.assertEqual(posts, [("POST", "/api/mcp/click", {"x": 1, "y": 1})])
        stand = self.server.call_tool("desktop_task_status", {"task_id": kennung})
        self.assertEqual([s["art"] for s in stand["schritte"]], ["click", "wait"])

    def test_a_failed_look_does_not_count(self) -> None:
        kennung = self.server.call_tool("desktop_task_start", {"task": "blind"})["id"]
        self.http.stop()
        with mock.patch.object(self.server, "_http", side_effect=self.server.ToolError("dienst_nicht_erreichbar: x")):
            with self.assertRaises(self.server.ToolError):
                self.server.call_tool("desktop_screen_read", {})
        self.http.start()
        with self.assertRaisesRegex(self.server.ToolError, "^nicht_hingesehen"):
            self.server.call_tool("desktop_task_step", {"task_id": kennung, "action": "key", "key": "enter"})

    def test_tools_list_is_the_stable_surface(self) -> None:
        namen = [tool["name"] for tool in self.server.TOOLS]
        self.assertEqual(
            namen,
            [
                "desktop_status",
                "desktop_blick",
                "desktop_fenster",
                "desktop_app",
                "desktop_hand_klick",
                "desktop_screen_read",
                "desktop_elements",
                "desktop_find",
                "desktop_screenshot",
                "desktop_task_start",
                "desktop_task_step",
                "desktop_task_finish",
                "desktop_task_status",
            ],
        )

    def test_start_returns_a_running_task_that_the_status_shows(self) -> None:
        kennung = self.start()
        stand = self.server.call_tool("desktop_task_status", {})
        self.assertEqual((stand["id"], stand["zustand"], stand["schritte"]), (kennung, "laeuft", []))
        self.assertEqual(stand["space"], "desktop")

    def test_only_one_task_runs_at_a_time(self) -> None:
        self.start()
        with self.assertRaisesRegex(self.server.ToolError, "^aufgabe_laeuft"):
            self.start("zweite")

    def test_without_permission_a_step_is_recorded_but_not_sent(self) -> None:
        kennung = self.start()
        antwort = self.server.call_tool(
            "desktop_task_step", {"task_id": kennung, "action": "click", "x": 10, "y": 20, "why": "Startknopf"}
        )
        # Gefragt wird nur nach den Elementen (Sperrliste im Moment des Schritts); gesendet wird nichts.
        self.assertEqual(self.aufrufe, [("GET", "/api/mcp/elements?max_elements=200", None)])
        self.assertTrue(antwort["schritt"]["meldung"].startswith("trocken"))
        self.assertEqual(antwort["schritt"]["angaben"], {"x": 10, "y": 20, "warum": "Startknopf"})

    def test_with_permission_each_action_reaches_its_route(self) -> None:
        os.environ["VIBEMIND_DESKTOP_AUSFUEHREN"] = "1"
        kennung = self.start()
        for angaben in (
            {"action": "click", "x": 1, "y": 2},
            {"action": "type", "text": "hallo"},
            {"action": "key", "key": "enter"},
            {"action": "hotkey", "keys": ["ctrl", "s"]},
            {"action": "scroll", "direction": "down", "amount": 2},
        ):
            self.server.call_tool("desktop_screen_read", {})
            self.server.call_tool("desktop_task_step", {"task_id": kennung, **angaben})
        self.assertEqual(
            [a for a in self.aufrufe if a[0] == "POST"],
            [
                ("POST", "/api/mcp/click", {"x": 1, "y": 2}),
                ("POST", "/api/mcp/type", {"text": "hallo"}),
                ("POST", "/api/mcp/key", {"key": "enter"}),
                ("POST", "/api/mcp/hotkey", {"keys": ["ctrl", "s"]}),
                ("POST", "/api/mcp/scroll", {"direction": "down", "amount": 2}),
            ],
        )
        schritte = self.server.call_tool("desktop_task_status", {"task_id": kennung})["schritte"]
        self.assertEqual([s["nr"] for s in schritte], [1, 2, 3, 4, 5])
        self.assertTrue(all(s["ok"] for s in schritte))

    def test_typed_text_never_lands_in_the_journal(self) -> None:
        os.environ["VIBEMIND_DESKTOP_AUSFUEHREN"] = "1"
        kennung = self.start()
        self.server.call_tool("desktop_task_step", {"task_id": kennung, "action": "type", "text": "streng geheim"})
        datei = Path(self.ordner.name, f"{kennung}.json").read_text(encoding="utf-8")
        self.assertNotIn("streng geheim", datei)
        self.assertIn('"zeichen": 13', datei)

    def test_a_failing_service_step_is_recorded_as_failed(self) -> None:
        os.environ["VIBEMIND_DESKTOP_AUSFUEHREN"] = "1"
        kennung = self.start()
        self.http.stop()
        with mock.patch.object(self.server, "_http", side_effect=self.server.ToolError("dienst_veraltet: x")):
            antwort = self.server.call_tool("desktop_task_step", {"task_id": kennung, "action": "key", "key": "enter"})
        self.http.start()
        self.assertFalse(antwort["schritt"]["ok"])
        self.assertIn("dienst_veraltet", antwort["schritt"]["meldung"])

    def test_no_step_without_a_running_task(self) -> None:
        kennung = self.start()
        self.server.call_tool("desktop_task_finish", {"task_id": kennung, "state": "fertig", "result": "ok"})
        with self.assertRaisesRegex(self.server.ToolError, "^aufgabe_beendet"):
            self.server.call_tool("desktop_task_step", {"task_id": kennung, "action": "click", "x": 1, "y": 1})
        with self.assertRaisesRegex(self.server.ToolError, "^aufgabe_unbekannt"):
            self.server.call_tool("desktop_task_step", {"task_id": "../x", "action": "click", "x": 1, "y": 1})

    def test_task_id_must_match_completely(self) -> None:
        kennung = self.start()
        for falsch in (kennung + chr(10), " " + kennung, kennung + "x", 7, None):
            with self.assertRaisesRegex(self.server.ToolError, "^aufgabe_unbekannt"):
                self.server.call_tool("desktop_task_step", {"task_id": falsch, "action": "wait", "seconds": 0})

    def test_a_damaged_journal_file_is_an_error_not_a_crash(self) -> None:
        kennung = self.start()
        Path(self.ordner.name, f"{kennung}.json").write_text("{kaputt", encoding="utf-8")
        with self.assertRaisesRegex(self.server.ToolError, "^aufgabenbuch_unlesbar"):
            self.server.call_tool("desktop_task_status", {"task_id": kennung})
        Path(self.ordner.name, f"{kennung}.json").write_text("[]", encoding="utf-8")
        with self.assertRaisesRegex(self.server.ToolError, "^aufgabenbuch_unlesbar"):
            self.server.call_tool("desktop_task_status", {})

    def test_stop_file_blocks_steps_and_new_tasks(self) -> None:
        os.environ["VIBEMIND_DESKTOP_AUSFUEHREN"] = "1"
        kennung = self.start()
        Path(self.ordner.name, "STOP").write_text("", encoding="utf-8")
        with self.assertRaisesRegex(self.server.ToolError, "^not_aus"):
            self.server.call_tool("desktop_task_step", {"task_id": kennung, "action": "click", "x": 1, "y": 1})
        self.assertEqual(self.aufrufe, [])
        self.server.call_tool("desktop_task_finish", {"task_id": kennung, "state": "abgebrochen"})
        with self.assertRaisesRegex(self.server.ToolError, "^not_aus"):
            self.start("neu")

    def test_step_limit_and_expiry(self) -> None:
        kennung = self.start()
        with mock.patch.object(self.server.aufgaben, "MAX_SCHRITTE", 2):
            for _ in range(2):
                self.server.call_tool("desktop_task_step", {"task_id": kennung, "action": "wait", "seconds": 0})
            with self.assertRaisesRegex(self.server.ToolError, "^schritte_erschoepft"):
                self.server.call_tool("desktop_task_step", {"task_id": kennung, "action": "wait", "seconds": 0})
        stand = self.server.call_tool("desktop_task_status", {})
        self.assertEqual((stand["zustand"], len(stand["schritte"])), ("abgebrochen", 2))
        self.assertIn("Obergrenze", stand["ergebnis"])

        os.environ["VIBEMIND_DESKTOP_AUSFUEHREN"] = "1"
        zweite = self.start("läuft ab")
        with mock.patch.object(self.server.aufgaben, "LAUFZEIT_SEKUNDEN", -1):
            with self.assertRaisesRegex(self.server.ToolError, "^aufgabe_beendet: Zustand ist abgelaufen"):
                self.server.call_tool("desktop_task_step", {"task_id": zweite, "action": "click", "x": 1, "y": 1})
        self.assertEqual(self.aufrufe, [])
        self.start("nach Ablauf geht eine neue")

    def test_a_real_step_is_in_the_journal_before_the_service_is_called(self) -> None:
        os.environ["VIBEMIND_DESKTOP_AUSFUEHREN"] = "1"
        kennung = self.start()
        gesehen = []

        def dienst(method, pfad, body=None, *, timeout):
            gesehen.append(self.server.aufgaben.lesen(kennung)["schritte"][-1].copy())
            return {"success": True}

        self.http.stop()
        with mock.patch.object(self.server, "_http", side_effect=dienst):
            antwort = self.server.call_tool("desktop_task_step", {"task_id": kennung, "action": "click", "x": 5, "y": 6})
        self.http.start()
        self.assertEqual((gesehen[0]["art"], gesehen[0]["angaben"], gesehen[0]["ok"]), ("click", {"x": 5, "y": 6}, None))
        self.assertGreater(gesehen[0]["zeit"], 0)
        self.assertEqual((antwort["schritt"]["ok"], antwort["schritt"]["echt"]), (True, True))

    def test_stop_is_checked_before_every_single_step(self) -> None:
        os.environ["VIBEMIND_DESKTOP_AUSFUEHREN"] = "1"
        kennung = self.start()
        self.server.call_tool("desktop_task_step", {"task_id": kennung, "action": "click", "x": 1, "y": 1})
        Path(self.ordner.name, "STOP").write_text("", encoding="utf-8")
        with self.assertRaisesRegex(self.server.ToolError, "^not_aus"):
            self.server.call_tool("desktop_task_step", {"task_id": kennung, "action": "click", "x": 2, "y": 2})
        # ein Schritt: einmal die Sperrliste geprueft, einmal gesendet; der angehaltene fragt gar nichts
        self.assertEqual([a[:2] for a in self.aufrufe],
                         [("GET", "/api/mcp/elements?max_elements=200"), ("POST", "/api/mcp/click")])
        self.assertEqual(len(self.server.call_tool("desktop_task_status", {"task_id": kennung})["schritte"]), 1)

    def test_the_task_status_reports_the_stop_file(self) -> None:
        kennung = self.start()
        self.assertIs(self.server.call_tool("desktop_task_status", {"task_id": kennung})["not_aus"], False)
        Path(self.ordner.name, "STOP").write_text("", encoding="utf-8")
        stand = self.server.call_tool("desktop_task_status", {"task_id": kennung})
        self.assertEqual((stand["not_aus"], stand["zustand"]), (True, "laeuft"))
        # nur gemeldet, nicht ins Aufgabenbuch geschrieben
        buch = json.loads(Path(self.ordner.name, f"{kennung}.json").read_text(encoding="utf-8"))
        self.assertNotIn("not_aus", buch)

    def test_the_task_status_reports_todays_switch_not_the_one_at_the_start(self) -> None:
        os.environ["VIBEMIND_DESKTOP_AUSFUEHREN"] = "1"
        kennung = self.start()
        for wert, erwartet in (("1", True), ("0", False), ("", False)):
            os.environ["VIBEMIND_DESKTOP_AUSFUEHREN"] = wert
            stand = self.server.call_tool("desktop_task_status", {"task_id": kennung})
            self.assertEqual((stand["ausfuehren"], stand["trocken"]), (erwartet, False))
        buch = json.loads(Path(self.ordner.name, f"{kennung}.json").read_text(encoding="utf-8"))
        self.assertNotIn("ausfuehren", buch)

    # ── Ausgang eines Tipp-Schritts (Lauf 51) ────────────────────────────────────────────────────

    def _tippen_mit(self, antwort):
        os.environ["VIBEMIND_DESKTOP_AUSFUEHREN"] = "1"
        kennung = self.start()
        self.http.stop()

        def dienst(method, pfad, body=None, *, timeout):
            return antwort if method == "POST" else {"success": True}

        try:
            with mock.patch.object(self.server, "_http", side_effect=dienst):
                return self.server.call_tool(
                    "desktop_task_step", {"task_id": kennung, "action": "type", "text": "hallo"})["schritt"]
        finally:
            self.http.start()

    def test_a_type_step_says_that_the_text_arrived(self) -> None:
        schritt = self._tippen_mit({"success": True, "sent": True, "arrived": True})
        self.assertEqual((schritt["ok"], schritt["echt"], schritt["meldung"]), (True, True, self.server.TIPP_ANGEKOMMEN))

    def test_a_type_step_without_a_text_field_is_failed_and_not_real(self) -> None:
        for fehler in ("kein_textziel", "kennwortfeld", "ziel_nicht_pruefbar", "zwischenablage_nicht_gesetzt"):
            schritt = self._tippen_mit({"success": False, "sent": False, "error": fehler})
            self.assertEqual((schritt["ok"], schritt["echt"]), (False, False), fehler)
            self.assertTrue(schritt["meldung"].startswith(fehler + ": "), schritt["meldung"])
            Path(self.ordner.name).joinpath(self.server.aufgaben.letzte()["id"] + ".json").unlink()

    def test_a_type_step_that_did_not_arrive_is_failed_but_real(self) -> None:
        schritt = self._tippen_mit({"success": False, "sent": True, "arrived": False, "error": "nicht_angekommen"})
        self.assertEqual((schritt["ok"], schritt["echt"]), (False, True))
        self.assertTrue(schritt["meldung"].startswith("nicht_angekommen: "))

    def test_a_type_step_on_a_field_that_hides_its_text_is_marked(self) -> None:
        schritt = self._tippen_mit({"success": True, "sent": True, "arrived": None})
        self.assertEqual((schritt["ok"], schritt["meldung"]), (True, self.server.TIPP_NICHT_LESBAR))

    def test_a_type_step_against_an_old_service_is_marked_as_unchecked(self) -> None:
        # Der Desktop-Dienst wird getrennt ausgerollt: ohne "arrived" hat er blind getippt.
        schritt = self._tippen_mit({"success": True})
        self.assertEqual((schritt["ok"], schritt["echt"], schritt["meldung"]), (True, True, self.server.TIPP_UNGEPRUEFT))

    def test_the_element_with_the_keyboard_focus_is_marked(self) -> None:
        self.http.stop()
        rand = {"left": 0, "top": 0, "width": 40, "height": 20}
        elemente = [{"name": "Reiter", "control_type": "TabItemControl", "bounds": rand, "has_keyboard_focus": False},
                    {"name": "Textbereich", "control_type": "DocumentControl", "bounds": rand, "has_keyboard_focus": True}]
        with mock.patch.object(self.server, "_http",
                               return_value={"success": True, "window": {"title": "Notizen"}, "elements": elemente}):
            ergebnis = self.server.call_tool("desktop_elements", {})
        self.http.start()
        self.assertEqual([(e["typ"], e.get("fokus")) for e in ergebnis["elemente"]], [("TabItem", None), ("Document", True)])

    def test_dry_steps_are_marked_as_not_real(self) -> None:
        kennung = self.start()
        schritt = self.server.call_tool("desktop_task_step", {"task_id": kennung, "action": "key", "key": "enter"})["schritt"]
        self.assertEqual((schritt["echt"], schritt["ok"]), (False, True))

    def test_invalid_step_input_is_refused_before_anything_happens(self) -> None:
        os.environ["VIBEMIND_DESKTOP_AUSFUEHREN"] = "1"
        kennung = self.start()
        for angaben in (
            {"action": "click", "x": "1", "y": 2},
            {"action": "type", "text": ""},
            {"action": "hotkey", "keys": ["ctrl"]},
            {"action": "scroll", "direction": "left"},
            {"action": "shell", "command": "dir"},
            {"action": "click", "x": 1, "y": 2, "button": "right"},
        ):
            with self.assertRaisesRegex(self.server.ToolError, "^eingabe_ungueltig"):
                self.server.call_tool("desktop_task_step", {"task_id": kennung, **angaben})
        self.assertEqual(self.aufrufe, [])
        self.assertEqual(self.server.call_tool("desktop_task_status", {})["schritte"], [])

    def test_the_service_address_must_be_this_machine(self) -> None:
        self.http.stop()
        try:
            for adresse in ("http://192.0.2.7:8007", "https://127.0.0.1:8007", "http://example.com"):
                with mock.patch.dict(os.environ, {"DESKTOP_AUTOMATION_URL": adresse}):
                    with self.assertRaisesRegex(self.server.ToolError, "^konfiguration"):
                        self.server._http("GET", "/api/health/health", timeout=1)
        finally:
            self.http.start()

    def test_screenshot_is_saved_and_described(self) -> None:
        bild = b"\xff\xd8\xff\xe0 kein echtes Bild"
        self.http.stop()
        antwort = {"screenshot": {"data": base64.b64encode(bild).decode(), "width": 4, "height": 3}}
        gefragt = []

        def dienst(method, pfad, body=None, *, timeout):
            gefragt.append(pfad)
            if pfad.startswith("/api/mcp/elements"):
                return {"success": True, "window": {"title": "Notizen"}, "elements": []}
            return antwort

        with mock.patch.object(self.server, "_http", side_effect=dienst):
            ergebnis = self.server.call_tool("desktop_screenshot", {"monitor": 2})
        self.http.start()
        self.assertEqual(Path(ergebnis["pfad"]).read_bytes(), bild)
        self.assertEqual((ergebnis["bytes"], ergebnis["breite"], ergebnis["monitor"]), (len(bild), 4, 2))
        # erst die Element-Pruefung des aktiven Fensters, dann das Bild
        self.assertEqual(gefragt, ["/api/mcp/elements?max_elements=200", "/api/desktop/screenshot?monitor=2"])

    def _foto_mit(self, elemente_antwort):
        self.http.stop()
        gefragt = []

        def dienst(method, pfad, body=None, *, timeout):
            gefragt.append(pfad)
            if pfad.startswith("/api/mcp/elements"):
                return elemente_antwort
            return {"screenshot": {"data": base64.b64encode(b"bild").decode(), "width": 4, "height": 3}}

        try:
            with mock.patch.object(self.server, "_http", side_effect=dienst):
                with self.assertRaises(self.server.ToolError) as fehler:
                    self.server.call_tool("desktop_screenshot", {})
        finally:
            self.http.start()
        return str(fehler.exception), gefragt

    def test_no_screenshot_while_a_blocked_window_is_visible_or_active(self) -> None:
        bilder = Path(self.ordner.name) / "bilder"
        # 1. gesperrtes Fenster irgendwo sichtbar: der Dienst wird gar nicht gefragt
        self.sichtbar = [{"programm": "editor.exe", "titel": "Notizen"}, {"programm": "browser.exe", "titel": "Mein Banking"}]
        meldung, gefragt = self._foto_mit({"success": True, "window": {"title": "Notizen"}, "elements": []})
        self.assertTrue(meldung.startswith("gesperrt:"))
        self.assertEqual(gefragt, [])
        # 2. aktives Fenster nach Programm gesperrt
        self.sichtbar = []
        self.vorn = {"programm": "keepass.exe", "titel": "Tresor", "hwnd": 7}
        meldung, gefragt = self._foto_mit({"success": True, "window": {"title": "Tresor"}, "elements": []})
        self.assertTrue(meldung.startswith("gesperrt:"))
        self.assertEqual(gefragt, [])
        # 3. unverfaenglicher Titel, aber ein Kennwortfeld im aktiven Fenster
        self.vorn = None
        feld = {"name": "", "control_type": "EditControl", "is_password": True,
                "bounds": {"left": 5, "top": 5, "width": 50, "height": 20}}
        meldung, gefragt = self._foto_mit({"success": True, "window": {"title": "Seite"}, "elements": [feld]})
        self.assertTrue(meldung.startswith("gesperrt:"))
        self.assertEqual(gefragt, ["/api/mcp/elements?max_elements=200"])  # nie der Bild-Dienst
        # 4. Elemente nicht pruefbar: Fehler, ebenfalls kein Bild
        meldung, gefragt = self._foto_mit({"success": False})
        self.assertTrue(meldung.startswith("dienst_fehler:"))
        self.assertEqual(gefragt, ["/api/mcp/elements?max_elements=200"])
        self.assertFalse(bilder.exists() and any(bilder.iterdir()))  # keine Bilddatei entstanden

    def test_elements_come_back_as_click_points(self) -> None:
        self.http.stop()
        antwort = {
            "success": True,
            "window": {"title": "Editor"},
            "elements": [
                {"name": "Speichern", "control_type": "ButtonControl", "is_enabled": True,
                 "bounds": {"left": 100, "top": 40, "width": 60, "height": 20}},
                {"name": "unsichtbar", "control_type": "ButtonControl", "bounds": {"left": 0, "top": 0, "width": 0, "height": 0}},
            ],
        }
        with mock.patch.object(self.server, "_http", return_value=antwort):
            ergebnis = self.server.call_tool("desktop_elements", {})
        self.http.start()
        self.assertEqual(
            ergebnis,
            {"gesperrt": False, "fenster": "Editor", "programm": "editor.exe", "elemente_gekuerzt": False,
             "sichtbare_fenster": [],
             "elemente": [{"name": "Speichern", "typ": "Button", "x": 130, "y": 50, "aktiv": True}]},
        )

    def _knoepfe(self, anzahl: int) -> list:
        return [{"name": f"Knopf {i}", "control_type": "ButtonControl", "is_enabled": True,
                 "bounds": {"left": 10 * i, "top": 40, "width": 8, "height": 20}} for i in range(anzahl)]

    def test_elements_give_the_whole_window_and_the_other_windows(self) -> None:
        self.http.stop()
        self.sichtbar = [{"programm": "editor.exe", "titel": "Notizen"},
                         {"programm": "rechner.exe", "titel": "Rechner"},
                         {"programm": "keepass.exe", "titel": "Tresor"}]
        fragen = []

        def dienst(method, pfad, body=None, *, timeout):
            fragen.append(pfad)
            return {"success": True, "window": {"title": "Notizen"}, "elements": self._knoepfe(150)}

        with mock.patch.object(self.server, "_http", side_effect=dienst):
            ergebnis = self.server.call_tool("desktop_elements", {})
        self.http.start()
        self.assertEqual(fragen, ["/api/mcp/elements?max_elements=200"])  # 200 pruefen, 120 zeigen
        self.assertEqual(len(ergebnis["elemente"]), 120)
        self.assertTrue(ergebnis["elemente_gekuerzt"])
        self.assertEqual(ergebnis["programm"], "editor.exe")
        # Das gesperrte Fenster steht ohne Programm und Titel in der Liste.
        self.assertEqual(ergebnis["sichtbare_fenster"], [
            {"gesperrt": False, "programm": "editor.exe", "titel": "Notizen"},
            {"gesperrt": False, "programm": "rechner.exe", "titel": "Rechner"},
            {"gesperrt": True}])

    def test_a_blocked_active_window_gives_no_elements_and_is_not_even_asked(self) -> None:
        leer = {"gesperrt": True, "sperre": {"grund": "fenster"}, "fenster": "", "programm": "", "elemente": [],
                "sichtbare_fenster": []}
        self.vorn = {"programm": "keepass.exe", "titel": "Tresor", "hwnd": 7}
        self.assertEqual(self.server.call_tool("desktop_elements", {}), leer)
        self.assertEqual(self.aufrufe, [])
        # Kennwortfeld weit hinten in einem unverfaenglichen Fenster: gesperrt, ohne Titel.
        self.vorn = None
        self.http.stop()
        elemente = self._knoepfe(150) + [{"name": "", "control_type": "EditControl", "is_password": True,
                                          "bounds": {"left": 5, "top": 5, "width": 50, "height": 20}}]
        leer["sperre"] = {"grund": "inhalt", "programm": "chrome"}
        with mock.patch.object(self.server, "_http",
                               return_value={"success": True, "window": {"title": "Seite"}, "elements": elemente}), \
                mock.patch.object(self.server.blick, "programm_aus_pid", lambda pid: "chrome"):
            self.assertEqual(self.server.call_tool("desktop_elements", {}), leer)
        self.http.start()

    def test_screen_text_is_withheld_while_a_blocked_window_is_visible(self) -> None:
        gesperrt = {"text": "", "gekuerzt": False, "gesperrt": True, "monitore": []}
        self.sichtbar = [{"programm": "editor.exe", "titel": "Notizen"}, {"programm": "browser.exe", "titel": "Mein Banking"}]
        self.assertEqual(self.server.call_tool("desktop_screen_read", {}), gesperrt)
        self.assertEqual(self.aufrufe, [])  # der Dienst liest alle Fenster, also gar nicht fragen
        self.sichtbar = []
        self.vorn = {"programm": "browser.exe", "titel": "Anmelden", "hwnd": 3}
        self.assertEqual(self.server.call_tool("desktop_screen_read", {}), gesperrt)
        self.assertEqual(self.aufrufe, [])
        self.vorn = None
        self.http.stop()
        with mock.patch.object(self.server, "_http", return_value={"success": True, "text": "x" * 13000, "monitors": []}):
            ergebnis = self.server.call_tool("desktop_screen_read", {})
        self.http.start()
        self.assertEqual((len(ergebnis["text"]), ergebnis["gekuerzt"], ergebnis["gesperrt"]), (12000, True, False))

    def _lesen_mit(self, elemente_antwort):
        """desktop_screen_read gegen einen Dienst, der diese Elemente meldet; merkt, was gefragt wurde."""
        self.http.stop()
        gefragt = []

        def dienst(method, pfad, body=None, *, timeout):
            gefragt.append(pfad)
            if pfad.startswith("/api/mcp/elements"):
                if isinstance(elemente_antwort, Exception):
                    raise elemente_antwort
                return elemente_antwort
            return {"success": True, "text": "geheimer Text vom Bildschirm", "monitors": []}

        try:
            with mock.patch.object(self.server, "_http", side_effect=dienst):
                return self.server.call_tool("desktop_screen_read", {}), gefragt
        finally:
            self.http.start()

    def test_screen_text_is_withheld_when_the_active_window_shows_a_password_field(self) -> None:
        # Programm und Titel unverfaenglich, kein gesperrtes Fenster sichtbar: Nur das Element verraet es.
        gesperrt = {"text": "", "gekuerzt": False, "gesperrt": True, "monitore": []}
        self.sichtbar = [{"programm": "browser.exe", "titel": "Seite"}]
        feld = {"name": "", "control_type": "EditControl", "is_password": True,
                "bounds": {"left": 5, "top": 5, "width": 50, "height": 20}}
        for elemente in ([feld], self._knoepfe(150) + [feld],
                         [{"name": "Kartennummer", "control_type": "EditControl",
                           "bounds": {"left": 5, "top": 5, "width": 50, "height": 20}}]):
            ergebnis, gefragt = self._lesen_mit({"success": True, "window": {"title": "Seite"}, "elements": elemente})
            self.assertEqual(ergebnis, gesperrt)
            # 200 Elemente geprueft, der Lese-Dienst gar nicht erst gefragt
            self.assertEqual(gefragt, ["/api/mcp/elements?max_elements=200"])

    def test_screen_text_is_withheld_when_the_elements_cannot_be_checked(self) -> None:
        for antwort in ({"success": False}, "unlesbar", self.server.ToolError("dienst_fehler: aus")):
            self.http.stop()
            gefragt = []

            def dienst(method, pfad, body=None, *, timeout, antwort=antwort):
                gefragt.append(pfad)
                if isinstance(antwort, Exception):
                    raise antwort
                return antwort

            try:
                with mock.patch.object(self.server, "_http", side_effect=dienst):
                    with self.assertRaises(self.server.ToolError):
                        self.server.call_tool("desktop_screen_read", {})
            finally:
                self.http.start()
            self.assertEqual(gefragt, ["/api/mcp/elements?max_elements=200"])  # der Lese-Dienst nie

    def test_a_blocked_look_does_not_count_as_looking(self) -> None:
        kennung = self.server.call_tool("desktop_task_start", {"task": "blind"})["id"]
        self.sichtbar = [{"programm": "browser.exe", "titel": "Mein Banking"}]
        self.assertTrue(self.server.call_tool("desktop_screen_read", {})["gesperrt"])
        self.vorn = {"programm": "keepass.exe", "titel": "Tresor", "hwnd": 7}
        self.assertTrue(self.server.call_tool("desktop_elements", {})["gesperrt"])
        with self.assertRaisesRegex(self.server.ToolError, "^nicht_hingesehen"):
            self.server.call_tool("desktop_task_step", {"task_id": kennung, "action": "key", "key": "enter"})

    # ── Sperrliste im Moment des Schritts (Lauf 50) ──────────────────────────────────────────────

    def _schritt_mit(self, kennung, elemente_antwort, schritt=None):
        """Ein Schritt gegen einen Dienst, der diese Elemente meldet; gibt (Fehler|Antwort, Aufrufe)."""
        self.http.stop()
        gefragt = []

        def dienst(method, pfad, body=None, *, timeout):
            gefragt.append((method, pfad.split("?")[0]))
            if pfad.startswith("/api/mcp/elements"):
                if isinstance(elemente_antwort, Exception):
                    raise elemente_antwort
                return elemente_antwort
            return {"success": True}

        try:
            with mock.patch.object(self.server, "_http", side_effect=dienst):
                try:
                    return self.server.call_tool(
                        "desktop_task_step", {"task_id": kennung, **(schritt or {"action": "type", "text": "hallo"})}), gefragt
                except self.server.ToolError as exc:
                    return exc, gefragt
        finally:
            self.http.start()

    def _gesperrt_geprueft(self, kennung, ergebnis, gefragt):
        self.assertIsInstance(ergebnis, self.server.ToolError)
        self.assertTrue(str(ergebnis).startswith("gesperrt: "), str(ergebnis))
        self.assertNotIn("POST", [g[0] for g in gefragt])
        stand = self.server.call_tool("desktop_task_status", {"task_id": kennung})
        self.assertEqual(stand["zustand"], "abgebrochen")
        self.assertEqual(stand["ergebnis"], self.server.SCHRITT_GESPERRT)
        letzter = stand["schritte"][-1]
        self.assertEqual((letzter["ok"], letzter["echt"]), (False, False))
        self.assertTrue(letzter["meldung"].startswith("gesperrt"))

    def test_a_step_is_refused_when_the_active_window_became_blocked_after_the_look(self) -> None:
        # Hingesehen wurde auf ein freies Fenster; danach liegt ein Fenster der Sperrliste vorn.
        os.environ["VIBEMIND_DESKTOP_AUSFUEHREN"] = "1"
        kennung = self.start()
        self.vorn = {"programm": "keepass.exe", "titel": "Tresor", "hwnd": 7}
        with self.assertRaisesRegex(self.server.ToolError, "^gesperrt: "):
            self.server.call_tool("desktop_task_step", {"task_id": kennung, "action": "type", "text": "hallo"})
        self.assertEqual(self.aufrufe, [])  # am Programm gesperrt: der Dienst wird nicht einmal gefragt
        stand = self.server.call_tool("desktop_task_status", {"task_id": kennung})
        self.assertEqual((stand["zustand"], stand["ergebnis"]), ("abgebrochen", self.server.SCHRITT_GESPERRT))

    def test_a_step_is_refused_when_a_tab_with_a_credentials_file_is_open(self) -> None:
        # Titel und Programm unverfaenglich; ein nicht aktiver Reiter traegt die Datei mit Zugangsdaten.
        os.environ["VIBEMIND_DESKTOP_AUSFUEHREN"] = "1"
        kennung = self.start()
        reiter = [{"name": "notiz.txt", "control_type": "TabItemControl"},
                  {"name": ".env.beispiel-credentials", "control_type": "TabItemControl"}]
        ergebnis, gefragt = self._schritt_mit(
            kennung, {"success": True, "window": {"title": "notiz.txt – Editor"}, "elements": reiter})
        self.assertEqual(gefragt, [("GET", "/api/mcp/elements")])
        self._gesperrt_geprueft(kennung, ergebnis, gefragt)

    def _kennwortfeld_nach_dem_blick(self, schritt) -> None:
        # Je Test eine Aufgabe: Kennungen sortieren nur sekundengenau.
        os.environ["VIBEMIND_DESKTOP_AUSFUEHREN"] = "1"
        kennung = self.start()
        feld = {"name": "", "control_type": "EditControl", "is_password": True,
                "bounds": {"left": 5, "top": 5, "width": 50, "height": 20}}
        ergebnis, gefragt = self._schritt_mit(
            kennung, {"success": True, "window": {"title": "Seite"}, "elements": self._knoepfe(150) + [feld]}, schritt)
        self._gesperrt_geprueft(kennung, ergebnis, gefragt)

    def test_a_click_is_refused_when_a_password_field_appeared_after_the_look(self) -> None:
        self._kennwortfeld_nach_dem_blick({"action": "click", "x": 3, "y": 4})

    def test_a_key_is_refused_when_a_password_field_appeared_after_the_look(self) -> None:
        self._kennwortfeld_nach_dem_blick({"action": "key", "key": "enter"})

    def test_a_hotkey_is_refused_when_a_password_field_appeared_after_the_look(self) -> None:
        self._kennwortfeld_nach_dem_blick({"action": "hotkey", "keys": ["ctrl", "v"]})

    def test_a_scroll_is_refused_when_a_password_field_appeared_after_the_look(self) -> None:
        self._kennwortfeld_nach_dem_blick({"action": "scroll", "direction": "down", "amount": 1})

    def test_the_block_check_also_runs_in_a_dry_run(self) -> None:
        kennung = self.start()  # ohne VIBEMIND_DESKTOP_AUSFUEHREN
        ergebnis, gefragt = self._schritt_mit(
            kennung, {"success": True, "window": {"title": "zugang.kdbx – Tresor"}, "elements": []})
        self._gesperrt_geprueft(kennung, ergebnis, gefragt)

    def test_a_step_is_not_sent_when_the_elements_cannot_be_checked(self) -> None:
        # Lieber kein Schritt als ein Schritt ins Ungewisse. Die Aufgabe laeuft weiter.
        os.environ["VIBEMIND_DESKTOP_AUSFUEHREN"] = "1"
        kennung = self.start()
        for antwort in ({"success": False}, self.server.ToolError("dienst_fehler: aus")):
            ergebnis, gefragt = self._schritt_mit(kennung, antwort)
            self.assertEqual(gefragt, [("GET", "/api/mcp/elements")])
            self.assertEqual((ergebnis["schritt"]["ok"], ergebnis["schritt"]["echt"]), (False, False))
            self.assertTrue(ergebnis["schritt"]["meldung"].startswith("dienst_fehler"))
            self.blick()
        self.assertEqual(self.server.call_tool("desktop_task_status", {"task_id": kennung})["zustand"], "laeuft")

    def test_waiting_needs_no_block_check(self) -> None:
        kennung = self.start()
        self.vorn = {"programm": "keepass.exe", "titel": "Tresor", "hwnd": 7}
        self.server.call_tool("desktop_task_step", {"task_id": kennung, "action": "wait", "seconds": 0})
        self.assertEqual(self.aufrufe, [])
        self.assertEqual(self.server.call_tool("desktop_task_status", {"task_id": kennung})["zustand"], "laeuft")

    def test_the_task_book_checks_still_come_first(self) -> None:
        # Not-Aus und fehlender Blick werden gemeldet, bevor irgendein Dienst gefragt wird.
        kennung = self.server.call_tool("desktop_task_start", {"task": "Reihenfolge"})["id"]
        self.vorn = {"programm": "keepass.exe", "titel": "Tresor", "hwnd": 7}
        with self.assertRaisesRegex(self.server.ToolError, "^nicht_hingesehen"):
            self.server.call_tool("desktop_task_step", {"task_id": kennung, "action": "key", "key": "enter"})
        self.assertEqual(self.aufrufe, [])
        self.assertEqual(self.server.call_tool("desktop_task_status", {"task_id": kennung})["zustand"], "laeuft")

    def test_the_element_check_may_take_longer_than_other_reads(self) -> None:
        # Der erste Zugriff auf ein frisch gestartetes Fenster brauchte gemessen rund 30 s.
        self.http.stop()
        fristen = {}

        def dienst(method, pfad, body=None, *, timeout):
            fristen[pfad.split("?")[0]] = timeout
            if pfad.startswith("/api/mcp/elements"):
                return {"success": True, "window": {"title": "Notizen"}, "elements": []}
            return {"success": True, "text": "", "monitors": []}

        try:
            with mock.patch.object(self.server, "_http", side_effect=dienst):
                self.server.call_tool("desktop_screen_read", {})
                self.server.call_tool("desktop_elements", {})
        finally:
            self.http.start()
        self.assertEqual(fristen, {"/api/mcp/elements": 45, "/api/mcp/read-screen": 20})
        self.assertLess(self.server.ELEMENTE_PRUEF_TIMEOUT, 60)  # OpenFang gibt dem Dienst 60 s

    def test_screen_text_comes_after_the_element_check_passed(self) -> None:
        ergebnis, gefragt = self._lesen_mit({"success": True, "window": {"title": "Notizen"}, "elements": self._knoepfe(3)})
        self.assertEqual((ergebnis["text"], ergebnis["gesperrt"]), ("geheimer Text vom Bildschirm", False))
        self.assertEqual(gefragt, ["/api/mcp/elements?max_elements=200", "/api/mcp/read-screen"])

    def test_stdio_round_trip(self) -> None:
        zeilen = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "desktop_task_start", "arguments": {"task": "Prüfung äöü"}}},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "nope", "arguments": {}}},
        ]
        lauf = subprocess.run(
            [sys.executable, str(SERVER_PATH)],
            input="\n".join(json.dumps(z, ensure_ascii=False) for z in zeilen) + "\n",
            capture_output=True,
            encoding="utf-8",
            timeout=30,
            env={**os.environ},
        )
        antworten = [json.loads(z) for z in lauf.stdout.splitlines()]
        self.assertEqual(antworten[0]["result"]["serverInfo"]["name"], "spaces-desktop")
        aufgabe = json.loads(antworten[1]["result"]["content"][0]["text"])
        self.assertEqual((aufgabe["aufgabe"], aufgabe["trocken"]), ("Prüfung äöü", True))
        self.assertTrue(antworten[2]["result"]["isError"])


if __name__ == "__main__":
    unittest.main()
