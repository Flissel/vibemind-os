"""Text, Foto und Suche zeigen alle sichtbaren Fenster: Im Zweifel bleibt alles davon zu.

Eine nicht lesbare Fensterliste, ein nicht lesbares Fenster und ein Fenster ohne Programmnamen gelten dafür als
gesperrt. Kein Test liest den echten Bildschirm: Desktop-Dienst, Fensterliste und die Funktionen von Windows sind
nachgebaut. Alle Titel sind erfunden.
"""

from __future__ import annotations

import base64
import ctypes
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SERVER_PATH = Path(__file__).resolve().parents[1] / "mcp_server.py"
EDITOR = {"hwnd": 1, "titel": "Notizen", "programm": "editor"}
BANK = {"hwnd": 2, "titel": "Beispielbank - Banking", "programm": "browser"}
OHNE_PROGRAMM = {"hwnd": 3, "titel": "Rechner", "programm": ""}
UNLESBAR = {"hwnd": 4, "titel": "", "programm": "", "unlesbar": True}
ELEMENTE = "/api/mcp/elements"
FUND = {"success": True, "source": "geometry_ocr", "element_location": {"x": 5, "y": 6}, "matched_text": "Speichern"}


def load_server():
    spec = importlib.util.spec_from_file_location("spaces_desktop_mcp_server_sicht", SERVER_PATH)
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
                                           "VIBEMIND_DESKTOP_AUSFUEHREN": "", "VIBEMIND_DESKTOP_NUR_GETIPPT": ""})
        env.start()
        self.addCleanup(env.stop)
        self.vorn: object = dict(EDITOR)
        self.sichtbar: object = [EDITOR]
        self.elemente: list = []
        self.fund: object = dict(FUND)
        self.gefragt: list = []

        def dienst(method, pfad, body=None, *, timeout):
            pfad = pfad.split("?")[0]
            self.gefragt.append(pfad)
            if pfad == ELEMENTE:
                return {"success": True, "window": {"title": "Notizen", "hwnd": 1}, "elements": self.elemente}
            if pfad == "/api/mcp/find-element":
                return self.fund
            return {"success": True, "text": "geheimer Text", "monitors": [],
                    "screenshot": {"data": base64.b64encode(b"bild").decode()}}

        for ziel, name, wert in ((self.server, "_http", dienst),
                                 (self.server.blick, "vordergrund", lambda: self.vorn),
                                 (self.server.blick, "sichtbare_fenster", lambda: self.sichtbar),
                                 (self.server.blick, "programm_aus_pid", lambda pid: "editor")):
            p = mock.patch.object(ziel, name, wert)
            p.start()
            self.addCleanup(p.stop)
        self.kennung = self.server.call_tool("desktop_task_start", {"task": "Probe"})["id"]

    def ruf(self, werkzeug: str, **angaben):
        self.gefragt.clear()
        return self.server.call_tool(werkzeug, angaben)

    def schritt_geht(self) -> bool:
        """Gilt der letzte Aufruf als Hinsehen? Danach ist der Blick verbraucht."""
        try:
            self.server.call_tool("desktop_task_step", {"task_id": self.kennung, "action": "key", "key": "enter"})
            return True
        except self.server.ToolError as exc:
            self.assertTrue(str(exc).startswith("nicht_hingesehen"), str(exc))
            return False


