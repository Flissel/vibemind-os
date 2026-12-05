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
from datetime import date, datetime, timedelta, timezone
from typing import Iterator

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

from spaces.abrechnung import pg_speicher, zutritt
from spaces.abrechnung.deploy import rauchprobe as rauch
from spaces.abrechnung.deploy import speicher_probe
from spaces.abrechnung.dienst import app_bauen
from spaces.abrechnung.druck import Aussteller
from spaces.abrechnung.modell import PaketZeile, Position, Urheber
from spaces.abrechnung.pg_speicher import PgSpeicher
from spaces.abrechnung.regeln import geschaeftstag
from spaces.abrechnung.speicher import Speicher, SpeicherImGedaechtnis, ZeilenEingabe
from spaces.abrechnung.tests import pg
from spaces.abrechnung.tests.hilfen import Holen, einlass_fuer, pool_fuer
from spaces.abrechnung.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)

ORG = "beispiel"
M = Urheber("Fenja", "mensch")
T = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)
SCHLUESSEL = "dienst-schluessel-0123456789abcdefghij"      # erfunden, 38 Zeichen
AU = Aussteller("Beispiel-Betrieb", "Am Hof 2\n00000 Beispielstadt", "", "Erfundener Hinweis zur Steuer.")
LESEND = {n for n, w in vars(Speicher).items()
          if inspect.isfunction(w) and not n.startswith("_") and "urheber" not in inspect.signature(w).parameters}


def zeilen_je_tabelle(verwalter: str) -> dict[str, int]:
    with pg.verbinden(verwalter) as c:
        return {t: c.execute(f"select count(*) from abrechnung.{t}").fetchone()[0]  # type: ignore[index]
                for t in pg_speicher.SPALTEN}


def befuellen(s: PgSpeicher, org: str = ORG) -> None:
    """Eine Fassung, eine ersetzte kommende Fassung, ein Paket und ein ausgeblendetes, ein Kunde, ein
    gesendetes Angebot: in jeder Tabelle mindestens eine Zeile. Die kommende Fassung liegt nach der
    Uhr der Datenbank in der Zukunft, sonst liesse sie sich nicht ersetzen."""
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
    s.angebot_senden(org, a.id, a.version, k.version, M, T)


@pytest.fixture()
def dienst_pool(datenbank) -> Iterator:  # noqa: F811
    with pool_fuer(datenbank[1]) as pool:
        yield pool


# --- Speicher-Probe gegen das Test-Postgres ------------------------------------------------------

def test_lesend_sind_die_sieben_lese_methoden():
    assert LESEND == {"fassungen", "pakete", "kunden", "kunde", "angebote", "angebot", "verlauf"}


def test_speicher_probe_gruen_und_ohne_reste(datenbank, dienst_pool):  # noqa: F811
    befuellen(PgSpeicher(dienst_pool))
    vorher = zeilen_je_tabelle(datenbank[0])
    assert all(vorher.values()), vorher
    ergebnis = speicher_probe.probe(dienst_pool, ORG)
    assert ergebnis and all(ok for _, ok in ergebnis), ergebnis
    assert [n for n, _ in ergebnis if "gesperrt" in n] == [
        "verlauf aendern gesperrt", "verlauf loeschen gesperrt", "fassung aendern gesperrt",
        "fassung loeschen gesperrt", "fassung_verworfen leeren gesperrt", "paket_ausgeblendet leeren gesperrt"]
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
    assert [ok for _, ok in offen] == [False, False]
    assert "verlauf" in offen[0][0] and "fassung" in offen[1][0]
    assert all(ok for n, ok in ergebnis if not n.startswith(speicher_probe.NICHT_PRUEFBAR)), ergebnis
    # Nur das Leeren der Anhaeng-Tabellen laesst sich ohne vorhandene Zeile pruefen.
    assert [n for n, ok in ergebnis if "gesperrt" in n and ok] == [
        "fassung_verworfen leeren gesperrt", "paket_ausgeblendet leeren gesperrt"]
    assert all(v == 0 for v in zeilen_je_tabelle(datenbank[0]).values())


