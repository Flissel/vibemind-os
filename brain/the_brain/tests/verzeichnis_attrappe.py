"""Verzeichnis der Faehigkeiten als Attrappe, fuer Tests mit Zielen freier Angaben.

Seit dem Riegel fuer die Ziele von Plaenen (core/plan_ziele.py) baut der Ausfuehrer ein Ziel wie
``direct:``, ``http:``, ``brain:``, ``n8n:``, ``coding-engine:`` oder ``openfang:`` nur noch, wenn
es genau das Ziel der Faehigkeit des Schritts im Verzeichnis ist. Tests, die so einen Schritt
ausfuehren, tragen das Ziel hier ein, so, wie es im Betrieb in ``capabilities.yaml`` stuende.
Der Riegel selbst wird nie weicher gemacht.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from core.plan_executor import PlanExecutor


class Verzeichnis:
    """Antwortet wie ``CapabilityRouter.get_capability`` fuer die eingetragenen Faehigkeiten."""

    def __init__(self, eintraege: Optional[Dict[str, str]] = None, darunter: Any = None):
        self.eintraege: Dict[str, str] = dict(eintraege or {})
        self.darunter = darunter

    def eintragen(self, faehigkeit: str, ziel: str) -> str:
        self.eintraege[faehigkeit] = ziel
        return faehigkeit

    def get_capability(self, name: str) -> Optional[Dict[str, Any]]:
        if name in self.eintraege:
            return {"capability": name, "execution_target": self.eintraege[name]}
        if self.darunter is not None:
            return self.darunter.get_capability(name)
        return None

    def list_capabilities(self):
        eigene = [{"capability": n, "execution_target": z} for n, z in self.eintraege.items()]
        if self.darunter is not None and hasattr(self.darunter, "list_capabilities"):
            return eigene + list(self.darunter.list_capabilities())
        return eigene


def fuer_jeden_ausfuehrer(monkeypatch, verzeichnis: Verzeichnis) -> Verzeichnis:
    """Jeder ``PlanExecutor`` ohne eigenes Verzeichnis bekommt dieses (wie im Betrieb das echte)."""
    alt = PlanExecutor.__init__

    def init(self, *a, **k):
        alt(self, *a, **k)
        if self.capability_router is None:
            self.capability_router = verzeichnis

    monkeypatch.setattr(PlanExecutor, "__init__", init)
    return verzeichnis