class FensterlisteTests(Aufbau):
    """Punkt 4."""

    LAGEN = {"Liste nicht lesbar": None, "ein unlesbares Fenster": [EDITOR, UNLESBAR],
             "ein Fenster ohne Programmnamen": [EDITOR, OHNE_PROGRAMM], "ein Eintrag ohne Form": [EDITOR, "?"]}

    def test_kein_text_und_kein_hinsehen(self) -> None:
        for name, lage in self.LAGEN.items():
            with self.subTest(name):
                self.sichtbar = lage
                self.assertEqual(self.ruf("desktop_screen_read"),
                                 {"text": "", "gekuerzt": False, "gesperrt": True, "monitore": []})
                self.assertEqual(self.gefragt, [])
                self.assertFalse(self.schritt_geht())

    def test_kein_foto(self) -> None:
        for name, lage in self.LAGEN.items():
            with self.subTest(name):
                self.sichtbar = lage
                with self.assertRaisesRegex(self.server.ToolError, "^gesperrt: .*Fensterliste.*nicht lesbar"):
                    self.ruf("desktop_screenshot")
                self.assertEqual(self.gefragt, [])
        self.assertFalse((self.ordner / "bilder").exists())

    def test_die_elemente_des_aktiven_fensters_gehen_weiter(self) -> None:
        # Sonst waere die Schleife blind: Geprueft ist das aktive Fenster, nur von ihm kommen Elemente.
        for lage, liste in ((None, []),
                            ([EDITOR, UNLESBAR], [{"gesperrt": False, "programm": "editor", "titel": "Notizen"},
                                                  {"gesperrt": True}]),
                            ([OHNE_PROGRAMM], [{"gesperrt": False, "programm": "", "titel": "Rechner"}])):
            self.sichtbar = lage
            ergebnis = self.ruf("desktop_elements")
            self.assertEqual((ergebnis["gesperrt"], ergebnis["fenster"], ergebnis["sichtbare_fenster"]),
                             (False, "Notizen", liste))
            self.assertTrue(self.schritt_geht())

    def test_desktop_fenster_nennt_unlesbare_als_gesperrt_und_solche_ohne_programm_wie_bisher(self) -> None:
        self.sichtbar = [EDITOR, UNLESBAR, OHNE_PROGRAMM]
        stand = self.ruf("desktop_fenster")
        self.assertEqual(stand["fenster"], [{"gesperrt": False, "programm": "editor", "titel": "Notizen"},
                                            {"gesperrt": True},
                                            {"gesperrt": False, "programm": "", "titel": "Rechner"}])
        self.assertEqual((stand["anzahl"], stand["gesperrt"]), (3, 1))

    def test_auch_hinter_der_kuerzung_zaehlt_ein_unlesbares_fenster(self) -> None:
        self.sichtbar = [EDITOR] * (self.server.FENSTER_HOECHSTENS + 5) + [UNLESBAR]
        self.assertIs(self.ruf("desktop_screen_read")["gesperrt"], True)

    def test_lesbare_fenster_mit_programm_lassen_text_und_foto_zu(self) -> None:
        for lage in ([EDITOR], []):
            self.sichtbar = lage
            self.assertEqual(self.ruf("desktop_screen_read")["text"], "geheimer Text")
            self.assertTrue(self.schritt_geht())
            self.assertEqual(self.ruf("desktop_screenshot")["bytes"], 4)

    def test_kommt_waehrend_der_elementpruefung_ein_gesperrtes_fenster_dazu_bleibt_alles_zu(self) -> None:
        for lage in ([EDITOR, BANK], None, [EDITOR, UNLESBAR]):
            def pruefen(lage=lage):
                self.sichtbar = lage
                return {"hwnd": 1}, None

            with self.subTest(lage=lage), mock.patch.object(self.server, "_fenster_pruefen", pruefen):
                self.sichtbar = [EDITOR]
                self.assertIs(self.ruf("desktop_screen_read")["gesperrt"], True)
                self.sichtbar = [EDITOR]
                self.assertEqual(self.ruf("desktop_find", text="x"), {"success": False, "gesperrt": True})
                self.sichtbar = [EDITOR]
                with self.assertRaisesRegex(self.server.ToolError, "^gesperrt: "):
                    self.ruf("desktop_screenshot")
                self.assertEqual(self.gefragt, [])

    def test_app_start_uebergeht_unlesbare_fenster(self) -> None:
        self.sichtbar = [UNLESBAR, OHNE_PROGRAMM, {"hwnd": 9, "titel": "Notizen", "programm": "notepad"}]
        self.assertEqual(self.server.app_start.fenster_von("editor"), (9, 0))


