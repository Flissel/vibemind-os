"""Sperren, Grenzen und Rueckweg des Schemas gegen ein echtes Postgres.

Muster: spaces/abrechnung/tests/test_sperren_pg.py. Jeder Test bekommt eine frische Datenbank aus
`pg.datenbank`. Die meisten Faelle laufen einmal als Dienst-Rolle und einmal als Verwalter: Die
Rechte der Rolle sperren, und die Trigger sperren zusaetzlich fuer jeden, auch fuer den Verwalter.
Ohne PORTFOLIO_TEST_DSN werden die Tests mit Grund uebersprungen; nur die Tests am Ende (eigener
Rechner, Namensmuster) brauchen keine Datenbank.
"""
from __future__ import annotations

import secrets
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any, LiteralString

import psycopg
import pytest
from psycopg import errors, sql
from psycopg.types.json import Jsonb

from spaces.portfolio.tests import pg
from spaces.portfolio.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)
from spaces.portfolio.tests.test_schema import AENDERBAR, NIE_LOESCHEN, NUR_ANHAENGEN, TABELLEN

ORG = "org-a"
ANDERE_ORG = "org-b"
JETZT = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)
STAND = "0" * 64
# Je Tabelle, an die nur angehaengt wird, eine Spalte zum Aendern.
SPALTE_ZUM_AENDERN = {"verlauf": "neu", "org_verlauf": "neu", "zugriff": "weg", "entscheidung": "begruendung",
                      "bewertung": "empfehlung", "gespraech_nachricht": "text"}


@dataclass
class Sitzung:
    c: psycopg.Connection
    wer: str

    @property
    def ohne_recht(self) -> type[psycopg.Error]:
        """Der Fehler, wo die Rolle kein Recht hat und fuer alle anderen ein Trigger sperrt."""
        return errors.InsufficientPrivilege if self.wer == "dienst" else errors.RaiseException


@pytest.fixture(params=["dienst", "verwalter"])
def s(request: pytest.FixtureRequest, datenbank: tuple[pg.Dsn, pg.Dsn]) -> Iterator[Sitzung]:  # noqa: F811
    verwalter, dienst = datenbank
    with pg.verbinden(dienst if request.param == "dienst" else verwalter) as c:
        yield Sitzung(c, request.param)


@pytest.fixture()
def als_dienst(datenbank: tuple[pg.Dsn, pg.Dsn]) -> Iterator[psycopg.Connection]:  # noqa: F811
    with pg.verbinden(datenbank[1]) as c:
        yield c


@pytest.fixture()
def als_verwalter(datenbank: tuple[pg.Dsn, pg.Dsn]) -> Iterator[psycopg.Connection]:  # noqa: F811
    with pg.verbinden(datenbank[0]) as c:
        yield c


def eins(c: psycopg.Connection, satz: LiteralString | sql.Composable,
         werte: tuple[Any, ...] | dict[str, Any] = ()) -> Any:
    zeile = c.execute(satz, werte).fetchone()
    assert zeile is not None
    return zeile[0]


def scheitert(c: psycopg.Connection, satz: LiteralString | sql.Composable, werte: tuple[Any, ...] | dict[str, Any],
              fehler: type[psycopg.Error]) -> psycopg.Error:
    with pytest.raises(fehler) as gefangen:
        c.execute(satz, werte)
    return gefangen.value


def zahl(c: psycopg.Connection, tabelle: str) -> int:
    return int(eins(c, sql.SQL("SELECT count(*) FROM portfolio.{}").format(sql.Identifier(tabelle))))


# --- Bauhelfer: je Tabelle eine Zeile, so wie der Speicher sie anlegen wuerde -------------------

