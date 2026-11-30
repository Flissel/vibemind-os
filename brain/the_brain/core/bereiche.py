"""Ein Verzeichnis der Bereiche fuer das Zuordnen (Gehirn-Plan, Schritt 3a).

``config/space_agent_registry.yml`` fuehrt zweierlei:

    spaces   die GEBIETE der Agenten (bubbles, ideas, coding, schedule, rowboat ...)
    reiter   die REITER der App (ideas, projects, orders, roarboot, clawport ...)

Jedes Gebiet nennt mit ``reiter:`` den Reiter, zu dem es gehoert. Bis zum 30.11.2026 stand die
Zuordnung in vier Tabellen im Code, die sich widersprachen (core/verstehen, core/antwort_ziel,
core/space_contract, core/intent_envelope). Sie lesen jetzt alle von hier.

    reiter         Reiter -> {name, beispiele, faehigkeiten}, in der Reihenfolge der Datei
    ohne_weg       Reiter ohne laufenden Weg
    reiter_von     jeder bekannte Name -> Reiter: andere Schreibweisen der Reiter, Namen der
                   Gebiete und deren andere Schreibweisen
    gebiet_von     andere Schreibweise eines Gebiets -> Gebiet

Quelle ist die Datei im Verzeichnis ``config``. Fehlt sie (ein Abbild ohne ``config``), gilt der
Stand ``core/bereiche_stand.json``: eine Abschrift, die ``python -m core.bereiche`` aus der
Datei erzeugt und die ein Test gegen die Datei prueft. Von Hand wird sie nie geaendert.
"""
from __future__ import annotations

import json
import logging
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Tuple

logger = logging.getLogger("brain.bereiche")

STAND_DATEI = Path(__file__).resolve().parent / "bereiche_stand.json"


@dataclass(frozen=True)
class Verzeichnis:
    reiter: Mapping[str, Mapping[str, Any]]
    ohne_weg: frozenset
    reiter_von: Mapping[str, str]
    gebiet_von: Mapping[str, str]
    gebiete: Mapping[str, Optional[str]]          # Gebiet -> Reiter oder None
    quelle: str = ""


def _namen(wert: Any, wo: str) -> Tuple[str, ...]:
    if wert is None:
        return ()
    if not isinstance(wert, (list, tuple)) or not all(isinstance(x, str) and x.strip() for x in wert):
        raise ValueError(f"{wo}: eine Liste von Namen erwartet")
    return tuple(x.strip() for x in wert)


def aus_rohdaten(roh: Any, quelle: str = "") -> Verzeichnis:
    """Das Verzeichnis aus dem Inhalt der Datei. Wirft ``ValueError`` bei jedem Widerspruch:
    unbekannter Reiter an einem Gebiet, ein Name fuer zwei Reiter, ein Name fuer zwei Gebiete."""
    if not isinstance(roh, Mapping):
        raise ValueError("Verzeichnis: eine Abbildung erwartet")
    roh_reiter, roh_gebiete = roh.get("reiter"), roh.get("spaces")
    if not isinstance(roh_reiter, Mapping) or not roh_reiter:
        raise ValueError("Verzeichnis ohne Abschnitt reiter")
    if not isinstance(roh_gebiete, Mapping) or not roh_gebiete:
        raise ValueError("Verzeichnis ohne Abschnitt spaces")

    reiter: Dict[str, Dict[str, Any]] = {}
    ohne_weg = set()
    reiter_von: Dict[str, str] = {}
    gebiet_von: Dict[str, str] = {}

    def merke(tabelle: Dict[str, str], name: str, ziel: str, wo: str) -> None:
        name = name.strip().lower()
        if tabelle.get(name, ziel) != ziel:
            raise ValueError(f"{wo}: der Name {name!r} steht schon fuer {tabelle[name]!r}")
        tabelle[name] = ziel

    for kennung, eintrag in roh_reiter.items():
        if not isinstance(kennung, str) or not isinstance(eintrag, Mapping):
            raise ValueError(f"Reiter {kennung!r}: ungueltiger Eintrag")
        name = eintrag.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"Reiter {kennung!r}: name fehlt")
        reiter[kennung] = {"name": name, "beispiele": _namen(eintrag.get("beispiele"), f"{kennung}.beispiele"),
                           "faehigkeiten": _namen(eintrag.get("faehigkeiten"), f"{kennung}.faehigkeiten")}
        if eintrag.get("ohne_weg") is True:
            ohne_weg.add(kennung)
    for kennung, eintrag in roh_reiter.items():
        for alias in _namen(eintrag.get("aliases"), f"{kennung}.aliases"):
            if alias.lower() in reiter and alias.lower() != kennung:
                raise ValueError(f"Reiter {kennung!r}: {alias!r} ist selbst ein Reiter")
            merke(reiter_von, alias, kennung, f"Reiter {kennung!r}")

    gebiete: Dict[str, Optional[str]] = {}
    for gebiet, eintrag in roh_gebiete.items():
        if not isinstance(gebiet, str) or not isinstance(eintrag, Mapping):
            raise ValueError(f"Gebiet {gebiet!r}: ungueltiger Eintrag")
        ziel = eintrag.get("reiter")
        if ziel is not None and ziel not in reiter:
            raise ValueError(f"Gebiet {gebiet!r}: unbekannter Reiter {ziel!r}")
        gebiete[gebiet] = ziel
        aliase = _namen(eintrag.get("aliases"), f"{gebiet}.aliases")
        for alias in aliase:
            if alias.lower() in roh_gebiete and alias.lower() != gebiet:
                raise ValueError(f"Gebiet {gebiet!r}: {alias!r} ist selbst ein Gebiet")
            merke(gebiet_von, alias, gebiet, f"Gebiet {gebiet!r}")
        if ziel is None:
            continue
        for name in (gebiet,) + aliase:
            if name.strip().lower() == ziel:
                continue                                    # der Reiter selbst braucht keinen Eintrag
            if name.strip().lower() in reiter:
                raise ValueError(f"Gebiet {gebiet!r}: {name!r} ist ein anderer Reiter als {ziel!r}")
            merke(reiter_von, name, ziel, f"Gebiet {gebiet!r}")
    return Verzeichnis(reiter=reiter, ohne_weg=frozenset(ohne_weg), reiter_von=reiter_von,
                       gebiet_von=gebiet_von, gebiete=gebiete, quelle=quelle)


