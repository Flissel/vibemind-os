"""Erfundene Beispieldaten: eine Preisliste, ein Paket, zwei Kunden und sechs Angebote; auf Wunsch
dazu eine kommende Fassung, die schon einmal ersetzt wurde (`ersetzte_fassung`).

Alle Namen und Zahlen sind erfunden. Gebaut wird nur ueber die Aufrufe des Speichers, in der
Reihenfolge, in der ein Mensch und ein Agent es getan haetten; jede Zeit zaehlt von `jetzt`
zurueck, damit die Staende zu jedem Tag passen. `jetzt` braucht eine Zeitzone (sonst `ValueError`
aus dem Speicher).

Die ersetzte Fassung ist abwaehlbar, weil sie eine kommende Fassung hinterlaesst: Wer auf den
Beispieldaten selbst eine neue Fassung anlegt (die Tests von Dienst und Seiten), braucht eine
Preisliste ohne kommende. Die Vorschau zeigt sie. Sie und ihr Ersatz entstehen nicht vor dem
heutigen Tag der echten Uhr (`ersatz_zeit`): Eine Datenbank verwirft nur eine Fassung, die nach ihrer
eigenen Uhr noch nicht gilt; mit einem `jetzt` in der Vergangenheit (wie in den Tests) galt sie dort
sonst schon. Mit einem `jetzt` von heute (wie in der Vorschau) aendert das nichts.

`fuellen` schreibt in jeden Speicher, auch in Postgres; jeder Schritt ist dort eine eigene
Transaktion. Der letzte Schritt ist der Entwurf des Agenten: Gibt es ihn, ist alles da.
"""
from __future__ import annotations

import dataclasses
from datetime import date, datetime, timedelta, timezone

from spaces.abrechnung.modell import Aussteller, PaketZeile, Position, Urheber
from spaces.abrechnung.regeln import geschaeftstag
from spaces.abrechnung.speicher import Speicher, SpeicherImGedaechtnis, ZeilenEingabe

ORG = "beispiel"
MENSCH = Urheber("Fenja", "mensch")
AGENT = Urheber("Agent", "agent")
AUSSTELLER = Aussteller("Beispiel-Betrieb", "Am Hof 2\n00000 Beispielstadt", "",
                        "Gemäß § 19 UStG wird keine Umsatzsteuer berechnet.")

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
KOMMEND_IN_TAGEN = 30           # so weit nach ihrem Anlegen gilt die kommende Fassung
# Die kommende Fassung: Beratung und Betrieb werden teurer. Zuerst mit einem Tippfehler beim Betrieb
# angelegt (eine Null zu wenig), am Tag darauf durch die richtige ersetzt; die erste bleibt verworfen.
KOMMEND = tuple(dataclasses.replace(p, preis_cent={"beratung": 12500, "betrieb": 16000}.get(p.schluessel, p.preis_cent))
                for p in POSITIONEN)
KOMMEND_VERTIPPT = tuple(dataclasses.replace(p, preis_cent=1600) if p.schluessel == "betrieb" else p for p in KOMMEND)


def _vor(jetzt: datetime, tage: int) -> datetime:
    return jetzt - timedelta(days=tage)


def ersatz_zeit(jetzt: datetime) -> datetime:
    """`jetzt`, um ganze Tage nach vorn geschoben, wenn es vor dem heutigen Tag der echten Uhr liegt."""
    versatz = (geschaeftstag(datetime.now(timezone.utc)) - geschaeftstag(jetzt)).days
    return jetzt + timedelta(days=max(versatz, 0))


def beispiel(jetzt: datetime, ersetzte_fassung: bool = False) -> SpeicherImGedaechtnis:
    """Ein frischer Speicher im Gedaechtnis mit den Beispieldaten, bezogen auf `jetzt`."""
    s = SpeicherImGedaechtnis()
    fuellen(s, jetzt, ersetzte_fassung)
    return s