def bestand(c: psycopg.Connection, org: str = ORG, kennung: str = "member:1") -> dict[str, Any]:
    """Legt eine Organisation mit einer Zeile in jeder Tabelle an; gibt die Kennungen zurueck."""
    k: dict[str, Any] = {}
    c.execute("INSERT INTO portfolio.organisation (org) VALUES (%s)", (org,))
    k["abteilung"] = eins(c, "INSERT INTO portfolio.abteilung (org, name) VALUES (%s, 'Betrieb') RETURNING id", (org,))
    k["mitglied"] = eins(c, "INSERT INTO portfolio.mitglied (org, name, abteilung_id, stufe, zugang_kennung)"
                            " VALUES (%s, 'Ada', %s, 'geschaeftsfuehrung', %s) RETURNING id",
                         (org, k["abteilung"], kennung))
    k["anwaerter"] = eins(c, "INSERT INTO portfolio.anwaerter (org, kennung, name, gemeldet_am)"
                             " VALUES (%s, %s, 'Bo', %s) RETURNING id", (org, kennung + "-neu", JETZT))
    k["ziel"] = eins(c, "INSERT INTO portfolio.ziel (org, text) VALUES (%s, 'Mehr Kunden') RETURNING id", (org,))
    k["projekt"] = eins(c, "INSERT INTO portfolio.projekt (org, name, stand, art, auftraggeber, projektleitung_id,"
                           " eingereicht_von_id, eingereicht_am) VALUES (%s, 'Shop', 'laeuft', 'extern', 'Kunde',"
                           " %s, %s, %s) RETURNING id", (org, k["mitglied"], k["mitglied"], JETZT))
    k["anteil"] = eins(c, "INSERT INTO portfolio.anteil (org, projekt_id, abteilung_id, start_monat, end_monat)"
                          " VALUES (%s, %s, %s, '2026-01', '2026-06') RETURNING id", (org, k["projekt"], k["abteilung"]))
    k["arbeitspaket"] = eins(c, "INSERT INTO portfolio.arbeitspaket (org, anteil_id, titel, aufwand_pt)"
                                " VALUES (%s, %s, 'Bauen', 10) RETURNING id", (org, k["anteil"]))
    k["verlauf"] = eins(c, "INSERT INTO portfolio.verlauf (org, projekt_id, zeit, urheber_id, art, alt, neu)"
                           " VALUES (%s, %s, %s, %s, 'vorhaben_angelegt', '', 'Shop') RETURNING id",
                        (org, k["projekt"], JETZT, k["mitglied"]))
    k["org_verlauf"] = eins(c, "INSERT INTO portfolio.org_verlauf (org, zeit, urheber_id, art, alt, neu)"
                               " VALUES (%s, %s, '', 'anwaerter_gemeldet', '', 'Bo') RETURNING id", (org, JETZT))
    k["zugriff"] = eins(c, "INSERT INTO portfolio.zugriff (org, zeit, mitglied_id, projekt_id, feld, weg)"
                           " VALUES (%s, %s, %s, %s, 'vertrag_verweis', 'seite') RETURNING id",
                        (org, JETZT, k["mitglied"], k["projekt"]))
    k["einreichung"] = eins(c, "INSERT INTO portfolio.einreichung (projekt_id, org, name, art, auftraggeber, ziel,"
                               " nutzen, profiteure, abbruchkriterien, wunschtermin, aufwaende, ziel_id, geaendert_am)"
                               " VALUES (%s, %s, 'Shop', 'extern', 'Kunde', 'Verkaufen', 'Umsatz', 'Vertrieb', 'Keine',"
                               " '2026-06-30', %s, %s, %s) RETURNING projekt_id",
                            (k["projekt"], org, Jsonb(
                                [{"abteilung_id": k["abteilung"], "aufwand_pt": 10, "start_monat": "2026-01",
                                  "end_monat": "2026-06"}]), k["ziel"], JETZT))
    k["beleg"] = eins(c, "INSERT INTO portfolio.beleg (org, projekt_id, kurz, zu, beschreibung, verweis, angelegt_am)"
                         " VALUES (%s, %s, 'B1', 'nutzen', 'Umfrage', 'Ablage 7', %s) RETURNING id",
                      (org, k["projekt"], JETZT))
    k["pruefauftrag"] = eins(c, "INSERT INTO portfolio.pruefauftrag (org, projekt_id, anlass, angaben_stand,"
                                " angelegt_am) VALUES (%s, %s, 'eingang', %s, %s) RETURNING id",
                             (org, k["projekt"], STAND, JETZT))
    k["bewertung"] = eins(c, "INSERT INTO portfolio.bewertung (org, projekt_id, zeit, angaben_stand, raster_version,"
                             " sichten, prozent, empfehlung, anlass) VALUES (%s, %s, %s, %s, 2, '[]', 80, 'annehmen',"
                             " 'eingang') RETURNING id", (org, k["projekt"], JETZT, STAND))
    k["entscheidung"] = eins(c, "INSERT INTO portfolio.entscheidung (org, projekt_id, zeit, art, von_id, begruendung,"
                                " ueberstimmt, prozent, schwelle) VALUES (%s, %s, %s, 'angenommen', %s, '', false, 80,"
                                " 70) RETURNING id", (org, k["projekt"], JETZT, k["mitglied"]))
    k["vorziehen"] = eins(c, "INSERT INTO portfolio.vorziehen (org, projekt_id, gesetzt_von_id, gesetzt_am, grund)"
                             " VALUES (%s, %s, %s, %s, 'Messe') RETURNING id", (org, k["projekt"], k["mitglied"], JETZT))
    k["kapazitaet"] = eins(c, "INSERT INTO portfolio.kapazitaet (org, abteilung_id, monat, tage, gesetzt_von_id,"
                              " gesetzt_am) VALUES (%s, %s, '2026-01', 20, %s, %s) RETURNING monat",
                           (org, k["abteilung"], k["mitglied"], JETZT))
    k["gespraech"] = eins(c, "INSERT INTO portfolio.gespraech (org, mitglied_id, begonnen_am, stand)"
                             " VALUES (%s, %s, %s, 'offen') RETURNING id", (org, k["mitglied"], JETZT))
    k["gespraech_nachricht"] = eins(c, "INSERT INTO portfolio.gespraech_nachricht (gespraech_id, platz, rolle, text,"
                                       " zeit) VALUES (%s, 1, 'person', 'Hallo', %s) RETURNING platz",
                                    (k["gespraech"], JETZT))
    k["plan"] = eins(c, "INSERT INTO portfolio.plan (org, projekt_id, stand, angelegt_am)"
                        " VALUES (%s, %s, 'entsteht', %s) RETURNING id", (org, k["projekt"], JETZT))
    k["plan_anteil"] = eins(c, "INSERT INTO portfolio.plan_anteil (plan_id, org, platz, abteilung_id, start_monat,"
                               " end_monat, pakete) VALUES (%s, %s, 1, %s, '2026-01', '2026-03',"
                               " '[{\"titel\": \"Bauen\", \"aufwand_pt\": 5, \"fuer_space\": false}]') RETURNING platz",
                            (k["plan"], org, k["abteilung"]))
    k["lauf"] = eins(c, "INSERT INTO portfolio.lauf (org, lauf, tag, zahl) VALUES (%s, 'fuehren', %s, 1)"
                        " RETURNING tag", (org, date(2026, 12, 7)))
    assert set(k) | {"organisation"} == set(TABELLEN)
    return k


