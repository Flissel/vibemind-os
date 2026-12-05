"""Die Beispielfirma: eine erfundene Organisation, die den Speicher im Arbeitsspeicher fuellt.

Vorschau und Abnahmetests laufen auf ihr. Firma und Personen sind erfunden, nur Vornamen.
Alles entsteht ueber die Aufrufe des Speichers: Die Projektleitung legt die Anteile an, die
Leitung einer Abteilung ihre Arbeitspakete, und erledigt hat sie die Mitarbeit der Abteilung.
Fortschritt wird nicht eingegeben, er ergibt sich aus den erledigten Paketen. Bewertet wird
in der Vorfuehrung vom `BeispielPruefer`, einer festen Regel ohne Modell.
"""
from __future__ import annotations

from datetime import datetime

from spaces.portfolio.bewertung import KriteriumUrteil, SichtUrteil
from spaces.portfolio.modell import Art, Vertragsstand
from spaces.portfolio.pruefung import Unterlage
from spaces.portfolio.raster import RASTER
from spaces.portfolio.speicher import SpeicherImGedaechtnis

ORG = "beispiel"

_START, _ENDE = "2026-11", "2027-03"

# Abteilung: (Leitung, Mitarbeit)
_ABTEILUNGEN = {
    "IT": ("Ida", "Ilja"),
    "Kundenservice": ("Kira", "Kemal"),
    "Marketing": ("Mara", "Milo"),
}

# Projekt: (Art, Auftraggeber, Vertragsstand, Projektleitung, {Abteilung: [(Titel, PT, erledigt)]})
_PROJEKTE: dict[str, tuple[Art, str, Vertragsstand, str, dict[str, list[tuple[str, int, bool]]]]] = {
    "Neues Kundenportal": ("intern", "Geschäftsführung", "kein", "Kira", {
        "IT": [("Anmeldung bauen", 10, True), ("Kundendaten anbinden", 10, True),
               ("Bestellübersicht", 10, True), ("Rechte einrichten", 10, True),
               ("Lasttest", 10, False)],
        "Marketing": [("Texte schreiben", 6, True), ("Startseite gestalten", 12, False),
                      ("Einführung bewerben", 12, False)],
        "Kundenservice": [("Fragen sammeln", 10, False), ("Team schulen", 10, False)],
    }),
    "Newsletter-Umzug": ("intern", "Marketing", "kein", "Mara", {
        "Marketing": [("Vorlagen übertragen", 5, True), ("Verteiler prüfen", 5, False)],
        "IT": [("Versand einrichten", 3, False)],
    }),
    "Handbuch für Partner": ("extern", "Beispielkunde", "unterschrieben", "Kira", {
        "Kundenservice": [("Kapitel schreiben", 8, True), ("Beispiele prüfen", 8, True)],
        "Marketing": [],
    }),
}


def beispielfirma(jetzt: datetime) -> SpeicherImGedaechtnis:
    """Ein frischer Speicher mit der Beispielfirma unter `ORG`."""
    s = SpeicherImGedaechtnis()
    abteilung: dict[str, str] = {}
    leitung: dict[str, str] = {}
    mitarbeit: dict[str, str] = {}
    person: dict[str, str] = {}
    for name, (leiter, mitarbeiter) in _ABTEILUNGEN.items():
        abteilung[name] = s.abteilung_anlegen(ORG, name).id
        leitung[name] = person[leiter] = s.mitglied_anlegen(ORG, leiter, abteilung[name], "leitung").id
        mitarbeit[name] = person[mitarbeiter] = s.mitglied_anlegen(
            ORG, mitarbeiter, abteilung[name], "mitarbeit").id
    s.mitglied_anlegen(ORG, "Gesa", abteilung["IT"], "geschaeftsfuehrung")

    for name, (art, auftraggeber, vertragsstand, projektleitung, anteile) in _PROJEKTE.items():
        leiter_id = person[projektleitung]
        projekt = s.projekt_anlegen(ORG, name, art, auftraggeber, leiter_id, leiter_id, jetzt,
                                    stand="laeuft", vertragsstand=vertragsstand)
        for abteilung_name, pakete in anteile.items():
            anteil = s.anteil_anlegen(ORG, projekt.id, abteilung[abteilung_name], _START, _ENDE, leiter_id, jetzt)
            for titel, aufwand_pt, erledigt in pakete:
                paket = s.paket_anlegen(ORG, anteil.id, titel, aufwand_pt, leitung[abteilung_name], jetzt)
                if erledigt:
                    s.paket_stand_setzen(ORG, paket.id, "erledigt", mitarbeit[abteilung_name], jetzt)
    return s


_BEISPIEL_PUNKTE = {"beleg": 4, "urteil": 3, "gerechnet": 0}  # gerechnet: den Wert setzt der Dienst
_BEISPIEL_URTEIL = "Vorführung: feste Regel, kein Modell."
_BEISPIEL_BEGRUENDUNG = "Feste Regel der Vorführung."
_BEISPIEL_TODOS_MAX = 5


class BeispielPruefer:
    """Ein Pruefer mit fester Regel, ohne Modell und ohne Netz, fuer Vorfuehrung und Tests.

    Beleg-Kriterium: 4 Punkte mit dem ersten Beleg der Unterlage fuer diese Sicht; gibt es
    keinen, 4 Punkte ohne Beleg (die Beleg-Regel macht daraus 0) und ein To-do. Urteils-
    Kriterium: 3 Punkte. Gerechnetes Kriterium: 0, den Wert setzt der Dienst.
    """

    kennung = "vorfuehrung"

    def bewerten(self, unterlage: Unterlage) -> tuple[SichtUrteil, ...]:
        sichten = []
        for sicht, kriterien in RASTER.items():
            erster = next((kurz for kurz, zu, *_ in unterlage.belege if zu == sicht), None)
            belege = (erster,) if erster is not None else ()
            urteile = []
            todos = []
            for k in kriterien:
                urteile.append(KriteriumUrteil(k.schluessel, _BEISPIEL_PUNKTE[k.art], _BEISPIEL_BEGRUENDUNG,
                                               belege if k.art == "beleg" else ()))
                if k.art == "beleg" and not belege:
                    todos.append(f"Beleg nachreichen: {k.name}")
            sichten.append(SichtUrteil(sicht, tuple(urteile), _BEISPIEL_URTEIL, tuple(todos[:_BEISPIEL_TODOS_MAX])))
        return tuple(sichten)
