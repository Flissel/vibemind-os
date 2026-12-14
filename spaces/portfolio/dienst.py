"""Der Portfolio-Dienst als FastAPI-App: Portfolios und Projekte lesen, Anteile und Arbeitspakete pflegen.

Wer fragt, sagt `wer` (eine Anmeldung mit Organisation und Mitglied). Jeder Aufruf am Speicher
traegt diese Organisation; eine Kennung aus einer anderen Organisation ist hier unbekannt (404).
Lesen darf jedes Mitglied die Projekte seiner Organisation, ausser Vorhaben im Eingang (Stand
`vorhaben`, `in_pruefung`, `zurueckgestellt`, `abgelehnt`): die sieht nur, wer `darf_vorhaben_sehen`,
fuer alle anderen sind sie unbekannt (404) und fehlen in jeder Liste. Welche Felder eines Projekts
jemand sieht, entscheidet felder.py: Jeder Leseweg rechnet einmal je Projekt `klassen_fuer` und gibt
jedes Objekt ueber `felder.zeigen` heraus. Schreiben prueft die Regeln aus rechte.py: erst das Ziel
laden (404), dann das Recht (403), dann der Aufruf am Speicher.

Vertraulich ist heute nur der Verweis auf den Vertrag (`vertrag_verweis`); ihn liefert nur die Projektsicht,
nie die Liste eines Portfolios (die Seite braucht ihn dort nicht, und jedes Laden der Liste schriebe sonst je
Projekt einen Eintrag ins Protokoll). Jede Antwort, die ihn mit Wert ausliefert, haelt je Projekt einen Zugriff im
Protokoll fest, mit dem Weg der Anfrage (`zugriffe_festhalten`); das Protokoll liest nur die Geschaeftsfuehrung
(`GET /v1/zugriffe`, in dienst_verwaltung.py). Den Vertrag setzt die Projektleitung (`POST /v1/projekte/{id}/vertrag`); einen
Vertrag hat nur ein externes Projekt (Entwurf 8.2). Nach der Annahme pflegt die Projektleitung Name, Termin
und Auftraggeber (`POST /v1/projekte/{id}/angaben`), die Geschaeftsfuehrung benennt mit Begruendung eine neue
Projektleitung (`POST /v1/projekte/{id}/projektleitung`); beide antworten mit der Projektsicht wie GET.

Fortschritt wird nur gerechnet (fortschritt.py): kein Weg und kein Feld nimmt eine Prozentzahl
an. Kein Weg legt ein Projekt oder ein Portfolio an, keiner loescht etwas. Fehler antworten
immer mit `{"fehler": "<Satz>"}`. Die Wege des Eingangs (Vorhaben, Belege, Bewertung,
Entscheidung) stehen in dienst_eingang.py, die der Rangfolge (Rangfolge, Kapazitaet, Vorziehen)
in dienst_rang.py, die des Gespraechs mit dem Agenten in dienst_gespraech.py, die des Plan-Vorschlags
und der Hinweise in dienst_plan.py, die der Verwaltung (Abteilungen, Ziele, Verlauf der Organisation,
Protokoll der Zugriffe) in dienst_verwaltung.py, die der Auskunft im Chat in dienst_auskunft.py; `app_bauen`
haengt sie an. Jedes Projekt in Portfolio und Projektsicht traegt
dazu Rang und Bewertung, gerechnet einmal je Anfrage.

Wer fragt, kommt mit einer Kennung des Zugangsdienstes. Ist sie (noch) kein Mitglied, antwortet jeder Weg 403
mit `{"fehler": "Die Geschäftsführung ordnet dich noch ein.", "anwaerter": ...}`, ausser `GET /v1/ich` und
`POST /v1/ich/melden` (die Person nennt ihren Namen und wartet als Anwaerter). Das Mitglied und damit Abteilung
und Stufe liest der Dienst je Anfrage frisch aus dem Speicher. Einordnen und Ablehnen stehen in dienst_verwaltung.py.
`GET /v1/ich` sagt mit `eingerichtet`, ob es die Organisation der Anfrage im Portfolio gibt; eine Marke entsteht
erst mit ihrer ersten Geschaeftsfuehrung (verwalten.py). Bis dahin antwortet Melden 404 mit `NICHT_EINGERICHTET`,
und die Seiten zeigen diesen Satz statt des Formulars.

Die sieben Seiten (`/` Portfolio, `/projekt?id=` Projekt, `/eingang` Eingang mit dem Gespraech,
`/rangfolge` Rangfolge, `/hinweise` Hinweise, `/fragen` Fragen an den Agenten, `/verwaltung` Verwaltung) und
ihre Dateien kommen aus web/, nur aus der festen Liste `SEITEN`; ein Pfad aus der Anfrage wird nie zum
Dateipfad. Die Helfer aller Seiten stehen in web/gemeinsam.js. Dazu kommt `/web/vm-chat.js`, das gemeinsame
Chatfenster aus spaces/coding/seite (Pfad `VM_CHAT`, fest beim Bauen der App). Mit `seiten_offen=True` (Vorgabe,
so in der Vorschau) kommen die Seiten ohne `wer`, sonst verlangen sie dieselbe Anmeldung wie /v1; eingeordnet
muss dafuer niemand sein, denn eine neue Person meldet sich ueber die Seiten. `GET /gesund` antwortet immer.

Im Betrieb sagt `wer` der Zutritt (zutritt.py) ueber den Einlass des Zugangsdienstes. Er wirft `Abgelehnt`:
401 mit `WWW-Authenticate`, 403 oder 503, jeweils mit festem Satz. Ein Rumpf ueber `RUMPF_MAX` Bytes wird
nicht weiter gelesen (413). Gestartet wird der Dienst mit `main` (Einstellungen siehe einstellungen.py).
"""
from __future__ import annotations

import argparse
import logging
import os
import re
import sys
import threading
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, field_validator
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from spaces.portfolio import felder, rechte
from spaces.portfolio.auskunft import Auskunft
from spaces.portfolio.eingang import FEHLT_SATZ
from spaces.portfolio.felder import Klasse
from spaces.portfolio.fortschritt import Fortschritt, projekt_fortschritt
from spaces.portfolio.gespraech import Fuehrer
from spaces.portfolio.modell import (
    Abteilung,
    Anteil,
    Arbeitspaket,
    Mitglied,
    PaketStand,
    Projekt,
    VerlaufsEintrag,
    Vertragsstand,
)
from spaces.portfolio.plan import Planer
from spaces.portfolio.pruefung import Pruefer
from spaces.portfolio.speicher import (
    RECHT_GRUENDE,
    Doppelt,
    Gesperrt,
    NichtGefunden,
    Speicher,
    Ungueltig,
    Unvollstaendig,
    Veraltet,
    pflegbar,
    vertrag_setzbar,
    von_hand_beteiligen,
)
from spaces.zugang.einlass import KOPF_ORGANISATION

if TYPE_CHECKING:
    from spaces.portfolio.dienst_rang import Rangfolge

log = logging.getLogger("portfolio")

UNBEKANNT = "?"

