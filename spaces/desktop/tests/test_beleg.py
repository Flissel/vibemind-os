"""Beleg des Gehirns fuer die handelnden Werkzeuge: Hand-Klick, Aufgabenstart, Schritt.

Mit VIBEMIND_DESKTOP_NUR_GETIPPT=1 laeuft keines davon ohne gueltigen Beleg; die lesenden Werkzeuge
bleiben frei. Kein Test klickt oder tippt: Der Desktop-Dienst ist ersetzt. Schluessel, Texte und
Titel sind erfunden.
"""

from __future__ import annotations

import hashlib
import hmac
import importlib.util
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

SERVER_PATH = Path(__file__).resolve().parents[1] / "mcp_server.py"
SCHLUESSEL = "erfundener-testschluessel-mit-mehr-als-32-zeichen"


def load_server():
    spec = importlib.util.spec_from_file_location("spaces_desktop_mcp_server_beleg_alle", SERVER_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class BelegTests(unittest.TestCase):
    def setUp(self) -> None:
        self.server = load_server()
        self.ordner = tempfile.TemporaryDirectory()
        self.addCleanup(self.ordner.cleanup)
        env = mock.patch.dict(os.environ, {
            "VIBEMIND_DESKTOP_AUFGABEN_DIR": self.ordner.name, "VIBEMIND_DESKTOP_AUSFUEHREN": "1",
            "VIBEMIND_DESKTOP_NUR_GETIPPT": "1", "VIBEMIND_EINGABE_SCHLUESSEL": SCHLUESSEL}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("VIBEMIND_EINGABE_SCHLUESSEL_FILE", None)
        os.environ.pop("DESKTOP_AUTOMATION_URL", None)
        self.aufrufe: list = []

        def dienst(method, pfad, body=None, *, timeout):
            self.aufrufe.append((method, pfad.split("?")[0], body))
            return {"success": True, "window": {"title": "Notizen"}, "elements": [], "text": "", "monitors": []}

        ersatz = ((self.server, "_http", dienst),
                  (self.server, "_punkt_pruefen", lambda aktiv, art, an_dienst: None),
                  (self.server.blick, "vordergrund", lambda: {"hwnd": 7, "titel": "Notizen", "programm": "notepad"}),
                  (self.server.blick, "sichtbare_fenster", lambda: []),
                  (self.server.blick, "programm_aus_pid", lambda pid: "notepad"),
                  (self.server.blick, "fenster_unter_punkt",
                   lambda x, y: {"hwnd": 7, "titel": "Unbenannt - Editor", "programm": "notepad"}))
        for ziel, name, wert in ersatz:
            p = mock.patch.object(ziel, name, wert)
            p.start()
            self.addCleanup(p.stop)

    # ── Hilfen ──────────────────────────────────────────────────────────────

    def zeichen(self, werkzeug, argumente, *, zeit=None, zweck=None, schluessel=SCHLUESSEL):
        """So zeichnet das Gehirn: abgeleiteter Schluessel je Werkzeug."""
        zeit = int(time.time()) if zeit is None else int(zeit)
        unter = hmac.new(schluessel.encode("utf-8"), (zweck or self.server.BELEG_ZWECKE[werkzeug]).encode("utf-8"),
                         hashlib.sha256).digest()
        stoff = f"{zeit}\n{self.server.beleg_text(werkzeug, argumente)}".encode("utf-8")
        return f"{zeit}." + hmac.new(unter, stoff, hashlib.sha256).hexdigest()

    def ruf(self, werkzeug, argumente, **mehr):
        return self.server.call_tool(werkzeug, {**argumente, "beleg": self.zeichen(werkzeug, argumente, **mehr)})

    def abgelehnt(self, werkzeug, argumente):
        with self.assertRaises(self.server.ToolError) as fehler:
            self.server.call_tool(werkzeug, argumente)
        self.assertEqual(str(fehler.exception), self.server.BELEG_ABGELEHNT)
        self.assertNotIn("POST", [a[0] for a in self.aufrufe])

    def buecher(self):
        return sorted(Path(self.ordner.name).glob("dt-*.json"))

    def start(self, text="Notiz schreiben") -> str:
        kennung = self.ruf("desktop_task_start", {"task": text})["id"]
        self.server.call_tool("desktop_screen_read", {})
        self.aufrufe.clear()
        return kennung

    # ── Ohne Beleg ist jedes handelnde Werkzeug zu ──────────────────────────

    def test_hand_klick_ohne_beleg_bucht_und_klickt_nichts(self) -> None:
        self.abgelehnt("desktop_hand_klick", {"x": 100, "y": 200})
        self.abgelehnt("desktop_hand_klick", {"x": 100, "y": 200, "beleg": ""})
        self.abgelehnt("desktop_hand_klick", {"x": 100, "y": 200, "beleg": "1.abc"})
        self.assertEqual((self.buecher(), self.aufrufe), ([], []))

    def test_aufgabenstart_ohne_beleg_legt_keine_aufgabe_an(self) -> None:
        self.abgelehnt("desktop_task_start", {"task": "Notiz schreiben"})
        self.assertEqual(self.buecher(), [])
        self.assertEqual(self.server.call_tool("desktop_task_status", {}), {"aufgabe": None})

    def test_schritt_ohne_beleg_wird_weder_gebucht_noch_gesendet(self) -> None:
        kennung = self.start()
        for schritt in ({"action": "click", "x": 1, "y": 2}, {"action": "type", "text": "hallo"},
                        {"action": "key", "key": "enter"}, {"action": "hotkey", "keys": ["ctrl", "s"]},
                        {"action": "scroll", "direction": "down", "amount": 1},
                        {"action": "wait", "seconds": 0}, {"action": "note", "text": "Vermerk"}):
            self.abgelehnt("desktop_task_step", {"task_id": kennung, **schritt})
        self.assertEqual(self.server.call_tool("desktop_task_status", {"task_id": kennung})["schritte"], [])
        self.assertEqual(self.aufrufe, [])

    def test_ohne_gueltigen_beleg_erfaehrt_der_aufrufer_nichts_ueber_seine_angaben(self) -> None:
        # Auch unsinnige Angaben fuehren nur zur Ablehnung, nicht zu einer Auskunft ueber den Fehler.
        self.abgelehnt("desktop_task_step", {"task_id": "gibt-es-nicht", "action": "shell"})
        self.abgelehnt("desktop_task_start", {"task": ""})
        self.abgelehnt("desktop_hand_klick", {"x": "links", "y": None})

    # ── Mit Beleg laeuft es ─────────────────────────────────────────────────

    def test_hand_klick_mit_beleg_klickt(self) -> None:
        stand = self.ruf("desktop_hand_klick", {"x": 100, "y": 200})
        self.assertEqual((stand["ok"], stand["echt"]), (True, True))
        self.assertEqual([a for a in self.aufrufe if a[0] == "POST"], [("POST", "/api/mcp/click", {"x": 100, "y": 200})])

    def test_aufgabe_und_schritte_mit_beleg_laufen(self) -> None:
        kennung = self.start()
        for schritt in ({"action": "type", "text": "Hallo Wält", "why": "Text schreiben"},
                        {"action": "wait", "seconds": 0.5}, {"action": "note", "text": "Vermerk"},
                        {"action": "click", "x": 3, "y": 4}):
            if schritt["action"] in ("type", "click"):
                self.server.call_tool("desktop_screen_read", {})
            with mock.patch.object(self.server.time, "sleep", lambda s: None):
                antwort = self.ruf("desktop_task_step", {"task_id": kennung, **schritt})
            self.assertTrue(antwort["schritt"]["ok"], schritt)
        self.assertEqual([a[1] for a in self.aufrufe if a[0] == "POST"], ["/api/mcp/type", "/api/mcp/click"])

    # ── Woran der Beleg gebunden ist ────────────────────────────────────────

    def test_ein_beleg_fuer_ein_werkzeug_gilt_nicht_fuer_ein_anderes(self) -> None:
        # Gleicher Schluessel, gleicher Text, aber der Zweck eines anderen Werkzeugs.
        for werkzeug, argumente in (("desktop_hand_klick", {"x": 1, "y": 2}), ("desktop_task_start", {"task": "x"})):
            for fremd in self.server.BELEG_ZWECKE:
                if fremd == werkzeug:
                    continue
                beleg = self.zeichen(werkzeug, argumente, zweck=self.server.BELEG_ZWECKE[fremd])
                self.abgelehnt(werkzeug, {**argumente, "beleg": beleg})
        self.assertEqual(len(set(self.server.BELEG_ZWECKE.values())), 4)

    def test_ein_zeichen_der_app_fuer_einen_hand_klick_ist_kein_beleg(self) -> None:
        # Die App zeichnet "hand-klick x y" mit dem Schluessel selbst (das prueft das Gehirn).
        zeit = int(time.time())
        app = f"{zeit}." + hmac.new(SCHLUESSEL.encode("utf-8"), f"{zeit}\nhand-klick 100 200".encode("utf-8"),
                                    hashlib.sha256).hexdigest()
        self.abgelehnt("desktop_hand_klick", {"x": 100, "y": 200, "beleg": app})

    def test_der_hand_klick_beleg_gilt_nur_fuer_seinen_punkt(self) -> None:
        beleg = self.zeichen("desktop_hand_klick", {"x": 100, "y": 200})
        self.abgelehnt("desktop_hand_klick", {"x": 101, "y": 200, "beleg": beleg})
        self.abgelehnt("desktop_hand_klick", {"x": 200, "y": 100, "beleg": beleg})

    def test_der_start_beleg_gilt_nur_fuer_seinen_auftragstext(self) -> None:
        beleg = self.zeichen("desktop_task_start", {"task": "Notiz schreiben"})
        self.abgelehnt("desktop_task_start", {"task": "Notiz schreiben und senden", "beleg": beleg})
        self.assertNotIn("Notiz", self.server.beleg_text("desktop_task_start", {"task": "Notiz schreiben"}))

    def test_der_schritt_beleg_gilt_nur_fuer_aufgabe_art_und_angaben(self) -> None:
        kennung = self.start()
        schritt = {"task_id": kennung, "action": "type", "text": "hallo", "why": "schreiben"}
        beleg = self.zeichen("desktop_task_step", schritt)
        for anders in ({**schritt, "text": "hallo welt"}, {**schritt, "why": "anders"},
                       {**schritt, "task_id": "dt-20260101-000000-abcdef"},
                       {"task_id": kennung, "action": "key", "key": "enter"},
                       {"task_id": kennung, "action": "type", "text": "hallo"}):
            self.abgelehnt("desktop_task_step", {**anders, "beleg": beleg})
        self.assertNotIn("hallo", self.server.beleg_text("desktop_task_step", schritt))

    def test_jeder_beleg_gilt_nur_einmal_und_nur_kurz(self) -> None:
        beleg = self.zeichen("desktop_hand_klick", {"x": 1, "y": 2})
        self.server.call_tool("desktop_hand_klick", {"x": 1, "y": 2, "beleg": beleg})
        self.aufrufe.clear()
        self.abgelehnt("desktop_hand_klick", {"x": 1, "y": 2, "beleg": beleg})
        jetzt = int(time.time())
        for zeit in (jetzt - 61, jetzt + 61):
            self.abgelehnt("desktop_hand_klick", {"x": 1, "y": 2,
                                                  "beleg": self.zeichen("desktop_hand_klick", {"x": 1, "y": 2}, zeit=zeit)})

    def test_fremder_oder_fehlender_schluessel_ist_zu(self) -> None:
        self.abgelehnt("desktop_task_start", {"task": "x", "beleg": self.zeichen(
            "desktop_task_start", {"task": "x"}, schluessel="ein-anderer-schluessel-mit-mehr-als-32-zeichen")})
        del os.environ["VIBEMIND_EINGABE_SCHLUESSEL"]
        self.abgelehnt("desktop_task_start", {"task": "x", "beleg": self.zeichen("desktop_task_start", {"task": "x"})})

    # ── Lesen bleibt frei, Beenden auch ─────────────────────────────────────

    def test_die_lesenden_werkzeuge_brauchen_keinen_beleg(self) -> None:
        kennung = self.start()
        for werkzeug, argumente in (("desktop_status", {}), ("desktop_fenster", {}), ("desktop_elements", {}),
                                    ("desktop_screen_read", {}), ("desktop_task_status", {}),
                                    ("desktop_task_status", {"task_id": kennung})):
            self.server.call_tool(werkzeug, argumente)  # wirft nicht
        # Beenden bedient den Rechner nicht und bleibt ohne Beleg (sonst hinge eine Aufgabe).
        stand = self.server.call_tool("desktop_task_finish", {"task_id": kennung, "state": "abgebrochen", "result": "Ende"})
        self.assertEqual(stand["zustand"], "abgebrochen")

    def test_ohne_schalter_wird_nirgends_ein_beleg_verlangt(self) -> None:
        del os.environ["VIBEMIND_DESKTOP_NUR_GETIPPT"]
        kennung = self.server.call_tool("desktop_task_start", {"task": "ohne Schalter"})["id"]
        self.server.call_tool("desktop_screen_read", {})
        self.assertTrue(self.server.call_tool(
            "desktop_task_step", {"task_id": kennung, "action": "key", "key": "enter", "beleg": "egal"})["schritt"]["ok"])

    # ── Der Beleg steht nirgends ────────────────────────────────────────────

    def test_kein_beleg_im_aufgabenbuch_in_antworten_fehlern_oder_dateinamen(self) -> None:
        belege = []

        def ruf(werkzeug, argumente):
            beleg = self.zeichen(werkzeug, argumente)
            belege.append(beleg.split(".", 1)[1])
            return self.server.call_tool(werkzeug, {**argumente, "beleg": beleg})

        antworten = [ruf("desktop_hand_klick", {"x": 5, "y": 6})]
        time.sleep(1.1)  # Kennungen sortieren nur sekundengenau: die naechste Aufgabe soll die juengste sein
        kennung = ruf("desktop_task_start", {"task": "Spurenprobe"})["id"]
        self.server.call_tool("desktop_screen_read", {})
        antworten.append(ruf("desktop_task_step", {"task_id": kennung, "action": "type", "text": "hallo"}))
        antworten.append(self.server.call_tool("desktop_task_status", {"task_id": kennung}))
        # eine Ablehnung nach gueltigem Beleg (Schritt ohne neuen Blick) nennt ihn auch nicht
        try:
            ruf("desktop_task_step", {"task_id": kennung, "action": "key", "key": "enter"})
        except self.server.ToolError as fehler:
            antworten.append(str(fehler))
        alles = json.dumps(antworten, ensure_ascii=False)
        for datei in Path(self.ordner.name).rglob("*"):
            alles += datei.name + (datei.read_text(encoding="utf-8") if datei.is_file() else "")
        for geheim in belege:
            self.assertNotIn(geheim, alles)
        self.assertNotIn("beleg", json.dumps(self.server.call_tool("desktop_task_status", {"task_id": kennung})))


if __name__ == "__main__":
    unittest.main()
