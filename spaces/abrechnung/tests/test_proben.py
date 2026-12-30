"""Tests der Proben: Speicher-Probe (gegen das Test-Postgres, pg.datenbank) und Rauchprobe (gegen
die App im Gedaechtnis, kein Netz).

Die Speicher-Probe darf nichts schreiben: Die Tests zaehlen die Zeilen jeder Tabelle vor und nach
der Probe. Dass sie "bestanden" nur meldet, wenn die Datenbank wirklich ablehnt, zeigt ein Test,
der in seiner Wegwerf-Datenbank eine Sperre entfernt.
"""
from __future__ import annotations

import inspect
import io
import json
import logging
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Iterator

import httpx
import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict
from fastapi.testclient import TestClient
from starlette.responses import Response

from spaces.abrechnung import pg_speicher, zutritt
from spaces.abrechnung.deploy import quellen_probe, speicher_probe
from spaces.abrechnung.deploy import rauchprobe as rauch
from spaces.abrechnung.dienst import ZEITGRENZEN, app_bauen
from spaces.abrechnung.druck import Aussteller
from spaces.abrechnung.modell import PaketZeile, Position, Urheber
from spaces.abrechnung.pg_speicher import PgSpeicher
from spaces.abrechnung.pm_leser import PmLeser
from spaces.abrechnung.quellen import MAILS_TAGE
from spaces.abrechnung.regeln import geschaeftstag
from spaces.abrechnung.sales_leser import SalesLeser
from spaces.abrechnung.speicher import Gestoert, Speicher, SpeicherImGedaechtnis, ZeilenEingabe
from spaces.abrechnung.tests import pg, test_deploy
from spaces.abrechnung.tests.hilfen import Holen, einlass_fuer, pool_fuer
from spaces.abrechnung.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)
from spaces.abrechnung.tests.pm_attrappe import TOKEN as PM_TOKEN
from spaces.abrechnung.tests.pm_attrappe import URL as PM_URL
from spaces.abrechnung.tests.pm_attrappe import PmAttrappe
from spaces.abrechnung.tests.test_quellen_wege import SalesAttrappe

ORG = "beispiel"
M = Urheber("Fenja", "mensch")
T = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)
SCHLUESSEL = "dienst-schluessel-0123456789abcdefghij"      # erfunden, 38 Zeichen
AU = Aussteller("Beispiel-Betrieb", "Am Hof 2\n00000 Beispielstadt", "", "Erfundener Hinweis zur Steuer.")
# Was die Probe ohne vorhandene Zeile prueft: das Leeren der Pakete, ihrer Zeilen, der Anhaeng-Tabellen und der Vertraege.
LEEREN_001 = ["fassung_verworfen leeren gesperrt", "paket_ausgeblendet leeren gesperrt", "paket leeren gesperrt",
              "paket_zeile leeren gesperrt"]
LEEREN_GESPERRT = [*LEEREN_001, "vertrag leeren gesperrt"]
SCHEMA_002 = "schema_002 eingespielt"
SCHEMA_003 = "schema_003 eingespielt"
SCHEMA_004 = "schema_004 eingespielt"
# Die Spaltenrechte der Dienst-Rolle am Vertrag nach 003: die drei Spalten der Weitergabe ja, den Kunden nicht.
RECHTE_003 = ["recht weitergegeben_am schreiben", "recht weitergabe_abgelehnt_am schreiben",
              "recht weitergabe_abgelehnt_grund schreiben", "kein recht kunde_id schreiben"]
LESEND = {n for n, w in vars(Speicher).items()
          if inspect.isfunction(w) and not n.startswith("_") and "urheber" not in inspect.signature(w).parameters}


def zeilen_je_tabelle(verwalter: str) -> dict[str, int]:
    with pg.verbinden(verwalter) as c:
        return {t: c.execute(f"select count(*) from abrechnung.{t}").fetchone()[0]  # type: ignore[index]
                for t in pg_speicher.SPALTEN}


def befuellen(s: PgSpeicher, org: str = ORG, vertrag: bool = True) -> None:
    """Eine Fassung, eine ersetzte kommende Fassung, ein Paket und ein ausgeblendetes, ein Kunde, ein
    angenommenes Angebot mit Vertrag: in jeder Tabelle mindestens eine Zeile (ohne `vertrag` keinen Vertrag). Die
    kommende Fassung liegt nach der Uhr der Datenbank in der Zukunft, sonst liesse sie sich nicht ersetzen."""
    beratung = [Position("beratung", "Beratung", "stunde", 12000, "")]
    s.fassung_anlegen(org, date(2026, 1, 1), beratung, M, T)
    jetzt = max(T, datetime.now(timezone.utc))
    kommend = s.fassung_anlegen(org, geschaeftstag(jetzt) + timedelta(days=30), beratung, M, jetzt)
    s.fassung_anlegen(org, kommend.gueltig_ab, beratung, M, jetzt, ersetzt=kommend.id)
    s.paket_anlegen(org, "Start", [PaketZeile("beratung", 100)], M, T)
    alt = s.paket_anlegen(org, "Alt", [PaketZeile("beratung", 200)], M, T)
    s.paket_ausblenden(org, alt.id, M, T)
    k = s.kunde_anlegen(org, "Beispiel GmbH", "<Anschrift>", "", "", M, T)
    a = s.angebot_speichern(org, None, None, k.id, [ZeilenEingabe("beratung", 100)], 30, M, T)
    s.angebot_senden(org, a.id, a.version, k.version, M, T, aussteller=AU)
    s.angebot_entscheiden(org, a.id, "angenommen", "", M, T)
    if vertrag:
        s.vertrag_unterschreiben(org, a.id, None, None, None, None, M, T)


@pytest.fixture()
def dienst_pool(datenbank) -> Iterator:  # noqa: F811
    with pool_fuer(datenbank[1]) as pool:
        yield pool


# --- Speicher-Probe gegen das Test-Postgres ------------------------------------------------------

def test_lesend_sind_die_neun_lese_methoden():
    assert LESEND == {"fassungen", "pakete", "kunden", "kunde", "angebote", "angebot", "verlauf", "vertraege",
                      "organisationen"}


