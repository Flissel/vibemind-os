"""bubble_wurzel: festgelegte Wurzeln der Bubble setzen, anhaengen, herausnehmen. Erfundene Namen."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest
from unittest import mock

SERVER_PATH = Path(__file__).resolve().parents[1] / "mcp_server.py"


def load_server():
    spec = importlib.util.spec_from_file_location("spaces_ideas_mcp_server_wurzel", SERVER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _kennung(n: int) -> str:
    return f"a{n:07d}"


class WurzelTests(unittest.TestCase):
    def _lauf(self, argumente, *, karte=True, metadata=None):
        server = load_server()
        aufrufe = []

        def antwort(method, path, **kwargs):
            aufrufe.append((method, path, kwargs))
            if method == "GET" and path == "ideas":
                return [{"id": "b0b1e001", "metadata": metadata if metadata is not None else {"bewertungen": []}}]
            if method == "GET" and path == "canvas_nodes":
                return [{"id": argumente.get("id")}] if karte else []
            return [{"id": "b0b1e001", **kwargs["body"]}]
        with mock.patch.object(server, "_request", side_effect=antwort):
            ergebnis = server.call_tool("bubble_wurzel", argumente)
        return server, ergebnis, aufrufe

    @staticmethod
    def _patches(aufrufe):
        return [k for m, p, k in aufrufe if m == "PATCH"]

    # ── alter Aufruf ohne art: wie bisher ──

    def test_setzen_behaelt_die_uebrigen_metadaten(self) -> None:
        _s, ergebnis, aufrufe = self._lauf({"bubble_id": "b0b1e001", "id": "a0000002"})
        self.assertEqual(ergebnis, {"bubble_id": "b0b1e001", "wurzel": "a0000002", "wurzeln": ["a0000002"],
                                    "geaendert": True})
        (patch,) = self._patches(aufrufe)
        self.assertEqual(patch["body"], {"metadata": {"bewertungen": [], "wurzel": "a0000002",
                                                      "wurzeln": ["a0000002"]}})
        karte = [k for m, p, k in aufrufe if m == "GET" and p == "canvas_nodes"][0]
        self.assertEqual(karte["params"]["linked_idea_id"], "eq.b0b1e001")

    def test_loeschen_ohne_id(self) -> None:
        _s, ergebnis, aufrufe = self._lauf({"bubble_id": "b0b1e001"}, metadata={"wurzel": "a0000002"})
        self.assertEqual(ergebnis["wurzel"], None)
        self.assertEqual(ergebnis["wurzeln"], [])
        (patch,) = self._patches(aufrufe)
        self.assertEqual(patch["body"], {"metadata": {}})

    def test_fremde_karte_wird_abgelehnt_und_nichts_geschrieben(self) -> None:
        with self.assertRaisesRegex(Exception, "^idea_not_in_bubble") as fehler:
            self._lauf({"bubble_id": "b0b1e001", "id": "a0000009"}, karte=False)
        self.assertEqual(type(fehler.exception).__name__, "ToolError")

    def test_ist_ruecknehmbar(self) -> None:
        server = load_server()
        self.assertIn("bubble_wurzel", server.CHANGE_WRITE_TOOLS)
        schema = next(t for t in server.TOOLS if t["name"] == "bubble_wurzel")["inputSchema"]
        self.assertEqual(schema["properties"]["art"]["enum"], ["setzen", "dazu", "weg"])
        self.assertEqual(schema["required"], ["bubble_id"])

    # ── setzen ──

    def test_setzen_ersetzt_die_ganze_liste(self) -> None:
        alt = {"wurzel": "a0000001", "wurzeln": ["a0000001", "a0000003"]}
        _s, ergebnis, aufrufe = self._lauf({"bubble_id": "b0b1e001", "id": "a0000002", "art": "setzen"},
                                           metadata=alt)
        self.assertEqual(ergebnis["wurzeln"], ["a0000002"])
        (patch,) = self._patches(aufrufe)
        self.assertEqual(patch["body"], {"metadata": {"wurzel": "a0000002", "wurzeln": ["a0000002"]}})

    def test_setzen_ohne_id_loescht_alle(self) -> None:
        alt = {"wurzel": "a0000001", "wurzeln": ["a0000001", "a0000003"], "bewertungen": []}
        _s, ergebnis, aufrufe = self._lauf({"bubble_id": "b0b1e001", "art": "setzen"}, metadata=alt)
        self.assertEqual((ergebnis["wurzel"], ergebnis["wurzeln"]), (None, []))
        (patch,) = self._patches(aufrufe)
        self.assertEqual(patch["body"], {"metadata": {"bewertungen": []}})

    # ── dazu ──

    def test_dazu_haengt_an_und_die_erste_bleibt_wurzel(self) -> None:
        _s, ergebnis, aufrufe = self._lauf({"bubble_id": "b0b1e001", "id": "a0000002", "art": "dazu"},
                                           metadata={"wurzel": "a0000001"})
        self.assertEqual(ergebnis, {"bubble_id": "b0b1e001", "wurzel": "a0000001",
                                    "wurzeln": ["a0000001", "a0000002"], "geaendert": True})
        (patch,) = self._patches(aufrufe)
        self.assertEqual(patch["body"], {"metadata": {"wurzel": "a0000001", "wurzeln": ["a0000001", "a0000002"]}})

    def test_dazu_ohne_wurzel_ist_die_erste(self) -> None:
        _s, ergebnis, _a = self._lauf({"bubble_id": "b0b1e001", "id": "a0000002", "art": "dazu"})
        self.assertEqual((ergebnis["wurzel"], ergebnis["wurzeln"]), ("a0000002", ["a0000002"]))

    def test_dazu_doppelt_aendert_nichts_und_schreibt_nicht(self) -> None:
        alt = {"wurzel": "a0000001", "wurzeln": ["a0000001", "a0000002"]}
        _s, ergebnis, aufrufe = self._lauf({"bubble_id": "b0b1e001", "id": "a0000002", "art": "dazu"}, metadata=alt)
        self.assertEqual(ergebnis["wurzeln"], ["a0000001", "a0000002"])
        self.assertIs(ergebnis["geaendert"], False)
        self.assertEqual(self._patches(aufrufe), [])

    def test_dazu_doppelt_bei_alter_form_schreibt_die_liste_nach(self) -> None:
        # Nur metadata.wurzel (aelterer Schreiber): die Liste fehlt, sie wird ergaenzt.
        _s, ergebnis, aufrufe = self._lauf({"bubble_id": "b0b1e001", "id": "a0000001", "art": "dazu"},
                                           metadata={"wurzel": "a0000001"})
        self.assertEqual(ergebnis["wurzeln"], ["a0000001"])
        (patch,) = self._patches(aufrufe)
        self.assertEqual(patch["body"], {"metadata": {"wurzel": "a0000001", "wurzeln": ["a0000001"]}})

    def test_dazu_bis_zehn_dann_klarer_fehler(self) -> None:
        neun = [_kennung(n) for n in range(1, 10)]
        _s, ergebnis, _a = self._lauf({"bubble_id": "b0b1e001", "id": _kennung(10), "art": "dazu"},
                                      metadata={"wurzel": neun[0], "wurzeln": neun})
        self.assertEqual(len(ergebnis["wurzeln"]), 10)
        zehn = ergebnis["wurzeln"]
        with self.assertRaisesRegex(Exception, r"^too_many_roots: limit 10$") as fehler:
            self._lauf({"bubble_id": "b0b1e001", "id": _kennung(11), "art": "dazu"},
                       metadata={"wurzel": zehn[0], "wurzeln": zehn})
        self.assertEqual(type(fehler.exception).__name__, "ToolError")
        # Eine schon festgelegte darf auch bei zehn noch einmal kommen: kein Fehler, nichts geschrieben.
        _s, ergebnis, aufrufe = self._lauf({"bubble_id": "b0b1e001", "id": _kennung(4), "art": "dazu"},
                                           metadata={"wurzel": zehn[0], "wurzeln": zehn})
        self.assertIs(ergebnis["geaendert"], False)
        self.assertEqual(self._patches(aufrufe), [])

    def test_dazu_mit_fremder_karte_wird_abgelehnt(self) -> None:
        with self.assertRaisesRegex(Exception, "^idea_not_in_bubble"):
            self._lauf({"bubble_id": "b0b1e001", "id": "a0000009", "art": "dazu"}, karte=False,
                       metadata={"wurzel": "a0000001"})

    def test_dazu_und_weg_brauchen_eine_karte(self) -> None:
        for art in ("dazu", "weg"):
            with self.assertRaisesRegex(Exception, "^invalid_arguments: 'id'"):
                self._lauf({"bubble_id": "b0b1e001", "art": art})
        with self.assertRaisesRegex(Exception, "^invalid_arguments: 'art'"):
            self._lauf({"bubble_id": "b0b1e001", "id": "a0000002", "art": "alle"})

    # ── weg ──

    def test_weg_nimmt_genau_diese_heraus(self) -> None:
        alt = {"wurzel": "a0000001", "wurzeln": ["a0000001", "a0000002", "a0000003"]}
        _s, ergebnis, aufrufe = self._lauf({"bubble_id": "b0b1e001", "id": "a0000001", "art": "weg"}, metadata=alt)
        self.assertEqual((ergebnis["wurzel"], ergebnis["wurzeln"]), ("a0000002", ["a0000002", "a0000003"]))
        (patch,) = self._patches(aufrufe)
        self.assertEqual(patch["body"], {"metadata": {"wurzel": "a0000002", "wurzeln": ["a0000002", "a0000003"]}})

    def test_weg_der_letzten_loescht_beide_felder(self) -> None:
        _s, ergebnis, aufrufe = self._lauf({"bubble_id": "b0b1e001", "id": "a0000001", "art": "weg"},
                                           metadata={"wurzel": "a0000001", "wurzeln": ["a0000001"], "x": 1})
        self.assertEqual((ergebnis["wurzel"], ergebnis["wurzeln"]), (None, []))
        (patch,) = self._patches(aufrufe)
        self.assertEqual(patch["body"], {"metadata": {"x": 1}})

    def test_weg_einer_nicht_festgelegten_aendert_nichts(self) -> None:
        alt = {"wurzel": "a0000001", "wurzeln": ["a0000001"]}
        _s, ergebnis, aufrufe = self._lauf({"bubble_id": "b0b1e001", "id": "a0000005", "art": "weg"}, metadata=alt)
        self.assertEqual(ergebnis["wurzeln"], ["a0000001"])
        self.assertIs(ergebnis["geaendert"], False)
        self.assertEqual(self._patches(aufrufe), [])

    def test_weg_prueft_die_karte_nicht(self) -> None:
        # Eine geloeschte Karte muss als Wurzel herausgehen koennen.
        _s, ergebnis, aufrufe = self._lauf({"bubble_id": "b0b1e001", "id": "a0000002", "art": "weg"}, karte=False,
                                           metadata={"wurzel": "a0000001", "wurzeln": ["a0000001", "a0000002"]})
        self.assertEqual(ergebnis["wurzeln"], ["a0000001"])
        self.assertEqual([p for m, p, k in aufrufe if m == "GET"], ["ideas"])

    def test_veraltete_liste_gilt_nicht(self) -> None:
        # Ein aelterer Schreiber hat nur metadata.wurzel geaendert: die Liste beginnt nicht mit ihr.
        server = load_server()
        self.assertEqual(server._stored_roots({"wurzel": "a0000003", "wurzeln": ["a0000001", "a0000002"]}),
                         ["a0000003"])
        self.assertEqual(server._stored_roots({"wurzeln": ["a0000001"]}), [])
        self.assertEqual(server._stored_roots({"wurzel": "a0000001", "wurzeln": ["a0000001", "a0000001", 7]}),
                         ["a0000001"])

    def test_bubble_fehlt(self) -> None:
        server = load_server()
        with mock.patch.object(server, "_request", return_value=[]):
            with self.assertRaisesRegex(Exception, "^bubble_not_found"):
                server.call_tool("bubble_wurzel", {"bubble_id": "b0b1e001", "id": "a0000002", "art": "dazu"})

    def test_nicht_bestaetigtes_schreiben(self) -> None:
        server = load_server()

        def antwort(method, path, **kwargs):
            if method == "GET" and path == "ideas":
                return [{"id": "b0b1e001", "metadata": {}}]
            if method == "GET":
                return [{"id": "a0000002"}]
            return []
        with mock.patch.object(server, "_request", side_effect=antwort):
            with self.assertRaisesRegex(Exception, "^bubble_wurzel_unverified"):
                server.call_tool("bubble_wurzel", {"bubble_id": "b0b1e001", "id": "a0000002", "art": "dazu"})


if __name__ == "__main__":
    unittest.main()
