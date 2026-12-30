"""Quellen der Abrechnung: Aufträge (pm-claw, ueber pm-mcp) und Sales. Beide werden nur gelesen.

Hier stehen die festen Fehlertexte der Lesewege, die Ausnahmen fuer eine Quelle, die gerade nicht
da ist, und die Protokolle, ueber die die Wege die Quellen fragen. Die echten Zugaenge sind
`pm_leser.PmLeser` (pm-claw) und der Sales-Leser; Tests geben Attrappen hinein.

Eine Quelle, die nicht eingerichtet oder gerade nicht erreichbar ist, ergibt 503 mit einem der vier
Texte, und der Rest der Abrechnung laeuft weiter. Ein Projekt oder Kontakt, den es nicht gibt, ergibt
404.

Die vier Lesefunktionen `projekte_auflisten`, `projekt_lesen`, `kontakt_lesen` und `mails_lesen` stehen
hinter den Wegen `/v1/quellen/...`. Ihre Antworten entstehen aus Erlaubnislisten, nie durch
Weiterreichen: Aus pm-claw kommt kein Geld durch (kein Schluessel aus `GELD_SCHLUESSEL`, nur die Felder
`PM_FELDER`), und wo ein einfacher Wert stehen soll, steht nur ein einfacher Wert. Eine Antwort, die dazu
nicht passt, ist eine Stoerung der Quelle (503), nie ein 500 und nie ein Text der Quelle.
"""
from __future__ import annotations

import math
import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Mapping, Protocol

from spaces.abrechnung.speicher import PROJEKT_MUSTER, NichtGefunden

PM_AUS = "Aufträge (pm-claw) sind für die Abrechnung nicht eingerichtet."
PM_GESTOERT = "Aufträge (pm-claw) sind gerade nicht erreichbar."
SALES_AUS = "Sales ist für die Abrechnung nicht eingerichtet."
SALES_GESTOERT = "Sales ist gerade nicht erreichbar."
PROJEKT_FEHLT = "Dieses Projekt gibt es in Aufträge nicht."
KONTAKT_FEHLT = "Diesen Sales-Kontakt gibt es nicht."

_TEXTE_503 = frozenset({PM_AUS, PM_GESTOERT, SALES_AUS, SALES_GESTOERT})

MAILS_TAGE = 90                                  # fest; die Wege kennen keinen Parameter dafuer
PROJEKTE_HOECHSTENS = 200                        # so viele Projekte nennt die Uebersicht hoechstens
# Die Felder, die die Abrechnung aus pm-claw liest; kein Feld mit `geld: true` (V1, V2, V3, Z8).
PM_FELDER = ("K1", "K2", "K3", "K4")
# Schluessel, die nie aus pm-claw durchkommen (Entscheidung 2). Die Antwort entsteht ohnehin aus einer
# Erlaubnisliste; die Menge ist der Pruefstein fuer die Tests und fuer jeden, der die Liste erweitert.
GELD_SCHLUESSEL = frozenset({"budget_eur", "aufteilung", "aufteilung_text", "satz_eur", "saetze", "betrag_eur",
                             "tokens", "token_rahmen", "token_hinweis"})
# Stufen aus Sales und wie die Abrechnung sie zeigt; Unbekanntes bleibt, wie es ist.
STUFEN = {"new": "neu", "researched": "recherchiert", "qualified": "qualifiziert", "contacted": "kontaktiert",
          "replied": "geantwortet", "meeting": "termin", "won": "gewonnen", "lost": "verloren"}


class QuelleNichtDa(Exception):
    """Eine Quelle ist nicht eingerichtet oder gerade nicht erreichbar (503). `str()` ist immer
    einer der vier 503-Texte; einen anderen Text nimmt sie nicht an, damit nie ein Wert, eine Adresse
    oder ein Datenbanktext nach aussen geht."""

    def __init__(self, text: str) -> None:
        if text not in _TEXTE_503:
            raise ValueError("QuelleNichtDa nimmt nur einen der vier 503-Texte")
        super().__init__(text)


