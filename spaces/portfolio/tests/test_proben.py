"""Tests der Proben: Speicher-Probe (gegen das Test-Postgres, pg.datenbank) und Rauchprobe (gegen die echte App mit
`seiten_offen=False`, kein Netz).

Muster: spaces/abrechnung/tests/test_proben.py. Die Speicher-Probe darf nichts schreiben: Die Tests zaehlen die
Zeilen jeder Tabelle vor und nach der Probe. Dass sie "bestanden" nur meldet, wenn die Datenbank wirklich ablehnt,
zeigt ein Test, der in seiner Wegwerf-Datenbank eine Sperre entfernt.
"""
from __future__ import annotations

import inspect
import io
import json
import logging
import re
import warnings
from collections.abc import Iterator
from typing import Any

import httpx
import psycopg
import pytest
from starlette.requests import Request
from starlette.responses import Response

with warnings.catch_warnings():
    warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient` is deprecated")
    from fastapi.testclient import TestClient

from spaces.portfolio import beispiel
from spaces.portfolio.deploy import rauchprobe as rauch
from spaces.portfolio.deploy import speicher_probe
from spaces.portfolio.dienst import Angemeldet, NichtAngemeldet, app_bauen
from spaces.portfolio.pg_speicher import PgSpeicher
from spaces.portfolio.speicher import Speicher
from spaces.portfolio.tests import pg, test_deploy
from spaces.portfolio.tests.hilfen import ORG, T, Holen, auskunft, einlass_fuer, firma, kennung, pool_fuer
from spaces.portfolio.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)
from spaces.portfolio.zutritt import wer_bauen

BORG = beispiel.ORG
WERT = "anmelde-wert-0123456789"          # erfunden
# Lesend ist, was nichts zu einem Zeitpunkt festhaelt; `lauf_stand` braucht `jetzt` nur fuer den Tag.
LESEND = {n for n, w in vars(Speicher).items()
          if inspect.isfunction(w) and not n.startswith("_")
          and ("jetzt" not in inspect.signature(w).parameters or n == "lauf_stand")}
NUR_ANHAENGEN = [t for t, *_ in speicher_probe.NUR_ANHAENGEN]
LEEREN_GESPERRT = [f"{t} leeren gesperrt" for t in NUR_ANHAENGEN]


def tabellen() -> list[str]:
    return test_deploy.tabellen_im_schema()


def zeilen_je_tabelle(verwalter: str) -> dict[str, int]:
    with pg.verbinden(verwalter) as c:
        return {t: c.execute(f"select count(*) from portfolio.{t}").fetchone()[0]  # type: ignore[index]
                for t in tabellen()}


def befuellen(s: PgSpeicher, monkeypatch: pytest.MonkeyPatch, org: str = BORG) -> None:
    """Die Beispielfirma in Postgres, dazu ein Zugriff und ein Eintrag im Verlauf der Organisation: In jeder Tabelle,
    an die nur angehaengt wird, steht mindestens eine Zeile."""
    with monkeypatch.context() as m:
        m.setattr(beispiel, "ORG", org)
        m.setattr(beispiel, "SpeicherImGedaechtnis", lambda: s)
        beispiel.beispielfirma(T)
    gf = next(m for m in s.mitglieder(org) if m.stufe == "geschaeftsfuehrung")
    projekt = s.projekte(org)[0]
    s.zugriff_festhalten(org, gf.id, projekt.id, "vertrag_verweis", "seite", T)
    s.abteilung_anlegen(org, "Probe", gf.id, T)


@pytest.fixture()
def dienst_pool(datenbank) -> Iterator[Any]:  # noqa: F811
    with pool_fuer(datenbank[1]) as pool:
        yield pool


# --- Speicher-Probe gegen das Test-Postgres ------------------------------------------------------

def test_lesend_sind_die_einunddreissig_lese_methoden():
    assert LESEND == {
        "abteilungen", "mitglieder", "mitglied", "projekt", "projekte", "projekte_der_abteilung", "anteile",
        "anteil", "pakete", "paket", "verlauf", "einreichung", "belege", "beleg", "bewertungen", "pruefauftrag",
        "entscheidungen", "vorgezogen", "kapazitaeten", "ziele", "schwelle", "lauf_stand", "gespraech",
        "gespraeche_von", "plan", "plaene", "zugriffe", "org_verlauf", "mitglied_zu_kennung", "anwaerter",
        "eingerichtet"}
    assert len(speicher_probe._lesen(None, BORG)) == len(LESEND)  # type: ignore[arg-type]


def test_speicher_probe_gruen_und_ohne_reste(datenbank, dienst_pool, monkeypatch):  # noqa: F811
    befuellen(PgSpeicher(dienst_pool), monkeypatch)
    vorher = zeilen_je_tabelle(datenbank[0])
    assert all(vorher[t] for t in NUR_ANHAENGEN), vorher
    ergebnis = speicher_probe.probe(dienst_pool, BORG)
    assert ergebnis and all(ok for _, ok in ergebnis), ergebnis
    assert [n for n, _ in ergebnis if "gesperrt" in n] == [
        *[f"{t} {was} gesperrt" for t in NUR_ANHAENGEN for was in ("aendern", "loeschen")], *LEEREN_GESPERRT]
    assert zeilen_je_tabelle(datenbank[0]) == vorher


def test_speicher_probe_als_verwalter_trifft_die_trigger(datenbank, monkeypatch):  # noqa: F811
    """Der Verwalter hat alle Rechte; abgelehnt wird dort nur durch die Trigger."""
    with pool_fuer(datenbank[1]) as pool:
        befuellen(PgSpeicher(pool), monkeypatch)
    vorher = zeilen_je_tabelle(datenbank[0])
    with pool_fuer(datenbank[0]) as pool:
        ergebnis = speicher_probe.probe(pool, BORG)
    assert ergebnis and all(ok for _, ok in ergebnis), ergebnis
    assert zeilen_je_tabelle(datenbank[0]) == vorher


@pytest.mark.parametrize("tabelle", ["verlauf", "gespraech_nachricht"])
def test_speicher_probe_meldet_eine_fehlende_sperre(datenbank, monkeypatch, tabelle):  # noqa: F811
    with pool_fuer(datenbank[1]) as pool:
        befuellen(PgSpeicher(pool), monkeypatch)
    with pg.verbinden(datenbank[0]) as c:       # nur in dieser Wegwerf-Datenbank
        c.execute(f"drop trigger nur_anhaengen on portfolio.{tabelle}")
    vorher = zeilen_je_tabelle(datenbank[0])
    with pool_fuer(datenbank[0]) as pool:
        ergebnis = dict(speicher_probe.probe(pool, BORG))
    assert ergebnis[f"{tabelle} aendern gesperrt"] is False and ergebnis[f"{tabelle} loeschen gesperrt"] is False
    andere = next(t for t in NUR_ANHAENGEN if t != tabelle)
    assert ergebnis[f"{andere} aendern gesperrt"] is True and ergebnis[f"{andere} loeschen gesperrt"] is True
    assert zeilen_je_tabelle(datenbank[0]) == vorher, "der Versuch wurde zurueckgerollt"


def test_speicher_probe_meldet_eine_fehlende_sperre_beim_leeren(datenbank, monkeypatch):  # noqa: F811
    with pool_fuer(datenbank[1]) as pool:
        befuellen(PgSpeicher(pool), monkeypatch)
    with pg.verbinden(datenbank[0]) as c:       # nur in dieser Wegwerf-Datenbank
        c.execute("drop trigger nie_leeren on portfolio.zugriff")
    vorher = zeilen_je_tabelle(datenbank[0])
    with pool_fuer(datenbank[0]) as pool:
        ergebnis = dict(speicher_probe.probe(pool, BORG))
    assert ergebnis["zugriff leeren gesperrt"] is False and ergebnis["verlauf leeren gesperrt"] is True
    assert zeilen_je_tabelle(datenbank[0]) == vorher, "der Versuch wurde zurueckgerollt"


def test_speicher_probe_ohne_daten_ist_nicht_bestanden(datenbank, dienst_pool):  # noqa: F811
    ergebnis = speicher_probe.probe(dienst_pool, BORG)
    offen = [(n, ok) for n, ok in ergebnis if n.startswith(speicher_probe.NICHT_PRUEFBAR)]
    assert [ok for _, ok in offen] == [False] * len(NUR_ANHAENGEN)
    assert [n.removeprefix(speicher_probe.NICHT_PRUEFBAR).split()[0] for n, _ in offen] == NUR_ANHAENGEN
    assert all(ok for n, ok in ergebnis if not n.startswith(speicher_probe.NICHT_PRUEFBAR)), ergebnis
    assert [n for n, ok in ergebnis if "gesperrt" in n and ok] == LEEREN_GESPERRT
    assert all(v == 0 for v in zeilen_je_tabelle(datenbank[0]).values())


def test_speicher_probe_main_gegen_die_datenbank(datenbank, tmp_path, capsys, monkeypatch):  # noqa: F811
    """Ganz durch: DSN aus der Datei (mit CRLF), Pool mit Zeitgrenzen; leer 3, befuellt 0."""
    (tmp_path / "dsn").write_text(str(datenbank[1]) + "\r\n", encoding="utf-8")
    env = {"PORTFOLIO_DSN_FILE": str(tmp_path / "dsn"), "VIBEMIND_ZUGANG_ORGANISATION": BORG}
    lesen, n = len(LESEND), len(NUR_ANHAENGEN)
    assert speicher_probe.main(env) == 3
    zeilen = capsys.readouterr().out.splitlines()
    assert [z.split()[0] for z in zeilen] == ["ok"] * lesen + ["OFFEN"] * n + ["ok"] * n
    with pool_fuer(datenbank[1]) as pool:
        befuellen(PgSpeicher(pool), monkeypatch)
    assert speicher_probe.main(env) == 0
    ausgabe = capsys.readouterr()
    assert [z.split()[0] for z in ausgabe.out.splitlines()] == ["ok"] * (lesen + 3 * n)
    assert "portfolio_dienst" not in ausgabe.out + ausgabe.err and "127.0.0.1" not in ausgabe.out + ausgabe.err


def test_speicher_probe_ruft_jede_lesende_methode(datenbank, dienst_pool, monkeypatch):  # noqa: F811
    gerufen: set[str] = set()

    class Mitschreiber(PgSpeicher):
        def __getattribute__(self, name: str):
            if name in LESEND:
                gerufen.add(name)
            return super().__getattribute__(name)

    befuellen(PgSpeicher(dienst_pool), monkeypatch)
    vorher = zeilen_je_tabelle(datenbank[0])
    monkeypatch.setattr(speicher_probe, "PgSpeicher", Mitschreiber)
    assert all(ok for _, ok in speicher_probe.probe(dienst_pool, BORG))
    assert gerufen == LESEND
    assert zeilen_je_tabelle(datenbank[0]) == vorher


def test_speicher_probe_ruft_jede_lesende_methode_auch_ohne_daten(dienst_pool, monkeypatch):
    gerufen: set[str] = set()

    class Mitschreiber(PgSpeicher):
        def __getattribute__(self, name: str):
            if name in LESEND:
                gerufen.add(name)
            return super().__getattribute__(name)

    monkeypatch.setattr(speicher_probe, "PgSpeicher", Mitschreiber)
    ergebnis = speicher_probe.probe(dienst_pool, BORG)
    assert all(ok for n, ok in ergebnis if not n.startswith(speicher_probe.NICHT_PRUEFBAR)), ergebnis
    assert gerufen == LESEND


def test_speicher_probe_nur_in_der_eigenen_organisation(dienst_pool, monkeypatch):
    befuellen(PgSpeicher(dienst_pool), monkeypatch, "andere")
    ergebnis = dict(speicher_probe.probe(dienst_pool, BORG))
    assert sum(1 for n in ergebnis if n.startswith(speicher_probe.NICHT_PRUEFBAR)) == len(NUR_ANHAENGEN)


def test_speicher_probe_nennt_nur_schritt_und_art_des_fehlers(dienst_pool, monkeypatch):
    def kaputt(self, org):
        raise RuntimeError("geheimer text aus der datenbank")

    monkeypatch.setattr(PgSpeicher, "ziele", kaputt)
    ergebnis = speicher_probe.probe(dienst_pool, BORG)
    assert ("ziele lesen: RuntimeError", False) in ergebnis
    assert "geheim" not in json.dumps(ergebnis)


class _KaputterPool:
    """Ein Pool, dessen Verbindung mit dem Text der Datenbank-Bibliothek scheitert (ohne Netz)."""

    def connection(self, *args, **kwargs):
        raise psycopg.OperationalError('connection to server at "<db-host>", port <db-port> failed: user "geheim"')


def test_speicher_probe_ohne_datenbank_nennt_keinen_rohtext():
    ergebnis = speicher_probe.probe(_KaputterPool(), BORG)  # type: ignore[arg-type]
    assert ergebnis and not any(ok for _, ok in ergebnis)
    text = json.dumps(ergebnis)
    assert "<db-host>" not in text and "geheim" not in text and "<db-port>" not in text
    assert ("abteilungen lesen: OperationalError", False) in ergebnis
    assert ("sperren pruefen: OperationalError", False) in ergebnis
    assert all(re.fullmatch(r"[\w ]+: \w+", n) for n, _ in ergebnis), ergebnis


def test_speicher_probe_main_ohne_rohtext_im_log(tmp_path, monkeypatch, capsys):
    """Der Pool schreibt Verbindungsfehler ins Log, mit Rechner, Port und Benutzer; main schweigt ihn."""
    (tmp_path / "dsn").write_text("postgresql://portfolio_dienst:wort@<db-host>/db\r\n", encoding="utf-8")

    class Pool:
        def __init__(self, dsn, **kwargs):
            assert dsn == "postgresql://portfolio_dienst:wort@<db-host>/db"
            assert kwargs.get("open") is False
            assert "lock_timeout" in kwargs["kwargs"]["options"]

        def open(self, wait=False, timeout=0.0):
            logging.getLogger("psycopg.pool").warning('error connecting: server at "<db-host>", user "geheim"')
            raise speicher_probe.PoolTimeout("pool initialization incomplete after 10.0 sec")

        def close(self, timeout=0.0):
            pass

    monkeypatch.setattr(speicher_probe, "ConnectionPool", Pool)
    env = {"PORTFOLIO_DSN_FILE": str(tmp_path / "dsn"), "VIBEMIND_ZUGANG_ORGANISATION": BORG}
    code = speicher_probe.main(env)
    ausgabe = "".join(capsys.readouterr())
    assert code == 1 and "Datenbank" in ausgabe
    assert "<db-host>" not in ausgabe and "geheim" not in ausgabe and "wort" not in ausgabe


@pytest.mark.parametrize("env,name", [
    ({"VIBEMIND_ZUGANG_ORGANISATION": BORG}, "PORTFOLIO_DSN_FILE"),
    ({"PORTFOLIO_DSN_FILE": "/gibt/es/nicht", "VIBEMIND_ZUGANG_ORGANISATION": BORG}, "PORTFOLIO_DSN_FILE"),
    ({"PORTFOLIO_DSN_FILE": "x"}, "VIBEMIND_ZUGANG_ORGANISATION"),
    ({"PORTFOLIO_DSN_FILE": "x", "VIBEMIND_ZUGANG_ORGANISATION": "Kein Kurzname"}, "VIBEMIND_ZUGANG_ORGANISATION"),
])
def test_speicher_probe_main_ohne_einstellung(env, name, capsys, tmp_path):
    if env.get("PORTFOLIO_DSN_FILE") == "x":
        (tmp_path / "dsn").write_text("postgresql://u@127.0.0.1/db\n", encoding="utf-8")
        env = {**env, "PORTFOLIO_DSN_FILE": str(tmp_path / "dsn")}
    assert speicher_probe.main(env) == 2
    fehler = capsys.readouterr().err
    assert name in fehler and "/gibt/es/nicht" not in fehler and str(tmp_path) not in fehler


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


def test_rechte_wie_in_der_anleitung(datenbank):  # noqa: F811
    """Der Pruefschritt der Rechte aus der Anleitung (Stufe 2), wortgleich gegen das eingespielte Schema: Fuer die
    Rolle des Dienstes steht dort genau, was die Anleitung erwartet, und nichts fuer PUBLIC, `anon` oder
    `authenticated`."""
    [schritt] = [s for s in test_deploy._stufe(test_deploy.STUFEN[1]) if "role_table_grants" in s]
    treffer = re.search(r"`printf '%s\\n' \"(SELECT [^\"]+)\" \| <psql>`", schritt)
    assert treffer, schritt[:80]
    with pg.verbinden(datenbank[0]) as c:
        zeilen = c.execute(treffer[1]).fetchall()  # type: ignore[arg-type]  (fester Text aus der Anleitung)
    assert {t: r for g, t, r in zeilen if g == pg.ROLLE} == test_deploy.rechte_in_der_anleitung()
    assert not {g for g, _, _ in zeilen} & {"PUBLIC", *pg.SUPABASE_ROLLEN}


