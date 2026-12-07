"""Die Verwaltung im Portfolio-Dienst: die Organisation pflegen, ihren Verlauf und das Protokoll lesen.

`verwaltung_wege` haengt die Wege an die App aus dienst.py (`app_bauen`). Es gelten dieselben Regeln
wie dort: erst das Ziel laden (404, eine Kennung aus einer anderen Organisation ist unbekannt), dann das
Recht (403), dann der Aufruf am Speicher.

Abteilungen anlegen und umbenennen, Ziele anlegen und beenden darf nur die Geschaeftsfuehrung
(`rechte.darf_organisation_pflegen`); jede Aenderung steht im Verlauf der Organisation, den auch nur sie
liest. Die Ziele liest jedes Mitglied, beendete mit `beendet: true`. Das Protokoll der Zugriffe auf
vertrauliche Felder (`GET /v1/zugriffe`) liest nur die Geschaeftsfuehrung.

Neue Personen ordnet nur die Geschaeftsfuehrung ein (`rechte.darf_einordnen`): Sie sieht die Anwaerter
(`GET /v1/anwaerter`), ordnet sie mit Abteilung und Stufe ein oder lehnt sie mit Grund ab, und sie aendert die
Einordnung eines Mitglieds. Die letzte Geschaeftsfuehrung kann sich nicht herabstufen (409). `GET /v1/mitglieder`
liest jedes Mitglied; die Zugangskennung darin sieht nur die Geschaeftsfuehrung (`felder.klassen_mitglieder`).

Abteilungen, Ziele und der Verlauf der Organisation sind keine Projektdaten. Wo eine Antwort doch etwas
aus einem Projekt nennt (der Name im Protokoll der Zugriffe), geht es ueber `felder.zeigen`.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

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
    namen_von,
)
from spaces.portfolio.felder import Klasse
from spaces.portfolio.modell import Abteilung, Anwaerter, Mitglied, Stufe, Ziel
from spaces.portfolio.speicher import Doppelt, Gesperrt, Speicher

ABTEILUNG_SCHON_DA = "Eine Abteilung mit diesem Namen gibt es schon."
ZIEL_SCHON_BEENDET = "Dieses Ziel ist schon beendet."
LETZTE_GESCHAEFTSFUEHRUNG = ("Die letzte Geschäftsführung kann sich nicht herabstufen. "
                             "Ordne erst eine zweite Geschäftsführung ein.")
KENNUNG_SCHON_MITGLIED = "Diese Anmeldung gehört schon zu einem Mitglied."
ANWAERTER = "Anwärter"  # Urheber im Verlauf der Organisation, wenn sich jemand gemeldet hat (kein Mitglied)


# --- Ruempfe ----------------------------------------------------------------------------------
class NameRumpf(_Rumpf):
    """Der Name einer Abteilung; Grenzen und Doppel prueft der Speicher (422, 409)."""

    name: str


class ZielRumpf(_Rumpf):
    """Der Text eines Ziels; die Grenzen prueft der Speicher (422)."""

    text: str


class BeendenRumpf(_Rumpf):
    """Warum ein Ziel endet; die Grenzen prueft der Speicher (422)."""

    grund: str


class EinordnungRumpf(_Rumpf):
    """Abteilung und Stufe; eine unbekannte Abteilung ist 404, eine unbekannte Stufe 422."""

    abteilung_id: str
    stufe: Stufe


class AblehnenRumpf(_Rumpf):
    """Warum ein Anwaerter abgelehnt wird; die Grenzen prueft der Speicher (422)."""

    grund: str


# --- Antworten bauen --------------------------------------------------------------------------
def _abteilung_antwort(abteilung: Abteilung) -> dict:
    return {"id": abteilung.id, "name": abteilung.name}


def mitglied_antwort(m: Mitglied, abteilungen: dict[str, Abteilung], klassen: frozenset[Klasse]) -> dict:
    """Ein Mitglied, wie `GET /v1/mitglieder` es zeigt; die Zugangskennung nur mit `intern`."""
    return felder.zeigen("mitglied", {"id": m.id, "name": m.name, "stufe": m.stufe,
                                      "abteilung": _abteilung(abteilungen, m.abteilung_id),
                                      "zugang_kennung": m.zugang_kennung}, klassen)


def _anwaerter_antwort(a: Anwaerter) -> dict:
    return {"id": a.id, "name": a.name, "zugang_kennung": a.kennung, "gemeldet_am": _zeit(a.gemeldet_am)}


def ziel_antwort(ziel: Ziel) -> dict:
    """Ein Ziel mit `beendet` und `beendet_am`, wie `GET /v1/ziele` es zeigt."""
    return {"id": ziel.id, "text": ziel.text, "beendet": ziel.beendet_am is not None,
            "beendet_am": _zeit(ziel.beendet_am)}


# --- Die Wege ---------------------------------------------------------------------------------
def verwaltung_wege(app: FastAPI, speicher: Speicher, angemeldet: Callable[[Request], Eingeordnet],
                    uhr: Callable[[], datetime]) -> None:
    """Haengt die Wege der Verwaltung an `app`. Die Fehlerbehandlung kommt von dienst.app_bauen."""

    def abteilung_laden(ich: Eingeordnet, abteilung_id: str) -> Abteilung:
        abteilung = next((a for a in speicher.abteilungen(ich.org) if a.id == abteilung_id), None)
        if abteilung is None:
            raise _Fehler(404, NICHT_GEFUNDEN)
        return abteilung

    def ziel_laden(ich: Eingeordnet, ziel_id: str) -> Ziel:
        ziel = next((z for z in speicher.ziele(ich.org) if z.id == ziel_id), None)
        if ziel is None:
            raise _Fehler(404, NICHT_GEFUNDEN)
        return ziel

    def anwaerter_laden(ich: Eingeordnet, anwaerter_id: str) -> Anwaerter:
        anwaerter = next((a for a in speicher.anwaerter(ich.org) if a.id == anwaerter_id), None)
        if anwaerter is None:
            raise _Fehler(404, NICHT_GEFUNDEN)
        return anwaerter

    def mitglied_laden(ich: Eingeordnet, mitglied_id: str) -> Mitglied:
        mitglied = speicher.mitglied(ich.org, mitglied_id)
        if mitglied is None:
            raise _Fehler(404, NICHT_GEFUNDEN)
        return mitglied

    def mitglied_zeigen(ich: Eingeordnet, m: Mitglied) -> dict:
        return mitglied_antwort(m, abteilungen_von(speicher, ich), felder.klassen_mitglieder(ich.mitglied))

    def ohne_doppel(schreiben: Callable[[], Abteilung]) -> Abteilung:
        try:
            return schreiben()
        except Doppelt:
            raise _Fehler(409, ABTEILUNG_SCHON_DA) from None

    # --- Lesen ------------------------------------------------------------------------------
    @app.get("/v1/mitglieder")
    def mitglieder_lesen(ich: Eingeordnet = Depends(angemeldet)):
        """Alle Mitglieder mit Name, Abteilung und Stufe; die Zugangskennung nur fuer die Geschaeftsfuehrung."""
        abteilungen, klassen = abteilungen_von(speicher, ich), felder.klassen_mitglieder(ich.mitglied)
        return [mitglied_antwort(m, abteilungen, klassen) for m in speicher.mitglieder(ich.org)]

    @app.get("/v1/anwaerter")
    def anwaerter_lesen(ich: Eingeordnet = Depends(angemeldet)):
        """Wer auf die Einordnung wartet, in der Reihenfolge der Meldung; nur die Geschaeftsfuehrung."""
        erlaubt(rechte.darf_einordnen(ich.mitglied))
        return [_anwaerter_antwort(a) for a in speicher.anwaerter(ich.org)]

    @app.get("/v1/ziele")
    def ziele_lesen(ich: Eingeordnet = Depends(angemeldet)):
        return [ziel_antwort(z) for z in speicher.ziele(ich.org)]

    @app.get("/v1/verwaltung/verlauf")
    def verwaltung_verlauf_lesen(ich: Eingeordnet = Depends(angemeldet)):
        """Der Verlauf der Organisation, neuester Eintrag zuerst; nur die Geschaeftsfuehrung."""
        erlaubt(rechte.darf_organisation_pflegen(ich.mitglied))
        namen = namen_von(speicher, ich)
        return [{"zeit": _zeit(e.zeit),
                 "urheber": ({"id": e.urheber_id, "name": namen.get(e.urheber_id, UNBEKANNT)} if e.urheber_id
                             else {"id": None, "name": ANWAERTER}),
                 "art": e.art, "alt": e.alt, "neu": e.neu}
                for e in speicher.org_verlauf(ich.org)]

    @app.get("/v1/zugriffe")
    def zugriffe_lesen(ich: Eingeordnet = Depends(angemeldet)):
        """Das Protokoll der Zugriffe auf vertrauliche Felder, neuester zuerst; nur die Geschaeftsfuehrung.

        Es nennt das Feld, nie seinen Wert. Die Namen der Projekte gehen wie jede Projektangabe ueber
        `felder.zeigen`, mit den Klassen der lesenden Person.
        """
        erlaubt(rechte.darf_zugriffe_sehen(ich.mitglied))
        namen = namen_von(speicher, ich)
        projekte: dict[str, dict] = {}
        eintraege = []
        for z in speicher.zugriffe(ich.org):
            if z.projekt_id not in projekte:
                projekt = speicher.projekt(ich.org, z.projekt_id)
                projekte[z.projekt_id] = ({"id": z.projekt_id, "name": UNBEKANNT} if projekt is None else
                                          felder.zeigen("projekt", {"id": projekt.id, "name": projekt.name},
                                                        klassen_fuer(speicher, ich, projekt)))
            eintraege.append({"zeit": _zeit(z.zeit), "wer": {"id": z.mitglied_id,
                                                             "name": namen.get(z.mitglied_id, UNBEKANNT)},
                              "projekt": projekte[z.projekt_id], "feld": z.feld, "weg": z.weg})
        return eintraege

    # --- Schreiben: Ziel laden (404), Recht pruefen (403), dann der Speicher ------------------
    @app.post("/v1/abteilungen", status_code=201)
    def abteilung_anlegen(rumpf: NameRumpf, ich: Eingeordnet = Depends(angemeldet)):
        erlaubt(rechte.darf_organisation_pflegen(ich.mitglied))
        neu = ohne_doppel(lambda: speicher.abteilung_anlegen(ich.org, rumpf.name, ich.mitglied.id, uhr()))
        return _abteilung_antwort(neu)

    @app.post("/v1/abteilungen/{abteilung_id}/name")
    def abteilung_umbenennen(abteilung_id: str, rumpf: NameRumpf, ich: Eingeordnet = Depends(angemeldet)):
        abteilung = abteilung_laden(ich, abteilung_id)
        erlaubt(rechte.darf_organisation_pflegen(ich.mitglied))
        neu = ohne_doppel(lambda: speicher.abteilung_umbenennen(ich.org, abteilung.id, rumpf.name,
                                                                ich.mitglied.id, uhr()))
        return _abteilung_antwort(neu)

    @app.post("/v1/ziele", status_code=201)
    def ziel_anlegen(rumpf: ZielRumpf, ich: Eingeordnet = Depends(angemeldet)):
        erlaubt(rechte.darf_organisation_pflegen(ich.mitglied))
        return ziel_antwort(speicher.ziel_anlegen(ich.org, rumpf.text, ich.mitglied.id, uhr()))

    @app.post("/v1/ziele/{ziel_id}/beenden")
    def ziel_beenden(ziel_id: str, rumpf: BeendenRumpf, ich: Eingeordnet = Depends(angemeldet)):
        ziel = ziel_laden(ich, ziel_id)
        erlaubt(rechte.darf_organisation_pflegen(ich.mitglied))
        try:
            neu = speicher.ziel_beenden(ich.org, ziel.id, rumpf.grund, ich.mitglied.id, uhr())
        except Gesperrt as f:
            if f.grund != "schon_beendet":
                raise
            raise _Fehler(409, ZIEL_SCHON_BEENDET) from None
        return ziel_antwort(neu)

    @app.post("/v1/anwaerter/{anwaerter_id}/einordnen")
    def anwaerter_einordnen(anwaerter_id: str, rumpf: EinordnungRumpf, ich: Eingeordnet = Depends(angemeldet)):
        anwaerter = anwaerter_laden(ich, anwaerter_id)
        erlaubt(rechte.darf_einordnen(ich.mitglied))
        try:
            neu = speicher.einordnen(ich.org, anwaerter.id, rumpf.abteilung_id, rumpf.stufe, ich.mitglied.id, uhr())
        except Doppelt:
            raise _Fehler(409, KENNUNG_SCHON_MITGLIED) from None
        return mitglied_zeigen(ich, neu)

    @app.post("/v1/anwaerter/{anwaerter_id}/ablehnen")
    def anwaerter_ablehnen(anwaerter_id: str, rumpf: AblehnenRumpf, ich: Eingeordnet = Depends(angemeldet)):
        anwaerter = anwaerter_laden(ich, anwaerter_id)
        erlaubt(rechte.darf_einordnen(ich.mitglied))
        speicher.anwaerter_ablehnen(ich.org, anwaerter.id, rumpf.grund, ich.mitglied.id, uhr())
        return {"id": anwaerter.id, "name": anwaerter.name, "abgelehnt": True}

    @app.post("/v1/mitglieder/{mitglied_id}/einordnung")
    def einordnung_aendern(mitglied_id: str, rumpf: EinordnungRumpf, ich: Eingeordnet = Depends(angemeldet)):
        mitglied = mitglied_laden(ich, mitglied_id)
        erlaubt(rechte.darf_einordnen(ich.mitglied))
        try:
            neu = speicher.einordnung_aendern(ich.org, mitglied.id, rumpf.abteilung_id, rumpf.stufe,
                                              ich.mitglied.id, uhr())
        except Gesperrt as f:
            if f.grund != "letzte_geschaeftsfuehrung":
                raise
            raise _Fehler(409, LETZTE_GESCHAEFTSFUEHRUNG) from None
        return mitglied_zeigen(ich, neu)