class PmNichtErreichbar(QuelleNichtDa):
    """pm-claw ist nicht erreichbar oder hat keine brauchbare Antwort geliefert. Geworfen nur von
    `PmLeser`; `str()` ist immer `PM_GESTOERT`. Die Lesewege behandeln sie wie jeden Ausfall von
    pm-claw (503), Teil D faengt sie beim Hinweis an pm-claw und laesst die Weitergabe offen."""

    def __init__(self) -> None:
        super().__init__(PM_GESTOERT)


class PmZugang(Protocol):
    def werkzeug(self, name: str, argumente: Mapping[str, object]) -> dict[str, object]:
        """Ruft ein Werkzeug von pm-mcp auf. Wirft bei einem Ausfall `PmNichtErreichbar`; eine
        Antwort `{"fehler": ...}` des Werkzeugs kommt als Dict zurueck."""
        ...


class SalesZugang(Protocol):
    def kontakt(self, lead_id: uuid.UUID) -> dict[str, object] | None:
        ...

    def mails(self, lead_id: uuid.UUID, tage: int) -> list[dict[str, object]]:
        ...


@dataclass(frozen=True)
class Quellen:
    """Die Zugaenge der Lesewege; `None` heisst: nicht eingerichtet."""
    pm: PmZugang | None = None
    sales: SalesZugang | None = None


# --- Die vier Lesefunktionen -----------------------------------------------------------------------
# Reihenfolge je Funktion: erst die Kennung, wenn es eine gibt (passt sie nicht, 404 ohne die Quelle zu
# fragen, Entscheidung 9), dann ob die Quelle eingerichtet ist (503), dann die Quelle selbst.

_PROJEKT = re.compile(PROJEKT_MUSTER)          # derselbe Slug wie `projekt_ref` aus Teil A
_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")

# Die Erlaubnislisten der Antwort an die Abrechnung; nur diese Schluessel kommen durch.
_KOPF = ("kuerzel", "titel", "kundin_name", "phase", "aktiv")
_STECKBRIEF = ("projekttyp", "groesse", "stunden", "zeitplan_variante", "zusammenfassung")
_ZEITRAUM = ("start", "ende")
_BEREICH = ("name", "bestaetigt")
_PHASE = ("phase", "start", "ende", "status")
_PHASEN_STUNDEN = ("phase", "stunden")         # aus `aufteilung` nur das, ohne Satz und Betrag
_FELD = ("feld_id", "kurz", "status", "antwort")


def _einfach(wert: object) -> object:
    """Ein einfacher JSON-Wert (Text, Zahl, Wahrheitswert, null). Ein Objekt oder eine Liste an dieser
    Stelle bricht den Vertrag mit der Quelle: Darin koennte stehen, was nie durchkommen soll."""
    if isinstance(wert, float) and not math.isfinite(wert):
        raise TypeError("keine endliche Zahl")
    if wert is not None and not isinstance(wert, (str, int, float, bool)):
        raise TypeError("kein einfacher Wert")
    return wert


def _objekt(wert: object) -> Mapping[str, object]:
    if not isinstance(wert, dict):
        raise TypeError("kein Objekt")
    return wert


def _liste(wert: object) -> list[object]:
    """Eine Liste; fehlt sie (null), ist sie leer."""
    if wert is None:
        return []
    if not isinstance(wert, list):
        raise TypeError("keine Liste")
    return wert


def _auswahl(wert: object, schluessel: tuple[str, ...]) -> dict[str, object]:
    """Genau diese Schluessel des Objekts, je mit einem einfachen Wert; was fehlt, ist null."""
    obj = _objekt(wert)
    return {s: _einfach(obj.get(s)) for s in schluessel}


def _text(wert: object) -> str:
    if not isinstance(wert, str):
        raise TypeError("kein Text")
    return wert


def _anzahl(wert: object) -> int:
    """Eine ganze Zahl ab 0; `true` gilt nicht als 1."""
    if type(wert) is not int or wert < 0:
        raise TypeError("keine Anzahl")
    return wert