NICHT_ANGEMELDET = "Nicht angemeldet."
KEIN_ZUGANG = "Kein Zugang zum Portfolio."
NICHT_PRUEFBAR = "Anmeldung gerade nicht prüfbar."
RUMPF_ZU_GROSS = "Der Rumpf ist zu groß."
RUMPF_MAX = 262144  # Bytes; mehr wird nie gelesen
NICHT_ERLAUBT = "Dafür fehlt die Berechtigung."
NICHT_GEFUNDEN = "Das gibt es hier nicht."
NICHT_EINGEORDNET = "Die Geschäftsführung ordnet dich noch ein."
SCHON_EINGEORDNET = "Du bist schon eingeordnet."
SCHON_GEMELDET = "Du hast dich schon gemeldet. Die Geschäftsführung ordnet dich noch ein."
MELDUNG_ABGELEHNT = "Deine Meldung wurde abgelehnt. Neu melden kannst du dich erst 24 Stunden danach."
NICHT_EINGERICHTET = "Das Portfolio ist für diese Marke noch nicht eingerichtet."
SCHON_DA = "Diese Abteilung hat an dem Projekt schon einen Anteil."
RUMPF_FALSCH = "Die Angaben passen nicht: Ein Feld fehlt, hat einen falschen Wert oder ist unbekannt."
UNERWARTET = "Da ist etwas schiefgegangen. Bitte später erneut versuchen."
VERALTET = "Die Angaben haben sich inzwischen geändert. Bitte neu laden."
VERTRAG_ERST_AB_ANGENOMMEN = "Einen Vertrag gibt es erst für ein angenommenes Projekt."
INTERN_OHNE_VERTRAG = "Ein internes Projekt hat keinen Vertrag."
PFLEGE_ERST_AB_ANGENOMMEN = ("Name, Termin und Auftraggeber pflegt die Projektleitung erst nach der Annahme. "
                             "Vorher ändert sie, wer eingereicht hat.")
LEITUNG_ERST_AB_ANGENOMMEN = "Eine neue Projektleitung gibt es erst für ein angenommenes Projekt."
PRUEFUNG = "Prüfung"  # Urheber im Verlauf, wenn kein Mitglied die Bewertung verlangt hat
AGENT = "Agent"  # Urheber im Verlauf, wenn der Agent einen Plan vorgeschlagen hat oder daran gescheitert ist
_VOM_AGENTEN = ("plan_vorgeschlagen", "plan_gescheitert")
_VERBORGEN = felder.VORHABEN_STAENDE  # nur mit darf_vorhaben_sehen
_TEXT_JE_STATUS = {401: NICHT_ANGEMELDET, 403: NICHT_ERLAUBT, 404: NICHT_GEFUNDEN,
                   405: "Diese Aktion gibt es hier nicht.", 413: RUMPF_ZU_GROSS}
# Text und Kopf je Status, mit dem `Abgelehnt` antwortet; jeder andere Status wird 503.
_ABGELEHNT: dict[int, tuple[str, dict[str, str] | None]] = {
    401: (NICHT_ANGEMELDET, {"WWW-Authenticate": 'Bearer realm="portfolio"'}),
    403: (KEIN_ZUGANG, None),
    503: (NICHT_PRUEFBAR, None),
}

# Ein Satz je Grund aus speicher.GRUENDE, wenn der Speicher `Gesperrt(grund)` wirft (409).
GRUND_SATZ: dict[str, str] = {
    "laeuft_schon": "Die Bewertung läuft gerade.",
    "falscher_stand": "Das geht in diesem Stand nicht.",
    "unveraendert": "An den Angaben hat sich nichts geändert. Es gilt die letzte Bewertung.",
    "heute_schon": "Heute wurde schon bewertet. Neu bewertet wird höchstens einmal am Tag.",
    "entschieden": "Über dieses Vorhaben ist schon entschieden.",
    "keine_bewertung": "Es gibt noch keine Bewertung. Annehmen kann hier nur die Geschäftsführung, mit Begründung.",
    "bewertung_veraltet": "Die Angaben wurden seit der Bewertung geändert. Erst neu bewerten.",
    "unter_schwelle": "Die Bewertung liegt unter der Schwelle. Annehmen kann hier nur die Geschäftsführung, "
                      "mit Begründung.",
}
# Ein Satz je Grund aus speicher.GESPRAECH_GRUENDE (409 auf den Wegen des Gespraechs).
GESPRAECH_GRUND_SATZ: dict[str, str] = {
    "antwortet_noch": "Der Agent antwortet noch.",
    "uebernommen": "Dieses Gespräch ist schon als Vorhaben übernommen.",
}
# Ein Satz je Grund aus speicher.PLAN_GRUENDE (409 auf den Wegen des Plan-Vorschlags).
PLAN_GRUND_SATZ: dict[str, str] = {
    "nicht_angenommen": "Einen Plan gibt es nur für ein angenommenes Projekt.",
    "plan_offen": "Es gibt schon einen Vorschlag, der entsteht oder auf Bestätigung wartet.",
    "entsteht": "Der Agent arbeitet noch an diesem Vorschlag.",
    "verworfen": "Dieser Vorschlag ist verworfen.",
    "gilt": "Dieser Plan gilt schon.",
    "gescheitert": "Dieser Vorschlag ist gescheitert. Die Projektleitung kann einen neuen verlangen.",
    # Nur noch mit Daten von vor der Regel "vor dem Start nur ueber den Plan" erreichbar; ein neuer
    # Vorschlag schluege dieselbe Abteilung wieder vor, darum raet der Satz zu keinem Schritt.
    "anteil_vorhanden": "Eine Abteilung dieses Vorschlags hat am Projekt schon einen Anteil. Deshalb kann dieser "
                        "Plan nicht gelten.",
    "plan_vor_beteiligen": "Vor dem Start entstehen die Anteile über den Plan-Vorschlag.",
    "vertrag_fehlt": "Ein externes Projekt startet erst mit unterschriebenem Vertrag. Die Projektleitung trägt "
                     "ihn beim Projekt unter Vertrag ein, danach geht die Bestätigung durch.",
}

WEB = Path(__file__).resolve().parent / "web"
# Das gemeinsame Chatfenster <vm-chat> der App; die Seite Eingang laedt es unveraendert aus dem Checkout.
# `app_bauen` liest den Pfad einmal beim Bauen (Tests biegen ihn vorher um).
VM_CHAT = Path(__file__).resolve().parents[2] / "spaces" / "coding" / "seite" / "vm-chat.js"
VM_CHAT_FEHLT = "Das Chat-Bauteil fehlt in diesem Checkout."
_HTML, _JS, _CSS = "text/html; charset=utf-8", "text/javascript; charset=utf-8", "text/css; charset=utf-8"
SEITEN = {"portfolio.html": _HTML, "projekt.html": _HTML, "portfolio.js": _JS, "projekt.js": _JS, "stil.css": _CSS,
          "gemeinsam.js": _JS, "eingang.html": _HTML, "eingang.js": _JS, "rangfolge.html": _HTML,
          "rangfolge.js": _JS, "gespraech.js": _JS, "hinweise.html": _HTML, "hinweise.js": _JS,
          "fragen.html": _HTML, "fragen.js": _JS, "verwaltung.html": _HTML, "verwaltung.js": _JS}
