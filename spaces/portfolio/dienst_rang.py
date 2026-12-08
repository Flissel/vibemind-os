"""Die Rangfolge im Portfolio-Dienst: Rangfolge mit Auslastung lesen, Kapazitaet pflegen, Vorziehen.

`rang_wege` haengt die Wege an die App aus dienst.py (`app_bauen`). Es gelten dieselben Regeln
wie dort: erst das Ziel laden (404), dann das Recht (403), dann der Aufruf am Speicher. Ein
Vorhaben im Eingang, das jemand nicht sehen darf, ist fuer ihn unbekannt (404).

Die Rangfolge wird bei jedem Lesen gerechnet (rang.py) und nie gespeichert. In ihr stehen genau
die Projekte in `angenommen` und `laeuft`. Kein Rumpf nimmt Rang, Prozent oder Empfehlung an.
Vorziehen und das Entfernen der Marke darf nur die Geschaeftsfuehrung, nie wer eingereicht hat,
immer mit Grund; den Grund sieht jedes Mitglied. Entfernen loescht nichts: der Datensatz haelt
fest, wer die Marke wann und warum entfernt hat.

Die Last kommt aus den Aufwandsangaben der Einreichung (ohne Einreichung: keine), den Anteilen
und Paketen, ab dem laufenden Monat. Eine Kapazitaet, die niemand gepflegt hat, steht als
`kapazitaet: null`; hat die Zelle dann Last, ist sie `ungepflegt`.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime

from fastapi import Depends, FastAPI, Request

from spaces.portfolio import felder, rechte
from spaces.portfolio.dienst import (
    NICHT_GEFUNDEN,
    UNBEKANNT,
    Eingeordnet,
    _abteilung,
    _Fehler,
    _Rumpf,
    _zeit,
    abteilungen_von,
    erlaubt,
    klassen_fuer,
    mitglieder_von,
    sichtbares_projekt,
    verborgen,
)
from spaces.portfolio.dienst_eingang import (
    IN_DER_RANGFOLGE,
    RangDaten,
    _bewertung,
    _vorhaben_lesen,
    eingereicht_von,
    juengster_prozent,
    rang_daten,
)
from spaces.portfolio.felder import Klasse
from spaces.portfolio.kapazitaet import auslastung, monat_plus, monat_von
from spaces.portfolio.modell import Abteilung, Mitglied, Projekt, Vorziehen
from spaces.portfolio.rang import rangfolge
from spaces.portfolio.speicher import Doppelt, Speicher

SCHON_VORGEZOGEN = "Das Projekt ist schon vorgezogen."
MONATE = 12  # so weit reicht die Auslastung, ab dem laufenden Monat


# --- Ruempfe ----------------------------------------------------------------------------------
class GrundRumpf(_Rumpf):
    """Nur der Grund; ob er leer ist, prueft der Speicher (422)."""

    grund: str


class KapazitaetRumpf(_Rumpf):
    """Ganze Personentage; Monat und Bereich (0 bis 2000) prueft der Speicher (422)."""

    abteilung_id: str
    monat: str
    tage: int


# --- Die gerechnete Rangfolge -----------------------------------------------------------------
@dataclass(frozen=True)
class Rangfolge:
    """Die Rangfolge einer Organisation ab `ab_monat`, gerechnet aus `daten`; nie gespeichert."""

    ab_monat: str
    daten: RangDaten
    reihe: tuple[str, ...]  # Projekt-Kennungen, bestes zuerst
    plaetze: dict[str, int]  # Projekt-Kennung -> Rang ab 1
    prozent: dict[str, int | None]  # Projekt-Kennung -> Prozent der juengsten Bewertung


def rang_rechnen(speicher: Speicher, org: str, heute: date) -> Rangfolge:
    """Kandidaten, Lasten und Marken einmal lesen, die Reihenfolge einmal rechnen."""
    ab_monat = monat_von(heute)
    daten = rang_daten(speicher, org, ab_monat)
    reihe = rangfolge(daten.kandidaten)
    return Rangfolge(ab_monat, daten, reihe, {pid: i for i, pid in enumerate(reihe, start=1)},
                     {k.projekt_id: k.prozent for k in daten.kandidaten})


def _marke(vorziehen: Vorziehen | None, namen: dict[str, str]) -> dict | None:
    if vorziehen is None:
        return None
    return {"von": namen.get(vorziehen.gesetzt_von_id, UNBEKANNT), "am": _zeit(vorziehen.gesetzt_am),
            "grund": vorziehen.grund}


def _ueberstimmt(speicher: Speicher, org: str, projekt_id: str, namen: dict[str, str]) -> dict | None:
    """Die juengste Annahme gegen die Bewertung, mit Person, Zeit und Begruendung; sonst None."""
    e = next((e for e in speicher.entscheidungen(org, projekt_id) if e.art == "angenommen" and e.ueberstimmt), None)
    if e is None:
        return None
    return {"von": namen.get(e.von_id, UNBEKANNT), "am": _zeit(e.zeit), "grund": e.begruendung}


def rang_felder(speicher: Speicher, org: str, r: Rangfolge, projekt_id: str, namen: dict[str, str]) -> dict:
    """Was jedes Projekt in den Antworten der Stufe 1 dazu traegt: Bewertung, Rang und Marken."""
    in_der_rangfolge = projekt_id in r.prozent
    return {
        "prozent_bewertung": (r.prozent[projekt_id] if in_der_rangfolge
                              else juengster_prozent(speicher, org, projekt_id)),
        "rang": r.plaetze.get(projekt_id),  # None ausserhalb der Rangfolge
        "vorgezogen": _marke(r.daten.marken.get(projekt_id), namen),
        "ueberstimmt": _ueberstimmt(speicher, org, projekt_id, namen),
    }


def herkunft_felder(speicher: Speicher, org: str, projekt: Projekt, mitglieder: dict[str, Mitglied],
                    abteilungen: dict[str, Abteilung], klassen: frozenset[Klasse]) -> dict:
    """Wer eingereicht hat, wer profitiert, und die juengste Bewertung mit Sichten (oder None); nur `klassen`."""
    v = _vorhaben_lesen(speicher, org, projekt)  # None: angelegt vor dem Eingang, ohne Einreichung
    letzte = v.letzte if v is not None else None
    bewertung = (felder.zeigen("bewertung", _bewertung(letzte, v.stand_jetzt, mit_sichten=True), klassen)
                 if v is not None and letzte else None)
    return felder.zeigen("herkunft", {
        "eingereicht_von": eingereicht_von(projekt, mitglieder, abteilungen),
        "profiteure": v.einreichung.angaben.profiteure if v is not None else "",
        "bewertung": bewertung,
    }, klassen)


def _zeile(speicher: Speicher, ich: Eingeordnet, r: Rangfolge, projekt: Projekt,
           mitglieder: dict[str, Mitglied], abteilungen: dict[str, Abteilung]) -> dict:
    """Die Zeile eines Projekts, nur mit den Feldern, die `ich` bei diesem Projekt sieht."""
    namen = {m.id: m.name for m in mitglieder.values()}
    rang = rang_felder(speicher, ich.org, r, projekt.id, namen)
    einreichung = speicher.einreichung(ich.org, projekt.id)
    return felder.zeigen("rang", {
        "rang": rang["rang"],
        "id": projekt.id,
        "name": projekt.name,
        "stand": projekt.stand,
        "prozent": rang["prozent_bewertung"],
        "eingereicht_von": eingereicht_von(projekt, mitglieder, abteilungen),
        "profiteure": einreichung.angaben.profiteure if einreichung is not None else "",
        "vorgezogen": rang["vorgezogen"],
        "ueberstimmt": rang["ueberstimmt"],
        "darf_vorziehen": projekt.stand in IN_DER_RANGFOLGE and rechte.darf_ueberstimmen(ich.mitglied, projekt),
    }, klassen_fuer(speicher, ich, projekt))


def _auslastung(speicher: Speicher, ich: Eingeordnet, r: Rangfolge, monate: list[str],
                abteilungen: dict[str, Abteilung]) -> list[dict]:
    """Je Abteilung (nach Name) die Monate mit Kapazitaet und Last aller Projekte der Rangfolge."""
    geordnet = sorted(abteilungen.values(), key=lambda a: (a.name, a.id))
    zellen = auslastung(r.daten.lasten, speicher.kapazitaeten(ich.org), [a.id for a in geordnet], monate)
    je_abteilung: dict[str, list[dict]] = {}
    for z in zellen:
        je_abteilung.setdefault(z.abteilung_id, []).append(
            {"monat": z.monat, "kapazitaet": z.kapazitaet, "last": z.last,
             "ueberbucht": z.ueberbucht, "ungepflegt": z.ungepflegt})
    return [{"abteilung": {"id": a.id, "name": a.name},
             "darf_pflegen": rechte.darf_kapazitaet_pflegen(ich.mitglied, a.id),
             "monate": je_abteilung.get(a.id, [])} for a in geordnet]


# --- Die Wege ---------------------------------------------------------------------------------
def rang_wege(app: FastAPI, speicher: Speicher, angemeldet: Callable[[Request], Eingeordnet],
              uhr: Callable[[], datetime]) -> None:
    """Haengt die Wege der Rangfolge an `app`. Die Fehlerbehandlung kommt von dienst.app_bauen."""

    def zeile_fuer(ich: Eingeordnet, projekt_id: str) -> dict:
        """Die Zeile eines Projekts aus einer frisch gerechneten Rangfolge (Rang None ausserhalb)."""
        projekt = sichtbares_projekt(speicher, ich, projekt_id)
        r = rang_rechnen(speicher, ich.org, uhr().date())
        return _zeile(speicher, ich, r, projekt, mitglieder_von(speicher, ich), abteilungen_von(speicher, ich))

    # --- Lesen ------------------------------------------------------------------------------
    @app.get("/v1/rangfolge")
    def rangfolge_lesen(ich: Eingeordnet = Depends(angemeldet)):
        r = rang_rechnen(speicher, ich.org, uhr().date())
        mitglieder, abteilungen = mitglieder_von(speicher, ich), abteilungen_von(speicher, ich)
        monate = [monat_plus(r.ab_monat, i) for i in range(MONATE)]
        return {"monate": monate,
                "projekte": [_zeile(speicher, ich, r, r.daten.projekte[pid], mitglieder, abteilungen)
                             for pid in r.reihe if not verborgen(ich.mitglied, r.daten.projekte[pid])],
                "auslastung": _auslastung(speicher, ich, r, monate, abteilungen)}

    # --- Schreiben: Ziel laden (404), Recht pruefen (403), dann der Speicher ------------------
    @app.put("/v1/kapazitaet")
    def kapazitaet_setzen(rumpf: KapazitaetRumpf, ich: Eingeordnet = Depends(angemeldet)):
        abteilungen = abteilungen_von(speicher, ich)
        if rumpf.abteilung_id not in abteilungen:  # unbekannt oder aus einer anderen Organisation
            raise _Fehler(404, NICHT_GEFUNDEN)
        erlaubt(rechte.darf_kapazitaet_pflegen(ich.mitglied, rumpf.abteilung_id))
        neu = speicher.kapazitaet_setzen(ich.org, rumpf.abteilung_id, rumpf.monat, rumpf.tage,
                                         ich.mitglied.id, uhr())
        return {"abteilung": _abteilung(abteilungen, neu.abteilung_id), "monat": neu.monat, "tage": neu.tage}

    @app.post("/v1/projekte/{projekt_id}/vorziehen")
    def vorziehen(projekt_id: str, rumpf: GrundRumpf, ich: Eingeordnet = Depends(angemeldet)):
        projekt = sichtbares_projekt(speicher, ich, projekt_id)
        erlaubt(rechte.darf_ueberstimmen(ich.mitglied, projekt))
        try:
            speicher.vorziehen_setzen(ich.org, projekt.id, rumpf.grund, ich.mitglied.id, uhr())
        except Doppelt:
            raise _Fehler(409, SCHON_VORGEZOGEN) from None
        return zeile_fuer(ich, projekt.id)

    @app.post("/v1/projekte/{projekt_id}/vorziehen/entfernen")
    def vorziehen_entfernen(projekt_id: str, rumpf: GrundRumpf, ich: Eingeordnet = Depends(angemeldet)):
        projekt = sichtbares_projekt(speicher, ich, projekt_id)
        erlaubt(rechte.darf_ueberstimmen(ich.mitglied, projekt))
        speicher.vorziehen_entfernen(ich.org, projekt.id, rumpf.grund, ich.mitglied.id, uhr())
        return zeile_fuer(ich, projekt.id)