def test_erste_pruefung_der_anleitung_gegen_die_datenbank(datenbank):  # noqa: F811
    """Die Abfrage aus Stufe 1 nennt nach dem Einspielen `1|1` (vorher, auf dem Mini-PC, `0|0`)."""
    [schritt] = [s for s in test_deploy._stufe(test_deploy.STUFEN[0]) if "pg_roles" in s]
    treffer = re.search(r"`printf '%s\\n' \"(SELECT [^\"]+)\" \| <psql> -At`", schritt)
    assert treffer, schritt[:80]
    with pg.verbinden(datenbank[0]) as c:
        assert c.execute(treffer[1]).fetchone() == (1, 1)  # type: ignore[arg-type]


# --- Rauchprobe ----------------------------------------------------------------------------------

def falsches_wer(request: Request) -> Angemeldet:
    """Ein `wer` ohne Einlass: Mit WERT ist man Ida (eingeordnet), ohne Wert nicht angemeldet."""
    if request.headers.get("authorization") == f"Bearer {WERT}":
        return Angemeldet(ORG, None, "member:ida")
    raise NichtAngemeldet()


def welt() -> TestClient:
    return TestClient(app_bauen(firma(), falsches_wer, seiten_offen=False))


def test_rauchprobe_gruen_ohne_anmeldung():
    ergebnis = rauch.rauchprobe(welt(), "")
    assert [n for n, _ in ergebnis] == list(rauch.PRUEFUNGEN_OHNE_ANMELDUNG)
    assert ergebnis == [("dienst antwortet", True), ("ohne anmeldung abgelehnt", True),
                        ("seiten ohne anmeldung zu", True), ("keine selbstbeschreibung", True)]