# --- Nur anhaengen, nie loeschen, nie leeren --------------------------------------------------

@pytest.mark.parametrize("tabelle", NUR_ANHAENGEN)
def test_nur_anhaengen(s: Sitzung, tabelle: str):
    bestand(s.c)
    name = sql.Identifier(tabelle)
    feld = sql.Identifier(SPALTE_ZUM_AENDERN[tabelle])
    for satz in (sql.SQL("UPDATE portfolio.{} SET {} = {}").format(name, feld, feld),
                 sql.SQL("DELETE FROM portfolio.{}").format(name),
                 sql.SQL("TRUNCATE portfolio.{}").format(name)):
        fehler = scheitert(s.c, satz, (), s.ohne_recht)
        if s.wer == "verwalter":
            assert str(fehler).startswith(f"portfolio.{tabelle}: "), str(fehler)
            assert "ist gesperrt, hier wird nur angehaengt." in str(fehler), str(fehler)
    assert zahl(s.c, tabelle) == 1


@pytest.mark.parametrize("tabelle", NIE_LOESCHEN)
def test_nie_loeschen_und_nie_leeren(s: Sitzung, tabelle: str):
    """Auch ein Verwalter loescht nichts. Leeren mit CASCADE nimmt die abhaengigen Tabellen mit; auch
    das scheitert (fuer den Dienst am Recht, fuer den Verwalter an einer Sperre)."""
    bestand(s.c)
    name = sql.Identifier(tabelle)
    fehler = scheitert(s.c, sql.SQL("DELETE FROM portfolio.{}").format(name), (), s.ohne_recht)
    if s.wer == "verwalter":
        assert str(fehler).splitlines()[0] == f"portfolio.{tabelle}: DELETE ist gesperrt, hier wird nichts geloescht."
    scheitert(s.c, sql.SQL("TRUNCATE portfolio.{} CASCADE").format(name), (), s.ohne_recht)
    assert zahl(s.c, tabelle) == 1
    assert all(zahl(s.c, t) >= 1 for t in TABELLEN)


def test_leeren_einer_einzelnen_tabelle_scheitert_an_ihrer_sperre(als_verwalter: psycopg.Connection):
    """Ohne CASCADE: eine Tabelle, auf die keine andere zeigt, scheitert an ihrer eigenen Sperre."""
    bestand(als_verwalter)
    for tabelle in ("lauf", "kapazitaet", "plan_anteil", "anwaerter"):
        fehler = scheitert(als_verwalter, sql.SQL("TRUNCATE portfolio.{}").format(sql.Identifier(tabelle)), (),
                           errors.RaiseException)
        assert str(fehler).splitlines()[0] == f"portfolio.{tabelle}: TRUNCATE ist gesperrt, hier wird nichts geloescht."


def test_rechte_der_rolle_in_der_datenbank(als_verwalter: psycopg.Connection):
    for tabelle in TABELLEN:
        erwartet = {"SELECT", "INSERT"} | ({"UPDATE"} if tabelle in AENDERBAR else set())
        hat = {recht for recht in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")
               if eins(als_verwalter, "SELECT has_table_privilege(%s, %s, %s)",
                       (pg.ROLLE, f"portfolio.{tabelle}", recht))}
        assert hat == erwartet, tabelle
    assert eins(als_verwalter, "SELECT has_schema_privilege(%s, 'portfolio', 'USAGE')", (pg.ROLLE,))
    assert not eins(als_verwalter, "SELECT has_schema_privilege(%s, 'portfolio', 'CREATE')", (pg.ROLLE,))
    assert eins(als_verwalter, "SELECT rolcanlogin FROM pg_roles WHERE rolname = %s", (pg.ROLLE,))  # nur im Test
    assert not eins(als_verwalter, "SELECT rolsuper OR rolcreaterole OR rolcreatedb OR rolbypassrls FROM pg_roles"
                                   " WHERE rolname = %s", (pg.ROLLE,))


def test_der_dienst_aendert_wo_der_kern_aendert(als_dienst: psycopg.Connection):
    c = als_dienst
    k = bestand(c)
    c.execute("UPDATE portfolio.projekt SET name = 'Laden', termin = '2026-09-30' WHERE id = %s", (k["projekt"],))
    c.execute("UPDATE portfolio.arbeitspaket SET stand = 'erledigt', erledigt_von_id = %s, erledigt_am = %s"
              " WHERE id = %s", (k["mitglied"], JETZT, k["arbeitspaket"]))
    c.execute("INSERT INTO portfolio.lauf AS l (org, lauf, tag, zahl) VALUES (%s, 'fuehren', %s, 1)"
              " ON CONFLICT (org, lauf, tag) DO UPDATE SET zahl = l.zahl + 1", (ORG, date(2026, 12, 7)))
    assert eins(c, "SELECT zahl FROM portfolio.lauf WHERE org = %s", (ORG,)) == 2
    c.execute("SELECT 1 FROM portfolio.organisation WHERE org = %s FOR UPDATE", (ORG,))
    scheitert(c, "UPDATE portfolio.anteil SET end_monat = '2026-07' WHERE id = %s", (k["anteil"],),
              errors.InsufficientPrivilege)


# --- Anwaerter: verschwinden nicht, sie bekommen einen Stand ---------------------------------