def projekte_auflisten(pm: PmZugang | None) -> list[dict[str, object]]:
    """Alle Projekte aus pm-claw mit Phase und offenen Punkten, in der Reihenfolge von pm-claw, ungekuerzt.
    Ein Projekt, dessen Slug nicht die Form von `projekt_ref` hat, faellt weg: Kein Weg kann es nennen."""
    if pm is None:
        raise QuelleNichtDa(PM_AUS)
    antwort = pm.werkzeug("digest", {})
    if not isinstance(antwort, dict) or "fehler" in antwort:
        raise QuelleNichtDa(PM_GESTOERT)
    eintraege = antwort.get("projekte")
    if not isinstance(eintraege, list):          # anders als bei `_liste` ist auch null eine Stoerung
        raise QuelleNichtDa(PM_GESTOERT)
    projekte: list[dict[str, object]] = []
    try:
        for roh in eintraege:
            p = _objekt(roh)
            slug = _text(p.get("slug"))
            if _PROJEKT.fullmatch(slug) is None:
                continue
            vorschlag = p.get("phase_vorschlag")
            projekte.append({"slug": slug, "phase": _text(p.get("phase")),
                             "phase_vorschlag": None if vorschlag is None else _text(vorschlag),
                             "felder_offen": _anzahl(p.get("p1_offen")),
                             "mail_entwuerfe_offen": _anzahl(p.get("entwuerfe_offen")),
                             "warnungen_offen": _anzahl(p.get("warnungen_offen"))})
    except TypeError:
        raise QuelleNichtDa(PM_GESTOERT) from None
    return projekte


def _pm(pm: PmZugang, werkzeug: str, argumente: Mapping[str, object], slug: str) -> Mapping[str, object]:
    """Ein Werkzeug von pm-claw. Genau der Satz „nicht gefunden“ zu diesem Slug heisst 404; jede andere
    Fehlermeldung von pm-claw ist eine Stoerung (503), und ihr Text bleibt hier."""
    antwort = pm.werkzeug(werkzeug, argumente)
    if not isinstance(antwort, dict):
        raise QuelleNichtDa(PM_GESTOERT)
    if "fehler" in antwort:
        if antwort["fehler"] == f"Projekt '{slug}' nicht gefunden.":
            raise NichtGefunden(PROJEKT_FEHLT)
        raise QuelleNichtDa(PM_GESTOERT)
    return antwort


def _felder(antwort: Mapping[str, object]) -> list[dict[str, object]]:
    """Nur K1 bis K4, in der Reihenfolge von `PM_FELDER`; ein anderes Feld wird nicht einmal angesehen."""
    gefunden: dict[object, dict[str, object]] = {}
    for eintrag in _liste(antwort.get("felder")):
        feld_id = _objekt(eintrag).get("feld_id")
        if feld_id in PM_FELDER and feld_id not in gefunden:
            gefunden[feld_id] = _auswahl(eintrag, _FELD)
    return [gefunden[f] for f in PM_FELDER if f in gefunden]


def _steckbrief(sb: Mapping[str, object]) -> dict[str, object]:
    return {
        **{s: _einfach(sb.get(s)) for s in _STECKBRIEF},
        "zeitraum": None if sb.get("zeitraum") is None else _auswahl(sb.get("zeitraum"), _ZEITRAUM),
        "bereiche": [_auswahl(b, _BEREICH) for b in _liste(sb.get("bereiche"))],
        "phasen": [_auswahl(p, _PHASE) for p in _liste(sb.get("phasen"))],
        "phasen_stunden": [_auswahl(a, _PHASEN_STUNDEN) for a in _liste(sb.get("aufteilung"))],
    }


def _kontakt_ref(wert: object) -> str | None:
    """`externe_ref` aus pm-claw: ein Text, sonst null (fehlt, null, leer oder kein Text)."""
    return wert if isinstance(wert, str) and wert.strip() else None