def test_rauchprobe_gruen_mit_anmeldung():
    ergebnis = rauch.rauchprobe(welt(), "", WERT)
    assert [n for n, _ in ergebnis] == list(rauch.PRUEFUNGEN_OHNE_ANMELDUNG + rauch.PRUEFUNGEN_MIT_ANMELDUNG)
    assert len(ergebnis) == 14 and all(ok for _, ok in ergebnis), ergebnis
    assert "verwaltung mit sicherheits-koepfen" in dict(ergebnis)
    assert WERT not in json.dumps(ergebnis)


def test_rauchprobe_gruen_mit_dem_echten_zutritt():
    """Dasselbe mit dem echten Einlass auf `scharf` (er fragt nur `Holen`, nie das Netz)."""
    s = firma()
    wer = wer_bauen(einlass_fuer(Holen({WERT: auskunft(kennung="ida")})), ORG, s)
    client = TestClient(app_bauen(s, wer, seiten_offen=False))
    ergebnis = rauch.rauchprobe(client, "", WERT)
    assert len(ergebnis) == 14 and all(ok for _, ok in ergebnis), ergebnis
    assert kennung(s, "Ida")


def test_rauchprobe_mit_falschem_wert_ist_rot():
    ergebnis = dict(rauch.rauchprobe(welt(), "", "anderer-wert"))
    assert ergebnis["dienst antwortet"] and ergebnis["ohne anmeldung abgelehnt"]
    assert not ergebnis["anmeldung gilt"] and not ergebnis["startseite mit sicherheits-koepfen"]


