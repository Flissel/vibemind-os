"""Riegel fuer die Ziele von Plaenen.

Ein Schritt eines Plans darf sein Ziel im Feld ``execution_target`` selbst nennen. Bei manchen
Zielarten ist das eine freie Angabe: eine ganze Adresse (``http:``), ein Modul mit Funktion
(``direct:``), eine eigene Route (``brain:``, ``coding-engine:``), ein Workflow (``n8n:``) oder ein
Agent (``openfang:``). Ein solches Ziel soll nur gelten, wenn es im Verzeichnis der Faehigkeiten
steht, nie, weil ein Plan es mitbringt.

Zwei Pruefungen, beide ohne Schalter:

- ``mitgebracht_ausstellen``: Ein Plan, den der Aufrufer an ``/api/multihop/execute`` schickt,
  wird aus wenigen erlaubten Feldern neu ausgestellt. Er darf nur Faehigkeiten aus
  ``ERLAUBTE_FAEHIGKEITEN`` nennen und kein eigenes Ziel.
- ``ziel_aus_plan_erlaubt``: Im Ausfuehrer gilt ein Ziel aus einem Plan nur fuer Zielarten ohne
  freie Angaben, oder wenn es genau das Ziel der Faehigkeit im Verzeichnis ist.
- ``pruefregel_aus_plan_erlaubt``: Ebenso gilt eine Pruefregel (``validator``) aus einem Plan nur,
  wenn sie keine eigene Abfrage und keinen Agenten nennt, oder genau die Regel im Verzeichnis ist.

Die Art eines Ziels wird nur hier bestimmt (``zielart``), so, wie ``build_executor`` sie liest.
Nur Standardbibliothek; wirft nie.
"""

from __future__ import annotations

import re
from typing import Any, List, Optional, Tuple

from .plan_schema import HopSpec, Plan

# Faehigkeiten, die ein mitgebrachter Plan nennen darf. Heute nur die Terminliste der Seite
# "Auftraege" der App. Eine neue Faehigkeit hier ist eine bewusste Zeile Code.
ERLAUBTE_FAEHIGKEITEN: frozenset = frozenset({"schedule_list"})
MAX_SCHRITTE = 3
# Zielarten, deren Ziel keine freie Adresse, kein Modul und keine Route ist: Sie gehen ueber ein
# eigenes Verzeichnis oder eine feste Liste und haben ihr eigenes Tor. ``custom`` steht hier, weil
# der feste Weg der Custom Spaces sein Ziel selbst in den Schritt schreibt; sein Tor ist der
# Beleg im Ausfuehrer. ``research`` steht nicht hier: es schickt den freien Text des Schritts an
# einen Agenten mit Netz und Dateien, also gilt es nur aus dem Verzeichnis.
OHNE_FREIE_ANGABEN: frozenset = frozenset({"mcp", "n8n-mcp", "supabase", "mirofish", "custom"})
# Pruefregeln (``validator``), die ein Plan selbst nennen darf: Regeln aus der festen Liste
# (``rule:``) und Nachpruefungen, deren Erwartung nur aus Quittung oder fester Vorgabe kommt.
# Jede andere Regel (``agent:``, ``truth:`` mit eigener Abfrage) gilt nur aus dem Verzeichnis.
FESTE_PRUEFREGELN: frozenset = frozenset({"truth:supabase_edge_ids", "truth:supabase_aenderung_zurueck",
                                          "truth:supabase_ideen_fest", "truth:desktop_aufgabenbuch"})

ABLEHNUNG = "Ein mitgebrachter Plan darf nur freigegebene Fähigkeiten nennen und kein eigenes Ziel."
NUR_VERZEICHNIS = "Dieses Ziel gilt nur aus dem Verzeichnis der Fähigkeiten, nie aus einem Plan."
PRUEFREGEL_NUR_VERZEICHNIS = "Diese Prüfregel gilt nur aus dem Verzeichnis der Fähigkeiten, nie aus einem Plan."
WEG_ABGELEHNT = "plan-abgelehnt"

_ART = re.compile(r"^[a-z][a-z0-9-]{0,30}$")
_SCHRITT = re.compile(r"^[a-z0-9_]{1,20}$")
_KENNUNG = re.compile(r"^[a-z]{3,20}-[0-9a-f]{6,12}$")
_MAX_ARG = 2000


def zielart(ziel: Any) -> str:
    """Art eines Ziels (Teil vor dem ersten Doppelpunkt, klein), oder ``""`` bei jeder anderen
    Form. Kein ``strip``: Leerraum am Rand macht ein Ziel ungueltig."""
    if not isinstance(ziel, str) or ":" not in ziel:
        return ""
    art = ziel.split(":", 1)[0].lower()
    return art if _ART.match(art) else ""


def _leer(wert: Any) -> bool:
    return wert is None or wert == ""


