"""Ablage des Portfolios: Protokoll `Speicher` und `SpeicherImGedaechtnis`.

Jeder Aufruf traegt die Organisation als ersten Parameter. Eine Kennung aus einer anderen
Organisation verhaelt sich genau wie eine unbekannte: Lesen liefert `None` oder eine leere
Liste, Schreiben wirft `NichtGefunden` und aendert nichts.

Der Speicher prueft Daten, aber keine Rechte (das tut der Dienst mit rechte.py). Fortschritt
wird nirgends abgelegt, er wird aus den Arbeitspaketen gerechnet (fortschritt.py).

Der Verlauf wird nur angehaengt: Jeder der vier schreibenden Aufrufe haengt selbst genau einen
Eintrag an, kein Aufruf aendert oder loescht einen. Projekte, Anteile und Arbeitspakete lassen
sich in dieser Stufe nicht loeschen. Ein Aufruf, der nichts aendert (derselbe Stand oder derselbe
Aufwand noch einmal), haengt nichts an und laesst den ersten Eintrag stehen.
"""
from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from typing import Protocol, get_args

from spaces.portfolio.modell import (
    Abteilung,
    Anteil,
    Arbeitspaket,
    Art,
    Mitglied,
    PaketStand,
    Projekt,
    ProjektStand,
    Stufe,
    Vertragsstand,
    VerlaufsEintrag,
    aufwand_gueltig,
    monat_gueltig,
)

_TITEL_MAX = 200
_PAKET_STAENDE = get_args(PaketStand)


class NichtGefunden(LookupError):
    """Eine Kennung ist in dieser Organisation unbekannt."""


class Doppelt(ValueError):
    """Die Abteilung hat an diesem Projekt schon einen Anteil."""


class Ungueltig(ValueError):
    """Ein Wert besteht die Pruefung nicht (Monat, Titel, Aufwand, Stand)."""


class Speicher(Protocol):
    def abteilungen(self, org: str) -> list[Abteilung]: ...
    def mitglieder(self, org: str) -> list[Mitglied]: ...
    def mitglied(self, org: str, mitglied_id: str) -> Mitglied | None: ...
    def projekt(self, org: str, projekt_id: str) -> Projekt | None: ...
    def projekte_der_abteilung(self, org: str, abteilung_id: str) -> list[Projekt]: ...
    def anteile(self, org: str, projekt_id: str) -> list[Anteil]: ...
    def anteil(self, org: str, anteil_id: str) -> Anteil | None: ...
    def pakete(self, org: str, projekt_id: str) -> list[Arbeitspaket]: ...
    def paket(self, org: str, paket_id: str) -> Arbeitspaket | None: ...
    def verlauf(self, org: str, projekt_id: str) -> list[VerlaufsEintrag]: ...
    def anteil_anlegen(self, org: str, projekt_id: str, abteilung_id: str, start_monat: str, end_monat: str,
                       urheber_id: str, jetzt: datetime) -> Anteil: ...
    def paket_anlegen(self, org: str, anteil_id: str, titel: str, aufwand_pt: int,
                      urheber_id: str, jetzt: datetime) -> Arbeitspaket: ...
    def paket_stand_setzen(self, org: str, paket_id: str, stand: PaketStand,
                           urheber_id: str, jetzt: datetime) -> Arbeitspaket: ...
    def paket_aufwand_setzen(self, org: str, paket_id: str, aufwand_pt: int,
                             urheber_id: str, jetzt: datetime) -> Arbeitspaket: ...


@dataclass
class _Bestand:
    """Alles einer Organisation. Dicts behalten die Reihenfolge des Anlegens."""

    abteilungen: dict[str, Abteilung] = field(default_factory=dict)
    mitglieder: dict[str, Mitglied] = field(default_factory=dict)
    projekte: dict[str, Projekt] = field(default_factory=dict)
    anteile: dict[str, Anteil] = field(default_factory=dict)
    pakete: dict[str, Arbeitspaket] = field(default_factory=dict)
    verlauf: list[VerlaufsEintrag] = field(default_factory=list)  # aeltester zuerst


def _kennung() -> str:
    return uuid.uuid4().hex


def _gefunden(werte: dict, kennung: str):
    try:
        return werte[kennung]
    except (KeyError, TypeError):
        raise NichtGefunden(kennung) from None