_SEITEN_KOEPFE = {
    "Content-Security-Policy": "default-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


@dataclass(frozen=True)
class Angemeldet:
    """Wer fragt: die Organisation der Anfrage (die Marke aus dem Einlass, zutritt.py), die Kennung des
    Zugangsdienstes (`member:<id>`) und das Mitglied dazu in dieser Organisation.

    `mitglied` ist None fuer einen Anwaerter oder eine Kennung, die sich noch nicht gemeldet hat. Die Wege
    bekommen es nur ueber die Abhaengigkeit `angemeldet` aus `app_bauen`; die liest das Mitglied je Anfrage
    frisch aus dem Speicher, laesst nur Eingeordnete durch und gibt sie als `Eingeordnet` weiter.
    """

    org: str
    mitglied: Mitglied | None
    kennung: str


@dataclass(frozen=True)
class Eingeordnet:
    """Eine Anmeldung mit Mitglied: Das gibt die Abhaengigkeit `angemeldet` allen Wegen ausser `/v1/ich` und
    `/v1/ich/melden`. Das Mitglied ist frisch aus dem Speicher gelesen und nie None."""

    org: str
    mitglied: Mitglied
    kennung: str


class Abgelehnt(Exception):
    """`wer` wirft das, wenn die Anfrage nicht hinein darf: 401 (nicht angemeldet), 403 (kein Zugang) oder 503
    (Anmeldung gerade nicht pruefbar). Jeder andere Status wird 503: zu, nie offen. `text` ersetzt den festen
    Satz des Status (etwa fuer Programm-Schluessel); er kommt nur aus dem Code, nie aus der Anfrage."""

    def __init__(self, status: int = 401, text: str | None = None) -> None:
        super().__init__()
        self.status = status if status in _ABGELEHNT else 503
        self.text = text or _ABGELEHNT[self.status][0]


class NichtAngemeldet(Abgelehnt):
    """Die 401-Form von `Abgelehnt`: `wer` findet keine gueltige Anmeldung."""

    def __init__(self) -> None:
        super().__init__(401)


class NichtEingeordnet(Exception):
    """Angemeldet, aber (noch) kein Mitglied; die App antwortet 403 mit `anwaerter`."""

    def __init__(self, anwaerter: bool) -> None:
        super().__init__("nicht eingeordnet")
        self.anwaerter = anwaerter


class _Fehler(Exception):
    def __init__(self, status: int, text: str) -> None:
        super().__init__(text)
        self.status, self.text = status, text


def _antwort(status: int, text: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"fehler": text})


# --- Ruempfe ----------------------------------------------------------------------------------
class _Rumpf(BaseModel):
    """Streng: unbekannte Felder und umgewandelte Typen (etwa "5" oder true fuer eine Zahl) sind falsch."""

    model_config = ConfigDict(extra="forbid", strict=True)


class AnteilNeu(_Rumpf):
    abteilung_id: str
    start_monat: str
    end_monat: str


class PaketNeu(_Rumpf):
    titel: str
    aufwand_pt: int


class StandNeu(_Rumpf):
    stand: PaketStand


class AufwandNeu(_Rumpf):
    aufwand_pt: int


class VertragNeu(_Rumpf):
    stand: Vertragsstand
    verweis: str


_TAG = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")  # nur JJJJ-MM-TT, keine Kurzform wie 20270630


def tag_lesen(wert: object) -> date:
    """Ein Tag aus einem Rumpf: genau `JJJJ-MM-TT`, sonst ValueError (pydantic macht daraus 422).

    Der strenge Rumpf nimmt sonst gar keinen Text als Tag an. Auch fuer den Wunschtermin (dienst_eingang.py).
    """
    if not isinstance(wert, str) or _TAG.fullmatch(wert) is None:
        raise ValueError("Ein Tag muss JJJJ-MM-TT sein")
    return date.fromisoformat(wert)  # ValueError fuer einen Tag, den es nicht gibt


class AngabenPflege(_Rumpf):
    """Was nach der Annahme geaendert wird; ein fehlendes Feld oder null bleibt. `termin: "leer"` nimmt ihn weg."""

    name: str | None = None
    termin: date | Literal["leer"] | None = None
    auftraggeber: str | None = None

    @field_validator("termin", mode="before")
    @classmethod
    def _tag(cls, wert: object) -> object:
        return wert if wert is None or wert == "leer" else tag_lesen(wert)


class ProjektleitungNeu(_Rumpf):
    mitglied_id: str
    begruendung: str


class MeldenRumpf(_Rumpf):
    """Der Name, mit dem sich eine neue Person meldet; die Grenzen prueft der Speicher (422)."""

    name: str


# --- Antworten bauen --------------------------------------------------------------------------
def _zeit(wert: datetime | None) -> str | None:
    return wert.isoformat() if wert is not None else None


def _abteilung(abteilungen: dict[str, Abteilung], abteilung_id: str) -> dict:
    gefunden = abteilungen.get(abteilung_id)
    return {"id": abteilung_id, "name": gefunden.name if gefunden else UNBEKANNT}


def verborgen(wer: Mitglied, projekt: Projekt) -> bool:
    """Ein Vorhaben im Eingang, das `wer` nicht sehen darf; fuer ihn verhaelt es sich wie unbekannt."""
    return projekt.stand in _VERBORGEN and not rechte.darf_vorhaben_sehen(wer, projekt)


# --- Gemeinsam fuer alle Wege (auch dienst_eingang.py, dienst_rang.py) -------------------------
def erlaubt(ja: bool) -> None:
    """403, wenn das Recht fehlt."""
    if not ja:
        raise _Fehler(403, NICHT_ERLAUBT)


def abteilungen_von(speicher: Speicher, ich: Eingeordnet) -> dict[str, Abteilung]:
    return {a.id: a for a in speicher.abteilungen(ich.org)}


def mitglieder_von(speicher: Speicher, ich: Eingeordnet) -> dict[str, Mitglied]:
    return {m.id: m for m in speicher.mitglieder(ich.org)}


def namen_von(speicher: Speicher, ich: Eingeordnet) -> dict[str, str]:
    return {m.id: m.name for m in speicher.mitglieder(ich.org)}


def sichtbares_projekt(speicher: Speicher, ich: Eingeordnet, projekt_id: str) -> Projekt:
    """Das Projekt, wie `GET /v1/projekte/{id}` es zeigt; unbekannt, fremd oder verborgen: 404."""
    projekt = speicher.projekt(ich.org, projekt_id)
    if projekt is None or verborgen(ich.mitglied, projekt):
        raise _Fehler(404, NICHT_GEFUNDEN)
    return projekt


def zugriffe_festhalten(speicher: Speicher, ich: Eingeordnet, projekt_id: str, gemeldet: tuple[str, ...],
                        weg: str, jetzt: datetime) -> None:
    """Je vertraulichem Feld mit Wert, das eine Antwort zu diesem Projekt ausliefert, ein Eintrag im Protokoll.

    `gemeldet` kommt aus `felder.zeigen_gemeldet`; heute ist es hoechstens `vertrag_verweis`, also ein
    Eintrag je Projekt. Aufgerufen, bevor die Antwort hinausgeht: Scheitert das Festhalten, geht nichts hinaus.
    """
    for feld in gemeldet:
        speicher.zugriff_festhalten(ich.org, ich.mitglied.id, projekt_id, feld, weg, jetzt)


def klassen_fuer(speicher: Speicher, ich: Eingeordnet, projekt: Projekt) -> frozenset[Klasse]:
    """Die Klassen (felder.py), die `ich` bei `projekt` sieht; einmal je Projekt und Anfrage gerechnet."""
    anteile = speicher.anteile(ich.org, projekt.id)
    return felder.klassen(ich.mitglied, projekt, rechte.beteiligt(ich.mitglied, projekt, anteile))


