"""Tests der zwei Seiten und der Vorschau: Auslieferung, Sicherheits-Koepfe, Umschalter, Start
der Vorschau mit und ohne Datenbank (mit: Art `pg`, braucht ABRECHNUNG_TEST_DSN, tests/pg.py)."""
from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest
import uvicorn
from fastapi import FastAPI, Request
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict
from psycopg_pool import ConnectionPool

from spaces.abrechnung import dienst
from spaces.abrechnung.beispiel import POSITIONEN, beispiel
from spaces.abrechnung.dienst import Angemeldet, NichtAngemeldet, app_bauen
from spaces.abrechnung.modell import Urheber
from spaces.abrechnung.pm_leser import PmLeser
from spaces.abrechnung.quellen import KONTAKT_FEHLT, PM_AUS, Quellen
from spaces.abrechnung.regeln import geschaeftstag
from spaces.abrechnung.speicher import VERTRAG_SPERRT, Gesperrt, berichtigtes_angebot
from spaces.abrechnung.tests import vorschau
from spaces.abrechnung.tests.hilfen import A, z
from spaces.abrechnung.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)
from spaces.abrechnung.tests.pm_attrappe import TOKEN as PM_TOKEN
from spaces.abrechnung.tests.pm_attrappe import URL as PM_URL
from spaces.abrechnung.tests.pm_attrappe import PmAttrappe
from spaces.abrechnung.tests.test_auftraege import AuftraegeAttrappe
from spaces.abrechnung.tests.test_quellen_wege import (KONTAKT, SalesAttrappe, feld, projekt_antwort,
                                                       steckbrief_antwort)
from spaces.abrechnung.tests.vorschau import vorschau_app

WEB = Path(__file__).resolve().parents[1] / "web"
T = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)
CSP_BRIEF = "default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'"
CSP_SEITE = CSP_BRIEF + "; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"


# --- aus dem Brief ---------------------------------------------------------------------------

