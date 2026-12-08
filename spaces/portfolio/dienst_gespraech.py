"""Das Gespraech im Portfolio-Dienst: beginnen, lesen, eine Nachricht senden, den Entwurf uebernehmen.

`gespraech_wege` haengt die Wege an die App aus dienst.py (`app_bauen`). Ein Gespraech sieht nur
die Person, die es begonnen hat; fuer alle anderen, auch Leitung und Geschaeftsfuehrung, ist es
unbekannt (404, wie eine Kennung, die es nicht gibt). Wer schreibt, kommt aus der Anmeldung, nie
aus dem Rumpf. Kein Rumpf nimmt Stand, Prozent, Empfehlung oder Rang an.

Eine Nachricht nimmt der Speicher an, das Gespraech wartet dann. Die Antwort holt ein Schritt, den
der Dienst an `starten` gibt (im Betrieb etwa ein eigener Thread): Lauf `fuehren` buchen (ausser in
der Vorfuehrung), die Unterlage bauen (nur dieses Gespraech, Namen der Abteilungen und der Ziele, die
nicht beendet sind), den
Fuehrer fragen, den Entwurf mit `entwurf_ergaenzen` ergaenzen und die Antwort speichern. So
schreibt der Agent nur in den Entwurf; ein Vorhaben legt erst die Person mit `uebernehmen` an.

Scheitert der Schritt, steht ein fester Satz im Gespraech, nie Text des Modells, und das Gespraech
ist wieder offen. Ist der Schritt inzwischen abgeloest (der Speicher wirft `Veraltet`), wird sein
Ergebnis still verworfen, auch ein spaetes Scheitern. Im Protokoll steht kein Text aus dem
Gespraech und keiner aus einer Antwort.
"""
from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime

from fastapi import Depends, FastAPI, Request

from spaces.portfolio.abo import AboFehler
from spaces.portfolio.dienst import NICHT_GEFUNDEN, Eingeordnet, _Fehler, _Rumpf, _zeit
from spaces.portfolio.dienst_eingang import LeerRumpf
from spaces.portfolio.eingang import FEHLT_SATZ
from spaces.portfolio.gespraech import (
    ANTWORT_MAX,
    Entwurf,
    Fuehrer,
    Gespraech,
    entwurf_als_teile,
    entwurf_ergaenzen,
    entwurf_fehlt,
    unterlage_bauen,
)
from spaces.portfolio.lauf import LaufErschoepft
from spaces.portfolio.speicher import Gesperrt, NichtGefunden, Speicher, Ungueltig, Veraltet, wartet_noch

log = logging.getLogger("portfolio")

KEIN_FUEHRER = "Der Agent ist hier nicht angeschlossen."
AUSGESCHOEPFT = "Für heute ist das Gespräch ausgeschöpft."
NICHT_ERREICHBAR = "Der Agent ist gerade nicht erreichbar. Bitte später noch einmal."
UNBRAUCHBAR = "Die Antwort des Agenten war unbrauchbar. Bitte die Nachricht noch einmal senden."

_VORFUEHRUNG = "vorfuehrung"  # Kennung des BeispielFuehrers: feste Regel, kein Modell, bucht keinen Lauf
_UNBRAUCHBAR = "antwort_unbrauchbar"
# Grundwort (wie in abo.py) -> fester Satz im Gespraech. Nur Grundwoerter kommen ins Protokoll.
_SATZ_JE_GRUND = {"budget": AUSGESCHOEPFT, "nicht_erreichbar": NICHT_ERREICHBAR, _UNBRAUCHBAR: UNBRAUCHBAR}
_FEHL_SAETZE = frozenset(_SATZ_JE_GRUND.values())


# --- Ruempfe ----------------------------------------------------------------------------------
class NachrichtRumpf(_Rumpf):
    text: str


# --- Namen der Organisation -------------------------------------------------------------------
@dataclass(frozen=True)
class Namen:
    """Abteilungen und Unternehmensziele einer Organisation, einmal gelesen, in beide Richtungen.

    `abteilung_name`/`ziel_text`: Kennung -> Name (fuer Unterlage und Antwort).
    `abteilung_kennung`/`ziel_kennung`: Name -> Kennung (fuer `entwurf_ergaenzen`), nur Namen, die
    ohne Rand und ohne Gross/Klein genau eine Kennung tragen. Ein mehrdeutiger Name ordnet nichts zu.
    """

    abteilung_name: dict[str, str]
    ziel_text: dict[str, str]
    abteilung_kennung: dict[str, str]
    ziel_kennung: dict[str, str]


def _eindeutig(nach_kennung: Mapping[str, str]) -> dict[str, str]:
    anzahl = Counter(name.strip().casefold() for name in nach_kennung.values())
    return {name: kennung for kennung, name in nach_kennung.items() if anzahl[name.strip().casefold()] == 1}