def fuellen(speicher: Speicher, jetzt: datetime, ersetzte_fassung: bool = False) -> None:
    """Fuellt einen leeren Speicher mit den Beispieldaten, bezogen auf `jetzt`; mit `ersetzte_fassung`
    auch die kommende Fassung samt verworfener. Ob er leer ist, prueft der Aufrufer; in einen
    gefuellten schriebe es alles ein zweites Mal."""
    anfang = _vor(jetzt, 40)
    speicher.fassung_anlegen(ORG, GUELTIG_AB, POSITIONEN, MENSCH, anfang)
    einstieg = speicher.paket_anlegen(ORG, "Einstieg",
                                      [PaketZeile("einrichtung", 100), PaketZeile("betrieb", 300)], MENSCH, anfang)
    gmbh = speicher.kunde_anlegen(ORG, "Beispiel GmbH", "Musterweg 1\n00000 Beispielstadt", "", "", MENSCH, anfang)
    soehne = speicher.kunde_anlegen(ORG, "Muster & Söhne", "", "", "", MENSCH, anfang)

    # 1: zwei Stunden Beratung, angenommen.
    t = _vor(jetzt, 20)
    a1 = speicher.angebot_speichern(ORG, None, None, gmbh.id, [ZeilenEingabe("beratung", 200)], 30, MENSCH, t)
    speicher.angebot_senden(ORG, a1.id, a1.version, gmbh.version, MENSCH, t, aussteller=AUSSTELLER)
    speicher.angebot_entscheiden(ORG, a1.id, "angenommen", "", MENSCH, _vor(jetzt, 15))

    # 2: Paket Einstieg zum Listenpreis, gesendet und inzwischen abgelaufen.
    t = _vor(jetzt, 40)
    zeilen = [ZeilenEingabe(z.schluessel, z.menge_hundertstel) for z in einstieg.zeilen]
    a2 = speicher.angebot_speichern(ORG, None, None, soehne.id, zeilen, 30, MENSCH, t)
    speicher.angebot_senden(ORG, a2.id, a2.version, soehne.version, MENSCH, t, aussteller=AUSSTELLER)

    # 3: vier Stunden Beratung unter Listenpreis, abgelehnt.
    t = _vor(jetzt, 10)
    a3 = speicher.angebot_speichern(ORG, None, None, gmbh.id, [ZeilenEingabe("beratung", 400, 10000, "Erstkunde")],
                                    30, MENSCH, t)
    speicher.angebot_senden(ORG, a3.id, a3.version, gmbh.version, MENSCH, t, aussteller=AUSSTELLER)
    speicher.angebot_entscheiden(ORG, a3.id, "abgelehnt", "zu teuer", MENSCH, _vor(jetzt, 5))

    # 4: zwoelf Monate Betrieb, 14 Tage gueltig, erst nach Ablauf angenommen (mit Bestaetigung).
    t = _vor(jetzt, 30)
    a4 = speicher.angebot_speichern(ORG, None, None, gmbh.id, [ZeilenEingabe("betrieb", 1200)], 14, MENSCH, t)
    speicher.angebot_senden(ORG, a4.id, a4.version, gmbh.version, MENSCH, t, aussteller=AUSSTELLER)
    speicher.angebot_entscheiden(ORG, a4.id, "angenommen", "", MENSCH, _vor(jetzt, 3), ablauf_bestaetigt=True)

    # 5: sechs Monate Betrieb, gesendet und zurueckgezogen.
    t = _vor(jetzt, 12)
    a5 = speicher.angebot_speichern(ORG, None, None, soehne.id, [ZeilenEingabe("betrieb", 600)], 30, MENSCH, t)
    speicher.angebot_senden(ORG, a5.id, a5.version, soehne.version, MENSCH, t, aussteller=AUSSTELLER)
    speicher.angebot_zurueckziehen(ORG, a5.id, "Der Kunde bat um ein Angebot mit kürzerer Laufzeit.", MENSCH,
                                   _vor(jetzt, 8))

    # Die kommende Fassung, vertippt angelegt und am Tag darauf ersetzt.
    if ersetzte_fassung:
        t = ersatz_zeit(jetzt)
        kommend_ab = geschaeftstag(t) + timedelta(days=KOMMEND_IN_TAGEN)
        vertippt = speicher.fassung_anlegen(ORG, kommend_ab, KOMMEND_VERTIPPT, MENSCH, _vor(t, 2))
        speicher.fassung_anlegen(ORG, kommend_ab, KOMMEND, MENSCH, _vor(t, 1), ersetzt=vertippt.id)

    # 6: Entwurf des Agenten, nicht gesendet. Bleibt der letzte Schritt.
    speicher.angebot_speichern(ORG, None, None, soehne.id, [ZeilenEingabe("beratung", 100)], 30, AGENT, jetzt)
