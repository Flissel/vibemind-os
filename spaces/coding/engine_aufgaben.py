"""Aus einem Entwurf ``vibemind.entwurf/1`` die Aufgabendateien der Coding-Engine bauen.

Der Erzeuger der Engine (``run_generation.py``) liest je Epic eine Datei
``<projekt>/tasks/epic-NNN-tasks.json``. Hier wird je Arbeitspaket ein Epic.
Das Format ist am Stand ``3251efa3`` der Engine abgelesen:

- Datei und Kopf: ``mcp_plugins/servers/grpc_host/epic_orchestrator.py``
  (``_load_or_generate_tasks``, ``_dict_to_task``)
- Felder einer Aufgabe: ``epic_task_generator.py`` (``class Task``)
- Aufgabenarten und wer sie ausfuehrt: ``task_executor.py``

Nichts hier startet die Engine oder ein Modell. Annahmen, die erst ein Lauf
belegen kann, stehen in ``ENGINE_BESTAND.md``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

from spaces.coding.pipeline import ENTWURF_V1, PipelineFehler, _unter_wurzel, arbeitswurzel

# Felder, die ``_dict_to_task`` der Engine liest. ``load_epic_tasks`` baut die
# Aufgabe sogar mit ``Task(**t)``; ein unbekanntes Feld liesse den Lauf dort abstuerzen.
AUFGABEN_FELDER: frozenset[str] = frozenset(
    {
        "id", "epic_id", "type", "title", "description", "status", "dependencies",
        "estimated_minutes", "actual_minutes", "error_message", "output_files",
        "related_requirements", "related_user_stories", "requires_user_input",
        "user_prompt", "user_response", "checkpoint", "auto_retry", "max_retries",
        "retry_count", "timeout_seconds", "phase", "command", "success_criteria",
        "tested", "user_fix_instructions", "enrichment_context",
    }
)

# Arten, die diese Datei erzeugt, und ob die Engine dafuer ein Modell ruft.
ARTEN_MIT_MODELL: frozenset[str] = frozenset({"setup_project", "api_service", "test_unit"})
ARTEN_OHNE_MODELL: frozenset[str] = frozenset({"setup_deps", "verify_build", "verify_unit"})


def _aufgabe(
    kennung: str, epic: str, art: str, titel: str, beschreibung: str, phase: str,
    abhaengig: List[str], anforderungen: List[str], kriterium: str = "",
) -> Dict[str, Any]:
    return {
        "id": kennung,
        "epic_id": epic,
        "type": art,
        "title": titel,
        "description": beschreibung,
        "status": "pending",
        "dependencies": abhaengig,
        "related_requirements": anforderungen,
        "phase": phase,
        "success_criteria": kriterium or None,
    }


def _beschreibung(entwurf: Dict[str, Any], paket: Dict[str, Any]) -> str:
    """Alles, was der Erzeuger fuer dieses Paket wissen muss, in einem Text."""
    nach_id = {str(a.get("id")): a for a in entwurf.get("anforderungen") or [] if isinstance(a, dict)}
    architektur = entwurf.get("architektur") if isinstance(entwurf.get("architektur"), dict) else {}
    bausteine = {str(b.get("id")): b for b in architektur.get("bausteine") or [] if isinstance(b, dict)}
    teile: List[str] = [str(paket.get("beschreibung") or paket.get("titel") or "").strip()]

    zeilen = [
        f"- {kennung}: {nach_id[kennung].get('titel', '')}. {nach_id[kennung].get('beschreibung', '')}".rstrip()
        for kennung in paket.get("anforderungen") or [] if kennung in nach_id
    ]
    if zeilen:
        teile.append("Anforderungen:\n" + "\n".join(zeilen))
    zeilen = [
        f"- {bausteine[k].get('name', k)}: {bausteine[k].get('aufgabe', '')}"
        for k in paket.get("bausteine") or [] if k in bausteine
    ]
    if zeilen:
        teile.append("Bausteine:\n" + "\n".join(zeilen))
    zeilen = [
        f"- {w.get('bereich', '')}: {w.get('wahl', '')}"
        for w in architektur.get("tech_stack") or [] if isinstance(w, dict)
    ]
    if zeilen:
        teile.append("Technik:\n" + "\n".join(zeilen))
    kriterien = [str(x) for x in paket.get("annahmekriterien") or []]
    if kriterien:
        teile.append("Annahmekriterien:\n" + "\n".join(f"- {x}" for x in kriterien))
    return "\n\n".join(t for t in teile if t)


OHNE_NPM_REGEL = (
    "Technik fuer dieses Projekt: reines JavaScript (CommonJS, require/module.exports), "
    "nur Bordmittel von Node.js. Kein package.json, keine Abhaengigkeiten, kein TypeScript."
)


AUS_SATZ = "Dieser Entwurf wurde ohne Software-Design aus einem getippten Satz erzeugt."


def entwurf_aus_satz(satz: str, kennung: str, titel: str = "", erstellt_am: str = "") -> Dict[str, Any]:
    """Ein gueltiger Entwurf ``vibemind.entwurf/1`` mit genau einem Arbeitspaket aus einem getippten Satz.

    Gekennzeichnet in ``kontext.annahmen`` (``AUS_SATZ``) und an der ``run_id``
    (``satz-…``). Der Satz steht unveraendert in ``aufgabe``; das eine
    Annahmekriterium ist bewusst allgemein, weil ein Satz kein genaueres hergibt.
    """
    satz = (satz or "").strip()
    if not satz:
        raise PipelineFehler("Pflichtangabe fehlt: aufgabe oder entwurf")
    kurz = (titel or satz.splitlines()[0][:60]).strip()
    kriterium = "Die Aufgabe ist umgesetzt, und mindestens ein Test belegt das beschriebene Verhalten."
    return {
        "format": ENTWURF_V1,
        "run_id": f"satz-{kennung}",
        "titel": kurz,
        "aufgabe": satz,
        "erstellt_am": erstellt_am,
        "kontext": {"zusammenfassung": satz, "zielnutzer": [], "annahmen": [AUS_SATZ], "nicht_ziele": [],
                    "offene_fragen": []},
        "anforderungen": [{"id": "REQ-001", "art": "funktional", "titel": kurz, "beschreibung": satz,
                           "prioritaet": "muss", "annahmekriterien": [kriterium]}],
        "annahmekriterien": [{"id": "AK-001", "anforderung": "REQ-001", "text": kriterium}],
        "architektur": {
            "tech_stack": [{"bereich": "Sprache", "wahl": "JavaScript (CommonJS) auf Node.js",
                            "grund": "laeuft ohne Bau und ohne Abhaengigkeiten"},
                           {"bereich": "Tests", "wahl": "node:test und node:assert", "grund": "Bordmittel"}],
            "bausteine": [{"id": "BST-01", "name": "Loesung", "aufgabe": "setzt die Aufgabe um"}],
            "datenmodell": [],
            "schnittstellen": [],
        },
        "arbeitspakete": [{"id": "AP-01", "titel": kurz, "beschreibung": satz, "anforderungen": ["REQ-001"],
                           "bausteine": ["BST-01"], "haengt_ab_von": [], "annahmekriterien": [kriterium]}],
        "pruefung": {"muss_gedeckt": True, "anforderungen_ohne_paket": [], "bausteine_ohne_paket": [],
                     "offene_fragen": 0},
    }


def testdatei(paket_id: str) -> str:
    """Fester Ort der Testdatei eines Arbeitspakets im Weg ohne npm."""
    return f"test/{paket_id.lower()}.test.js"


def aufgabendateien(entwurf: Dict[str, Any], ohne_npm: bool = False) -> Dict[str, Dict[str, Any]]:
    """Dateiname -> Inhalt, eine Datei je Arbeitspaket, in der Reihenfolge des Entwurfs.

    Standard: (nur im ersten Epic) Projekt anlegen und Abhaengigkeiten holen, dann
    Code, Tests, Bau pruefen, Tests ausfuehren.

    ``ohne_npm``: kein Projekt-Anlegen, kein ``npm install``, kein Bau. Je Epic
    Code, eine Testdatei an festem Ort und ein Pruefschritt, der mit
    ``node --test`` alle bisherigen Testdateien einzeln genannt ausfuehrt. Es wird
    nichts aus dem Netz geladen.
    """
    if not isinstance(entwurf, dict) or entwurf.get("format") != ENTWURF_V1:
        raise PipelineFehler(f"Erwartet wird ein Entwurf im Format {ENTWURF_V1}")
    pakete = [p for p in entwurf.get("arbeitspakete") or [] if isinstance(p, dict)]
    if not pakete:
        raise PipelineFehler("Der Entwurf hat keine Arbeitspakete")

    dateien: Dict[str, Dict[str, Any]] = {}
    testdateien: List[str] = []
    for nummer, paket in enumerate(pakete, start=1):
        epic = f"EPIC-{nummer:03d}"
        paket_id = str(paket.get("id") or f"AP-{nummer:02d}")
        titel = str(paket.get("titel") or paket_id).strip()
        anforderungen = [str(x) for x in paket.get("anforderungen") or []]
        kriterien = "; ".join(str(x) for x in paket.get("annahmekriterien") or [])
        text = _beschreibung(entwurf, paket)
        aufgaben: List[Dict[str, Any]] = []
        vorher: List[str] = []

        def dazu(art: str, name: str, beschreibung: str, phase: str, kriterium: str = "", **weitere: Any) -> None:
            kennung = f"{epic}-{name}"
            aufgabe = _aufgabe(kennung, epic, art, f"{paket_id} {titel}: {name}", beschreibung, phase,
                               list(vorher), anforderungen, kriterium)
            aufgabe.update(weitere)
            aufgaben.append(aufgabe)
            vorher[:] = [kennung]

        if ohne_npm:
            test = testdatei(paket_id)
            testdateien.append(test)
            dazu("api_service", "CODE",
                 f"{text}\n\n{OHNE_NPM_REGEL}\nSchreibe den Quelltext nach src/. Schreibe hier keine Tests.",
                 "api", kriterien)
            dazu("test_unit", "TEST",
                 f"Schreibe genau eine Testdatei: {test}. Sie belegt die Annahmekriterien dieses Arbeitspakets "
                 "und benutzt nur node:test und node:assert. Lade den Quelltext mit require aus ../src/. "
                 f"Aendere keine vorhandene Datei.\n\n{text}\n\n{OHNE_NPM_REGEL}",
                 "test", kriterien, output_files=[test])
            # Alle bisherigen Testdateien einzeln genannt: ``node --test test/``
            # behandelt den Ordner in Node 24 als eine Datei und scheitert.
            dazu("verify_unit", "VERIFY-unit", "Fuehre die Tests aus.", "verification", "Alle Tests bestehen",
                 command="node --test " + " ".join(testdateien))
        else:
            if nummer == 1:
                dazu("setup_project", "SETUP-project",
                     "Lege das Projekt an (package.json, tsconfig.json, Ordner).\n\n" + text, "setup")
                dazu("setup_deps", "SETUP-deps", "Installiere die Abhaengigkeiten.", "setup")
            dazu("api_service", "CODE", text, "api", kriterien)
            dazu("test_unit", "TEST", "Schreibe Tests, die die Annahmekriterien belegen.\n\n" + text, "test",
                 kriterien)
            dazu("verify_build", "VERIFY-build", "Baue das Projekt.", "verification", "Der Bau endet ohne Fehler")
            dazu("verify_unit", "VERIFY-unit", "Fuehre die Tests aus.", "verification", "Alle Tests bestehen")

        dateien[f"{epic.lower()}-tasks.json"] = {
            "epic_id": epic,
            "epic_name": f"{paket_id} {titel}",
            "tasks": aufgaben,
            "total_tasks": len(aufgaben),
            "completed_tasks": 0,
            "failed_tasks": 0,
            "progress_percent": 0.0,
            "run_count": 0,
            "last_run_at": None,
            "created_at": str(entwurf.get("erstellt_am") or ""),
            "estimated_total_minutes": 0,
        }
    return dateien


def user_stories_md(entwurf: Dict[str, Any]) -> str:  # unabhaengig von ``ohne_npm``: nur Epic-Namen
    """Inhalt von ``user_stories/user_stories.md``.

    Die Engine startet ohne diese Datei nicht (``epic_parser.py``,
    ``_validate_project_structure``). Je Epic eine Ueberschrift in der Form, die
    ihr Parser erwartet: ``# EPIC-001: Name``.
    """
    teile: List[str] = []
    for datei in aufgabendateien(entwurf).values():
        teile.append(f"# {datei['epic_id']}: {datei['epic_name']}\n\n**Status:** planned\n")
    return "\n".join(teile)


def modellaufrufe_mindestens(dateien: Dict[str, Dict[str, Any]]) -> int:
    """Untergrenze der Modellaufrufe: eine je Aufgabe mit Modell, ohne Wiederholung und Reparatur."""
    return sum(1 for d in dateien.values() for a in d["tasks"] if a["type"] in ARTEN_MIT_MODELL)


def schreiben(entwurf: Dict[str, Any], projektordner: str, ohne_npm: bool = False) -> List[str]:
    """Schreibt Aufgabendateien und ``user_stories.md`` in den Projektordner; nur unter der Arbeitswurzel."""
    wurzel = arbeitswurzel()
    roh = Path(projektordner)
    projekt = roh if roh.is_absolute() else wurzel / roh
    if not _unter_wurzel(projekt, wurzel):
        raise PipelineFehler("Der Projektordner muss unter der Arbeitswurzel des Project Space liegen")
    ordner = projekt.resolve() / "tasks"
    ordner.mkdir(parents=True, exist_ok=True)
    geschrieben: List[str] = []
    for name, inhalt in aufgabendateien(entwurf, ohne_npm=ohne_npm).items():
        ziel = ordner / name
        ziel.write_text(json.dumps(inhalt, ensure_ascii=False, indent=2), encoding="utf-8")
        geschrieben.append(str(ziel))
    stories = projekt.resolve() / "user_stories" / "user_stories.md"
    stories.parent.mkdir(parents=True, exist_ok=True)
    stories.write_text(user_stories_md(entwurf), encoding="utf-8")
    geschrieben.append(str(stories))
    return geschrieben