def mitgebracht_ausstellen(roh: Any) -> Tuple[Optional[Plan], str]:
    """Einen mitgebrachten Plan neu ausstellen: ``(plan, "")`` oder ``(None, kennwort)`` mit
    ``"form"``, ``"ziel"`` oder ``"faehigkeit"``. Nur ``step_id``, ``capability`` und
    ``arg_template`` der Schritte und eine Kennung in der Form der App kommen mit. Wirft nie."""
    try:
        return _ausstellen(roh)
    except Exception:  # noqa: BLE001 - jede unerwartete Form ist eine falsche Form
        return None, "form"


def _ausstellen(roh: Any) -> Tuple[Optional[Plan], str]:
    if not isinstance(roh, dict):
        return None, "form"
    schritte = roh.get("hops")
    if not isinstance(schritte, list) or not 1 <= len(schritte) <= MAX_SCHRITTE:
        return None, "form"
    neu: List[HopSpec] = []
    gesehen = set()
    for schritt in schritte:
        if not isinstance(schritt, dict):
            return None, "form"
        if not _leer(schritt.get("execution_target")):
            return None, "ziel"
        faehigkeit = schritt.get("capability")
        if not isinstance(faehigkeit, str) or faehigkeit not in ERLAUBTE_FAEHIGKEITEN:
            return None, "faehigkeit"
        kennung = schritt.get("step_id")
        if not isinstance(kennung, str) or not _SCHRITT.match(kennung) or kennung in gesehen:
            return None, "form"
        gesehen.add(kennung)
        argument = schritt.get("arg_template")
        if argument is None:
            argument = ""
        if not isinstance(argument, str) or len(argument) > _MAX_ARG:
            return None, "form"
        # Ein Pruefer oder eine Wiederholung gilt nicht; der Aufrufer soll das merken.
        if schritt.get("validator") or schritt.get("repeat"):
            return None, "form"
        neu.append(HopSpec(step_id=kennung, description=faehigkeit, capability=faehigkeit,
                           arg_template=argument, retries=1))
    kennung_plan = roh.get("plan_id")
    if not (isinstance(kennung_plan, str) and _KENNUNG.match(kennung_plan)):
        kennung_plan = Plan.make_id()
    return Plan(plan_id=kennung_plan, intent="", rationale="mitgebrachter Plan", hops=neu,
                final_synthesis_prompt=""), ""


def ziel_aus_plan_erlaubt(ziel_im_plan: Any, ziel_im_verzeichnis: Any) -> bool:
    """Darf ein Schritt das Ziel aus seinem Plan benutzen? Ja fuer Zielarten ohne freie Angaben
    und fuer genau das Ziel, das die Faehigkeit im Verzeichnis hat. Sonst nein. Wirft nie."""
    try:
        if zielart(ziel_im_plan) in OHNE_FREIE_ANGABEN:
            return True
        return (isinstance(ziel_im_verzeichnis, str) and ziel_im_verzeichnis != ""
                and isinstance(ziel_im_plan, str) and ziel_im_plan == ziel_im_verzeichnis)
    except Exception:  # noqa: BLE001
        return False


def pruefregel_aus_plan_erlaubt(regel_im_plan: Any, regel_im_verzeichnis: Any) -> bool:
    """Darf ein Schritt die Pruefregel aus seinem Plan benutzen? Ja ohne Regel, fuer ``rule:``,
    fuer die festen Nachpruefungen und fuer genau die Regel der Faehigkeit im Verzeichnis (so
    auch nach einem Nachschlagen im selben Schritt). Sonst nein. Wirft nie."""
    try:
        if _leer(regel_im_plan):
            return True
        if not isinstance(regel_im_plan, dict):
            return False
        if isinstance(regel_im_verzeichnis, dict) and regel_im_plan == regel_im_verzeichnis:
            return True
        art = regel_im_plan.get("kind")
        if not isinstance(art, str):
            return False
        return (art.startswith("rule:") and len(art) > len("rule:")) or art in FESTE_PRUEFREGELN
    except Exception:  # noqa: BLE001
        return False


def planer_fehler(plan: Plan) -> List[str]:
    """Je Schritt des Planers mit einem eigenen Ziel freier Angaben oder einer Pruefregel, die nur
    aus dem Verzeichnis gilt, ein Satz fuer den zweiten Versuch. Der Satz nennt den Schritt und
    hoechstens die Art des Ziels, nie Ziel oder Regel selbst. Wirft nie."""
    fehler: List[str] = []
    try:
        for schritt in plan.hops or []:
            kennung = getattr(schritt, "step_id", "?")
            ziel = getattr(schritt, "execution_target", None)
            if not (_leer(ziel) or ziel_aus_plan_erlaubt(ziel, None)):
                art = zielart(ziel) or "ohne gueltige Art"
                fehler.append(f"Schritt {kennung}: ein eigenes Ziel der Art '{art}' "
                              "gilt nur aus dem Verzeichnis der Faehigkeiten; nenne nur die Faehigkeit "
                              "und kein execution_target.")
            if not pruefregel_aus_plan_erlaubt(getattr(schritt, "validator", None), None):
                fehler.append(f"Schritt {kennung}: diese Pruefregel gilt nur aus dem Verzeichnis der "
                              "Faehigkeiten; nenne keinen validator.")
    except Exception:  # noqa: BLE001
        return fehler
    return fehler