def test_anwaerter_einordnen_und_ablehnen_ohne_loeschen(s: Sitzung):
    k = bestand(s.c)
    s.c.execute("UPDATE portfolio.anwaerter SET stand = 'eingeordnet', entschieden_am = %s WHERE id = %s",
                (JETZT, k["anwaerter"]))
    # Danach aendert sich nichts mehr, auch nicht zurueck.
    for satz in ("UPDATE portfolio.anwaerter SET stand = 'wartet', entschieden_am = NULL WHERE id = %s",
                 "UPDATE portfolio.anwaerter SET stand = 'abgelehnt' WHERE id = %s",
                 "UPDATE portfolio.anwaerter SET name = 'Anders' WHERE id = %s"):
        scheitert(s.c, satz, (k["anwaerter"],), errors.RaiseException)
    neu = eins(s.c, "INSERT INTO portfolio.anwaerter (org, kennung, name, gemeldet_am) VALUES (%s, 'member:3', 'Cem',"
                    " %s) RETURNING id", (ORG, JETZT))
    s.c.execute("UPDATE portfolio.anwaerter SET stand = 'abgelehnt', entschieden_am = %s WHERE id = %s", (JETZT, neu))
    assert eins(s.c, "SELECT count(*) FROM portfolio.anwaerter WHERE org = %s", (ORG,)) == 2


def test_anwaerter_wartend_nur_stand_und_zeitpunkt(s: Sitzung):
    k = bestand(s.c)
    for satz in ("UPDATE portfolio.anwaerter SET name = 'Anders' WHERE id = %s",
                 "UPDATE portfolio.anwaerter SET kennung = 'member:9' WHERE id = %s",
                 "UPDATE portfolio.anwaerter SET gemeldet_am = now() WHERE id = %s"):
        scheitert(s.c, satz, (k["anwaerter"],), errors.RaiseException)
    # Ein Stand ohne Zeitpunkt (und umgekehrt) passt nicht zusammen.
    scheitert(s.c, "UPDATE portfolio.anwaerter SET stand = 'abgelehnt' WHERE id = %s", (k["anwaerter"],),
              errors.CheckViolation)
    scheitert(s.c, "UPDATE portfolio.anwaerter SET entschieden_am = now() WHERE id = %s", (k["anwaerter"],),
              errors.CheckViolation)


@pytest.mark.parametrize("stand", ["eingeordnet", "abgelehnt"])
def test_anwaerter_entsteht_nur_wartend(s: Sitzung, stand: str):
    bestand(s.c)
    scheitert(s.c, "INSERT INTO portfolio.anwaerter (org, kennung, name, gemeldet_am, stand, entschieden_am)"
                   " VALUES (%s, 'member:5', 'Dora', %s, %s, %s)", (ORG, JETZT, stand, JETZT), errors.RaiseException)


def test_eine_kennung_wartet_hoechstens_einmal(s: Sitzung):
    k = bestand(s.c)
    satz: LiteralString = ("INSERT INTO portfolio.anwaerter (org, kennung, name, gemeldet_am)"
                           " VALUES (%s, 'member:1-neu', 'Bo', %s) RETURNING id")
    scheitert(s.c, satz, (ORG, JETZT), errors.UniqueViolation)
    s.c.execute("UPDATE portfolio.anwaerter SET stand = 'abgelehnt', entschieden_am = %s WHERE id = %s",
                (JETZT, k["anwaerter"]))
    eins(s.c, satz, (ORG, JETZT))  # nach der Ablehnung darf sie sich wieder melden (die Frist prueft der Kern)
    bestand(s.c, ANDERE_ORG, "member:1")  # in einer anderen Organisation gibt es dieselbe Kennung auch


# --- Vertrag: Verweis bis 300 Zeichen, nie etwas wie eine Kontonummer -----------------------

def _vertrag(c: psycopg.Connection, projekt_id: str, stand: str, verweis: str) -> None:
    c.execute("UPDATE portfolio.projekt SET vertragsstand = %s, vertrag_verweis = %s WHERE id = %s",
              (stand, verweis, projekt_id))


def test_vertrag_verweis_hoechstens_300_zeichen(s: Sitzung):
    k = bestand(s.c)
    _vertrag(s.c, k["projekt"], "unterschrieben", "V" * 300)
    with pytest.raises(errors.CheckViolation):
        _vertrag(s.c, k["projekt"], "unterschrieben", "V" * 301)
    assert eins(s.c, "SELECT char_length(vertrag_verweis) FROM portfolio.projekt WHERE id = %s", (k["projekt"],)) == 300
    assert eins(s.c, "SELECT column_default FROM information_schema.columns WHERE table_schema = 'portfolio'"
                     " AND table_name = 'projekt' AND column_name = 'vertrag_verweis'") == "''::text"


@pytest.mark.parametrize("verweis", [
    "DE89370400440532013000",
    "de89 3704 0044 0532 0130 00",
    "Vertrag DE89 3704 0044 0532 0130 00 im Ordner",
    "ＤＥ８９３７０４００４４０５３２０１"
    "３０００",  # in voller Breite
])
def test_verweis_wie_eine_kontonummer_scheitert(s: Sitzung, verweis: str):
    k = bestand(s.c)
    with pytest.raises(errors.CheckViolation, match="projekt_verweis_ohne_bankdaten"):
        _vertrag(s.c, k["projekt"], "unterschrieben", verweis)


def test_ohne_vertrag_kein_verweis_und_ein_gewoehnlicher_verweis_geht(s: Sitzung):
    k = bestand(s.c)
    with pytest.raises(errors.CheckViolation, match="projekt_ohne_vertrag_ohne_verweis"):
        _vertrag(s.c, k["projekt"], "kein", "AN-2026-0007")
    _vertrag(s.c, k["projekt"], "beauftragt", "AN-2026-0007, Ablage Vertraege")
    _vertrag(s.c, k["projekt"], "kein", "")