def test_speicher_probe_gruen_und_ohne_reste(datenbank, dienst_pool):  # noqa: F811
    befuellen(PgSpeicher(dienst_pool))
    vorher = zeilen_je_tabelle(datenbank[0])
    assert all(vorher.values()), vorher
    ergebnis = speicher_probe.probe(dienst_pool, ORG)
    assert ergebnis and all(ok for _, ok in ergebnis), ergebnis
    assert [n for n, _ in ergebnis if "gesperrt" in n] == [
        "verlauf aendern gesperrt", "verlauf loeschen gesperrt", "fassung aendern gesperrt",
        "fassung loeschen gesperrt", "vertrag aendern gesperrt", "vertrag loeschen gesperrt",
        "vertrag kunde aendern gesperrt", *LEEREN_GESPERRT]
    assert (SCHEMA_002, True) in ergebnis and ("vertraege lesen", True) in ergebnis
    assert (SCHEMA_003, True) in ergebnis and [n for n, _ in ergebnis if "recht" in n] == RECHTE_003
    assert (SCHEMA_004, True) in ergebnis
    assert zeilen_je_tabelle(datenbank[0]) == vorher


def test_speicher_probe_als_verwalter_trifft_die_trigger(datenbank):  # noqa: F811
    """Der Verwalter hat alle Rechte; abgelehnt wird dort nur durch die Trigger."""
    with pool_fuer(datenbank[1]) as pool:
        befuellen(PgSpeicher(pool))
    vorher = zeilen_je_tabelle(datenbank[0])
    with pool_fuer(datenbank[0]) as pool:
        ergebnis = speicher_probe.probe(pool, ORG)
    assert ergebnis and all(ok for _, ok in ergebnis), ergebnis
    assert zeilen_je_tabelle(datenbank[0]) == vorher


def test_speicher_probe_meldet_eine_fehlende_sperre(datenbank):  # noqa: F811
    with pool_fuer(datenbank[1]) as pool:
        befuellen(PgSpeicher(pool))
    with pg.verbinden(datenbank[0]) as c:       # nur in dieser Wegwerf-Datenbank
        c.execute("drop trigger nur_anhaengen on abrechnung.verlauf")
    vorher = zeilen_je_tabelle(datenbank[0])
    with pool_fuer(datenbank[0]) as pool:
        ergebnis = dict(speicher_probe.probe(pool, ORG))
    assert ergebnis["verlauf aendern gesperrt"] is False and ergebnis["verlauf loeschen gesperrt"] is False
    assert ergebnis["fassung aendern gesperrt"] is True and ergebnis["fassung loeschen gesperrt"] is True
    assert zeilen_je_tabelle(datenbank[0]) == vorher, "der Versuch wurde zurueckgerollt"


def test_speicher_probe_meldet_eine_fehlende_sperre_des_vertrags(datenbank):  # noqa: F811
    """Aendern, Loeschen und Leeren eines Vertrags: Fehlt die Sperre, meldet die Probe es, und jeder
    Versuch wird zurueckgerollt."""
    with pool_fuer(datenbank[1]) as pool:
        befuellen(PgSpeicher(pool))
    with pg.verbinden(datenbank[0]) as c:       # nur in dieser Wegwerf-Datenbank
        c.execute("drop trigger nur_weitergabe on abrechnung.vertrag")      # 003
        c.execute("drop trigger nie_loeschen on abrechnung.vertrag")
        c.execute("drop trigger nie_leeren on abrechnung.vertrag")
    vorher = zeilen_je_tabelle(datenbank[0])
    with pool_fuer(datenbank[0]) as pool:
        ergebnis = dict(speicher_probe.probe(pool, ORG))
    assert ergebnis["vertrag aendern gesperrt"] is False and ergebnis["vertrag loeschen gesperrt"] is False
    assert ergebnis["vertrag leeren gesperrt"] is False
    assert ergebnis["verlauf aendern gesperrt"] is True and ergebnis["paket leeren gesperrt"] is True
    assert zeilen_je_tabelle(datenbank[0]) == vorher, "der Versuch wurde zurueckgerollt"


def test_speicher_probe_aendert_am_vertrag_wirklich_einen_wert(datenbank):  # noqa: F811
    """Die Probe versucht am Vertrag einen echten Wertwechsel einer fremden Spalte, kein wertgleiches UPDATE:
    Auch gegen eine Sperre, die wertgleiche UPDATEs durchliesse, meldet sie das Aendern als gesperrt, weil
    der Zweig „fremde Spalte“ greift. Der Versuch wird zurueckgerollt."""
    with pool_fuer(datenbank[1]) as pool:
        befuellen(PgSpeicher(pool))
    [funktion] = re.findall(r"CREATE FUNCTION abrechnung\.vertrag_weitergabe_sperre\(\).*?\n\$\$;",
                            pg.SCHEMA_003_SQL.read_text(encoding="utf-8"), flags=re.S)
    ohne_wertgleich, anzahl = re.subn(
        r"\n\s+OR \(NEW\.weitergegeben_am, NEW\.weitergabe_abgelehnt_am, NEW\.weitergabe_abgelehnt_grund\)"
        r"\n\s+IS NOT DISTINCT FROM \([^)]*\)", "", funktion)
    assert anzahl == 1
    with pg.verbinden(datenbank[0]) as c:       # nur in dieser Wegwerf-Datenbank
        c.execute(ohne_wertgleich.replace("CREATE FUNCTION", "CREATE OR REPLACE FUNCTION", 1).encode())
        # So liesse die Sperre ein wertgleiches UPDATE durch (die alte Probe hielte das fuer eine Luecke).
        c.execute("update abrechnung.vertrag set unterschrieben_am = unterschrieben_am")
    vorher = zeilen_je_tabelle(datenbank[0])
    with pool_fuer(datenbank[0]) as pool:
        ergebnis = dict(speicher_probe.probe(pool, ORG))
    assert ergebnis["vertrag aendern gesperrt"] is True and ergebnis["vertrag loeschen gesperrt"] is True
    assert "unterschrieben_am" not in speicher_probe._VERTRAG_AENDERN
    assert zeilen_je_tabelle(datenbank[0]) == vorher


