"""Datenklassen des Portfolios und die Pruefung einzelner Werte. Ohne Ein- und Ausgabe.

Ein Projekt hat Anteile, je Abteilung einen. Ein Anteil hat Arbeitspakete mit Aufwand in
Personentagen. Fortschritt ist kein Feld: er wird aus den Arbeitspaketen gerechnet
(siehe fortschritt.py). Felder fuer Geld oder Bankdaten gibt es nicht: Der Vertrag steht nur als
Verweis da (`vertrag_verweis`, ein Text, der nie wie eine Kontonummer aussehen darf). Die Angaben eines
eingereichten Vorhabens stehen in eingang.py. Der Plan-Vorschlag des Agenten hat seine
Datenklassen und Grenzen hier (der Speicher braucht sie); Planer und das Lesen einer Antwort
stehen in plan.py.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal, get_args

Stufe = Literal["mitarbeit", "leitung", "geschaeftsfuehrung"]
STUFEN: tuple[Stufe, ...] = get_args(Stufe)
ProjektStand = Literal["vorhaben", "in_pruefung", "angenommen", "laeuft", "abgeschlossen",
                       "abgelehnt", "zurueckgestellt", "ruht", "abgebrochen"]
PaketStand = Literal["offen", "in_arbeit", "erledigt"]
Art = Literal["intern", "extern"]
Vertragsstand = Literal["kein", "angebot", "beauftragt", "unterschrieben"]
VERTRAGSSTAENDE: tuple[Vertragsstand, ...] = get_args(Vertragsstand)
Sicht = Literal["nutzen", "dringlichkeit", "machbarkeit", "risiko", "passung"]
SICHTEN: tuple[Sicht, ...] = get_args(Sicht)
EntscheidungsArt = Literal["angenommen", "abgelehnt", "zurueckgestellt"]
Anlass = Literal["eingang", "leitung"]
AuftragsStand = Literal["offen", "fertig", "gescheitert", "veraltet"]
# Gespraech zum Einreichen (gespraech.py): offen fuer die naechste Nachricht, wartet auf den Agenten,
# oder als Vorhaben uebernommen.
GespraechsStand = Literal["offen", "wartet", "uebernommen"]
# Plan-Vorschlag des Agenten (plan.py): entsteht (der Agent ist dran), offen (wartet auf Bestaetigung),
# gilt (Anteile und Pakete sind angelegt), verworfen (von einer Person) oder gescheitert (Lauf ohne Plan).
PlanStand = Literal["entsteht", "offen", "gilt", "verworfen", "gescheitert"]

# Nur ASCII-Ziffern und nur die Jahre 2000 bis 2099, sonst ordnet der Textvergleich falsch:
# "10000-01" stuende vor "9999-12", und eine Monatsliste bis dorthin endete nie.
_MONAT = re.compile(r"^20[0-9]{2}-(0[1-9]|1[0-2])$")
MONAT_FEHLER = "Monat muss JJJJ-MM sein, Jahr 2000 bis 2099"
_AUFWAND_MIN = 1
_AUFWAND_MAX = 5000
# Grenzen eines Plan-Vorschlags.
PLAN_ANTEILE_MAX = 8
PLAN_PAKETE_MAX = 20
PLAN_TITEL_MAX = 200
PLAN_PT_MAX = 2000
PLAN_BEGRUENDUNG_MAX = 600
VERTRAG_VERWEIS_MAX = 300
ABTEILUNG_NAME_MAX = 80
ZIEL_TEXT_MAX = 300
MITGLIED_NAME_MAX = 80
ZUGANG_KENNUNG_MAX = 200
# Postgres speichert in keinem Text ein Nullzeichen, und ein einzelnes Surrogat (U+D800 bis U+DFFF) laesst sich
# nicht als UTF-8 schreiben. JSON und pydantic lassen beides durch (`"\ud800"`); ein gueltiges Paar kommt in
# Python nie als zwei Zeichen an. Was Menschen eingeben, wird darum in beiden Speichern abgewiesen (`Ungueltig`);
# was ein Modell schreibt (Bewertung, Antwort, Plan, Grund eines Fehlschlags), verliert es still.
NULLZEICHEN = "Text darf kein Nullzeichen und kein einzelnes Surrogat enthalten"
_NICHT_SPEICHERBAR = re.compile(r"[\x00\ud800-\udfff]")
# Was ein Verweis auf den Vertrag nicht enthalten darf: etwas, das wie eine Kontonummer (IBAN) aussieht.
# Geprueft nach NFKC (Ziffern und Buchstaben in voller Breite werden ASCII) und ohne Leerraum, ohne
# Ruecksicht auf Gross- und Kleinschreibung.
_WIE_BANKVERBINDUNG = re.compile(r"[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}", re.IGNORECASE)


@dataclass(frozen=True)
class Abteilung:
    id: str
    name: str


@dataclass(frozen=True)
class Mitglied:
    """Eine eingeordnete Person. `zugang_kennung` ist die Kennung des Zugangsdienstes (`member:<id>`), ueber
    die der Dienst sie bei jeder Anfrage findet; sie sieht nur die Geschaeftsfuehrung (felder.py)."""

    id: str
    name: str
    abteilung_id: str
    stufe: Stufe
    zugang_kennung: str | None = None


@dataclass(frozen=True)
class Anwaerter:
    """Wer sich mit einer Kennung des Zugangsdienstes gemeldet hat und auf die Einordnung wartet.

    Ein Anwaerter sieht nichts ausser dem Satz, dass die Geschaeftsfuehrung ihn noch einordnet.
    """

    id: str
    kennung: str
    name: str
    gemeldet_am: datetime


@dataclass(frozen=True)
class Projekt:
    id: str
    name: str
    stand: ProjektStand
    art: Art
    auftraggeber: str
    projektleitung_id: str | None  # None, solange ein Vorhaben noch keine Projektleitung hat
    eingereicht_von_id: str
    eingereicht_am: datetime
    vertragsstand: Vertragsstand = "kein"
    termin: date | None = None
    vertrag_verweis: str = ""  # vertraulich (felder.py): wo der Vertrag liegt, etwa seine Nummer; nie der Vertrag


@dataclass(frozen=True)
class Anteil:
    """Der Teil eines Projekts, den eine Abteilung von `start_monat` bis `end_monat` traegt."""

    id: str
    projekt_id: str
    abteilung_id: str
    start_monat: str
    end_monat: str


@dataclass(frozen=True)
class Arbeitspaket:
    """Ein Stueck Arbeit eines Anteils, Aufwand in ganzen Personentagen."""

    id: str
    anteil_id: str
    titel: str
    aufwand_pt: int
    stand: PaketStand = "offen"
    erledigt_von_id: str | None = None
    erledigt_am: datetime | None = None
    auftrag_id: str | None = None  # Verweis ins Auftragsbuch, erst ab Stufe 4 gefuellt


@dataclass(frozen=True)
class VerlaufsEintrag:
    """Eine Aenderung an einem Projekt: wer, wann, welche Art, von welchem zu welchem Wert."""

    id: str
    projekt_id: str
    zeit: datetime
    urheber_id: str
    art: str
    alt: str
    neu: str


@dataclass(frozen=True)
class Zugriff:
    """Ein Eintrag im Protokoll: wer wann ueber welchen Weg ein vertrauliches Feld eines Projekts bekam."""

    id: str
    zeit: datetime
    mitglied_id: str
    projekt_id: str
    feld: str
    weg: str


@dataclass(frozen=True)
class Ziel:
    """Ein Unternehmensziel, auf das ein Vorhaben einzahlen kann.

    Ein beendetes Ziel (`beendet_am` gesetzt) steht beim Einreichen und im Gespraech nicht mehr zur
    Auswahl; an Vorhaben, die es schon nennen, bleibt es stehen. Den Grund haelt der Verlauf der
    Organisation fest.
    """

    id: str
    text: str
    beendet_am: datetime | None = None


@dataclass(frozen=True)
class OrgEintrag:
    """Eine Aenderung an der Organisation (Abteilungen, Ziele): wer, wann, welche Art, alter und neuer Wert.

    Wie der Verlauf eines Projekts wird er nur angehaengt. Er nennt keine Projektdaten.
    """

    id: str
    zeit: datetime
    urheber_id: str
    art: str
    alt: str
    neu: str


@dataclass(frozen=True)
class Kapazitaet:
    """Wie viele Personentage eine Abteilung in einem Monat fuer Projekte hat, gepflegt von ihrer Leitung."""

    abteilung_id: str
    monat: str
    tage: int
    gesetzt_von_id: str
    gesetzt_am: datetime


@dataclass(frozen=True)
class Entscheidung:
    """Annahme, Ablehnung oder Zurueckstellen eines Vorhabens.

    `prozent` und `schwelle` halten die Lage zum Zeitpunkt der Entscheidung fest.
    """

    id: str
    projekt_id: str
    zeit: datetime
    art: EntscheidungsArt
    von_id: str
    begruendung: str
    ueberstimmt: bool
    prozent: int | None
    schwelle: int


@dataclass(frozen=True)
class Vorziehen:
    """Ein Vorhaben steht ausser der Reihe vorn, bis jemand das mit Grund wieder entfernt."""

    id: str
    projekt_id: str
    gesetzt_von_id: str
    gesetzt_am: datetime
    grund: str
    entfernt_von_id: str | None = None
    entfernt_am: datetime | None = None
    entfernt_grund: str | None = None


@dataclass(frozen=True)
class Pruefauftrag:
    """Ein Auftrag, ein Vorhaben zu bewerten, gebunden an den Stand seiner Angaben.

    `verlangt_von_id` ist None, wenn kein Mitglied den Auftrag verlangt hat.
    """

    id: str
    projekt_id: str
    anlass: Anlass
    verlangt_von_id: str | None
    angaben_stand: str
    angelegt_am: datetime
    stand: AuftragsStand = "offen"
    grund: str = ""
    beendet_am: datetime | None = None


@dataclass(frozen=True)
class PlanPaket:
    """Ein vorgeschlagenes Arbeitspaket. `fuer_space`: koennte ein Space es uebernehmen (Vergabe ab Stufe 4)."""

    titel: str
    aufwand_pt: int
    fuer_space: bool


@dataclass(frozen=True)
class PlanAnteil:
    """Ein vorgeschlagener Anteil einer Abteilung; bestaetigt, sobald ihre Leitung zugestimmt hat."""

    abteilung_id: str
    start_monat: str
    end_monat: str
    pakete: tuple[PlanPaket, ...]
    bestaetigt_von_id: str | None = None
    bestaetigt_am: datetime | None = None


@dataclass(frozen=True)
class PlanVorschlag:
    """Ein Plan des Agenten zu einem angenommenen Projekt. Er wirkt erst, wenn alle Stellen bestaetigt haben.

    `verworfen_grund` ist der Grund fuer `verworfen` oder `gescheitert`, sonst leer.
    """

    id: str
    projekt_id: str
    stand: PlanStand
    anteile: tuple[PlanAnteil, ...]
    begruendung: str
    ganz_bestaetigt_von_id: str | None
    ganz_bestaetigt_am: datetime | None
    verworfen_grund: str
    angelegt_am: datetime


def hat_nullzeichen(*werte: object) -> bool:
    """Ob einer der Werte ein Text mit Nullzeichen oder einzelnem Surrogat ist (andere Werte zaehlen nicht)."""
    return any(isinstance(wert, str) and _NICHT_SPEICHERBAR.search(wert) is not None for wert in werte)


def ohne_nullzeichen(wert: str) -> str:
    """Der Text ohne Nullzeichen und einzelne Surrogate: fuer Texte eines Modells, die nicht scheitern sollen."""
    return _NICHT_SPEICHERBAR.sub("", wert)


def monat_gueltig(wert: str) -> bool:
    """Ein Monat ist `JJJJ-MM` mit Jahr 2000 bis 2099 und Monat 01 bis 12."""
    return _MONAT.fullmatch(wert) is not None


def aufwand_gueltig(wert: object) -> bool:
    """Aufwand ist eine ganze Zahl von 1 bis 5000 Personentagen; `True`/`False` zaehlen nicht."""
    return isinstance(wert, int) and not isinstance(wert, bool) and _AUFWAND_MIN <= wert <= _AUFWAND_MAX


def _plan_paket_fehler(paket: object) -> str | None:
    if not isinstance(paket, PlanPaket):
        return "Paket hat nicht die richtige Form"
    titel = paket.titel.strip() if isinstance(paket.titel, str) else ""
    if not 1 <= len(titel) <= PLAN_TITEL_MAX:
        return f"Titel eines Pakets muss 1 bis {PLAN_TITEL_MAX} Zeichen haben"
    if "\n" in titel or "\r" in titel:
        return "Titel eines Pakets muss in einer Zeile stehen"
    pt = paket.aufwand_pt
    # bool ist eine Unterklasse von int, zaehlt hier aber nicht als Zahl.
    if not isinstance(pt, int) or isinstance(pt, bool) or not 1 <= pt <= PLAN_PT_MAX:
        return f"Aufwand eines Pakets muss eine ganze Zahl von 1 bis {PLAN_PT_MAX} Personentagen sein"
    if not isinstance(paket.fuer_space, bool):
        return "Kennzeichen für einen Space muss ja oder nein sein"
    return None


def plan_anteile_fehler(anteile: object) -> str | None:
    """Ein deutscher Grund, warum diese Anteile kein Plan sein koennen, oder None.

    1 bis 8 Anteile, je Abteilung hoechstens einer, Monate wie bei den Angaben (Start nicht nach dem
    Ende), je Anteil 1 bis 20 Pakete mit Titel (1 bis 200 Zeichen, eine Zeile), 1 bis 2000
    Personentagen und dem Kennzeichen `fuer_space`. Ob es die Abteilungen gibt, prueft der Speicher.
    """
    if not isinstance(anteile, tuple) or not 1 <= len(anteile) <= PLAN_ANTEILE_MAX:
        return f"Ein Plan hat 1 bis {PLAN_ANTEILE_MAX} Anteile"
    gesehen: set[str] = set()
    for anteil in anteile:
        if not isinstance(anteil, PlanAnteil):
            return "Anteil hat nicht die richtige Form"
        if not isinstance(anteil.abteilung_id, str) or not anteil.abteilung_id:
            return "Anteil braucht eine Abteilung"
        if anteil.abteilung_id in gesehen:
            return "Jede Abteilung darf nur einen Anteil haben"
        gesehen.add(anteil.abteilung_id)
        start, ende = anteil.start_monat, anteil.end_monat
        if not (isinstance(start, str) and isinstance(ende, str) and monat_gueltig(start) and monat_gueltig(ende)):
            return MONAT_FEHLER
        if ende < start:
            return "Ende liegt vor dem Start"
        if not isinstance(anteil.pakete, tuple) or not 1 <= len(anteil.pakete) <= PLAN_PAKETE_MAX:
            return f"Ein Anteil hat 1 bis {PLAN_PAKETE_MAX} Pakete"
        for paket in anteil.pakete:
            fehler = _plan_paket_fehler(paket)
            if fehler is not None:
                return fehler
    return None


def plan_begruendung(wert: object) -> str | None:
    """Die Begruendung ohne Rand, wenn sie 1 bis 600 Zeichen hat, sonst None."""
    if not isinstance(wert, str):
        return None
    text = wert.strip()
    return text if 1 <= len(text) <= PLAN_BEGRUENDUNG_MAX else None


def vertrag_fehler(stand: object, verweis: object) -> str | None:
    """Ein deutscher Grund, warum Stand und Verweis so nicht zusammen gesetzt werden koennen, oder None.

    `verweis` ist schon ohne Rand. Bei `kein` ist er leer, bei jedem anderen Stand hat er 1 bis 300
    Zeichen. Er darf nichts enthalten, das wie eine Kontonummer aussieht (`_WIE_BANKVERBINDUNG`).
    """
    if not isinstance(stand, str) or stand not in VERTRAGSSTAENDE:
        return f"Vertragsstand muss einer von {', '.join(VERTRAGSSTAENDE)} sein"
    if not isinstance(verweis, str):
        return "Verweis muss ein Text sein"
    if hat_nullzeichen(verweis):
        return NULLZEICHEN
    if stand == "kein":
        return None if verweis == "" else "Ohne Vertrag gibt es keinen Verweis"
    if not 1 <= len(verweis) <= VERTRAG_VERWEIS_MAX:
        return f"Verweis auf den Vertrag muss 1 bis {VERTRAG_VERWEIS_MAX} Zeichen haben"
    ohne_leerraum = "".join(unicodedata.normalize("NFKC", verweis).split())
    if _WIE_BANKVERBINDUNG.search(ohne_leerraum):
        return "Der Verweis sieht aus wie eine Kontonummer. Bankdaten gehören nicht hierher"
    return None
