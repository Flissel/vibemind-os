"""Promoted projects in the stage view: list and starting point, read only. All data invented."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent


def load_view():
    spec = importlib.util.spec_from_file_location("spaces_swedesign_ansicht_p", HERE.parent / "ansicht_server.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def note(kennung, titel, text):
    return {"id": kennung, "node_type": "note", "title": titel, "content": text, "metadata": {}, "updated_at": "2026-01-02"}


LIVE_CARDS = [
    note("n1", "Ziel", "Eine Leihrad-App fuer die Innenstadt mit Ausleihe per Smartphone."),
    note("n2", "Nutzer", "Studierende und Pendler, die kurze Wege ohne eigenes Rad fahren wollen."),
    note("n3", "Bezahlung", ""),
    {"id": "wp1", "node_type": "dokument", "title": "White Paper Leihrad", "content": "# Ziel\nLeihrad fuer alle.",
     "metadata": {"art": "white_paper", "quellen": ["n1"]}, "updated_at": "2026-01-03"},
]


class Fake:
    """Answers the few GETs the project view makes; any write fails the test."""

    def __init__(self) -> None:
        self.projects = [
            {"id": "p-live", "name": "Leihrad", "status": "active", "created_at": "2026-01-05T10:00:00Z",
             "from_idea_id": "b-live", "metadata": {"source_space": "bubbles"}},
            {"id": "p-fest", "name": "Hofladen", "status": "active", "created_at": "2026-01-06T10:00:00Z",
             "from_idea_id": "b-fest", "metadata": {"uebergabe": {
                 "version": 1, "bubble_id": "b-fest", "am": "2026-01-06T09:59:00Z", "bewertung": {"wert": 8},
                 "white_paper": {"node_id": "w", "titel": "Hofladen", "text": "# Ziel\nRegional einkaufen.",
                                 "quellen": ["a"]},
                 "karten": [{"id": "a", "titel": "Sortiment", "text": "Gemuese, Eier und Kaese aus dem Dorf."},
                            {"id": "b", "titel": "Abholung", "text": "Selbstbedienung mit Kasse des Vertrauens."}],
                 "kanten": [{"von": "a", "nach": "b", "art": "related"}],
                 "pruefung": {"bestanden": True, "gruende": []}}}},
            {"id": "p-weg", "name": "Verwaist", "status": "active", "created_at": "2026-01-04T10:00:00Z",
             "from_idea_id": "b-weg", "metadata": {}},
        ]
        self.calls: list[tuple[str, str, dict]] = []

    def __call__(self, method, path, *, params=None, body=None, prefer="return=representation"):
        params = dict(params or {})
        self.calls.append((method, path, params))
        assert method == "GET", "the project view must not write"
        if path == "projects":
            if "id" in params:
                return [p for p in self.projects if p["id"] == params["id"].removeprefix("eq.")]
            assert params["from_idea_id"] == "not.is.null"
            assert "metadata," not in params["select"] and params["select"].endswith("metadata->uebergabe->>version")
            return [{**{k: v for k, v in p.items() if k != "metadata"},
                     "stand_version": (str(p["metadata"]["uebergabe"]["version"])
                                       if "uebergabe" in p["metadata"] else None)} for p in self.projects]
        if path == "ideas":
            if params["id"] == "eq.b-live":
                return [{"id": "b-live", "title": "Leihrad", "status": "promoted", "score": 0.0,
                         "metadata": {}}]
            return []
        if path == "canvas_nodes":
            return LIVE_CARDS if params["linked_idea_id"] == "eq.b-live" else []
        if path == "canvas_edges":
            return [{"id": "e1", "from_node_id": "n1", "to_node_id": "n2", "edge_type": "related"}] \
                if params.get("from_node_id") else []
        raise AssertionError(path)


class ProjekteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.view = load_view()
        self.db = Fake()
        patcher = mock.patch.object(self.view.core, "_request", self.db)
        patcher.start()
        self.addCleanup(patcher.stop)

    def get(self, path):
        status, _, body = self.view.respond(path)
        return status, json.loads(body)

    def test_liste(self) -> None:
        status, data = self.get("/api/projekte")
        self.assertEqual(status, 200)
        self.assertEqual([p["project_id"] for p in data["projekte"]], ["p-live", "p-fest", "p-weg"])
        self.assertEqual([p["fester_stand"] for p in data["projekte"]], [False, True, False])
        self.assertNotIn("metadata", data["projekte"][0])

    def test_lebende_bubble_mit_pruefung(self) -> None:
        status, d = self.get("/api/projekt?project_id=p-live")
        self.assertEqual(status, 200)
        self.assertEqual(d["quelle"], "lebend")
        self.assertIsNone(d["bewertung"])  # F2b: a bare default 0 is no rating
        self.assertEqual(d["white_paper"]["titel"], "White Paper Leihrad")
        self.assertEqual([k["id"] for k in d["karten"]], ["n1", "n2", "n3"])
        self.assertEqual(d["kanten"], [{"von": "n1", "nach": "n2", "art": "related"}])
        self.assertFalse(d["pruefung"]["bestanden"])
        self.assertEqual(d["pruefung"]["gruende"], ["leere_karten:1", "lose_karten:1", "keine_bewertung"])

    def test_fester_stand_wird_neu_geprueft(self) -> None:
        status, d = self.get("/api/projekt?project_id=p-fest")
        self.assertEqual(status, 200)
        self.assertEqual(d["quelle"], "fester_stand")
        self.assertEqual(d["stand_am"], "2026-01-06T09:59:00Z")
        self.assertTrue(d["pruefung"]["bestanden"])
        self.assertEqual(len(d["karten"]), 2)
        self.assertEqual(d["pruefung"]["zahlen"]["anteil_im_white_paper"], 0.5)
        self.assertNotIn("kein_white_paper", d["pruefung"]["hinweise"])
        # no live read when a snapshot exists
        self.assertFalse(any(path in ("ideas", "canvas_nodes") for _, path, _ in self.db.calls))

    def test_gespeichertes_bestanden_zaehlt_nicht(self) -> None:
        stand = self.db.projects[1]["metadata"]["uebergabe"]
        stand["karten"].append({"id": "c", "titel": "Leer", "text": ""})
        _, d = self.get("/api/projekt?project_id=p-fest")
        self.assertFalse(d["pruefung"]["bestanden"])

    def test_pruefsumme(self) -> None:
        self.assertEqual(self.get("/api/projekt?project_id=p-fest")[1]["pruefsumme"], "fehlt")
        stand = self.db.projects[1]["metadata"]["uebergabe"]
        body = {k: v for k, v in stand.items() if k not in ("am", "pruefsumme")}
        stand["pruefsumme"] = "sha256:" + hashlib.sha256(json.dumps(
            body, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()
        self.assertEqual(self.get("/api/projekt?project_id=p-fest")[1]["pruefsumme"], "stimmt")
        stand["karten"][0]["text"] = "nachtraeglich geaendert"
        self.assertEqual(self.get("/api/projekt?project_id=p-fest")[1]["pruefsumme"], "falsch")

    def test_unbekannte_version_und_gruppe(self) -> None:
        stand = self.db.projects[1]["metadata"]["uebergabe"]
        stand["karten"][0]["gruppe"] = "Laden"
        self.assertEqual(self.get("/api/projekt?project_id=p-fest")[1]["karten"][0]["gruppe"], "Laden")
        stand["version"] = 2
        _, d = self.get("/api/projekt?project_id=p-fest")
        self.assertEqual((d["quelle"], d["version"]), ("format_unbekannt", 2))

    def test_kopf_und_weitere_white_paper_im_stand(self) -> None:
        stand = self.db.projects[1]["metadata"]["uebergabe"]
        stand["karten"] += [{"id": "g", "titel": "Laden", "text": "", "art": "gruppe"},
                            {"id": "c", "titel": "Kasse", "text": "Ehrlichkeitskasse aus Holz an der Tuer.", "art": "notiz",
                             "gruppe": "Laden"},
                            {"id": "w0", "titel": "Altes White Paper", "text": "# alt", "art": "white_paper"}]
        stand["kanten"].append({"von": "g", "nach": "c", "art": "parent_child"})
        _, d = self.get("/api/projekt?project_id=p-fest")
        self.assertTrue(d["pruefung"]["bestanden"], d["pruefung"])
        self.assertEqual([k["id"] for k in d["karten"]], ["a", "b", "c"])
        self.assertEqual(d["pruefung"]["zahlen"]["notizen"], 3)

    def test_bewertung_wie_beim_befoerdern(self) -> None:
        r = self.view.rating_of
        self.assertIsNone(r({"score": 0.0, "metadata": {}}))
        self.assertIsNone(r({"score": None}))
        self.assertEqual(r({"score": 0, "metadata": {"bewertungen": [{"x": 1}]}}), {"score": 0, "begruendungen": 1})
        self.assertEqual(r({"score": 7.5, "metadata": {}}), {"score": 7.5, "begruendungen": 0})
        self.assertIsNone(r({"score": True}))

    def test_bubble_fehlt_und_falsche_kennung(self) -> None:
        self.assertEqual(self.get("/api/projekt?project_id=p-weg")[1]["quelle"], "bubble_fehlt")
        self.assertEqual(self.get("/api/projekt?project_id=nix")[0], 404)
        self.assertEqual(self.get("/api/projekt?project_id=a%26b%3Dc")[0], 400)
        self.assertEqual(self.get("/api/projekt")[0], 400)


if __name__ == "__main__":
    unittest.main()