def verlauf_von(speicher: Speicher, ich: Eingeordnet, projekt_id: str, namen: dict[str, str],
                klassen: frozenset[Klasse]) -> list[dict]:
    """Der Verlauf eines Projekts, neuester Eintrag zuerst. Ohne Urheber war es die Pruefung oder der Agent."""
    def urheber(e: VerlaufsEintrag) -> str:
        if e.urheber_id:
            return namen.get(e.urheber_id, UNBEKANNT)
        return AGENT if e.art in _VOM_AGENTEN else PRUEFUNG
    return [felder.zeigen("verlauf", {"zeit": _zeit(e.zeit), "urheber": urheber(e), "art": e.art, "alt": e.alt,
                                      "neu": e.neu}, klassen)
            for e in speicher.verlauf(ich.org, projekt_id)]


def _paket(paket: Arbeitspaket, namen: dict[str, str], klassen: frozenset[Klasse]) -> dict:
    return felder.zeigen("paket", {
        "id": paket.id,
        "titel": paket.titel,
        "aufwand_pt": paket.aufwand_pt,
        "stand": paket.stand,
        "erledigt_von": namen.get(paket.erledigt_von_id, UNBEKANNT) if paket.erledigt_von_id else None,
        "erledigt_am": _zeit(paket.erledigt_am),
    }, klassen)


def _anteil(anteil: Anteil, stand: Fortschritt, pakete: list[Arbeitspaket],
            abteilungen: dict[str, Abteilung], ich: Mitglied) -> dict:
    erledigt_am = [p.erledigt_am for p in pakete if p.stand == "erledigt" and p.erledigt_am is not None]
    return {
        "id": anteil.id,
        "abteilung": _abteilung(abteilungen, anteil.abteilung_id),
        "prozent": stand.prozent,
        "erledigt_pt": stand.erledigt_pt,
        "gesamt_pt": stand.gesamt_pt,
        "geplant": stand.geplant,
        "eigen": anteil.abteilung_id == ich.abteilung_id,
        "start_monat": anteil.start_monat,
        "end_monat": anteil.end_monat,
        "zuletzt": _zeit(max(erledigt_am, default=None)),
    }


def _projekt(speicher: Speicher, ich: Eingeordnet, projekt: Projekt, abteilungen: dict[str, Abteilung],
             klassen: frozenset[Klasse], namen: dict[str, str] | None = None) -> tuple[dict, tuple[str, ...]]:
    """Ein Projekt mit gerechnetem Fortschritt, nur mit den Feldern aus `klassen`. Mit `namen` zusaetzlich
    alle Einzelheiten, darunter der Verweis auf den Vertrag; die kurze Form (Liste eines Portfolios, Antwort auf einen
    neuen Anteil) traegt kein vertrauliches Feld. Dazu die vertraulichen Felder mit Wert, die durchgingen
    (`felder.zeigen_gemeldet`): Wer die Antwort ausliefert, haelt sie mit `zugriffe_festhalten` fest."""
    # Erst die Pakete, dann die Anteile: entsteht dazwischen ein Anteil samt Paket, fehlt nur das
    # Paket, nie sein Anteil. Andersherum stuende ein Paket ohne Anteil da (ValueError, 500).
    # Das haelt, solange weder Anteile noch Pakete geloescht werden.
    pakete = speicher.pakete(ich.org, projekt.id)
    anteile = speicher.anteile(ich.org, projekt.id)
    ergebnis = projekt_fortschritt(anteile, pakete)
    je_anteil = {anteil.id: [p for p in pakete if p.anteil_id == anteil.id] for anteil in anteile}
    abteilung_des_anteils = {anteil.id: anteil.abteilung_id for anteil in anteile}
    gesamt = ergebnis.gesamt
    antwort = {
        "id": projekt.id,
        "name": projekt.name,
        "stand": projekt.stand,
        "termin": projekt.termin.isoformat() if projekt.termin is not None else None,
        "fortschritt": {
            "prozent": gesamt.prozent,
            "erledigt_pt": gesamt.erledigt_pt,
            "gesamt_pt": gesamt.gesamt_pt,
            "ungeplant": [_abteilung(abteilungen, abteilung_des_anteils[kennung])["name"]
                          for kennung in ergebnis.ungeplant],
        },
        "anteile": [],
    }
    for anteil in anteile:
        eintrag = _anteil(anteil, ergebnis.je_anteil[anteil.id], je_anteil[anteil.id], abteilungen, ich.mitglied)
        if namen is not None:
            eintrag["darf_planen"] = rechte.darf_planen(ich.mitglied, anteil)
            eintrag["darf_stand_setzen"] = rechte.darf_stand_setzen(ich.mitglied, anteil)
            eintrag["arbeitspakete"] = [_paket(p, namen, klassen) for p in je_anteil[anteil.id]]
        antwort["anteile"].append(felder.zeigen("anteil", eintrag, klassen))
    if namen is None:
        return felder.zeigen_gemeldet("projekt", antwort, klassen)

    antwort.update({
        "art": projekt.art,
        "auftraggeber": projekt.auftraggeber,
        "vertragsstand": projekt.vertragsstand,
        "vertrag_verweis": projekt.vertrag_verweis,
        "projektleitung": ({"id": None, "name": None} if projekt.projektleitung_id is None else
                           {"id": projekt.projektleitung_id,
                            "name": namen.get(projekt.projektleitung_id, UNBEKANNT)}),
        "darf_fuehren": rechte.darf_fuehren(ich.mitglied, projekt),
        # Das Formular "Beteiligen": Recht wie darf_fuehren, aber nicht vor dem Start (dann ueber den Plan).
        "darf_beteiligen": rechte.darf_fuehren(ich.mitglied, projekt) and von_hand_beteiligen(projekt.stand),
        # Das Formular "Vertrag": nur die Projektleitung, nur extern und erst ab `angenommen`.
        "darf_vertrag": rechte.darf_vertrag_setzen(ich.mitglied, projekt) and vertrag_setzbar(projekt),
        # Die Formulare "Angaben" (Projektleitung) und "Projektleitung" (Geschaeftsfuehrung): erst ab `angenommen`.
        "darf_pflegen": rechte.darf_angaben_pflegen(ich.mitglied, projekt) and pflegbar(projekt),
        "darf_projektleitung": rechte.darf_projektleitung_benennen(ich.mitglied) and pflegbar(projekt),
        "verlauf": verlauf_von(speicher, ich, projekt.id, namen, klassen),
    })
    return felder.zeigen_gemeldet("projekt", antwort, klassen)


def projekt_sicht(speicher: Speicher, ich: Eingeordnet, projekt: Projekt, klassen: frozenset[Klasse],
                  reihe: Rangfolge, abteilungen: dict[str, Abteilung],
                  mitglieder: dict[str, Mitglied]) -> tuple[dict, tuple[str, ...]]:
    """Das Projekt mit allen Einzelheiten, Rang und Herkunft, nur mit den Feldern aus `klassen`: die Antwort
    von `GET /v1/projekte/{id}` und je Projekt die Unterlage der Auskunft. Dazu die vertraulichen Felder mit
    Wert, die durchgingen; wer die Antwort ausliefert, haelt sie mit `zugriffe_festhalten` fest. Schreibt nichts.
    """
    from spaces.portfolio.dienst_rang import herkunft_felder, rang_felder  # baut auf diesem Modul auf

    namen = {m.id: m.name for m in mitglieder.values()}
    antwort, gemeldet = _projekt(speicher, ich, projekt, abteilungen, klassen, namen)
    antwort.update(felder.zeigen("rang", rang_felder(speicher, ich.org, reihe, projekt.id, namen), klassen))
    antwort.update(herkunft_felder(speicher, ich.org, projekt, mitglieder, abteilungen, klassen))
    return antwort, gemeldet