def test_speicher_probe_versucht_am_vertrag_den_kunden_zu_wechseln(datenbank):  # noqa: F811
    """Zusaetzlich zum Namen versucht die Probe, am Vertrag `kunde_id` zu wechseln, in der zurueckgerollten
    Transaktion. Laesst die Sperre aus 003 gerade diese Spalte durch, meldet die Probe genau das als FEHLER,
    auch wenn das Aendern des Namens weiter gesperrt ist. (Die Sperre wird dafuer an zwei Stellen geoeffnet:
    Ohne den Zweig „aendert die Weitergabe nicht“ geht ein UPDATE ohne Weitergabe bis zum Vergleich der
    uebrigen Spalten, und aus diesem Vergleich faellt `kunde_id` heraus.)"""
    with pool_fuer(datenbank[1]) as pool:
        befuellen(PgSpeicher(pool))
    [funktion] = re.findall(r"CREATE FUNCTION abrechnung\.vertrag_weitergabe_sperre\(\).*?\n\$\$;",
                            pg.SCHEMA_003_SQL.read_text(encoding="utf-8"), flags=re.S)
    ohne_wertgleich, anzahl = re.subn(
        r"\n\s+OR \(NEW\.weitergegeben_am, NEW\.weitergabe_abgelehnt_am, NEW\.weitergabe_abgelehnt_grund\)"
        r"\n\s+IS NOT DISTINCT FROM \([^)]*\)", "", funktion)
    assert anzahl == 1
    weitergabe = "- 'weitergegeben_am' - 'weitergabe_abgelehnt_am' - 'weitergabe_abgelehnt_grund'"
    ohne_kunde = ohne_wertgleich.replace(weitergabe, weitergabe + " - 'kunde_id'")
    assert ohne_kunde.count("'kunde_id'") == 2
    with pg.verbinden(datenbank[0]) as c:       # nur in dieser Wegwerf-Datenbank
        c.execute(ohne_kunde.replace("CREATE FUNCTION", "CREATE OR REPLACE FUNCTION", 1).encode())
    vorher = zeilen_je_tabelle(datenbank[0])
    with pg.verbinden(datenbank[0]) as c:
        kunden_vorher = c.execute("select id, kunde_id from abrechnung.vertrag order by id").fetchall()
    with pool_fuer(datenbank[0]) as pool:
        ergebnis = speicher_probe.probe(pool, ORG)
    namen = dict(ergebnis)
    assert namen["vertrag kunde aendern gesperrt"] is False
    assert namen["vertrag aendern gesperrt"] is True and namen["vertrag loeschen gesperrt"] is True
    aus = io.StringIO()
    assert speicher_probe.ausgeben(ergebnis, aus) == 1
    assert "FEHLER vertrag kunde aendern gesperrt\n" in aus.getvalue()
    assert "kunde_id" in speicher_probe._VERTRAG_KUNDE_AENDERN
    assert zeilen_je_tabelle(datenbank[0]) == vorher
    with pg.verbinden(datenbank[0]) as c:
        assert c.execute("select id, kunde_id from abrechnung.vertrag order by id").fetchall() == kunden_vorher


def test_speicher_probe_prueft_die_spaltenrechte_der_weitergabe(datenbank):  # noqa: F811
    """Die Dienst-Rolle darf nach 003 genau die drei Spalten der Weitergabe schreiben, den Kunden nicht.
    Fehlt ein Recht oder kommt eines dazu, meldet die Probe es; sie schreibt dabei nichts."""
    with pool_fuer(datenbank[1]) as pool:
        befuellen(PgSpeicher(pool))
    with pg.verbinden(datenbank[0]) as c:       # nur in dieser Wegwerf-Datenbank
        c.execute("revoke update (weitergabe_abgelehnt_grund) on abrechnung.vertrag from abrechnung_dienst")
        c.execute("grant update (kunde_id) on abrechnung.vertrag to abrechnung_dienst")
    vorher = zeilen_je_tabelle(datenbank[0])
    for dsn in (datenbank[1], datenbank[0]):    # als Dienst und als Verwalter: gefragt wird nach der Dienst-Rolle
        with pool_fuer(dsn) as pool:
            ergebnis = speicher_probe.probe(pool, ORG)
        namen = dict(ergebnis)
        assert [n for n, _ in ergebnis if "recht" in n] == RECHTE_003
        assert namen["recht weitergegeben_am schreiben"] is True and namen["recht weitergabe_abgelehnt_am schreiben"]
        assert namen["recht weitergabe_abgelehnt_grund schreiben"] is False
        assert namen["kein recht kunde_id schreiben"] is False
        # Die Sperre aus 003 haelt den Wechsel des Kunden trotzdem auf.
        assert namen["vertrag kunde aendern gesperrt"] is True
        assert speicher_probe.ausgeben(ergebnis, io.StringIO()) == 1
    assert zeilen_je_tabelle(datenbank[0]) == vorher


def test_speicher_probe_meldet_eine_fehlende_sperre_einer_anhaeng_tabelle(datenbank):  # noqa: F811
    """Leeren prueft die Probe ohne vorhandene Zeile: Fehlt die Sperre, meldet sie es, und der Versuch
    wird zurueckgerollt."""
    with pool_fuer(datenbank[1]) as pool:
        befuellen(PgSpeicher(pool))
    with pg.verbinden(datenbank[0]) as c:       # nur in dieser Wegwerf-Datenbank
        c.execute("drop trigger nie_leeren on abrechnung.paket_ausgeblendet")
    vorher = zeilen_je_tabelle(datenbank[0])
    with pool_fuer(datenbank[0]) as pool:
        ergebnis = dict(speicher_probe.probe(pool, ORG))
    assert ergebnis["paket_ausgeblendet leeren gesperrt"] is False
    assert ergebnis["fassung_verworfen leeren gesperrt"] is True
    assert zeilen_je_tabelle(datenbank[0]) == vorher, "der Versuch wurde zurueckgerollt"


def test_speicher_probe_ohne_daten_ist_nicht_bestanden(datenbank, dienst_pool):  # noqa: F811
    ergebnis = speicher_probe.probe(dienst_pool, ORG)
    offen = [(n, ok) for n, ok in ergebnis if n.startswith(speicher_probe.NICHT_PRUEFBAR)]
    assert [ok for _, ok in offen] == [False, False, False]
    assert "verlauf" in offen[0][0] and "fassung" in offen[1][0] and "vertrag" in offen[2][0]
    assert all(ok for n, ok in ergebnis if not n.startswith(speicher_probe.NICHT_PRUEFBAR)), ergebnis
    # Nur das Leeren laesst sich ohne vorhandene Zeile pruefen.
    assert [n for n, ok in ergebnis if "gesperrt" in n and ok] == LEEREN_GESPERRT
    assert all(v == 0 for v in zeilen_je_tabelle(datenbank[0]).values())