@pytest.mark.parametrize("kopf", ["content-security-policy", "x-content-type-options", "referrer-policy",
                                  "cache-control"])
def test_rauchprobe_rot_ohne_einen_sicherheits_kopf(kopf):
    client = welt()

    @client.app.middleware("http")  # type: ignore[attr-defined]
    async def ohne(request, call_next):
        antwort = await call_next(request)
        if kopf in antwort.headers:
            del antwort.headers[kopf]
        return antwort

    ergebnis = dict(rauch.rauchprobe(client, "", WERT))
    for seite in ("startseite", "projekt", "eingang", "rangfolge", "hinweise", "fragen", "verwaltung",
                  "chatfenster"):
        assert ergebnis[f"{seite} mit sicherheits-koepfen"] is False, seite


def test_rauchprobe_rot_wenn_die_seite_eingebettet_werden_darf():
    client = welt()

    @client.app.middleware("http")  # type: ignore[attr-defined]
    async def einbettbar(request, call_next):
        antwort = await call_next(request)
        if "content-security-policy" in antwort.headers:
            antwort.headers["content-security-policy"] = "default-src 'self'; base-uri 'none'; form-action 'self'"
        return antwort

    assert dict(rauch.rauchprobe(client, "", WERT))["startseite mit sicherheits-koepfen"] is False


