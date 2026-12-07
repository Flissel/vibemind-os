"""Wer was aendern darf. Ohne Ein- und Ausgabe.

Den Stand eines Arbeitspakets setzt jedes Mitglied der Abteilung, der der Anteil gehoert.
Planen (Arbeitspaket anlegen, Aufwand setzen) darf nur die Leitung dieser Abteilung.
Anteile anlegen darf nur die Projektleitung. Die Stufe `geschaeftsfuehrung` gibt keine
zusaetzlichen Rechte: sie plant nicht und legt Anteile nur an, wenn sie Projektleitung ist.

Am Eingang: Ein Vorhaben sehen, wer es eingereicht hat, jede Leitung und die
Geschaeftsfuehrung; aendern nur, wer es eingereicht hat. Entscheiden duerfen Leitung und
Geschaeftsfuehrung, ueberstimmen nur die Geschaeftsfuehrung, beides nie ueber ein selbst
eingereichtes Vorhaben. Kapazitaet pflegt die Leitung der jeweiligen Abteilung.

Den Vertrag (Stand und Verweis) setzt die Projektleitung; das Protokoll der Zugriffe auf
vertrauliche Felder sieht nur die Geschaeftsfuehrung. Nach der Annahme pflegt die Projektleitung
Name, Termin und Auftraggeber; eine neue Projektleitung benennt die Geschaeftsfuehrung. Die Organisation
(Abteilungen, Ziele) pflegt nur die Geschaeftsfuehrung; sie ordnet auch neue Personen (Anwaerter) ein.

Beim Plan-Vorschlag des Agenten: das Ganze bestaetigt und einen neuen verlangt die Projektleitung,
den Anteil einer Abteilung bestaetigt ihre Leitung (ohne Leitung die Geschaeftsfuehrung), verwerfen
duerfen Projektleitung und Geschaeftsfuehrung.
"""
from __future__ import annotations

from collections.abc import Sequence

from spaces.portfolio.modell import Anteil, Mitglied, Projekt, ProjektStand

# Staende, in denen auch wer eingereicht hat eine (neue) Bewertung verlangen darf.
_IM_EINGANG: frozenset[ProjektStand] = frozenset({"vorhaben", "in_pruefung", "zurueckgestellt"})


def beteiligt(wer: Mitglied, projekt: Projekt, anteile: Sequence[Anteil]) -> bool:
    """Die eigene Abteilung hat einen Anteil am Projekt, oder `wer` ist dessen Projektleitung.

    `anteile` sind die Anteile genau dieses Projekts. Was jemand sieht, rechnet felder.klassen daraus.
    """
    if projekt.projektleitung_id is not None and wer.id == projekt.projektleitung_id:
        return True
    return any(anteil.abteilung_id == wer.abteilung_id for anteil in anteile)


def darf_stand_setzen(wer: Mitglied, anteil: Anteil) -> bool:
    """Jedes Mitglied der Abteilung des Anteils."""
    return wer.abteilung_id == anteil.abteilung_id


def darf_planen(wer: Mitglied, anteil: Anteil) -> bool:
    """Arbeitspaket anlegen, Aufwand setzen: nur Stufe `leitung` derselben Abteilung."""
    return wer.stufe == "leitung" and wer.abteilung_id == anteil.abteilung_id


def darf_fuehren(wer: Mitglied, projekt: Projekt) -> bool:
    """Anteile anlegen: nur die Projektleitung. Ohne Projektleitung niemand."""
    return projekt.projektleitung_id is not None and wer.id == projekt.projektleitung_id


def _hat_eingereicht(wer: Mitglied, projekt: Projekt) -> bool:
    return wer.id == projekt.eingereicht_von_id


def darf_vorhaben_sehen(wer: Mitglied, projekt: Projekt) -> bool:
    """Wer eingereicht hat, jede Leitung und die Geschaeftsfuehrung."""
    return _hat_eingereicht(wer, projekt) or wer.stufe in ("leitung", "geschaeftsfuehrung")


def darf_vorhaben_aendern(wer: Mitglied, projekt: Projekt) -> bool:
    """Nur wer eingereicht hat."""
    return _hat_eingereicht(wer, projekt)


