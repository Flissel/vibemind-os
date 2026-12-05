"""Tests der zwei Seiten und der Vorschau: Auslieferung, Sicherheits-Koepfe, Umschalter, Start
der Vorschau mit und ohne Datenbank (mit: Art `pg`, braucht ABRECHNUNG_TEST_DSN, tests/pg.py)."""
from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest
import uvicorn
from fastapi import FastAPI, Request
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict
from psycopg_pool import ConnectionPool

from spaces.abrechnung import dienst
from spaces.abrechnung.beispiel import beispiel
from spaces.abrechnung.dienst import Angemeldet, NichtAngemeldet, app_bauen
from spaces.abrechnung.modell import Urheber
from spaces.abrechnung.tests import vorschau
from spaces.abrechnung.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)
from spaces.abrechnung.tests.vorschau import vorschau_app

WEB = Path(__file__).resolve().parents[1] / "web"
T = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)
CSP_BRIEF = "default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'"
CSP_SEITE = CSP_BRIEF + "; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"


# --- aus dem Brief ---------------------------------------------------------------------------

def test_seiten_setzen_daten_nur_als_text():                                    # Review Focus 1
    for datei in ("abrechnung.js", "angebot.js"):
        quelle = (WEB / datei).read_text(encoding="utf-8")
        assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(", quelle), datei


def test_seiten_laden_nichts_von_aussen():
    for datei in ("abrechnung.html", "angebot.html", "stil.css"):
        assert not re.search(r"https?://|//cdn|@import", (WEB / datei).read_text(encoding="utf-8")), datei


def test_auslieferung_nur_der_fuenf_dateien_mit_csp():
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
])
def test_seiten_und_dateien_mit_art_und_nosniff(pfad, art):
    r = TestClient(vorschau_app(T)).get(pfad)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith(art)
    assert r.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("pfad", ["/", "/angebot", "/angebot?id=gibtsnicht"])
def test_seiten_tragen_die_csp(pfad):
    assert TestClient(vorschau_app(T)).get(pfad).headers["content-security-policy"] == CSP_SEITE


def test_seiten_sind_ohne_anmeldung_leere_huellen():
    """Die Huellen tragen keine Daten; ohne gueltige Sicht gibt es sie trotzdem, /v1 aber nicht."""
    c = TestClient(vorschau_app(T))
    c.cookies.set("sicht", "chef")
    assert c.get("/").text == (WEB / "abrechnung.html").read_text(encoding="utf-8")
    assert c.get("/angebot?id=x").text == (WEB / "angebot.html").read_text(encoding="utf-8")
    assert c.get("/v1/angebote").status_code == 401


@pytest.mark.parametrize("pfad", ["/web/dienst.py", "/web/..%2Fdienst.py", "/web/", "/web/STIL.CSS",
                                  "/web/stil.css.bak", "/angebot/x"])
def test_nur_die_fuenf_dateien(pfad):
    r = TestClient(vorschau_app(T)).get(pfad)
    assert r.status_code == 404
    assert r.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("name", ["abrechnung.html", "angebot.html"])
def test_seiten_ohne_eingebettetes_skript_oder_stil(name):
    text = (WEB / name).read_text(encoding="utf-8")
    assert re.findall(r"<script[^>]*>", text) == [f'<script src="/web/{name.replace(".html", ".js")}">']
    assert "<style" not in text and " style=" not in text and not re.search(r"\son\w+=", text)
    assert '<link rel="stylesheet" href="/web/stil.css">' in text


@pytest.mark.parametrize("name", ["abrechnung.js", "angebot.js", "stil.css"])
def test_skripte_und_stil_ohne_fremd_quellen_und_ohne_speicher(name):
    text = (WEB / name).read_text(encoding="utf-8")
    for verboten in ("http://", "https://", "//cdn", "@import", "localStorage", "sessionStorage", "document.cookie",
                     "parseFloat", "Number.parseFloat"):
        assert verboten not in text, (name, verboten)


def test_jede_kennung_im_skript_gibt_es_auf_der_seite():
    for name in ("abrechnung", "angebot"):
        seite = (WEB / f"{name}.html").read_text(encoding="utf-8")
        skript = (WEB / f"{name}.js").read_text(encoding="utf-8")
        vorhanden = set(re.findall(r'id="([\w-]+)"', seite))
        benutzt = set(re.findall(r'\$\("([\w-]+)"\)', skript))
        assert benutzt and benutzt <= vorhanden, (name, benutzt - vorhanden)


def test_jeder_weg_im_skript_ist_ein_weg_des_dienstes():
    app = vorschau_app(T)
    wege = {re.sub(r"\{\w+\}", "", r.path) for r in app.routes if isinstance(r, APIRoute)}
    skript = (WEB / "abrechnung.js").read_text(encoding="utf-8") + (WEB / "angebot.js").read_text(encoding="utf-8")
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
    assert {"/senden", "/druck", "/verwerfen", "/entscheidung"} <= endungen
    assert {"/v1/angebote/{angebot_id}" + e for e in endungen | {""}} <= pfade