def test_rauchprobe_rot_wenn_eine_seite_ohne_anmeldung_offen_ist():
    client = welt()

    @client.app.middleware("http")  # type: ignore[attr-defined]
    async def offen(request, call_next):
        if request.url.path == "/verwaltung":
            return Response("offen")
        return await call_next(request)

    assert dict(rauch.rauchprobe(client, ""))["seiten ohne anmeldung zu"] is False


def test_rauchprobe_rot_mit_selbstbeschreibung():
    app = app_bauen(firma(), falsches_wer, seiten_offen=False)
    app.add_api_route("/openapi.json", lambda: {"openapi": "3"})
    assert dict(rauch.rauchprobe(TestClient(app), ""))["keine selbstbeschreibung"] is False


def test_rauchprobe_rot_wenn_der_dienst_nicht_antwortet():
    def weg(anfrage: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("weg")

    ergebnis = rauch.rauchprobe(httpx.Client(transport=httpx.MockTransport(weg)), "http://dienst.example.invalid",
                                WERT)
    assert ergebnis and not any(ok for _, ok in ergebnis)


def test_rauchprobe_rot_wenn_ein_fremder_dienst_antwortet():
    fremd = httpx.Client(transport=httpx.MockTransport(lambda a: httpx.Response(200, json={"gesund": True})))
    ergebnis = dict(rauch.rauchprobe(fremd, "http://dienst.example.invalid", WERT))
    assert [n for n, ok in ergebnis.items() if ok] == ["dienst antwortet"]


def test_rauchprobe_main_liest_die_anmeldung_nur_auf_wunsch_und_nur_von_stdin(monkeypatch, capsys):
    gesehen: list[tuple[str, str | None]] = []
    monkeypatch.setattr(rauch, "rauchprobe", lambda client, basis, anmeldung=None: gesehen.append(
        (basis, anmeldung)) or [])
    env = {"PORTFOLIO_PORT": "4321"}
    assert rauch.main([], env, io.StringIO(WERT + "\n")) == 1          # keine Pruefung ist kein Erfolg
    assert rauch.main(["--mit-anmeldung"], env, io.StringIO(WERT + "\r\n")) == 1
    assert gesehen == [("http://127.0.0.1:4321", None), ("http://127.0.0.1:4321", WERT)]
    assert WERT not in "".join(capsys.readouterr())


def test_rauchprobe_main_gibt_aus_und_nennt_keinen_wert(monkeypatch, capsys):
    monkeypatch.setattr(rauch, "rauchprobe", lambda client, basis, anmeldung=None: [("a", True), ("b", False)])
    assert rauch.main(["--mit-anmeldung"], {"PORTFOLIO_PORT": "4321"}, io.StringIO(WERT)) == 1
    aus = capsys.readouterr()
    assert aus.out.splitlines() == ["ok a", "FEHLER b"] and WERT not in aus.out + aus.err
    monkeypatch.setattr(rauch, "rauchprobe", lambda client, basis, anmeldung=None: [("a", True)])
    assert rauch.main([], {"PORTFOLIO_ADRESSE": "https://dienst.example.invalid/"}, io.StringIO("")) == 0


@pytest.mark.parametrize("env,name", [
    ({}, "PORTFOLIO_ADRESSE"),
    ({"PORTFOLIO_PORT": "nein"}, "PORTFOLIO_ADRESSE"),
    ({"PORTFOLIO_PORT": "70000"}, "PORTFOLIO_ADRESSE"),
    ({"PORTFOLIO_ADRESSE": "http://dienst.example.invalid"}, "PORTFOLIO_ADRESSE"),
    ({"PORTFOLIO_ADRESSE": "https://nutzer:wort@dienst.example.invalid"}, "PORTFOLIO_ADRESSE"),
    ({"PORTFOLIO_ADRESSE": "https://dienst.example.invalid/?x=1"}, "PORTFOLIO_ADRESSE"),
])
def test_rauchprobe_main_ohne_gueltige_adresse(env, name, capsys):
    assert rauch.main([], env, io.StringIO("")) == 2
    fehler = capsys.readouterr().err
    assert name in fehler and "wort" not in fehler and "example" not in fehler


@pytest.mark.parametrize("argv,eingabe", [(["--anderes"], ""), (["--mit-anmeldung", WERT], ""),
                                          (["--mit-anmeldung"], ""), (["--mit-anmeldung"], "mit leerzeichen\n")])
def test_rauchprobe_main_falscher_aufruf_oder_keine_anmeldung(argv, eingabe, capsys):
    assert rauch.main(argv, {"PORTFOLIO_PORT": "4321"}, io.StringIO(eingabe)) == 2
    aus = "".join(capsys.readouterr())
    assert WERT not in aus and "leerzeichen" not in aus


def test_rauchprobe_adresse_vorgabe_aus_dem_port():
    assert rauch.adresse_lesen({"PORTFOLIO_PORT": " 4321 "}) == "http://127.0.0.1:4321"
    assert rauch.adresse_lesen({"PORTFOLIO_ADRESSE": "https://dienst.example.invalid:4321/",
                                "PORTFOLIO_PORT": "1"}) == "https://dienst.example.invalid:4321"
    assert rauch.adresse_lesen({"PORTFOLIO_ADRESSE": "http://localhost:4321"}) == "http://localhost:4321"