# --- Kennungen, Grenzen, Eindeutigkeit, Organisation ----------------------------------------

def test_kennungen_32_zeichen_hex(s: Sitzung):
    k = bestand(s.c)
    for name in ("abteilung", "mitglied", "projekt", "verlauf", "gespraech", "plan"):
        assert len(k[name]) == 32 and all(z in "0123456789abcdef" for z in k[name]), name
    for falsch in ("nicht-hex", "A" * 32, "a" * 31, "0" * 33, "1234abcd-0000-0000-0000-000000000000"):
        scheitert(s.c, "INSERT INTO portfolio.abteilung (id, org, name) VALUES (%s, %s, 'Neu')", (falsch, ORG),
                  errors.CheckViolation)
    scheitert(s.c, "INSERT INTO portfolio.verlauf (org, projekt_id, zeit, urheber_id, art, alt, neu)"
                   " VALUES (%s, %s, %s, 'jemand', 'x', '', '')", (ORG, k["projekt"], JETZT), errors.CheckViolation)


@pytest.mark.parametrize("satz, werte", [
    ("UPDATE portfolio.mitglied SET name = %s", ("x" * 81,)),
    ("UPDATE portfolio.mitglied SET stufe = %s", ("chef",)),
    ("UPDATE portfolio.mitglied SET zugang_kennung = %s", ("",)),
    ("UPDATE portfolio.abteilung SET name = %s", ("",)),
    ("UPDATE portfolio.abteilung SET name = %s", ("x" * 81,)),
    ("UPDATE portfolio.ziel SET text = %s", ("x" * 301,)),
    ("UPDATE portfolio.organisation SET schwelle = %s", (101,)),
    ("UPDATE portfolio.projekt SET stand = %s", ("fertig",)),
    ("UPDATE portfolio.arbeitspaket SET aufwand_pt = %s", (0,)),
    ("UPDATE portfolio.arbeitspaket SET aufwand_pt = %s", (5001,)),
    ("UPDATE portfolio.arbeitspaket SET stand = %s", ("erledigt",)),          # ohne wer und wann
    ("UPDATE portfolio.kapazitaet SET tage = %s", (2001,)),
    ("UPDATE portfolio.kapazitaet SET monat = %s", ("2026-13",)),
    ("UPDATE portfolio.vorziehen SET grund = %s", ("",)),
    ("UPDATE portfolio.vorziehen SET grund = %s", ("x" * 1001,)),
    ("UPDATE portfolio.vorziehen SET entfernt_am = %s", (JETZT,)),            # ohne wer und warum
    ("UPDATE portfolio.pruefauftrag SET grund = %s", ("x" * 1001,)),
    ("UPDATE portfolio.pruefauftrag SET stand = %s", ("fertig",)),            # ohne beendet_am
    ("UPDATE portfolio.plan SET begruendung = %s", ("x" * 601,)),
    ("UPDATE portfolio.plan SET verworfen_grund = %s", ("x" * 1001,)),
    ("UPDATE portfolio.plan_anteil SET end_monat = %s", ("2025-12",)),        # vor dem Start
    ("UPDATE portfolio.plan_anteil SET pakete = %s", ("[]",)),
    ("UPDATE portfolio.gespraech SET stand = %s", ("wartet",)),               # ohne wartet_seit
    ("UPDATE portfolio.beleg SET kurz = %s", ("C1",)),
    ("UPDATE portfolio.einreichung SET aufwaende = %s", ("{}",)),
    ("UPDATE portfolio.einreichung SET nutzen = %s", ("x" * 2001,)),
    ("UPDATE portfolio.lauf SET zahl = %s", (121,)),
    ("UPDATE portfolio.lauf SET zahl = %s", (0,)),
])
def test_grenzen_und_staende(s: Sitzung, satz: LiteralString, werte: tuple[Any, ...]):
    bestand(s.c)
    scheitert(s.c, satz, werte, errors.CheckViolation)


@pytest.mark.parametrize("satz", [
    "INSERT INTO portfolio.entscheidung (org, projekt_id, zeit, art, von_id, begruendung, ueberstimmt, prozent,"
    " schwelle) SELECT org, id, now(), 'abgelehnt', projektleitung_id, repeat('x', 1001), false, NULL, 70"
    " FROM portfolio.projekt",
    "INSERT INTO portfolio.gespraech_nachricht (gespraech_id, platz, rolle, text, zeit)"
    " SELECT id, 2, 'agent', repeat('x', 2001), now() FROM portfolio.gespraech",
    "INSERT INTO portfolio.gespraech_nachricht (gespraech_id, platz, rolle, text, zeit)"
    " SELECT id, 2, 'person', '', now() FROM portfolio.gespraech",
    "INSERT INTO portfolio.bewertung (org, projekt_id, zeit, angaben_stand, raster_version, sichten, prozent,"
    " empfehlung, anlass) SELECT org, id, now(), 'kurz', 2, '[]', 50, 'annehmen', 'eingang' FROM portfolio.projekt",
    "INSERT INTO portfolio.anteil (org, projekt_id, abteilung_id, start_monat, end_monat)"
    " SELECT a.org, p.id, a.id, '2026-06', '2026-01' FROM portfolio.abteilung a, portfolio.projekt p",
])
def test_grenzen_beim_anhaengen(s: Sitzung, satz: LiteralString):
    bestand(s.c)
    scheitert(s.c, satz, (), errors.CheckViolation)


