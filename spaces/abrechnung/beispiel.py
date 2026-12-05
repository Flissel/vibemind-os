"""Erfundene Beispieldaten: eine Preisliste, zwei Kunden und vier Angebote.

Alle Namen und Zahlen sind erfunden. Gebaut wird nur ueber die Aufrufe des Speichers, in der
Reihenfolge, in der ein Mensch und ein Agent es getan haetten; jede Zeit zaehlt von `jetzt`
zurueck, damit die Staende zu jedem Tag passen. `jetzt` braucht eine Zeitzone (sonst `ValueError`
aus dem Speicher).

`fuellen` schreibt in jeden Speicher, auch in Postgres; jeder Schritt ist dort eine eigene
Transaktion. Der letzte Schritt ist der Entwurf des Agenten: Gibt es ihn, ist alles da.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from spaces.abrechnung.modell import PaketZeile, Position, Urheber
from spaces.abrechnung.speicher import Speicher, SpeicherImGedaechtnis, ZeilenEingabe

ORG = "beispiel"
MENSCH = Urheber("Fenja", "mensch")
AGENT = Urheber("Agent", "agent")

GUELTIG_AB = date(2026, 1, 1)
POSITIONEN = (
    Position("erstgespraech", "Erstgespräch", "einmalig", 0,
             "Wir hören zu, klären das Ziel und schätzen den Aufwand grob ein."),
    Position("beratung", "Beratung", "stunde", 12000,
             "Gemeinsame Arbeit an Fragen zu Abläufen, Werkzeugen und nächsten Schritten."),
    Position("einrichtung", "Einrichtung", "einmalig", 90000,
             "Wir richten die Umgebung ein und übergeben sie geprüft und betriebsbereit."),
    Position("betrieb", "Betrieb", "monat", 15000,
             "Laufende Pflege mit Überwachung, Aktualisierungen und kurzer Rückmeldung bei Störungen."),
)


def _vor(jetzt: datetime, tage: int) -> datetime:
    return jetzt - timedelta(days=tage)


def beispiel(jetzt: datetime) -> SpeicherImGedaechtnis:
    """Ein frischer Speicher im Gedaechtnis mit den Beispieldaten, bezogen auf `jetzt`."""
    s = SpeicherImGedaechtnis()
    fuellen(s, jetzt)
    return s


def fuellen(speicher: Speicher, jetzt: datetime) -> None:
    """Fuellt einen leeren Speicher mit den Beispieldaten, bezogen auf `jetzt`. Ob er leer ist, prueft
    der Aufrufer; in einen gefuellten schriebe es alles ein zweites Mal."""
    anfang = _vor(jetzt, 40)
    speicher.fassung_anlegen(ORG, GUELTIG_AB, POSITIONEN, MENSCH, anfang)
    einstieg = speicher.paket_anlegen(ORG, "Einstieg",
                                      [PaketZeile("einrichtung", 100), PaketZeile("betrieb", 300)], MENSCH, anfang)
    gmbh = speicher.kunde_anlegen(ORG, "Beispiel GmbH", "Musterweg 1\n00000 Beispielstadt", "", "", MENSCH, anfang)
    soehne = speicher.kunde_anlegen(ORG, "Muster & Söhne", "", "", "", MENSCH, anfang)

    # 1: zwei Stunden Beratung, angenommen.
    t = _vor(jetzt, 20)
    a1 = speicher.angebot_speichern(ORG, None, None, gmbh.id, [ZeilenEingabe("beratung", 200)], 30, MENSCH, t)
    speicher.angebot_senden(ORG, a1.id, a1.version, gmbh.version, MENSCH, t)
    speicher.angebot_entscheiden(ORG, a1.id, "angenommen", "", MENSCH, _vor(jetzt, 15))

    # 2: Paket Einstieg zum Listenpreis, gesendet und inzwischen abgelaufen.
    t = _vor(jetzt, 40)
    zeilen = [ZeilenEingabe(z.schluessel, z.menge_hundertstel) for z in einstieg.zeilen]
    a2 = speicher.angebot_speichern(ORG, None, None, soehne.id, zeilen, 30, MENSCH, t)
    speicher.angebot_senden(ORG, a2.id, a2.version, soehne.version, MENSCH, t)

    # 3: vier Stunden Beratung unter Listenpreis, abgelehnt.
    t = _vor(jetzt, 10)
    a3 = speicher.angebot_speichern(ORG, None, None, gmbh.id, [ZeilenEingabe("beratung", 400, 10000, "Erstkunde")],
                                    30, MENSCH, t)
    speicher.angebot_senden(ORG, a3.id, a3.version, gmbh.version, MENSCH, t)
    speicher.angebot_entscheiden(ORG, a3.id, "abgelehnt", "zu teuer", MENSCH, _vor(jetzt, 5))

    # 4: Entwurf des Agenten, nicht gesendet.
    speicher.angebot_speichern(ORG, None, None, soehne.id, [ZeilenEingabe("beratung", 100)], 30, AGENT, jetzt)
