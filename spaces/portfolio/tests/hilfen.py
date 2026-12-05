"""Gemeinsame Hilfen fuer die Tests des Portfolios. Enthaelt selbst keine Tests."""
from __future__ import annotations

from datetime import date, datetime, timezone

from spaces.portfolio.bewertung import KriteriumUrteil, SichtUrteil
from spaces.portfolio.eingang import Angaben, AufwandsAngabe
from spaces.portfolio.raster import GERECHNET, RASTER
from spaces.portfolio.speicher import SpeicherImGedaechtnis


def alles(punkte, belege=()):
    """Ein Urteil, das jedem Kriterium dieselben Punkte gibt."""
    return tuple(SichtUrteil(s, tuple(KriteriumUrteil(k.schluessel, punkte, "Grund", belege) for k in ks),
                             "Urteil") for s, ks in RASTER.items())


VOLL_GERECHNET = {k: 5 for k in GERECHNET}

ORG = "firma"
T = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)

# Person: (Abteilung, Stufe). Erfundene Vornamen wie in der Beispielfirma.
_PERSONEN = {
    "Ida": ("IT", "leitung"), "Ilja": ("IT", "mitarbeit"), "Gesa": ("IT", "geschaeftsfuehrung"),
    "Kira": ("Kundenservice", "leitung"), "Kemal": ("Kundenservice", "mitarbeit"),
    "Mara": ("Marketing", "leitung"), "Milo": ("Marketing", "mitarbeit"),
}


def firma():
    """Ein Speicher mit drei Abteilungen und sieben Personen unter `ORG`; Kennungen liefert `kennung`."""
    s = SpeicherImGedaechtnis()
    abteilung = {name: s.abteilung_anlegen(ORG, name).id for name in ("IT", "Kundenservice", "Marketing")}
    for name, (abteilung_name, stufe) in _PERSONEN.items():
        s.mitglied_anlegen(ORG, name, abteilung[abteilung_name], stufe)
    return s


def kennung(s, name):
    """Kennung einer Person oder Abteilung der Firma, gesucht ueber den Speicher."""
    for x in [*s.mitglieder(ORG), *s.abteilungen(ORG)]:
        if x.name == name:
            return x.id
    raise AssertionError(name)


def milos_angaben(s):
    return Angaben(name="Rücksendung im Kundenportal", art="intern", auftraggeber="Kundenservice",
                   ziel="Kunden melden Rücksendungen selbst im Portal an.",
                   nutzen="Weniger Anrufe im Kundenservice.", profiteure="Kundenservice und Kunden",
                   abbruchkriterien="Nach drei Monaten nutzen weniger als 10 % das Formular.",
                   wunschtermin=date(2027, 6, 30),
                   aufwaende=(AufwandsAngabe(kennung(s, "Marketing"), 20, "2027-01", "2027-03"),))


def vorhaben(s, jetzt=T):
    """Milos vollstaendiges Vorhaben mit einem Nutzen-Beleg (`B1`), bestaetigt. Gibt `(s, projekt_id)`."""
    return vorhaben_mit(s, milos_angaben(s), jetzt)


def vorhaben_mit(s, angaben, jetzt=T):
    """Wie `vorhaben`, aber mit diesen Angaben. Gibt `(s, projekt_id)`."""
    milo = kennung(s, "Milo")
    projekt = s.vorhaben_anlegen(ORG, angaben, milo, jetzt)
    s.beleg_anlegen(ORG, projekt.id, "nutzen", "Anrufstatistik 2026", "Ablage Kundenservice", milo, jetzt)
    s.einreichung_bestaetigen(ORG, projekt.id, milo, jetzt)
    return s, projekt.id


def bewertet(s, pid, punkte, jetzt=T):
    """Legt einen Pruefauftrag an und speichert `alles(punkte, ("B1",))`. Gibt die Bewertung zurueck."""
    auftrag = s.pruefauftrag_anlegen(ORG, pid, "eingang", None, jetzt)
    return s.bewertung_speichern(ORG, auftrag.id, alles(punkte, ("B1",)), jetzt)
