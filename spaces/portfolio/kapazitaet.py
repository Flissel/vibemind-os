"""Last je Abteilung und Monat gegen die gepflegte Kapazitaet. Ohne Ein- und Ausgabe.

Monate sind Texte `JJJJ-MM` und ordnen sich im Textvergleich richtig. Gerechnet wird nur in
ganzen Personentagen. Eine Kapazitaet, die niemand gepflegt hat, ist None ("nicht gepflegt")
und gilt nie als frei. Der laufende Monat wird immer hereingegeben (`ab_monat`), nie gelesen.
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date

from spaces.portfolio.eingang import AufwandsAngabe
from spaces.portfolio.modell import Anteil, Arbeitspaket, Kapazitaet

MONATE_MAX = 1200  # die Jahre 2000 bis 2099

@dataclass(frozen=True)
class Last:
    """Personentage, die ein Projekt eine Abteilung in einem Monat kostet."""

    projekt_id: str
    abteilung_id: str
    monat: str
    tage: int


@dataclass(frozen=True)
class Zelle:
    """Kapazitaet und Last aller Projekte einer Abteilung in einem Monat."""

    abteilung_id: str
    monat: str
    kapazitaet: int | None  # None: nicht gepflegt
    last: int

    @property
    def ueberbucht(self) -> bool:
        return self.kapazitaet is not None and self.last > self.kapazitaet

    @property
    def ungepflegt(self) -> bool:
        return self.kapazitaet is None and self.last > 0


def monat_von(tag: date) -> str:
    return f"{tag.year:04d}-{tag.month:02d}"


def monat_plus(monat: str, n: int) -> str:
    """Der Monat `n` Monate nach `monat` (bei negativem `n` davor)."""
    jahr, mon = int(monat[:4]), int(monat[5:7])
    jahr_dazu, mon_null = divmod(mon - 1 + n, 12)
    return f"{jahr + jahr_dazu:04d}-{mon_null + 1:02d}"


def _nummer(monat: str) -> int:
    return int(monat[:4]) * 12 + int(monat[5:7]) - 1


def monate(start: str, ende: str) -> tuple[str, ...]:
    """Alle Monate von `start` bis `ende`, beide eingeschlossen; liegt das Ende vor dem Start: ().

    Mehr als `MONATE_MAX` Monate sind ein Programmfehler (`ValueError`): gueltige Monate liegen
    in den Jahren 2000 bis 2099 (modell.monat_gueltig), also nie weiter auseinander.
    """
    anzahl = _nummer(ende) - _nummer(start) + 1
    if anzahl > MONATE_MAX:
        raise ValueError(f"Mehr als {MONATE_MAX} Monate von {start} bis {ende}")
    return tuple(monat_plus(start, i) for i in range(max(anzahl, 0)))


def verteilen(tage: int, monate: Sequence[str]) -> tuple[tuple[str, int], ...]:
    """Tage gleichmaessig auf die Monate; der Rest geht auf die fruehesten Monate."""
    if tage <= 0 or not monate:
        return ()
    je_monat, rest = divmod(tage, len(monate))
    return tuple((monat, je_monat + (1 if i < rest else 0)) for i, monat in enumerate(monate))


def _restzeitraum(start: str, ende: str, ab_monat: str) -> tuple[str, ...]:
    # Was vor `ab_monat` lag, ist vorbei; liegt das Ende davor, steht alles im laufenden Monat.
    if ende < ab_monat:
        return (ab_monat,)
    return monate(max(start, ab_monat), ende)


def projekt_last(projekt_id: str, aufwaende: Sequence[AufwandsAngabe], anteile: Sequence[Anteil],
                 pakete: Sequence[Arbeitspaket], ab_monat: str) -> tuple[Last, ...]:
    """Die Last eines Projekts ab `ab_monat`, Abteilung fuer Abteilung, Monat fuer Monat.

    Hat eine Abteilung einen Anteil mit Arbeitspaketen, zaehlt der Aufwand der nicht erledigten
    Pakete im Zeitraum des Anteils. Sonst zaehlt ihre Aufwandsangabe aus der Einreichung. Ohne
    beides traegt die Abteilung keine Last. Monate ohne Tage erscheinen nicht.
    """
    pakete_je_anteil: dict[str, list[Arbeitspaket]] = {}
    for paket in pakete:
        pakete_je_anteil.setdefault(paket.anteil_id, []).append(paket)
    anteil_je_abteilung = {a.abteilung_id: a for a in anteile if a.projekt_id == projekt_id}
    schaetzung_je_abteilung = {a.abteilung_id: a for a in aufwaende}
    # Reihenfolge: erst die Abteilungen der Aufwandsangaben, dann die nur mit Anteil.
    abteilungen = list(dict.fromkeys([*schaetzung_je_abteilung, *anteil_je_abteilung]))

    lasten: list[Last] = []
    for abteilung_id in abteilungen:
        anteil = anteil_je_abteilung.get(abteilung_id)
        geplant = pakete_je_anteil.get(anteil.id, []) if anteil is not None else []
        schaetzung = schaetzung_je_abteilung.get(abteilung_id)
        if anteil is not None and geplant:
            tage = sum(p.aufwand_pt for p in geplant if p.stand != "erledigt")
            start, ende = anteil.start_monat, anteil.end_monat
        elif schaetzung is not None:
            tage = schaetzung.aufwand_pt
            start, ende = schaetzung.start_monat, schaetzung.end_monat
        else:
            continue
        lasten.extend(Last(projekt_id, abteilung_id, monat, t)
                      for monat, t in verteilen(tage, _restzeitraum(start, ende, ab_monat)) if t > 0)
    return tuple(lasten)


def auslastung(lasten: Iterable[Last], kapazitaeten: Iterable[Kapazitaet],
               abteilung_ids: Sequence[str], monate: Sequence[str]) -> tuple[Zelle, ...]:
    """Je Abteilung und Monat die Last aller Projekte und die Kapazitaet, Abteilung fuer Abteilung.

    Last ausserhalb der genannten Abteilungen und Monate bleibt unbeachtet.
    """
    last_je_zelle: dict[tuple[str, str], int] = {}
    for last in lasten:
        ort = (last.abteilung_id, last.monat)
        last_je_zelle[ort] = last_je_zelle.get(ort, 0) + last.tage
    kapazitaet_je_zelle = {(k.abteilung_id, k.monat): k.tage for k in kapazitaeten}
    return tuple(
        Zelle(abteilung_id, monat, kapazitaet_je_zelle.get((abteilung_id, monat)),
              last_je_zelle.get((abteilung_id, monat), 0))
        for abteilung_id in abteilung_ids for monat in monate
    )
