"""Der Speicher in Postgres: `PgSpeicher` ueber das Schema `portfolio` (db/001_portfolio.sql).

Muster: spaces/abrechnung/pg_speicher.py. Jeder Aufruf ist genau eine Transaktion auf einer Verbindung aus
dem Pool, den der Dienst von aussen baut.

Die Regeln stehen nur in speicher.py. Ein schreibender Aufruf laedt den Teil der Organisation, den der Kern
dafuer braucht, in einen `_Bestand` und laesst die Methode von `SpeicherImGedaechtnis` darauf laufen,
unveraendert: dieselben Pruefungen in derselben Reihenfolge, dieselben Fehler und Texte, dieselben
Verlaufseintraege. Danach haelt er fest, was sich im Bestand geaendert hat, in derselben Transaktion: neue
Zeilen als INSERT, geaenderte als UPDATE, Eintraege der Verlaeufe nur angehaengt. Ein Anwaerter, der im
Gedaechtnis aus der Liste der Wartenden faellt, bekommt hier den Stand `eingeordnet` oder `abgelehnt`
(geloescht wird nie). Ein UPDATE, das nichts aendert, wird nie geschickt.

Was der Speicher im Gedaechtnis unter seinem einen Schloss tut, ist hier eine Transaktion in READ COMMITTED,
die vor dem ersten Lesen die Zeile der Organisation sperrt (FOR UPDATE). Schreibende Aufrufe derselben
Organisation laufen so nacheinander, und jeder sieht alles, was die vorigen festgeschrieben haben: Die
letzte Geschaeftsfuehrung, eindeutige Namen der Abteilungen, ein Pruefauftrag zur Zeit und die fortlaufenden
Kurzzeichen halten wie im Gedaechtnis. Die Sperre gilt der Zeile `organisation`, weil die Dienst-Rolle
Anteile und alles, woran nur angehaengt wird, nicht sperren darf. Die Aufrufe, die eine Organisation anlegen
koennen (erste Geschaeftsfuehrung und die zum Befuellen), legen ihre Zeile vor der Sperre an. Lesen sperrt
nichts.

Wirft der Kern, nachdem er etwas festgehalten hat (ein abgelaufener Pruefauftrag wird gescheitert gesetzt,
ein Pruefauftrag zu geaenderten Angaben verworfen), bleibt das Festgehaltene wie im Gedaechtnis stehen: Der
Fehler kommt erst nach dem Festschreiben. Jeder andere Fehler rollt alles zurueck.

Geladen wird je Aufruf: Organisation (Schwelle), Abteilungen, Mitglieder, Ziele, wartende Anwaerter und die
letzte Ablehnung je Kennung; geht der Aufruf um ein Projekt (auch ueber Anteil, Paket, Beleg, Pruefauftrag
oder Plan), dazu dessen Zeile, Einreichung, Belege, Anteile, Pakete, Pruefauftraege, die juengste Bewertung,
Vorziehen und Plaene; geht er um ein Gespraech, dieses mit seinen Nachrichten; beginnt eine Person ein
Gespraech, ihre offenen Gespraeche. Verlaeufe, Zugriffe, Entscheidungen und Kapazitaeten liest kein
schreibender Aufruf des Kerns; sie werden nur angehaengt oder ersetzt. Mehr liest der Kern nicht: Jede seiner
Methoden sucht nur in dem Projekt oder den Gespraechen, um die es geht (welche Methode was braucht, steht
bei `_Umfang`).

Gespraeche und Plaene: Die letzte Bestaetigung eines Plans legt Anteile und Pakete an, setzt Projekt und Plan
und schreibt den Verlauf in derselben Transaktion unter derselben Sperre; zwei letzte Bestaetigungen laufen
nacheinander, und fuer die zweite gilt der Plan schon. Ebenso nimmt ein Gespraech je Schritt genau eine
Nachricht an. Wer ein Gespraech oder einen Plan liest, sperrt erst dessen Zeile zum Teilen (FOR SHARE) und
liest dann die Nachrichten oder Anteile: Ein Aufruf, der diese aendert, aendert immer auch die Zeile, also
passen beide zueinander. Nachrichten haben keine eigene Spalte `org`; jede Anweisung auf sie geht ueber ihr
Gespraech in der Organisation.

Laeufe: Eine Buchung ist eine einzige Anweisung (INSERT ... ON CONFLICT DO UPDATE ... WHERE zahl < Grenze) auf
der Zeile je Organisation, Lauf und Tag (UTC). Zwei Buchungen zugleich warten aufeinander; ist die Grenze
erreicht, aendert die Anweisung nichts, und `LaufErschoepft` folgt.

Kennungen sind 32 kleine Hex-Zeichen; eine Kennung in anderer Form ist unbekannt und erreicht die Datenbank
nie. Zeitpunkte kommen in UTC zurueck.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from copy import copy
from dataclasses import asdict, dataclass, fields, replace
from datetime import date, datetime, timezone
from typing import Any, Literal, LiteralString, TypeVar

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from spaces.portfolio.bewertung import SCHWELLE_VORGABE, Bewertung, KriteriumUrteil, SichtUrteil
from spaces.portfolio.eingang import Angaben, AufwandsAngabe, Beleg, Einreichung
from spaces.portfolio.gespraech import Entwurf, EntwurfBeleg, Gespraech, Nachricht
from spaces.portfolio.lauf import GRENZE, Lauf, LaufErschoepft
from spaces.portfolio.modell import (
    Abteilung,
    Anlass,
    Anteil,
    Anwaerter,
    Arbeitspaket,
    Art,
    Entscheidung,
    EntscheidungsArt,
    Kapazitaet,
    Mitglied,
    OrgEintrag,
    PaketStand,
    PlanAnteil,
    PlanPaket,
    PlanVorschlag,
    Projekt,
    ProjektStand,
    Pruefauftrag,
    Sicht,
    Stufe,
    Vertragsstand,
    VerlaufsEintrag,
    Vorziehen,
    Ziel,
    Zugriff,
    hat_nullzeichen,
)
from spaces.portfolio.speicher import (
    _ORG_VERLAUF_MAX,
    _ZUGRIFFE_MAX,
    Doppelt,
    Gesperrt,
    NichtGefunden,
    SpeicherImGedaechtnis,
    Ungueltig,
    Unvollstaendig,
    Veraltet,
    _Bestand,
    _lauf_schluessel,
    hoechstens_pruefen,
)

# Spalten je Tabelle, in der Reihenfolge der SQL-Datei; tests/test_schema.py haelt beide gleich.
SPALTEN: dict[str, tuple[str, ...]] = {
    "organisation": ("org", "schwelle"),
    "abteilung": ("id", "org", "name", "folge"),
    "mitglied": ("id", "org", "name", "abteilung_id", "stufe", "zugang_kennung", "folge"),
    "anwaerter": ("id", "org", "kennung", "name", "gemeldet_am", "stand", "entschieden_am", "folge"),
    "ziel": ("id", "org", "text", "beendet_am", "folge"),
    "projekt": ("id", "org", "name", "stand", "art", "auftraggeber", "projektleitung_id", "eingereicht_von_id",
                "eingereicht_am", "vertragsstand", "termin", "vertrag_verweis", "folge"),
    "anteil": ("id", "org", "projekt_id", "abteilung_id", "start_monat", "end_monat", "folge"),
    "arbeitspaket": ("id", "org", "anteil_id", "titel", "aufwand_pt", "stand", "erledigt_von_id", "erledigt_am",
                     "auftrag_id", "folge"),
    "verlauf": ("folge", "id", "org", "projekt_id", "zeit", "urheber_id", "art", "alt", "neu"),
    "org_verlauf": ("folge", "id", "org", "zeit", "urheber_id", "art", "alt", "neu"),
    "zugriff": ("folge", "id", "org", "zeit", "mitglied_id", "projekt_id", "feld", "weg"),
    "einreichung": ("projekt_id", "org", "name", "art", "auftraggeber", "ziel", "nutzen", "profiteure",
                    "abbruchkriterien", "wunschtermin", "aufwaende", "folge_bei_verzug", "risiken", "ziel_id",
                    "bestaetigt", "geaendert_am"),
    "beleg": ("id", "org", "projekt_id", "kurz", "zu", "beschreibung", "verweis", "angelegt_am", "zurueckgezogen_am",
              "gesehen_von_id", "gesehen_am", "folge"),
    "pruefauftrag": ("id", "org", "projekt_id", "anlass", "verlangt_von_id", "angaben_stand", "angelegt_am", "stand",
                     "grund", "beendet_am", "folge"),
    "bewertung": ("id", "org", "projekt_id", "zeit", "angaben_stand", "raster_version", "sichten", "prozent",
                  "empfehlung", "anlass", "verlangt_von_id", "folge"),
    "entscheidung": ("id", "org", "projekt_id", "zeit", "art", "von_id", "begruendung", "ueberstimmt", "prozent",
                     "schwelle", "folge"),
    "vorziehen": ("id", "org", "projekt_id", "gesetzt_von_id", "gesetzt_am", "grund", "entfernt_von_id",
                  "entfernt_am", "entfernt_grund", "folge"),
    "kapazitaet": ("org", "abteilung_id", "monat", "tage", "gesetzt_von_id", "gesetzt_am"),
    "gespraech": ("id", "org", "mitglied_id", "begonnen_am", "stand", "entwurf", "vorhaben_id", "wartet_seit",
                  "folge"),
    "gespraech_nachricht": ("gespraech_id", "platz", "rolle", "text", "zeit"),
    "plan": ("id", "org", "projekt_id", "stand", "begruendung", "ganz_bestaetigt_von_id", "ganz_bestaetigt_am",
             "verworfen_grund", "angelegt_am", "folge"),
    "plan_anteil": ("plan_id", "org", "platz", "abteilung_id", "start_monat", "end_monat", "pakete",
                    "bestaetigt_von_id", "bestaetigt_am"),
    "lauf": ("org", "lauf", "tag", "zahl"),
}
# Was der Kern wirft, nachdem er schon etwas festgehalten haben kann; das Festgehaltene bleibt.
_FEHLER_DES_KERNS = (NichtGefunden, Doppelt, Ungueltig, Gesperrt, Unvollstaendig, Veraltet, LaufErschoepft)
_KENNUNG = re.compile(r"[0-9a-f]{32}")
Reihe = dict[str, Any]
E = TypeVar("E")


def _ist_kennung(wert: object) -> bool:
    """Genau 32 kleine Hex-Zeichen; jede andere Form ist keine Kennung und wird nie nachgefragt."""
    return isinstance(wert, str) and _KENNUNG.fullmatch(wert) is not None


def _utc(zeit: datetime) -> datetime:
    return zeit.astimezone(timezone.utc)


def _utc_oder_nichts(zeit: datetime | None) -> datetime | None:
    return None if zeit is None else _utc(zeit)


def _alle(conn: psycopg.Connection, satz: LiteralString, werte: Sequence[object]) -> list[Reihe]:
    return conn.cursor(row_factory=dict_row).execute(satz, werte).fetchall()


def _eine(conn: psycopg.Connection, satz: LiteralString, werte: Sequence[object]) -> Reihe | None:
    return conn.cursor(row_factory=dict_row).execute(satz, werte).fetchone()


def _viele(conn: psycopg.Connection, satz: LiteralString, reihen: Sequence[Sequence[object]]) -> None:
    if reihen:
        with conn.cursor() as cur:
            cur.executemany(satz, reihen)


# --- Zeilen zu Datenklassen ------------------------------------------------------------------

def _abteilung(r: Reihe) -> Abteilung:
    return Abteilung(r["id"], r["name"])


def _mitglied(r: Reihe) -> Mitglied:
    return Mitglied(r["id"], r["name"], r["abteilung_id"], r["stufe"], r["zugang_kennung"])


def _anwaerter(r: Reihe) -> Anwaerter:
    return Anwaerter(r["id"], r["kennung"], r["name"], _utc(r["gemeldet_am"]))


def _ziel(r: Reihe) -> Ziel:
    return Ziel(r["id"], r["text"], _utc_oder_nichts(r["beendet_am"]))


def _projekt(r: Reihe) -> Projekt:
    return Projekt(r["id"], r["name"], r["stand"], r["art"], r["auftraggeber"], r["projektleitung_id"],
                   r["eingereicht_von_id"], _utc(r["eingereicht_am"]), r["vertragsstand"], r["termin"],
                   r["vertrag_verweis"])


def _anteil(r: Reihe) -> Anteil:
    return Anteil(r["id"], r["projekt_id"], r["abteilung_id"], r["start_monat"], r["end_monat"])


def _paket(r: Reihe) -> Arbeitspaket:
    return Arbeitspaket(r["id"], r["anteil_id"], r["titel"], r["aufwand_pt"], r["stand"], r["erledigt_von_id"],
                        _utc_oder_nichts(r["erledigt_am"]), r["auftrag_id"])


def _eintrag(r: Reihe) -> VerlaufsEintrag:
    return VerlaufsEintrag(r["id"], r["projekt_id"], _utc(r["zeit"]), r["urheber_id"], r["art"], r["alt"], r["neu"])


def _org_eintrag(r: Reihe) -> OrgEintrag:
    return OrgEintrag(r["id"], _utc(r["zeit"]), r["urheber_id"], r["art"], r["alt"], r["neu"])


def _zugriff(r: Reihe) -> Zugriff:
    return Zugriff(r["id"], _utc(r["zeit"]), r["mitglied_id"], r["projekt_id"], r["feld"], r["weg"])


def _einreichung(r: Reihe) -> Einreichung:
    angaben = Angaben(name=r["name"], art=r["art"], auftraggeber=r["auftraggeber"], ziel=r["ziel"],
                      nutzen=r["nutzen"], profiteure=r["profiteure"], abbruchkriterien=r["abbruchkriterien"],
                      wunschtermin=r["wunschtermin"],
                      aufwaende=tuple(AufwandsAngabe(a["abteilung_id"], a["aufwand_pt"], a["start_monat"],
                                                     a["end_monat"]) for a in r["aufwaende"]),
                      folge_bei_verzug=r["folge_bei_verzug"], risiken=r["risiken"], ziel_id=r["ziel_id"])
    return Einreichung(r["projekt_id"], angaben, r["bestaetigt"], _utc(r["geaendert_am"]))


def _beleg(r: Reihe) -> Beleg:
    return Beleg(r["id"], r["projekt_id"], r["kurz"], r["zu"], r["beschreibung"], r["verweis"],
                 _utc(r["angelegt_am"]), _utc_oder_nichts(r["zurueckgezogen_am"]), r["gesehen_von_id"],
                 _utc_oder_nichts(r["gesehen_am"]))


def _auftrag(r: Reihe) -> Pruefauftrag:
    return Pruefauftrag(r["id"], r["projekt_id"], r["anlass"], r["verlangt_von_id"], r["angaben_stand"],
                        _utc(r["angelegt_am"]), r["stand"], r["grund"], _utc_oder_nichts(r["beendet_am"]))


def _bewertung(r: Reihe) -> Bewertung:
    sichten = tuple(SichtUrteil(s["sicht"], tuple(KriteriumUrteil(k["schluessel"], k["punkte"], k["begruendung"],
                                                                  tuple(k["belege"])) for k in s["kriterien"]),
                                s["urteil"], tuple(s["todos"])) for s in r["sichten"])
    return Bewertung(r["id"], r["projekt_id"], _utc(r["zeit"]), r["angaben_stand"], r["raster_version"], sichten,
                     r["prozent"], r["empfehlung"], r["anlass"], r["verlangt_von_id"])


def _entscheidung(r: Reihe) -> Entscheidung:
    return Entscheidung(r["id"], r["projekt_id"], _utc(r["zeit"]), r["art"], r["von_id"], r["begruendung"],
                        r["ueberstimmt"], r["prozent"], r["schwelle"])


def _vorziehen(r: Reihe) -> Vorziehen:
    return Vorziehen(r["id"], r["projekt_id"], r["gesetzt_von_id"], _utc(r["gesetzt_am"]), r["grund"],
                     r["entfernt_von_id"], _utc_oder_nichts(r["entfernt_am"]), r["entfernt_grund"])


def _kapazitaet(r: Reihe) -> Kapazitaet:
    return Kapazitaet(r["abteilung_id"], r["monat"], r["tage"], r["gesetzt_von_id"], _utc(r["gesetzt_am"]))


def _plan_anteil(r: Reihe) -> PlanAnteil:
    return PlanAnteil(r["abteilung_id"], r["start_monat"], r["end_monat"],
                      tuple(PlanPaket(p["titel"], p["aufwand_pt"], p["fuer_space"]) for p in r["pakete"]),
                      r["bestaetigt_von_id"], _utc_oder_nichts(r["bestaetigt_am"]))


def _plan(r: Reihe, anteile: Sequence[PlanAnteil]) -> PlanVorschlag:
    return PlanVorschlag(r["id"], r["projekt_id"], r["stand"], tuple(anteile), r["begruendung"],
                         r["ganz_bestaetigt_von_id"], _utc_oder_nichts(r["ganz_bestaetigt_am"]),
                         r["verworfen_grund"], _utc(r["angelegt_am"]))


def _nachricht(r: Reihe) -> Nachricht:
    return Nachricht(r["rolle"], r["text"], _utc(r["zeit"]))


def _entwurf(d: dict[str, Any]) -> Entwurf:
    """Der Entwurf aus seiner Form in `_entwurf_json`; fehlende Schluessel (`{}`, wie die Spalte anfaengt)
    haben den Wert eines leeren Entwurfs."""
    termin = d.get("wunschtermin")
    return Entwurf(**{**d, "wunschtermin": None if termin is None else date.fromisoformat(termin),
                      "aufwaende": tuple(AufwandsAngabe(a["abteilung_id"], a["aufwand_pt"], a["start_monat"],
                                                        a["end_monat"]) for a in d.get("aufwaende", ())),
                      "belege": tuple(EntwurfBeleg(x["zu"], x["beschreibung"], x["verweis"])
                                      for x in d.get("belege", ()))})


def _entwurf_json(e: Entwurf) -> Jsonb:
    """Ein Objekt mit allen Feldern des Entwurfs; der Wunschtermin als `JJJJ-MM-TT`."""
    werte = asdict(e)
    werte["wunschtermin"] = None if e.wunschtermin is None else e.wunschtermin.isoformat()
    return Jsonb(werte)


def _gespraech(r: Reihe, nachrichten: Sequence[Nachricht]) -> Gespraech:
    return Gespraech(r["id"], r["mitglied_id"], _utc(r["begonnen_am"]), r["stand"], tuple(nachrichten),
                     _entwurf(r["entwurf"]), r["vorhaben_id"], _utc_oder_nichts(r["wartet_seit"]))


def _gespraeche_aus(koepfe: list[Reihe], reihen: list[Reihe]) -> dict[str, Gespraech]:
    """Gespraeche in der Reihenfolge von `koepfe`, je Gespraech die Nachrichten aus `reihen` (nach `platz`)."""
    nachrichten: dict[str, list[Nachricht]] = {}
    for r in reihen:
        nachrichten.setdefault(r["gespraech_id"], []).append(_nachricht(r))
    return {r["id"]: _gespraech(r, nachrichten.get(r["id"], ())) for r in koepfe}


def _plaene_aus(koepfe: list[Reihe], reihen: list[Reihe]) -> dict[str, PlanVorschlag]:
    """Plaene in der Reihenfolge von `koepfe`, je Plan die Anteile aus `reihen` (nach `platz`)."""
    anteile: dict[str, list[PlanAnteil]] = {}
    for r in reihen:
        anteile.setdefault(r["plan_id"], []).append(_plan_anteil(r))
    return {r["id"]: _plan(r, anteile.get(r["id"], ())) for r in koepfe}


def _neueste_zuerst(werte: list[E], zeit: Callable[[E], datetime]) -> list[E]:
    """Wie im Gedaechtnis: nach der Zeit, die neueste zuerst; bei gleicher Zeit das spaeter angelegte zuerst."""
    return sorted(reversed(werte), key=zeit, reverse=True)


def _json(werte: Sequence[object]) -> Jsonb:
    """Datenklassen als Liste von Objekten (Tupel werden Listen); `_einreichung`, `_bewertung` und
    `_plan_anteil` machen daraus wieder dieselben Datenklassen."""
    return Jsonb([asdict(w) for w in werte])  # type: ignore[call-overload]


def _angaben_werte(a: Angaben) -> tuple[object, ...]:
    """Die Angaben einer Einreichung in der Reihenfolge der Spalten von `name` bis `ziel_id`."""
    return (a.name, a.art, a.auftraggeber, a.ziel, a.nutzen, a.profiteure, a.abbruchkriterien, a.wunschtermin,
            _json(a.aufwaende), a.folge_bei_verzug, a.risiken, a.ziel_id)


def _ohne_bestaetigung(a: PlanAnteil) -> PlanAnteil:
    return replace(a, bestaetigt_von_id=None, bestaetigt_am=None)


# --- Vorher und nachher ----------------------------------------------------------------------

def _abbild(b: _Bestand) -> _Bestand:
    """Der Bestand mit eigenen Dicts und Listen. Ihre Werte sind unveraenderliche Datenklassen, die der Kern
    nur ersetzt; so bleibt das Abbild, wie es war, waehrend der Kern den Bestand aendert."""
    return _Bestand(**{f.name: copy(getattr(b, f.name)) for f in fields(_Bestand)})


def _unterschied(vorher: dict[Any, E], nachher: dict[Any, E]) -> tuple[list[E], list[E], list[E]]:
    """Neu, geaendert und weggefallen, jeweils in der Reihenfolge des Anlegens."""
    neu = [w for k, w in nachher.items() if k not in vorher]
    geaendert = [w for k, w in nachher.items() if k in vorher and vorher[k] != w]
    weg = [w for k, w in vorher.items() if k not in nachher]
    return neu, geaendert, weg


def _angehaengt(vorher: list[E], nachher: list[E], was: str) -> list[E]:
    """Die neuen Eintraege einer Liste, an der der Kern nur anhaengt."""
    if nachher[:len(vorher)] != vorher:
        raise RuntimeError("PgSpeicher: Daran wird nur angehaengt.", was)
    return nachher[len(vorher):]


def _nur_neu(geaendert: list[object], weg: list[object], was: str) -> None:
    """Was einmal angelegt ist, aendert der Kern hier nie und loescht er nie."""
    if geaendert or weg:
        raise RuntimeError("PgSpeicher: Das wird nur angelegt.", was)


def _verlauf_schreiben(conn: psycopg.Connection, org: str, eintraege: Sequence[VerlaufsEintrag]) -> None:
    _viele(conn, "insert into portfolio.verlauf (id, org, projekt_id, zeit, urheber_id, art, alt, neu)"
                 " values (%s, %s, %s, %s, %s, %s, %s, %s)",
           [(e.id, org, e.projekt_id, e.zeit, e.urheber_id, e.art, e.alt, e.neu) for e in eintraege])


@dataclass(frozen=True)
class _Umfang:
    """Was ein schreibender Aufruf ausser der Organisation laedt. Mit `anlegen` entsteht die Organisation, wenn
    es sie nicht gibt.

    - `projekt`, `anteil`, `paket`, `beleg`, `auftrag`, `plan`: das Projekt, gefunden ueber eine Kennung dieser
      Art, mit allem, was daran haengt (auch seinen Plaenen). Plan-Aufrufe suchen nur in den Plaenen dieses
      Projekts, die letzte Bestaetigung nur in seinen Anteilen.
    - `gespraech`: das Gespraech mit seinen Nachrichten (Nachricht, Antwort, Scheitern, Uebernehmen). Das
      Uebernehmen legt ein neues Projekt an und liest dafuer sonst nur Mitglieder, Ziele und Abteilungen.
    - `offene_gespraeche`: die offenen Gespraeche der Person `kennung` mit ihren Nachrichten (Beginnen sucht
      nur dort ein leeres).
    - ohne Art: nur die Organisation.
    """

    art: Literal["", "projekt", "anteil", "paket", "beleg", "auftrag", "plan", "gespraech",
                 "offene_gespraeche"] = ""
    kennung: object = None
    anlegen: bool = False


_ORG = _Umfang()
_ANLEGEN = _Umfang(anlegen=True)


def _projekt_umfang(projekt_id: object) -> _Umfang:
    return _Umfang("projekt", projekt_id)


class _Schritt(SpeicherImGedaechtnis):
    """Der Speicher im Gedaechtnis ueber genau dem Bestand, den eine Transaktion geladen hat (oder keinem,
    wenn es die Organisation nicht gibt). Er prueft und aendert ihn genau wie sonst."""

    def __init__(self, org: str, bestand: _Bestand | None) -> None:
        super().__init__()
        if bestand is not None:
            self._orgs[org] = bestand

    def bestand_von(self, org: str) -> _Bestand | None:
        return self._orgs.get(org)


class PgSpeicher:
    """`Speicher` ueber einen `psycopg_pool.ConnectionPool`. Jede Methode ist eine Transaktion."""

    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    @contextmanager
    def _lesen(self) -> Iterator[psycopg.Connection]:
        with self._pool.connection() as conn:
            yield conn

    # --- schreiben: laden, den Kern laufen lassen, festhalten -----------------------------------

    def _schreiben(self, org: str, umfang: _Umfang, jetzt: datetime | None,
                   schritt: Callable[[SpeicherImGedaechtnis], E]) -> E:
        """Eine Transaktion: Organisation sperren, Bestand laden, `schritt` auf dem Speicher im Gedaechtnis
        ueber diesem Bestand, dann festhalten, was sich geaendert hat. `jetzt` braucht nur das Einordnen
        eines Anwaerters (wann er entschieden wurde)."""
        fehler: Exception | None = None
        with self._pool.connection() as conn:
            conn.execute("set transaction isolation level read committed")
            angelegt = False
            if umfang.anlegen:
                angelegt = conn.execute(
                    "insert into portfolio.organisation (org, schwelle) values (%s, %s)"
                    " on conflict (org) do nothing", (org, SCHWELLE_VORGABE)).rowcount == 1
            zeile = _eine(conn, "select schwelle from portfolio.organisation where org = %s for update", (org,))
            bestand = None if zeile is None else self._laden(conn, org, int(zeile["schwelle"]), umfang)
            vorher = None if bestand is None else _abbild(bestand)
            kern = _Schritt(org, bestand)
            try:
                ergebnis = schritt(kern)
            except _FEHLER_DES_KERNS as f:
                if angelegt:
                    raise  # die Organisation entsteht nur mit dem Aufruf; der Kern hat vorher nichts geaendert
                fehler = f
            nachher = kern.bestand_von(org)
            if nachher is not None:
                self._festhalten(conn, org, vorher, nachher, jetzt)
        if fehler is not None:
            raise fehler
        return ergebnis

    def _laden(self, conn: psycopg.Connection, org: str, schwelle: int, umfang: _Umfang) -> _Bestand:
        b = _Bestand(schwelle=schwelle)
        b.abteilungen = {r["id"]: _abteilung(r) for r in _alle(
            conn, "select id, name from portfolio.abteilung where org = %s order by folge", (org,))}
        b.mitglieder = {r["id"]: _mitglied(r) for r in _alle(
            conn, "select id, name, abteilung_id, stufe, zugang_kennung from portfolio.mitglied"
                  " where org = %s order by folge", (org,))}
        b.ziele = {r["id"]: _ziel(r) for r in _alle(
            conn, "select id, text, beendet_am from portfolio.ziel where org = %s order by folge", (org,))}
        b.anwaerter = {r["id"]: _anwaerter(r) for r in _alle(
            conn, "select id, kennung, name, gemeldet_am from portfolio.anwaerter"
                  " where org = %s and stand = 'wartet' order by folge", (org,))}
        # Im Gedaechtnis die letzte Ablehnung je Kennung; hier die juengste Zeile mit `abgelehnt`.
        b.abgelehnt = {r["kennung"]: _utc(r["entschieden_am"]) for r in _alle(
            conn, "select kennung, max(entschieden_am) as entschieden_am from portfolio.anwaerter"
                  " where org = %s and stand = 'abgelehnt' group by kennung", (org,))}
        projekt_id = self._projekt_zu(conn, org, umfang)
        if projekt_id is not None:
            self._projekt_laden(conn, org, projekt_id, b)
        if umfang.art == "gespraech" and _ist_kennung(umfang.kennung):
            b.gespraeche = self._gespraeche(conn, org, umfang.kennung)
        elif umfang.art == "offene_gespraeche" and _ist_kennung(umfang.kennung):
            b.gespraeche = _gespraeche_aus(
                _alle(conn, "select id, mitglied_id, begonnen_am, stand, entwurf, vorhaben_id, wartet_seit"
                            " from portfolio.gespraech where org = %s and mitglied_id = %s and stand = 'offen'"
                            " order by folge for share", (org, umfang.kennung)),
                _alle(conn, "select gespraech_id, rolle, text, zeit from portfolio.gespraech_nachricht"
                            " where gespraech_id in (select id from portfolio.gespraech where org = %s"
                            " and mitglied_id = %s and stand = 'offen') order by gespraech_id, platz",
                      (org, umfang.kennung)))
        return b

    @staticmethod
    def _projekt_zu(conn: psycopg.Connection, org: str, umfang: _Umfang) -> str | None:
        """Die Kennung des Projekts, um das es geht; None, wenn es keins gibt (dann findet der Kern nichts).
        Anteile, Pakete, Belege und Pruefauftraege wechseln nie das Projekt und werden nie geloescht."""
        kennung = umfang.kennung
        if not _ist_kennung(kennung):
            return None
        if umfang.art == "projekt":
            return str(kennung)
        if umfang.art == "anteil":
            r = _eine(conn, "select projekt_id from portfolio.anteil where org = %s and id = %s", (org, kennung))
        elif umfang.art == "paket":
            r = _eine(conn, "select anteil.projekt_id from portfolio.arbeitspaket join portfolio.anteil"
                            " on anteil.org = arbeitspaket.org and anteil.id = arbeitspaket.anteil_id"
                            " where arbeitspaket.org = %s and arbeitspaket.id = %s", (org, kennung))
        elif umfang.art == "beleg":
            r = _eine(conn, "select projekt_id from portfolio.beleg where org = %s and id = %s", (org, kennung))
        elif umfang.art == "auftrag":
            r = _eine(conn, "select projekt_id from portfolio.pruefauftrag where org = %s and id = %s",
                      (org, kennung))
        elif umfang.art == "plan":
            r = _eine(conn, "select projekt_id from portfolio.plan where org = %s and id = %s", (org, kennung))
        else:
            return None  # ohne Art oder um Gespraeche: kein Projekt
        return None if r is None else str(r["projekt_id"])

    def _projekt_laden(self, conn: psycopg.Connection, org: str, pid: str, b: _Bestand) -> None:
        r = _eine(conn, "select id, name, stand, art, auftraggeber, projektleitung_id, eingereicht_von_id,"
                        " eingereicht_am, vertragsstand, termin, vertrag_verweis from portfolio.projekt"
                        " where org = %s and id = %s", (org, pid))
        if r is None:
            return
        b.projekte[pid] = _projekt(r)
        e = _eine(conn, "select projekt_id, name, art, auftraggeber, ziel, nutzen, profiteure, abbruchkriterien,"
                        " wunschtermin, aufwaende, folge_bei_verzug, risiken, ziel_id, bestaetigt, geaendert_am"
                        " from portfolio.einreichung where org = %s and projekt_id = %s", (org, pid))
        if e is not None:
            b.einreichungen[pid] = _einreichung(e)
        b.belege = {r["id"]: _beleg(r) for r in _alle(
            conn, "select id, projekt_id, kurz, zu, beschreibung, verweis, angelegt_am, zurueckgezogen_am,"
                  " gesehen_von_id, gesehen_am from portfolio.beleg where org = %s and projekt_id = %s"
                  " order by folge", (org, pid))}
        b.anteile = {r["id"]: _anteil(r) for r in _alle(
            conn, "select id, projekt_id, abteilung_id, start_monat, end_monat from portfolio.anteil"
                  " where org = %s and projekt_id = %s order by folge", (org, pid))}
        b.pakete = {r["id"]: _paket(r) for r in _alle(
            conn, "select id, anteil_id, titel, aufwand_pt, stand, erledigt_von_id, erledigt_am, auftrag_id"
                  " from portfolio.arbeitspaket where org = %s and anteil_id in"
                  " (select id from portfolio.anteil where org = %s and projekt_id = %s) order by folge",
            (org, org, pid))}
        b.pruefauftraege = {r["id"]: _auftrag(r) for r in _alle(
            conn, "select id, projekt_id, anlass, verlangt_von_id, angaben_stand, angelegt_am, stand, grund,"
                  " beendet_am from portfolio.pruefauftrag where org = %s and projekt_id = %s order by folge",
            (org, pid))}
        # Der Kern liest von den Bewertungen nur die juengste je Projekt; neue haengt er an.
        b.bewertungen = [_bewertung(r) for r in _alle(
            conn, "select id, projekt_id, zeit, angaben_stand, raster_version, sichten, prozent, empfehlung, anlass,"
                  " verlangt_von_id from portfolio.bewertung where org = %s and projekt_id = %s"
                  " order by folge desc limit 1", (org, pid))]
        b.vorziehen = {r["id"]: _vorziehen(r) for r in _alle(
            conn, "select id, projekt_id, gesetzt_von_id, gesetzt_am, grund, entfernt_von_id, entfernt_am,"
                  " entfernt_grund from portfolio.vorziehen where org = %s and projekt_id = %s order by folge",
            (org, pid))}
        b.plaene = self._plaene(conn, org, pid)

    @staticmethod
    def _plaene(conn: psycopg.Connection, org: str, pid: str) -> dict[str, PlanVorschlag]:
        """Die Plaene des Projekts in der Reihenfolge des Anlegens, je Plan seine Anteile nach `platz`. Erst die
        Plaene, zum Teilen gesperrt, dann ihre Anteile: So passen beide zueinander, auch beim Lesen ohne die
        Sperre der Organisation."""
        koepfe = _alle(conn, "select id, projekt_id, stand, begruendung, ganz_bestaetigt_von_id, ganz_bestaetigt_am,"
                             " verworfen_grund, angelegt_am from portfolio.plan where org = %s and projekt_id = %s"
                             " order by folge for share", (org, pid))
        return _plaene_aus(koepfe, _alle(
            conn, "select plan_id, abteilung_id, start_monat, end_monat, pakete, bestaetigt_von_id, bestaetigt_am"
                  " from portfolio.plan_anteil where org = %s and plan_id in"
                  " (select id from portfolio.plan where org = %s and projekt_id = %s) order by plan_id, platz",
            (org, org, pid)))

    @staticmethod
    def _gespraeche(conn: psycopg.Connection, org: str, gespraech_id: object) -> dict[str, Gespraech]:
        """Das Gespraech (oder keins), erst zum Teilen gesperrt, dann mit seinen Nachrichten nach `platz`."""
        return _gespraeche_aus(
            _alle(conn, "select id, mitglied_id, begonnen_am, stand, entwurf, vorhaben_id, wartet_seit"
                        " from portfolio.gespraech where org = %s and id = %s for share", (org, gespraech_id)),
            _alle(conn, "select gespraech_id, rolle, text, zeit from portfolio.gespraech_nachricht"
                        " where gespraech_id in (select id from portfolio.gespraech where org = %s and id = %s)"
                        " order by platz", (org, gespraech_id)))

    def _festhalten(self, conn: psycopg.Connection, org: str, vorher: _Bestand | None, nachher: _Bestand,
                    jetzt: datetime | None) -> None:
        """Schreibt, was sich zwischen `vorher` und `nachher` geaendert hat. Tabellen in der Reihenfolge ihrer
        Verweise, je Tabelle erst die Aenderungen, dann das Neue (ein abgelaufener Pruefauftrag ist nicht
        mehr offen, bevor ein neuer offen ist)."""
        if vorher is None:
            # Ohne Zeile der Organisation gab es nichts zu sperren; anlegen darf sie nur `_schreiben` vor der Sperre.
            raise RuntimeError("PgSpeicher: Eine Organisation entsteht nur ueber einen Aufruf, der sie anlegt.")
        if nachher.schwelle != vorher.schwelle:
            conn.execute("update portfolio.organisation set schwelle = %s where org = %s", (nachher.schwelle, org))

        neu, geaendert, weg = _unterschied(vorher.abteilungen, nachher.abteilungen)
        if weg:
            raise RuntimeError("PgSpeicher: Abteilungen werden nie geloescht.")
        _viele(conn, "update portfolio.abteilung set name = %s where org = %s and id = %s",
               [(a.name, org, a.id) for a in geaendert])
        _viele(conn, "insert into portfolio.abteilung (id, org, name) values (%s, %s, %s)",
               [(a.id, org, a.name) for a in neu])

        neu, geaendert, weg = _unterschied(vorher.mitglieder, nachher.mitglieder)
        if weg:
            raise RuntimeError("PgSpeicher: Mitglieder werden nie geloescht.")
        _viele(conn, "update portfolio.mitglied set name = %s, abteilung_id = %s, stufe = %s, zugang_kennung = %s"
                     " where org = %s and id = %s",
               [(m.name, m.abteilung_id, m.stufe, m.zugang_kennung, org, m.id) for m in geaendert])
        _viele(conn, "insert into portfolio.mitglied (id, org, name, abteilung_id, stufe, zugang_kennung)"
                     " values (%s, %s, %s, %s, %s, %s)",
               [(m.id, org, m.name, m.abteilung_id, m.stufe, m.zugang_kennung) for m in neu])

        self._anwaerter_festhalten(conn, org, vorher, nachher, jetzt)

        neu, geaendert, weg = _unterschied(vorher.ziele, nachher.ziele)
        if weg:
            raise RuntimeError("PgSpeicher: Ziele werden nie geloescht.")
        _viele(conn, "update portfolio.ziel set text = %s, beendet_am = %s where org = %s and id = %s",
               [(z.text, z.beendet_am, org, z.id) for z in geaendert])
        _viele(conn, "insert into portfolio.ziel (id, org, text, beendet_am) values (%s, %s, %s, %s)",
               [(z.id, org, z.text, z.beendet_am) for z in neu])

        neu, geaendert, weg = _unterschied(vorher.projekte, nachher.projekte)
        if weg:
            raise RuntimeError("PgSpeicher: Projekte werden nie geloescht.")
        _viele(conn, "update portfolio.projekt set name = %s, stand = %s, art = %s, auftraggeber = %s,"
                     " projektleitung_id = %s, eingereicht_von_id = %s, eingereicht_am = %s, vertragsstand = %s,"
                     " termin = %s, vertrag_verweis = %s where org = %s and id = %s",
               [(p.name, p.stand, p.art, p.auftraggeber, p.projektleitung_id, p.eingereicht_von_id, p.eingereicht_am,
                 p.vertragsstand, p.termin, p.vertrag_verweis, org, p.id) for p in geaendert])
        _viele(conn, "insert into portfolio.projekt (id, org, name, stand, art, auftraggeber, projektleitung_id,"
                     " eingereicht_von_id, eingereicht_am, vertragsstand, termin, vertrag_verweis)"
                     " values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
               [(p.id, org, p.name, p.stand, p.art, p.auftraggeber, p.projektleitung_id, p.eingereicht_von_id,
                 p.eingereicht_am, p.vertragsstand, p.termin, p.vertrag_verweis) for p in neu])

        neu, geaendert, weg = _unterschied(vorher.einreichungen, nachher.einreichungen)
        if weg:
            raise RuntimeError("PgSpeicher: Einreichungen werden nie geloescht.")
        _viele(conn, "update portfolio.einreichung set name = %s, art = %s, auftraggeber = %s, ziel = %s,"
                     " nutzen = %s, profiteure = %s, abbruchkriterien = %s, wunschtermin = %s, aufwaende = %s,"
                     " folge_bei_verzug = %s, risiken = %s, ziel_id = %s, bestaetigt = %s, geaendert_am = %s"
                     " where org = %s and projekt_id = %s",
               [(*_angaben_werte(e.angaben), e.bestaetigt, e.geaendert_am, org, e.projekt_id) for e in geaendert])
        _viele(conn, "insert into portfolio.einreichung (name, art, auftraggeber, ziel, nutzen, profiteure,"
                     " abbruchkriterien, wunschtermin, aufwaende, folge_bei_verzug, risiken, ziel_id, bestaetigt,"
                     " geaendert_am, org, projekt_id)"
                     " values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
               [(*_angaben_werte(e.angaben), e.bestaetigt, e.geaendert_am, org, e.projekt_id) for e in neu])

        neu, geaendert, weg = _unterschied(vorher.anteile, nachher.anteile)
        _nur_neu(geaendert, weg, "ein Anteil")
        _viele(conn, "insert into portfolio.anteil (id, org, projekt_id, abteilung_id, start_monat, end_monat)"
                     " values (%s, %s, %s, %s, %s, %s)",
               [(a.id, org, a.projekt_id, a.abteilung_id, a.start_monat, a.end_monat) for a in neu])

        neu, geaendert, weg = _unterschied(vorher.pakete, nachher.pakete)
        if weg:
            raise RuntimeError("PgSpeicher: Arbeitspakete werden nie geloescht.")
        _viele(conn, "update portfolio.arbeitspaket set titel = %s, aufwand_pt = %s, stand = %s, erledigt_von_id = %s,"
                     " erledigt_am = %s, auftrag_id = %s where org = %s and id = %s",
               [(p.titel, p.aufwand_pt, p.stand, p.erledigt_von_id, p.erledigt_am, p.auftrag_id, org, p.id)
                for p in geaendert])
        _viele(conn, "insert into portfolio.arbeitspaket (id, org, anteil_id, titel, aufwand_pt, stand,"
                     " erledigt_von_id, erledigt_am, auftrag_id) values (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
               [(p.id, org, p.anteil_id, p.titel, p.aufwand_pt, p.stand, p.erledigt_von_id, p.erledigt_am,
                 p.auftrag_id) for p in neu])

        neu, geaendert, weg = _unterschied(vorher.belege, nachher.belege)
        if weg:
            raise RuntimeError("PgSpeicher: Belege werden nie geloescht.")
        _viele(conn, "update portfolio.beleg set zurueckgezogen_am = %s, gesehen_von_id = %s, gesehen_am = %s,"
                     " beschreibung = %s, verweis = %s where org = %s and id = %s",
               [(x.zurueckgezogen_am, x.gesehen_von_id, x.gesehen_am, x.beschreibung, x.verweis, org, x.id)
                for x in geaendert])
        _viele(conn, "insert into portfolio.beleg (id, org, projekt_id, kurz, zu, beschreibung, verweis, angelegt_am,"
                     " zurueckgezogen_am, gesehen_von_id, gesehen_am)"
                     " values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
               [(x.id, org, x.projekt_id, x.kurz, x.zu, x.beschreibung, x.verweis, x.angelegt_am,
                 x.zurueckgezogen_am, x.gesehen_von_id, x.gesehen_am) for x in neu])

        neu, geaendert, weg = _unterschied(vorher.pruefauftraege, nachher.pruefauftraege)
        if weg:
            raise RuntimeError("PgSpeicher: Pruefauftraege werden nie geloescht.")
        _viele(conn, "update portfolio.pruefauftrag set stand = %s, grund = %s, beendet_am = %s"
                     " where org = %s and id = %s", [(a.stand, a.grund, a.beendet_am, org, a.id) for a in geaendert])
        _viele(conn, "insert into portfolio.pruefauftrag (id, org, projekt_id, anlass, verlangt_von_id, angaben_stand,"
                     " angelegt_am, stand, grund, beendet_am) values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
               [(a.id, org, a.projekt_id, a.anlass, a.verlangt_von_id, a.angaben_stand, a.angelegt_am, a.stand,
                 a.grund, a.beendet_am) for a in neu])

        _viele(conn, "insert into portfolio.bewertung (id, org, projekt_id, zeit, angaben_stand, raster_version,"
                     " sichten, prozent, empfehlung, anlass, verlangt_von_id)"
                     " values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
               [(x.id, org, x.projekt_id, x.zeit, x.angaben_stand, x.raster_version, _json(x.sichten), x.prozent,
                 x.empfehlung, x.anlass, x.verlangt_von_id)
                for x in _angehaengt(vorher.bewertungen, nachher.bewertungen, "Eine Bewertung")])
        _viele(conn, "insert into portfolio.entscheidung (id, org, projekt_id, zeit, art, von_id, begruendung,"
                     " ueberstimmt, prozent, schwelle) values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
               [(x.id, org, x.projekt_id, x.zeit, x.art, x.von_id, x.begruendung, x.ueberstimmt, x.prozent, x.schwelle)
                for x in _angehaengt(vorher.entscheidungen, nachher.entscheidungen, "Eine Entscheidung")])

        neu, geaendert, weg = _unterschied(vorher.vorziehen, nachher.vorziehen)
        if weg:
            raise RuntimeError("PgSpeicher: Vorziehen wird nie geloescht.")
        _viele(conn, "update portfolio.vorziehen set entfernt_von_id = %s, entfernt_am = %s, entfernt_grund = %s"
                     " where org = %s and id = %s",
               [(v.entfernt_von_id, v.entfernt_am, v.entfernt_grund, org, v.id) for v in geaendert])
        _viele(conn, "insert into portfolio.vorziehen (id, org, projekt_id, gesetzt_von_id, gesetzt_am, grund,"
                     " entfernt_von_id, entfernt_am, entfernt_grund) values (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
               [(v.id, org, v.projekt_id, v.gesetzt_von_id, v.gesetzt_am, v.grund, v.entfernt_von_id, v.entfernt_am,
                 v.entfernt_grund) for v in neu])

        # Kapazitaeten laedt kein Aufruf: Was der Kern setzt, ersetzt den Wert je Abteilung und Monat.
        neu, geaendert, _ = _unterschied(vorher.kapazitaeten, nachher.kapazitaeten)
        _viele(conn, "insert into portfolio.kapazitaet (org, abteilung_id, monat, tage, gesetzt_von_id, gesetzt_am)"
                     " values (%s, %s, %s, %s, %s, %s) on conflict (org, abteilung_id, monat) do update set"
                     " tage = excluded.tage, gesetzt_von_id = excluded.gesetzt_von_id, gesetzt_am = excluded.gesetzt_am",
               [(org, k.abteilung_id, k.monat, k.tage, k.gesetzt_von_id, k.gesetzt_am) for k in [*neu, *geaendert]])

        self._plaene_festhalten(conn, org, vorher, nachher)
        self._gespraeche_festhalten(conn, org, vorher, nachher)  # nach den Projekten: `vorhaben_id` zeigt darauf

        _verlauf_schreiben(conn, org, _angehaengt(vorher.verlauf, nachher.verlauf, "Der Verlauf"))
        _viele(conn, "insert into portfolio.org_verlauf (id, org, zeit, urheber_id, art, alt, neu)"
                     " values (%s, %s, %s, %s, %s, %s, %s)",
               [(e.id, org, e.zeit, e.urheber_id, e.art, e.alt, e.neu)
                for e in _angehaengt(vorher.org_verlauf, nachher.org_verlauf, "Der Verlauf der Organisation")])
        _viele(conn, "insert into portfolio.zugriff (id, org, zeit, mitglied_id, projekt_id, feld, weg)"
                     " values (%s, %s, %s, %s, %s, %s, %s)",
               [(z.id, org, z.zeit, z.mitglied_id, z.projekt_id, z.feld, z.weg)
                for z in _angehaengt(vorher.zugriffe, nachher.zugriffe, "Das Protokoll der Zugriffe")])

    @staticmethod
    def _anwaerter_festhalten(conn: psycopg.Connection, org: str, vorher: _Bestand, nachher: _Bestand,
                              jetzt: datetime | None) -> None:
        """Wer im Gedaechtnis aus den Wartenden faellt, ist eingeordnet, wenn es danach ein Mitglied mit seiner
        Kennung gibt (zum Zeitpunkt `jetzt` des Aufrufs), sonst abgelehnt (zum Zeitpunkt in `abgelehnt`). Nach
        dem Zeitpunkt wird nicht unterschieden: Zwei Ablehnungen derselben Kennung koennen ihn teilen."""
        neu, geaendert, weg = _unterschied(vorher.anwaerter, nachher.anwaerter)
        if geaendert:
            raise RuntimeError("PgSpeicher: Ein Anwaerter aendert sich nur durch Einordnen oder Ablehnen.")
        kennungen = {m.zugang_kennung for m in nachher.mitglieder.values()}
        entschieden = []
        for a in weg:
            abgelehnt_am = nachher.abgelehnt.get(a.kennung)
            if a.kennung in kennungen and jetzt is not None:
                entschieden.append(("eingeordnet", jetzt, org, a.id))
            elif a.kennung not in kennungen and abgelehnt_am is not None:
                entschieden.append(("abgelehnt", abgelehnt_am, org, a.id))
            else:
                raise RuntimeError("PgSpeicher: Ein Anwaerter faellt nur durch Einordnen oder Ablehnen weg.")
        _viele(conn, "update portfolio.anwaerter set stand = %s, entschieden_am = %s where org = %s and id = %s",
               entschieden)
        _viele(conn, "insert into portfolio.anwaerter (id, org, kennung, name, gemeldet_am)"
                     " values (%s, %s, %s, %s, %s)", [(a.id, org, a.kennung, a.name, a.gemeldet_am) for a in neu])

    @staticmethod
    def _plaene_festhalten(conn: psycopg.Connection, org: str, vorher: _Bestand, nachher: _Bestand) -> None:
        """Ein Plan mit seinen Anteilen (je Anteil ein `platz` ab 1). Anteile entstehen einmal und aendern
        danach nur, wer wann bestaetigt hat."""
        neu, geaendert, weg = _unterschied(vorher.plaene, nachher.plaene)
        if weg:
            raise RuntimeError("PgSpeicher: Plaene werden nie geloescht.")
        _viele(conn, "update portfolio.plan set stand = %s, begruendung = %s, ganz_bestaetigt_von_id = %s,"
                     " ganz_bestaetigt_am = %s, verworfen_grund = %s where org = %s and id = %s",
               [(p.stand, p.begruendung, p.ganz_bestaetigt_von_id, p.ganz_bestaetigt_am, p.verworfen_grund, org, p.id)
                for p in geaendert])
        _viele(conn, "insert into portfolio.plan (id, org, projekt_id, stand, begruendung, ganz_bestaetigt_von_id,"
                     " ganz_bestaetigt_am, verworfen_grund, angelegt_am) values (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
               [(p.id, org, p.projekt_id, p.stand, p.begruendung, p.ganz_bestaetigt_von_id, p.ganz_bestaetigt_am,
                 p.verworfen_grund, p.angelegt_am) for p in neu])
        neue_anteile: list[tuple[object, ...]] = []
        bestaetigt: list[tuple[object, ...]] = []
        for plan in [*neu, *geaendert]:
            alt = vorher.plaene[plan.id].anteile if plan.id in vorher.plaene else ()
            if len(plan.anteile) < len(alt):
                raise RuntimeError("PgSpeicher: Anteile eines Plans werden nie geloescht.")
            for platz, anteil in enumerate(plan.anteile, start=1):
                if platz > len(alt):
                    neue_anteile.append((plan.id, org, platz, anteil.abteilung_id, anteil.start_monat,
                                         anteil.end_monat, _json(anteil.pakete), anteil.bestaetigt_von_id,
                                         anteil.bestaetigt_am))
                elif anteil != alt[platz - 1]:
                    if _ohne_bestaetigung(anteil) != _ohne_bestaetigung(alt[platz - 1]):
                        raise RuntimeError("PgSpeicher: Ein vorgeschlagener Anteil aendert nur seine Bestaetigung.")
                    bestaetigt.append((anteil.bestaetigt_von_id, anteil.bestaetigt_am, org, plan.id, platz))
        _viele(conn, "update portfolio.plan_anteil set bestaetigt_von_id = %s, bestaetigt_am = %s"
                     " where org = %s and plan_id = %s and platz = %s", bestaetigt)
        _viele(conn, "insert into portfolio.plan_anteil (plan_id, org, platz, abteilung_id, start_monat, end_monat,"
                     " pakete, bestaetigt_von_id, bestaetigt_am) values (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
               neue_anteile)

    @staticmethod
    def _gespraeche_festhalten(conn: psycopg.Connection, org: str, vorher: _Bestand, nachher: _Bestand) -> None:
        """Ein Gespraech aendert Stand, Entwurf, Vorhaben und Wartezeit; seine Nachrichten werden nur angehaengt
        (je Nachricht ein `platz` ab 1), ueber das Gespraech in der Organisation."""
        neu, geaendert, weg = _unterschied(vorher.gespraeche, nachher.gespraeche)
        if weg:
            raise RuntimeError("PgSpeicher: Gespraeche werden nie geloescht.")
        for g in geaendert:
            alt = vorher.gespraeche[g.id]
            if (g.mitglied_id, g.begonnen_am) != (alt.mitglied_id, alt.begonnen_am):
                raise RuntimeError("PgSpeicher: Ein Gespraech wechselt nie Person oder Beginn.")
        _viele(conn, "update portfolio.gespraech set stand = %s, entwurf = %s, vorhaben_id = %s, wartet_seit = %s"
                     " where org = %s and id = %s",
               [(g.stand, _entwurf_json(g.entwurf), g.vorhaben_id, g.wartet_seit, org, g.id) for g in geaendert])
        _viele(conn, "insert into portfolio.gespraech (id, org, mitglied_id, begonnen_am, stand, entwurf,"
                     " vorhaben_id, wartet_seit) values (%s, %s, %s, %s, %s, %s, %s, %s)",
               [(g.id, org, g.mitglied_id, g.begonnen_am, g.stand, _entwurf_json(g.entwurf), g.vorhaben_id,
                 g.wartet_seit) for g in neu])
        for g in [*neu, *geaendert]:
            bisher = list(vorher.gespraeche[g.id].nachrichten) if g.id in vorher.gespraeche else []
            for platz, n in enumerate(_angehaengt(bisher, list(g.nachrichten), "Ein Gespraech"),
                                      start=len(bisher) + 1):
                if conn.execute("insert into portfolio.gespraech_nachricht (gespraech_id, platz, rolle, text, zeit)"
                                " select id, %s, %s, %s, %s from portfolio.gespraech where org = %s and id = %s",
                                (platz, n.rolle, n.text, n.zeit, org, g.id)).rowcount != 1:
                    raise RuntimeError("PgSpeicher: Eine Nachricht gehoert zu einem Gespraech der Organisation.")

    # --- lesen ------------------------------------------------------------------------------
    # Ordnung wie im Gedaechtnis: in der Reihenfolge des Anlegens (`folge`); wo dort nach dem Namen sortiert
    # wird, danach stabil in Python (bei gleichem Namen entscheidet so die Reihenfolge des Anlegens).

    def abteilungen(self, org: str) -> list[Abteilung]:
        with self._lesen() as conn:
            werte = [_abteilung(r) for r in _alle(
                conn, "select id, name from portfolio.abteilung where org = %s order by folge", (org,))]
        return sorted(werte, key=lambda a: a.name)

    def mitglieder(self, org: str) -> list[Mitglied]:
        with self._lesen() as conn:
            werte = [_mitglied(r) for r in _alle(
                conn, "select id, name, abteilung_id, stufe, zugang_kennung from portfolio.mitglied"
                      " where org = %s order by folge", (org,))]
        return sorted(werte, key=lambda m: m.name)

    def mitglied(self, org: str, mitglied_id: str) -> Mitglied | None:
        if not _ist_kennung(mitglied_id):
            return None
        with self._lesen() as conn:
            r = _eine(conn, "select id, name, abteilung_id, stufe, zugang_kennung from portfolio.mitglied"
                            " where org = %s and id = %s", (org, mitglied_id))
        return None if r is None else _mitglied(r)

    def projekt(self, org: str, projekt_id: str) -> Projekt | None:
        if not _ist_kennung(projekt_id):
            return None
        with self._lesen() as conn:
            r = _eine(conn, "select id, name, stand, art, auftraggeber, projektleitung_id, eingereicht_von_id,"
                            " eingereicht_am, vertragsstand, termin, vertrag_verweis from portfolio.projekt"
                            " where org = %s and id = %s", (org, projekt_id))
        return None if r is None else _projekt(r)

    def projekte(self, org: str) -> list[Projekt]:
        with self._lesen() as conn:
            werte = [_projekt(r) for r in _alle(
                conn, "select id, name, stand, art, auftraggeber, projektleitung_id, eingereicht_von_id,"
                      " eingereicht_am, vertragsstand, termin, vertrag_verweis from portfolio.projekt"
                      " where org = %s order by folge", (org,))]
        return sorted(werte, key=lambda p: p.name)

    def projekte_der_abteilung(self, org: str, abteilung_id: str) -> list[Projekt]:
        if not _ist_kennung(abteilung_id):
            return []
        with self._lesen() as conn:
            werte = [_projekt(r) for r in _alle(
                conn, "select id, name, stand, art, auftraggeber, projektleitung_id, eingereicht_von_id,"
                      " eingereicht_am, vertragsstand, termin, vertrag_verweis from portfolio.projekt"
                      " where org = %s and id in (select projekt_id from portfolio.anteil"
                      " where org = %s and abteilung_id = %s) order by folge", (org, org, abteilung_id))]
        return sorted(werte, key=lambda p: p.name)

    def anteile(self, org: str, projekt_id: str) -> list[Anteil]:
        if not _ist_kennung(projekt_id):
            return []
        with self._lesen() as conn:
            return [_anteil(r) for r in _alle(
                conn, "select id, projekt_id, abteilung_id, start_monat, end_monat from portfolio.anteil"
                      " where org = %s and projekt_id = %s order by folge", (org, projekt_id))]

    def anteil(self, org: str, anteil_id: str) -> Anteil | None:
        if not _ist_kennung(anteil_id):
            return None
        with self._lesen() as conn:
            r = _eine(conn, "select id, projekt_id, abteilung_id, start_monat, end_monat from portfolio.anteil"
                            " where org = %s and id = %s", (org, anteil_id))
        return None if r is None else _anteil(r)

    def pakete(self, org: str, projekt_id: str) -> list[Arbeitspaket]:
        if not _ist_kennung(projekt_id):
            return []
        with self._lesen() as conn:
            return [_paket(r) for r in _alle(
                conn, "select id, anteil_id, titel, aufwand_pt, stand, erledigt_von_id, erledigt_am, auftrag_id"
                      " from portfolio.arbeitspaket where org = %s and anteil_id in"
                      " (select id from portfolio.anteil where org = %s and projekt_id = %s) order by folge",
                (org, org, projekt_id))]

    def paket(self, org: str, paket_id: str) -> Arbeitspaket | None:
        if not _ist_kennung(paket_id):
            return None
        with self._lesen() as conn:
            r = _eine(conn, "select id, anteil_id, titel, aufwand_pt, stand, erledigt_von_id, erledigt_am, auftrag_id"
                            " from portfolio.arbeitspaket where org = %s and id = %s", (org, paket_id))
        return None if r is None else _paket(r)

    def verlauf(self, org: str, projekt_id: str) -> list[VerlaufsEintrag]:
        """Zuletzt angehaengt zuerst (nach `folge`), unabhaengig von der Zeit."""
        if not _ist_kennung(projekt_id):
            return []
        with self._lesen() as conn:
            return [_eintrag(r) for r in _alle(
                conn, "select id, projekt_id, zeit, urheber_id, art, alt, neu from portfolio.verlauf"
                      " where org = %s and projekt_id = %s order by folge desc", (org, projekt_id))]

    def einreichung(self, org: str, projekt_id: str) -> Einreichung | None:
        if not _ist_kennung(projekt_id):
            return None
        with self._lesen() as conn:
            r = _eine(conn, "select projekt_id, name, art, auftraggeber, ziel, nutzen, profiteure, abbruchkriterien,"
                            " wunschtermin, aufwaende, folge_bei_verzug, risiken, ziel_id, bestaetigt, geaendert_am"
                            " from portfolio.einreichung where org = %s and projekt_id = %s", (org, projekt_id))
        return None if r is None else _einreichung(r)

    def belege(self, org: str, projekt_id: str) -> list[Beleg]:
        if not _ist_kennung(projekt_id):
            return []
        with self._lesen() as conn:
            werte = [_beleg(r) for r in _alle(
                conn, "select id, projekt_id, kurz, zu, beschreibung, verweis, angelegt_am, zurueckgezogen_am,"
                      " gesehen_von_id, gesehen_am from portfolio.beleg where org = %s and projekt_id = %s"
                      " order by folge", (org, projekt_id))]
        return sorted(werte, key=lambda x: int(x.kurz[1:]))  # B10 nach B9

    def beleg(self, org: str, beleg_id: str) -> Beleg | None:
        if not _ist_kennung(beleg_id):
            return None
        with self._lesen() as conn:
            r = _eine(conn, "select id, projekt_id, kurz, zu, beschreibung, verweis, angelegt_am, zurueckgezogen_am,"
                            " gesehen_von_id, gesehen_am from portfolio.beleg where org = %s and id = %s",
                      (org, beleg_id))
        return None if r is None else _beleg(r)

    def bewertungen(self, org: str, projekt_id: str) -> list[Bewertung]:
        if not _ist_kennung(projekt_id):
            return []
        with self._lesen() as conn:
            return [_bewertung(r) for r in _alle(
                conn, "select id, projekt_id, zeit, angaben_stand, raster_version, sichten, prozent, empfehlung,"
                      " anlass, verlangt_von_id from portfolio.bewertung where org = %s and projekt_id = %s"
                      " order by folge desc", (org, projekt_id))]

    def pruefauftrag(self, org: str, projekt_id: str) -> Pruefauftrag | None:
        """Der juengste Pruefauftrag des Projekts."""
        if not _ist_kennung(projekt_id):
            return None
        with self._lesen() as conn:
            r = _eine(conn, "select id, projekt_id, anlass, verlangt_von_id, angaben_stand, angelegt_am, stand, grund,"
                            " beendet_am from portfolio.pruefauftrag where org = %s and projekt_id = %s"
                            " order by folge desc limit 1", (org, projekt_id))
        return None if r is None else _auftrag(r)

    def entscheidungen(self, org: str, projekt_id: str) -> list[Entscheidung]:
        if not _ist_kennung(projekt_id):
            return []
        with self._lesen() as conn:
            return [_entscheidung(r) for r in _alle(
                conn, "select id, projekt_id, zeit, art, von_id, begruendung, ueberstimmt, prozent, schwelle"
                      " from portfolio.entscheidung where org = %s and projekt_id = %s order by folge desc",
                (org, projekt_id))]

    def vorgezogen(self, org: str) -> list[Vorziehen]:
        with self._lesen() as conn:
            return [_vorziehen(r) for r in _alle(
                conn, "select id, projekt_id, gesetzt_von_id, gesetzt_am, grund, entfernt_von_id, entfernt_am,"
                      " entfernt_grund from portfolio.vorziehen where org = %s and entfernt_am is null"
                      " order by folge", (org,))]

    def kapazitaeten(self, org: str) -> list[Kapazitaet]:
        with self._lesen() as conn:
            werte = [_kapazitaet(r) for r in _alle(
                conn, "select abteilung_id, monat, tage, gesetzt_von_id, gesetzt_am from portfolio.kapazitaet"
                      " where org = %s", (org,))]
        return sorted(werte, key=lambda k: (k.abteilung_id, k.monat))  # nach Abteilung, dann Monat

    def ziele(self, org: str) -> list[Ziel]:
        with self._lesen() as conn:
            return [_ziel(r) for r in _alle(
                conn, "select id, text, beendet_am from portfolio.ziel where org = %s order by folge", (org,))]

    def schwelle(self, org: str) -> int:
        with self._lesen() as conn:
            r = _eine(conn, "select schwelle from portfolio.organisation where org = %s", (org,))
        return SCHWELLE_VORGABE if r is None else int(r["schwelle"])

    def zugriffe(self, org: str, hoechstens: int = _ZUGRIFFE_MAX) -> list[Zugriff]:
        """Die juengsten `hoechstens` Zugriffe, der neueste zuerst."""
        anzahl = hoechstens_pruefen(hoechstens)
        with self._lesen() as conn:
            return [_zugriff(r) for r in _alle(
                conn, "select id, zeit, mitglied_id, projekt_id, feld, weg from portfolio.zugriff"
                      " where org = %s order by folge desc limit %s", (org, anzahl))]

    def org_verlauf(self, org: str, hoechstens: int = _ORG_VERLAUF_MAX) -> list[OrgEintrag]:
        """Die juengsten `hoechstens` Eintraege im Verlauf der Organisation, der neueste zuerst."""
        anzahl = hoechstens_pruefen(hoechstens)
        with self._lesen() as conn:
            return [_org_eintrag(r) for r in _alle(
                conn, "select id, zeit, urheber_id, art, alt, neu from portfolio.org_verlauf"
                      " where org = %s order by folge desc limit %s", (org, anzahl))]

    def eingerichtet(self, org: str) -> bool:
        """Ob die Organisation eine Zeile in portfolio.organisation hat."""
        with self._lesen() as conn:
            return _eine(conn, "select org from portfolio.organisation where org = %s", (org,)) is not None

    def mitglied_zu_kennung(self, org: str, kennung: str) -> Mitglied | None:
        """Das Mitglied mit dieser Zugangskennung, oder None (Anwaerter, unbekannt oder andere Organisation)."""
        if not isinstance(kennung, str) or not kennung or hat_nullzeichen(kennung):  # auch einzelne Surrogate
            return None
        with self._lesen() as conn:
            r = _eine(conn, "select id, name, abteilung_id, stufe, zugang_kennung from portfolio.mitglied"
                            " where org = %s and zugang_kennung = %s", (org, kennung))
        return None if r is None else _mitglied(r)

    def anwaerter(self, org: str) -> list[Anwaerter]:
        """Die wartenden Anwaerter, in der Reihenfolge ihrer Meldung."""
        with self._lesen() as conn:
            return [_anwaerter(r) for r in _alle(
                conn, "select id, kennung, name, gemeldet_am from portfolio.anwaerter"
                      " where org = %s and stand = 'wartet' order by folge", (org,))]

    # --- schreiben: Anteile und Arbeitspakete -------------------------------------------------

    def anteil_anlegen(self, org: str, projekt_id: str, abteilung_id: str, start_monat: str, end_monat: str,
                       urheber_id: str, jetzt: datetime) -> Anteil:
        return self._schreiben(org, _projekt_umfang(projekt_id), jetzt, lambda k: k.anteil_anlegen(
            org, projekt_id, abteilung_id, start_monat, end_monat, urheber_id, jetzt))

    def paket_anlegen(self, org: str, anteil_id: str, titel: str, aufwand_pt: int,
                      urheber_id: str, jetzt: datetime) -> Arbeitspaket:
        return self._schreiben(org, _Umfang("anteil", anteil_id), jetzt, lambda k: k.paket_anlegen(
            org, anteil_id, titel, aufwand_pt, urheber_id, jetzt))

    def paket_stand_setzen(self, org: str, paket_id: str, stand: PaketStand,
                           urheber_id: str, jetzt: datetime) -> Arbeitspaket:
        return self._schreiben(org, _Umfang("paket", paket_id), jetzt, lambda k: k.paket_stand_setzen(
            org, paket_id, stand, urheber_id, jetzt))

    def paket_aufwand_setzen(self, org: str, paket_id: str, aufwand_pt: int,
                             urheber_id: str, jetzt: datetime) -> Arbeitspaket:
        return self._schreiben(org, _Umfang("paket", paket_id), jetzt, lambda k: k.paket_aufwand_setzen(
            org, paket_id, aufwand_pt, urheber_id, jetzt))

    # --- schreiben: Eingang ---------------------------------------------------------------------

    def vorhaben_anlegen(self, org: str, angaben: Angaben, urheber_id: str, jetzt: datetime) -> Projekt:
        return self._schreiben(org, _ORG, jetzt, lambda k: k.vorhaben_anlegen(org, angaben, urheber_id, jetzt))

    def einreichung_setzen(self, org: str, projekt_id: str, angaben: Angaben,
                           urheber_id: str, jetzt: datetime) -> Einreichung:
        return self._schreiben(org, _projekt_umfang(projekt_id), jetzt, lambda k: k.einreichung_setzen(
            org, projekt_id, angaben, urheber_id, jetzt))

    def beleg_anlegen(self, org: str, projekt_id: str, zu: Sicht, beschreibung: str, verweis: str,
                      urheber_id: str, jetzt: datetime) -> Beleg:
        return self._schreiben(org, _projekt_umfang(projekt_id), jetzt, lambda k: k.beleg_anlegen(
            org, projekt_id, zu, beschreibung, verweis, urheber_id, jetzt))

    def beleg_zurueckziehen(self, org: str, beleg_id: str, urheber_id: str, jetzt: datetime) -> Beleg:
        return self._schreiben(org, _Umfang("beleg", beleg_id), jetzt, lambda k: k.beleg_zurueckziehen(
            org, beleg_id, urheber_id, jetzt))

    def beleg_gesehen(self, org: str, beleg_id: str, urheber_id: str, jetzt: datetime) -> Beleg:
        return self._schreiben(org, _Umfang("beleg", beleg_id), jetzt, lambda k: k.beleg_gesehen(
            org, beleg_id, urheber_id, jetzt))

    def einreichung_bestaetigen(self, org: str, projekt_id: str, urheber_id: str, jetzt: datetime) -> Projekt:
        return self._schreiben(org, _projekt_umfang(projekt_id), jetzt, lambda k: k.einreichung_bestaetigen(
            org, projekt_id, urheber_id, jetzt))

    # --- schreiben: Pruefung, Bewertung, Entscheidung, Vorziehen, Kapazitaet ---------------------

    def pruefauftrag_anlegen(self, org: str, projekt_id: str, anlass: Anlass, verlangt_von_id: str | None,
                             jetzt: datetime) -> Pruefauftrag:
        return self._schreiben(org, _projekt_umfang(projekt_id), jetzt, lambda k: k.pruefauftrag_anlegen(
            org, projekt_id, anlass, verlangt_von_id, jetzt))

    def bewertung_speichern(self, org: str, auftrag_id: str, sichten: Sequence[SichtUrteil],
                            jetzt: datetime) -> Bewertung:
        return self._schreiben(org, _Umfang("auftrag", auftrag_id), jetzt, lambda k: k.bewertung_speichern(
            org, auftrag_id, sichten, jetzt))

    def pruefauftrag_scheitern(self, org: str, auftrag_id: str, grund: str, jetzt: datetime) -> None:
        return self._schreiben(org, _Umfang("auftrag", auftrag_id), jetzt, lambda k: k.pruefauftrag_scheitern(
            org, auftrag_id, grund, jetzt))

    def entscheiden(self, org: str, projekt_id: str, art: EntscheidungsArt, begruendung: str,
                    projektleitung_id: str | None, ueberstimmen: bool,
                    urheber_id: str, jetzt: datetime) -> Entscheidung:
        return self._schreiben(org, _projekt_umfang(projekt_id), jetzt, lambda k: k.entscheiden(
            org, projekt_id, art, begruendung, projektleitung_id, ueberstimmen, urheber_id, jetzt))

    def vorziehen_setzen(self, org: str, projekt_id: str, grund: str,
                         urheber_id: str, jetzt: datetime) -> Vorziehen:
        return self._schreiben(org, _projekt_umfang(projekt_id), jetzt, lambda k: k.vorziehen_setzen(
            org, projekt_id, grund, urheber_id, jetzt))

    def vorziehen_entfernen(self, org: str, projekt_id: str, grund: str,
                            urheber_id: str, jetzt: datetime) -> Vorziehen:
        return self._schreiben(org, _projekt_umfang(projekt_id), jetzt, lambda k: k.vorziehen_entfernen(
            org, projekt_id, grund, urheber_id, jetzt))

    def kapazitaet_setzen(self, org: str, abteilung_id: str, monat: str, tage: int,
                          urheber_id: str, jetzt: datetime) -> Kapazitaet:
        return self._schreiben(org, _ORG, jetzt, lambda k: k.kapazitaet_setzen(
            org, abteilung_id, monat, tage, urheber_id, jetzt))

    # --- schreiben: Vertrag, Protokoll, Pflege nach der Annahme -----------------------------------

    def vertrag_setzen(self, org: str, projekt_id: str, stand: Vertragsstand, verweis: str,
                       urheber_id: str, jetzt: datetime) -> Projekt:
        return self._schreiben(org, _projekt_umfang(projekt_id), jetzt, lambda k: k.vertrag_setzen(
            org, projekt_id, stand, verweis, urheber_id, jetzt))

    def zugriff_festhalten(self, org: str, mitglied_id: str, projekt_id: str, feld: str, weg: str,
                           jetzt: datetime) -> None:
        return self._schreiben(org, _projekt_umfang(projekt_id), jetzt, lambda k: k.zugriff_festhalten(
            org, mitglied_id, projekt_id, feld, weg, jetzt))

    def angaben_pflegen(self, org: str, projekt_id: str, name: str | None, termin: date | None | Literal["leer"],
                        auftraggeber: str | None, urheber_id: str, jetzt: datetime) -> Projekt:
        return self._schreiben(org, _projekt_umfang(projekt_id), jetzt, lambda k: k.angaben_pflegen(
            org, projekt_id, name, termin, auftraggeber, urheber_id, jetzt))

    def projektleitung_benennen(self, org: str, projekt_id: str, mitglied_id: str, begruendung: str,
                                urheber_id: str, jetzt: datetime) -> Projekt:
        """Mit den offenen Plaenen des Projekts in derselben Transaktion: Eine Ganz-Bestaetigung der alten
        Projektleitung faellt weg (Eintrag `plan_ganz_aufgehoben`)."""
        return self._schreiben(org, _projekt_umfang(projekt_id), jetzt, lambda k: k.projektleitung_benennen(
            org, projekt_id, mitglied_id, begruendung, urheber_id, jetzt))

    # --- schreiben: die Organisation ------------------------------------------------------------

    def abteilung_anlegen(self, org: str, name: str, urheber_id: str, jetzt: datetime) -> Abteilung:
        return self._schreiben(org, _ORG, jetzt, lambda k: k.abteilung_anlegen(org, name, urheber_id, jetzt))

    def abteilung_umbenennen(self, org: str, abteilung_id: str, name: str, urheber_id: str,
                             jetzt: datetime) -> Abteilung:
        return self._schreiben(org, _ORG, jetzt, lambda k: k.abteilung_umbenennen(
            org, abteilung_id, name, urheber_id, jetzt))

    def ziel_anlegen(self, org: str, text: str, urheber_id: str, jetzt: datetime) -> Ziel:
        return self._schreiben(org, _ORG, jetzt, lambda k: k.ziel_anlegen(org, text, urheber_id, jetzt))

    def ziel_beenden(self, org: str, ziel_id: str, grund: str, urheber_id: str, jetzt: datetime) -> Ziel:
        return self._schreiben(org, _ORG, jetzt, lambda k: k.ziel_beenden(org, ziel_id, grund, urheber_id, jetzt))

    def anwaerter_melden(self, org: str, kennung: str, name: str, jetzt: datetime) -> Anwaerter:
        return self._schreiben(org, _ORG, jetzt, lambda k: k.anwaerter_melden(org, kennung, name, jetzt))

    def einordnen(self, org: str, anwaerter_id: str, abteilung_id: str, stufe: Stufe, urheber_id: str,
                  jetzt: datetime) -> Mitglied:
        return self._schreiben(org, _ORG, jetzt, lambda k: k.einordnen(
            org, anwaerter_id, abteilung_id, stufe, urheber_id, jetzt))

    def anwaerter_ablehnen(self, org: str, anwaerter_id: str, grund: str, urheber_id: str, jetzt: datetime) -> None:
        return self._schreiben(org, _ORG, jetzt, lambda k: k.anwaerter_ablehnen(
            org, anwaerter_id, grund, urheber_id, jetzt))

    def einordnung_aendern(self, org: str, mitglied_id: str, abteilung_id: str, stufe: Stufe, urheber_id: str,
                           jetzt: datetime) -> Mitglied:
        """Die letzte Geschaeftsfuehrung prueft der Kern unter der Sperre der Organisation: Zwei, die sich
        zugleich herabstufen, laufen nacheinander, und fuer die zweite ist die andere dann die letzte."""
        return self._schreiben(org, _ORG, jetzt, lambda k: k.einordnung_aendern(
            org, mitglied_id, abteilung_id, stufe, urheber_id, jetzt))

    def erste_geschaeftsfuehrung(self, org: str, kennung: str, name: str, abteilung_name: str,
                                 jetzt: datetime) -> Mitglied:
        return self._schreiben(org, _ANLEGEN, jetzt, lambda k: k.erste_geschaeftsfuehrung(
            org, kennung, name, abteilung_name, jetzt))

    # --- nur zum Befuellen, ohne Verlauf (Beispielfirma, Tests) -----------------------------------

    def abteilung_einspielen(self, org: str, name: str) -> Abteilung:
        return self._schreiben(org, _ANLEGEN, None, lambda k: k.abteilung_einspielen(org, name))

    def mitglied_anlegen(self, org: str, name: str, abteilung_id: str, stufe: Stufe,
                         zugang_kennung: str | None = None) -> Mitglied:
        return self._schreiben(org, _ORG, None, lambda k: k.mitglied_anlegen(
            org, name, abteilung_id, stufe, zugang_kennung))

    def projekt_anlegen(self, org: str, name: str, art: Art, auftraggeber: str, projektleitung_id: str,
                        eingereicht_von_id: str, jetzt: datetime, stand: ProjektStand = "laeuft",
                        vertragsstand: Vertragsstand = "kein", termin: date | None = None,
                        vertrag_verweis: str = "") -> Projekt:
        return self._schreiben(org, _ORG, jetzt, lambda k: k.projekt_anlegen(
            org, name, art, auftraggeber, projektleitung_id, eingereicht_von_id, jetzt, stand, vertragsstand,
            termin, vertrag_verweis))

    def ziel_einspielen(self, org: str, text: str, beendet_am: datetime | None = None) -> Ziel:
        return self._schreiben(org, _ANLEGEN, None, lambda k: k.ziel_einspielen(org, text, beendet_am))

    def anwaerter_einspielen(self, org: str, kennung: str, name: str, gemeldet_am: datetime) -> Anwaerter:
        return self._schreiben(org, _ORG, None, lambda k: k.anwaerter_einspielen(org, kennung, name, gemeldet_am))

    def schwelle_setzen(self, org: str, prozent: int) -> None:
        return self._schreiben(org, _ANLEGEN, None, lambda k: k.schwelle_setzen(org, prozent))

    def einreichung_einspielen(self, org: str, projekt_id: str, angaben: Angaben, jetzt: datetime) -> Einreichung:
        return self._schreiben(org, _projekt_umfang(projekt_id), jetzt, lambda k: k.einreichung_einspielen(
            org, projekt_id, angaben, jetzt))

    def beleg_einspielen(self, org: str, projekt_id: str, zu: Sicht, beschreibung: str, verweis: str,
                         gesehen_von_id: str, jetzt: datetime) -> Beleg:
        return self._schreiben(org, _projekt_umfang(projekt_id), jetzt, lambda k: k.beleg_einspielen(
            org, projekt_id, zu, beschreibung, verweis, gesehen_von_id, jetzt))

    # --- Tagesgrenzen je Lauf ----------------------------------------------------------------

    def lauf_buchen(self, org: str, lauf: Lauf, jetzt: datetime) -> None:
        """Zaehlt einen Aufruf in einer einzigen Anweisung; `LaufErschoepft`, wenn der Tag (UTC) schon voll ist,
        dann zaehlt er nicht. Zwei Buchungen zugleich warten auf die Zeile und zaehlen nacheinander."""
        _, art, tag = _lauf_schluessel(org, lauf, jetzt)
        with self._lesen() as conn:
            gezaehlt = conn.execute("insert into portfolio.lauf (org, lauf, tag, zahl) values (%s, %s, %s, 1)"
                                    " on conflict (org, lauf, tag) do update set zahl = lauf.zahl + 1"
                                    " where lauf.zahl < %s", (org, art, tag, GRENZE[lauf])).rowcount
        if gezaehlt != 1:
            raise LaufErschoepft(lauf)

    def lauf_stand(self, org: str, lauf: Lauf, jetzt: datetime) -> int:
        _, art, tag = _lauf_schluessel(org, lauf, jetzt)
        with self._lesen() as conn:
            r = _eine(conn, "select zahl from portfolio.lauf where org = %s and lauf = %s and tag = %s",
                      (org, art, tag))
        return 0 if r is None else int(r["zahl"])

    # --- Gespraech zum Einreichen -------------------------------------------------------------

    def gespraech_beginnen(self, org: str, mitglied_id: str, jetzt: datetime) -> Gespraech:
        """Suchen und Anlegen unter der Sperre der Organisation: Zwei Klicks zugleich ergeben ein Gespraech."""
        return self._schreiben(org, _Umfang("offene_gespraeche", mitglied_id), jetzt,
                               lambda k: k.gespraech_beginnen(org, mitglied_id, jetzt))

    def gespraech(self, org: str, gespraech_id: str) -> Gespraech | None:
        if not _ist_kennung(gespraech_id):
            return None
        with self._lesen() as conn:
            return self._gespraeche(conn, org, gespraech_id).get(gespraech_id)

    def gespraeche_von(self, org: str, mitglied_id: str) -> list[Gespraech]:
        """Die Gespraeche der Person, das neueste zuerst."""
        if not _ist_kennung(mitglied_id):
            return []
        with self._lesen() as conn:
            werte = list(_gespraeche_aus(
                _alle(conn, "select id, mitglied_id, begonnen_am, stand, entwurf, vorhaben_id, wartet_seit"
                            " from portfolio.gespraech where org = %s and mitglied_id = %s order by folge for share",
                      (org, mitglied_id)),
                _alle(conn, "select gespraech_id, rolle, text, zeit from portfolio.gespraech_nachricht"
                            " where gespraech_id in (select id from portfolio.gespraech where org = %s"
                            " and mitglied_id = %s) order by gespraech_id, platz", (org, mitglied_id))).values())
        return _neueste_zuerst(werte, lambda g: g.begonnen_am)

    def nachricht_annehmen(self, org: str, gespraech_id: str, mitglied_id: str, text: str,
                           jetzt: datetime) -> Gespraech:
        """Unter der Sperre der Organisation: Zwei Nachrichten zugleich im selben Gespraech laufen nacheinander,
        und fuer die zweite wartet das Gespraech schon (`Gesperrt("antwortet_noch")`)."""
        return self._schreiben(org, _Umfang("gespraech", gespraech_id), jetzt, lambda k: k.nachricht_annehmen(
            org, gespraech_id, mitglied_id, text, jetzt))

    def antwort_speichern(self, org: str, gespraech_id: str, text: str, entwurf: Entwurf,
                          jetzt: datetime, seit: datetime) -> Gespraech:
        return self._schreiben(org, _Umfang("gespraech", gespraech_id), jetzt, lambda k: k.antwort_speichern(
            org, gespraech_id, text, entwurf, jetzt, seit))

    def antwort_gescheitert(self, org: str, gespraech_id: str, satz: str, jetzt: datetime,
                            seit: datetime) -> Gespraech:
        return self._schreiben(org, _Umfang("gespraech", gespraech_id), jetzt, lambda k: k.antwort_gescheitert(
            org, gespraech_id, satz, jetzt, seit))

    def gespraech_uebernehmen(self, org: str, gespraech_id: str, mitglied_id: str, jetzt: datetime) -> Projekt:
        """Vorhaben, Belege, Verlauf und der Stand des Gespraechs in einer Transaktion: ganz oder gar nicht."""
        return self._schreiben(org, _Umfang("gespraech", gespraech_id), jetzt, lambda k: k.gespraech_uebernehmen(
            org, gespraech_id, mitglied_id, jetzt))

    # --- Plan-Vorschlag ---------------------------------------------------------------------

    def plan(self, org: str, plan_id: str) -> PlanVorschlag | None:
        if not _ist_kennung(plan_id):
            return None
        with self._lesen() as conn:
            return _plaene_aus(
                _alle(conn, "select id, projekt_id, stand, begruendung, ganz_bestaetigt_von_id, ganz_bestaetigt_am,"
                            " verworfen_grund, angelegt_am from portfolio.plan where org = %s and id = %s for share",
                      (org, plan_id)),
                _alle(conn, "select plan_id, abteilung_id, start_monat, end_monat, pakete, bestaetigt_von_id,"
                            " bestaetigt_am from portfolio.plan_anteil where org = %s and plan_id = %s"
                            " order by platz", (org, plan_id))).get(plan_id)

    def plaene(self, org: str, projekt_id: str) -> list[PlanVorschlag]:
        """Die Vorschlaege zum Projekt, der neueste zuerst."""
        if not _ist_kennung(projekt_id):
            return []
        with self._lesen() as conn:
            werte = list(self._plaene(conn, org, projekt_id).values())
        return _neueste_zuerst(werte, lambda p: p.angelegt_am)

    def plan_anlegen(self, org: str, projekt_id: str, jetzt: datetime) -> PlanVorschlag:
        return self._schreiben(org, _projekt_umfang(projekt_id), jetzt, lambda k: k.plan_anlegen(
            org, projekt_id, jetzt))

    def plan_fuellen(self, org: str, plan_id: str, anteile: tuple[PlanAnteil, ...], begruendung: str,
                     jetzt: datetime) -> PlanVorschlag:
        return self._schreiben(org, _Umfang("plan", plan_id), jetzt, lambda k: k.plan_fuellen(
            org, plan_id, anteile, begruendung, jetzt))

    def plan_scheitern(self, org: str, plan_id: str, grund: str, jetzt: datetime) -> PlanVorschlag:
        return self._schreiben(org, _Umfang("plan", plan_id), jetzt, lambda k: k.plan_scheitern(
            org, plan_id, grund, jetzt))

    def plan_anteil_bestaetigen(self, org: str, plan_id: str, abteilung_id: str, urheber_id: str,
                                jetzt: datetime) -> PlanVorschlag:
        """Die letzte Bestaetigung wirkt in derselben Transaktion; die Sperre der Organisation ordnet zwei
        letzte Bestaetigungen nacheinander, also entstehen Anteile und Pakete genau einmal."""
        return self._schreiben(org, _Umfang("plan", plan_id), jetzt, lambda k: k.plan_anteil_bestaetigen(
            org, plan_id, abteilung_id, urheber_id, jetzt))

    def plan_ganz_bestaetigen(self, org: str, plan_id: str, urheber_id: str, jetzt: datetime) -> PlanVorschlag:
        return self._schreiben(org, _Umfang("plan", plan_id), jetzt, lambda k: k.plan_ganz_bestaetigen(
            org, plan_id, urheber_id, jetzt))

    def plan_verwerfen(self, org: str, plan_id: str, grund: str, urheber_id: str,
                       jetzt: datetime) -> PlanVorschlag:
        return self._schreiben(org, _Umfang("plan", plan_id), jetzt, lambda k: k.plan_verwerfen(
            org, plan_id, grund, urheber_id, jetzt))