def test_speicher_probe_main_gegen_die_datenbank(datenbank, tmp_path, capsys):  # noqa: F811
    """Ganz durch: DSN aus der Datei (mit CRLF), Pool mit Zeitgrenzen; leer 3, befuellt 0."""
    (tmp_path / "dsn").write_text(str(datenbank[1]) + "\r\n", encoding="utf-8")
    env = {"ABRECHNUNG_DSN_FILE": str(tmp_path / "dsn"), "VIBEMIND_ZUGANG_ORGANISATION": ORG}
    assert speicher_probe.main(env) == 3
    zeilen = capsys.readouterr().out.splitlines()
    assert [z.split()[0] for z in zeilen] == ["ok"] * 17 + ["OFFEN"] * 3 + ["ok"] * 5
    assert zeilen[8] == "ok organisationen lesen"
    assert zeilen[9:11] == ["ok isolation read committed", f"ok {SCHEMA_002}"]
    assert zeilen[11:17] == [f"ok {SCHEMA_003}", *(f"ok {n}" for n in RECHTE_003), f"ok {SCHEMA_004}"]
    with pool_fuer(datenbank[1]) as pool:
        befuellen(PgSpeicher(pool))
    assert speicher_probe.main(env) == 0
    ausgabe = capsys.readouterr()
    assert [z.split()[0] for z in ausgabe.out.splitlines()] == ["ok"] * 29
    assert "abrechnung_dienst" not in ausgabe.out + ausgabe.err and "127.0.0.1" not in ausgabe.out + ausgabe.err


def test_speicher_probe_ohne_vertrag_ist_nur_der_vertrag_offen(datenbank, dienst_pool):  # noqa: F811
    """Der Stand nach Migration 002, solange niemand einen Vertrag unterschrieben hat: alles ok ausser
    Aendern und Loeschen eines Vertrags, Rueckgabe 3. Leeren ist auch ohne Vertrag gesperrt."""
    befuellen(PgSpeicher(dienst_pool), vertrag=False)
    ergebnis = speicher_probe.probe(dienst_pool, ORG)
    assert [n for n, ok in ergebnis if not ok] == [
        f"{speicher_probe.NICHT_PRUEFBAR}vertrag aendern und loeschen (noch kein Eintrag)"]
    assert ("vertrag leeren gesperrt", True) in ergebnis and len(ergebnis) == 27
    assert speicher_probe.ausgeben(ergebnis, io.StringIO()) == 3


def test_speicher_probe_auf_002_ohne_003_meldet_das_schema(vorlage):  # noqa: F811
    """Gegen eine Datenbank mit 001 und 002, aber ohne 003: ein klarer FEHLER fuer das Schema 003, kein
    Absturz. Die Spaltenrechte der Weitergabe fragt sie dann nicht (die Spalten fehlen); die Sperren des
    Vertrags aus 002 prueft sie weiter."""
    with pg.datenbank_mit(vorlage, pg.SCHEMA_SQL, pg.SCHEMA_002_SQL) as (verwalter, dienst):
        for dsn in (dienst, verwalter):
            with pool_fuer(dsn) as pool:
                ergebnis = speicher_probe.probe(pool, ORG)
            namen = dict(ergebnis)
            assert namen[SCHEMA_002] is True and namen[SCHEMA_003] is False
            assert namen["isolation read committed"] is True and namen["vertrag leeren gesperrt"] is True
            assert not any("recht" in n for n in namen)
            aus = io.StringIO()
            assert speicher_probe.ausgeben(ergebnis, aus) == 1
            assert f"FEHLER {SCHEMA_003}\n" in aus.getvalue()


def test_speicher_probe_auf_003_ohne_004_meldet_das_schema(vorlage):  # noqa: F811
    """Gegen eine Datenbank mit 001 bis 003, aber ohne 004: ein klarer FEHLER fuer das Schema 004, kein
    Absturz. Nur die Angebote lassen sich dann nicht lesen; alles aus 001 bis 003 prueft sie weiter."""
    with pg.datenbank_mit(vorlage, pg.SCHEMA_SQL, pg.SCHEMA_002_SQL, pg.SCHEMA_003_SQL) as (verwalter, dienst):
        for dsn in (dienst, verwalter):
            with pool_fuer(dsn) as pool:
                ergebnis = speicher_probe.probe(pool, ORG)
            assert [n for n, ok in ergebnis if not ok and not n.startswith(speicher_probe.NICHT_PRUEFBAR)] == [
                "angebote lesen: Gestoert", "angebot lesen: Gestoert", SCHEMA_004]
            assert [n for n, _ in ergebnis if "recht" in n] == RECHTE_003
            aus = io.StringIO()
            assert speicher_probe.ausgeben(ergebnis, aus) == 1
            assert f"FEHLER {SCHEMA_004}\n" in aus.getvalue()


def test_spaltenrechte_wie_in_der_anleitung(vorlage):  # noqa: F811
    """Der Pruefschritt der Spaltenrechte aus „Migration 003 und Sales-Anbindung“, wortgleich gegen die
    Schema-Dateien: genau die Zeile, die die Anleitung erwartet."""
    schritte = test_deploy._schritte(test_deploy._abschnitte()[test_deploy.MIGRATION_003], r"\d+\. ")
    [schritt] = [s for s in schritte if "has_column_privilege" in s]
    treffer = re.search(r"`printf '%s\\n' \"(SELECT [^\"]+)\" \| <psql> -At` liefert `([tf|]+)`", schritt)
    assert treffer, schritt[:80]
    with pg.datenbank_mit(vorlage, *pg.SCHEMA_DATEIEN) as (verwalter, _), pg.verbinden(verwalter) as c:
        zeile = c.execute(treffer[1]).fetchone()  # type: ignore[arg-type]  (fester Text aus der Anleitung)
    assert zeile is not None and "|".join("t" if w else "f" for w in zeile) == treffer[2] == "t|t|t|f"


def test_speicher_probe_auf_001_ohne_002_meldet_das_schema(vorlage):  # noqa: F811
    """Gegen eine Datenbank, die nur 001 hat: ein klarer FEHLER fuer das Schema, kein Absturz. Die
    Sperren aus 001 prueft sie weiter, die des Vertrags nicht (die Tabelle fehlt)."""
    with pg.datenbank_mit(vorlage, pg.SCHEMA_SQL) as (verwalter, dienst):
        for dsn in (dienst, verwalter):
            with pool_fuer(dsn) as pool:
                ergebnis = speicher_probe.probe(pool, ORG)
            namen = dict(ergebnis)
            assert namen[SCHEMA_002] is False
            assert namen["isolation read committed"] is True and namen["fassungen lesen"] is True
            # ohne die Tabelle vertrag scheitern die Leser, die sie brauchen, mit der Art ihres Fehlers
            assert namen["vertraege lesen: Gestoert"] is False and namen["organisationen lesen: Gestoert"] is False
            assert [n for n in namen if "gesperrt" in n] == LEEREN_001 and all(namen[n] for n in LEEREN_001)
            assert not any("vertrag" in n for n in namen
                           if "gesperrt" in n or n.startswith(speicher_probe.NICHT_PRUEFBAR))
            aus = io.StringIO()
            assert speicher_probe.ausgeben(ergebnis, aus) == 1
            assert f"FEHLER {SCHEMA_002}\n" in aus.getvalue()


