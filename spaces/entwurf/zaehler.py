"""Tageszaehler: fragt vor jedem Lauf das maschinenweite Zaehlmodul und bucht danach das Ergebnis.

Das Modul liegt ausserhalb dieses Repos, VIBEMIND_BUDGET_MODUL nennt seine Datei. Fehlt es oder
scheitert es, wird gesperrt: Ein Lauf am Zaehler vorbei waere schlimmer als keiner.
"""
from __future__ import annotations

import importlib.util
import logging
import os
import sys
from types import ModuleType

LOG = logging.getLogger(__name__)

AGENT = "entwurf"  # fest: VIBEMIND_AGENT koennte aus einer fremden Startumgebung stammen

_SAETZE = {
    "tagesgrenze": "Tagesgrenze erreicht",
    "not_aus": "Der Not-Aus für alle Agenten ist gesetzt",
    "unbekannter_agent": "Der Tageszähler kennt den Entwurfsdienst nicht",
    "waechter_fehler": "Der Tageszähler antwortet nicht",
}

_MODULE: dict[str, ModuleType] = {}


def pruefen() -> tuple[bool, str]:
    """(erlaubt, grund). Eine erlaubte Pruefung ist schon die Zaehlung, also genau einmal je Lauf rufen."""
    try:
        entscheidung = _modul().pruefen(AGENT)
        return entscheidung.erlaubt is True, str(entscheidung.grund)
    except Exception as fehler:  # noqa: BLE001 - jeder Fehler sperrt
        LOG.warning("Tageszaehler sperrt, Pruefung gescheitert: %s", type(fehler).__name__)
        return False, "waechter_fehler"


def buchen(ergebnis: str, dauer_s: float) -> None:
    """Bucht "ok" oder "fehler". Wirft nie: Der Lauf ist vorbei und schon gezaehlt."""
    try:
        _modul().buchen(AGENT, ergebnis, dauer_s)
    except Exception as fehler:  # noqa: BLE001
        LOG.warning("Buchung im Tageszaehler gescheitert: %s", type(fehler).__name__)


def satz(grund: str) -> str:
    return _SAETZE.get(grund, "Der Tageszähler lehnt ab")


def _modul() -> ModuleType:
    pfad = os.environ.get("VIBEMIND_BUDGET_MODUL", "").strip()
    if pfad not in _MODULE:
        spec = importlib.util.spec_from_file_location("entwurf_budget_modul", pfad)
        if spec is None or spec.loader is None:
            raise ImportError("Zaehlmodul fehlt")
        modul = importlib.util.module_from_spec(spec)
        # @dataclass sucht sys.modules[cls.__module__]; ohne Eintrag scheitert das Laden.
        sys.modules[spec.name] = modul
        try:
            spec.loader.exec_module(modul)
        except BaseException:
            sys.modules.pop(spec.name, None)
            raise
        _MODULE[pfad] = modul
    return _MODULE[pfad]