def als_stand(v: Verzeichnis) -> Dict[str, Any]:
    """Die Abschrift fuer ``bereiche_stand.json``: dieselbe Form, die ``aus_rohdaten`` liest."""
    aliase_reiter: Dict[str, list] = {k: [] for k in v.reiter}
    gebiets_namen = set(v.gebiete) | set(v.gebiet_von)
    for name, ziel in v.reiter_von.items():
        if name not in gebiets_namen:
            aliase_reiter[ziel].append(name)
    aliase_gebiet: Dict[str, list] = {g: [] for g in v.gebiete}
    for name, gebiet in v.gebiet_von.items():
        aliase_gebiet[gebiet].append(name)
    return {
        "reiter": {k: {"name": r["name"], "aliases": sorted(aliase_reiter[k]),
                       "faehigkeiten": list(r["faehigkeiten"]), "beispiele": list(r["beispiele"]),
                       "ohne_weg": k in v.ohne_weg} for k, r in v.reiter.items()},
        "spaces": {g: {"reiter": ziel, "aliases": sorted(aliase_gebiet[g])} for g, ziel in v.gebiete.items()},
    }


def stand_text(v: Verzeichnis) -> str:
    return json.dumps(als_stand(v), ensure_ascii=False, indent=2) + "\n"


def laden(pfad: Optional[Path] = None) -> Verzeichnis:
    """Aus der Datei im Verzeichnis ``config``; ohne sie aus der Abschrift. Ein Widerspruch in
    der Datei wirft: dann soll niemand still mit einem alten Stand weiterarbeiten."""
    import yaml

    if pfad is None:
        try:
            from .space_contract import resolve_registry_path

            pfad = resolve_registry_path()
        except FileNotFoundError:
            pfad = None
    if pfad is not None and Path(pfad).is_file():
        return aus_rohdaten(yaml.safe_load(Path(pfad).read_text(encoding="utf-8")), quelle=str(pfad))
    logger.warning("[bereiche] Verzeichnis nicht gefunden, es gilt die Abschrift %s", STAND_DATEI.name)
    return aus_rohdaten(json.loads(STAND_DATEI.read_text(encoding="utf-8")), quelle=str(STAND_DATEI))


# Wiedereintritt erlaubt: ``laden`` holt den Pfad aus core/space_contract.py, und dessen Import
# fragt selbst nach dem Verzeichnis (CANONICAL_ALIASES). Mit einer einfachen Sperre hinge der
# erste Aufruf fuer immer.
_LOCK = threading.RLock()
_VERZEICHNIS: Optional[Verzeichnis] = None


def verzeichnis() -> Verzeichnis:
    """Das geladene Verzeichnis (einmal je Prozess)."""
    global _VERZEICHNIS
    with _LOCK:
        if _VERZEICHNIS is None:
            _VERZEICHNIS = laden()
        return _VERZEICHNIS


def reiter_fuer(name: Any) -> Optional[str]:
    """Der Reiter zu einem Namen (Reiter, Gebiet oder andere Schreibweise); sonst der Name selbst,
    klein geschrieben. ``None`` fuer alles, was kein Name ist."""
    if not isinstance(name, str) or not name.strip():
        return None
    kennung = name.strip().lower()
    return verzeichnis().reiter_von.get(kennung, kennung)


if __name__ == "__main__":      # python -m core.bereiche  -> schreibt die Abschrift neu
    from .space_contract import resolve_registry_path

    STAND_DATEI.write_text(stand_text(laden(resolve_registry_path())), encoding="utf-8", newline="\n")
    print(f"geschrieben: {STAND_DATEI}")