class SpeicherImGedaechtnis:
    """`Speicher` im Arbeitsspeicher. Ein Schloss haelt jeden Aufruf fuer sich."""

    def __init__(self) -> None:
        self._orgs: dict[str, _Bestand] = {}
        self._schloss = threading.Lock()

    def _bestand(self, org: str) -> _Bestand:
        # Lesen legt keine Organisation an; ein leerer Bestand findet einfach nichts.
        return self._orgs.get(org) or _Bestand()

    def _anhaengen(self, b: _Bestand, projekt_id: str, urheber_id: str, jetzt: datetime,
                   art: str, alt: str, neu: str) -> None:
        b.verlauf.append(VerlaufsEintrag(id=_kennung(), projekt_id=projekt_id, zeit=jetzt,
                                         urheber_id=urheber_id, art=art, alt=alt, neu=neu))

    # --- Lesen ----------------------------------------------------------------------------
    def abteilungen(self, org: str) -> list[Abteilung]:
        with self._schloss:
            return sorted(self._bestand(org).abteilungen.values(), key=lambda a: a.name)

    def mitglieder(self, org: str) -> list[Mitglied]:
        with self._schloss:
            return sorted(self._bestand(org).mitglieder.values(), key=lambda m: m.name)

    def mitglied(self, org: str, mitglied_id: str) -> Mitglied | None:
        with self._schloss:
            return self._bestand(org).mitglieder.get(mitglied_id)

    def projekt(self, org: str, projekt_id: str) -> Projekt | None:
        with self._schloss:
            return self._bestand(org).projekte.get(projekt_id)

    def projekte_der_abteilung(self, org: str, abteilung_id: str) -> list[Projekt]:
        with self._schloss:
            b = self._bestand(org)
            ids = {a.projekt_id for a in b.anteile.values() if a.abteilung_id == abteilung_id}
            return sorted((b.projekte[i] for i in ids), key=lambda p: p.name)

    def anteile(self, org: str, projekt_id: str) -> list[Anteil]:
        with self._schloss:
            return [a for a in self._bestand(org).anteile.values() if a.projekt_id == projekt_id]

    def anteil(self, org: str, anteil_id: str) -> Anteil | None:
        with self._schloss:
            return self._bestand(org).anteile.get(anteil_id)

    def pakete(self, org: str, projekt_id: str) -> list[Arbeitspaket]:
        with self._schloss:
            b = self._bestand(org)
            return [p for p in b.pakete.values() if b.anteile[p.anteil_id].projekt_id == projekt_id]

    def paket(self, org: str, paket_id: str) -> Arbeitspaket | None:
        with self._schloss:
            return self._bestand(org).pakete.get(paket_id)

    def verlauf(self, org: str, projekt_id: str) -> list[VerlaufsEintrag]:
        with self._schloss:
            return [e for e in reversed(self._bestand(org).verlauf) if e.projekt_id == projekt_id]

    # --- Schreiben, mit Verlauf -----------------------------------------------------------
    def anteil_anlegen(self, org: str, projekt_id: str, abteilung_id: str, start_monat: str, end_monat: str,
                       urheber_id: str, jetzt: datetime) -> Anteil:
        with self._schloss:
            b = self._bestand(org)
            _gefunden(b.projekte, projekt_id)
            abteilung = _gefunden(b.abteilungen, abteilung_id)
            _gefunden(b.mitglieder, urheber_id)
            if not (isinstance(start_monat, str) and isinstance(end_monat, str)
                    and monat_gueltig(start_monat) and monat_gueltig(end_monat)):
                raise Ungueltig("Monat muss JJJJ-MM sein")
            if end_monat < start_monat:
                raise Ungueltig("Ende liegt vor dem Start")
            if any(a.projekt_id == projekt_id and a.abteilung_id == abteilung_id for a in b.anteile.values()):
                raise Doppelt(abteilung_id)
            anteil = Anteil(id=_kennung(), projekt_id=projekt_id, abteilung_id=abteilung_id,
                            start_monat=start_monat, end_monat=end_monat)
            b.anteile[anteil.id] = anteil
            self._anhaengen(b, projekt_id, urheber_id, jetzt, "anteil_angelegt", "", abteilung.name)
            return anteil

    def paket_anlegen(self, org: str, anteil_id: str, titel: str, aufwand_pt: int,
                      urheber_id: str, jetzt: datetime) -> Arbeitspaket:
        with self._schloss:
            b = self._bestand(org)
            anteil = _gefunden(b.anteile, anteil_id)
            _gefunden(b.mitglieder, urheber_id)
            titel = titel.strip() if isinstance(titel, str) else ""
            if not 1 <= len(titel) <= _TITEL_MAX:
                raise Ungueltig(f"Titel muss 1 bis {_TITEL_MAX} Zeichen haben")
            if not aufwand_gueltig(aufwand_pt):
                raise Ungueltig("Aufwand muss eine ganze Zahl von 1 bis 5000 Personentagen sein")
            paket = Arbeitspaket(id=_kennung(), anteil_id=anteil_id, titel=titel, aufwand_pt=aufwand_pt)
            b.pakete[paket.id] = paket
            self._anhaengen(b, anteil.projekt_id, urheber_id, jetzt, "paket_angelegt", "",
                            f"{titel} ({aufwand_pt} PT)")
            return paket

    def paket_stand_setzen(self, org: str, paket_id: str, stand: PaketStand,
                           urheber_id: str, jetzt: datetime) -> Arbeitspaket:
        with self._schloss:
            b = self._bestand(org)
            alt = _gefunden(b.pakete, paket_id)
            _gefunden(b.mitglieder, urheber_id)
            if stand not in _PAKET_STAENDE:
                raise Ungueltig(f"Stand muss einer von {', '.join(_PAKET_STAENDE)} sein")
            if stand == alt.stand:
                return alt  # doppelt geklickt: nichts aendern, wer zuerst kam, bleibt stehen
            if stand == "erledigt":
                neu = replace(alt, stand=stand, erledigt_von_id=urheber_id, erledigt_am=jetzt)
            else:
                neu = replace(alt, stand=stand, erledigt_von_id=None, erledigt_am=None)
            b.pakete[paket_id] = neu
            self._anhaengen(b, b.anteile[alt.anteil_id].projekt_id, urheber_id, jetzt, "paket_stand",
                            alt.stand, f"{alt.titel}: {stand}")
            return neu

    def paket_aufwand_setzen(self, org: str, paket_id: str, aufwand_pt: int,
                             urheber_id: str, jetzt: datetime) -> Arbeitspaket:
        with self._schloss:
            b = self._bestand(org)
            alt = _gefunden(b.pakete, paket_id)
            _gefunden(b.mitglieder, urheber_id)
            if not aufwand_gueltig(aufwand_pt):
                raise Ungueltig("Aufwand muss eine ganze Zahl von 1 bis 5000 Personentagen sein")
            if aufwand_pt == alt.aufwand_pt:
                return alt
            neu = replace(alt, aufwand_pt=aufwand_pt)
            b.pakete[paket_id] = neu
            self._anhaengen(b, b.anteile[alt.anteil_id].projekt_id, urheber_id, jetzt, "paket_aufwand",
                            str(alt.aufwand_pt), f"{alt.titel}: {aufwand_pt} PT")
            return neu

    # --- Nur zum Befuellen, ohne Verlauf --------------------------------------------------
    def abteilung_anlegen(self, org: str, name: str) -> Abteilung:
        with self._schloss:
            abteilung = Abteilung(id=_kennung(), name=name)
            self._orgs.setdefault(org, _Bestand()).abteilungen[abteilung.id] = abteilung
            return abteilung

    def mitglied_anlegen(self, org: str, name: str, abteilung_id: str, stufe: Stufe) -> Mitglied:
        with self._schloss:
            b = self._bestand(org)
            _gefunden(b.abteilungen, abteilung_id)
            mitglied = Mitglied(id=_kennung(), name=name, abteilung_id=abteilung_id, stufe=stufe)
            b.mitglieder[mitglied.id] = mitglied
            return mitglied

    def projekt_anlegen(self, org: str, name: str, art: Art, auftraggeber: str, projektleitung_id: str,
                        eingereicht_von_id: str, jetzt: datetime, stand: ProjektStand = "laeuft",
                        vertragsstand: Vertragsstand = "kein", termin: date | None = None) -> Projekt:
        with self._schloss:
            b = self._bestand(org)
            _gefunden(b.mitglieder, projektleitung_id)
            _gefunden(b.mitglieder, eingereicht_von_id)
            projekt = Projekt(id=_kennung(), name=name, stand=stand, art=art, auftraggeber=auftraggeber,
                              projektleitung_id=projektleitung_id, eingereicht_von_id=eingereicht_von_id,
                              eingereicht_am=jetzt, vertragsstand=vertragsstand, termin=termin)
            b.projekte[projekt.id] = projekt
            return projekt