def test_tagesgrenze_je_lauf(s: Sitzung):
    bestand(s.c)
    tag = date(2026, 12, 8)
    s.c.execute("INSERT INTO portfolio.lauf (org, lauf, tag, zahl) VALUES (%s, 'pruefen', %s, 30),"
                " (%s, 'fuehren', %s, 120)", (ORG, tag, ORG, tag))
    for name in ("pruefen", "fuehren"):
        scheitert(s.c, "UPDATE portfolio.lauf SET zahl = zahl + 1 WHERE org = %s AND lauf = %s AND tag = %s",
                  (ORG, name, tag), errors.CheckViolation)


@pytest.mark.parametrize("satz", [
    # ein offener Pruefauftrag je Projekt
    "INSERT INTO portfolio.pruefauftrag (org, projekt_id, anlass, angaben_stand, angelegt_am)"
    " SELECT org, projekt_id, 'leitung', angaben_stand, now() FROM portfolio.pruefauftrag",
    # ein aktives Vorziehen je Projekt
    "INSERT INTO portfolio.vorziehen (org, projekt_id, gesetzt_von_id, gesetzt_am, grund)"
    " SELECT org, projekt_id, gesetzt_von_id, now(), 'Noch einmal' FROM portfolio.vorziehen",
    # ein Plan, der entsteht oder offen ist, je Projekt
    "INSERT INTO portfolio.plan (org, projekt_id, stand, angelegt_am)"
    " SELECT org, projekt_id, 'entsteht', now() FROM portfolio.plan",
    # ein Anteil je Abteilung und Projekt
    "INSERT INTO portfolio.anteil (org, projekt_id, abteilung_id, start_monat, end_monat)"
    " SELECT org, projekt_id, abteilung_id, '2027-01', '2027-02' FROM portfolio.anteil",
    # eine Zugangskennung je Organisation hoechstens einmal als Mitglied
    "INSERT INTO portfolio.mitglied (org, name, abteilung_id, stufe, zugang_kennung)"
    " SELECT org, 'Zweite', abteilung_id, 'mitarbeit', zugang_kennung FROM portfolio.mitglied",
    # jedes Kurzzeichen eines Belegs einmal je Projekt
    "INSERT INTO portfolio.beleg (org, projekt_id, kurz, zu, beschreibung, verweis, angelegt_am)"
    " SELECT org, projekt_id, kurz, 'risiko', 'Noch einer', 'Ablage', now() FROM portfolio.beleg",
    # eine Einreichung je Projekt
    "INSERT INTO portfolio.einreichung (projekt_id, org, name, art, auftraggeber, ziel, nutzen, profiteure,"
    " abbruchkriterien, aufwaende, geaendert_am) SELECT projekt_id, org, name, art, '', '', '', '', '', '[]', now()"
    " FROM portfolio.einreichung",
    # eine Nachricht je Platz
    "INSERT INTO portfolio.gespraech_nachricht (gespraech_id, platz, rolle, text, zeit)"
    " SELECT gespraech_id, platz, 'agent', 'Antwort', now() FROM portfolio.gespraech_nachricht",
])
def test_was_der_kern_einmal_haelt(s: Sitzung, satz: LiteralString):
    bestand(s.c)
    scheitert(s.c, satz, (), errors.UniqueViolation)


def test_nach_dem_abschluss_wieder_moeglich(s: Sitzung):
    """Die Eindeutigkeit gilt nur fuer das Offene: ein beendeter Pruefauftrag, ein entferntes Vorziehen und
    ein verworfener Plan sperren keinen neuen."""
    k = bestand(s.c)
    s.c.execute("UPDATE portfolio.pruefauftrag SET stand = 'fertig', beendet_am = %s WHERE id = %s",
                (JETZT, k["pruefauftrag"]))
    s.c.execute("UPDATE portfolio.vorziehen SET entfernt_von_id = gesetzt_von_id, entfernt_am = %s,"
                " entfernt_grund = 'Vorbei' WHERE id = %s", (JETZT, k["vorziehen"]))
    s.c.execute("UPDATE portfolio.plan SET stand = 'gescheitert', verworfen_grund = 'nicht_erreichbar'"
                " WHERE id = %s", (k["plan"],))
    s.c.execute("INSERT INTO portfolio.pruefauftrag (org, projekt_id, anlass, angaben_stand, angelegt_am)"
                " VALUES (%s, %s, 'leitung', %s, %s)", (ORG, k["projekt"], STAND, JETZT))
    s.c.execute("INSERT INTO portfolio.vorziehen (org, projekt_id, gesetzt_von_id, gesetzt_am, grund)"
                " VALUES (%s, %s, %s, %s, 'Wieder')", (ORG, k["projekt"], k["mitglied"], JETZT))
    s.c.execute("INSERT INTO portfolio.plan (org, projekt_id, stand, angelegt_am) VALUES (%s, %s, 'entsteht', %s)",
                (ORG, k["projekt"], JETZT))


