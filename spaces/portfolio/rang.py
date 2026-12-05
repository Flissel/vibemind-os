"""Gerechnete Rangfolge der Vorhaben und Vorschau, was eine Annahme verdraengen wuerde. Ohne Ein- und Ausgabe.

Die Rangfolge wird nie gespeichert, nur aus der gespeicherten Bewertung (`Kandidat.prozent`),
dem Vorziehen und dem Eingang gerechnet. Kapazitaet und Zeitraum geben ganze Punkte fuer die
gerechneten Kriterien der Bewertung.
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime

from spaces.portfolio.eingang import AufwandsAngabe
from spaces.portfolio.kapazitaet import Last, Zelle, auslastung, monat_von
from spaces.portfolio.modell import Kapazitaet

_PUNKTE_HOECHSTENS = 5


@dataclass(frozen=True)
class Kandidat:
    """Ein Vorhaben, wie es in die Rangfolge eingeht; `prozent` ist None, solange es nicht bewertet ist."""

    projekt_id: str
    prozent: int | None
    eingereicht_am: datetime
    vorgezogen: bool = False


@dataclass(frozen=True)
class Verdraengung:
    """Was die Annahme eines Vorhabens bedeuten wuerde.

    `rang` ist sein Platz ab 1; `ueberbucht` und `ungepflegt` sind Zellen, in denen es Last hat;
    `wartende` sind die Projekte hinter ihm mit Last in einer ueberbuchten Zelle, in Rangfolge.
    """

    rang: int
    ueberbucht: tuple[Zelle, ...]
    ungepflegt: tuple[Zelle, ...]
    wartende: tuple[str, ...]


def rangfolge(kandidaten: Iterable[Kandidat]) -> tuple[str, ...]:
    """Projekt-Kennungen, bestes zuerst.

    Vorgezogene zuerst; dann Prozent absteigend, ohne Bewertung ans Ende; bei Gleichstand das
    frueher eingereichte; zuletzt nach Kennung.
    """
    geordnet = sorted(kandidaten, key=lambda k: (
        not k.vorgezogen,
        k.prozent is None,
        -(k.prozent or 0),
        k.eingereicht_am,
        k.projekt_id,
    ))
    return tuple(k.projekt_id for k in geordnet)


def _zellen_des_neuen(neu_lasten: Sequence[Last], andere_lasten: Sequence[Last],
                      kapazitaeten: Sequence[Kapazitaet]) -> tuple[Zelle, ...]:
    # Die Zellen, in denen das neue Vorhaben Last hat, gerechnet mit der Last aller; nach Abteilung, dann Monat.
    orte = {(last.abteilung_id, last.monat) for last in neu_lasten if last.tage > 0}
    alle = auslastung([*neu_lasten, *andere_lasten], kapazitaeten,
                      sorted({abteilung_id for abteilung_id, _ in orte}), sorted({monat for _, monat in orte}))
    return tuple(z for z in alle if (z.abteilung_id, z.monat) in orte)


def annahme_vorschau(neu: Kandidat, neu_lasten: Sequence[Last], andere: Sequence[Kandidat],
                     andere_lasten: Sequence[Last], kapazitaeten: Sequence[Kapazitaet]) -> Verdraengung:
    """Platz von `neu` unter allen, die Zellen, in denen es Last hat, und wer dahinter warten muesste."""
    reihe = rangfolge([*andere, neu])
    rang = reihe.index(neu.projekt_id) + 1
    zellen = _zellen_des_neuen(neu_lasten, andere_lasten, kapazitaeten)
    ueberbucht = tuple(z for z in zellen if z.ueberbucht)
    ungepflegt = tuple(z for z in zellen if z.ungepflegt)
    ueberbuchte_orte = {(z.abteilung_id, z.monat) for z in ueberbucht}
    betroffen = {last.projekt_id for last in andere_lasten
                 if last.tage > 0 and (last.abteilung_id, last.monat) in ueberbuchte_orte}
    wartende = tuple(projekt_id for projekt_id in reihe[rang:] if projekt_id in betroffen)
    return Verdraengung(rang, ueberbucht, ungepflegt, wartende)


def kapazitaet_punkte(neu_lasten: Sequence[Last], andere_lasten: Sequence[Last],
                      kapazitaeten: Sequence[Kapazitaet]) -> int:
    """0 bis 5: Anteil der freien Zellen unter denen, in denen das neue Vorhaben Last hat, abgerundet.

    Frei heisst: Kapazitaet gepflegt und Last aller hoechstens so gross. Keine Zelle: 0.
    """
    zellen = _zellen_des_neuen(neu_lasten, andere_lasten, kapazitaeten)
    if not zellen:
        return 0
    frei = sum(1 for z in zellen if z.kapazitaet is not None and z.last <= z.kapazitaet)
    return _PUNKTE_HOECHSTENS * frei // len(zellen)


def zeitraum_punkte(aufwaende: Sequence[AufwandsAngabe], wunschtermin: date | None) -> int:
    """5, wenn jeder Endmonat hoechstens im Monat des Wunschtermins liegt; ohne Angaben oder Termin 0."""
    if not aufwaende or wunschtermin is None:
        return 0
    grenze = monat_von(wunschtermin)
    return _PUNKTE_HOECHSTENS if all(a.end_monat <= grenze for a in aufwaende) else 0
