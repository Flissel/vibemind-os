"""Prototyp-Karten (Dokument-Art "prototyp"): Ansicht, Schutz vor idea_document, Befoerdern.

Nur erfundene Testdaten (Stadtfest), keine echte Datenbank.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest
from unittest import mock

SERVER_PATH = Path(__file__).resolve().parents[1] / "mcp_server.py"
BUBBLE = "b0b1e001"
PROTOTYP_ID = "00000000-0000-4000-8000-000000000e01"


def load_server():
    spec = importlib.util.spec_from_file_location("spaces_ideas_mcp_server_prototyp", SERVER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _karte(kennung, titel, inhalt, *, node_type="note", metadata=None, am="2026-11-20T10:00:00+00:00"):
    return {"id": kennung, "node_type": node_type, "title": titel, "content": inhalt, "summary": None,
            "content_json": None, "metadata": metadata or {}, "updated_at": am}


NOTIZEN = [
    _karte("a0000002", "Druckerei", "Die Druckerei liefert Plakate bis Freitag."),
    _karte("a0000003", "Bühnenplan", "Der Bühnenplan steht für Samstag und Sonntag fest."),
]
WHITE_PAPER = _karte("a0000004", "White Paper", "Das Stadtfest braucht einen Bühnenplan und Sponsoren.",
                     node_type="dokument", metadata={"art": "white_paper", "quellen": ["a0000002", "a0000003"]},
                     am="2026-11-22T08:30:00+00:00")
# Juenger als das White Paper, ohne Verbindung und mit zwei Woertern: als Notiz waere sie leer und lose.
PROTOTYP = _karte(PROTOTYP_ID, "Prototyp: Stadtfest", "Wird gebaut", node_type="dokument",
                  metadata={"art": "prototyp", "auftrag": "abcdefgh12345678"}, am="2026-12-01T09:00:00+00:00")
KANTEN = [{"from_node_id": "a0000002", "to_node_id": "a0000003", "edge_type": "related"}]


class PrototypAnsichtTests(unittest.TestCase):
    def test_format_und_beschriftung(self) -> None:
        server = load_server()
        self.assertEqual(server._card_format({"node_type": "dokument", "metadata": {"art": "prototyp"}}), "prototyp")
        self.assertEqual(server._card_short(PROTOTYP)["art"], "Prototyp")
        self.assertEqual(server._card_read(PROTOTYP, [], {})["art"], "Prototyp")
        self.assertEqual(server._short_idea(PROTOTYP)["format"], "prototyp")

    def test_fehlende_art_bleibt_white_paper_unbekannte_heisst_dokument(self) -> None:
        server = load_server()
        for metadata, art in (({}, "white_paper"), (None, "white_paper"), ({"art": None}, "white_paper"),
                              ({"art": "projektdoku"}, "dokument"), ({"art": 7}, "dokument")):
            with self.subTest(metadata=metadata):
                self.assertEqual(server._card_format({"node_type": "dokument", "metadata": metadata}), art)

    def test_art_zaehlt_nur_auf_dokument_karten(self) -> None:
        server = load_server()
        self.assertEqual(server._card_format({"node_type": "note", "metadata": {"art": "prototyp"}}), "note")


class PrototypSchutzTests(unittest.TestCase):
    ARGUMENTE = {"id": PROTOTYP_ID, "bubble_id": BUBBLE, "title": "Prototyp: Stadtfest", "content": "# Stadtfest"}

    def test_idea_document_nimmt_die_art_nicht_an(self) -> None:
        server = load_server()
        with mock.patch.object(server, "_request", side_effect=AssertionError("kein Aufruf")):
            with self.assertRaisesRegex(server.ToolError, "^invalid_arguments"):
                server.call_tool("idea_document", {**self.ARGUMENTE, "art": "prototyp"})
        werkzeug = next(t for t in server.TOOLS if t["name"] == "idea_document")
        self.assertEqual(werkzeug["inputSchema"]["properties"]["art"]["enum"], ["zusammenfassung", "white_paper"])
        self.assertEqual(server.DOCUMENT_KINDS, ("zusammenfassung", "white_paper"))

    def test_idea_document_ueberschreibt_keine_prototyp_karte(self) -> None:
        server = load_server()
        for art in ("zusammenfassung", "white_paper"):
            aufrufe = []

            def antwort(method, path, **kwargs):
                aufrufe.append(method)
                if method != "GET":
                    return [{"id": PROTOTYP_ID, **kwargs["body"]}]
                # Wie PostgREST: nur die Spalten, die "select" nennt.
                zeile = {**PROTOTYP, "linked_idea_id": BUBBLE}
                return [{feld: zeile[feld] for feld in kwargs["params"]["select"].split(",")}]
            with self.subTest(art=art), mock.patch.object(server, "_request", side_effect=antwort):
                with self.assertRaisesRegex(server.ToolError, "^idea_document_conflict$"):
                    server.call_tool("idea_document", {**self.ARGUMENTE, "art": art})
                self.assertEqual(aufrufe, ["GET"])


class PrototypBefoerdernTests(unittest.TestCase):
    def test_kartenregeln_sehen_weder_white_paper_noch_notiz(self) -> None:
        regeln = load_server()._kartenregeln()
        self.assertFalse(regeln.ist_white_paper(PROTOTYP))
        self.assertFalse(regeln.ist_notiz(PROTOTYP))
        pruefung = regeln.sinnpruefung([*NOTIZEN, PROTOTYP], KANTEN, {"score": 70})
        self.assertEqual(pruefung["gruende"], ["kein_white_paper"])

    def _befoerdern(self, karten):
        server = load_server()
        regeln = server._kartenregeln()
        # Der Bewertungslauf entsteht, nachdem die Prototyp-Karte da ist; vorher waere er veraltet.
        lauf = {"version": 1, "zeit": "2026-12-02T09:00:00+00:00", "score": 76, "gekuerzt": False, "todos": [],
                "sichten": {name: {"punkte": 19, "urteil": "Der Bühnenplan ist belegt."} for name in regeln.SICHTEN},
                "kartenstand": regeln.kartenstand(karten, KANTEN)}
        bubble = {"id": BUBBLE, "title": "Stadtfest", "description": "", "score": 76,
                  "metadata": {"bewertung_lauf": lauf}}
        projekte = []

        def datenbank(method, path, **kwargs):
            if method == "GET":
                return {"ideas": [bubble], "canvas_nodes": list(karten), "canvas_edges": list(KANTEN)}[path]
            if (method, path) == ("POST", "projects"):
                projekte.append(dict(kwargs["body"]))
                return [projekte[0]]
            if (method, path) == ("PATCH", "ideas"):
                return [{"id": BUBBLE, "status": "promoted", "promoted_to_project_id": projekte[0]["id"]}]
            raise AssertionError(f"unerwartet: {method} {path}")
        with mock.patch.object(server, "_request", side_effect=datenbank):
            server.call_tool("bubble_promote", {"bubble_id": BUBBLE})
        return projekte[0]["metadata"]["uebergabe"]

    def test_befoerdern_gelingt_und_nimmt_das_echte_white_paper(self) -> None:
        for karten in ([*NOTIZEN, WHITE_PAPER, PROTOTYP], [PROTOTYP, WHITE_PAPER, *NOTIZEN]):
            with self.subTest(erste=karten[0]["id"]):
                stand = self._befoerdern(karten)
                self.assertEqual(stand["version"], 1)
                self.assertTrue(stand["pruefung"]["bestanden"])
                self.assertEqual(stand["pruefung"]["zahlen"]["notizen"], 2)
                self.assertEqual(stand["pruefung"]["zahlen"]["anteil_im_white_paper"], 1.0)
                self.assertEqual(stand["white_paper"]["node_id"], "a0000004")
                self.assertEqual(stand["white_paper"]["text"], WHITE_PAPER["content"])
                arten = {k["id"]: k["art"] for k in stand["karten"]}
                self.assertEqual(arten, {"a0000002": "notiz", "a0000003": "notiz", PROTOTYP_ID: "dokument"})
                self.assertEqual(stand["bewertung_begruendung"]["score"], 76)


if __name__ == "__main__":
    unittest.main()