@pytest.mark.parametrize("stufe", ["repeatable read", "serializable"])
def test_speicher_probe_meldet_eine_isolation_ueber_read_committed(datenbank, stufe):  # noqa: F811
    """Stellt die Datenbank eine strengere Isolation ein, meldet die Probe es, als Dienst-Rolle gefragt.
    Das Anlegen einer Fassung stellt READ COMMITTED selbst ein und gelingt trotzdem, auch das Ersetzen."""
    with pg.verbinden(datenbank[0]) as c:       # nur in dieser Wegwerf-Datenbank
        c.execute(sql.SQL("ALTER DATABASE {} SET default_transaction_isolation = {}").format(
            sql.Identifier(conninfo_to_dict(datenbank[0])["dbname"]), sql.Literal(stufe)))
    vorher = zeilen_je_tabelle(datenbank[0])
    with pool_fuer(datenbank[1]) as pool:
        ergebnis = dict(speicher_probe.probe(pool, ORG))
        assert zeilen_je_tabelle(datenbank[0]) == vorher
        fassungen_unter_strenger_isolation(PgSpeicher(pool), pool)
    assert ergebnis["isolation read committed"] is False
    assert speicher_probe.ausgeben(list(ergebnis.items()), io.StringIO()) == 1


def fassungen_unter_strenger_isolation(s: PgSpeicher, pool) -> None:
    """Legt eine geltende und eine kommende Fassung an und ersetzt die kommende; die Verbindung
    beginnt dabei in einer strengeren Isolation als READ COMMITTED."""
    with pool.connection() as conn:
        zeile = conn.execute("show transaction_isolation").fetchone()
    assert zeile is not None and zeile[0] != "read committed"
    beratung = [Position("beratung", "Beratung", "stunde", 12000, "")]
    s.fassung_anlegen(ORG, date(2026, 1, 1), beratung, M, T)
    jetzt = max(T, datetime.now(timezone.utc))
    kommend = s.fassung_anlegen(ORG, geschaeftstag(jetzt) + timedelta(days=30), beratung, M, jetzt)
    neu = s.fassung_anlegen(ORG, kommend.gueltig_ab, beratung, M, jetzt, ersetzt=kommend.id)
    assert [(f.id, f.verworfen_am is None) for f in s.fassungen(ORG)][1:] == [(kommend.id, False), (neu.id, True)]


def test_fassung_anlegen_wenn_die_rolle_repeatable_read_einstellt(datenbank):  # noqa: F811
    """Dasselbe, wenn nicht die Datenbank, sondern die Rolle des Dienstes die Isolation einstellt."""
    dienst = conninfo_to_dict(datenbank[1])
    with pg.verbinden(datenbank[0]) as c:       # nur in dieser Wegwerf-Datenbank; geht mit ihr
        c.execute(sql.SQL("ALTER ROLE {} IN DATABASE {} SET default_transaction_isolation = 'repeatable read'").format(
            sql.Identifier(dienst["user"]), sql.Identifier(dienst["dbname"])))
    with pool_fuer(datenbank[1]) as pool:
        fassungen_unter_strenger_isolation(PgSpeicher(pool), pool)


def test_speicher_probe_ruft_jede_lesende_methode(dienst_pool, monkeypatch):
    gerufen: set[str] = set()

    class Mitschreiber(PgSpeicher):
        def __getattribute__(self, name: str):
            if name in LESEND:
                gerufen.add(name)
            return super().__getattribute__(name)

    befuellen(PgSpeicher(dienst_pool))
    monkeypatch.setattr(speicher_probe, "PgSpeicher", Mitschreiber)
    assert all(ok for _, ok in speicher_probe.probe(dienst_pool, ORG))
    assert gerufen == LESEND


def test_speicher_probe_nur_in_der_eigenen_organisation(datenbank, dienst_pool):  # noqa: F811
    befuellen(PgSpeicher(dienst_pool), "andere")
    ergebnis = dict(speicher_probe.probe(dienst_pool, ORG))
    assert sum(1 for n in ergebnis if n.startswith(speicher_probe.NICHT_PRUEFBAR)) == 3


def test_speicher_probe_nennt_nur_schritt_und_art_des_fehlers(dienst_pool, monkeypatch):
    befuellen(PgSpeicher(dienst_pool))

    def kaputt(self, org):
        raise RuntimeError("geheimer text aus der datenbank")

    monkeypatch.setattr(PgSpeicher, "kunden", kaputt)
    ergebnis = speicher_probe.probe(dienst_pool, ORG)
    assert ("kunden lesen: RuntimeError", False) in ergebnis
    assert "geheim" not in json.dumps(ergebnis)


class _KaputterPool:
    """Ein Pool, dessen Verbindung mit dem Text der Datenbank-Bibliothek scheitert (ohne Netz)."""

    def connection(self, *args, **kwargs):
        raise psycopg.OperationalError('connection to server at "192.0.2.10", port 5432 failed: user "geheim"')


def test_speicher_probe_ohne_datenbank_nennt_keinen_rohtext():
    ergebnis = speicher_probe.probe(_KaputterPool(), ORG)  # type: ignore[arg-type]
    assert ergebnis and not any(ok for _, ok in ergebnis)
    text = json.dumps(ergebnis)
    assert "192.0.2.10" not in text and "geheim" not in text and "5432" not in text
    assert ("fassungen lesen: Gestoert", False) in ergebnis
    assert ("isolation pruefen: OperationalError", False) in ergebnis
    assert ("schema_002 pruefen: OperationalError", False) in ergebnis
    assert ("sperren pruefen: OperationalError", False) in ergebnis


def test_speicher_probe_main_ohne_rohtext_im_log(tmp_path, monkeypatch, capsys):
    """Der Pool schreibt Verbindungsfehler ins Log, mit Rechner, Port und Benutzer; main schweigt ihn."""
    (tmp_path / "dsn").write_text("postgresql://abrechnung_dienst:wort@192.0.2.10:5432/db\r\n", encoding="utf-8")

    class Pool:
        def __init__(self, dsn, **kwargs):
            assert dsn == "postgresql://abrechnung_dienst:wort@192.0.2.10:5432/db"
            assert kwargs.get("open") is False

        def open(self, wait=False, timeout=0.0):
            logging.getLogger("psycopg.pool").warning('error connecting: server at "192.0.2.10", user "geheim"')
            raise speicher_probe.PoolTimeout("pool initialization incomplete after 10.0 sec")

        def close(self, timeout=0.0):
            pass

    monkeypatch.setattr(speicher_probe, "ConnectionPool", Pool)
    env = {"ABRECHNUNG_DSN_FILE": str(tmp_path / "dsn"), "VIBEMIND_ZUGANG_ORGANISATION": ORG}
    code = speicher_probe.main(env)
    ausgabe = "".join(capsys.readouterr())
    assert code == 1 and "Datenbank" in ausgabe
    assert "192.0.2.10" not in ausgabe and "geheim" not in ausgabe and "wort" not in ausgabe


