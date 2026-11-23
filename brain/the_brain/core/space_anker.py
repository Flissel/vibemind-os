"""Space-eigene Anker: zweiter Klassifizierer, NICHT im Routing (erst Zahlen, dann Entscheidung).

Die Eichung vom 23.11.2026 zeigte: gegen die Stufen-Anker des DifficultyRouter trennt der
Cosinus Sinn und Unsinn kaum. Dieser Klassifizierer vergleicht den Satz stattdessen mit
Beispielsätzen je Space und liefert den besten Space mit seinem Abstand zum zweitbesten.

Anker:
- ``anker_aus_verzeichnis``: ``anchor_phrases`` der eingeschalteten Fähigkeiten aus
  data/capabilities.yaml (Space über die Vorsilbe, core/verstehen.faehigkeit_space) und die
  festen Beispielsätze aus core/verstehen.SPACES.
- Ergänzungen (Vorschläge für Spaces ohne Anker) gibt der Aufrufer mit; siehe
  scripts/space_anker_saetze.py.

Wert je Space: der höchste Cosinus über seine Anker. Messung: scripts/space_anker_messen.py.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

# Instruktions-Präfix nur für die Anfrage (Qwen3-Embedding-Form), nie für die Anker.
PRAEFIX = "Instruct: Ordne die Anfrage dem Bereich einer App zu, der sie erledigen kann.\nQuery: "


def anker_aus_verzeichnis(pfad: Optional[Path] = None) -> Dict[str, List[str]]:
    """Ankersätze je Space aus dem Verzeichnis (nur eingeschaltete Fähigkeiten)."""
    import yaml

    from . import verstehen

    pfad = pfad or Path(__file__).resolve().parents[1] / "data" / "capabilities.yaml"
    eintraege = yaml.safe_load(pfad.read_text(encoding="utf-8")) or []
    anker: Dict[str, List[str]] = {k: list(s.beispiele) for k, s in verstehen.SPACES.items()}
    for e in eintraege:
        if not isinstance(e, Mapping) or e.get("enabled") is False:
            continue
        space = verstehen.faehigkeit_space(e.get("capability"))
        if space is None:
            continue
        for satz in e.get("anchor_phrases") or []:
            if isinstance(satz, str) and satz.strip() and satz not in anker[space]:
                anker[space].append(satz.strip())
    return {k: v for k, v in anker.items() if v}


def zusammenlegen(*quellen: Mapping[str, Iterable[str]]) -> Dict[str, List[str]]:
    aus: Dict[str, List[str]] = {}
    for quelle in quellen:
        for space, saetze in quelle.items():
            liste = aus.setdefault(space, [])
            liste.extend(s for s in saetze if s not in liste)
    return {k: v for k, v in aus.items() if v}


def _norm(v: Sequence[float]) -> List[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def _cos(a: Sequence[float], b: Sequence[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


class SpaceAnker:
    """Bester Space für einen Satz. ``embedder`` hat ``encode_batch(texte) -> Vektoren``."""

    def __init__(self, embedder: Any, anker: Mapping[str, Sequence[str]], praefix: str = "") -> None:
        self.embedder = embedder
        self.praefix = praefix
        self.spaces = [s for s, saetze in anker.items() if saetze]
        texte = [t for s in self.spaces for t in anker[s]]
        vektoren = embedder.encode_batch(texte)
        self._anker: Dict[str, List[List[float]]] = {s: [] for s in self.spaces}
        i = 0
        for s in self.spaces:
            for _ in anker[s]:
                self._anker[s].append(_norm(vektoren[i]))
                i += 1

    def einordnen_vektor(self, vektor: Sequence[float]) -> Dict[str, Any]:
        q = _norm(vektor)
        werte = {s: max(_cos(q, a) for a in self._anker[s]) for s in self.spaces}
        rang = sorted(werte.items(), key=lambda kv: -kv[1])
        bester, cos1 = rang[0]
        zweiter, cos2 = rang[1] if len(rang) > 1 else (None, 0.0)
        return {"space": bester, "cos": round(cos1, 4), "zweiter": zweiter,
                "abstand": round(cos1 - cos2, 4), "je_space": werte}

    def einordnen(self, saetze: Sequence[str]) -> List[Dict[str, Any]]:
        vektoren = self.embedder.encode_batch([self.praefix + s for s in saetze])
        return [self.einordnen_vektor(v) for v in vektoren]
