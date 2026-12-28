"""Die Fachquellen eines Auftrags laden, ganz oder gar nicht.

``laden`` gibt alle genannten Dateien vollstaendig zurueck, in der Reihenfolge des Auftrags, oder es ist ein
``LaufFehler``: Keine Quelle wird gekuerzt, ausgewaehlt oder still uebergangen. Der Weg ueber ``video_kontext`` (Auswahl
nach Relevanz, Sperre fuer Namen mit ``verlauf`` oder ``kontakt``) gilt hier darum nicht. Ob eine Datei etwas taugt,
sagt ``fachquelle.lesen``, ob sie geprueft ist, das Quellenregister.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

# privat in fachquelle.py; Zahlen stehen in allen Saetzen zu den Fachquellen gleich
from spaces.video.regie.skills.fachquelle import Fachquelle, FachquelleFehler, _zahl, lesen, name_gueltig
from spaces.video.regie.skills.quellenregister import Eintrag, RegisterFehler, eintrag_fuer

from .lauf import FACHQUELLEN_MAX, LaufFehler

GESAMT_MAX = 60_000         # Zeichen aller Texte ohne Kopf, in JSON-Schreibweise (``_laenge``)
ANZAHL_MAX = FACHQUELLEN_MAX


@dataclass(frozen=True)
class Geprueft:
    """Eine Fachquelle und der Eintrag im Quellenregister, der genau fuer diese Fassung gilt."""

    quelle: Fachquelle
    eintrag: Eintrag


def _laenge(quelle: Fachquelle) -> int:
    """Zeichen des Textes, wie er ans Modell geht: Umbrueche und Anfuehrungszeichen zaehlen dort doppelt."""
    return len(json.dumps(quelle.text, ensure_ascii=False))


def _summe_pruefen(geladen: list[Geprueft]) -> None:
    laengen = [(g.quelle.name, _laenge(g.quelle)) for g in geladen]
    summe = sum(laenge for _, laenge in laengen)
    if summe > GESAMT_MAX:
        liste = ", ".join(f"{name} mit {_zahl(laenge)}" for name, laenge in laengen)
        raise LaufFehler(f"Die Fachquellen sind zusammen zu lang: {liste}, zusammen {_zahl(summe)} Zeichen, erlaubt "
                         f"sind höchstens {_zahl(GESAMT_MAX)}. Umbrüche und Anführungszeichen zählen dabei doppelt.")


def laden(mandant: str, namen: tuple[str, ...]) -> list[Geprueft]:
    """Alle ``namen`` der Marke ``mandant``, frisch gelesen und mit gueltigem Eintrag, in dieser Reihenfolge. Sonst
    ``LaufFehler`` mit allen Maengeln in einem Text, je Datei ein Satz; die Summe zaehlt erst, wenn es keine gibt."""
    geladen: list[Geprueft] = []
    maengel: list[str] = []
    if len(namen) > ANZAHL_MAX:
        maengel.append(f"Der Auftrag nennt {len(namen)} Fachquellen, erlaubt sind höchstens {ANZAHL_MAX}.")
    for nr, name in enumerate(namen, 1):
        try:
            quelle = lesen(mandant, name)
            eintrag, grund = eintrag_fuer(mandant, quelle)
        except FachquelleFehler as fehler:
            # ein gueltiger Name steht ganz im Satz, ein ungueltiger gekuerzt: Erst die Stelle macht ihn eindeutig
            maengel.append(str(fehler) if name_gueltig(name) else f"Nr. {nr} im Auftrag: {fehler}")
        except RegisterFehler as fehler:
            if str(fehler) not in maengel:      # trifft alle Dateien und steht nur einmal da
                maengel.append(str(fehler))
        else:
            if eintrag is None:
                maengel.append(grund or f"{name} ist nicht als Fachquelle eingetragen.")
            else:
                geladen.append(Geprueft(quelle, eintrag))
    if maengel:
        raise LaufFehler(" ".join(maengel))
    _summe_pruefen(geladen)
    return geladen