def darf_entscheiden(wer: Mitglied, projekt: Projekt) -> bool:
    """Leitung oder Geschaeftsfuehrung, nie wer eingereicht hat."""
    return wer.stufe in ("leitung", "geschaeftsfuehrung") and not _hat_eingereicht(wer, projekt)


def darf_ueberstimmen(wer: Mitglied, projekt: Projekt) -> bool:
    """Nur die Geschaeftsfuehrung, nie wer eingereicht hat."""
    return wer.stufe == "geschaeftsfuehrung" and not _hat_eingereicht(wer, projekt)


def darf_bewertung_verlangen(wer: Mitglied, projekt: Projekt) -> bool:
    """Im Eingang auch wer eingereicht hat, sonst nur wer entscheiden darf."""
    if projekt.stand in _IM_EINGANG and _hat_eingereicht(wer, projekt):
        return True
    return darf_entscheiden(wer, projekt)


def darf_kapazitaet_pflegen(wer: Mitglied, abteilung_id: str) -> bool:
    """Nur die Leitung genau dieser Abteilung."""
    return wer.stufe == "leitung" and wer.abteilung_id == abteilung_id


def darf_vertrag_setzen(wer: Mitglied, projekt: Projekt) -> bool:
    """Vertragsstand und Verweis setzt nur die Projektleitung. Ohne Projektleitung niemand."""
    return darf_fuehren(wer, projekt)


def darf_zugriffe_sehen(wer: Mitglied) -> bool:
    """Das Protokoll der Zugriffe auf vertrauliche Felder sieht nur die Geschaeftsfuehrung."""
    return wer.stufe == "geschaeftsfuehrung"


def darf_angaben_pflegen(wer: Mitglied, projekt: Projekt) -> bool:
    """Name, Termin und Auftraggeber nach der Annahme pflegt nur die Projektleitung. Ohne Projektleitung niemand."""
    return darf_fuehren(wer, projekt)


def darf_projektleitung_benennen(wer: Mitglied) -> bool:
    """Eine neue Projektleitung benennt nur die Geschaeftsfuehrung."""
    return wer.stufe == "geschaeftsfuehrung"


def darf_organisation_pflegen(wer: Mitglied) -> bool:
    """Abteilungen anlegen und umbenennen, Ziele anlegen und beenden, den Verlauf der Organisation lesen:
    nur die Geschaeftsfuehrung."""
    return wer.stufe == "geschaeftsfuehrung"


def darf_einordnen(wer: Mitglied) -> bool:
    """Anwaerter sehen, einordnen und ablehnen, die Einordnung eines Mitglieds aendern, Zugangskennungen sehen:
    nur die Geschaeftsfuehrung."""
    return wer.stufe == "geschaeftsfuehrung"


# --- Plan-Vorschlag des Agenten ---------------------------------------------------------------
def darf_plan_bestaetigen_ganz(wer: Mitglied, projekt: Projekt) -> bool:
    """Den ganzen Plan bestaetigt nur die Projektleitung."""
    return darf_fuehren(wer, projekt)


def darf_plan_bestaetigen_anteil(wer: Mitglied, abteilung_id: str, leitungen_der_abteilung: Sequence[Mitglied]) -> bool:
    """Den Anteil einer Abteilung bestaetigt ihre Leitung; hat sie keine, die Geschaeftsfuehrung.

    `leitungen_der_abteilung` sind die Mitglieder dieser Abteilung mit Stufe `leitung`.
    """
    if wer.stufe == "leitung" and wer.abteilung_id == abteilung_id:
        return True
    return not leitungen_der_abteilung and wer.stufe == "geschaeftsfuehrung"


def darf_plan_verwerfen(wer: Mitglied, projekt: Projekt) -> bool:
    """Einen offenen Vorschlag verwerfen Projektleitung und Geschaeftsfuehrung."""
    return darf_fuehren(wer, projekt) or wer.stufe == "geschaeftsfuehrung"


def darf_plan_verlangen(wer: Mitglied, projekt: Projekt) -> bool:
    """Einen neuen Vorschlag verlangt nur die Projektleitung."""
    return darf_fuehren(wer, projekt)
