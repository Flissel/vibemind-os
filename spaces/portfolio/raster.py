"""Das feste Raster der Bewertung: fuenf Sichten mit je fuenf Kriterien. Ohne Ein- und Ausgabe.

Art eines Kriteriums: `beleg` zaehlt nur mit Beleg, `urteil` ist das Urteil der Pruefung,
`gerechnet` rechnet der Dienst selbst aus den Angaben. Aendert sich das Raster oder eine feste
Regel der Bewertung (bewertung.py), steigt `RASTER_VERSION`.

Version 2: Ein Urteil in einer Sicht mit Beleg-Kriterien, zu der kein Beleg vorliegt, zaehlt
hoechstens 3 (`URTEIL_DECKEL`). Bewertungen mit Version 1 bleiben, wie sie gespeichert sind.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from spaces.portfolio.modell import Sicht

RASTER_VERSION = 2

KriteriumArt = Literal["beleg", "urteil", "gerechnet"]


@dataclass(frozen=True)
class Kriterium:
    schluessel: str
    name: str
    art: KriteriumArt


SICHT_NAME: dict[Sicht, str] = {
    "nutzen": "Nutzen",
    "dringlichkeit": "Dringlichkeit",
    "machbarkeit": "Machbarkeit",
    "risiko": "Risiko",
    "passung": "Passung",
}

SICHT_FRAGE: dict[Sicht, str] = {
    "nutzen": "Was bringt es, und für wen?",
    "dringlichkeit": "Was passiert, wenn es drei Monate später kommt?",
    "machbarkeit": "Passen Aufwand und freie Kapazität zusammen?",
    "risiko": "Was kann schiefgehen, und wie teuer wäre das?",
    "passung": "Dient es einem erklärten Ziel der Organisation?",
}

RASTER: dict[Sicht, tuple[Kriterium, ...]] = {
    "nutzen": (
        Kriterium("nutzen_messbar", "Der Nutzen ist messbar benannt", "beleg"),
        Kriterium("nutzen_empfaenger", "Wer profitiert, ist benannt und plausibel", "urteil"),
        Kriterium("nutzen_verhaeltnis", "Der Nutzen steht im Verhältnis zum Aufwand", "beleg"),
        Kriterium("nutzen_fuer_andere", "Der Nutzen entsteht nicht nur für die einreichende Abteilung", "urteil"),
        Kriterium("nutzen_belegguete", "Die Belege sind hart: Zahl mit Quelle, Auftrag oder Beschluss", "beleg"),
    ),
    "dringlichkeit": (
        Kriterium("verzug_folge", "Die Folge einer Verschiebung um drei Monate ist benannt", "urteil"),
        Kriterium("verzug_frist", "Es gibt eine feste Frist von außen", "beleg"),
        Kriterium("verzug_schaden", "Schaden oder entgangener Nutzen bei Verzug ist beziffert", "beleg"),
        Kriterium("verzug_abhaengige", "Andere Projekte oder Vorhaben warten darauf", "urteil"),
        Kriterium("termin_begruendet", "Der Wunschtermin folgt aus der genannten Folge", "urteil"),
    ),
    "machbarkeit": (
        Kriterium("aufwand_hergeleitet", "Der Aufwand je Abteilung ist nachvollziehbar", "urteil"),
        Kriterium("kapazitaet_frei", "Die beteiligten Abteilungen haben im Zeitraum freie Kapazität", "gerechnet"),
        Kriterium("zeitraum_passt", "Der Zeitraum endet nicht nach dem Wunschtermin", "gerechnet"),
        Kriterium("abteilungen_vollstaendig", "Alle nötigen Abteilungen sind genannt", "urteil"),
        Kriterium("abhaengigkeiten_benannt", "Abhängigkeiten von außen sind benannt", "urteil"),
    ),
    "risiko": (
        Kriterium("risiken_benannt", "Die wesentlichen Risiken sind benannt", "urteil"),
        Kriterium("abbruch_pruefbar", "Die Abbruchkriterien sind eindeutig prüfbar", "urteil"),
        Kriterium("schaden_begrenzt", "Der Schaden beim Scheitern ist begrenzt oder beziffert", "urteil"),
        Kriterium("umkehrbar", "Das Projekt lässt sich stoppen, ohne dass etwas Bleibendes kaputtgeht", "urteil"),
        Kriterium("erfahrung", "Ähnliches wurde schon gemacht", "beleg"),
    ),
    "passung": (
        Kriterium("ziel_genannt", "Ein erklärtes Ziel der Organisation ist genannt", "gerechnet"),
        Kriterium("ziel_beitrag", "Der Beitrag zu diesem Ziel ist nachvollziehbar", "beleg"),
        Kriterium("keine_dopplung", "Kein laufendes Projekt deckt dasselbe ab", "urteil"),
        Kriterium("auftraggeber_traegt", "Der Auftraggeber trägt das Vorhaben (Auftrag oder Beschluss)", "beleg"),
        Kriterium("passt_zum_haus", "Es passt zu dem, was die Organisation kann und anbietet", "urteil"),
    ),
}

GERECHNET: frozenset[str] = frozenset(k.schluessel for ks in RASTER.values() for k in ks if k.art == "gerechnet")