def test_speicher_probe_main_gegen_die_datenbank(datenbank, tmp_path, capsys):  # noqa: F811
    """Ganz durch: DSN aus der Datei (mit CRLF), Pool mit Zeitgrenzen; leer 3, befuellt 0."""
    (tmp_path / "dsn").write_text(str(datenbank[1]) + "\r\n", encoding="utf-8")
    env = {"ABRECHNUNG_DSN_FILE": str(tmp_path / "dsn"), "VIBEMIND_ZUGANG_ORGANISATION": ORG}
    assert speicher_probe.main(env) == 3
    zeilen = capsys.readouterr().out.splitlines()
    assert [z.split()[0] for z in zeilen] == ["ok"] * 7 + ["OFFEN"] * 2 + ["ok"] * 2
    with pool_fuer(datenbank[1]) as pool:
        befuellen(PgSpeicher(pool))
    assert speicher_probe.main(env) == 0
    ausgabe = capsys.readouterr()
    assert [z.split()[0] for z in ausgabe.out.splitlines()] == ["ok"] * 13
    assert "abrechnung_dienst" not in ausgabe.out + ausgabe.err and "127.0.0.1" not in ausgabe.out + ausgabe.err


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
    assert sum(1 for n in ergebnis if n.startswith(speicher_probe.NICHT_PRUEFBAR)) == 2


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
        raise psycopg.OperationalError('connection to server at "10.1.2.3", port 5432 failed: user "geheim"')


def test_speicher_probe_ohne_datenbank_nennt_keinen_rohtext():
    ergebnis = speicher_probe.probe(_KaputterPool(), ORG)  # type: ignore[arg-type]
    assert ergebnis and not any(ok for _, ok in ergebnis)
    text = json.dumps(ergebnis)
    assert "10.1.2.3" not in text and "geheim" not in text and "5432" not in text
    assert ("fassungen lesen: Gestoert", False) in ergebnis
    assert ("sperren pruefen: OperationalError", False) in ergebnis


def test_speicher_probe_main_ohne_rohtext_im_log(tmp_path, monkeypatch, capsys):
    """Der Pool schreibt Verbindungsfehler ins Log, mit Rechner, Port und Benutzer; main schweigt ihn."""
    (tmp_path / "dsn").write_text("postgresql://abrechnung_dienst:wort@10.1.2.3:5432/db\r\n", encoding="utf-8")

    class Pool:
        def __init__(self, dsn, **kwargs):
            assert dsn == "postgresql://abrechnung_dienst:wort@10.1.2.3:5432/db"
            assert kwargs.get("open") is False

        def open(self, wait=False, timeout=0.0):
            logging.getLogger("psycopg.pool").warning('error connecting: server at "10.1.2.3", user "geheim"')
            raise speicher_probe.PoolTimeout("pool initialization incomplete after 10.0 sec")

        def close(self, timeout=0.0):
            pass

    monkeypatch.setattr(speicher_probe, "ConnectionPool", Pool)
    env = {"ABRECHNUNG_DSN_FILE": str(tmp_path / "dsn"), "VIBEMIND_ZUGANG_ORGANISATION": ORG}
    code = speicher_probe.main(env)
    ausgabe = "".join(capsys.readouterr())
    assert code == 1 and "Datenbank" in ausgabe
    assert "10.1.2.3" not in ausgabe and "geheim" not in ausgabe and "wort" not in ausgabe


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


# --- Rauchprobe ----------------------------------------------------------------------------------

def welt(stufe: str = "aus") -> TestClient:
    wer = zutritt.wer_bauen(einlass_fuer(stufe, ORG, Holen()), ORG, SCHLUESSEL)
    return TestClient(app_bauen(SpeicherImGedaechtnis(), wer, AU, seiten_offen=False))


def test_rauchprobe_gruen_mit_schluessel():
    ergebnis = rauch.rauchprobe(welt(), "", SCHLUESSEL)
    assert len(ergebnis) == 8 and all(ok for _, ok in ergebnis), ergebnis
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