@pytest.mark.parametrize("env,name", [
    ({"VIBEMIND_ZUGANG_ORGANISATION": ORG}, "ABRECHNUNG_DSN_FILE"),
    ({"ABRECHNUNG_DSN_FILE": "/gibt/es/nicht", "VIBEMIND_ZUGANG_ORGANISATION": ORG}, "ABRECHNUNG_DSN_FILE"),
    ({"ABRECHNUNG_DSN_FILE": "x"}, "VIBEMIND_ZUGANG_ORGANISATION"),
    ({"ABRECHNUNG_DSN_FILE": "x", "VIBEMIND_ZUGANG_ORGANISATION": "Kein Kurzname"}, "VIBEMIND_ZUGANG_ORGANISATION"),
])
def test_speicher_probe_main_ohne_einstellung(env, name, capsys):
    assert speicher_probe.main(env) == 2
    fehler = capsys.readouterr().err
    assert name in fehler and "/gibt/es/nicht" not in fehler


@pytest.mark.parametrize("ergebnis,code", [
    ([("a", True), ("b", True)], 0),
    ([("a", True), (speicher_probe.NICHT_PRUEFBAR + "x", False)], 3),
    ([("a", False), (speicher_probe.NICHT_PRUEFBAR + "x", False)], 1),
    ([], 1),
])
def test_speicher_probe_ausgabe_und_rueckgabe(ergebnis, code):
    aus = io.StringIO()
    assert speicher_probe.ausgeben(ergebnis, aus) == code
    zeilen = aus.getvalue().splitlines()
    assert len(zeilen) == len(ergebnis)
    for zeile, (name, ok) in zip(zeilen, ergebnis):
        wort = "ok" if ok else ("OFFEN" if name.startswith(speicher_probe.NICHT_PRUEFBAR) else "FEHLER")
        assert zeile.startswith(wort + " ")


def test_rechte_wie_in_der_anleitung(vorlage):  # noqa: F811
    """Der Pruefschritt der Rechte aus der Anleitung (Stufe 2), wortgleich gegen das Schema, das diese
    Stufe einspielt (`db/001_abrechnung.sql`, dann `db/002_projekt_und_vertrag.sql`; auf denselben
    Schritt verweist der Abschnitt „Migration 002“): Fuer die Rolle des Dienstes steht dort genau, was
    die Anleitung erwartet, und nichts fuer PUBLIC, `anon` oder `authenticated`."""
    stufe2 = test_deploy._schritte(test_deploy._abschnitte()["Stufe 2: Datenbank"], r"\d+\. ")
    [schritt] = [s for s in stufe2 if "role_table_grants" in s]
    treffer = re.search(r"`printf '%s\\n' \"(SELECT [^\"]+)\" \| <psql>`", schritt)
    assert treffer, schritt[:80]
    with pg.datenbank_mit(vorlage, *pg.SCHEMA_DATEIEN) as (verwalter, _), pg.verbinden(verwalter) as c:
        zeilen = c.execute(treffer[1]).fetchall()  # type: ignore[arg-type]  (fester Text aus der Anleitung)
    assert {t: r for g, t, r in zeilen if g == pg.ROLLE} == test_deploy.rechte_in_der_anleitung()
    assert not {g for g, _, _ in zeilen} & {"PUBLIC", *pg.SUPABASE_ROLLEN}


# --- Probe der Quellen (Attrappen, kein Netz, keine Datenbank) -----------------------------------

DEPLOY = test_deploy.DIENST / "deploy"
DSN_ERFUNDEN = "postgresql://abrechnung_dienst:wort-geheim@192.0.2.10:5432/db"
PM_URL_HTTPS = "https://pm.example.invalid/mcp"            # die Einstellung verlangt https zu einem fremden Rechner


def pm_leser(attrappe: PmAttrappe) -> PmLeser:
    return PmLeser(PM_URL, PM_TOKEN, transport=attrappe.transport)


def test_quellen_probe_alles_ok():
    pm = PmAttrappe(antworten={"digest": {"projekte": []}})
    sales = SalesAttrappe()
    ergebnis = quellen_probe.probe(pm_leser(pm), sales)
    aus = io.StringIO()
    assert quellen_probe.ausgeben(ergebnis, aus) == 0
    assert aus.getvalue().splitlines() == ["ok pm-claw digest", "ok sales kontakt lesen", "ok sales mails lesen"]
    # Sie liest nur: digest ohne Argumente, beide Sales-Funktionen mit einer zufaelligen Kennung.
    assert pm.aufrufe == [("digest", {})]
    [(art_k, lead_k), (art_m, lead_m, tage)] = sales.aufrufe
    assert (art_k, art_m, tage) == ("kontakt", "mails", MAILS_TAGE)
    assert isinstance(lead_k, uuid.UUID) and lead_k.version == 4 and isinstance(lead_m, uuid.UUID)


def test_quellen_probe_ein_kontakt_unter_der_zufallskennung_ist_auch_ok():
    """Was Sales zur Kennung liefert, ist egal: Es zaehlt nur, dass der Weg antwortet."""
    sales = SalesAttrappe()
    sales.kontakte = KeinerFehlt()  # type: ignore[assignment]
    ergebnis = quellen_probe.probe(None, sales)
    assert ("ok", "sales kontakt lesen") in ergebnis


class KeinerFehlt(dict):
    def get(self, schluessel, vorgabe=None):  # type: ignore[override]
        return {"name": "Erika Probe", "firma": None, "mail": None, "bereiche": [], "stufe": "new"}


def test_quellen_probe_pm_aus():
    ergebnis = quellen_probe.probe(None, SalesAttrappe())
    aus = io.StringIO()
    assert quellen_probe.ausgeben(ergebnis, aus) == 3
    assert aus.getvalue().splitlines() == ["AUS pm-claw nicht eingerichtet", "ok sales kontakt lesen",
                                           "ok sales mails lesen"]


@pytest.mark.parametrize("antwort", [{"fehler": "Dieses Werkzeug darf die Abrechnung nicht aufrufen."},
                                     {"projekte": "keine Liste"}])
