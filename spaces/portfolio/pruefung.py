"""Der Prueflauf: was ein Pruefer bekommt, was er liefern muss, und wie Speicher und Pruefer zusammenkommen.

Ein Pruefer bewertet ein Vorhaben nach dem Raster (raster.py). Er bekommt nur die `Unterlage`:
eine eingefrorene Abschrift der Angaben und der gueltigen Belege, ohne Kennung, ohne Namen
eines Mitglieds, ohne Verlauf und ohne Gespraech. Den Speicher bekommt er nie, also kann er
nichts aendern. Seine Antwort setzt `urteil_bereinigen` auf die festen Regeln zurueck
(Beleg-Regel, gerechnete Kriterien, Deckel: ein Urteil ohne Beleg seiner Sicht zaehlt hoechstens 3,
`bewertung.URTEIL_DECKEL`); Prozent und Empfehlung rechnet der Speicher.

Pruefer sind der `BeispielPruefer` der Vorfuehrung (beispiel.py, feste Regel, kein Modell) und der
`AboPruefer` (abo_pruefer.py), der ein Modell ueber den Abo-Anschluss fragt.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol

from spaces.portfolio.bewertung import Bewertung, SichtUrteil, urteil_bereinigen
from spaces.portfolio.kapazitaet import Last, monat_von, projekt_last
from spaces.portfolio.lauf import LaufErschoepft
from spaces.portfolio.modell import Anlass, Art, Pruefauftrag
from spaces.portfolio.rang import kapazitaet_punkte, zeitraum_punkte
from spaces.portfolio.raster import RASTER, RASTER_VERSION
from spaces.portfolio.speicher import NichtGefunden, Speicher

PRUEFER_GRUENDE = ("nicht_erreichbar", "budget", "antwort_unbrauchbar")
_UNBRAUCHBAR = "antwort_unbrauchbar"
_LAUFEND = ("angenommen", "laeuft")  # Projekte, deren Last schon gegen die Kapazitaet zaehlt
_ZIEL_GENANNT = 5
_VORFUEHRUNG = "vorfuehrung"  # Kennung des BeispielPruefers: feste Regel, kein Modell, bucht keinen Lauf


@dataclass(frozen=True)
class Unterlage:
    """Alles, was ein Pruefer ueber ein Vorhaben erfaehrt. Nur Texte, Zahlen und Tupel.

    `aufwaende`: (Abteilungsname, Personentage, Startmonat, Endmonat). `belege`: nur nicht
    zurueckgezogene, (Kurzzeichen, Sicht, Beschreibung, Verweis, gesehen). `genanntes_ziel` ist
    der Text des genannten Unternehmensziels, `ziele` sind die Texte aller Ziele der Organisation.
    `gerechnet` sind die drei gerechneten Kriterien in Raster-Reihenfolge.
    """

    name: str
    art: Art
    auftraggeber: str
    ziel: str
    nutzen: str
    profiteure: str
    abbruchkriterien: str
    folge_bei_verzug: str
    risiken: str
    wunschtermin: date | None
    einreichende_abteilung: str
    aufwaende: tuple[tuple[str, int, str, str], ...]
    belege: tuple[tuple[str, str, str, str, bool], ...]
    genanntes_ziel: str | None
    ziele: tuple[str, ...]
    laufende_projekte: tuple[str, ...]
    gerechnet: tuple[tuple[str, int], ...]
    raster_version: int


class Pruefer(Protocol):
    """Bewertet eine Unterlage nach dem Raster: je Sicht ein `SichtUrteil`, alle Sammlungen als Tupel."""

    kennung: str

    def bewerten(self, unterlage: Unterlage) -> Sequence[SichtUrteil]: ...


class PrueferFehler(Exception):
    """Der Pruefer konnte nicht bewerten. `grund` ist einer aus `PRUEFER_GRUENDE`."""

    def __init__(self, grund: str) -> None:
        super().__init__(grund)
        self.grund = grund


class PruefungGescheitert(Exception):
    """Der Prueflauf brachte keine Bewertung; der Pruefauftrag ist mit `grund` gescheitert."""

    def __init__(self, grund: str) -> None:
        super().__init__(grund)
        self.grund = grund


def last_von(speicher: Speicher, org: str, projekt_id: str, ab_monat: str) -> tuple[Last, ...]:
    """Die ganze Last eines Projekts ab `ab_monat`: Aufwandsangaben, Anteile und Pakete aus dem Speicher."""
    # Ein Projekt ohne Einreichung (angelegt vor dem Eingang) traegt nur die Last seiner Pakete.
    einreichung = speicher.einreichung(org, projekt_id)
    aufwaende = einreichung.angaben.aufwaende if einreichung is not None else ()
    return projekt_last(projekt_id, aufwaende, speicher.anteile(org, projekt_id),
                        speicher.pakete(org, projekt_id), ab_monat)


def unterlage_bauen(speicher: Speicher, org: str, projekt_id: str, heute: date) -> Unterlage:
    """Die Unterlage zu einem Vorhaben, mit den gerechneten Kriterien ab dem Monat von `heute`.

    Wirft `NichtGefunden`, wenn es das Projekt oder seine Einreichung in `org` nicht gibt.
    """
    projekt = speicher.projekt(org, projekt_id)
    einreichung = speicher.einreichung(org, projekt_id)
    if projekt is None or einreichung is None:
        raise NichtGefunden(projekt_id)
    angaben = einreichung.angaben
    abteilung_name = {a.id: a.name for a in speicher.abteilungen(org)}
    einreicher = speicher.mitglied(org, projekt.eingereicht_von_id)
    ziele = speicher.ziele(org)
    genanntes_ziel = next((z.text for z in ziele if z.id == angaben.ziel_id), None)
    laufende = [p for p in speicher.projekte(org) if p.stand in _LAUFEND and p.id != projekt_id]

    # Das Vorhaben zaehlt mit seinen Aufwandsangaben, die laufenden anderen mit ihrer ganzen Last.
    ab_monat = monat_von(heute)
    neu_lasten = projekt_last(projekt_id, angaben.aufwaende, (), (), ab_monat)
    andere_lasten = [last for p in laufende for last in last_von(speicher, org, p.id, ab_monat)]
    werte = {
        "kapazitaet_frei": kapazitaet_punkte(neu_lasten, andere_lasten, speicher.kapazitaeten(org)),
        "zeitraum_passt": zeitraum_punkte(angaben.aufwaende, angaben.wunschtermin),
        "ziel_genannt": _ZIEL_GENANNT if genanntes_ziel is not None else 0,
    }
    gerechnet = tuple((k.schluessel, werte[k.schluessel])
                      for kriterien in RASTER.values() for k in kriterien if k.art == "gerechnet")

    return Unterlage(
        name=angaben.name,
        art=angaben.art,
        auftraggeber=angaben.auftraggeber,
        ziel=angaben.ziel,
        nutzen=angaben.nutzen,
        profiteure=angaben.profiteure,
        abbruchkriterien=angaben.abbruchkriterien,
        folge_bei_verzug=angaben.folge_bei_verzug,
        risiken=angaben.risiken,
        wunschtermin=angaben.wunschtermin,
        einreichende_abteilung=abteilung_name.get(einreicher.abteilung_id, "") if einreicher is not None else "",
        aufwaende=tuple((abteilung_name.get(a.abteilung_id, ""), a.aufwand_pt, a.start_monat, a.end_monat)
                        for a in angaben.aufwaende),
        belege=tuple((b.kurz, b.zu, b.beschreibung, b.verweis, b.gesehen_von_id is not None)
                     for b in speicher.belege(org, projekt_id) if b.zurueckgezogen_am is None),
        genanntes_ziel=genanntes_ziel,
        ziele=tuple(z.text for z in ziele),
        laufende_projekte=tuple(p.name for p in laufende),
        gerechnet=gerechnet,
        raster_version=RASTER_VERSION,
    )


def _gescheitert(speicher: Speicher, org: str, auftrag: Pruefauftrag, grund: str,
                 jetzt: datetime) -> PruefungGescheitert:
    speicher.pruefauftrag_scheitern(org, auftrag.id, grund, jetzt)
    return PruefungGescheitert(grund)


def ausfuehren(speicher: Speicher, pruefer: Pruefer, org: str, auftrag: Pruefauftrag,
               uhr: Callable[[], datetime]) -> Bewertung:
    """Bewertet einen schon angelegten, offenen Pruefauftrag und speichert die Bewertung.

    Scheitert der Pruefer oder ist seine Antwort unbrauchbar, wird der Auftrag gescheitert gesetzt
    und `PruefungGescheitert` geworfen; es bleibt keine Bewertung. Ein Pruefer ausser dem der
    Vorfuehrung bucht vorher einen Lauf `pruefen` (lauf.py); ist die Tagesgrenze der Organisation
    erreicht, scheitert der Auftrag mit `budget`, ohne dass der Pruefer gefragt wird. Haben sich die
    Angaben waehrend des Laufs geaendert oder wurde das Vorhaben inzwischen entschieden, wirft der
    Speicher `Veraltet`.
    """
    unterlage = unterlage_bauen(speicher, org, auftrag.projekt_id, uhr().date())
    # Vor dem Pruefer festgehalten, damit nichts, was er mit der Unterlage anstellt, hierher zurueckwirkt.
    gerechnet = dict(unterlage.gerechnet)
    belege_aktiv = {beleg[0]: beleg[1] for beleg in unterlage.belege}  # Kurzzeichen -> Sicht
    if pruefer.kennung != _VORFUEHRUNG:
        # Gebucht wird vor dem Fragen: auch ein Lauf, der danach scheitert, hat das Modell gefragt.
        try:
            speicher.lauf_buchen(org, "pruefen", uhr())
        except LaufErschoepft as fehler:
            raise _gescheitert(speicher, org, auftrag, "budget", uhr()) from fehler
    try:
        antwort = pruefer.bewerten(unterlage)
    except PrueferFehler as fehler:
        # Ein fremder Grund landete sonst als freier Text im Verlauf.
        grund = fehler.grund if fehler.grund in PRUEFER_GRUENDE else _UNBRAUCHBAR
        raise _gescheitert(speicher, org, auftrag, grund, uhr()) from fehler
    except Exception as fehler:
        raise _gescheitert(speicher, org, auftrag, _UNBRAUCHBAR, uhr()) from fehler
    try:
        # UrteilUngueltig fuer ein Urteil neben dem Raster; TypeError und Co. fuer eine ganz falsche Form.
        sichten = urteil_bereinigen(tuple(antwort), belege_aktiv, gerechnet)
    except Exception as fehler:
        raise _gescheitert(speicher, org, auftrag, _UNBRAUCHBAR, uhr()) from fehler
    return speicher.bewertung_speichern(org, auftrag.id, sichten, uhr())


def bewerten(speicher: Speicher, pruefer: Pruefer, org: str, projekt_id: str, anlass: Anlass,
             verlangt_von_id: str | None, jetzt: datetime) -> Bewertung:
    """Legt einen Pruefauftrag an und fuehrt ihn aus. Ein `Gesperrt` geht hoch, bevor der Pruefer gefragt wird."""
    auftrag = speicher.pruefauftrag_anlegen(org, projekt_id, anlass, verlangt_von_id, jetzt)
    return ausfuehren(speicher, pruefer, org, auftrag, lambda: jetzt)