def test_nichts_zeigt_in_eine_andere_organisation(s: Sitzung):
    a = bestand(s.c)
    b = bestand(s.c, ANDERE_ORG, "member:1")
    for satz, werte in [
        ("INSERT INTO portfolio.anteil (org, projekt_id, abteilung_id, start_monat, end_monat)"
         " VALUES (%s, %s, %s, '2026-01', '2026-02')", (ANDERE_ORG, a["projekt"], b["abteilung"])),
        ("INSERT INTO portfolio.mitglied (org, name, abteilung_id, stufe) VALUES (%s, 'Eve', %s, 'mitarbeit')",
         (ANDERE_ORG, a["abteilung"])),
        ("INSERT INTO portfolio.verlauf (org, projekt_id, zeit, urheber_id, art, alt, neu)"
         " VALUES (%s, %s, %s, '', 'x', '', '')", (ANDERE_ORG, a["projekt"], JETZT)),
        ("INSERT INTO portfolio.zugriff (org, zeit, mitglied_id, projekt_id, feld, weg)"
         " VALUES (%s, %s, %s, %s, 'vertrag_verweis', 'seite')", (ANDERE_ORG, JETZT, a["mitglied"], b["projekt"])),
        ("UPDATE portfolio.projekt SET projektleitung_id = %s WHERE id = %s", (a["mitglied"], b["projekt"])),
        # Plan-Anteile: kein Plan, keine Abteilung und keine bestaetigende Person einer anderen Organisation.
        ("INSERT INTO portfolio.plan_anteil (plan_id, org, platz, abteilung_id, start_monat, end_monat, pakete)"
         " VALUES (%s, %s, 2, %s, '2026-01', '2026-02', '[{}]')", (a["plan"], ANDERE_ORG, b["abteilung"])),
        ("INSERT INTO portfolio.plan_anteil (plan_id, org, platz, abteilung_id, start_monat, end_monat, pakete)"
         " VALUES (%s, %s, 2, %s, '2026-01', '2026-02', '[{}]')", (a["plan"], ORG, b["abteilung"])),
        ("UPDATE portfolio.plan_anteil SET bestaetigt_von_id = %s, bestaetigt_am = now() WHERE plan_id = %s",
         (b["mitglied"], a["plan"])),
        ("UPDATE portfolio.plan_anteil SET org = %s WHERE plan_id = %s", (ANDERE_ORG, a["plan"])),
    ]:
        scheitert(s.c, satz, werte, errors.ForeignKeyViolation)
    scheitert(s.c, "INSERT INTO portfolio.abteilung (org, name) VALUES ('org-unbekannt', 'Neu')", (),
              errors.ForeignKeyViolation)


# --- Rueckweg und Supabase-Rollen -----------------------------------------------------------

def _schema_und_rolle(c: psycopg.Connection) -> tuple[bool, bool]:
    return (bool(eins(c, "SELECT count(*) FROM pg_namespace WHERE nspname = 'portfolio'")),
            bool(eins(c, "SELECT count(*) FROM pg_roles WHERE rolname = %s", (pg.ROLLE,))))


def test_rueckweg(vorlage: pg.Vorlage):  # noqa: F811
    """Die Rolle gilt fuer den ganzen Server und laesst sich nur loeschen, wenn keine andere Datenbank
    Rechte fuer sie haelt: darum erst die Vorlage abbauen und danach wieder aufbauen."""
    name = pg.neuer_name("test")
    vorlage.abbauen()
    try:
        pg.anlegen(vorlage.verwalter_dsn, name)
        with pg.verbinden(pg.dsn_fuer(vorlage.verwalter_dsn, dbname=name)) as c:
            c.execute(pg.SCHEMA_SQL.read_bytes())
            assert _schema_und_rolle(c) == (True, True)
            c.execute(pg.RUECKWEG_SQL.read_bytes())
            assert _schema_und_rolle(c) == (False, False)
    finally:
        pg.loeschen(vorlage.verwalter_dsn, name)
        vorlage.aufbauen()


def test_zweiter_lauf_scheitert_am_vorhandenen_schema(als_verwalter: psycopg.Connection):
    with pytest.raises(errors.DuplicateSchema):
        als_verwalter.execute(pg.SCHEMA_SQL.read_bytes())


def test_supabase_rollen_bekommen_nichts(vorlage: pg.Vorlage):  # noqa: F811
    """Gibt es `anon` und `authenticated` und oeffnen Vorgaben der Datenbank neue Tabellen fuer sie,
    nimmt das Schema ihnen alles wieder. Die beiden Rollen entstehen nur fuer diesen Test."""
    name = pg.neuer_name("test")
    with pg.rollen_auf_zeit(vorlage.verwalter_dsn, pg.SUPABASE_ROLLEN):
        try:
            pg.anlegen(vorlage.verwalter_dsn, name)
            with pg.verbinden(pg.dsn_fuer(vorlage.verwalter_dsn, dbname=name)) as c:
                for art in ("TABLES", "SEQUENCES", "FUNCTIONS"):
                    c.execute(sql.SQL("ALTER DEFAULT PRIVILEGES GRANT ALL ON {} TO anon, authenticated, PUBLIC")
                              .format(sql.SQL(art)))
                c.execute(pg.SCHEMA_SQL.read_bytes())
                for rolle in (*pg.SUPABASE_ROLLEN, "public"):
                    assert not eins(c, "SELECT has_schema_privilege(%s, 'portfolio', 'USAGE')", (rolle,)), rolle
                    for tabelle in TABELLEN:
                        assert not eins(c, "SELECT has_table_privilege(%s, %s, 'SELECT, INSERT, UPDATE, DELETE')",
                                        (rolle, f"portfolio.{tabelle}")), (rolle, tabelle)
                    assert not eins(c, "SELECT bool_or(has_function_privilege(%s, p.oid, 'EXECUTE')) FROM pg_proc p"
                                       " JOIN pg_namespace n ON n.oid = p.pronamespace WHERE n.nspname = 'portfolio'",
                                    (rolle,)), rolle
        finally:
            pg.loeschen(vorlage.verwalter_dsn, name)