def test_quellen_probe_pm_antwortet_mit_fehler(antwort):
    """Eine Antwort, die kein Ueberblick ist (etwa das Rollentor von pm-claw), ist ein FEHLER."""
    ergebnis = quellen_probe.probe(pm_leser(PmAttrappe(antworten={"digest": antwort})), SalesAttrappe())
    assert ergebnis[0] == ("FEHLER", "pm-claw digest")
    assert quellen_probe.ausgeben(ergebnis, io.StringIO()) == 1


class _SalesPoolOhneFunktion:
    """Ein Pool, an dem die Lesefunktion fehlt; der Text der Datenbank nennt Rechner und Benutzer."""

    def connection(self, *args, **kwargs):
        raise psycopg.errors.UndefinedFunction(
            'function sales.lead_fuer_abrechnung(uuid) does not exist at "192.0.2.10" user "geheim"')


def test_quellen_probe_fehler(caplog):
    """pm-claw gestoert, Sales aus (Funktion fehlt): drei FEHLER-Zeilen, Rueckgabe 1, kein Token, keine
    Adresse und kein Text der Datenbank in der Ausgabe."""
    pm = PmAttrappe(ausfall=True)
    sales = SalesLeser(_SalesPoolOhneFunktion(), "sales")  # type: ignore[arg-type]
    ergebnis = quellen_probe.probe(pm_leser(pm), sales)
    aus = io.StringIO()
    assert quellen_probe.ausgeben(ergebnis, aus) == 1
    zeilen = aus.getvalue().splitlines()
    assert zeilen == ["FEHLER pm-claw digest", "FEHLER sales kontakt lesen", "FEHLER sales mails lesen"]
    text = aus.getvalue() + json.dumps(ergebnis) + caplog.text
    for geheim in (PM_TOKEN, PM_URL, "pm.example.invalid", "192.0.2.10", "geheim", "does not exist"):
        assert geheim not in text, geheim


def test_quellen_probe_eine_unerwartete_ausnahme_ist_ein_fehler_ohne_text():
    class Kaputt:
        def kontakt(self, lead_id):
            raise RuntimeError("geheimer text")

        def mails(self, lead_id, tage):
            return "keine Liste"

    ergebnis = quellen_probe.probe(None, Kaputt())  # type: ignore[arg-type]
    assert ergebnis[1:] == [("FEHLER", "sales kontakt lesen"), ("FEHLER", "sales mails lesen")]
    assert "geheim" not in json.dumps(ergebnis)


def _env(tmp_path, pm_url: str = PM_URL_HTTPS, **mehr: str) -> dict[str, str]:
    (tmp_path / "dsn").write_text(DSN_ERFUNDEN + "\r\n", encoding="utf-8")
    (tmp_path / "schluessel").write_text(SCHLUESSEL + "\n", encoding="utf-8")
    (tmp_path / "pm-token").write_text(PM_TOKEN + "\r\n", encoding="utf-8")
    env = {"ABRECHNUNG_DSN_FILE": str(tmp_path / "dsn"), "ABRECHNUNG_SCHLUESSEL_FILE": str(tmp_path / "schluessel"),
           "ABRECHNUNG_AUSSTELLER_FILE": str(DEPLOY / "aussteller.beispiel.json"),
           "VIBEMIND_ZUGANG_ORGANISATION": ORG, "ABRECHNUNG_PM_URL": pm_url,
           "ABRECHNUNG_PM_TOKEN_FILE": str(tmp_path / "pm-token")}
    env.update(mehr)
    return env


class _ProbePool:
    """Statt des Pools: nimmt DSN und Zeitgrenzen entgegen; `oeffnen_scheitert` laesst open scheitern
    (mit einem Log der Datenbank-Bibliothek, das Rechner und Benutzer nennt)."""
    oeffnen_scheitert = False
    gesehen: list[tuple[str, dict]] = []

    def __init__(self, dsn, **kwargs):
        _ProbePool.gesehen.append((dsn, kwargs))
        self.geschlossen = False

    def open(self, wait=False, timeout=0.0):
        if _ProbePool.oeffnen_scheitert:
            logging.getLogger("psycopg.pool").warning('error connecting: server at "192.0.2.10", user "geheim"')
            raise quellen_probe.PoolTimeout("pool initialization incomplete after 10.0 sec")

    def connection(self, *args, **kwargs):
        raise psycopg.errors.UndefinedFunction("function sales.lead_fuer_abrechnung(uuid) does not exist")

    def close(self, timeout=0.0):
        self.geschlossen = True


@pytest.fixture()
def probe_pool(monkeypatch):
    _ProbePool.oeffnen_scheitert = False
    _ProbePool.gesehen = []
    monkeypatch.setattr(quellen_probe, "ConnectionPool", _ProbePool)
    return _ProbePool


@pytest.mark.parametrize("oeffnen_scheitert", [False, True])
def test_quellen_probe_main_ganz_durch(tmp_path, monkeypatch, capsys, probe_pool, oeffnen_scheitert):
    """Einstellungen aus der Umgebung, eigener kleiner Pool mit den Zeitgrenzen des Dienstes, pm-Leser
    mit URL und Token aus den Einstellungen. Nichts davon steht in der Ausgabe."""
    pm = PmAttrappe(antworten={"digest": {"projekte": []}})
    gebaut: list[tuple[str, str]] = []

    def leser(url, token):
        gebaut.append((url, token))
        return PmLeser(url, token, transport=pm.transport)

    monkeypatch.setattr(quellen_probe, "PmLeser", leser)
    probe_pool.oeffnen_scheitert = oeffnen_scheitert
    assert quellen_probe.main(_env(tmp_path)) == 1
    ausgabe = capsys.readouterr()
    assert ausgabe.out.splitlines() == ["ok pm-claw digest", "FEHLER sales kontakt lesen", "FEHLER sales mails lesen"]
    assert ausgabe.err == ""
    assert gebaut == [(PM_URL_HTTPS, PM_TOKEN)]
    [(dsn, kwargs)] = probe_pool.gesehen
    assert dsn == DSN_ERFUNDEN and kwargs["kwargs"] == {"options": ZEITGRENZEN} and kwargs["open"] is False
    assert kwargs["max_size"] == 1
    for geheim in (PM_TOKEN, "pm.example.invalid", "192.0.2.10", "geheim", "does not exist"):
        assert geheim not in ausgabe.out + ausgabe.err, geheim