def _sofort(lauf: Callable[[], None]) -> None:
    lauf()


def im_faden(lauf: Callable[[], None]) -> None:
    """`starten` im Betrieb und in der Vorschau mit `--abo`: der Lauf geht in einen eigenen Daemon-Faden, nicht in
    die Anfrage.

    Ein Modell braucht fuer einen Schritt des Gespraechs, einen Prueflauf oder einen Plan bis zu
    Minuten; so wartet die Anfrage nicht darauf, und die Seite fragt den Stand nach.
    """
    threading.Thread(target=lauf, daemon=True).start()


class _RumpfGrenze:
    """Liest von keinem Rumpf mehr als `RUMPF_MAX` Bytes: Eine zu grosse oder unlesbare Content-Length endet sofort
    mit 413, ohne den Rumpf zu lesen; ohne (oder mit falscher) Angabe endet das Lesen knapp ueber der Grenze."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        laenge = next((wert for name, wert in scope["headers"] if name.lower() == b"content-length"), None)
        if laenge is not None and not (laenge.isdigit() and len(laenge) <= 9 and int(laenge) <= RUMPF_MAX):
            await _antwort(413, RUMPF_ZU_GROSS)(scope, receive, send)
            return
        gelesen = 0

        async def begrenzt() -> Message:
            nonlocal gelesen
            nachricht = await receive()
            if nachricht["type"] == "http.request":
                gelesen += len(nachricht.get("body", b""))
                if gelesen > RUMPF_MAX:
                    # fastapi.HTTPException: FastAPI reicht sie beim Lesen des Rumpfs unveraendert weiter.
                    raise HTTPException(status_code=413)
            return nachricht

        await self.app(scope, begrenzt, send)


def _datenbankfehler(f: BaseException) -> BaseException | None:
    """Der erste Fehler der Datenbank-Bibliothek in `f` und seinen Ursachen, sonst None. Importiert psycopg nicht:
    Ist es nicht geladen, kann auch keiner seiner Fehler unterwegs sein."""
    psycopg = sys.modules.get("psycopg")
    gesehen: set[int] = set()
    fehler: BaseException | None = f
    while psycopg is not None and fehler is not None and id(fehler) not in gesehen:
        if isinstance(fehler, psycopg.Error):
            return fehler
        gesehen.add(id(fehler))
        fehler = fehler.__cause__ or fehler.__context__
    return None


def unerwartet_festhalten(methode: str, pfad: str, f: BaseException) -> None:
    """Ein unerwarteter Fehler einer Anfrage, einmal im Log. Ein Fehler der Datenbank (auch als Ursache) kann Werte
    einer Zeile tragen (`DETAIL: Failing row contains (...)`): Von ihm stehen nur Art und SQLSTATE im Log, ohne Text
    und ohne Traceback. Jeder andere steht mit Traceback da."""
    db = _datenbankfehler(f)
    if db is None:
        log.error("Unerwarteter Fehler bei %s %s", methode, pfad, exc_info=f)
        return
    log.error("Fehler der Datenbank bei %s %s: %s, SQLSTATE %s", methode, pfad, type(db).__name__,
              getattr(db, "sqlstate", None) or "-")


class _Auffangen:
    """Faengt einen unerwarteten Fehler ab, bevor er Starlette und uvicorn erreicht: Die schrieben ihn sonst noch einmal
    mit Traceback ins Log (`ServerErrorMiddleware` wirft ihn nach der Antwort weiter), auch einen Fehler der Datenbank
    mit den Werten seiner Zeile. Hier steht er einmal im Log (`unerwartet_festhalten`), die Antwort ist 500 mit festem
    Satz. Hat die Antwort schon begonnen, geht das nicht mehr; dann geht der Fehler weiter wie bisher."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        begonnen = False

        async def senden(nachricht: Message) -> None:
            nonlocal begonnen
            if nachricht["type"] == "http.response.start":
                begonnen = True
            await send(nachricht)

        try:
            await self.app(scope, receive, senden)
        except Exception as f:
            if begonnen:
                raise
            unerwartet_festhalten(scope.get("method", ""), scope.get("path", ""), f)
            await _antwort(500, UNERWARTET)(scope, receive, send)


