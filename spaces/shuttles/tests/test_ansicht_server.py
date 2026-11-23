"""Tests for the read-only view service of the SWE-Design space (no network)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
import threading
import unittest
import urllib.error
import urllib.request
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from test_mcp_server import ARBEITSPAKETE, ARCHITEKTUR, KLAERUNG, REQUIREMENTS, FakeSupabase  # noqa: E402


def load_view():
    spec = importlib.util.spec_from_file_location("spaces_swedesign_ansicht", HERE.parent / "ansicht_server.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ListingFake(FakeSupabase):
    """Adds the one query only the view makes: all artifacts of a run."""

    def __call__(self, method, path, *, params=None, body=None, prefer="return=representation"):
        if path == "swe_design_artifacts" and method == "GET" and "rel_path" not in (params or {}):
            run_id = params["run_id"].removeprefix("eq.")
            return [
                {"rel_path": key[1], "content_json": row["content_json"]}
                for key, row in self.artifacts.items()
                if key[0] == run_id
            ]
        return super().__call__(method, path, params=params, body=body, prefer=prefer)


class AnsichtServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.view = load_view()
        self.db = ListingFake()
        patcher = mock.patch.object(self.view.core, "_request", self.db)
        patcher.start()
        self.addCleanup(patcher.stop)
        env = mock.patch.dict("os.environ", {"CODING_DIENST_SCHLUESSEL": ""})
        env.start()
        self.addCleanup(env.stop)

    def get(self, path):
        status, content_type, body = self.view.respond(path)
        return status, content_type, json.loads(body) if "json" in content_type else body

    def post(self, path, payload):
        status, content_type, body = self.view.act(path, json.dumps(payload).encode("utf-8"))
        return status, content_type, json.loads(body)

    def run_until(self, last_stage, start=True, run_id=None):
        core = self.view.core
        if start:
            run_id = core.call_tool("design_start", {"anforderung": "Ein Team braucht eine Aufgabentafel."})["run_id"]
        done = {s["name"] for s in core.call_tool("design_status", {"run_id": run_id})["stufen"] if s["zustand"] == "fertig"}
        for stage, result in (
            ("klaerung", KLAERUNG), ("requirements", REQUIREMENTS),
            ("architektur", ARCHITEKTUR), ("arbeitspakete", ARBEITSPAKETE),
        ):
            if stage in done:
                continue
            core.call_tool("design_stufe_abgeben", {"run_id": run_id, "stufe": stage, "ergebnis": result})
            if stage == last_stage == "klaerung":
                break
            if stage == "klaerung":
                core.call_tool("design_stufe_freigeben", {"run_id": run_id, "stufe": "klaerung"})
            if stage == last_stage:
                break
        return run_id

    def test_health_needs_no_database(self) -> None:
        with mock.patch.object(self.view.core, "_request", side_effect=AssertionError("no request expected")):
            status, _, payload = self.get("/health")
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["stufen"][0], "anforderung")

    def test_page_is_served_and_keeps_no_secret_and_no_foreign_source(self) -> None:
        status, content_type, body = self.get("/")
        self.assertEqual((status, content_type), (200, "text/html; charset=utf-8"))
        text = body.decode("utf-8")
        self.assertIn("SWE Design", text)
        self.assertNotIn("http://", text)
        self.assertNotIn("https://", text)
        self.assertNotIn("innerHTML", text)
        self.assertNotIn("SERVICE_ROLE", text)

    def test_without_runs_the_page_gets_an_empty_state(self) -> None:
        self.assertEqual(self.get("/api/lauf"), (200, self.view.JSON, {"lauf": None, "ergebnisse": {}, "entwurf": None, "uebergabe_bereit": False}))
        self.assertEqual(self.get("/api/laeufe")[2], {"laeufe": []})

    def test_running_run_shows_stage_and_finished_results_only(self) -> None:
        run_id = self.run_until("requirements")
        status, _, payload = self.get("/api/lauf")
        self.assertEqual(status, 200)
        self.assertEqual(payload["lauf"]["run_id"], run_id)
        self.assertEqual(payload["lauf"]["aktuelle_stufe"], "architektur")
        self.assertEqual(sorted(payload["ergebnisse"]), ["klaerung", "requirements"])
        self.assertIsNone(payload["entwurf"])

    def test_finished_run_carries_the_design(self) -> None:
        run_id = self.run_until("arbeitspakete")
        _, _, payload = self.get(f"/api/lauf?run_id={run_id}")
        self.assertEqual(payload["lauf"]["zustand"], "fertig")
        self.assertEqual(payload["entwurf"]["format"], "vibemind.entwurf/1")
        self.assertEqual(len(payload["ergebnisse"]), 4)
        self.assertEqual([r["run_id"] for r in self.get("/api/laeufe")[2]["laeufe"]], [run_id])

    def test_errors_map_to_status_codes_without_database_text(self) -> None:
        self.assertEqual(self.get("/api/lauf?run_id=fehlt"), (404, self.view.JSON, {"error": "lauf_unbekannt: fehlt"}))
        self.assertEqual(self.get("/api/lauf?run_id=a%20b")[0], 400)
        self.assertEqual(self.get("/api/anderes"), (404, self.view.JSON, {"error": "unbekannter_pfad"}))
        with mock.patch.object(self.view.core, "_request", side_effect=self.view.core.ToolError("supabase_unreachable")):
            self.assertEqual(self.get("/api/laeufe"), (502, self.view.JSON, {"error": "supabase_unreachable"}))

    def test_page_releases_and_hands_over_through_the_fixed_tools_only(self) -> None:
        run_id = self.run_until("klaerung")
        status, _, payload = self.post("/api/freigeben", {"run_id": run_id, "antworten": ["Ja."]})
        self.assertEqual(status, 200)
        self.assertIsNone(payload["wartet_auf_freigabe"])
        self.assertEqual(self.post("/api/freigeben", {"run_id": run_id})[0], 409)
        self.assertEqual(self.post("/api/uebergeben", {"run_id": run_id}), (409, self.view.JSON, {"error": "entwurf_nicht_fertig: aktuelle Stufe requirements"}))
        self.assertEqual(self.post("/api/loeschen", {"run_id": run_id})[0], 404)
        self.assertEqual(self.post("/api/freigeben", [1])[0], 400)
        with mock.patch.object(self.view.core, "_coding_order", return_value={"auftrag": "c-1", "angestossen": True}) as order:
            done = self.run_until("arbeitspakete", start=False, run_id=run_id)
            status, _, payload = self.post("/api/uebergeben", {"run_id": done})
            self.assertEqual((status, payload["uebergabe"]["auftrag"]), (200, "c-1"))
            self.assertEqual(self.post("/api/uebergeben", {"run_id": done}), (409, self.view.JSON, {"error": "schon_uebergeben: c-1"}))
        self.assertEqual(order.call_count, 1)

    def test_detail_says_whether_handover_is_set_up_without_revealing_the_key(self) -> None:
        with mock.patch.dict("os.environ", {"CODING_DIENST_SCHLUESSEL": "geheim-123"}):
            self.run_until("klaerung")
            status, _, payload = self.get("/api/lauf")
        self.assertTrue(payload["uebergabe_bereit"])
        self.assertNotIn("geheim-123", json.dumps(payload))
        with mock.patch.dict("os.environ", {"CODING_DIENST_SCHLUESSEL": ""}):
            self.assertFalse(self.get("/api/lauf")[2]["uebergabe_bereit"])

    def test_only_the_local_host_name_is_accepted(self) -> None:
        self.assertTrue(self.view.host_allowed("127.0.0.1:8162", 8162))
        self.assertTrue(self.view.host_allowed("localhost:8162", 8162))
        self.assertFalse(self.view.host_allowed("boese.example:8162", 8162))
        self.assertFalse(self.view.host_allowed(None, 8162))

    def test_server_binds_locally_answers_get_and_refuses_post(self) -> None:
        server = self.view.ThreadingHTTPServer((self.view.HOST, 0), self.view.Handler)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        host, port = server.server_address
        self.assertEqual(host, "127.0.0.1")
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertIn("default-src 'none'", response.headers["Content-Security-Policy"])
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as response:
            page = response.read().decode("utf-8")
        token = self.view.PAGE_TOKEN
        self.assertIn(f'<meta name="seite" content="{token}">', page)
        self.assertNotIn("__SEITEN_TOKEN__", page)
        own = f"http://127.0.0.1:{port}"
        for headers, code in (({}, 403), ({"Origin": "http://boese.example", "X-Seite": token}, 403),
                              ({"Origin": own}, 403), ({"Origin": own, "X-Seite": token[:-1] + "x"}, 403),
                              ({"Origin": own, "X-Seite": token}, 415)):
            request = urllib.request.Request(f"http://127.0.0.1:{port}/api/uebergeben", data=b"{}", method="POST",
                                             headers=headers)
            with self.assertRaises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(request, timeout=5)
            self.assertEqual(caught.exception.code, code, headers)
        same_page = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/freigeben", data=b'{"run_id": "fehlt"}', method="POST",
            headers={"Origin": own, "X-Seite": token, "Content-Type": "application/json"})
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(same_page, timeout=5)
        self.assertEqual(caught.exception.code, 404)
        foreign = urllib.request.Request(f"http://127.0.0.1:{port}/health", headers={"Host": "boese.example"})
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(foreign, timeout=5)
        self.assertEqual(caught.exception.code, 403)


if __name__ == "__main__":
    unittest.main()