def projekt_lesen(pm: PmZugang | None, slug: str) -> dict[str, object]:
    """Kopfdaten, Steckbrief ohne Geld und die Felder K1 bis K4 eines Projekts aus pm-claw. Dazu
    `kontakt_ref`, die `externe_ref` des Projekts (die Sales-Lead-ID) oder null (Entscheidung 14)."""
    if _PROJEKT.fullmatch(slug) is None:
        raise NichtGefunden(PROJEKT_FEHLT)
    if pm is None:
        raise QuelleNichtDa(PM_AUS)
    kopf = _pm(pm, "projekt_lesen", {"slug": slug}, slug)
    steckbrief = _pm(pm, "steckbrief_lesen", {"slug": slug}, slug)
    felder = _pm(pm, "feld_lesen", {"slug": slug, "feld_ids": ",".join(PM_FELDER)}, slug)
    try:
        return {"slug": slug, **{s: _einfach(kopf.get(s)) for s in _KOPF},
                "kontakt_ref": _kontakt_ref(kopf.get("externe_ref")),
                "steckbrief": _steckbrief(steckbrief), "felder": _felder(felder)}
    except TypeError:
        raise QuelleNichtDa(PM_GESTOERT) from None


def _lead(kontakt_ref: str) -> uuid.UUID:
    """Die Lead-ID; eine `kontakt_ref`, die keine UUID in der ueblichen Schreibweise ist, gibt es nicht."""
    if _UUID.fullmatch(kontakt_ref) is None:
        raise NichtGefunden(KONTAKT_FEHLT)
    return uuid.UUID(kontakt_ref)


def _stufe(wert: object) -> object:
    return STUFEN.get(wert, wert) if isinstance(wert, str) else _einfach(wert)


def _datum(wert: object) -> str | None:
    if wert is None:
        return None
    if not isinstance(wert, datetime):
        raise TypeError("datum ist kein Zeitpunkt")
    return wert.isoformat()


def _kontakt(sales: SalesZugang, lead: uuid.UUID) -> Mapping[str, object]:
    kontakt = sales.kontakt(lead)
    if kontakt is None:
        raise NichtGefunden(KONTAKT_FEHLT)
    if not isinstance(kontakt, dict):
        raise QuelleNichtDa(SALES_GESTOERT)
    return kontakt


def kontakt_lesen(sales: SalesZugang | None, kontakt_ref: str) -> dict[str, object]:
    """Name, Firma, Mail, Bereiche und Stufe (deutsch) eines Sales-Kontakts."""
    lead = _lead(kontakt_ref)
    if sales is None:
        raise QuelleNichtDa(SALES_AUS)
    k = _kontakt(sales, lead)
    try:
        return {"kontakt_ref": str(lead), "name": _einfach(k.get("name")), "firma": _einfach(k.get("firma")),
                "mail": _einfach(k.get("mail")), "bereiche": [_einfach(b) for b in _liste(k.get("bereiche"))],
                "stufe": _stufe(k.get("stufe"))}
    except TypeError:
        raise QuelleNichtDa(SALES_GESTOERT) from None


def mails_lesen(sales: SalesZugang | None, kontakt_ref: str) -> dict[str, object]:
    """Die Mails eines Sales-Kontakts aus den letzten `MAILS_TAGE` Tagen, wie Sales sie herausgibt:
    Betreff, Datum (ISO) und Anfang (null, wenn Sales den Text zurueckhaelt). Einen Kontakt, den Sales
    nicht kennt oder nicht herausgibt, gibt es auch hier nicht (404)."""
    lead = _lead(kontakt_ref)
    if sales is None:
        raise QuelleNichtDa(SALES_AUS)
    _kontakt(sales, lead)
    mails = sales.mails(lead, MAILS_TAGE)
    try:
        return {"kontakt_ref": str(lead), "tage": MAILS_TAGE, "mails": [
            {"betreff": _einfach(m.get("betreff")), "datum": _datum(m.get("datum")),
             "anfang": _einfach(m.get("anfang"))} for m in (_objekt(roh) for roh in _liste(mails))]}
    except TypeError:
        raise QuelleNichtDa(SALES_GESTOERT) from None