def test_quellen_probe_main_ohne_pm_url(tmp_path, capsys, probe_pool):
    """Ohne ABRECHNUNG_PM_URL wird die Token-Datei nicht gelesen (sie darf fehlen) und pm-claw ist AUS."""
    env = _env(tmp_path, pm_url="", ABRECHNUNG_PM_TOKEN_FILE=str(tmp_path / "gibt-es-nicht"))
    assert quellen_probe.main(env) == 1
    assert capsys.readouterr().out.splitlines()[0] == "AUS pm-claw nicht eingerichtet"


@pytest.mark.parametrize("aenderung,name", [
    ({"ABRECHNUNG_PM_URL": "http://pm.example.invalid/mcp"}, "ABRECHNUNG_PM_URL"),
    ({"ABRECHNUNG_PM_TOKEN_FILE": "/gibt/es/nicht"}, "ABRECHNUNG_PM_TOKEN_FILE"),
    ({"ABRECHNUNG_SALES_SCHEMA": "fremd"}, "ABRECHNUNG_SALES_SCHEMA"),
    ({"ABRECHNUNG_DSN_FILE": ""}, "ABRECHNUNG_DSN_FILE"),
    ({"VIBEMIND_ZUGANG_ORGANISATION": "Kein Kurzname"}, "VIBEMIND_ZUGANG_ORGANISATION"),
])
def test_quellen_probe_einstellungen_falsch(tmp_path, capsys, probe_pool, aenderung, name):
    """Wie der Dienst: eine Zeile auf stderr mit dem Namen der Einstellung, Rueckgabe 2, nichts geprueft."""
    assert quellen_probe.main({**_env(tmp_path), **aenderung}) == 2
    ausgabe = capsys.readouterr()
    assert ausgabe.out == "" and len(ausgabe.err.splitlines()) == 1 and name in ausgabe.err
    assert "/gibt/es/nicht" not in ausgabe.err and PM_TOKEN not in ausgabe.err
    assert probe_pool.gesehen == []


# --- Rauchprobe ----------------------------------------------------------------------------------

def welt(stufe: str = "aus") -> TestClient:
    wer = zutritt.wer_bauen(einlass_fuer(stufe, ORG, Holen()), ORG, SCHLUESSEL)
    return TestClient(app_bauen(SpeicherImGedaechtnis(), wer, AU, seiten_offen=False))


def test_rauchprobe_gruen_mit_schluessel():
    ergebnis = rauch.rauchprobe(welt(), "", SCHLUESSEL)
    assert len(ergebnis) == 9 and all(ok for _, ok in ergebnis), ergebnis
    assert "pflegeseite mit sicherheits-koepfen" in dict(ergebnis)
    assert SCHLUESSEL not in json.dumps(ergebnis)


@pytest.mark.parametrize("stufe", ["aus", "melden", "scharf"])
def test_rauchprobe_gruen_ohne_schluessel(stufe):
    ergebnis = rauch.rauchprobe(welt(stufe), "", None)
    assert [n for n, _ in ergebnis] == ["dienst antwortet", "ohne anmeldung abgelehnt", "seiten ohne anmeldung zu",
                                        "keine selbstbeschreibung"]
    assert all(ok for _, ok in ergebnis), ergebnis


def test_rauchprobe_mit_schluessel_auf_scharf_ist_rot():
    ergebnis = dict(rauch.rauchprobe(welt("scharf"), "", SCHLUESSEL))
    assert ergebnis["dienst antwortet"] and not ergebnis["schluessel oeffnet als betreiber"]


def test_rauchprobe_rot_ohne_sicherheits_koepfe():
    client = welt()

    @client.app.middleware("http")  # type: ignore[attr-defined]
    async def ohne(request, call_next):
        antwort = await call_next(request)
        del antwort.headers["content-security-policy"]
        return antwort

    ergebnis = dict(rauch.rauchprobe(client, "", SCHLUESSEL))
    assert ergebnis["startseite mit sicherheits-koepfen"] is False
    assert ergebnis["angebotsseite mit sicherheits-koepfen"] is False
    assert ergebnis["pflegeseite mit sicherheits-koepfen"] is False


def test_rauchprobe_rot_wenn_die_pflegeseite_ohne_anmeldung_offen_ist():
    client = welt()

    @client.app.middleware("http")  # type: ignore[attr-defined]
    async def offen(request, call_next):
        if request.url.path == "/pflege":
            return Response("offen")
        return await call_next(request)

    ergebnis = dict(rauch.rauchprobe(client, "", None))
    assert ergebnis["seiten ohne anmeldung zu"] is False


def test_rauchprobe_rot_wenn_der_dienst_nicht_antwortet():
    def weg(anfrage: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("weg")

    ergebnis = rauch.rauchprobe(httpx.Client(transport=httpx.MockTransport(weg)), "http://dienst.example.invalid",
                                SCHLUESSEL)
    assert ergebnis and not any(ok for _, ok in ergebnis)


def test_rauchprobe_rot_wenn_ein_fremder_dienst_antwortet():
    fremd = httpx.Client(transport=httpx.MockTransport(lambda a: httpx.Response(200, json={"gesund": True})))
    ergebnis = dict(rauch.rauchprobe(fremd, "http://dienst.example.invalid", SCHLUESSEL))
    assert ergebnis["dienst antwortet"] is True
    assert [n for n, ok in ergebnis.items() if ok] == ["dienst antwortet"]


def test_rauchprobe_main_liest_den_schluessel_nur_auf_wunsch(tmp_path, monkeypatch, capsys):
    datei = tmp_path / "schluessel"
    datei.write_text(SCHLUESSEL + "\n", encoding="utf-8")
    gesehen: list[str | None] = []
    monkeypatch.setattr(rauch, "rauchprobe", lambda client, basis, schluessel: gesehen.append(schluessel) or [])
    env = {"ABRECHNUNG_SCHLUESSEL_FILE": str(datei)}
    assert rauch.main([], env) == 1          # keine Pruefung ist kein Erfolg
    assert rauch.main(["--mit-schluessel"], env) == 1
    assert gesehen == [None, SCHLUESSEL]
    assert SCHLUESSEL not in "".join(capsys.readouterr())


@pytest.mark.parametrize("argv,env,name", [
    (["--mit-schluessel"], {}, "ABRECHNUNG_SCHLUESSEL_FILE"),
    ([], {"ABRECHNUNG_ADRESSE": "http://dienst.example.invalid"}, "ABRECHNUNG_ADRESSE"),
    (["--anderes"], {}, "Aufruf"),
])
def test_rauchprobe_main_ohne_einstellung(argv, env, name, capsys):
    assert rauch.main(argv, env) == 2
    assert name in capsys.readouterr().err