def _wege_ausserhalb_v1(app) -> set[tuple[str, str]]:
    return {(m, r.path) for r in app.routes for m in getattr(r, "methods", None) or {"?"}
            if not getattr(r, "path", "").startswith("/v1")}


def test_ausserhalb_von_v1_gibt_es_nur_die_seiten():
    app = app_bauen(beispiel(T), _niemand, vorschau.AUSSTELLER, uhr=lambda: T)
    assert _wege_ausserhalb_v1(app) == {("GET", "/"), ("GET", "/angebot"), ("GET", "/web/{name}"), ("GET", "/gesund")}
    assert _wege_ausserhalb_v1(vorschau_app(T)) == {("GET", "/"), ("GET", "/angebot"), ("GET", "/web/{name}"),
                                                    ("GET", "/gesund"), ("GET", "/sicht"), ("GET", "/sicht/{art}")}


_GEMEINSAM = re.compile(r"// --- gemeinsam: Anfang.*?// --- gemeinsam: Ende ---", re.S)
_HILFEN = ("const $ =", "const EINHEIT =", "const JE =", "function el(", "function euro(", "function mengeText(",
           "function datum(", "function zeitpunkt(", "async function ruf(", "async function sichtZeigen(")


def test_gemeinsame_hilfen_sind_in_beiden_skripten_wortgleich():
    bloecke = []
    for name in ("abrechnung.js", "angebot.js"):
        quelle = (WEB / name).read_text(encoding="utf-8")
        gefunden = _GEMEINSAM.findall(quelle)
        assert len(gefunden) == 1, name
        rest = _GEMEINSAM.sub("", quelle)
        assert not [h for h in _HILFEN if h in rest], name          # keine zweite Schreibweise daneben
        bloecke.append(gefunden[0])
    assert bloecke[0] == bloecke[1]
    assert all(h in bloecke[0] for h in _HILFEN)


def test_es_bleibt_bei_genau_fuenf_dateien():
    assert sorted(p.name for p in WEB.iterdir()) == sorted(dienst._DATEIEN)
    assert len(dienst._DATEIEN) == 5


@pytest.mark.parametrize("weiter", ["/angebot", "/angebot?id=" + "0123456789abcdef" * 2])
def test_umschalter_fuehrt_zurueck_auf_die_angebotsseite(weiter):
    r = TestClient(vorschau_app(T)).get("/sicht/agent", params={"weiter": weiter}, follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (303, weiter)


@pytest.mark.parametrize("weiter", ["//example.org", "https://example.org/", "/v1/angebote", "/", "",
                                    "/angebot?id=" + "0123456789ABCDEF" * 2, "/angebot?id=" + "0" * 31,
                                    "/angebot?id=" + "0" * 32 + "\n", "/angebot?id=" + "0" * 32 + "&x=1",
                                    "/\\example.org", "/angebot/../v1/ich"])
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
    # Senden, Verwerfen und Entscheiden (eine Rueckfrage fuer Annehmen wie Ablehnen) fragen nach.
    assert angebot.count("window.confirm(") == 3
    assert "Diese Entscheidung lässt sich danach nicht mehr ändern." in angebot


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
    # Bei 409 laedt die Seite neu, und zwar beim Speichern wie beim Senden.
    assert angebot.count("fehler.status === 409") == 2 and angebot.count("await neuLaden()") == 2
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


@pytest.mark.parametrize("name", ["abrechnung.js", "angebot.js", "abrechnung.html", "angebot.html"])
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

_SEITEN = ["/", "/angebot", "/angebot?id=x", "/web/abrechnung.html", "/web/angebot.js", "/web/stil.css"]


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
    for pfad in ("/", "/angebot"):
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
    """Statt uvicorn.run: merkt sich Host und Port und fragt die App einmal nach ihren Angeboten
    und ob es den Umschalter gibt."""

    def __init__(self) -> None:
        self.laeufe: list[tuple[str, int, list[dict[str, object]], bool]] = []

    def __call__(self, app: FastAPI, **werte: object) -> None:
        c = TestClient(app)
        umschalter = c.get("/sicht").status_code == 200
        self.laeufe.append((str(werte["host"]), int(str(werte["port"])), c.get("/v1/angebote").json(), umschalter))


def _ohne_pool(*werte: object, **benannt: object) -> None:
    raise AssertionError("Die Vorschau hat einen Pool gebaut.")


def test_vorschau_ohne_dsn_datei_wie_bisher(monkeypatch, capsys):
    gestartet = _Gestartet()
    monkeypatch.setattr(uvicorn, "run", gestartet)
    monkeypatch.setattr(vorschau, "ConnectionPool", _ohne_pool)
    assert vorschau.main([]) == 0
    [(host, port, angebote, umschalter)] = gestartet.laeufe
    assert (host, port, len(angebote), umschalter) == ("127.0.0.1", 8174, 4, True)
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
    assert len(erster[2]) == 4 and zweiter[2] == erster[2]          # einmal gefuellt, dann behalten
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
