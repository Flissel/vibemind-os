"""Contract tests for the SWE-Design MCP server (stage machine, no model, no network)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import unittest
from unittest import mock


SERVER_PATH = Path(__file__).resolve().parents[1] / "mcp_server.py"


def load_server():
    spec = importlib.util.spec_from_file_location("spaces_swe_design_mcp_server", SERVER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeSupabase:
    """Just enough PostgREST for the two tables the server touches."""

    def __init__(self) -> None:
        self.runs: dict[str, dict] = {}
        self.artifacts: dict[tuple[str, str], dict] = {}
        self.clock = 0

    def __call__(self, method, path, *, params=None, body=None, prefer="return=representation"):
        params = dict(params or {})
        if path == "swe_design_runs":
            if method == "POST":
                self.clock += 1
                row = {**body, "created_at": f"2026-01-01T00:00:{self.clock:02d}+00:00", "completed_at": None}
                self.runs[row["id"]] = row
                return [json.loads(json.dumps(row))]
            if method == "GET" and "id" in params:
                row = self.runs.get(params["id"].removeprefix("eq."))
                return [json.loads(json.dumps(row))] if row else []
            if method == "GET":
                wanted = params["manifest->>format"].removeprefix("eq.")
                rows = [r for r in self.runs.values() if r["manifest"].get("format") == wanted]
                rows.sort(key=lambda r: r["created_at"], reverse=True)
                return json.loads(json.dumps(rows[: int(params["limit"])]))
            if method == "PATCH":
                row = self.runs[params["id"].removeprefix("eq.")]
                row.update(body)
                return [json.loads(json.dumps(row))]
        if path == "swe_design_artifacts":
            if method == "POST":
                assert params == {"on_conflict": "run_id,rel_path"}
                self.artifacts[(body["run_id"], body["rel_path"])] = json.loads(json.dumps(body))
                return []
            if method == "GET":
                key = (params["run_id"].removeprefix("eq."), params["rel_path"].removeprefix("eq."))
                row = self.artifacts.get(key)
                return [{"content_json": row["content_json"]}] if row else []
        raise AssertionError(f"unexpected request {method} {path} {params}")


KLAERUNG = {
    "zusammenfassung": "Ein Team teilt Aufgaben auf einer gemeinsamen Tafel.",
    "zielnutzer": ["Teammitglied", "Teamleitung"],
    "annahmen": ["Höchstens 50 Nutzer je Team"],
    "offene_fragen": ["Braucht es eine Handy-Ansicht?"],
}
REQUIREMENTS = {
    "anforderungen": [
        {
            "art": "funktional",
            "titel": "Aufgabe anlegen",
            "beschreibung": "Ein Teammitglied legt eine Aufgabe mit Titel an.",
            "prioritaet": "muss",
            "annahmekriterien": ["Die Aufgabe steht danach in der Spalte Offen."],
        },
        {
            "art": "nicht_funktional",
            "titel": "Antwortzeit",
            "beschreibung": "Die Tafel lädt schnell.",
            "prioritaet": "soll",
            "annahmekriterien": ["Die Tafel ist nach 2 s sichtbar."],
        },
    ]
}
ARCHITEKTUR = {
    "tech_stack": [{"bereich": "Oberfläche", "wahl": "React", "grund": "Im Team bekannt."}],
    "bausteine": [{"name": "Tafel", "aufgabe": "Zeigt und verschiebt Aufgaben."}],
    "datenmodell": [{"name": "aufgabe", "felder": [{"name": "titel", "typ": "text"}]}],
    "schnittstellen": [{"name": "POST /aufgaben", "art": "HTTP", "beschreibung": "Legt eine Aufgabe an."}],
}
ARBEITSPAKETE = {
    "arbeitspakete": [
        {
            "titel": "Aufgaben speichern",
            "beschreibung": "Tabelle und Schnittstelle zum Anlegen.",
            "anforderungen": ["REQ-001"],
            "bausteine": ["BST-01"],
            "annahmekriterien": ["POST /aufgaben legt eine Zeile an."],
        },
        {
            "titel": "Tafel anzeigen",
            "beschreibung": "Spalten mit Aufgaben.",
            "anforderungen": ["REQ-001"],
            "haengt_ab_von": ["AP-01"],
            "annahmekriterien": ["Eine angelegte Aufgabe erscheint in Offen."],
        },
    ]
}


class SweDesignMcpServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.server = load_server()
        self.db = FakeSupabase()
        patcher = mock.patch.object(self.server, "_request", self.db)
        patcher.start()
        self.addCleanup(patcher.stop)

    def call(self, name, **arguments):
        return self.server.call_tool(name, arguments)

    def start(self):
        return self.call("design_start", anforderung="Ein Team braucht eine Aufgabentafel.")["run_id"]

    def submit(self, run_id, stage, result):
        return self.call("design_stufe_abgeben", run_id=run_id, stufe=stage, ergebnis=result)

    def klaeren(self, run_id, antworten=None):
        """Clarification with its open question, then the human release."""
        self.submit(run_id, "klaerung", KLAERUNG)
        extra = {} if antworten is None else {"antworten": antworten}
        return self.call("design_stufe_freigeben", run_id=run_id, stufe="klaerung", **extra)

    def refused(self, name, **arguments) -> str:
        with self.assertRaises(self.server.ToolError) as caught:
            self.call(name, **arguments)
        return str(caught.exception)

    def test_tool_surface_is_stable_and_names_no_provider(self) -> None:
        response = self.server.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        self.assertEqual(
            [tool["name"] for tool in response["result"]["tools"]],
            [
                "design_start",
                "design_status",
                "design_liste",
                "design_stufe_lesen",
                "design_stufe_abgeben",
                "design_stufe_freigeben",
                "design_uebergeben",
                "design_abbrechen",
                "design_entwurf_lesen",
            ],
        )
        self.assertNotIn("API_KEY", json.dumps(response))
        init = self.server.handle_message({"jsonrpc": "2.0", "id": 2, "method": "initialize"})
        self.assertEqual(init["result"]["serverInfo"]["name"], "spaces-swedesign")

    def test_start_opens_run_with_first_stage_done_and_second_running(self) -> None:
        view = self.call("design_start", anforderung="Ein Team braucht eine Aufgabentafel.", titel="Tafel")
        self.assertEqual(view["titel"], "Tafel")
        self.assertEqual(view["zustand"], "laeuft")
        self.assertEqual(view["aktuelle_stufe"], "klaerung")
        self.assertEqual((view["stufe_nr"], view["stufen_gesamt"]), (1, 6))
        self.assertEqual(
            [(s["name"], s["zustand"]) for s in view["stufen"]],
            [
                ("anforderung", "fertig"),
                ("klaerung", "laeuft"),
                ("requirements", "wartet"),
                ("architektur", "wartet"),
                ("arbeitspakete", "wartet"),
                ("entwurf", "wartet"),
            ],
        )
        row = self.db.runs[view["run_id"]]
        self.assertEqual((row["total_stages"], row["completed_stages"], row["slug"]), (6, 1, "tafel"))

    def test_full_run_ends_in_checked_design(self) -> None:
        run_id = self.start()
        waiting = self.submit(run_id, "klaerung", KLAERUNG)
        self.assertEqual((waiting["aktuelle_stufe"], waiting["wartet_auf_freigabe"]), ("requirements", "klaerung"))
        self.assertEqual(waiting["stufen"][2]["zustand"], "wartet")
        self.assertEqual(self.refused("design_stufe_abgeben", run_id=run_id, stufe="requirements",
                                      ergebnis=REQUIREMENTS), "wartet_auf_freigabe: klaerung")
        released = self.call("design_stufe_freigeben", run_id=run_id, stufe="klaerung")
        self.assertIsNone(released["wartet_auf_freigabe"])
        self.assertEqual(released["stufen"][2]["zustand"], "laeuft")
        self.assertIn("keine_freigabe_offen", self.refused("design_stufe_freigeben", run_id=run_id, stufe="klaerung"))
        after_requirements = self.submit(run_id, "requirements", REQUIREMENTS)
        self.assertEqual(
            [r["id"] for r in after_requirements["abgegeben"]["ergebnis"]["anforderungen"]], ["REQ-001", "REQ-002"]
        )
        self.assertEqual(self.submit(run_id, "architektur", ARCHITEKTUR)["aktuelle_stufe"], "arbeitspakete")
        self.assertIn("entwurf_nicht_fertig", self.refused("design_entwurf_lesen", run_id=run_id))

        done = self.submit(run_id, "arbeitspakete", ARBEITSPAKETE)
        self.assertEqual(done["zustand"], "fertig")
        self.assertIsNone(done["aktuelle_stufe"])
        self.assertEqual(done["stufe_nr"], 6)
        self.assertTrue(all(s["zustand"] == "fertig" for s in done["stufen"]))
        self.assertIsNotNone(done["beendet_am"])

        design = self.call("design_entwurf_lesen", run_id=run_id)
        self.assertEqual(design["format"], "vibemind.entwurf/1")
        self.assertEqual(design["aufgabe"], "Ein Team braucht eine Aufgabentafel.")
        self.assertEqual(design["kontext"]["nicht_ziele"], [])
        self.assertEqual([p["id"] for p in design["arbeitspakete"]], ["AP-01", "AP-02"])
        self.assertEqual(design["arbeitspakete"][1]["haengt_ab_von"], ["AP-01"])
        self.assertEqual(design["architektur"]["bausteine"][0]["id"], "BST-01")
        self.assertEqual(
            design["pruefung"],
            {
                "muss_gedeckt": True,
                "anforderungen_ohne_paket": ["REQ-002"],
                "bausteine_ohne_paket": [],
                "offene_fragen": 1,
            },
        )
        self.assertEqual(
            design["annahmekriterien"],
            [
                {"id": "AK-001", "anforderung": "REQ-001", "text": "Die Aufgabe steht danach in der Spalte Offen."},
                {"id": "AK-002", "anforderung": "REQ-002", "text": "Die Tafel ist nach 2 s sichtbar."},
            ],
        )
        self.assertEqual(self.db.artifacts[(run_id, "entwurf.json")]["artifact_type"], "entwurf")
        self.assertEqual(
            self.call("design_stufe_lesen", run_id=run_id, stufe="klaerung")["ergebnis"]["zielnutzer"],
            ["Teammitglied", "Teamleitung"],
        )
        self.assertIn("lauf_beendet", self.refused("design_stufe_abgeben", run_id=run_id, stufe="klaerung", ergebnis=KLAERUNG))

    def test_stage_out_of_order_is_refused_and_changes_nothing(self) -> None:
        run_id = self.start()
        message = self.refused("design_stufe_abgeben", run_id=run_id, stufe="architektur", ergebnis=ARCHITEKTUR)
        self.assertEqual(message, "falsche_stufe: erwartet klaerung")
        self.assertEqual(self.db.artifacts, {})
        self.assertEqual(self.call("design_status", run_id=run_id)["aktuelle_stufe"], "klaerung")
        self.assertEqual(self.refused("design_stufe_lesen", run_id=run_id, stufe="klaerung"), "stufe_nicht_fertig: klaerung")

    def test_invalid_result_names_the_field_and_does_not_advance(self) -> None:
        run_id = self.start()
        self.assertEqual(
            self.refused("design_stufe_abgeben", run_id=run_id, stufe="klaerung", ergebnis={"zusammenfassung": "x"}),
            "ergebnis_ungueltig: zielnutzer: Liste erwartet",
        )
        self.klaeren(run_id)
        broken = {"anforderungen": [{**REQUIREMENTS["anforderungen"][0], "prioritaet": "dringend"}]}
        self.assertEqual(
            self.refused("design_stufe_abgeben", run_id=run_id, stufe="requirements", ergebnis=broken),
            "ergebnis_ungueltig: anforderungen[0].prioritaet: erlaubt: muss, soll, kann",
        )
        self.assertEqual(self.call("design_status", run_id=run_id)["aktuelle_stufe"], "requirements")

    def test_packages_must_cover_every_must_requirement_and_use_known_references(self) -> None:
        run_id = self.start()
        self.klaeren(run_id)
        both_must = {"anforderungen": [{**r, "prioritaet": "muss"} for r in REQUIREMENTS["anforderungen"]]}
        self.submit(run_id, "requirements", both_must)
        self.submit(run_id, "architektur", ARCHITEKTUR)

        self.assertEqual(
            self.refused("design_stufe_abgeben", run_id=run_id, stufe="arbeitspakete", ergebnis=ARBEITSPAKETE),
            "ergebnis_ungueltig: arbeitspakete: Muss-Anforderung ohne Arbeitspaket: REQ-002",
        )
        unknown = {"arbeitspakete": [{**ARBEITSPAKETE["arbeitspakete"][0], "anforderungen": ["REQ-009"]}]}
        self.assertIn("unbekannter Bezug REQ-009", self.refused(
            "design_stufe_abgeben", run_id=run_id, stufe="arbeitspakete", ergebnis=unknown))
        forward = {"arbeitspakete": [{**ARBEITSPAKETE["arbeitspakete"][0], "haengt_ab_von": ["AP-02"]}]}
        self.assertIn("haengt_ab_von: unbekannter Bezug AP-02", self.refused(
            "design_stufe_abgeben", run_id=run_id, stufe="arbeitspakete", ergebnis=forward))
        too_many = {"arbeitspakete": [ARBEITSPAKETE["arbeitspakete"][0]] * 9}
        self.assertEqual(
            self.refused("design_stufe_abgeben", run_id=run_id, stufe="arbeitspakete", ergebnis=too_many),
            "ergebnis_ungueltig: arbeitspakete: hoechstens 8 Pakete, groeber schneiden",
        )
        self.assertEqual(self.call("design_status", run_id=run_id)["zustand"], "laeuft")
        self.assertNotIn((run_id, "entwurf.json"), self.db.artifacts)

    def test_cancel_marks_unfinished_stages_and_keeps_finished_results(self) -> None:
        run_id = self.start()
        self.submit(run_id, "klaerung", KLAERUNG)
        view = self.call("design_abbrechen", run_id=run_id)
        self.assertEqual(view["zustand"], "abgebrochen")
        self.assertIsNone(view["aktuelle_stufe"])
        self.assertEqual(
            [s["zustand"] for s in view["stufen"]],
            ["fertig", "fertig", "abgebrochen", "abgebrochen", "abgebrochen", "abgebrochen"],
        )
        self.assertEqual(self.db.runs[run_id]["status"], "cancelled")
        self.assertIn("zielnutzer", self.call("design_stufe_lesen", run_id=run_id, stufe="klaerung")["ergebnis"])
        self.assertEqual(self.refused("design_abbrechen", run_id=run_id), "lauf_beendet: abgebrochen")
        self.assertEqual(
            self.refused("design_stufe_abgeben", run_id=run_id, stufe="requirements", ergebnis=REQUIREMENTS),
            "lauf_beendet: abgebrochen",
        )

    def test_status_without_id_and_list_show_newest_design_runs_only(self) -> None:
        self.assertIn("lauf_unbekannt", self.refused("design_status"))
        self.db.runs["alt"] = {
            "id": "alt", "project_name": "RE-Lauf", "status": "completed", "manifest": {"pipeline_id": "x"},
            "created_at": "2027-01-01T00:00:00+00:00", "completed_stages": 15,
        }
        first, second = self.start(), self.start()
        self.assertEqual(self.call("design_status")["run_id"], second)
        self.assertEqual([r["run_id"] for r in self.call("design_liste")["laeufe"]], [second, first])
        self.assertEqual(self.refused("design_status", run_id="alt"), "lauf_unbekannt: alt")

    def test_arguments_are_checked_before_any_request(self) -> None:
        self.assertIn("'anforderung'", self.refused("design_start", anforderung="kurz"))
        self.assertIn("unknown field 'modell'", self.refused(
            "design_start", anforderung="Ein Team braucht eine Aufgabentafel.", modell="x"))
        self.assertIn("'run_id'", self.refused("design_status", run_id="a b"))
        self.assertIn("'limit'", self.refused("design_liste", limit=0))
        self.assertIn("unknown_tool", self.refused("design_loeschen"))
        self.assertEqual(self.db.runs, {})

    def test_tool_call_wraps_refusal_as_error_result(self) -> None:
        response = self.server.handle_message({
            "jsonrpc": "2.0", "id": 7, "method": "tools/call",
            "params": {"name": "design_status", "arguments": {"run_id": "fehlt"}},
        })
        self.assertTrue(response["result"]["isError"])
        self.assertEqual(json.loads(response["result"]["content"][0]["text"]), {"error": "lauf_unbekannt: fehlt"})

    def test_missing_configuration_is_refused_without_network(self) -> None:
        server = load_server()
        with mock.patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(server.ToolError) as caught:
                server.call_tool("design_liste", {})
        self.assertIn("configuration_error", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