def _rolle_da(dsn: str, rolle: str) -> bool:
    with pg.verbinden(dsn) as c:
        return bool(eins(c, "SELECT count(*) FROM pg_roles WHERE rolname = %s", (rolle,)))


def test_rollen_auf_zeit_gehen_auch_nach_einem_fehler(vorlage: pg.Vorlage):  # noqa: F811
    """Selbst angelegte Rollen gehen auch dann, wenn der Block scheitert; eine Rolle, die es schon
    gab, bleibt. Eine Rolle aus einem abgebrochenen Lauf (mit Vermerk) raeumt `rollen_entfernen` ab,
    eine fremde gleichen Namens ohne Vermerk nicht."""
    dsn = vorlage.verwalter_dsn
    eigen, fremd = f"portfolio_probe_{secrets.token_hex(4)}", f"portfolio_fremd_{secrets.token_hex(4)}"
    with pg.verbinden(dsn) as c:
        c.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(fremd)))
    try:
        with pytest.raises(RuntimeError, match="^Abbruch$"):
            with pg.rollen_auf_zeit(dsn, (eigen, fremd)) as angelegt:
                assert angelegt == [eigen] and _rolle_da(dsn, eigen)
                raise RuntimeError("Abbruch")
        assert (_rolle_da(dsn, eigen), _rolle_da(dsn, fremd)) == (False, True)

        assert pg.rollen_anlegen(dsn, (eigen,)) == [eigen]          # wie ein Lauf, der nie aufraeumt
        assert pg.rollen_entfernen(dsn, (eigen, fremd)) == [eigen]
        assert (_rolle_da(dsn, eigen), _rolle_da(dsn, fremd)) == (False, True)
    finally:
        with pg.verbinden(dsn) as c:
            for rolle in (eigen, fremd):
                c.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(rolle)))


# --- nur am eigenen Rechner (ohne Datenbank) ------------------------------------------------

GEHEIM = "geheim-0815"


@pytest.mark.parametrize("dsn", [
    f"postgresql://verwalter:{GEHEIM}@db.example.invalid:5432/postgres",
    f"host=192.0.2.5 port=5432 user=verwalter password={GEHEIM} dbname=postgres",
    f"host=127.0.0.1 hostaddr=192.0.2.5 user=verwalter password={GEHEIM}",
    f"host=localhost,db.example.invalid user=verwalter password={GEHEIM}",
    f"host=127.0.0.1, user=verwalter password={GEHEIM}",
    f"user=verwalter password={GEHEIM} dbname=postgres",
    f"host=127.0.0.1 service=fremd password={GEHEIM}",
    f"keine dsn {GEHEIM}",
])
def test_pg_nur_am_eigenen_rechner(monkeypatch: pytest.MonkeyPatch, dsn: str):
    def nie(*_: object, **__: object) -> None:
        raise AssertionError("Es wurde verbunden.")

    monkeypatch.setattr(psycopg, "connect", nie)
    monkeypatch.setattr(psycopg.Connection, "connect", nie)
    monkeypatch.setenv(pg.TEST_DSN_NAME, dsn)
    with pytest.raises(pg.NichtLokal) as fehler:
        pg.verwalter_dsn()
    assert pg.TEST_DSN_NAME in str(fehler.value) and GEHEIM not in str(fehler.value)


def test_pg_eigener_rechner_und_umgebung(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("PGHOSTADDR", raising=False)
    monkeypatch.delenv("PGSERVICE", raising=False)
    for dsn in (f"postgresql://v:{GEHEIM}@127.0.0.1:55432/postgres", f"host=localhost password={GEHEIM}",
                f"postgresql://v:{GEHEIM}@[::1]:5432/postgres", f"host=127.0.0.1 hostaddr=::1 password={GEHEIM}"):
        monkeypatch.setenv(pg.TEST_DSN_NAME, dsn)
        geprueft = pg.verwalter_dsn()
        assert geprueft == dsn and repr(geprueft) == "<DSN>" and GEHEIM not in repr((geprueft, geprueft))
    monkeypatch.setenv("PGHOSTADDR", "192.0.2.5")
    with pytest.raises(pg.NichtLokal):
        pg.verwalter_dsn()
    monkeypatch.delenv(pg.TEST_DSN_NAME)
    assert pg.verwalter_dsn() is None


def test_nur_das_eigene_namensmuster():
    assert pg.eigener_name("portfolio_test_0123abcd") and pg.eigener_name("portfolio_vorlage_0123abcd")
    for name in ("postgres", "portfolio", "portfolio_test_0123abcde", "portfolio_test_0123ABCD",
                 "abrechnung_test_0123abcd", "portfolio_echt_0123abcd"):
        assert not pg.eigener_name(name), name


def test_fremde_datenbank_wird_nie_angefasst(monkeypatch: pytest.MonkeyPatch):
    """Anlegen und Loeschen brechen bei einem fremden Namen ab, bevor sie verbinden; auch unter `python -O`."""
    def nie(*_: object, **__: object) -> None:
        raise AssertionError("Es wurde verbunden.")

    monkeypatch.setattr(pg, "verbinden", nie)
    for aufruf in (lambda: pg.loeschen("host=127.0.0.1", "postgres"),
                   lambda: pg.anlegen("host=127.0.0.1", "abrechnung_test_0123abcd"),
                   lambda: pg.anlegen("host=127.0.0.1", "portfolio_test_0123abcd", "postgres")):
        with pytest.raises(ValueError, match="^Kein Name der Portfolio-Tests"):
            aufruf()
