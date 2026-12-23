"""Einordnung einer Idee von Hand (bubble_einordnung): Pruefung, Schreibvorgang, Werkzeugliste.

Nur erfundene Testdaten (Stadtfest), keine echte Datenbank.
"""
from __future__ import annotations

import datetime
import importlib.util
import io
import json
from pathlib import Path
import unittest
from unittest import mock

SERVER_PATH = Path(__file__).resolve().parents[1] / "mcp_server.py"
BUBBLE = "b0b1e001"


def load_server():
    spec = importlib.util.spec_from_file_location("spaces_ideas_mcp_server_einordnung", SERVER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class EinordnungTests(unittest.TestCase):
    def _setzen(self, einordnung, **weitere):
        """Ein Aufruf gegen eine Attrappe; liefert Antwort und mitgeschriebene Datenbank-Aufrufe."""
        server = load_server()
        aufrufe = []

        def antwort(method, path, **kwargs):
            aufrufe.append((method, path, kwargs))
            return [{"id": BUBBLE, "title": "Stadtfest", **kwargs["body"]}]

        with mock.patch.object(server, "_request", side_effect=antwort):
            ergebnis = server.call_tool(
                "bubble_einordnung", {"bubble_id": BUBBLE, "einordnung": einordnung, **weitere})
        return ergebnis, aufrufe

    def _pruefe_schreibvorgang(self, aufrufe, category) -> None:
        self.assertEqual(len(aufrufe), 1)
        method, path, kwargs = aufrufe[0]
        self.assertEqual((method, path), ("PATCH", "ideas"))
        self.assertEqual(kwargs["params"], {"id": f"eq.{BUBBLE}", "parent_id": "is.null"})
        body = kwargs["body"]
        self.assertEqual(set(body), {"category", "auto_classified", "classification_confidence", "classified_at"})
        self.assertEqual(body["category"], category)
        self.assertIs(body["auto_classified"], False)
        self.assertIsNone(body["classification_confidence"])
        am = datetime.datetime.fromisoformat(body["classified_at"])
        self.assertIsNotNone(am.tzinfo)
        alter = datetime.datetime.now(datetime.timezone.utc) - am
        self.assertTrue(datetime.timedelta(0) <= alter < datetime.timedelta(minutes=1), alter)

    def test_jede_erlaubte_einordnung_wird_geschrieben(self) -> None:
        for einordnung in ("marketing", "crowdfunding", "code_project", "research", "general"):
            with self.subTest(einordnung=einordnung):
                ergebnis, aufrufe = self._setzen(einordnung)
                self._pruefe_schreibvorgang(aufrufe, einordnung)
                self.assertEqual(ergebnis, {"bubble_id": BUBBLE, "einordnung": einordnung})

    def test_leer_nimmt_die_einordnung_weg(self) -> None:
        ergebnis, aufrufe = self._setzen("")
        self._pruefe_schreibvorgang(aufrufe, None)
        self.assertEqual(ergebnis, {"bubble_id": BUBBLE, "einordnung": ""})

    def test_mit_aenderung_id(self) -> None:
        ergebnis, aufrufe = self._setzen("marketing", aenderung_id="plan_1")
        self._pruefe_schreibvorgang(aufrufe, "marketing")
        self.assertEqual(ergebnis, {"bubble_id": BUBBLE, "einordnung": "marketing"})

    def test_aenderung_id_reist_als_kopf_zur_datenbank(self) -> None:
        """Daran fassen die Ausloeser der Datenbank die Zeile zu einer Aenderung zusammen ("Zurueck")."""
        server = load_server()
        anfragen = []

        def urlopen(anfrage, timeout):
            anfragen.append(anfrage)
            return io.BytesIO(json.dumps([{"id": BUBBLE}]).encode("utf-8"))

        umgebung = {"SUPABASE_URL": "http://127.0.0.1:9", "SUPABASE_SERVICE_ROLE_KEY": "probe"}
        with mock.patch.dict(server.os.environ, umgebung), \
                mock.patch.object(server.urllib.request, "urlopen", side_effect=urlopen):
            for einordnung in ("marketing", ""):
                server.call_tool("bubble_einordnung",
                                 {"bubble_id": BUBBLE, "einordnung": einordnung, "aenderung_id": "ideen_1"})
        self.assertEqual([(a.get_method(), a.get_header("X-aenderung-id")) for a in anfragen],
                         [("PATCH", "ideen_1"), ("PATCH", "ideen_1")])
        self.assertEqual([json.loads(a.data)["category"] for a in anfragen], ["marketing", None])

    def test_ungueltige_argumente_schreiben_nichts(self) -> None:
        server = load_server()
        gut = {"bubble_id": BUBBLE, "einordnung": "marketing"}
        faelle = [{**gut, "einordnung": wert} for wert in ("Marketing", "werbung", " marketing", None, 3, ["marketing"])]
        faelle += [
            {"bubble_id": BUBBLE},
            {"einordnung": "marketing"},
            {**gut, "bubble_id": "b0b1e001&parent_id=not.is.null"},
            {**gut, "channels": ["email"]},
        ]
        with mock.patch.object(server, "_request") as request:
            for argumente in faelle:
                with self.subTest(argumente=argumente):
                    with self.assertRaisesRegex(server.ToolError, "^invalid_arguments"):
                        server.call_tool("bubble_einordnung", argumente)
        request.assert_not_called()

    def test_unbekannte_idee(self) -> None:
        server = load_server()
        with mock.patch.object(server, "_request", return_value=[]):
            with self.assertRaisesRegex(server.ToolError, "^bubble_not_found$"):
                server.call_tool("bubble_einordnung", {"bubble_id": BUBBLE, "einordnung": "marketing"})

    def test_werkzeugliste(self) -> None:
        server = load_server()
        self.assertEqual(
            server.BUBBLE_CATEGORIES, ("marketing", "crowdfunding", "code_project", "research", "general"))
        self.assertIn("bubble_einordnung", server.CHANGE_WRITE_TOOLS)
        schema = next(t for t in server.TOOLS if t["name"] == "bubble_einordnung")["inputSchema"]
        self.assertEqual(set(schema["properties"]), {"bubble_id", "einordnung", "aenderung_id"})
        self.assertEqual(schema["properties"]["einordnung"]["enum"], ["", *server.BUBBLE_CATEGORIES])
        self.assertEqual(schema["required"], ["bubble_id", "einordnung"])
        self.assertIs(schema["additionalProperties"], False)


if __name__ == "__main__":
    unittest.main()