def namen_der_organisation(speicher: Speicher, org: str) -> Namen:
    """Die Namen fuer Unterlage, Antwort und Zuordnung; ein beendetes Ziel steht nicht mehr zur Auswahl.

    Es fehlt darum in allen vier Richtungen: Der Agent bekommt es nicht, kann es nicht waehlen, und ein
    Entwurf, der es noch nennt, zeigt kein Ziel (beim Uebernehmen faellt es weg, siehe speicher.py).
    """
    abteilungen = {a.id: a.name for a in speicher.abteilungen(org)}
    ziele = {z.id: z.text for z in speicher.ziele(org) if z.beendet_am is None}
    return Namen(abteilungen, ziele, _eindeutig(abteilungen), _eindeutig(ziele))


# --- Antworten bauen --------------------------------------------------------------------------
def gespraech_antwort(gespraech: Gespraech, namen: Namen, jetzt: datetime) -> dict:
    """Das Gespraech fuer seine Person: Nachrichten, Entwurf mit Namen statt Kennungen, was noch fehlt.

    `darf_senden`: der Dienst nimmt jetzt eine Nachricht an, also `offen` oder ein Warten, das seit
    ANTWORT_FRIST liegt (dieselbe Regel wie im Speicher, `wartet_noch`); `darf_uebernehmen` ebenso,
    wenn nichts mehr fehlt. `letzte_gescheitert`: der letzte Schritt endete mit einem der festen
    Saetze (die Seite zeigt ihn als Fehler, ohne die Saetze selbst zu kennen); `gescheitert` je
    Nachricht sagt dasselbe fuer jede Antwort, auch fuer aeltere.
    """
    fehlt = entwurf_fehlt(gespraech.entwurf)
    letzte = gespraech.nachrichten[-1] if gespraech.nachrichten else None
    darf_senden = gespraech.stand != "uebernommen" and not wartet_noch(gespraech, jetzt)
    return {
        "id": gespraech.id,
        "stand": gespraech.stand,
        "nachrichten": [{"rolle": n.rolle, "text": n.text, "zeit": _zeit(n.zeit),
                         "gescheitert": _gescheitert(n.rolle, n.text)} for n in gespraech.nachrichten],
        "entwurf": entwurf_als_teile(gespraech.entwurf, namen.abteilung_name, namen.ziel_text),
        "fehlt": [FEHLT_SATZ[schluessel] for schluessel in fehlt],
        "darf_uebernehmen": darf_senden and not fehlt,
        "darf_senden": darf_senden,
        "letzte_gescheitert": letzte is not None and _gescheitert(letzte.rolle, letzte.text),
    }


def _gescheitert(rolle: str, text: str) -> bool:
    """Eine Nachricht des Agenten, die einer der festen Saetze eines gescheiterten Schritts ist."""
    return rolle == "agent" and text in _FEHL_SAETZE


# --- Der Schritt im Hintergrund ---------------------------------------------------------------
def _fragen(speicher: Speicher, fuehrer: Fuehrer, org: str, gespraech: Gespraech,
            heute: date) -> tuple[str, Entwurf] | str:
    """Antworttext und ergaenzter Entwurf, oder das Grundwort, woran es scheiterte.

    Jede Ausnahme des Fuehrers oder aus der Verarbeitung seiner Antwort (auch RecursionError oder
    eine falsche Form) ist `antwort_unbrauchbar`; ihr Text wird nirgends weitergegeben.
    """
    try:
        namen = namen_der_organisation(speicher, org)
        antwort = fuehrer.antworten(unterlage_bauen(gespraech, namen.abteilung_name, namen.ziel_text, heute))
        text, teile = antwort.text, antwort.teile
        if not isinstance(text, str) or not 1 <= len(text.strip()) <= ANTWORT_MAX or not isinstance(teile, dict):
            return _UNBRAUCHBAR
        return text.strip(), entwurf_ergaenzen(gespraech.entwurf, teile, namen.abteilung_kennung,
                                               namen.ziel_kennung)
    except AboFehler as fehler:
        return fehler.grund if fehler.grund in _SATZ_JE_GRUND else _UNBRAUCHBAR
    except LaufErschoepft:
        return "budget"
    except Exception:
        return _UNBRAUCHBAR


def _antworten(speicher: Speicher, fuehrer: Fuehrer, org: str, gespraech_id: str, seit: datetime | None,
               uhr: Callable[[], datetime]) -> None:
    """Ein Schritt; `seit` ist `wartet_seit` des Gespraechs, als der Dienst die Nachricht annahm.

    Wirft `Veraltet` (oder `Gesperrt`/`NichtGefunden` aus dem Speicher), wenn der Schritt abgeloest ist.
    """
    gespraech = speicher.gespraech(org, gespraech_id)
    if gespraech is None or gespraech.stand != "wartet" or gespraech.wartet_seit != seit:
        raise Veraltet(gespraech_id)  # schon beantwortet oder ein neuerer Schritt: nicht noch einmal fragen
    grund: str | None = None
    if fuehrer.kennung != _VORFUEHRUNG:
        # Gebucht wird vor dem Fragen: auch ein Schritt, der danach scheitert, hat das Modell gefragt.
        try:
            speicher.lauf_buchen(org, "fuehren", uhr())
        except LaufErschoepft:
            grund = "budget"
    if grund is None:
        ergebnis = _fragen(speicher, fuehrer, org, gespraech, uhr().date())
        if isinstance(ergebnis, str):
            grund = ergebnis
        else:
            text, entwurf = ergebnis
            try:
                speicher.antwort_speichern(org, gespraech_id, text, entwurf, uhr(), seit)
                return
            except Ungueltig:
                grund = _UNBRAUCHBAR
    speicher.antwort_gescheitert(org, gespraech_id, _SATZ_JE_GRUND[grund], uhr(), seit)
    log.warning("Gespräch %s: Schritt gescheitert (%s).", gespraech_id, grund)  # nur das Grundwort