class _KeinZwischenspeicher:
    """Jede Antwort, die Wege unter /v1 wie die Seiten, auch Fehler: Die App speichert Antworten nach der Adresse
    und setzt den Kopf der Marke erst danach. `Cache-Control: no-store` (wenn die Antwort nichts Eigenes sagt) und
    `Vary` mit dem Kopf der Marke (angehaengt, nie doppelt) halten die Antwort einer Marke von jeder anderen fern."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def senden(nachricht: Message) -> None:
            if nachricht["type"] == "http.response.start":
                koepfe = MutableHeaders(scope=nachricht)
                koepfe.setdefault("Cache-Control", "no-store")
                vary = [t.strip() for wert in koepfe.getlist("Vary") for t in wert.split(",") if t.strip()]
                if KOPF_ORGANISATION.lower() not in (t.lower() for t in vary):
                    del koepfe["Vary"]
                    koepfe["Vary"] = ", ".join([*vary, KOPF_ORGANISATION])
            await send(nachricht)

        await self.app(scope, receive, senden)


# --- Die App ----------------------------------------------------------------------------------
def app_bauen(speicher: Speicher, wer: Callable[[Request], Angemeldet],
              uhr: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
              pruefer: Pruefer | None = None,
              starten: Callable[[Callable[[], None]], None] = _sofort,
              fuehrer: Fuehrer | None = None,
              planer: Planer | None = None,
              auskunft: Auskunft | None = None,
              seiten_offen: bool = True) -> FastAPI:
    """Die App. Ohne `pruefer` wird nichts bewertet, ohne `fuehrer` antwortet im Gespraech kein Agent,
    ohne `planer` entsteht kein Plan-Vorschlag, ohne `auskunft` antwortet `POST /v1/auskunft` mit 404.
    `starten` fuehrt einen Prueflauf, einen Schritt des Gespraechs oder einen Plan-Lauf aus; die Vorgabe
    sofort in der Anfrage, im Betrieb in einem eigenen Faden (`im_faden`). Die Auskunft laeuft immer in der
    Anfrage. `seiten_offen=False`: die Seiten und ihre Dateien verlangen dieselbe Anmeldung wie /v1."""
    # Erst hier: dienst_eingang, dienst_rang, dienst_gespraech, dienst_plan, dienst_verwaltung und
    # dienst_auskunft bauen auf diesem Modul auf (Ruempfe, Antworten, Fehler).
    from spaces.portfolio.dienst_auskunft import auskunft_wege
    from spaces.portfolio.dienst_eingang import eingang_wege
    from spaces.portfolio.dienst_gespraech import gespraech_wege
    from spaces.portfolio.dienst_plan import plan_wege, vorschlag_anstossen
    from spaces.portfolio.dienst_rang import rang_felder, rang_rechnen, rang_wege
    from spaces.portfolio.dienst_verwaltung import verwaltung_wege

    app = FastAPI(title="portfolio", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(_RumpfGrenze)
    app.add_middleware(_Auffangen)  # zuletzt angehaengt, also aussen: faengt auch, was in _RumpfGrenze geschieht
    app.add_middleware(_KeinZwischenspeicher)  # ganz aussen: auch die 413 und 500 der beiden darunter

    @app.exception_handler(Abgelehnt)
    async def abgelehnt(request: Request, f: Abgelehnt):
        return JSONResponse(status_code=f.status, content={"fehler": f.text}, headers=_ABGELEHNT[f.status][1])

    @app.exception_handler(_Fehler)
    async def fehler(request: Request, f: _Fehler):
        return _antwort(f.status, f.text)

    @app.exception_handler(NichtEingeordnet)
    async def nicht_eingeordnet(request: Request, f: NichtEingeordnet):
        return JSONResponse(status_code=403, content={"fehler": NICHT_EINGEORDNET, "anwaerter": f.anwaerter})

    @app.exception_handler(RequestValidationError)
    async def rumpf_falsch(request: Request, f: RequestValidationError):
        return _antwort(422, RUMPF_FALSCH)

    @app.exception_handler(NichtGefunden)
    async def nicht_gefunden(request: Request, f: NichtGefunden):
        return _antwort(404, NICHT_GEFUNDEN)

    @app.exception_handler(Doppelt)
    async def doppelt(request: Request, f: Doppelt):
        return _antwort(409, SCHON_DA)

    @app.exception_handler(Ungueltig)
    async def ungueltig(request: Request, f: Ungueltig):
        return _antwort(422, f"{f}." if str(f) else RUMPF_FALSCH)

    @app.exception_handler(Gesperrt)
    async def gesperrt(request: Request, f: Gesperrt):
        if f.grund in RECHT_GRUENDE:  # das Recht galt beim Pruefen, unter dem Schloss nicht mehr
            return _antwort(403, NICHT_ERLAUBT)
        satz = (GRUND_SATZ.get(f.grund) or GESPRAECH_GRUND_SATZ.get(f.grund) or PLAN_GRUND_SATZ.get(f.grund)
                or GRUND_SATZ["falscher_stand"])
        return _antwort(409, satz)

    @app.exception_handler(Unvollstaendig)
    async def unvollstaendig(request: Request, f: Unvollstaendig):
        fehlt = [FEHLT_SATZ[schluessel] for schluessel in f.fehlt]
        return JSONResponse(status_code=409, content={"fehler": f"Es fehlt noch: {', '.join(fehlt)}.",
                                                      "fehlt": fehlt})

    @app.exception_handler(Veraltet)
    async def veraltet(request: Request, f: Veraltet):
        return _antwort(409, VERALTET)

    @app.exception_handler(StarletteHTTPException)
    async def http_fehler(request: Request, f: StarletteHTTPException):
        return _antwort(f.status_code, _TEXT_JE_STATUS.get(f.status_code, "Diese Anfrage geht so nicht."))

    @app.exception_handler(Exception)
    async def unerwartet(request: Request, f: Exception):
        # Nur noch, wenn `_Auffangen` ihn nicht fangen konnte (die Antwort hatte schon begonnen).
        unerwartet_festhalten(request.method, request.url.path, f)
        return _antwort(500, UNERWARTET)

    def anmeldung(request: Request) -> Angemeldet:
        """Die Anmeldung aus `wer`, das Mitglied je Anfrage frisch aus dem Speicher: Ein Wechsel von Abteilung oder
        Stufe wirkt so in der naechsten Anfrage, auch wenn `wer` ein Mitglied von frueher traegt. Ohne Mitglied
        sucht der Dienst es ueber die Kennung; findet er keins, bleibt es None (Anwaerter oder unbekannt)."""
        ich = wer(request)
        if ich.mitglied is not None:
            mitglied = speicher.mitglied(ich.org, ich.mitglied.id)
        else:
            mitglied = speicher.mitglied_zu_kennung(ich.org, ich.kennung)
        return Angemeldet(ich.org, mitglied, ich.kennung)

    def ist_anwaerter(ich: Angemeldet) -> bool:
        return any(a.kennung == ich.kennung for a in speicher.anwaerter(ich.org))

    def angemeldet(request: Request) -> Eingeordnet:
        """Die Abhaengigkeit aller Wege ausser `/v1/ich` und `/v1/ich/melden`: nur Eingeordnete, sonst 403."""
        ich = anmeldung(request)
        if ich.mitglied is None:
            raise NichtEingeordnet(ist_anwaerter(ich))
        return Eingeordnet(ich.org, ich.mitglied, ich.kennung)

    def anteil_laden(ich: Eingeordnet, anteil_id: str) -> Anteil:
        anteil = speicher.anteil(ich.org, anteil_id)
        if anteil is None:
            raise _Fehler(404, NICHT_GEFUNDEN)
        return anteil

    def paket_laden(ich: Eingeordnet, paket_id: str) -> tuple[Arbeitspaket, Anteil]:
        paket = speicher.paket(ich.org, paket_id)
        if paket is None:
            raise _Fehler(404, NICHT_GEFUNDEN)
        return paket, anteil_laden(ich, paket.anteil_id)

    # --- Lesen ------------------------------------------------------------------------------
    @app.get("/v1/ich")
    def ich_lesen(ich: Angemeldet = Depends(anmeldung)):
        """Wer fragt; auch fuer einen Anwaerter oder eine Kennung, die sich noch nicht gemeldet hat."""
        m = ich.mitglied
        if m is None:
            return {"eingeordnet": False, "anwaerter": ist_anwaerter(ich),
                    "eingerichtet": speicher.eingerichtet(ich.org)}
        return {"eingeordnet": True, "anwaerter": False, "eingerichtet": True,  # ein Mitglied hat eine Organisation
                "mitglied": {"id": m.id, "name": m.name, "stufe": m.stufe,
                             "abteilung": _abteilung(abteilungen_von(speicher, ich), m.abteilung_id)}}

    @app.post("/v1/ich/melden", status_code=201)
    def ich_melden(rumpf: MeldenRumpf, ich: Angemeldet = Depends(anmeldung)):
        """Eine neue Person nennt ihren Namen und wartet dann als Anwaerter auf die Einordnung."""
        if ich.mitglied is not None:
            raise _Fehler(409, SCHON_EINGEORDNET)
        try:
            speicher.anwaerter_melden(ich.org, ich.kennung, rumpf.name, uhr())
        except NichtGefunden:  # die Organisation der Anfrage gibt es noch nicht (verwalten.py legt sie an)
            raise _Fehler(404, NICHT_EINGERICHTET) from None
        except Doppelt:
            raise _Fehler(409, SCHON_GEMELDET) from None
        except Gesperrt as f:
            if f.grund != "abgelehnt":
                raise
            raise _Fehler(409, MELDUNG_ABGELEHNT) from None
        return {"eingeordnet": False, "anwaerter": True}

    @app.get("/v1/abteilungen")
    def abteilungen_lesen(ich: Eingeordnet = Depends(angemeldet)):
        return [{"id": a.id, "name": a.name} for a in speicher.abteilungen(ich.org)]

    @app.get("/v1/portfolios/{abteilung_id}")
    def portfolio_lesen(abteilung_id: str, ich: Eingeordnet = Depends(angemeldet)):
        abteilungen = abteilungen_von(speicher, ich)
        if abteilung_id not in abteilungen:
            raise _Fehler(404, NICHT_GEFUNDEN)
        jetzt = uhr()
        reihe = rang_rechnen(speicher, ich.org, jetzt.date())  # einmal je Anfrage, nicht je Projekt
        namen = namen_von(speicher, ich)
        projekte = []
        for p in speicher.projekte_der_abteilung(ich.org, abteilung_id):
            if verborgen(ich.mitglied, p):  # fehlt ganz, wie ein unbekanntes
                continue
            klassen = klassen_fuer(speicher, ich, p)
            # Die kurze Form traegt kein vertrauliches Feld: nichts fuers Protokoll (sonst ein Eintrag je Laden).
            ansicht, gemeldet = _projekt(speicher, ich, p, abteilungen, klassen)
            if gemeldet:  # nie ungeprotokolliert ausliefern; wie die Unterlage der Auskunft (500)
                raise RuntimeError("Die kurze Form eines Projekts traegt ein vertrauliches Feld")
            projekte.append({**ansicht,
                             **felder.zeigen("rang", rang_felder(speicher, ich.org, reihe, p.id, namen), klassen)})
        return {"abteilung": _abteilung(abteilungen, abteilung_id), "projekte": projekte}

    def projekt_ansicht(ich: Eingeordnet, projekt: Projekt, weg: str) -> dict:
        """Das Projekt mit allen Einzelheiten, die `ich` sieht; liefert es den Verweis aus, steht das im Protokoll."""
        klassen = klassen_fuer(speicher, ich, projekt)
        jetzt = uhr()
        reihe = rang_rechnen(speicher, ich.org, jetzt.date())
        antwort, gemeldet = projekt_sicht(speicher, ich, projekt, klassen, reihe, abteilungen_von(speicher, ich),
                                          mitglieder_von(speicher, ich))
        zugriffe_festhalten(speicher, ich, projekt.id, gemeldet, weg, jetzt)
        return antwort

    @app.get("/v1/projekte/{projekt_id}")
    def projekt_lesen(projekt_id: str, ich: Eingeordnet = Depends(angemeldet)):
        projekt = sichtbares_projekt(speicher, ich, projekt_id)
        return projekt_ansicht(ich, projekt, f"/v1/projekte/{projekt.id}")

    # --- Schreiben: Ziel laden (404), Recht pruefen (403), dann der Speicher ------------------
    @app.post("/v1/projekte/{projekt_id}/anteile", status_code=201)
    def anteil_anlegen(projekt_id: str, rumpf: AnteilNeu, ich: Eingeordnet = Depends(angemeldet)):
        projekt = sichtbares_projekt(speicher, ich, projekt_id)
        erlaubt(rechte.darf_fuehren(ich.mitglied, projekt))
        neu = speicher.anteil_anlegen(ich.org, projekt.id, rumpf.abteilung_id, rumpf.start_monat,
                                      rumpf.end_monat, ich.mitglied.id, uhr())
        # Nur der Anteil geht hinaus, kein vertrauliches Feld: darum kein Eintrag im Protokoll.
        sicht, _ = _projekt(speicher, ich, projekt, abteilungen_von(speicher, ich),
                            klassen_fuer(speicher, ich, projekt))
        return next(a for a in sicht["anteile"] if a["id"] == neu.id)

    @app.post("/v1/projekte/{projekt_id}/vertrag")
    def vertrag_setzen(projekt_id: str, rumpf: VertragNeu, ich: Eingeordnet = Depends(angemeldet)):
        projekt = sichtbares_projekt(speicher, ich, projekt_id)
        erlaubt(rechte.darf_vertrag_setzen(ich.mitglied, projekt))
        try:
            neu = speicher.vertrag_setzen(ich.org, projekt.id, rumpf.stand, rumpf.verweis, ich.mitglied.id, uhr())
        except Gesperrt as f:
            satz = {"intern_ohne_vertrag": INTERN_OHNE_VERTRAG, "nicht_angenommen": VERTRAG_ERST_AB_ANGENOMMEN}
            if f.grund not in satz:
                raise
            raise _Fehler(409, satz[f.grund]) from None
        return projekt_ansicht(ich, neu, f"/v1/projekte/{neu.id}/vertrag")

    def erst_nach_der_annahme(schreiben: Callable[[], Projekt], satz: str) -> Projekt:
        """`schreiben` am Speicher; ist das Projekt noch ein Vorhaben, 409 mit `satz` statt des Plan-Satzes."""
        try:
            return schreiben()
        except Gesperrt as f:
            if f.grund != "nicht_angenommen":
                raise
            raise _Fehler(409, satz) from None

    @app.post("/v1/projekte/{projekt_id}/angaben")
    def angaben_pflegen(projekt_id: str, rumpf: AngabenPflege, ich: Eingeordnet = Depends(angemeldet)):
        projekt = sichtbares_projekt(speicher, ich, projekt_id)
        erlaubt(rechte.darf_angaben_pflegen(ich.mitglied, projekt))
        neu = erst_nach_der_annahme(
            lambda: speicher.angaben_pflegen(ich.org, projekt.id, rumpf.name, rumpf.termin, rumpf.auftraggeber,
                                             ich.mitglied.id, uhr()),
            PFLEGE_ERST_AB_ANGENOMMEN)
        return projekt_ansicht(ich, neu, f"/v1/projekte/{neu.id}/angaben")

    @app.post("/v1/projekte/{projekt_id}/projektleitung")
    def projektleitung_benennen(projekt_id: str, rumpf: ProjektleitungNeu, ich: Eingeordnet = Depends(angemeldet)):
        projekt = sichtbares_projekt(speicher, ich, projekt_id)
        erlaubt(rechte.darf_projektleitung_benennen(ich.mitglied))
        neu = erst_nach_der_annahme(
            lambda: speicher.projektleitung_benennen(ich.org, projekt.id, rumpf.mitglied_id, rumpf.begruendung,
                                                     ich.mitglied.id, uhr()),
            LEITUNG_ERST_AB_ANGENOMMEN)
        return projekt_ansicht(ich, neu, f"/v1/projekte/{neu.id}/projektleitung")

    def paket_antwort(ich: Eingeordnet, paket: Arbeitspaket, anteil: Anteil) -> dict:
        """Ein Paket, wie das Projekt seines Anteils es `ich` zeigt."""
        projekt = speicher.projekt(ich.org, anteil.projekt_id)
        if projekt is None:  # ein Anteil gehoert immer zu einem Projekt; geloescht wird nichts
            raise _Fehler(404, NICHT_GEFUNDEN)
        return _paket(paket, namen_von(speicher, ich), klassen_fuer(speicher, ich, projekt))

    @app.post("/v1/anteile/{anteil_id}/arbeitspakete", status_code=201)
    def paket_anlegen(anteil_id: str, rumpf: PaketNeu, ich: Eingeordnet = Depends(angemeldet)):
        anteil = anteil_laden(ich, anteil_id)
        erlaubt(rechte.darf_planen(ich.mitglied, anteil))
        neu = speicher.paket_anlegen(ich.org, anteil.id, rumpf.titel, rumpf.aufwand_pt, ich.mitglied.id, uhr())
        return paket_antwort(ich, neu, anteil)

    @app.put("/v1/arbeitspakete/{paket_id}/stand")
    def stand_setzen(paket_id: str, rumpf: StandNeu, ich: Eingeordnet = Depends(angemeldet)):
        paket, anteil = paket_laden(ich, paket_id)
        erlaubt(rechte.darf_stand_setzen(ich.mitglied, anteil))
        neu = speicher.paket_stand_setzen(ich.org, paket.id, rumpf.stand, ich.mitglied.id, uhr())
        return paket_antwort(ich, neu, anteil)

    @app.put("/v1/arbeitspakete/{paket_id}/aufwand")
    def aufwand_setzen(paket_id: str, rumpf: AufwandNeu, ich: Eingeordnet = Depends(angemeldet)):
        paket, anteil = paket_laden(ich, paket_id)
        erlaubt(rechte.darf_planen(ich.mitglied, anteil))
        neu = speicher.paket_aufwand_setzen(ich.org, paket.id, rumpf.aufwand_pt, ich.mitglied.id, uhr())
        return paket_antwort(ich, neu, anteil)

    def nach_annahme(org: str, projekt_id: str) -> None:
        if planer is not None:
            vorschlag_anstossen(speicher, planer, org, projekt_id, uhr, starten)

    eingang_wege(app, speicher, angemeldet, uhr, pruefer, starten, nach_annahme)
    rang_wege(app, speicher, angemeldet, uhr)
    gespraech_wege(app, speicher, angemeldet, uhr, fuehrer, starten)
    plan_wege(app, speicher, angemeldet, uhr, planer, starten)
    verwaltung_wege(app, speicher, angemeldet, uhr)
    auskunft_wege(app, speicher, angemeldet, uhr, auskunft)

    # --- Seiten: nur die Dateien aus SEITEN; leere Huellen, die Daten holt das Skript --------------
    # Offen ohne `wer` oder mit derselben Anmeldung wie /v1; eingeordnet muss niemand sein (melden geht ueber sie).
    dateien = {name: (WEB / name, art) for name, art in SEITEN.items()}  # fest, beim Bauen der App
    vm_chat = VM_CHAT

    def seiten_zutritt(request: Request) -> None:
        if not seiten_offen:
            wer(request)

    nur_angemeldet = [Depends(seiten_zutritt)]

    def seite(name: str) -> FileResponse:
        pfad, art = dateien[name]
        return FileResponse(pfad, media_type=art, headers=_SEITEN_KOEPFE)

    # vor /web/{datei}: die Datei steht nicht in SEITEN, sie kommt aus spaces/coding
    @app.get("/web/vm-chat.js", dependencies=nur_angemeldet)
    def seite_vm_chat():
        if not vm_chat.is_file():
            raise _Fehler(404, VM_CHAT_FEHLT)
        return FileResponse(vm_chat, media_type=_JS, headers=_SEITEN_KOEPFE)

    @app.get("/", dependencies=nur_angemeldet)
    def seite_portfolio():
        return seite("portfolio.html")

    @app.get("/projekt", dependencies=nur_angemeldet)
    def seite_projekt():
        return seite("projekt.html")

    @app.get("/eingang", dependencies=nur_angemeldet)
    def seite_eingang():
        return seite("eingang.html")

    @app.get("/rangfolge", dependencies=nur_angemeldet)
    def seite_rangfolge():
        return seite("rangfolge.html")

    @app.get("/hinweise", dependencies=nur_angemeldet)
    def seite_hinweise():
        return seite("hinweise.html")

    @app.get("/fragen", dependencies=nur_angemeldet)
    def seite_fragen():
        return seite("fragen.html")

    @app.get("/verwaltung", dependencies=nur_angemeldet)
    def seite_verwaltung():
        return seite("verwaltung.html")

    @app.get("/web/{datei}", dependencies=nur_angemeldet)
    def seite_datei(datei: str):
        if datei not in SEITEN:
            raise _Fehler(404, NICHT_GEFUNDEN)
        return seite(datei)

    @app.get("/gesund")
    def gesund():
        """Ohne Anmeldung und ohne Speicher: nur, dass der Dienst antwortet."""
        return {"gesund": True}

    return app


# --- Start ------------------------------------------------------------------------------------
ZEITGRENZEN = "-c lock_timeout=5000 -c statement_timeout=15000"  # Startoptionen jeder Verbindung (ms)
OHNE_ZUGANG_WARNUNG = ("Portfolio startet ohne gültige VIBEMIND_ZUGANG_URL: "
                       "der Dienst antwortet auf jede Anfrage mit 503.")


def parser_bauen() -> argparse.ArgumentParser:
    """Keine Angaben auf der Befehlszeile: alles kommt aus der Umgebung, Geheimnisse aus Dateien."""
    return argparse.ArgumentParser(prog="python -m spaces.portfolio.dienst",
                                   description="Der Portfolio-Space als Dienst; Einstellungen siehe einstellungen.py.")


def main(argv: list[str] | None = None) -> int:
    """Liest die Einstellungen, oeffnet den Pool, baut den Einlass einmal je Prozess und startet uvicorn ohne
    Zugriffslog (es schriebe Wege und Abfragen mit). Mit Abo-Einstellungen bewerten, fuehren, planen und antworten
    `AboPruefer`, `AboFuehrer`, `AboPlaner` und `AboAuskunft` ueber einen Anschluss, die Laeufe in einem eigenen
    Faden; ohne gibt es keine Laeufe des Agenten. Scheitert der Start an den Einstellungen: eine Zeile auf
    stderr, Rueckgabe 2. Der Pool wird beim Beenden geschlossen."""
    import psycopg_pool
    import uvicorn

    from spaces.portfolio.abo_pruefer import AboPruefer
    from spaces.portfolio.auskunft import AboAuskunft
    from spaces.portfolio.einstellungen import Einstellungen
    from spaces.portfolio.gespraech import AboFuehrer
    from spaces.portfolio.pg_speicher import PgSpeicher
    from spaces.portfolio.plan import AboPlaner
    from spaces.portfolio.zutritt import DIENST, wer_bauen
    from spaces.zugang import einlass

    parser_bauen().parse_args(argv)
    try:
        e = Einstellungen.aus_umgebung(os.environ)
    except ValueError as fehler:  # die Meldung nennt nur den Namen der Einstellung
        sys.stderr.write(f"portfolio: Start abgebrochen: {fehler}\n")
        sys.stderr.flush()
        return 2
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    zugang = einlass.einstellungen_lesen(os.environ, DIENST)
    if not zugang.vollstaendig:  # ohne Wert und ohne Pfad: nur, dass die Adresse fehlt oder nicht gilt
        log.warning(OHNE_ZUGANG_WARNUNG)
    teile: dict = {}
    if e.abo is not None:
        teile = {"pruefer": AboPruefer(e.abo), "fuehrer": AboFuehrer(e.abo), "planer": AboPlaner(e.abo),
                 "auskunft": AboAuskunft(e.abo), "starten": im_faden}
    # Zeitgrenzen je Verbindung: eine belegte Sperre nach 5 s, eine haengende Anweisung nach 15 s.
    pool = psycopg_pool.ConnectionPool(e.dsn, min_size=1, max_size=4, open=True, kwargs={"options": ZEITGRENZEN})
    try:
        speicher = PgSpeicher(pool)
        wer = wer_bauen(einlass.Einlass(zugang), e.organisation, speicher)
        app = app_bauen(speicher, wer, seiten_offen=False, **teile)
        log.info("Portfolio startet: %s:%d, %s", e.host, e.port,
                 "mit dem Agenten" if teile else "ohne Läufe des Agenten")
        uvicorn.run(app, host=e.host, port=e.port, access_log=False, server_header=False)
    finally:
        pool.close()
    return 0


if __name__ == "__main__":
    # Als `python -m` laeuft diese Datei als `__main__`; zutritt.py wirft aber `Abgelehnt` aus
    # `spaces.portfolio.dienst`. Darum startet das Modul unter seinem eigenen Namen, damit App,
    # Fehlerbilder und Zutritt dieselben Klassen sehen.
    from spaces.portfolio.dienst import main as _main

    sys.exit(_main())