class FindTests(Aufbau):
    """Punkt 1: Die Suche liest denselben Bildschirm wie der Text und unterliegt derselben Sperre."""

    ZU = {"success": False, "gesperrt": True}

    def suche(self) -> dict:
        return self.ruf("desktop_find", text="Speichern")

    def test_ein_gesperrtes_oder_unlesbares_fenster_daneben_haelt_die_suche_auf(self) -> None:
        for lage in ([EDITOR, BANK], *FensterlisteTests.LAGEN.values()):
            with self.subTest(lage=lage):
                self.sichtbar = lage
                self.assertEqual(self.suche(), self.ZU)
                self.assertEqual(self.gefragt, [])
                self.assertFalse(self.schritt_geht())

    def test_ein_gesperrtes_aktives_fenster_haelt_die_suche_auf(self) -> None:
        self.vorn = dict(BANK)
        self.assertEqual(self.suche(), self.ZU)
        self.assertEqual(self.gefragt, [])
        self.vorn = dict(EDITOR)   # unverfänglich, aber mit Kennwortfeld
        self.elemente = [{"name": "", "control_type": "EditControl", "is_password": True}]
        self.assertEqual(self.suche(), self.ZU)
        self.assertEqual(self.gefragt, [ELEMENTE])
        self.elemente = []
        self.assertFalse(self.schritt_geht())

    def test_sind_die_elemente_nicht_pruefbar_wird_nicht_gesucht(self) -> None:
        with mock.patch.object(self.server, "_fenster_pruefen", side_effect=self.server.ToolError("dienst_fehler: x")), \
                self.assertRaisesRegex(self.server.ToolError, "^dienst_fehler"):
            self.suche()
        self.assertEqual(self.gefragt, [])
        self.assertFalse(self.schritt_geht())

    def test_ein_fund_zaehlt_als_hinsehen(self) -> None:
        self.assertEqual(self.suche(), FUND)
        self.assertEqual(self.gefragt, [ELEMENTE, "/api/mcp/find-element"])
        self.assertTrue(self.schritt_geht())

    def test_kein_fund_zaehlt_nicht_als_hinsehen(self) -> None:
        # success sagt beim Desktop-Dienst nur, wie sicher er ist: Ohne Fundort hat er nichts gefunden.
        ort = {"element_location": {"x": 5, "y": 6}}
        for fund in ({"success": False, "error": "nicht gefunden"}, {}, {"success": "true", **ort}, {"success": 1, **ort},
                     {"success": False, **ort}, {"success": True, "source": "validation_team", "element_location": None},
                     {"success": True}, {"success": True, "element_location": {"x": None, "y": 6}},
                     {"success": True, "element_location": {"x": 5}}, {"success": True, "element_location": "5,6"}):
            with self.subTest(fund=fund):
                self.fund = fund
                self.assertEqual(self.suche(), fund)
                self.assertFalse(self.schritt_geht())

    def test_ein_fund_aus_dem_zwischenspeicher_zaehlt_nicht_als_hinsehen(self) -> None:
        # Er stammt aus einer frueheren Suche; auf den Bildschirm hat dabei niemand gesehen.
        for quelle in ("pattern_store", "pattern_store_v2"):
            self.fund = {**FUND, "source": quelle}
            self.assertEqual(self.suche(), self.fund)
            self.assertFalse(self.schritt_geht())

    def test_ein_kein_fund_nimmt_ein_frueheres_hinsehen_nicht_zurueck(self) -> None:
        self.ruf("desktop_elements")
        self.fund = {"success": False}
        self.suche()
        self.assertTrue(self.schritt_geht())

    def test_ungueltige_angaben_fragen_gar_nichts(self) -> None:
        for angaben in ({}, {"text": ""}, {"text": "x", "monitor": 1}):
            with self.assertRaisesRegex(self.server.ToolError, "^eingabe_ungueltig"):
                self.ruf("desktop_find", **angaben)
            self.assertEqual(self.gefragt, [])

    def test_die_beschreibung_nennt_sperre_und_hinsehen(self) -> None:
        texte = {t["name"]: t["description"] for t in self.server.TOOLS}
        self.assertIn("gesperrt", texte["desktop_find"])
        self.assertIn("counts as a look", texte["desktop_find"])
        self.assertIn("gesperrt=true", texte["desktop_screen_read"])
        self.assertIn("desktop_find with a find", texte["desktop_task_step"])


