"""Tests for the chain around the stage run: start from a promoted bubble, release, hand-over.

No network beyond 127.0.0.1: the coding service is a small stand-in that keeps the
same guard as ``spaces/coding/dienst.py`` (key header, JSON, no Origin).
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
import threading
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from test_mcp_server import ARBEITSPAKETE, ARCHITEKTUR, KLAERUNG, REQUIREMENTS, FakeSupabase, load_server  # noqa: E402

BUBBLE = "b-sommerfest"


class ChainFake(FakeSupabase):
    """Adds the bubble tables and the lookup of a run by its bubble."""

    def __init__(self) -> None:
        super().__init__()
        self.ideas = {BUBBLE: {"id": BUBBLE, "title": "Helferschichten", "description": "Helfer tragen sich in Schichten ein.",
                               "status": "promoted", "promoted_to_project_id": "p1234567", "parent_id": None}}
        self.notes = [{"title": "Lücken", "content": "Die Orga sieht fehlende Helfer.", "linked_idea_id": BUBBLE},
                      {"title": "", "content": "Handy zuerst.", "linked_idea_id": BUBBLE}]

    def __call__(self, method, path, *, params=None, body=None, prefer="return=representation"):
        params = dict(params or {})
        if path == "ideas" and method == "GET":
            assert params["parent_id"] == "is.null"
            row = self.ideas.get(params["id"].removeprefix("eq."))
            return [dict(row)] if row else []
        if path == "canvas_nodes" and method == "GET":
            wanted = params["linked_idea_id"].removeprefix("eq.")
            return [dict(n) for n in self.notes if n["linked_idea_id"] == wanted][: int(params["limit"])]
        if path == "swe_design_runs" and method == "GET" and "manifest->herkunft->>bubble_id" in params:
            wanted = params["manifest->herkunft->>bubble_id"].removeprefix("eq.")
            rows = [r for r in self.runs.values()
                    if (r["manifest"].get("herkunft") or {}).get("bubble_id") == wanted and r["status"] != "cancelled"]
            rows.sort(key=lambda r: r["created_at"], reverse=True)
            return json.loads(json.dumps(rows[:1]))
        return super().__call__(method, path, params=params, body=body, prefer=prefer)


class CodingStandIn:
    """Answers POST /api/auftrag like the coding service and records what arrived."""

    def __init__(self, key: str = "geheim-fuer-tests") -> None:
        self.key, self.received = key, []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                ok = (self.headers.get("X-Coding-Schluessel") == outer.key and not self.headers.get("Origin")
                      and "application/json" in (self.headers.get("Content-Type") or ""))
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8"))
                status, answer = (200, {"auftrag": f"c-test-{len(outer.received) + 1}", "angestossen": True}) if ok \
                    else (401, {"error": "schluessel_fehlt_oder_falsch"})
                if ok:
                    outer.received.append((self.path, body))
                data = json.dumps(answer).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                return

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


class ChainTests(unittest.TestCase):
    def setUp(self) -> None:
        self.server = load_server()
        self.db = ChainFake()
        patcher = mock.patch.object(self.server, "_request", self.db)
        patcher.start()
        self.addCleanup(patcher.stop)

    def call(self, name, **arguments):
        return self.server.call_tool(name, arguments)

    def refused(self, name, **arguments) -> str:
        with self.assertRaises(self.server.ToolError) as caught:
            self.call(name, **arguments)
        return str(caught.exception)

    def finished_run(self, antworten=None, **start) -> str:
        run_id = self.call("design_start", **(start or {"anforderung": "Ein Team braucht eine Aufgabentafel."}))["run_id"]
        self.call("design_stufe_abgeben", run_id=run_id, stufe="klaerung", ergebnis=KLAERUNG)
        self.call("design_stufe_freigeben", run_id=run_id, stufe="klaerung", **({"antworten": antworten} if antworten else {}))
        for stage, result in (("requirements", REQUIREMENTS), ("architektur", ARCHITEKTUR), ("arbeitspakete", ARBEITSPAKETE)):
            self.call("design_stufe_abgeben", run_id=run_id, stufe=stage, ergebnis=result)
        return run_id

    # -- start from a promoted bubble ---------------------------------------

    def test_promoted_bubble_starts_a_run_with_its_notes_and_only_once(self) -> None:
        view = self.call("design_start", bubble_id=BUBBLE)
        self.assertEqual(view["titel"], "Helferschichten")
        self.assertEqual(view["herkunft"], {"art": "bubble", "bubble_id": BUBBLE, "projekt_id": "p1234567", "notizen": 2})
        requirement = self.db.runs[view["run_id"]]["manifest"]["anforderung"]
        self.assertEqual(requirement, "Helferschichten\nHelfer tragen sich in Schichten ein.\nNotizen der Bubble:\n"
                                      "- Lücken: Die Orga sieht fehlende Helfer.\n- Handy zuerst.")
        again = self.call("design_start", bubble_id=BUBBLE)
        self.assertEqual((again["run_id"], again["schon_vorhanden"]), (view["run_id"], True))
        self.assertEqual(len(self.db.runs), 1)
        self.call("design_abbrechen", run_id=view["run_id"])
        self.assertNotEqual(self.call("design_start", bubble_id=BUBBLE)["run_id"], view["run_id"])

    def test_bubble_must_exist_be_promoted_and_come_alone(self) -> None:
        self.assertEqual(self.refused("design_start", bubble_id="fehlt"), "bubble_unbekannt: fehlt")
        self.db.ideas[BUBBLE]["status"] = "active"
        self.assertIn("bubble_nicht_befoerdert", self.refused("design_start", bubble_id=BUBBLE))
        self.assertIn("exactly one", self.refused("design_start", bubble_id=BUBBLE, anforderung="Ein Team braucht eine Tafel."))
        self.assertIn("exactly one", self.refused("design_start"))
        self.assertIn("'bubble_id'", self.refused("design_start", bubble_id="a b"))
        self.assertEqual(self.db.runs, {})

    def test_sentence_runs_say_where_they_come_from(self) -> None:
        view = self.call("design_start", anforderung="Ein Team braucht eine Aufgabentafel.")
        self.assertEqual(view["herkunft"], {"art": "satz"})
        self.assertIsNone(view["uebergabe"])

    # -- release ---------------------------------------------------------------

    def test_answers_move_settled_questions_into_the_assumptions(self) -> None:
        run_id = self.finished_run(antworten=["Ja, zuerst das Handy."])
        design = self.call("design_entwurf_lesen", run_id=run_id)
        self.assertEqual(design["kontext"]["offene_fragen"], [])
        self.assertEqual(design["kontext"]["annahmen"][-1], "Geklärt: Braucht es eine Handy-Ansicht? – Ja, zuerst das Handy.")
        self.assertEqual(design["pruefung"]["offene_fragen"], 0)
        self.assertEqual(set(design["kontext"]), {"zusammenfassung", "zielnutzer", "annahmen", "nicht_ziele", "offene_fragen"})

    def test_clarification_without_questions_needs_no_release(self) -> None:
        run_id = self.call("design_start", anforderung="Ein Team braucht eine Aufgabentafel.")["run_id"]
        view = self.call("design_stufe_abgeben", run_id=run_id, stufe="klaerung", ergebnis={**KLAERUNG, "offene_fragen": []})
        self.assertIsNone(view["wartet_auf_freigabe"])
        self.assertEqual(view["stufen"][2]["zustand"], "laeuft")

    def test_release_checks_its_arguments(self) -> None:
        run_id = self.call("design_start", anforderung="Ein Team braucht eine Aufgabentafel.")["run_id"]
        self.assertIn("keine_freigabe_offen", self.refused("design_stufe_freigeben", run_id=run_id, stufe="klaerung"))
        self.assertIn("'stufe'", self.refused("design_stufe_freigeben", run_id=run_id, stufe="requirements"))
        self.assertIn("'antworten'", self.refused("design_stufe_freigeben", run_id=run_id, stufe="klaerung", antworten=[1]))

    # -- hand-over -------------------------------------------------------------

    def coding(self) -> CodingStandIn:
        stand_in = CodingStandIn()
        self.addCleanup(stand_in.close)
        patcher = mock.patch.dict("os.environ", {"CODING_DIENST_URL": stand_in.url,
                                                 "CODING_DIENST_SCHLUESSEL": stand_in.key})
        patcher.start()
        self.addCleanup(patcher.stop)
        return stand_in

    def test_handover_sends_the_design_once_and_notes_the_order(self) -> None:
        stand_in = self.coding()
        run_id = self.finished_run()
        view = self.call("design_uebergeben", run_id=run_id)
        self.assertEqual(view["uebergabe"]["auftrag"], "c-test-1")
        self.assertEqual((view["uebergabe"]["pakete"], view["uebergabe"]["angestossen"]), (2, True))
        [(path, body)] = stand_in.received
        self.assertEqual(path, "/api/auftrag")
        self.assertEqual(body["entwurf"], self.call("design_entwurf_lesen", run_id=run_id))
        self.assertEqual(body["entwurf"]["format"], "vibemind.entwurf/1")
        self.assertEqual(self.refused("design_uebergeben", run_id=run_id), "schon_uebergeben: c-test-1")
        self.assertEqual(len(stand_in.received), 1)

    def test_handover_waits_for_the_finished_design(self) -> None:
        stand_in = self.coding()
        run_id = self.call("design_start", anforderung="Ein Team braucht eine Aufgabentafel.")["run_id"]
        self.assertIn("entwurf_nicht_fertig", self.refused("design_uebergeben", run_id=run_id))
        self.assertEqual(stand_in.received, [])

    def test_handover_without_key_wrong_key_or_foreign_address_sends_nothing(self) -> None:
        run_id = self.finished_run()
        with mock.patch.dict("os.environ", {"CODING_DIENST_SCHLUESSEL": ""}):
            self.assertIn("uebergabe_aus", self.refused("design_uebergeben", run_id=run_id))
        with mock.patch.dict("os.environ", {"CODING_DIENST_URL": "http://beispiel.example:8163",
                                            "CODING_DIENST_SCHLUESSEL": "x"}):
            self.assertIn("local http address", self.refused("design_uebergeben", run_id=run_id))
        stand_in = self.coding()
        with mock.patch.dict("os.environ", {"CODING_DIENST_SCHLUESSEL": "falsch"}):
            self.assertEqual(self.refused("design_uebergeben", run_id=run_id),
                             "uebergabe_abgelehnt: status=401 schluessel_fehlt_oder_falsch")
        with mock.patch.dict("os.environ", {"CODING_DIENST_URL": "http://127.0.0.1:9"}):
            self.assertEqual(self.refused("design_uebergeben", run_id=run_id), "coding_dienst_nicht_erreichbar")
        self.assertEqual(stand_in.received, [])
        self.assertIsNone(self.call("design_status", run_id=run_id)["uebergabe"])


if __name__ == "__main__":
    unittest.main()