def test_seiten_setzen_daten_nur_als_text():                                    # Review Focus 1
    for datei in ("abrechnung.js", "angebot.js", "pflege.js"):
        quelle = (WEB / datei).read_text(encoding="utf-8")
        assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(", quelle), datei


def test_seiten_laden_nichts_von_aussen():
    for datei in ("abrechnung.html", "angebot.html", "pflege.html", "stil.css"):
        assert not re.search(r"https?://|//cdn|@import", (WEB / datei).read_text(encoding="utf-8")), datei


def test_auslieferung_nur_der_sieben_dateien_mit_csp():
    c = TestClient(vorschau_app(T))
    assert c.get("/").status_code == 200
    assert "script-src 'self'" in c.get("/").headers["content-security-policy"]
    assert c.get("/web/stil.css").status_code == 200
    assert c.get("/web/../dienst.py").status_code == 404
    assert c.get("/web/geheim.txt").status_code == 404


def test_sicht_als_schaltet_um_und_unbekannt_ist_401():
    c = TestClient(vorschau_app(T))
    assert c.get("/v1/ich").json()["art"] == "mensch"
    c.get("/sicht/agent")
    assert c.get("/v1/ich").json()["darf"] == ["lesen", "angebot_entwerfen"]
    c.cookies.clear()                       # sonst stuenden zwei Cookies namens „sicht“ im Glas
    c.cookies.set("sicht", "chef")
    assert c.get("/v1/ich").status_code == 401


# --- Auslieferung im Einzelnen ---------------------------------------------------------------

@pytest.mark.parametrize("pfad,art", [
    ("/", "text/html"), ("/angebot", "text/html"), ("/web/abrechnung.js", "text/javascript"),
    ("/web/angebot.js", "text/javascript"), ("/web/stil.css", "text/css"),
    ("/web/abrechnung.html", "text/html"), ("/web/angebot.html", "text/html"),
    ("/pflege", "text/html"), ("/web/pflege.html", "text/html"), ("/web/pflege.js", "text/javascript"),
])
def test_seiten_und_dateien_mit_art_und_nosniff(pfad, art):
    r = TestClient(vorschau_app(T)).get(pfad)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith(art)
    assert r.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("pfad", ["/", "/angebot", "/angebot?id=gibtsnicht", "/pflege", "/web/pflege.html"])
def test_seiten_tragen_die_csp(pfad):
    assert TestClient(vorschau_app(T)).get(pfad).headers["content-security-policy"] == CSP_SEITE


def test_seiten_sind_ohne_anmeldung_leere_huellen():
    """Die Huellen tragen keine Daten; ohne gueltige Sicht gibt es sie trotzdem, /v1 aber nicht."""
    c = TestClient(vorschau_app(T))
    c.cookies.set("sicht", "chef")
    assert c.get("/").text == (WEB / "abrechnung.html").read_text(encoding="utf-8")
    assert c.get("/angebot?id=x").text == (WEB / "angebot.html").read_text(encoding="utf-8")
    assert c.get("/pflege").text == (WEB / "pflege.html").read_text(encoding="utf-8")
    assert c.get("/v1/angebote").status_code == 401


@pytest.mark.parametrize("pfad", ["/web/dienst.py", "/web/..%2Fdienst.py", "/web/", "/web/STIL.CSS",
                                  "/web/stil.css.bak", "/angebot/x", "/pflege/x", "/web/PFLEGE.js"])
def test_nur_die_sieben_dateien(pfad):
    r = TestClient(vorschau_app(T)).get(pfad)
    assert r.status_code == 404
    assert r.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("name", ["abrechnung.html", "angebot.html", "pflege.html"])
def test_seiten_ohne_eingebettetes_skript_oder_stil(name):
    text = (WEB / name).read_text(encoding="utf-8")
    assert re.findall(r"<script[^>]*>", text) == [f'<script src="/web/{name.replace(".html", ".js")}">']
    assert "<style" not in text and " style=" not in text and not re.search(r"\son\w+=", text)
    assert '<link rel="stylesheet" href="/web/stil.css">' in text


@pytest.mark.parametrize("name", ["abrechnung.js", "angebot.js", "pflege.js", "stil.css"])
def test_skripte_und_stil_ohne_fremd_quellen_und_ohne_speicher(name):
    text = (WEB / name).read_text(encoding="utf-8")
    for verboten in ("http://", "https://", "//cdn", "@import", "localStorage", "sessionStorage", "document.cookie",
                     "parseFloat", "Number.parseFloat"):
        assert verboten not in text, (name, verboten)


def test_jede_kennung_im_skript_gibt_es_auf_der_seite():
    for name in ("abrechnung", "angebot", "pflege"):
        seite = (WEB / f"{name}.html").read_text(encoding="utf-8")
        skript = (WEB / f"{name}.js").read_text(encoding="utf-8")
        vorhanden = set(re.findall(r'id="([\w-]+)"', seite))
        benutzt = set(re.findall(r'\$\("([\w-]+)"\)', skript))
        assert benutzt and benutzt <= vorhanden, (name, benutzt - vorhanden)


def test_jeder_weg_im_skript_ist_ein_weg_des_dienstes():
    app = vorschau_app(T)
    wege = {re.sub(r"\{\w+\}", "", r.path) for r in app.routes if isinstance(r, APIRoute)}
    skript = "".join((WEB / n).read_text(encoding="utf-8") for n in ("abrechnung.js", "angebot.js", "pflege.js"))
    genannt = set(re.findall(r'"(/(?:v1|sicht)[a-z/]*)"', skript))
    assert genannt
    for anfang in genannt:
        assert any(weg.startswith(anfang) for weg in wege), anfang


def test_jeder_gerufene_weg_steht_genau_so_in_der_app():
    """Auch die Endungen, die die Angebotsseite an /v1/angebote/{id} haengt, gibt es wirklich."""
    pfade = {r.path for r in vorschau_app(T).routes if isinstance(r, APIRoute)}
    ohne_kennung = {re.sub(r"\{\w+\}", "", p) for p in pfade}
    skript = (WEB / "abrechnung.js").read_text(encoding="utf-8") + (WEB / "angebot.js").read_text(encoding="utf-8")
    woertlich = set(re.findall(r'"(/(?:v1|sicht)[a-z/]*)"', skript))
    assert woertlich and not woertlich - ohne_kennung, woertlich - ohne_kennung
    endungen = set(re.findall(r'angebotsweg\("([a-z/]*)"\)', skript))
    assert {"/senden", "/druck", "/verwerfen", "/entscheidung", "/zurueckziehen", "/berichtigen"} <= endungen
    assert {"/v1/angebote/{angebot_id}" + e for e in endungen | {""}} <= pfade


def test_jeder_weg_der_pflegeseite_steht_genau_so_in_der_app():
    """Die Pflegeseite setzt Wege aus festen Teilen und einer Kennung zusammen; jeder so gebaute Weg
    ist ein Weg der App, mit der Methode, mit der die Seite ihn ruft."""
    wege = {(m, re.sub(r"\{\w+\}", "{x}", r.path)) for r in vorschau_app(T).routes if isinstance(r, APIRoute)
            for m in r.methods}
    skript = (WEB / "pflege.js").read_text(encoding="utf-8")
    gerufen = set()
    for methode, anfang, kennung, ende in re.findall(
            r'ruf\("([A-Z]+)", "(/v1/[a-z/]*)"( \+ encodeURIComponent\([\w.]+\))?(?: \+ "(/[a-z]+)")?', skript):
        gerufen.add((methode, anfang + ("{x}" if kennung else "") + ende))
    assert gerufen == {("GET", "/v1/ich"), ("GET", "/v1/kunden"), ("GET", "/v1/preisliste"), ("POST", "/v1/kunden"),
                       ("PUT", "/v1/kunden/{x}"), ("POST", "/v1/pakete"), ("POST", "/v1/pakete/{x}/ausblenden"),
                       ("POST", "/v1/preisliste/fassungen")}
    assert gerufen <= wege, gerufen - wege


def _wege_ausserhalb_v1(app) -> set[tuple[str, str]]:
    return {(m, r.path) for r in app.routes for m in getattr(r, "methods", None) or {"?"}
            if not getattr(r, "path", "").startswith("/v1")}


def test_ausserhalb_von_v1_gibt_es_nur_die_seiten():
    app = app_bauen(beispiel(T), _niemand, vorschau.AUSSTELLER, uhr=lambda: T)
    seiten = {("GET", "/"), ("GET", "/angebot"), ("GET", "/pflege"), ("GET", "/web/{name}"), ("GET", "/gesund")}
    assert _wege_ausserhalb_v1(app) == seiten
    assert _wege_ausserhalb_v1(vorschau_app(T)) == seiten | {("GET", "/sicht"), ("GET", "/sicht/{art}")}


_GEMEINSAM = re.compile(r"// --- gemeinsam: Anfang.*?// --- gemeinsam: Ende ---", re.S)
_HILFEN = ("const $ =", "const EINHEIT =", "const JE =", "function el(", "function euro(", "function mengeText(",
           "function datum(", "function zeitpunkt(", "async function ruf(", "async function sichtZeigen(")


def test_gemeinsame_hilfen_sind_in_allen_skripten_wortgleich():
    bloecke = []
    for name in ("abrechnung.js", "angebot.js", "pflege.js"):
        quelle = (WEB / name).read_text(encoding="utf-8")
        gefunden = _GEMEINSAM.findall(quelle)
        assert len(gefunden) == 1, name
        rest = _GEMEINSAM.sub("", quelle)
        assert not [h for h in _HILFEN if h in rest], name          # keine zweite Schreibweise daneben
        bloecke.append(gefunden[0])
    assert bloecke[0] == bloecke[1] == bloecke[2]
    assert all(h in bloecke[0] for h in _HILFEN)


def test_es_bleibt_bei_genau_sieben_dateien():
    assert sorted(p.name for p in WEB.iterdir()) == sorted(dienst._DATEIEN)
    assert len(dienst._DATEIEN) == 7


@pytest.mark.parametrize("weiter", ["/angebot", "/angebot?id=" + "0123456789abcdef" * 2, "/pflege"])
def test_umschalter_fuehrt_zurueck_auf_angebots_oder_pflegeseite(weiter):
    r = TestClient(vorschau_app(T)).get("/sicht/agent", params={"weiter": weiter}, follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (303, weiter)


@pytest.mark.parametrize("weiter", ["//example.org", "https://example.org/", "/v1/angebote", "/", "",
                                    "/angebot?id=" + "0123456789ABCDEF" * 2, "/angebot?id=" + "0" * 31,
                                    "/angebot?id=" + "0" * 32 + "\n", "/angebot?id=" + "0" * 32 + "&x=1",
                                    "/\\example.org", "/angebot/../v1/ich", "/pflege?x=1", "/pflege/", "/pflegen"])
def test_umschalter_fuehrt_sonst_auf_die_startseite(weiter):
    r = TestClient(vorschau_app(T)).get("/sicht/mensch", params={"weiter": weiter}, follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (303, "/")


def test_seiten_nennen_verlauf_und_saetze_der_fix_welle():
    start = (WEB / "abrechnung.js").read_text(encoding="utf-8")
    angebot = (WEB / "angebot.js").read_text(encoding="utf-8")
    assert '"/v1/verlauf"' in start
    assert 'id="verlauf"' in (WEB / "abrechnung.html").read_text(encoding="utf-8")
    for satz in ("Wartet auf einen Menschen", "Entwurf wartet auf einen Menschen zum Senden"):
        assert satz in start
    for satz in ("Diesen Entwurf hat ein Mensch bearbeitet. Als Agent kannst du ihn nur ansehen.",
                 "Die Preisliste hat sich geändert. Die Preise unten sind die neuen; bitte prüfen und speichern.",
                 "verworfen und lässt sich nicht mehr ändern", "Angelegt von"):
        assert satz in angebot
    assert "setzt abweichende Preise" not in angebot and "gelten diese Zeilen wieder zum Listenpreis" not in angebot
    # Senden, Verwerfen, Entscheiden (eine Rueckfrage fuer Annehmen wie Ablehnen), Zurueckziehen und
    # Berichtigen fragen nach; dazu die Rueckfrage zum Ablauf, wenn erst der Dienst ihn meldet.
    assert angebot.count("window.confirm(") == 6
    assert "Diese Entscheidung lässt sich danach nicht mehr ändern." not in angebot      # Berichtigen geht


def test_zeitpunkte_in_deutscher_zeit_reine_tage_ohne_zeitzone():
    """Zeitpunkte laufen ueber Intl mit Europe/Berlin, reine Tage nicht: sonst stuende ein um 23:30 UTC
    am 31.12. gesendetes Angebot mit dem 31.12.2026 neben der Nummer AN-2027-0001."""
    start = (WEB / "abrechnung.js").read_text(encoding="utf-8")
    angebot = (WEB / "angebot.js").read_text(encoding="utf-8")
    block = _GEMEINSAM.findall(start)[0]
    assert "new Intl.DateTimeFormat(" in block and 'timeZone: "Europe/Berlin"' in block
    for quelle in (start, angebot):
        assert "slice(11" not in quelle
    for aufruf in ("zeitpunkt(angebot.angelegt_am)", "zeitpunkt(angebot.gesendet_am)"):
        assert aufruf in angebot
    assert "zeitpunkt(e.zeit)" in start
    # Reine Tage bleiben beim Abschneiden; kein Zeitpunkt geht mehr durch `datum`.
    assert "datum(angebot.gueltig_bis)" in angebot and "datum(a.gueltig_bis)" in start
    assert "datum(f.gueltig_ab)" in start and "datum(k.gueltig_ab)" in start
    for zeitpunkt in ("angelegt_am", "gesendet_am", "entschieden_am", "e.zeit"):
        assert not re.search(r"datum\([\w.]*" + re.escape(zeitpunkt), start + angebot), zeitpunkt
    datum_rumpf = re.search(r"function datum\(iso\) \{(.*?)\n  \}", block, re.S)
    assert datum_rumpf and "Intl" not in datum_rumpf.group(1) and "Date" not in datum_rumpf.group(1)


def test_seite_schickt_die_gesehenen_versionen_und_laedt_bei_409_neu():
    angebot = (WEB / "angebot.js").read_text(encoding="utf-8")
    assert re.search(r'ruf\("PUT", angebotsweg\(\), \{ \.\.\.rumpf, version: angebot\.version \}\)', angebot)
    assert re.search(r'ruf\("POST", angebotsweg\("/senden"\), \{ version: angebot\.version,\s+'
                     r'kunde_version: kunde\.version \}\)', angebot)
    # Bei 409 laedt die Seite neu, und zwar beim Speichern wie beim Senden. (Die dritte 409 ist die
    # Sperre nach Ablauf beim Annehmen; auf sie folgt die Rueckfrage, kein Neuladen.)
    assert angebot.count("fehler.status === 409 && !(await neuLaden())") == 2
    assert angebot.count("await neuLaden()") == 2
    # „Angelegt von“ kommt aus dem Angebot, nicht aus dem Verlauf.
    assert "angebot.angelegt_von" in angebot and "/v1/verlauf" not in angebot


def test_bei_409_bleibt_der_satz_des_dienstes_auch_wenn_neu_laden_scheitert():
    """Scheitert das Neuladen nach einer 409, geht deren Satz nicht verloren: `neuLaden` faengt
    seinen eigenen Fehler und meldet nur ja oder nein; der Aufrufer haengt einen Hinweis an und
    wirft den Fehler der 409 weiter."""
    angebot = (WEB / "angebot.js").read_text(encoding="utf-8")
    rumpf = re.search(r"\n  async function neuLaden\(\) \{\n(.*?)\n  \}\n", angebot, re.S)
    assert rumpf, "neuLaden fehlt"
    assert re.fullmatch(r"\s*try \{.*\} catch \(_\) \{.*return false;\s*\}\s*return true;\s*", rumpf.group(1), re.S), (
        rumpf.group(1))
    aufrufe = re.findall(r"if \(fehler\.status === 409 && !\(await neuLaden\(\)\)\) fehler\.message \+= \" \" \+ "
                         r"NEU_LADEN_GING_NICHT;\n      throw fehler;", angebot)
    assert len(aufrufe) == 2
    hinweis = re.search(r'const NEU_LADEN_GING_NICHT = "([^"]+)";', angebot)
    assert hinweis and "neu laden" in hinweis.group(1)


@pytest.mark.parametrize("name", ["abrechnung.js", "angebot.js", "pflege.js", "abrechnung.html", "angebot.html",
                                  "pflege.html"])
def test_kein_verweis_oeffnet_ein_neues_fenster(name):
    """In der App ginge ein neues Fenster in den System-Browser, ohne die Anmeldung; die
    Druckansicht verlangt sie aber. Darum oeffnet jeder Verweis in derselben Ansicht."""
    quelle = (WEB / name).read_text(encoding="utf-8")
    assert not re.search(r"_blank|\btarget\b|window\.open|noopener", quelle), name


def test_druckansicht_oeffnet_in_derselben_ansicht():
    """Zurueck zum Angebot geht ueber den Verlauf (Browser, oder die Leiste „Zurück“ der App, sobald
    die Ansicht ihre Startadresse verlassen hat); das Blatt selbst bleibt ohne Verweis
    (test_druck.py)."""
    angebot = (WEB / "angebot.js").read_text(encoding="utf-8")
    assert re.search(r'el\("a", \{ className: "knopf still", href: angebotsweg\("/druck"\), '
                     r'textContent: "Druckansicht" \}\)', angebot)


def test_wortlaut_ohne_gueltige_preisliste():
    """Zwei Saetze: die Leistung fehlt in der geltenden Liste, oder heute gilt gar keine. Jede
    Zeile waehlt ueber dieselbe Stelle, welcher passt."""
    angebot = (WEB / "angebot.js").read_text(encoding="utf-8")
    nicht_mehr = re.search(r'const NICHT_MEHR = "([^"]+)";', angebot)
    keine_liste = re.search(r'const KEINE_LISTE = "([^"]+)";', angebot)
    assert nicht_mehr and keine_liste
    assert "steht nicht mehr in der Preisliste" in nicht_mehr.group(1)
    assert "Heute gilt keine Preisliste" in keine_liste.group(1)
    assert nicht_mehr.group(1) != keine_liste.group(1)
    assert angebot.count("NICHT_MEHR") == 2 and angebot.count("KEINE_LISTE") == 2


def test_startseite_nennt_die_uebernahme_eines_entwurfs():
    start = (WEB / "abrechnung.js").read_text(encoding="utf-8")
    assert 'case "angebot_uebernommen": return "hat einen Entwurf des Agenten übernommen' in start


def test_csp_enthaelt_die_vier_angaben_des_briefs():
    kopf = TestClient(vorschau_app(T)).get("/").headers["content-security-policy"]
    assert kopf.startswith(CSP_BRIEF)
    assert "base-uri 'none'" in kopf and "form-action 'none'" in kopf


# --- Seiten nur mit Anmeldung (Aufgabe 5) --------------------------------------------------------

_SEITEN = ["/", "/angebot", "/angebot?id=x", "/pflege", "/web/abrechnung.html", "/web/angebot.js", "/web/pflege.js",
           "/web/stil.css"]


def _mensch(request: Request) -> Angemeldet:
    if request.headers.get("authorization") != "Bearer gut":
        raise NichtAngemeldet()
    return Angemeldet("beispiel", Urheber("Fenja", "mensch"))


@pytest.mark.parametrize("pfad", _SEITEN + ["/web/geheim.txt"])
def test_geschlossene_seiten_verlangen_dieselbe_pruefung_wie_v1(pfad):
    zu = app_bauen(beispiel(T), _mensch, vorschau.AUSSTELLER, uhr=lambda: T, seiten_offen=False)
    for client in (TestClient(zu), TestClient(zu, headers={"authorization": "Bearer schlecht"})):
        r = client.get(pfad)
        v1 = client.get("/v1/ich")
        assert (r.status_code, r.json()) == (v1.status_code, v1.json()) == (401, {"fehler": "Nicht angemeldet."})
        assert r.headers["www-authenticate"] == v1.headers["www-authenticate"]
        assert r.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("pfad", _SEITEN)
def test_geschlossene_seiten_mit_anmeldung(pfad):
    zu = app_bauen(beispiel(T), _mensch, vorschau.AUSSTELLER, uhr=lambda: T, seiten_offen=False)
    r = TestClient(zu, headers={"authorization": "Bearer gut"}).get(pfad)
    assert r.status_code == 200
    if r.headers["content-type"].startswith("text/html"):
        assert r.headers["content-security-policy"] == CSP_SEITE


def test_geschlossen_bleibt_eine_unbekannte_datei_404_erst_nach_der_pruefung():
    zu = app_bauen(beispiel(T), _mensch, vorschau.AUSSTELLER, uhr=lambda: T, seiten_offen=False)
    assert TestClient(zu, headers={"authorization": "Bearer gut"}).get("/web/geheim.txt").status_code == 404


@pytest.mark.parametrize("pfad", _SEITEN)
def test_seiten_sind_nach_vorgabe_offen(pfad):
    offen = app_bauen(beispiel(T), _niemand, vorschau.AUSSTELLER, uhr=lambda: T)
    assert TestClient(offen).get(pfad).status_code == 200


def test_seiten_verbieten_das_einbetten():
    for pfad in ("/", "/angebot", "/pflege"):
        assert "frame-ancestors 'none'" in TestClient(vorschau_app(T)).get(pfad).headers["content-security-policy"]


# --- die Vorschau ------------------------------------------------------------------------------

def test_sicht_meldet_die_art_und_aendert_nichts():
    c = TestClient(vorschau_app(T))
    assert c.get("/sicht").json() == {"sicht": "mensch"}
    vorher = c.get("/v1/verlauf").json()
    r = c.get("/sicht/agent", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    kopf = r.headers["set-cookie"].lower()
    assert "sicht=agent" in kopf and "httponly" in kopf and "samesite=lax" in kopf and "path=/" in kopf
    assert c.get("/sicht").json() == {"sicht": "agent"}
    assert c.get("/v1/verlauf").json() == vorher


def test_unbekannte_sicht_ist_404_und_setzt_nichts():
    c = TestClient(vorschau_app(T))
    r = c.get("/sicht/chef", follow_redirects=False)
    assert r.status_code == 404
    assert "set-cookie" not in r.headers
    assert c.get("/v1/ich").json()["art"] == "mensch"


def _niemand(request: Request) -> Angemeldet:
    raise NichtAngemeldet()


def test_umschalter_gibt_es_nur_in_der_vorschau():
    app = app_bauen(beispiel(T), _niemand, vorschau.AUSSTELLER, uhr=lambda: T)
    assert not [r for r in app.routes if getattr(r, "path", "").startswith("/sicht")]
    assert TestClient(app).get("/sicht").status_code == 404


def test_vorschau_mit_fester_uhr_und_erfundenem_aussteller():
    c = TestClient(vorschau_app(T))
    entwurf = next(a for a in c.get("/v1/angebote").json() if a["stand"] == "entwurf")
    assert datetime.fromisoformat(entwurf["angelegt_am"]) == T
    blatt = c.get(f"/v1/angebote/{entwurf['id']}/druck").text
    assert "Beispiel-Betrieb" in blatt and "Gemäß § 19 UStG wird keine Umsatzsteuer berechnet." in blatt


def test_vorschau_bindet_nur_die_eigene_maschine():
    assert vorschau.HOST == "127.0.0.1"
    assert vorschau.parser_bauen().parse_args([]).port == 8174
    assert vorschau.parser_bauen().parse_args([]).dsn_datei is None
    assert vorschau.parser_bauen().parse_args(["--port", "8175"]).port == 8175
    with pytest.raises(SystemExit):
        vorschau.parser_bauen().parse_args(["--host", "0.0.0.0"])


# --- Start der Vorschau, mit und ohne Datenbank ----------------------------------------------

GEHEIM = "geheimes-passwort-0123"


class _Gestartet:
    """Statt uvicorn.run: merkt sich Host und Port und fragt die App einmal nach ihren Angeboten,
    ob es den Umschalter gibt und nach den verworfenen Fassungen."""

    def __init__(self) -> None:
        self.laeufe: list[tuple[str, int, list[dict[str, object]], bool, list[dict[str, object]]]] = []

    def __call__(self, app: FastAPI, **werte: object) -> None:
        c = TestClient(app)
        umschalter = c.get("/sicht").status_code == 200
        self.laeufe.append((str(werte["host"]), int(str(werte["port"])), c.get("/v1/angebote").json(), umschalter,
                            c.get("/v1/preisliste").json()["verworfene"]))


def _ohne_pool(*werte: object, **benannt: object) -> None:
    raise AssertionError("Die Vorschau hat einen Pool gebaut.")


def test_vorschau_ohne_dsn_datei_wie_bisher(monkeypatch, capsys):
    gestartet = _Gestartet()
    monkeypatch.setattr(uvicorn, "run", gestartet)
    monkeypatch.setattr(vorschau, "ConnectionPool", _ohne_pool)
    assert vorschau.main([]) == 0
    [(host, port, angebote, umschalter, verworfene)] = gestartet.laeufe
    assert (host, port, len(angebote), umschalter, len(verworfene)) == ("127.0.0.1", 8174, 6, True, 1)
    assert {a["stand"] for a in angebote} >= {"zurueckgezogen", "angenommen"}
    assert "http://127.0.0.1:8174/" in capsys.readouterr().out


@pytest.mark.parametrize("dsn", [
    f"host=192.0.2.1 dbname=abrechnung user=abrechnung_dienst password={GEHEIM}",
    f"postgresql://abrechnung_dienst:{GEHEIM}@db.example.invalid:5432/abrechnung",
    f"host=127.0.0.1 hostaddr=192.0.2.1 dbname=abrechnung password={GEHEIM}",
    f"host=127.0.0.1,192.0.2.1 dbname=abrechnung password={GEHEIM}",
    f"dbname=abrechnung password={GEHEIM}",
    f"service=abrechnung password={GEHEIM}",
    f"host=127.0.0.1 password={GEHEIM} kaputt",
])
def test_vorschau_dsn_nur_eigener_rechner(dsn, tmp_path, monkeypatch, capsys):
    datei = tmp_path / "vorschau.dsn"
    datei.write_text(dsn + "\n", encoding="utf-8")
    monkeypatch.setattr(uvicorn, "run", _Gestartet())
    monkeypatch.setattr(vorschau, "ConnectionPool", _ohne_pool)
    assert vorschau.main(["--dsn-datei", str(datei)]) == 2
    aus, fehler = capsys.readouterr()
    assert "--dsn-datei" in fehler
    for verraten in (GEHEIM, "192.0.2.1", "example.invalid", str(datei), "ABRECHNUNG_TEST_DSN"):
        assert verraten not in aus + fehler


def test_vorschau_dsn_nur_eigener_rechner_auch_ohne_fremde_umgebung(tmp_path, monkeypatch, capsys):
    datei = tmp_path / "vorschau.dsn"
    datei.write_text(f"host=127.0.0.1 dbname=abrechnung password={GEHEIM}", encoding="utf-8")
    monkeypatch.setattr(vorschau, "ConnectionPool", _ohne_pool)
    monkeypatch.setenv("PGHOSTADDR", "192.0.2.1")
    assert vorschau.main(["--dsn-datei", str(datei)]) == 2
    aus, fehler = capsys.readouterr()
    assert "PGHOSTADDR" in fehler and GEHEIM not in aus + fehler and "192.0.2.1" not in aus + fehler


@pytest.mark.parametrize("inhalt,wort", [(None, "fehlt"), ("", "leer"), ("  \r\n", "leer")])
def test_vorschau_dsn_datei_fehlt_oder_ist_leer(inhalt, wort, tmp_path, monkeypatch, capsys):
    datei = tmp_path / "vorschau.dsn"
    if inhalt is not None:
        datei.write_bytes(inhalt.encode())
    monkeypatch.setattr(vorschau, "ConnectionPool", _ohne_pool)
    assert vorschau.main(["--dsn-datei", str(datei)]) == 2
    aus, fehler = capsys.readouterr()
    assert "--dsn-datei" in fehler and wort in fehler
    assert str(datei) not in aus + fehler and "vorschau.dsn" not in aus + fehler


class _Pools:
    """Statt ConnectionPool: baut echte Pools und merkt sich jeden."""

    def __init__(self) -> None:
        self.pools: list[ConnectionPool] = []

    def __call__(self, *werte: object, **benannt: object) -> ConnectionPool:
        pool = ConnectionPool(*werte, **benannt)  # type: ignore[arg-type]
        self.pools.append(pool)
        return pool


def test_vorschau_mit_dsn_datei_behaelt_die_daten_und_schliesst_den_pool(datenbank, tmp_path, monkeypatch,
                                                                          capsys):
    _, dienst_dsn = datenbank
    datei = tmp_path / "vorschau.dsn"
    datei.write_bytes((dienst_dsn + "\r\n").encode())        # ein Zeilenende aus Windows gilt
    gestartet, pools = _Gestartet(), _Pools()
    monkeypatch.setattr(uvicorn, "run", gestartet)
    monkeypatch.setattr(vorschau, "ConnectionPool", pools)
    assert vorschau.main(["--dsn-datei", str(datei), "--port", "8175"]) == 0
    assert vorschau.main(["--dsn-datei", str(datei), "--port", "8175"]) == 0
    [erster, zweiter] = gestartet.laeufe
    assert erster[:2] == ("127.0.0.1", 8175) and erster[3] is True
    assert len(erster[2]) == 6 and zweiter[2] == erster[2]          # einmal gefuellt, dann behalten
    assert len(erster[4]) == 1 and zweiter[4] == erster[4]          # mit der verworfenen Fassung
    assert len(pools.pools) == 2 and all(p.closed for p in pools.pools)
    aus, fehler = capsys.readouterr()
    for verraten in (dienst_dsn, str(conninfo_to_dict(dienst_dsn)["password"]), str(datei)):
        assert verraten not in aus + fehler


def test_vorschau_ohne_verbindung_bricht_ab_schweigt_und_schliesst_den_pool(tmp_path, monkeypatch, capsys,
                                                                            caplog):
    """Auf Port 1 antwortet niemand. Der Pool versucht es bis zur Frist und meldet jeden Fehlschlag
    mit dem Text von libpq (Rechner, Port, Nutzer); das erscheint weder auf stderr noch im Log."""
    caplog.set_level(logging.DEBUG)
    datei = tmp_path / "vorschau.dsn"
    datei.write_text(f"host=127.0.0.1 port=1 connect_timeout=1 dbname=abrechnung user=niemand password={GEHEIM}",
                     encoding="utf-8")
    pools = _Pools()
    monkeypatch.setattr(uvicorn, "run", _Gestartet())
    monkeypatch.setattr(vorschau, "ConnectionPool", pools)
    monkeypatch.setattr(vorschau, "VERBINDEN_SEKUNDEN", 3.0)
    assert vorschau.main(["--dsn-datei", str(datei)]) == 2
    aus, fehler = capsys.readouterr()
    assert "Keine Verbindung" in fehler and "--dsn-datei" in fehler
    for verraten in (GEHEIM, "127.0.0.1", "niemand", str(datei)):
        assert verraten not in aus + fehler + caplog.text
    assert not [s for s in caplog.records if s.name.startswith("psycopg")]
    assert len(pools.pools) == 1 and pools.pools[0].closed
    assert logging.getLogger("psycopg.pool").propagate is True       # danach wie vorher


# --- Zurueckziehen, Berichtigen, Annehmen nach Ablauf, Pakete (Plan-Entscheidungen 1 bis 3) -----

def test_angebotsseite_bietet_ausgeblendete_pakete_nicht_an():
    """Die Seite schickt beim Anlegen die Zeilen, nicht `paket_id`; die 409 des Dienstes fuer ein
    ausgeblendetes Paket greift dort also nicht. Darum steht es gar nicht erst zur Wahl."""
    angebot = (WEB / "angebot.js").read_text(encoding="utf-8")
    assert "pakete = preisliste.pakete.filter((p) => !p.ausgeblendet);" in angebot


def test_ablauf_satz_des_dienstes_passt_zur_seite():
    """Meldet erst der Dienst den Ablauf (Berichtigen nach angenommen), liest die Seite das Datum aus
    seinem Satz. Der Satz kommt aus speicher.py; aendert er sich, faellt das hier auf."""
    a = A("abgelehnt", z("beratung", 100, 12000), grund="zu teuer", bis=date(2026, 11, 25))
    with pytest.raises(Gesperrt) as fehler:
        berichtigtes_angebot(a, "angenommen", "doch zugesagt", T)
    angebot = (WEB / "angebot.js").read_text(encoding="utf-8")
    muster = re.search(r"const ABGELAUFEN_SEIT = /(.+)/;", angebot)
    assert muster
    treffer = re.match(muster.group(1), str(fehler.value))
    assert treffer and treffer.group(1) == "26.11.2026"


BASIS = "http://abrechnung.test"


class _Tab:
    """Ein Tab im echten Browser gegen eine frische Vorschau. Jede Anfrage geht ueber `page.route` an
    die App (kein Port); was nicht GET ist, steht mit Rumpf und Status in `anfragen`, der Pfad jedes GET
    in `gelesen`. Rueckfragen (`window.confirm`) beantwortet der Tab der Reihe nach aus `antworten`
    (ohne Antwort: Abbrechen) und merkt sich ihren Text in `dialoge`. `mensch` schreibt am Browser
    vorbei vor. `quellen` sind die Zugaenge der Vorschau zu pm-claw und Sales (ohne: nicht eingerichtet),
    `auftraege` ihr Anschluss an Auftraege (ohne: nicht eingerichtet)."""

    def __init__(self, browser: Any, sicht: str, quellen: Quellen | None = None,
                 auftraege: AuftraegeAttrappe | None = None) -> None:
        app = vorschau_app(T, quellen=quellen, auftraege=auftraege)
        self.mensch = TestClient(app)
        self._client = TestClient(app, cookies={"sicht": sicht})
        self.anfragen: list[tuple[str, str, object, int]] = []
        self.gelesen: list[str] = []
        self.dialoge: list[str] = []
        self.antworten: list[bool] = []
        self.fehler: list[str] = []
        self.page = browser.new_page()
        self.page.route(BASIS + "/**", self._weiter)
        self.page.on("dialog", self._dialog)
        self.page.on("pageerror", lambda e: self.fehler.append(str(e)))
        self.page.on("console", self._konsole)

    def _weiter(self, route: Any) -> None:
        r = route.request
        teil = urlsplit(r.url)
        rumpf = r.post_data_buffer
        kopf = {k: v for k, v in r.headers.items() if k.lower() in ("accept", "content-type")}
        antwort = self._client.request(r.method, teil.path + ("?" + teil.query if teil.query else ""),
                                       content=rumpf, headers=kopf, follow_redirects=False)
        if r.method != "GET":
            self.anfragen.append((r.method, teil.path, json.loads(rumpf) if rumpf else None, antwort.status_code))
        else:
            self.gelesen.append(teil.path)
        route.fulfill(status=antwort.status_code, headers=dict(antwort.headers), body=antwort.content)

    def _dialog(self, dialog: Any) -> None:
        self.dialoge.append(dialog.message)
        if self.antworten and self.antworten.pop(0):
            dialog.accept()
        else:
            dialog.dismiss()

    def _konsole(self, nachricht: Any) -> None:
        # Eine 4xx-Antwort meldet Chromium als „Failed to load resource“; das ist gewollt.
        if nachricht.type == "error" and "Failed to load resource" not in nachricht.text:
            self.fehler.append(nachricht.text)

    def ids(self) -> dict[str, str]:
        return {a["nummer"]: a["id"] for a in self.mensch.get("/v1/angebote").json() if a["nummer"]}

    def oeffnen(self, pfad: str) -> None:
        self.page.goto(BASIS + pfad)
        self.page.wait_for_selector("#inhalt:not([hidden]), #meldung:not([hidden])")

    def angebot(self, nummer: str) -> None:
        self.oeffnen("/angebot?id=" + self.ids()[nummer])

    def knopf(self, name: str) -> Any:
        return self.page.get_by_role("button", name=name, exact=True)

    def stand(self) -> str:
        return self.page.inner_text("#stand").strip()

    def warten_auf_meldung(self, text: str) -> None:
        # Ueber einen Selektor, nicht `wait_for_function`: Das liefe ueber eval, und das sperrt die CSP.
        self.page.locator("#meldung").filter(has_text=text).wait_for()

    def warten_bis(self, bedingung: Callable[[], bool]) -> None:
        """Rueckfragen kommen erst nach einer Antwort des Dienstes; so lange laeuft die Seite weiter."""
        for _ in range(100):
            if bedingung():
                return
            self.page.wait_for_timeout(50)
        raise AssertionError("Die Seite kam nicht dorthin.")


@pytest.fixture(scope="module")
def browser() -> Iterator[Any]:
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except sync_api.Error as fehler:                 # Chromium fehlt: `playwright install chromium`
            pytest.skip(f"Kein Chromium für Playwright: {type(fehler).__name__}")
        yield b
        b.close()


def _tab(browser: Any, sicht: str, quellen: Quellen | None = None,
         auftraege: AuftraegeAttrappe | None = None) -> Iterator[_Tab]:
    t = _Tab(browser, sicht, quellen, auftraege)
    yield t
    t.page.close()
    assert not t.fehler, t.fehler                       # auch kein Verstoss gegen die CSP


@pytest.fixture
def tab(browser: Any) -> Iterator[_Tab]:
    yield from _tab(browser, "mensch")


@pytest.fixture
def agent_tab(browser: Any) -> Iterator[_Tab]:
    yield from _tab(browser, "agent")


def _quellen_attrappen(firma: str | None = "Probe GmbH", k3_status: str = "beantwortet") -> Quellen:
    """pm-claw (hinter einem echten `PmLeser`) und Sales als Attrappen mit erfundenen Werten: der
    Kontakt `KONTAKT` heisst Erika Probe, K3 ist die Rechnungsadresse des Projekts."""
    felder = [feld("K1", "Name", "Erika Probe"), feld("K2", "Firma", firma or "", "beantwortet" if firma else "offen"),
              feld("K3", "Rechnungsadresse", "Probeweg 1\n00000 Probeort", k3_status),
              feld("K4", "Steuernummer", "", "offen")]
    pm = PmAttrappe(antworten={"projekt_lesen": projekt_antwort(), "steckbrief_lesen": steckbrief_antwort(),
                               "feld_lesen": {"felder": felder}})
    sales = SalesAttrappe(kontakte={KONTAKT: {"name": "Erika Probe", "firma": firma,
                                              "mail": "erika@probe.example.invalid", "bereiche": ["web"],
                                              "stufe": "won"}})
    return Quellen(pm=PmLeser(PM_URL, PM_TOKEN, transport=pm.transport), sales=sales)


@pytest.fixture
def tab_mit_quellen(browser: Any) -> Iterator[_Tab]:
    yield from _tab(browser, "mensch", _quellen_attrappen())


def _tag(iso: str, tage: int = 0) -> str:
    """Ein reiner Tag, um `tage` verschoben, in deutscher Schreibweise."""
    tag = date.fromisoformat(iso) + timedelta(days=tage)
    return f"{tag.day:02d}.{tag.month:02d}.{tag.year:04d}"


def _ablauf_frage(gueltig_bis: str) -> str:
    return f"Dieses Angebot ist seit dem {_tag(gueltig_bis, 1)} abgelaufen. Trotzdem als angenommen eintragen?"


def test_browser_gesendetes_zurueckziehen_fragt_nach_dem_grund(tab):
    """AN-2026-0001 ist angenommen; berichtigt nach gesendet ist es ein offenes, gueltiges Angebot."""
    nr = "AN-2026-0001"
    kennung = tab.ids()[nr]
    tab.mensch.post(f"/v1/angebote/{kennung}/berichtigen", json={"stand": "gesendet", "grund": "Versehen"})
    tab.angebot(nr)
    assert tab.stand() == "Gesendet"
    assert tab.knopf("Zurückziehen").is_visible() and tab.knopf("Berichtigen").count() == 0

    tab.knopf("Zurückziehen").click()                    # ohne Grund: Meldung, keine Rueckfrage
    tab.warten_auf_meldung("Bitte den Grund des Rückzugs angeben.")
    assert tab.dialoge == [] and tab.anfragen == []

    tab.page.get_by_label("Grund des Rückzugs").fill("Kunde hat per Mail abgesagt")
    tab.knopf("Zurückziehen").click()                    # Abbrechen schickt nichts
    assert len(tab.dialoge) == 1 and nr in tab.dialoge[0] and tab.anfragen == []

    tab.antworten = [True]
    tab.knopf("Zurückziehen").click()
    tab.warten_auf_meldung("Zurückgezogen.")
    assert tab.anfragen == [("POST", f"/v1/angebote/{kennung}/zurueckziehen",
                             {"grund": "Kunde hat per Mail abgesagt"}, 200)]
    assert tab.stand() == "Zurückgezogen"
    angaben = tab.page.inner_text("#angaben")
    assert "Grund des Rückzugs" in angaben and "Kunde hat per Mail abgesagt" in angaben
    assert "Zurückgezogen am" in angaben and "05.12.2026" in angaben
    for name in ("Zurückziehen", "Angenommen", "Abgelehnt", "Berichtigen"):
        assert tab.knopf(name).count() == 0, name


def test_browser_abgelaufenes_annehmen_nur_nach_ja(tab):
    nr = "AN-2026-0002"
    kennung = tab.ids()[nr]
    frage = _ablauf_frage(tab.mensch.get(f"/v1/angebote/{kennung}").json()["gueltig_bis"])
    tab.angebot(nr)
    assert tab.stand() == "Abgelaufen"
    assert tab.knopf("Zurückziehen").is_visible()        # auch abgelaufen laesst es sich zurueckziehen

    tab.knopf("Angenommen").click()                      # Abbrechen schickt nichts
    assert tab.dialoge == [frage] and tab.anfragen == []
    assert tab.stand() == "Abgelaufen"

    tab.antworten = [True]
    tab.knopf("Angenommen").click()
    tab.warten_auf_meldung("Als angenommen festgehalten")
    assert tab.dialoge == [frage, frage]                 # genau eine Rueckfrage je Klick
    assert tab.anfragen == [("POST", f"/v1/angebote/{kennung}/entscheidung",
                             {"stand": "angenommen", "grund": "", "ablauf_bestaetigt": True}, 200)]
    assert tab.stand() == "Angenommen"
    eintrag = tab.mensch.get("/v1/verlauf").json()[0]
    assert eintrag["art"] == "angebot_entschieden" and eintrag["neu"].startswith("angenommen nach Ablauf")


def test_browser_entschiedenes_berichtigen_mit_wahl_und_grund(tab):
    nr = "AN-2026-0003"                                  # abgelehnt, noch gueltig
    kennung = tab.ids()[nr]
    tab.angebot(nr)
    assert tab.stand() == "Abgelehnt"
    assert tab.knopf("Berichtigen").is_visible() and tab.knopf("Zurückziehen").count() == 0
    wahl = tab.page.get_by_label("Neuer Stand")
    assert wahl.locator("option").all_inner_texts() == ["Angenommen", "Gesendet (Entscheidung aufheben)"]

    tab.knopf("Berichtigen").click()                     # ohne Grund: Meldung, nichts geschickt
    tab.warten_auf_meldung("Bitte den Grund der Berichtigung angeben.")
    assert tab.dialoge == [] and tab.anfragen == []

    wahl.select_option("angenommen")
    tab.page.get_by_label("Grund der Berichtigung").fill("Kunde hat doch zugesagt")
    tab.knopf("Berichtigen").click()                     # Abbrechen schickt nichts
    assert len(tab.dialoge) == 1 and "„Abgelehnt“" in tab.dialoge[0] and "„Angenommen“" in tab.dialoge[0]
    assert tab.anfragen == []

    tab.antworten = [True]
    tab.knopf("Berichtigen").click()
    tab.warten_auf_meldung("Berichtigt")
    assert tab.anfragen == [("POST", f"/v1/angebote/{kennung}/berichtigen",
                             {"stand": "angenommen", "grund": "Kunde hat doch zugesagt",
                              "ablauf_bestaetigt": False}, 200)]
    assert tab.stand() == "Angenommen"
    angaben = tab.page.inner_text("#angaben")
    assert "Grund der Berichtigung" in angaben and "Kunde hat doch zugesagt" in angaben
    assert tab.page.get_by_label("Neuer Stand").locator("option").all_inner_texts() == [
        "Abgelehnt", "Gesendet (Entscheidung aufheben)"]


def test_browser_berichtigen_nach_angenommen_fragt_nach_dem_ablauf(tab):
    """Ob ein entschiedenes Angebot abgelaufen ist, weiss nur der Dienst (sein Tag): Er sperrt mit 409,
    ohne etwas zu schreiben; die Seite fragt dann wie beim Annehmen und schickt erst nach Ja
    `ablauf_bestaetigt: true`. Abbrechen schickt nichts weiter."""
    nr = "AN-2026-0002"
    kennung = tab.ids()[nr]
    frage = _ablauf_frage(tab.mensch.get(f"/v1/angebote/{kennung}").json()["gueltig_bis"])
    tab.mensch.post(f"/v1/angebote/{kennung}/entscheidung", json={"stand": "abgelehnt", "grund": "zu spät"})
    vorher = tab.mensch.get("/v1/verlauf").json()
    tab.angebot(nr)
    tab.page.get_by_label("Neuer Stand").select_option("angenommen")
    tab.page.get_by_label("Grund der Berichtigung").fill("Kunde hat doch zugesagt")
    weg = f"/v1/angebote/{kennung}/berichtigen"
    rumpf = {"stand": "angenommen", "grund": "Kunde hat doch zugesagt"}

    tab.antworten = [True, False]                        # Berichtigen ja, nach Ablauf nein
    tab.knopf("Berichtigen").click()
    tab.warten_bis(lambda: len(tab.dialoge) == 2)
    assert tab.dialoge[1] == frage
    assert tab.anfragen == [("POST", weg, {**rumpf, "ablauf_bestaetigt": False}, 409)]
    assert tab.mensch.get("/v1/verlauf").json() == vorher
    assert tab.stand() == "Abgelehnt"
    tab.warten_auf_meldung("Nichts geändert.")

    tab.antworten = [True, True]
    tab.knopf("Berichtigen").click()
    tab.warten_auf_meldung("Berichtigt")
    assert tab.dialoge[2:] == [tab.dialoge[0], frage]
    assert tab.anfragen[1:] == [("POST", weg, {**rumpf, "ablauf_bestaetigt": False}, 409),
                                ("POST", weg, {**rumpf, "ablauf_bestaetigt": True}, 200)]
    assert tab.stand() == "Angenommen"


def test_browser_agent_sieht_keine_dieser_schaltflaechen(agent_tab):
    for nr in ("AN-2026-0001", "AN-2026-0002", "AN-2026-0003"):
        agent_tab.angebot(nr)
        assert agent_tab.page.inner_text("#titel") == "Angebot " + nr
        for name in ("Zurückziehen", "Berichtigen", "Angenommen", "Abgelehnt"):
            assert agent_tab.knopf(name).count() == 0, (nr, name)
        assert agent_tab.page.get_by_label("Neuer Stand").count() == 0
    assert agent_tab.dialoge == [] and agent_tab.anfragen == []


def test_browser_menge_wie_im_druck(tab):
    """Paket Einstieg: Einrichtung einmal, Betrieb drei Monate; dazu ein Angebot mit zwei Einrichtungen."""
    kunde = tab.mensch.get("/v1/kunden").json()[0]
    neu = tab.mensch.post("/v1/angebote", json={"kunde_id": kunde["id"], "zeilen": [
        {"schluessel": "einrichtung", "menge_hundertstel": 200}]}).json()
    tab.mensch.post(f"/v1/angebote/{neu['id']}/senden", json={"version": neu["version"],
                                                              "kunde_version": kunde["version"]})
    tab.angebot("AN-2026-0002")
    assert tab.page.locator("#zeilen td:nth-child(2)").all_inner_texts() == ["einmalig", "3 Monat(e)"]
    tab.oeffnen("/angebot?id=" + neu["id"])
    assert tab.page.locator("#zeilen td:nth-child(2)").all_inner_texts() == ["2 ×"]


def test_browser_ausgeblendetes_paket_steht_nicht_zur_wahl(tab):
    alt = tab.mensch.get("/v1/preisliste").json()["pakete"][0]
    tab.mensch.post("/v1/pakete", json={"name": "Einstieg neu", "zeilen": alt["zeilen"]})
    tab.mensch.post(f"/v1/pakete/{alt['id']}/ausblenden", json={})
    tab.oeffnen("/angebot")
    assert tab.page.locator("#neu-paket option").all_inner_texts() == ["Einstieg neu"]


def test_browser_startseite_mit_rueckzug_berichtigung_ersetzen_ausblenden_und_pflegen(tab):
    ids = tab.ids()
    m = tab.mensch
    m.post(f"/v1/angebote/{ids['AN-2026-0002']}/zurueckziehen", json={"grund": "Kunde hat abgesagt"})
    m.post(f"/v1/angebote/{ids['AN-2026-0003']}/berichtigen", json={"stand": "gesendet", "grund": "Versehen"})
    m.post(f"/v1/angebote/{ids['AN-2026-0001']}/berichtigen", json={"stand": "abgelehnt", "grund": "storniert"})
    positionen = [{"schluessel": p.schluessel, "name": p.name, "einheit": p.einheit, "preis_cent": p.preis_cent,
                   "text": p.text} for p in POSITIONEN]
    kommend = m.post("/v1/preisliste/fassungen", json={"gueltig_ab": "2027-01-01", "positionen": positionen})
    ersetzt = m.post("/v1/preisliste/fassungen", json={"gueltig_ab": "2027-02-01", "positionen": positionen,
                                                       "ersetzt": kommend.json()["id"]})
    paket = m.get("/v1/preisliste").json()["pakete"][0]
    ausgeblendet = m.post(f"/v1/pakete/{paket['id']}/ausblenden", json={})
    assert (kommend.status_code, ersetzt.status_code, ausgeblendet.status_code) == (201, 201, 200)

    tab.oeffnen("/")
    assert re.search(r"AN-2026-0002\t[^\n]*\tZurückgezogen", tab.page.inner_text("#angebote"))
    verlauf = tab.page.inner_text("#verlauf")
    for satz in ("hat AN-2026-0002 zurückgezogen (Grund: Kunde hat abgesagt)",
                 "hat die Entscheidung zu AN-2026-0003 berichtigt: Abgelehnt → Entscheidung aufgehoben "
                 "(Grund: Versehen)",
                 "hat die Entscheidung zu AN-2026-0001 berichtigt: Angenommen → Abgelehnt (Grund: storniert)",
                 "hat die kommende Fassung ab 01.01.2027 durch eine ab 01.02.2027 ersetzt",
                 "hat das Paket „Einstieg“ ausgeblendet"):
        assert satz in verlauf, (satz, verlauf)
    for roh in ("angebot_", "fassung_", "paket_"):
        assert roh not in verlauf, roh
    assert "Einstieg" in tab.page.inner_text("#pakete") and "ausgeblendet" in tab.page.inner_text("#pakete")
    assert tab.page.get_by_role("link", name="Pflegen", exact=True).get_attribute("href") == "/pflege"


def test_browser_startseite_nennt_annehmen_nach_ablauf(tab):
    kennung = tab.ids()["AN-2026-0002"]
    bis = tab.mensch.get(f"/v1/angebote/{kennung}").json()["gueltig_bis"]
    tab.mensch.post(f"/v1/angebote/{kennung}/entscheidung",
                    json={"stand": "angenommen", "grund": "", "ablauf_bestaetigt": True})
    tab.mensch.post(f"/v1/angebote/{kennung}/berichtigen", json={"stand": "abgelehnt", "grund": "Versehen"})
    tab.mensch.post(f"/v1/angebote/{kennung}/berichtigen",
                    json={"stand": "angenommen", "grund": "doch zugesagt", "ablauf_bestaetigt": True})
    tab.oeffnen("/")
    verlauf = tab.page.inner_text("#verlauf")
    assert f"hat AN-2026-0002 nach Ablauf als angenommen festgehalten (gültig bis {_tag(bis)})" in verlauf
    # Die Staende stehen auch beim Berichtigen so, wie die Seite sie sonst nennt, nie roh.
    assert ("hat die Entscheidung zu AN-2026-0002 berichtigt: Abgelehnt → Angenommen nach Ablauf "
            f"(gültig bis {_tag(bis)}) (Grund: doch zugesagt)") in verlauf
    assert "hat die Entscheidung zu AN-2026-0002 berichtigt: Angenommen → Abgelehnt (Grund: Versehen)" in verlauf


def test_browser_agent_sieht_den_link_pflegen(agent_tab):
    agent_tab.oeffnen("/")
    assert agent_tab.page.get_by_role("link", name="Pflegen", exact=True).get_attribute("href") == "/pflege"


# --- Pflegeseite (Aufgabe 5, Plan-Entscheidung 10) ------------------------------------------------

def test_pflegeseite_nennt_den_satz_fuer_den_agenten_und_die_rueckfrage_beim_ersetzen():
    seite = (WEB / "pflege.html").read_text(encoding="utf-8")
    skript = (WEB / "pflege.js").read_text(encoding="utf-8")
    assert "Pflegen dürfen nur Menschen." in seite
    assert ('"Die kommende Fassung ab " + datum(' in skript
            and '" wird verworfen und durch diese ersetzt. Fortfahren?"' in skript)
    # Ausblenden und Ersetzen fragen nach; Anlegen und Aendern nicht.
    assert skript.count("window.confirm(") == 2
    # Kein Preis geht als Kommazahl durch den Browser: Euro werden als Text zu ganzen Cent.
    assert "parseFloat" not in skript and "Number(" not in skript and "* 100)" not in skript


def _feldfehler(bereich: Any) -> list[str]:
    return bereich.locator(".feldfehler:not([hidden])").all_inner_texts()


def _zeile(tab: _Tab, bereich: str, text: str) -> Any:
    return tab.page.locator(f"#{bereich} tr, #{bereich} li").filter(has_text=text)


def _positionen() -> list[dict[str, object]]:
    return [{"schluessel": p.schluessel, "name": p.name, "einheit": p.einheit, "preis_cent": p.preis_cent,
             "text": p.text} for p in POSITIONEN]


def test_browser_pflege_kunden_anlegen_und_aendern(tab):
    tab.oeffnen("/pflege")
    assert tab.page.locator("#nur-lesen").is_hidden()
    kunden = tab.page.inner_text("#kunden")
    assert "Beispiel GmbH" in kunden and "Muster & Söhne" in kunden and "Musterweg 1" in kunden

    tab.knopf("Neuer Kunde").click()
    formular = tab.page.locator("#kunde-formular")
    formular.get_by_role("button", name="Kunde anlegen", exact=True).click()    # ohne Namen: Fehler am Feld
    assert _feldfehler(formular) == ["Bitte ausfüllen."] and tab.anfragen == []
    assert "falsch" in (tab.page.get_by_label("Rechnungsname", exact=True).get_attribute("class") or "")

    tab.page.get_by_label("Rechnungsname", exact=True).fill("Neu AG")
    tab.page.get_by_label("Anschrift", exact=True).fill("Weg 3\n00000 Ort")
    tab.page.get_by_label("Mail", exact=True).fill("post@example.org")
    tab.page.get_by_label("Kontakt", exact=True).fill("kontakt-7")
    formular.get_by_role("button", name="Kunde anlegen", exact=True).click()
    tab.warten_auf_meldung("Kunde angelegt.")
    assert tab.anfragen == [("POST", "/v1/kunden", {"rechnungsname": "Neu AG", "anschrift": "Weg 3\n00000 Ort",
                                                    "mail": "post@example.org", "kontakt_ref": "kontakt-7",
                                                    "steuernummer": ""}, 201)]
    assert "Neu AG" in tab.page.inner_text("#kunden") and "kontakt-7" in tab.page.inner_text("#kunden")
    assert tab.page.locator("#kunde-formular").count() == 0

    gmbh = next(k for k in tab.mensch.get("/v1/kunden").json() if k["rechnungsname"] == "Beispiel GmbH")
    _zeile(tab, "kunden", "Beispiel GmbH").get_by_role("button", name="Ändern", exact=True).click()
    assert tab.page.get_by_label("Rechnungsname", exact=True).input_value() == "Beispiel GmbH"
    assert tab.page.get_by_label("Anschrift", exact=True).input_value() == gmbh["anschrift"]
    assert tab.page.get_by_label("Kontakt", exact=True).count() == 0    # der Kontakt aendert sich hier nicht
    tab.page.get_by_label("Mail", exact=True).fill("rechnung@example.org")
    tab.page.locator("#kunde-formular").get_by_role("button", name="Speichern", exact=True).click()
    tab.warten_auf_meldung("Kunde gespeichert.")
    assert tab.anfragen[1:] == [("PUT", f"/v1/kunden/{gmbh['id']}",
                                 {"version": gmbh["version"], "rechnungsname": "Beispiel GmbH",
                                  "anschrift": gmbh["anschrift"], "mail": "rechnung@example.org",
                                  "steuernummer": gmbh["steuernummer"]}, 200)]
    assert "rechnung@example.org" in tab.page.inner_text("#kunden")


def test_browser_pflege_kunde_inzwischen_geaendert_zeigt_den_satz(tab):
    gmbh = next(k for k in tab.mensch.get("/v1/kunden").json() if k["rechnungsname"] == "Beispiel GmbH")
    tab.oeffnen("/pflege")
    _zeile(tab, "kunden", "Beispiel GmbH").get_by_role("button", name="Ändern", exact=True).click()
    andere = tab.mensch.put(f"/v1/kunden/{gmbh['id']}", json={
        "version": gmbh["version"], "rechnungsname": "Beispiel GmbH", "anschrift": gmbh["anschrift"],
        "mail": "a@example.org"})
    assert andere.status_code == 200
    tab.page.get_by_label("Mail", exact=True).fill("b@example.org")
    tab.page.locator("#kunde-formular").get_by_role("button", name="Speichern", exact=True).click()
    tab.warten_auf_meldung("Der Kunde wurde inzwischen geändert. Bitte neu laden.")
    assert tab.anfragen == [("PUT", f"/v1/kunden/{gmbh['id']}",
                             {"version": gmbh["version"], "rechnungsname": "Beispiel GmbH",
                              "anschrift": gmbh["anschrift"], "mail": "b@example.org",
                              "steuernummer": gmbh["steuernummer"]}, 409)]
    assert tab.page.get_by_label("Mail", exact=True).input_value() == "b@example.org"    # nichts verloren


def test_browser_pflege_pakete_anlegen_und_ausblenden(tab):
    tab.oeffnen("/pflege")
    einstieg = _zeile(tab, "pakete", "Einstieg")
    assert "1 × Einrichtung, 3 × Betrieb" in einstieg.inner_text()
    assert "zum Listenpreis 1.350,00 €" in einstieg.inner_text()

    tab.knopf("Neues Paket").click()
    formular = tab.page.locator("#paket-formular")
    assert formular.get_by_label("Leistung in Zeile 1").locator("option").all_inner_texts() == [
        "Erstgespräch", "Beratung", "Einrichtung", "Betrieb"]
    formular.get_by_label("Name des Pakets").fill("Start")
    formular.get_by_label("Leistung in Zeile 1").select_option("beratung")
    formular.get_by_label("Menge in Zeile 1").fill("2,5")
    formular.get_by_role("button", name="Zeile hinzufügen").click()
    formular.get_by_label("Leistung in Zeile 2").select_option("einrichtung")
    formular.get_by_label("Menge in Zeile 2").fill("0")
    formular.get_by_role("button", name="Zeile hinzufügen").click()
    formular.get_by_role("button", name="Zeile 3 entfernen").click()
    assert formular.get_by_label("Leistung in Zeile 3").count() == 0

    formular.get_by_role("button", name="Paket anlegen", exact=True).click()      # Menge 0: Fehler am Feld
    assert _feldfehler(formular) == ["Bitte eine Menge über 0 angeben, etwa 1 oder 1,5."] and tab.anfragen == []
    formular.get_by_label("Menge in Zeile 2").fill("1")
    assert "Summe zum Listenpreis 1.200,00 €" in formular.inner_text()
    formular.get_by_role("button", name="Paket anlegen", exact=True).click()
    tab.warten_auf_meldung("Paket angelegt.")
    assert tab.anfragen == [("POST", "/v1/pakete", {"name": "Start", "zeilen": [
        {"schluessel": "beratung", "menge_hundertstel": 250}, {"schluessel": "einrichtung", "menge_hundertstel": 100}]},
        201)]
    assert "2,5 × Beratung, 1 × Einrichtung" in _zeile(tab, "pakete", "Start").inner_text()

    kennung = next(p["id"] for p in tab.mensch.get("/v1/preisliste").json()["pakete"] if p["name"] == "Einstieg")
    _zeile(tab, "pakete", "Einstieg").get_by_role("button", name="Ausblenden").click()    # Abbrechen schickt nichts
    assert len(tab.dialoge) == 1 and "„Einstieg“" in tab.dialoge[0] and len(tab.anfragen) == 1
    tab.antworten = [True]
    _zeile(tab, "pakete", "Einstieg").get_by_role("button", name="Ausblenden").click()
    tab.warten_auf_meldung("Paket ausgeblendet.")
    assert tab.anfragen[1:] == [("POST", f"/v1/pakete/{kennung}/ausblenden", {}, 200)]
    einstieg = _zeile(tab, "pakete", "Einstieg")
    assert "ausgeblendet" in einstieg.locator(".marke").all_inner_texts()
    assert einstieg.get_by_role("button", name="Ausblenden").count() == 0
    assert _zeile(tab, "pakete", "Start").get_by_role("button", name="Ausblenden").count() == 1


def test_browser_pflege_neue_fassung_vorgefuellt_mit_euro_in_cent(tab):              # Review Focus 5
    tab.oeffnen("/pflege")
    geltend = tab.page.inner_text("#fassung-geltend")
    assert "01.01.2026" in geltend and "Beratung" in geltend and "120,00 €" in geltend
    tab.knopf("Neue Fassung").click()
    formular = tab.page.locator("#fassung-formular")
    werte = [[formular.get_by_label(f"{feld} in Zeile {n}").input_value() for feld in
              ("Schlüssel", "Name", "Einheit", "Preis")] for n in range(1, 5)]
    assert werte == [["erstgespraech", "Erstgespräch", "einmalig", "0,00"],
                     ["beratung", "Beratung", "stunde", "120,00"],
                     ["einrichtung", "Einrichtung", "einmalig", "900,00"], ["betrieb", "Betrieb", "monat", "150,00"]]
    assert formular.get_by_label("Text in Zeile 2").input_value() == POSITIONEN[1].text
    assert formular.get_by_label("Gültig ab").input_value() == ""

    formular.get_by_role("button", name="Zeile 1 entfernen").click()           # Erstgespraech faellt weg
    formular.get_by_role("button", name="Zeile hinzufügen").click()
    formular.get_by_label("Schlüssel in Zeile 4").fill("workshop")
    formular.get_by_label("Name in Zeile 4").fill("Workshop")
    formular.get_by_label("Einheit in Zeile 4").select_option("einmalig")
    formular.get_by_label("Preis in Zeile 4").fill("1.234,50")
    formular.get_by_label("Text in Zeile 4").fill("Ein Tag gemeinsam.")
    formular.get_by_label("Preis in Zeile 1").fill("1234,5")
    formular.get_by_label("Preis in Zeile 3").fill("1234")

    formular.get_by_role("button", name="Fassung anlegen", exact=True).click()      # ohne Tag: Fehler am Feld
    assert _feldfehler(formular) == ["Bitte den Tag angeben, ab dem die Fassung gilt."] and tab.anfragen == []
    formular.get_by_label("Gültig ab").fill("2027-01-01")
    formular.get_by_role("button", name="Fassung anlegen", exact=True).click()
    tab.warten_auf_meldung("Fassung angelegt.")
    [(methode, weg, rumpf, status)] = tab.anfragen
    assert (methode, weg, status) == ("POST", "/v1/preisliste/fassungen", 201)
    assert rumpf == {"gueltig_ab": "2027-01-01", "positionen": [
        {"schluessel": "beratung", "name": "Beratung", "einheit": "stunde", "preis_cent": 123450,
         "text": POSITIONEN[1].text},
        {"schluessel": "einrichtung", "name": "Einrichtung", "einheit": "einmalig", "preis_cent": 90000,
         "text": POSITIONEN[2].text},
        {"schluessel": "betrieb", "name": "Betrieb", "einheit": "monat", "preis_cent": 123400,
         "text": POSITIONEN[3].text},
        {"schluessel": "workshop", "name": "Workshop", "einheit": "einmalig", "preis_cent": 123450,
         "text": "Ein Tag gemeinsam."}]}
    kommende = tab.page.inner_text("#fassung-kommende")
    assert "01.01.2027" in kommende and "Workshop" in kommende and "1.234,50 €" in kommende
    assert tab.page.locator("#fassung-kommende").get_by_role("button", name="Ersetzen").count() == 1


@pytest.mark.parametrize("wert", ["12,345", "-1", "zwölf", "12a", "1,2,3", ""])
def test_browser_pflege_falscher_betrag_wird_vor_dem_senden_abgewiesen(tab, wert):    # Review Focus 5
    tab.oeffnen("/pflege")
    tab.knopf("Neue Fassung").click()
    formular = tab.page.locator("#fassung-formular")
    formular.get_by_label("Gültig ab").fill("2027-01-01")
    formular.get_by_label("Preis in Zeile 2").fill(wert)
    formular.get_by_role("button", name="Fassung anlegen", exact=True).click()
    assert _feldfehler(formular) == [
        "Bitte einen Betrag in Euro angeben, etwa 1.234,50 (höchstens zwei Stellen nach dem Komma, nicht negativ)."]
    assert "falsch" in (formular.get_by_label("Preis in Zeile 2").get_attribute("class") or "")
    assert tab.anfragen == []
    formular.get_by_label("Preis in Zeile 2").fill("120")                       # berichtigt: geht hinaus
    formular.get_by_role("button", name="Fassung anlegen", exact=True).click()
    tab.warten_auf_meldung("Fassung angelegt.")
    assert [a[2]["positionen"][1]["preis_cent"] for a in tab.anfragen] == [12000]


def test_browser_pflege_falscher_und_doppelter_schluessel_und_leerer_name_am_feld(tab):
    tab.oeffnen("/pflege")
    tab.knopf("Neue Fassung").click()
    formular = tab.page.locator("#fassung-formular")
    formular.get_by_label("Gültig ab").fill("2027-01-01")
    formular.get_by_label("Schlüssel in Zeile 1").fill("Erst Gespräch")
    formular.get_by_label("Schlüssel in Zeile 3").fill("beratung")
    formular.get_by_label("Name in Zeile 4").fill("  ")
    formular.get_by_role("button", name="Fassung anlegen", exact=True).click()
    assert _feldfehler(formular) == [
        "Nur Kleinbuchstaben, Ziffern und _, vorne ein Buchstabe, 2 bis 31 Zeichen.",
        "Dieser Schlüssel kommt schon vor.", "Bitte ausfüllen."]
    assert tab.anfragen == []


def test_browser_pflege_neue_fassung_fruehestens_ab_heute(tab):
    """Das Feld fuer den Tag beginnt beim heutigen deutschen Geschaeftstag (Uhr des Browsers), beim
    Anlegen wie beim Ersetzen; ein frueherer Tag wird vor dem Senden am Feld abgewiesen. Der Kern
    bleibt, wie er ist: Die Datei des Betreibers darf weiter zurueckdatieren."""
    heute = geschaeftstag(datetime.now(timezone.utc))
    tab.mensch.post("/v1/preisliste/fassungen", json={"gueltig_ab": "2027-01-01", "positionen": _positionen()[1:]})
    tab.oeffnen("/pflege")
    tab.knopf("Neue Fassung").click()
    formular = tab.page.locator("#fassung-formular")
    assert formular.get_by_label("Gültig ab").get_attribute("min") == heute.isoformat()
    formular.get_by_label("Gültig ab").fill((heute - timedelta(days=1)).isoformat())
    formular.get_by_role("button", name="Fassung anlegen", exact=True).click()
    assert _feldfehler(formular) == ["Eine neue Fassung gilt frühestens ab heute."] and tab.anfragen == []
    formular.get_by_role("button", name="Abbrechen").click()
    tab.page.locator("#fassung-kommende").get_by_role("button", name="Ersetzen").click()
    assert tab.page.locator("#fassung-formular").get_by_label("Gültig ab").get_attribute("min") == heute.isoformat()


def test_browser_pflege_kommende_fassung_ersetzen_fragt_nach(tab):
    kommend = tab.mensch.post("/v1/preisliste/fassungen", json={"gueltig_ab": "2027-01-01",
                                                                "positionen": _positionen()[1:]}).json()
    tab.oeffnen("/pflege")
    assert "Ab 01.01.2027" in tab.page.inner_text("#fassung-kommende")
    tab.page.locator("#fassung-kommende").get_by_role("button", name="Ersetzen").click()
    formular = tab.page.locator("#fassung-formular")
    assert formular.get_by_label("Gültig ab").input_value() == "2027-01-01"
    assert formular.get_by_label("Schlüssel in Zeile 1").input_value() == "beratung"
    assert formular.get_by_label("Schlüssel in Zeile 4").count() == 0           # wie die kommende, nicht die geltende
    formular.get_by_label("Gültig ab").fill("2027-02-01")
    formular.get_by_label("Preis in Zeile 1").fill("130")

    frage = "Die kommende Fassung ab 01.01.2027 wird verworfen und durch diese ersetzt. Fortfahren?"
    formular.get_by_role("button", name="Fassung ersetzen", exact=True).click()   # Abbrechen schickt nichts
    assert tab.dialoge == [frage] and tab.anfragen == []
    tab.antworten = [True]
    formular.get_by_role("button", name="Fassung ersetzen", exact=True).click()
    tab.warten_auf_meldung("Fassung ersetzt.")
    [(methode, weg, rumpf, status)] = tab.anfragen
    assert (methode, weg, status) == ("POST", "/v1/preisliste/fassungen", 201)
    assert rumpf["ersetzt"] == kommend["id"] and rumpf["gueltig_ab"] == "2027-02-01"
    assert rumpf["positionen"][0]["preis_cent"] == 13000 and len(rumpf["positionen"]) == 3
    assert tab.dialoge == [frage, frage]
    kommende = tab.page.inner_text("#fassung-kommende")
    assert "01.02.2027" in kommende and "01.01.2027" not in kommende
    verworfene = tab.page.inner_text("#fassung-verworfene")
    assert "01.01.2027" in verworfene and "verworfen am 05.12.2026 10:00" in verworfene


def test_browser_pflege_ohne_kommende_und_verworfene(tab):
    tab.oeffnen("/pflege")
    assert tab.knopf("Ersetzen").count() == 0
    assert "Keine kommende Fassung." in tab.page.inner_text("#fassung-kommende")
    assert "Keine verworfene Fassung." in tab.page.inner_text("#fassung-verworfene")


def test_browser_pflege_agent_liest_nur(agent_tab):
    agent_tab.mensch.post("/v1/preisliste/fassungen", json={"gueltig_ab": "2027-01-01", "positionen": _positionen()})
    agent_tab.oeffnen("/pflege")
    assert agent_tab.page.inner_text("#nur-lesen") == "Pflegen dürfen nur Menschen."
    assert agent_tab.page.locator("#nur-lesen").is_visible()
    assert "Beispiel GmbH" in agent_tab.page.inner_text("#kunden")
    assert "Einstieg" in agent_tab.page.inner_text("#pakete")
    assert "Beratung" in agent_tab.page.inner_text("#fassung-geltend")
    assert "01.01.2027" in agent_tab.page.inner_text("#fassung-kommende")
    assert agent_tab.page.locator("#inhalt button, #inhalt input, #inhalt select, #inhalt textarea").count() == 0
    assert agent_tab.dialoge == [] and agent_tab.anfragen == []


@pytest.mark.parametrize("schema", ["light", "dark"])
@pytest.mark.parametrize("pfad", ["/", "/angebot", "/pflege"])
def test_browser_seite_hat_einen_eigenen_undurchsichtigen_hintergrund(tab, pfad, schema):
    """Die App zeigt die Seite in einer eigenen Ansicht, die ohne Hintergrund der Seite durchsichtig ist:
    Dann scheint die 3D-Welt der App durch. Der Browser malt sonst von sich aus Weiß, darum fiel das hier
    nicht auf. Gemessen wird am Wurzel-Element, in hellem und dunklem Farbschema."""
    tab.page.emulate_media(color_scheme=schema)
    tab.oeffnen(pfad)
    farbe = tab.page.locator("html").evaluate("e => getComputedStyle(e).backgroundColor")
    werte = [float(x) for x in re.findall(r"[\d.]+", farbe)]
    assert farbe.startswith("rgb") and (len(werte) == 3 or werte[3] == 1), farbe


# --- Teil A: Angebot an ein Projekt, Empfaenger, Vertrag, Steuernummer (Aufgabe 5) ----------------

PROJEKT = "probe-projekt"
ZEILE = [{"schluessel": "beratung", "menge_hundertstel": 100}]


def _versteckt(ort: Any) -> None:
    """Genau ein Feld, und das ist verborgen (`is_hidden` allein gilt auch fuer ein fehlendes)."""
    assert ort.count() == 1 and ort.is_hidden()


def _projekt_entwurf(m: TestClient, kontakt_ref: str = "kontakt-9") -> dict[str, Any]:
    r = m.post("/v1/angebote", json={"projekt_ref": PROJEKT, "kontakt_ref": kontakt_ref, "zeilen": ZEILE})
    assert r.status_code == 201, r.text
    return r.json()


def _projekt_gesendet(m: TestClient) -> dict[str, Any]:
    neu = _projekt_entwurf(m)
    r = m.post(f"/v1/angebote/{neu['id']}/senden", json={"version": neu["version"], "empfaenger_name": "Probe GmbH",
                                                         "empfaenger_anschrift": "Probeweg 1\n00000 Probeort"})
    assert r.status_code == 200, r.text
    return r.json()


def test_keine_seite_bietet_vertrag_unterschrieben_an():                          # Entscheidung 8
    """Den Klick „Vertrag unterschrieben“ gibt es nur in Sales (Teil D); die Seiten rufen den Weg nie."""
    for name in ("abrechnung.js", "angebot.js", "pflege.js", "abrechnung.html", "angebot.html", "pflege.html"):
        quelle = (WEB / name).read_text(encoding="utf-8")
        assert "Vertrag unterschrieben" not in quelle and "unterschreiben" not in quelle, name
        assert not re.search(r'"/vertrag|/v1/vertraege', quelle), name


def test_satz_zum_vertrag_ist_der_des_dienstes():
    """Die Seite nennt bei einem Angebot mit Vertrag denselben Satz, mit dem der Dienst das Berichtigen sperrt."""
    angebot = (WEB / "angebot.js").read_text(encoding="utf-8")
    satz = re.search(r'const VERTRAG_SPERRT = "([^"]+)";', angebot)
    assert satz and satz.group(1) == VERTRAG_SPERRT


def test_browser_angebot_fuer_ein_projekt_anlegen_und_in_der_liste(tab):
    tab.oeffnen("/angebot")
    _versteckt(tab.page.get_by_label("Projekt", exact=True))
    tab.page.get_by_label("Angebot", exact=True).select_option(label="für ein Projekt")
    _versteckt(tab.page.get_by_label("Kunde", exact=True))
    tab.page.get_by_label("Projekt", exact=True).fill(PROJEKT)
    tab.page.get_by_label("Sales-Kontakt", exact=True).fill("kontakt-9")
    tab.knopf("Zeile hinzufügen").click()
    tab.knopf("Speichern").click()
    tab.warten_auf_meldung("Gespeichert.")
    [(methode, weg, rumpf, status)] = tab.anfragen
    assert (methode, weg, status) == ("POST", "/v1/angebote", 201)
    assert {k: rumpf[k] for k in ("kunde_id", "projekt_ref", "kontakt_ref")} == {
        "kunde_id": None, "projekt_ref": PROJEKT, "kontakt_ref": "kontakt-9"}
    angaben = tab.page.inner_text("#angaben")
    assert f"Projekt\n{PROJEKT}" in angaben and "Sales-Kontakt\nkontakt-9" in angaben, angaben
    # Nach dem Speichern steht das Formular weiter auf dem Projekt.
    assert tab.page.get_by_label("Angebot", exact=True).input_value() == "projekt"
    assert tab.page.get_by_label("Projekt", exact=True).input_value() == PROJEKT
    assert tab.page.get_by_label("Sales-Kontakt", exact=True).input_value() == "kontakt-9"

    tab.oeffnen("/")
    liste = tab.page.inner_text("#angebote")
    assert re.search(rf"Entwurf\tProjekt {PROJEKT}\t", liste), liste
    assert f"Projekt {PROJEKT}" in tab.page.inner_text("#wartet")


def test_browser_projekt_entwurf_wechselt_zum_kunden(tab):                         # Entscheidung 7
    neu = _projekt_entwurf(tab.mensch)
    kunde = tab.mensch.get("/v1/kunden").json()[0]
    tab.oeffnen("/angebot?id=" + neu["id"])
    tab.page.get_by_label("Angebot", exact=True).select_option(label="für einen Kunden")
    _versteckt(tab.page.get_by_label("Projekt", exact=True))
    _versteckt(tab.page.get_by_label("Sales-Kontakt", exact=True))
    tab.page.get_by_label("Kunde", exact=True).select_option(kunde["id"])
    tab.knopf("Speichern").click()
    tab.warten_auf_meldung("Gespeichert.")
    [(methode, weg, rumpf, status)] = tab.anfragen
    assert (methode, weg, status) == ("PUT", f"/v1/angebote/{neu['id']}", 200)
    assert {k: rumpf[k] for k in ("kunde_id", "projekt_ref", "kontakt_ref")} == {
        "kunde_id": kunde["id"], "projekt_ref": "", "kontakt_ref": ""}
    assert f"Kunde\n{kunde['rechnungsname']}" in tab.page.inner_text("#angaben")


def test_browser_projekt_angebot_senden_fragt_den_empfaenger(tab):                 # Entscheidung 6
    neu = _projekt_entwurf(tab.mensch)
    tab.oeffnen("/angebot?id=" + neu["id"])
    senden = tab.knopf("Senden")
    name = tab.page.get_by_label("Name des Empfängers", exact=True)
    assert senden.is_disabled()
    tab.page.get_by_label("Anschrift des Empfängers", exact=True).fill("Probeweg 1\n00000 Probeort")
    assert senden.is_disabled()
    name.fill("   ")
    assert senden.is_disabled()
    name.fill("Probe GmbH")
    assert senden.is_enabled()

    senden.click()                                       # Abbrechen schickt nichts
    assert len(tab.dialoge) == 1 and "Probe GmbH" in tab.dialoge[0] and tab.anfragen == []
    tab.antworten = [True]
    senden.click()
    tab.warten_auf_meldung("Festgeschrieben als")
    assert tab.anfragen == [("POST", f"/v1/angebote/{neu['id']}/senden",
                             {"version": neu["version"], "empfaenger_name": "Probe GmbH",
                              "empfaenger_anschrift": "Probeweg 1\n00000 Probeort"}, 200)]
    assert tab.stand() == "Gesendet"
    angaben = tab.page.inner_text("#angaben")
    for teil in (f"Projekt\n{PROJEKT}", "Empfänger\nProbe GmbH", "Probeweg 1"):
        assert teil in angaben, (teil, angaben)
    assert tab.page.get_by_label("Name des Empfängers").count() == 0

    tab.oeffnen("/")
    assert re.search(rf"AN-2026-\d+\tProjekt {PROJEKT}\t[^\n]*\tGesendet", tab.page.inner_text("#angebote"))


def test_browser_kunden_angebot_senden_ohne_empfaenger_felder(tab):
    entwurf = next(a for a in tab.mensch.get("/v1/angebote").json() if a["stand"] == "entwurf")
    kunde = next(k for k in tab.mensch.get("/v1/kunden").json() if k["id"] == entwurf["kunde"]["id"])
    tab.oeffnen("/angebot?id=" + entwurf["id"])
    assert tab.page.get_by_label("Name des Empfängers").count() == 0
    assert tab.knopf("Senden").is_enabled()
    tab.antworten = [True]
    tab.knopf("Senden").click()
    tab.warten_auf_meldung("Festgeschrieben als")
    assert kunde["rechnungsname"] in tab.dialoge[0]
    assert tab.anfragen == [("POST", f"/v1/angebote/{entwurf['id']}/senden",
                             {"version": entwurf["version"], "kunde_version": kunde["version"]}, 200)]


# --- Teil B: Empfaenger beim Senden vorausfuellen (Aufgabe 7, Entscheidung 8) ----------------------

VORAUSGEFUELLT = "Vorausgefüllt aus Sales und Aufträge. Bitte prüfen."
QUELLEN_WEGE = {f"/v1/quellen/kontakte/{KONTAKT}", f"/v1/quellen/projekte/{PROJEKT}"}


def _vorausfuellen_hinweis(tab: _Tab, text: str) -> Any:
    """Der ruhige Hinweis unter den Feldern, sobald beide Antworten da sind."""
    hinweis = tab.page.locator("#aktionen p.erklaerung").filter(has_text=text)
    hinweis.wait_for()
    return hinweis


def test_browser_projekt_angebot_senden_ist_vorausgefuellt(tab_mit_quellen):
    tab = tab_mit_quellen
    neu = _projekt_entwurf(tab.mensch, KONTAKT)
    tab.oeffnen("/angebot?id=" + neu["id"])
    hinweis = _vorausfuellen_hinweis(tab, "Bitte prüfen")
    assert hinweis.inner_text() == VORAUSGEFUELLT and hinweis.is_visible()
    assert QUELLEN_WEGE <= set(tab.gelesen), tab.gelesen
    name = tab.page.get_by_label("Name des Empfängers", exact=True)
    anschrift = tab.page.get_by_label("Anschrift des Empfängers", exact=True)
    assert name.input_value() == "Probe GmbH"
    assert anschrift.input_value() == "Erika Probe\nProbeweg 1\n00000 Probeort"
    senden = tab.knopf("Senden")
    assert senden.is_enabled()

    name.fill("Probe GmbH & Co")                         # danach bleibt alles bearbeitbar
    assert tab.anfragen == []
    tab.antworten = [True]
    senden.click()
    tab.warten_auf_meldung("Festgeschrieben als")
    assert "Probe GmbH & Co" in tab.dialoge[0]
    assert tab.anfragen == [("POST", f"/v1/angebote/{neu['id']}/senden",
                             {"version": neu["version"], "empfaenger_name": "Probe GmbH & Co",
                              "empfaenger_anschrift": "Erika Probe\nProbeweg 1\n00000 Probeort"}, 200)]
    assert tab.fehler == []


def test_browser_vorausfuellen_ohne_k3_und_ohne_firma(browser):
    """Ohne Firma ist der Name des Kontakts der Empfaenger und steht nicht noch einmal in der Anschrift;
    K3 im Status `offen` zaehlt nicht."""
    with contextmanager(_tab)(browser, "mensch", _quellen_attrappen(firma=None, k3_status="offen")) as tab:
        neu = _projekt_entwurf(tab.mensch, KONTAKT)
        tab.oeffnen("/angebot?id=" + neu["id"])
        _vorausfuellen_hinweis(tab, "Bitte prüfen")
        assert tab.page.get_by_label("Name des Empfängers", exact=True).input_value() == "Erika Probe"
        assert tab.page.get_by_label("Anschrift des Empfängers", exact=True).input_value() == ""
        assert tab.knopf("Senden").is_enabled()


def test_browser_vorausfuellen_scheitert_leise(tab):
    """Ohne Quellen: beide Wege scheitern (Sales kennt `kontakt-9` nicht, pm-claw ist nicht
    eingerichtet). Die Felder bleiben leer, der Knopf gesperrt, der Hinweis nennt die Saetze des Dienstes."""
    neu = _projekt_entwurf(tab.mensch)
    tab.oeffnen("/angebot?id=" + neu["id"])
    hinweis = _vorausfuellen_hinweis(tab, PM_AUS)
    assert hinweis.inner_text() == "Vorausfüllen nicht möglich: " + KONTAKT_FEHLT + " " + PM_AUS
    assert tab.page.get_by_label("Name des Empfängers", exact=True).input_value() == ""
    assert tab.page.get_by_label("Anschrift des Empfängers", exact=True).input_value() == ""
    assert tab.knopf("Senden").is_disabled()
    assert tab.page.locator("#meldung").is_hidden()      # kein Fehler der Seite, nur der ruhige Hinweis
    assert tab.fehler == []


def test_browser_vorausfuellen_teilweise(browser):
    """Sales antwortet, pm-claw ist nicht eingerichtet: Der Name steht da, die Anschrift bleibt leer, und
    der Hinweis sagt beides, statt den gefuellten Namen mit „nicht möglich“ zu bestreiten."""
    sales = _quellen_attrappen().sales
    with contextmanager(_tab)(browser, "mensch", Quellen(pm=None, sales=sales)) as tab:
        neu = _projekt_entwurf(tab.mensch, KONTAKT)
        tab.oeffnen("/angebot?id=" + neu["id"])
        hinweis = _vorausfuellen_hinweis(tab, PM_AUS)
        assert hinweis.inner_text() == "Teilweise vorausgefüllt, bitte prüfen. Nicht möglich: " + PM_AUS
        assert tab.page.get_by_label("Name des Empfängers", exact=True).input_value() == "Probe GmbH"
        assert tab.page.get_by_label("Anschrift des Empfängers", exact=True).input_value() == "Erika Probe"
        assert tab.knopf("Senden").is_enabled()
        assert tab.page.locator("#meldung").is_hidden()


def test_browser_vorausfuellen_ueberschreibt_keine_eingabe(tab_mit_quellen):
    """Gefuellt wird nur, was leer ist, wenn die Antwort ankommt: Die Antworten halten wir an, bis der
    Mensch den Namen getippt hat."""
    tab = tab_mit_quellen
    neu = _projekt_entwurf(tab.mensch, KONTAKT)
    gehalten: list[Any] = []
    tab.page.route(BASIS + "/v1/quellen/**", lambda route: gehalten.append(route))
    tab.oeffnen("/angebot?id=" + neu["id"])
    tab.warten_bis(lambda: len(gehalten) == 2)
    tab.page.get_by_label("Name des Empfängers", exact=True).fill("Selbst getippt")
    for route in gehalten:
        tab._weiter(route)
    _vorausfuellen_hinweis(tab, "Bitte prüfen")
    assert tab.page.get_by_label("Name des Empfängers", exact=True).input_value() == "Selbst getippt"
    assert tab.page.get_by_label("Anschrift des Empfängers", exact=True).input_value() == (
        "Erika Probe\nProbeweg 1\n00000 Probeort")


def test_browser_kunden_angebot_fragt_keine_quellen(tab_mit_quellen, agent_tab):
    tab = tab_mit_quellen
    entwurf = next(a for a in tab.mensch.get("/v1/angebote").json() if a["stand"] == "entwurf" and a["kunde"])
    tab.oeffnen("/angebot?id=" + entwurf["id"])
    assert tab.knopf("Senden").is_enabled()
    tab.page.wait_for_timeout(300)
    assert not [p for p in tab.gelesen if p.startswith("/v1/quellen/")], tab.gelesen

    # Der Agent darf nicht senden: Auch bei einem eigenen Entwurf an ein Projekt fragt die Seite nichts.
    neu = _projekt_entwurf(agent_tab._client, KONTAKT)
    agent_tab.oeffnen("/angebot?id=" + neu["id"])
    assert agent_tab.knopf("Speichern").is_visible() and agent_tab.knopf("Senden").count() == 0
    agent_tab.page.wait_for_timeout(300)
    assert not [p for p in agent_tab.gelesen if p.startswith("/v1/quellen/")], agent_tab.gelesen


def test_browser_angebot_mit_vertrag_zeigt_vertrag_und_kunden_ohne_berichtigen(tab):
    m = tab.mensch
    projekt = _projekt_gesendet(m)
    assert m.post(f"/v1/angebote/{projekt['id']}/entscheidung",
                  json={"stand": "angenommen", "grund": ""}).status_code == 200
    r = m.post(f"/v1/angebote/{projekt['id']}/vertrag", json={"rechnungsname": "Probe GmbH",
                                                              "anschrift": "Probeweg 1", "mail": "", "steuernummer": ""})
    assert r.status_code in (200, 201), r.text
    kunden_angebot = tab.ids()["AN-2026-0001"]                      # angenommen, an einen Kunden
    assert m.post(f"/v1/angebote/{kunden_angebot}/vertrag", json={}).status_code in (200, 201)
    kunden_name = m.get(f"/v1/angebote/{kunden_angebot}").json()["kunde"]["rechnungsname"]

    for nummer, kunde in ((projekt["nummer"], "Probe GmbH"), ("AN-2026-0001", kunden_name)):
        tab.angebot(nummer)
        assert tab.stand() == "Angenommen"
        assert tab.page.inner_text("#vertrag-marke") == "Vertrag seit 05.12.2026"
        assert f"Kunde\n{kunde}" in tab.page.inner_text("#angaben")
        assert tab.knopf("Berichtigen").count() == 0 and tab.page.get_by_label("Neuer Stand").count() == 0
        assert ("Zu diesem Angebot gibt es einen Vertrag. Es lässt sich nicht mehr ändern."
                in tab.page.inner_text("#aktionen"))
    tab.angebot(projekt["nummer"])
    assert f"Projekt\n{PROJEKT}" in tab.page.inner_text("#angaben")

    tab.angebot("AN-2026-0003")                                     # abgelehnt, ohne Vertrag: wie bisher
    assert tab.page.locator("#vertrag-marke").inner_text() == "" and tab.knopf("Berichtigen").is_visible()

    tab.oeffnen("/")
    liste = tab.page.inner_text("#angebote")
    for nummer, kunde in ((projekt["nummer"], "Probe GmbH"), ("AN-2026-0001", kunden_name)):
        assert re.search(rf"{nummer}\t{re.escape(kunde)}[^\t]*\t[^\n]*\tAngenommen Vertrag seit 05\.12\.2026",
                         liste), (nummer, liste)
    verlauf = tab.page.inner_text("#verlauf")
    assert f"hat den Vertrag zu {projekt['nummer']} festgehalten (Kunde „Probe GmbH“)" in verlauf, verlauf
    assert "vertrag_" not in verlauf
    assert tab.dialoge == [] and tab.anfragen == []


@pytest.mark.parametrize("schema", ["light", "dark"])
def test_browser_keine_seite_hat_einen_knopf_vertrag_unterschrieben(tab, schema):   # Entscheidung 8
    tab.page.emulate_media(color_scheme=schema)
    projekt = _projekt_gesendet(tab.mensch)
    tab.mensch.post(f"/v1/angebote/{projekt['id']}/entscheidung", json={"stand": "angenommen", "grund": ""})
    for pfad in ("/", "/angebot", "/angebot?id=" + projekt["id"], "/angebot?id=" + tab.ids()["AN-2026-0001"],
                 "/pflege"):
        tab.oeffnen(pfad)
        assert tab.page.locator("#inhalt").is_visible(), pfad
        assert tab.page.get_by_role("button", name=re.compile("vertrag|unterschr", re.I)).count() == 0, pfad
        assert tab.page.get_by_role("link", name=re.compile("vertrag|unterschr", re.I)).count() == 0, pfad
    assert tab.anfragen == []


def test_browser_pflege_steuernummer_anlegen_aendern_und_leeren(tab):
    tab.oeffnen("/pflege")
    tab.knopf("Neuer Kunde").click()
    formular = tab.page.locator("#kunde-formular")
    tab.page.get_by_label("Rechnungsname", exact=True).fill("Neu AG")
    tab.page.get_by_label("Steuernummer", exact=True).fill("00/000/00000")
    formular.get_by_role("button", name="Kunde anlegen", exact=True).click()
    tab.warten_auf_meldung("Kunde angelegt.")
    assert tab.anfragen == [("POST", "/v1/kunden", {"rechnungsname": "Neu AG", "anschrift": "", "mail": "",
                                                    "kontakt_ref": "", "steuernummer": "00/000/00000"}, 201)]
    assert "00/000/00000" in _zeile(tab, "kunden", "Neu AG").inner_text()
    assert "STEUERNUMMER" in tab.page.inner_text("#kunden thead").upper()

    neu = next(k for k in tab.mensch.get("/v1/kunden").json() if k["rechnungsname"] == "Neu AG")
    _zeile(tab, "kunden", "Neu AG").get_by_role("button", name="Ändern", exact=True).click()
    assert tab.page.get_by_label("Steuernummer", exact=True).input_value() == "00/000/00000"
    tab.page.get_by_label("Steuernummer", exact=True).fill("11/111/11111")
    tab.page.locator("#kunde-formular").get_by_role("button", name="Speichern", exact=True).click()
    tab.warten_auf_meldung("Kunde gespeichert.")
    assert tab.anfragen[1:] == [("PUT", f"/v1/kunden/{neu['id']}", {
        "version": neu["version"], "rechnungsname": "Neu AG", "anschrift": "", "mail": "",
        "steuernummer": "11/111/11111"}, 200)]
    assert "11/111/11111" in _zeile(tab, "kunden", "Neu AG").inner_text()

    _zeile(tab, "kunden", "Neu AG").get_by_role("button", name="Ändern", exact=True).click()
    tab.page.get_by_label("Steuernummer", exact=True).fill("")
    tab.page.locator("#kunde-formular").get_by_role("button", name="Speichern", exact=True).click()
    tab.warten_auf_meldung("Kunde gespeichert.")
    assert tab.anfragen[2][2]["steuernummer"] == "" and tab.anfragen[2][3] == 200
    assert "11/111/11111" not in tab.page.inner_text("#kunden")
    assert next(k for k in tab.mensch.get("/v1/kunden").json() if k["id"] == neu["id"])["steuernummer"] == ""


def test_browser_pflege_agent_sieht_die_steuernummer(agent_tab):
    kunde = agent_tab.mensch.get("/v1/kunden").json()[0]
    r = agent_tab.mensch.put(f"/v1/kunden/{kunde['id']}", json={
        "version": kunde["version"], "rechnungsname": kunde["rechnungsname"], "anschrift": kunde["anschrift"],
        "mail": kunde["mail"], "steuernummer": "00/000/00000"})
    assert r.status_code == 200, r.text
    agent_tab.oeffnen("/pflege")
    assert "00/000/00000" in _zeile(agent_tab, "kunden", kunde["rechnungsname"]).inner_text()
    assert agent_tab.page.get_by_label("Steuernummer").count() == 0


# --- Teil D: Weitergabe an Auftraege offen, abgelehnt, nachholen (Aufgabe 8) ------------------------

from spaces.abrechnung.auftraege import AuftraegeAndereNummer, AuftraegeNichtErreichbar  # noqa: E402
from spaces.abrechnung.dienst import WEITERGABE_NICHT_ERREICHT  # noqa: E402

ABGELEHNT_MARKE = "Weitergabe abgelehnt – bitte von Hand klären"
PM_ANDERE_NUMMER = ("Projekt 'probe-projekt' hat schon den Vertrag zu Angebot AN-2026-0001. Ein anderes Angebot "
                    "meldet die Abrechnung hier nicht. Nichts geändert.")


def test_startseite_nennt_die_weitergabe():
    start = (WEB / "abrechnung.js").read_text(encoding="utf-8")
    for teil in ('"weitergabe_offen"', '"weitergabe_abgelehnt"', '"Weitergabe nachholen"',
                 'case "vertrag_weitergegeben"', 'case "vertrag_weitergabe_abgelehnt"', 'darf("weitergabe_nachholen")',
                 '"Weitergabe an Aufträge offen"', '"' + ABGELEHNT_MARKE + '"'):
        assert teil in start, teil
    # Der Knopf ruft genau den Weg des Dienstes, mit POST und dem leeren Objekt als Rumpf.
    weg = re.findall(r'function weitergabeWeg\((\w+)\) \{\n\s+return "(/v1/[a-z]+/)" \+ '
                     r'encodeURIComponent\((\w+)\);', start)
    assert weg == [("vertragId", "/v1/weitergabe/", "vertragId")], weg
    assert re.findall(r'ruf\("([A-Z]+)", weitergabeWeg\(\w+\), (\{\})\)', start) == [("POST", "{}")]
    assert start.count("weitergabeWeg(") == 2
    wege = {(m, r.path) for r in vorschau_app(T).routes if isinstance(r, APIRoute) for m in r.methods}
    assert ("POST", "/v1/weitergabe/{vertrag_id}") in wege
    assert not [w for w in wege if w[1].startswith("/v1/vertraege/")], wege
    angebot = (WEB / "angebot.js").read_text(encoding="utf-8")
    assert '"Weitergabe offen"' in angebot and '"' + ABGELEHNT_MARKE + '"' in angebot


def _projekt_mit_vertrag(m: TestClient) -> tuple[dict[str, Any], dict[str, Any]]:
    """Ein Angebot an das Projekt mit Vertrag, eingetragen ueber den Weg der Abrechnung (er versucht die
    Weitergabe nicht): Sie steht offen."""
    projekt = _projekt_gesendet(m)
    assert m.post(f"/v1/angebote/{projekt['id']}/entscheidung", json={"stand": "angenommen", "grund": ""}).status_code \
        == 200
    r = m.post(f"/v1/angebote/{projekt['id']}/vertrag", json={"rechnungsname": "Probe GmbH"})
    assert r.status_code == 200, r.text
    assert r.json()["vertrag"]["weitergabe"] == "offen"
    return projekt, r.json()["vertrag"]


def _wartet_eintrag(tab: _Tab, text: str) -> Any:
    return tab.page.locator("#wartet li").filter(has_text=text)


def test_browser_weitergabe_nachholen(browser):
    att = AuftraegeAttrappe(fehler=AuftraegeNichtErreichbar())
    with contextmanager(_tab)(browser, "mensch", None, att) as tab:
        projekt, vertrag = _projekt_mit_vertrag(tab.mensch)
        tab.oeffnen("/")
        eintrag = _wartet_eintrag(tab, "Weitergabe an Aufträge offen")
        assert eintrag.count() == 1
        text = eintrag.inner_text()
        assert "Vertrag seit 05.12.2026, Weitergabe an Aufträge offen" in text and projekt["nummer"] in text, text
        knopf = eintrag.get_by_role("button", name="Weitergabe nachholen", exact=True)

        # Auftraege nicht erreichbar: der Satz des Dienstes, der Eintrag bleibt.
        knopf.click()
        tab.warten_auf_meldung(WEITERGABE_NICHT_ERREICHT)
        assert tab.page.inner_text("#meldung") == WEITERGABE_NICHT_ERREICHT
        assert tab.anfragen == [("POST", f"/v1/weitergabe/{vertrag['id']}", {}, 503)]
        assert eintrag.count() == 1 and knopf.is_enabled()

        # Erreichbar: Die Seite laedt neu, der Eintrag ist weg, der Verlauf nennt die Weitergabe.
        att.fehler = None
        knopf.click()
        tab.warten_bis(lambda: _wartet_eintrag(tab, "Weitergabe an Aufträge offen").count() == 0)
        assert tab.anfragen[1:] == [("POST", f"/v1/weitergabe/{vertrag['id']}", {}, 200)]
        assert tab.page.locator("#meldung").is_hidden()
        tab.page.locator("#verlauf").filter(has_text="an Aufträge gemeldet").wait_for()
        verlauf = tab.page.inner_text("#verlauf")
        assert (f"hat den Vertrag zu {projekt['nummer']} an Aufträge gemeldet (Projekt „{PROJEKT}“)"
                in verlauf), verlauf
        assert "vertrag_" not in verlauf
        assert att.meldungen == [(PROJEKT, projekt["nummer"])] * 2
        assert tab.dialoge == []


def test_browser_agent_sieht_die_offene_weitergabe_ohne_knopf(browser):
    att = AuftraegeAttrappe()
    with contextmanager(_tab)(browser, "agent", None, att) as tab:
        projekt, _ = _projekt_mit_vertrag(tab.mensch)
        tab.oeffnen("/")
        eintrag = _wartet_eintrag(tab, "Weitergabe an Aufträge offen")
        assert eintrag.count() == 1 and projekt["nummer"] in eintrag.inner_text()
        assert tab.page.get_by_role("button", name="Weitergabe nachholen").count() == 0
        assert tab.anfragen == [] and att.meldungen == []


def test_browser_wartet_unbekannte_art_ohne_vertrag(tab):
    """Eine Art, die die Seite noch nicht kennt, steht mit ihrem Namen da. Hat sie keinen `vertrag`, bleibt
    die Startseite trotzdem stehen (die Seite liest `vertrag` erst bei den Arten der Weitergabe)."""
    def wartet(route: Any) -> None:
        liste = tab._client.get("/v1/wartet").json()
        liste.append({"art": "kuenftige_art", "angebot": liste[0]["angebot"]})
        route.fulfill(status=200, content_type="application/json", body=json.dumps(liste))

    tab.page.route(BASIS + "/v1/wartet", wartet)
    tab.oeffnen("/")
    assert tab.page.locator("#inhalt").is_visible() and tab.page.locator("#meldung").is_hidden()
    assert _wartet_eintrag(tab, "kuenftige_art").count() == 1
    assert _wartet_eintrag(tab, "Entwurf wartet aufs Senden").count() >= 1


def test_browser_wartet_weitergabe_abgelehnt(browser):
    att = AuftraegeAttrappe(fehler=AuftraegeAndereNummer(PM_ANDERE_NUMMER))
    with contextmanager(_tab)(browser, "mensch", None, att) as tab:
        projekt, vertrag = _projekt_mit_vertrag(tab.mensch)
        r = tab.mensch.post(f"/v1/weitergabe/{vertrag['id']}", json={})
        assert r.status_code == 409, r.text
        tab.oeffnen("/")
        eintrag = _wartet_eintrag(tab, ABGELEHNT_MARKE)
        assert eintrag.count() == 1
        text = eintrag.inner_text()
        assert f"Vertrag seit 05.12.2026: {ABGELEHNT_MARKE}" in text and projekt["nummer"] in text, text
        assert PM_ANDERE_NUMMER in text, text
        assert _wartet_eintrag(tab, "Weitergabe an Aufträge offen").count() == 0
        assert tab.page.get_by_role("button", name="Weitergabe nachholen").count() == 0
        verlauf = tab.page.inner_text("#verlauf")
        assert (f"Aufträge hat die Weitergabe des Vertrags zu {projekt['nummer']} abgelehnt (Projekt „{PROJEKT}“)"
                in verlauf), verlauf
        assert tab.anfragen == []


def test_browser_wartet_zeigt_den_grund_nur_als_text(browser):
    """Der Grund kommt von pm-claw: Er steht als Text da, auch wenn er wie HTML aussieht."""
    grund = "<b>fett</b> <img src=x> Nichts geändert."
    att = AuftraegeAttrappe(fehler=AuftraegeAndereNummer(grund))
    with contextmanager(_tab)(browser, "mensch", None, att) as tab:
        _, vertrag = _projekt_mit_vertrag(tab.mensch)
        assert tab.mensch.post(f"/v1/weitergabe/{vertrag['id']}", json={}).status_code == 409
        tab.oeffnen("/")
        assert grund in _wartet_eintrag(tab, ABGELEHNT_MARKE).inner_text()
        assert tab.page.locator("#wartet b, #wartet img").count() == 0


def test_browser_angebotsseite_weitergabe_offen(browser):
    att = AuftraegeAttrappe(fehler=AuftraegeAndereNummer(PM_ANDERE_NUMMER))
    with contextmanager(_tab)(browser, "mensch", None, att) as tab:
        projekt, vertrag = _projekt_mit_vertrag(tab.mensch)
        tab.angebot(projekt["nummer"])
        assert tab.page.inner_text("#vertrag-marke") == "Vertrag seit 05.12.2026"
        assert tab.page.inner_text("#weitergabe-marke") == "Weitergabe offen"

        assert tab.mensch.post(f"/v1/weitergabe/{vertrag['id']}", json={}).status_code == 409
        tab.angebot(projekt["nummer"])
        assert tab.page.inner_text("#vertrag-marke") == "Vertrag seit 05.12.2026"
        assert tab.page.inner_text("#weitergabe-marke") == ABGELEHNT_MARKE

        # Zu einem Kunden gibt es nichts weiterzugeben: keine Marke; ohne Vertrag ebenso.
        kunden_angebot = tab.ids()["AN-2026-0001"]
        assert tab.mensch.post(f"/v1/angebote/{kunden_angebot}/vertrag", json={}).status_code == 200
        for nummer in ("AN-2026-0001", "AN-2026-0003"):
            tab.angebot(nummer)
            assert tab.page.inner_text("#weitergabe-marke") == "", nummer
        assert tab.anfragen == []


def test_browser_angebotsseite_ohne_marke_nach_der_weitergabe(browser):
    att = AuftraegeAttrappe()
    with contextmanager(_tab)(browser, "mensch", None, att) as tab:
        projekt, vertrag = _projekt_mit_vertrag(tab.mensch)
        assert tab.mensch.post(f"/v1/weitergabe/{vertrag['id']}", json={}).status_code == 200
        tab.angebot(projekt["nummer"])
        assert tab.page.inner_text("#vertrag-marke") == "Vertrag seit 05.12.2026"
        assert tab.page.inner_text("#weitergabe-marke") == ""