@unittest.skipUnless(sys.platform == "win32", "nur Windows")
class NachgebautesWindowsTests(unittest.TestCase):
    """blick.sichtbare_fenster gegen nachgebaute Funktionen von Windows."""

    def setUp(self) -> None:
        self.server = load_server()
        self.blick = self.server.blick
        # hwnd -> Eigenschaften; "fehler" nennt die Funktion, die bei diesem Fenster scheitert.
        self.fenster: dict = {}
        self.enum_ergebnis = 1

        def von(hwnd) -> dict:
            # Wie ctypes ohne Angabe der Parameterarten: Eine Zahl ueber 32 Bit wird abgelehnt, ein HWND nicht.
            if isinstance(hwnd, int) and hwnd > 0xFFFFFFFF:
                raise ctypes.ArgumentError("int too long to convert")
            return self.fenster[getattr(hwnd, "value", hwnd)]

        def eigenschaft(name, feld, sonst):
            def funktion(hwnd, *_):
                f = von(hwnd)
                if f.get("fehler") == name:
                    raise OSError("nachgebaut")
                return f.get(feld, sonst)
            return funktion

        def titel(hwnd, puffer, _laenge):
            if von(hwnd).get("fehler") == "GetWindowTextW":
                raise OSError("nachgebaut")
            puffer.value = von(hwnd).get("gelesen", von(hwnd).get("titel", "Titel"))
            return len(puffer.value)

        def pid(hwnd, ziel):
            ziel._obj.value = von(hwnd).get("pid", 70)

        def verborgen(hwnd, _art, ziel, _groesse):
            ziel._obj.value = von(hwnd).get("verborgen", 0)
            return 0

        def alle(rueckruf, _param):
            for hwnd in self.fenster:
                rueckruf(hwnd, 0)
            return self.enum_ergebnis

        user32 = mock.Mock(spec=["IsWindowVisible", "GetWindow", "GetWindowLongPtrW", "GetWindowTextLengthW",
                                 "GetWindowTextW", "GetWindowThreadProcessId", "EnumWindows",
                                 "GetForegroundWindow", "MonitorFromWindow", "WindowFromPoint", "GetAncestor"])
        user32.IsWindowVisible = eigenschaft("IsWindowVisible", "sichtbar", 1)
        user32.GetWindow = eigenschaft("GetWindow", "besitzer", None)
        user32.GetWindowLongPtrW = eigenschaft("GetWindowLongPtrW", "stil", 0)
        user32.GetWindowTextLengthW = lambda hwnd: len(von(hwnd).get("titel", "Titel"))
        user32.GetWindowTextW, user32.GetWindowThreadProcessId, user32.EnumWindows = titel, pid, alle
        user32.GetForegroundWindow = mock.Mock(side_effect=lambda: next(iter(self.fenster)))
        user32.MonitorFromWindow = mock.Mock(return_value=None)
        user32.WindowFromPoint = mock.Mock(side_effect=lambda punkt: next(iter(self.fenster)))
        user32.GetAncestor = mock.Mock(side_effect=lambda hwnd, _art: hwnd)
        dwmapi = mock.Mock(spec=["DwmGetWindowAttribute"])
        dwmapi.DwmGetWindowAttribute = verborgen
        for ziel, name, wert in ((ctypes, "WinDLL", lambda name, **_: {"user32": user32, "dwmapi": dwmapi}[name]),
                                 (self.blick, "programm_aus_pid", lambda nummer: f"prog{nummer}")):
            p = mock.patch.object(ziel, name, wert)
            p.start()
            self.addCleanup(p.stop)

    def test_lesbare_hauptfenster_wie_bisher(self) -> None:
        self.fenster = {1: {"titel": "Notizen", "pid": 10}, 2: {"sichtbar": 0}, 3: {"besitzer": 1}, 4: {"stil": 0x80},
                        5: {"verborgen": 2}, 6: {"titel": ""}, 7: {"titel": "   "}, 8: {"titel": "Rechner", "pid": 80}}
        self.assertEqual(self.blick.sichtbare_fenster(), [
            {"hwnd": 1, "titel": "Notizen", "programm": "prog10"},
            {"hwnd": 8, "titel": "Rechner", "programm": "prog80"}])

    def test_ein_fenster_dessen_lesen_scheitert_steht_als_unlesbar_in_der_liste(self) -> None:
        for funktion in ("IsWindowVisible", "GetWindow", "GetWindowLongPtrW", "GetWindowTextW"):
            with self.subTest(funktion):
                self.fenster = {1: {"titel": "Notizen", "pid": 10}, 2: {"titel": "Geheim", "fehler": funktion}}
                self.assertEqual(self.blick.sichtbare_fenster(), [
                    {"hwnd": 1, "titel": "Notizen", "programm": "prog10"},
                    {"hwnd": 2, "titel": "", "programm": "", "unlesbar": True}])

    def test_ein_titel_der_sich_nicht_lesen_laesst_macht_das_fenster_unlesbar(self) -> None:
        # Windows nennt eine Laenge, liefert dann aber nichts: Der Titel koennte etwas Gesperrtes nennen.
        self.fenster = {1: {"titel": "Geheim", "gelesen": ""}, 2: {"titel": "   "}}
        self.assertEqual(self.blick.sichtbare_fenster(), [{"hwnd": 1, "titel": "", "programm": "", "unlesbar": True}])

    def test_eine_kennung_ueber_32_bit_macht_ein_fenster_nicht_unlesbar(self) -> None:
        # Sonst blieben Text und Foto zu und Tippen gesperrt, solange ein solches Fenster offen ist.
        gross = 0xFFFFFFFF80010A3C
        self.fenster = {gross: {"titel": "Notizen", "pid": 10}}
        self.assertEqual(self.blick.sichtbare_fenster(), [{"hwnd": gross, "titel": "Notizen", "programm": "prog10"}])
        self.assertEqual(self.blick.vordergrund(),
                         {"hwnd": gross, "titel": "Notizen", "pid": 10, "programm": "prog10", "monitor": None})

    def test_ein_nicht_gelesener_titel_macht_vordergrund_und_punkt_unlesbar(self) -> None:
        # Ein leerer Titel hiesse: geprueft und unverfaenglich. Dabei kam er nur nicht an.
        self.fenster = {1: {"titel": "Geheim", "gelesen": "", "pid": 10}}
        self.assertEqual(self.blick.vordergrund(), {"hwnd": 1, "titel": "", "pid": 10, "programm": "prog10",
                                                    "monitor": None, "unlesbar": True})
        self.assertIsNone(self.blick.fenster_unter_punkt(5, 6))

    def _lesen(self, programm: str, titel_vom_dienst: str = "") -> tuple:
        """desktop_elements und desktop_blick, wenn der Titel des aktiven Fensters nicht ankommt und der
        Desktop-Dienst keinen lesbaren Prozess nennt. Dazu, wie oft der Dienst gefragt wurde."""
        self.fenster = {1: {"titel": "Tresor", "gelesen": "", "pid": 10}}
        dienst = mock.Mock(return_value={"success": True, "window": {"title": titel_vom_dienst, "hwnd": 1, "pid": None},
                                         "elements": [{"name": "Eintrag 1", "control_type": "ButtonControl",
                                                       "bounds": {"left": 1, "top": 1, "width": 9, "height": 9}}]})
        with mock.patch.object(self.blick, "programm_aus_pid", lambda pid: programm if pid == 10 else ""), \
                mock.patch.object(self.server, "_http", dienst):
            ergebnisse = [self.server.call_tool(name, {}) for name in ("desktop_elements", "desktop_blick")]
        return (*ergebnisse, dienst.call_count)

    def test_ein_gesperrtes_programm_bleibt_auch_ohne_gelesenen_titel_gesperrt(self) -> None:
        elemente, blick, gefragt = self._lesen("keepass")
        self.assertEqual((elemente["gesperrt"], elemente["sperre"], elemente["elemente"]), (True, {"grund": "fenster"}, []))
        self.assertEqual(set(blick), {"gesperrt", "zeitpunkt", "dauer_ms"})
        self.assertIs(blick["gesperrt"], True)
        self.assertEqual(gefragt, 0)   # schon am Programm erkannt

    def test_ohne_gelesenen_titel_gilt_beim_lesen_der_titel_vom_dienst(self) -> None:
        elemente, blick, _ = self._lesen("editor", "Notizen")
        self.assertEqual((elemente["gesperrt"], elemente["programm"], elemente["fenster"]), (False, "editor", "Notizen"))
        self.assertEqual((blick["gesperrt"], blick["programm"], blick["fenstertitel"]), (False, "editor", "Notizen"))
        elemente, blick, _ = self._lesen("editor", "Beispielbank - Banking")
        self.assertEqual((elemente["gesperrt"], blick["gesperrt"]), (True, True))

    def test_auch_ohne_gelesenen_titel_steht_dabei_wer_das_fenster_verdeckt(self) -> None:
        # Fuer den Hinweis reicht der Programmname; sonst hiesse es, nichts liege darueber.
        self.fenster = {1: {"titel": "Geheim", "gelesen": "", "pid": 10}}
        with mock.patch.object(self.blick, "fenster_mitte", lambda hwnd: (5, 6)):
            self.assertEqual(self.blick.verdeckt_von(2), "prog10")
            self.assertIsNone(self.blick.verdeckt_von(1))   # es liegt selbst oben

    def test_ein_fenster_ohne_titel_bleibt_lesbar(self) -> None:
        self.fenster = {1: {"titel": "", "pid": 10}}
        self.assertEqual(self.blick.vordergrund(),
                         {"hwnd": 1, "titel": "", "pid": 10, "programm": "prog10", "monitor": None})
        self.assertEqual(self.blick.fenster_unter_punkt(5, 6), {"hwnd": 1, "titel": "", "programm": "prog10"})

    def test_ein_gelesener_titel_kommt_an(self) -> None:
        self.fenster = {1: {"titel": "Notizen", "pid": 10}}
        self.assertEqual(self.blick.vordergrund()["titel"], "Notizen")
        self.assertEqual(self.blick.fenster_unter_punkt(5, 6), {"hwnd": 1, "titel": "Notizen", "programm": "prog10"})

    def test_bricht_windows_die_aufzaehlung_ab_ist_die_liste_nicht_lesbar(self) -> None:
        self.fenster, self.enum_ergebnis = {1: {"titel": "Notizen"}}, 0
        self.assertIsNone(self.blick.sichtbare_fenster())


if __name__ == "__main__":
    unittest.main()