def _schritt(speicher: Speicher, fuehrer: Fuehrer, org: str, gespraech_id: str, seit: datetime | None,
             uhr: Callable[[], datetime]) -> Callable[[], None]:
    """Der Schritt fuer `starten`. Er wirft nie und fragt nie ein zweites Mal."""
    def schritt() -> None:
        try:
            _antworten(speicher, fuehrer, org, gespraech_id, seit, uhr)
        except (Veraltet, Gesperrt, NichtGefunden):
            log.info("Gespräch %s: Schritt abgelöst, sein Ergebnis ist verworfen.", gespraech_id)
        except Exception as fehler:
            # Nur die Art des Fehlers, kein Text: der koennte aus dem Gespraech oder der Antwort stammen.
            log.error("Gespräch %s: unerwarteter Fehler im Schritt (%s).", gespraech_id, type(fehler).__name__)
    return schritt


# --- Die Wege ---------------------------------------------------------------------------------
def gespraech_wege(app: FastAPI, speicher: Speicher, angemeldet: Callable[[Request], Eingeordnet],
                   uhr: Callable[[], datetime], fuehrer: Fuehrer | None,
                   starten: Callable[[Callable[[], None]], None]) -> None:
    """Haengt die Wege des Gespraechs an `app`. Die Fehlerbehandlung kommt von dienst.app_bauen."""

    def eigenes(ich: Eingeordnet, gespraech_id: str) -> Gespraech:
        """Das Gespraech der angemeldeten Person; ein fremdes ist wie ein unbekanntes 404."""
        gespraech = speicher.gespraech(ich.org, gespraech_id)
        if gespraech is None or gespraech.mitglied_id != ich.mitglied.id:
            raise _Fehler(404, NICHT_GEFUNDEN)
        return gespraech

    def antwort(ich: Eingeordnet, gespraech: Gespraech) -> dict:
        return gespraech_antwort(gespraech, namen_der_organisation(speicher, ich.org), uhr())

    # --- Lesen ------------------------------------------------------------------------------
    @app.get("/v1/gespraeche")
    def gespraeche_lesen(ich: Eingeordnet = Depends(angemeldet)):
        return [{"id": g.id, "begonnen_am": _zeit(g.begonnen_am), "stand": g.stand, "vorhaben_id": g.vorhaben_id}
                for g in speicher.gespraeche_von(ich.org, ich.mitglied.id)]

    @app.get("/v1/gespraeche/{gespraech_id}")
    def gespraech_lesen(gespraech_id: str, ich: Eingeordnet = Depends(angemeldet)):
        return antwort(ich, eigenes(ich, gespraech_id))

    # --- Schreiben: Ziel laden (404), dann der Speicher ---------------------------------------
    @app.post("/v1/gespraeche", status_code=201)
    def gespraech_beginnen(rumpf: LeerRumpf, ich: Eingeordnet = Depends(angemeldet)):
        return antwort(ich, speicher.gespraech_beginnen(ich.org, ich.mitglied.id, uhr()))

    @app.post("/v1/gespraeche/{gespraech_id}/nachrichten", status_code=202)
    def nachricht_senden(gespraech_id: str, rumpf: NachrichtRumpf, ich: Eingeordnet = Depends(angemeldet)):
        eigenes(ich, gespraech_id)
        if fuehrer is None:
            raise _Fehler(409, KEIN_FUEHRER)
        gespraech = speicher.nachricht_annehmen(ich.org, gespraech_id, ich.mitglied.id, rumpf.text, uhr())
        ergebnis = antwort(ich, gespraech)  # so, wie es jetzt wartet, auch wenn `starten` sofort antwortet
        starten(_schritt(speicher, fuehrer, ich.org, gespraech.id, gespraech.wartet_seit, uhr))
        return ergebnis

    @app.post("/v1/gespraeche/{gespraech_id}/uebernehmen", status_code=201)
    def uebernehmen(gespraech_id: str, rumpf: LeerRumpf, ich: Eingeordnet = Depends(angemeldet)):
        eigenes(ich, gespraech_id)
        projekt = speicher.gespraech_uebernehmen(ich.org, gespraech_id, ich.mitglied.id, uhr())
        return {"vorhaben_id": projekt.id}
