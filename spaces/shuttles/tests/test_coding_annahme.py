"""Our designs against the acceptance of the Coding space (``spaces/coding``).

The test hands two finished designs to Coding's own code in a separate process:
``pipeline.auftrag_starten`` (the same call as ``POST /api/auftrag``, without
starting the engine) and ``engine_aufgaben.aufgabendateien`` in both modes. Coding
lives on its own branch until it is merged; the test finds its sources in this
order and is skipped when none is there:

1. ``SWEDESIGN_CODING_QUELLE`` (a repository root that holds ``spaces/coding``),
2. this repository (after the merge),
3. the sibling worktree ``wt-space-coding``.

The field list below is what Coding reads (checked against its code); it runs
always, also without Coding's sources.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "analyse"))
import beispiel_lauf  # noqa: E402
import test_kette  # noqa: E402


def coding_root() -> Path | None:
    candidates = [os.environ.get("SWEDESIGN_CODING_QUELLE"), str(REPO), str(REPO.parent / "wt-space-coding")]
    for candidate in candidates:
        if candidate and (Path(candidate) / "spaces" / "coding" / "engine_aufgaben.py").is_file():
            return Path(candidate)
    return None


PRUEFER = r"""
import json, sys
from spaces.coding import engine_aufgaben, pipeline
entwurf = json.load(sys.stdin)
ergebnis = {}
for ohne_npm in (True, False):
    dateien = engine_aufgaben.aufgabendateien(entwurf, ohne_npm=ohne_npm)
    for inhalt in dateien.values():
        for aufgabe in inhalt["tasks"]:
            fremd = set(aufgabe) - engine_aufgaben.AUFGABEN_FELDER
            assert not fremd, fremd
    ergebnis["ohne_npm" if ohne_npm else "mit_npm"] = {
        name: {"epic": inhalt["epic_name"], "aufgaben": [a["id"] for a in inhalt["tasks"]],
               "beschreibung": inhalt["tasks"][0]["description"]}
        for name, inhalt in dateien.items()}
sicht = pipeline.auftrag_starten(entwurf=entwurf, titel=entwurf["titel"])
ergebnis["sicht"] = {k: sicht.get(k) for k in ("titel", "herkunft", "zustand", "run_id")}
ergebnis["pakete"] = sicht.get("pakete")
print(json.dumps(ergebnis, ensure_ascii=False))
"""

# What Coding reads from a design (engine_aufgaben.py, engine_huelle.py, pipeline.py).
GELESEN = {
    "entwurf": {"format", "run_id", "titel", "aufgabe", "erstellt_am", "kontext", "anforderungen",
                "annahmekriterien", "architektur", "arbeitspakete", "pruefung"},
    "kontext": {"annahmen"},
    "anforderung": {"id", "titel", "beschreibung"},
    "architektur": {"tech_stack", "bausteine"},
    "tech_stack": {"bereich", "wahl"},
    "baustein": {"id", "name", "aufgabe"},
    "paket": {"id", "titel", "beschreibung", "anforderungen", "bausteine", "annahmekriterien"},
    "pruefung": {"offene_fragen"},
}


def designs() -> dict[str, dict]:
    chain = test_kette.ChainTests("test_sentence_runs_say_where_they_come_from")
    chain.setUp()
    try:
        tafel = chain.call("design_entwurf_lesen", run_id=chain.finished_run())
    finally:
        chain.doCleanups()
    return {"tafel": tafel, "sommerfest": beispiel_lauf.lauf(None)["entwurf"]}


class FieldsCodingReads(unittest.TestCase):
    def test_every_field_coding_reads_is_there_and_has_the_expected_shape(self) -> None:
        for name, design in designs().items():
            with self.subTest(design=name):
                self.assertEqual(design["format"], "vibemind.entwurf/1")
                self.assertLessEqual(GELESEN["entwurf"], set(design))
                self.assertLessEqual(GELESEN["kontext"], set(design["kontext"]))
                self.assertTrue(all(isinstance(x, str) for x in design["kontext"]["annahmen"]))
                self.assertLessEqual(GELESEN["architektur"], set(design["architektur"]))
                for item in design["anforderungen"]:
                    self.assertLessEqual(GELESEN["anforderung"], set(item))
                for item in design["architektur"]["tech_stack"]:
                    self.assertLessEqual(GELESEN["tech_stack"], set(item))
                blocks = {item["id"] for item in design["architektur"]["bausteine"]}
                requirements = {item["id"] for item in design["anforderungen"]}
                self.assertTrue(1 <= len(design["arbeitspakete"]) <= 8)
                for item in design["architektur"]["bausteine"]:
                    self.assertLessEqual(GELESEN["baustein"], set(item))
                for package in design["arbeitspakete"]:
                    self.assertLessEqual(GELESEN["paket"], set(package))
                    # Coding resolves these ids into text; an unknown id would silently drop out.
                    self.assertLessEqual(set(package["anforderungen"]), requirements)
                    self.assertLessEqual(set(package["bausteine"]), blocks)
                    self.assertTrue(all(isinstance(x, str) for x in package["annahmekriterien"]))
                self.assertIsInstance(design["pruefung"]["offene_fragen"], int)


@unittest.skipIf(coding_root() is None, "Quellen des Coding-Space nicht gefunden")
class CodingAcceptsOurDesigns(unittest.TestCase):
    def accept(self, design: dict) -> dict:
        with tempfile.TemporaryDirectory() as ablage:
            env = {**os.environ, "CODING_PIPELINE_DIR": str(Path(ablage) / "auftraege"),
                   "CODING_WORKSPACE_ROOT": str(Path(ablage) / "arbeit"), "PYTHONIOENCODING": "utf-8"}
            env.pop("CODING_DIENST_SCHLUESSEL", None)
            done = subprocess.run([sys.executable, "-c", PRUEFER], input=json.dumps(design), cwd=coding_root(),
                                  env=env, capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        return json.loads(done.stdout)

    def test_coding_turns_every_package_into_one_epic_and_starts_nothing(self) -> None:
        for name, design in designs().items():
            with self.subTest(design=name):
                result = self.accept(design)
                packages = design["arbeitspakete"]
                for mode in ("ohne_npm", "mit_npm"):
                    # One epic per package, in order, named after it. Coding may add its own
                    # epics after them (e.g. a start check); those do not carry a package id.
                    epics = [result[mode][f"epic-{n:03d}-tasks.json"]["epic"] for n in range(1, len(packages) + 1)]
                    self.assertEqual(epics, [f"{p['id']} {p['titel']}" for p in packages])
                    extra = [e["epic"] for k, e in result[mode].items() if int(k[5:8]) > len(packages)]
                    self.assertFalse([e for e in extra if e.startswith("AP-")], extra)
                first = result["ohne_npm"]["epic-001-tasks.json"]
                kinds = {a.split("-", 2)[2] for a in first["aufgaben"]}
                self.assertLessEqual({"CODE", "TEST"}, kinds)
                # Requirement and building-block ids were resolved into their titles.
                requirement = next(r for r in design["anforderungen"] if r["id"] == packages[0]["anforderungen"][0])
                self.assertIn(requirement["titel"], first["beschreibung"])
                self.assertEqual(result["sicht"]["titel"], design["titel"])
                self.assertEqual(result["sicht"]["herkunft"], "entwurf")
                self.assertEqual(result["sicht"]["run_id"], design["run_id"])
                self.assertEqual(result["sicht"]["zustand"], "wartet")


if __name__ == "__main__":
    unittest.main()
