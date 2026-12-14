"""Tests fuer den Dienst mit dem echten Zutritt: Ablehnungen, Grenze des Rumpfs, `/gesund`, Seiten nur mit
Anmeldung und der Start (`dienst.main`). Muster: spaces/abrechnung/tests/test_dienst.py.

Der Einlass fragt nie das Netz (hilfen.Holen); `main` bekommt einen ersetzten Pool und Server, es wird nichts
verbunden und kein Port geoeffnet."""
from __future__ import annotations

import json
import logging
import runpy
import sys
import warnings
from pathlib import Path

import anyio
import pytest

with warnings.catch_warnings():
    # Neuere Starlette-Fassungen als die in requirements.txt gepinnte melden das beim Import.
    warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient` is deprecated")
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

from spaces.portfolio import dienst
from spaces.portfolio.abo_pruefer import AboPruefer
from spaces.portfolio.auskunft import AboAuskunft
from spaces.portfolio.dienst import KEIN_ZUGANG, NICHT_ANGEMELDET, NICHT_PRUEFBAR, RUMPF_MAX, app_bauen
from spaces.portfolio.gespraech import AboFuehrer
from spaces.portfolio.pg_speicher import PgSpeicher
from spaces.portfolio.plan import AboPlaner
from spaces.portfolio.tests.hilfen import ORG, T, Holen, auskunft, einlass_fuer, firma
from spaces.portfolio.zutritt import SCHLUESSEL_OHNE_ZUGANG, wer_bauen

MITGLIED = "mitglied-wert"          # Ida mit Bereich portfolio
NEU = "neu-wert"                    # eine neue Person mit Bereich portfolio
OHNE = "ohne-bereich-wert"          # Ida ohne Bereich portfolio
PROGRAMM = "vmk_programm-wert"      # ein Programm-Schluessel mit Bereich portfolio
REALM = 'Bearer realm="portfolio"'
SEITEN = ("/", "/projekt", "/eingang", "/rangfolge", "/hinweise", "/fragen", "/verwaltung", "/web/stil.css",
          "/web/gemeinsam.js", "/web/portfolio.html", "/web/vm-chat.js")


def _holen() -> Holen:
    return Holen({MITGLIED: auskunft(kennung="ida"), NEU: auskunft(kennung="neu"),
                  OHNE: auskunft(kennung="ida", bereiche=("marketing",)),
                  PROGRAMM: auskunft(art="key", kennung="9f8e7d6c"),
                  "unbekannt-wert": (401, b"")})


@pytest.fixture
def s():
    return firma()


def echte_app(s, holen: Holen | None = None, **mehr) -> FastAPI:
    return app_bauen(s, wer_bauen(einlass_fuer(holen or _holen()), ORG, s), uhr=lambda: T, **mehr)


def mit_wert(app: FastAPI, wert: str) -> TestClient:
    return TestClient(app, headers={"authorization": f"Bearer {wert}"})


# --- Ablehnungen ------------------------------------------------------------------------------
def test_401_403_503_mit_kopf_und_festem_text(s):
    app = echte_app(s)
    ohne = TestClient(app).get("/v1/ich")
    assert (ohne.status_code, ohne.json(), ohne.headers["www-authenticate"]) == (401, {"fehler": NICHT_ANGEMELDET},
                                                                                REALM)
    kein = mit_wert(app, OHNE).get("/v1/ich")
    assert (kein.status_code, kein.json()) == (403, {"fehler": KEIN_ZUGANG})
    unbekannt = mit_wert(app, "unbekannt-wert").get("/v1/ich")
    assert (unbekannt.status_code, unbekannt.headers["www-authenticate"]) == (401, REALM)
    stumm = mit_wert(app, "anderer-wert").get("/v1/ich")      # danach haelt der Einlass kurz inne (Ausfall)
    assert (stumm.status_code, stumm.json()) == (503, {"fehler": NICHT_PRUEFBAR})
    assert "www-authenticate" not in kein.headers and "www-authenticate" not in stumm.headers


def test_nicht_angemeldet_traegt_den_kopf_auch_ohne_einlass(s):
    def keiner(request):
        raise dienst.NichtAngemeldet()
    r = TestClient(app_bauen(s, keiner)).get("/v1/abteilungen")
    assert (r.status_code, r.json(), r.headers["www-authenticate"]) == (401, {"fehler": NICHT_ANGEMELDET}, REALM)


def test_mitglied_kommt_hinein_und_eine_neue_person_wartet(s):
    app = echte_app(s)
    assert mit_wert(app, MITGLIED).get("/v1/ich").json()["mitglied"]["name"] == "Ida"
    assert mit_wert(app, MITGLIED).get("/v1/abteilungen").status_code == 200
    assert mit_wert(app, NEU).get("/v1/ich").json() == {"eingeordnet": False, "anwaerter": False,
                                                           "eingerichtet": True}
    assert mit_wert(app, NEU).post("/v1/ich/melden", json={"name": "Ole"}).status_code == 201
    assert [a.kennung for a in s.anwaerter(ORG)] == ["member:neu"]


def test_programm_schluessel_bekommt_auf_jedem_weg_403(s):
    app = echte_app(s, seiten_offen=False)
    for weg in ("/v1/ich", "/v1/abteilungen", "/v1/rangfolge", "/"):
        r = mit_wert(app, PROGRAMM).get(weg)
        assert (r.status_code, r.json()) == (403, {"fehler": SCHLUESSEL_OHNE_ZUGANG}), weg
    r = mit_wert(app, PROGRAMM).post("/v1/ich/melden", json={"name": "Programm"})
    assert r.status_code == 403 and s.anwaerter(ORG) == []


@pytest.mark.parametrize("wert", ["geheim\rwert-1234", "geheim wert-1234", "geheim" + "x" * 9000,
                                  "geheim-wert-1234", "vmk_geheim-wert-1234"])
def test_kein_fehlertext_und_keine_logzeile_nennt_den_wert(s, caplog, wert):
    caplog.set_level(logging.DEBUG)
    app = echte_app(s, Holen({"geheim-wert-1234": (401, b""),
                              "vmk_geheim-wert-1234": auskunft(art="key", kennung="ab12", bereiche=())}),
                    seiten_offen=False)
    antworten = [TestClient(app, headers={"authorization": f"Bearer {wert}"}).request(m, p, json={})
                 for m, p in (("GET", "/v1/ich"), ("POST", "/v1/ich/melden"), ("GET", "/v1/projekte/x"),
                              ("POST", "/v1/auskunft"), ("GET", "/"))]
    assert {r.status_code for r in antworten} <= {401, 403, 503}
    log = caplog.text + "".join(str(z.exc_info) + str(z.exc_text) for z in caplog.records)
    for teil in (wert, wert.split()[0], wert.split("\r")[0], "geheim"):
        for r in antworten:
            assert teil not in r.text and teil not in str(r.headers), teil
        assert teil not in log, teil


# --- Grenze des Rumpfs ------------------------------------------------------------------------
def _aufgefuellt(groesse: int) -> bytes:
    """Ein gueltiger Rumpf fuer /v1/ich/melden, mit Leerzeichen auf genau `groesse` Bytes gebracht."""
    roh = json.dumps({"name": "Ole"}).encode()
    return roh + b" " * (groesse - len(roh))


def test_rumpf_ueber_der_grenze_ist_413_und_aendert_nichts(s):
    r = mit_wert(echte_app(s), NEU).post("/v1/ich/melden", content=_aufgefuellt(RUMPF_MAX + 1),
                                         headers={"content-type": "application/json"})
    assert (r.status_code, r.json()) == (413, {"fehler": "Der Rumpf ist zu groß."})
    assert s.anwaerter(ORG) == []


def test_rumpf_genau_an_der_grenze_geht(s):
    assert RUMPF_MAX == 262144
    r = mit_wert(echte_app(s), NEU).post("/v1/ich/melden", content=_aufgefuellt(RUMPF_MAX),
                                         headers={"content-type": "application/json"})
    assert r.status_code == 201
    assert [a.name for a in s.anwaerter(ORG)] == ["Ole"]


async def _asgi(app: FastAPI, laenge: str | None, stuecke: int, stueck: int) -> tuple[int, int, bytes]:
    """Schickt einen Rumpf aus `stuecke` Stuecken je `stueck` Bytes direkt an die App. Gibt Status, die Zahl der
    gelesenen Stuecke und den Rumpf der Antwort zurueck."""
    koepfe = [(b"content-type", b"application/json"), (b"authorization", f"Bearer {NEU}".encode())]
    if laenge is not None:
        koepfe.append((b"content-length", laenge.encode()))
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST",
             "scheme": "http", "path": "/v1/ich/melden", "raw_path": b"/v1/ich/melden", "query_string": b"",
             "root_path": "", "headers": koepfe, "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 1)}
    gelesen, status, rumpf = 0, 0, b""

    async def receive():
        nonlocal gelesen
        if gelesen >= stuecke:
            return {"type": "http.disconnect"}
        gelesen += 1
        return {"type": "http.request", "body": b" " * stueck, "more_body": gelesen < stuecke}

    async def send(nachricht):
        nonlocal status, rumpf
        if nachricht["type"] == "http.response.start":
            status = nachricht["status"]
        elif nachricht["type"] == "http.response.body":
            rumpf += nachricht.get("body", b"")

    await app(scope, receive, send)
    return status, gelesen, rumpf


@pytest.mark.parametrize("laenge", [None, "10"])
def test_gestueckelter_rumpf_wird_nur_bis_zur_grenze_gelesen(s, laenge):
    """Ohne (oder mit falscher) Content-Length liest die App hoechstens bis knapp ueber die Grenze."""
    status, gelesen, rumpf = anyio.run(_asgi, echte_app(s), laenge, 1000, 65536)
    assert (status, json.loads(rumpf)) == (413, {"fehler": "Der Rumpf ist zu groß."})
    assert gelesen <= RUMPF_MAX // 65536 + 1
    assert s.anwaerter(ORG) == []


@pytest.mark.parametrize("laenge", ["262145", "99999999999999999999", "9" * 5000, "abc", "-1", "١٠", ""])
def test_grosse_oder_kaputte_laenge_wird_gar_nicht_gelesen(s, laenge):
    status, gelesen, rumpf = anyio.run(_asgi, echte_app(s), laenge, 10, 65536)
    assert (status, gelesen, json.loads(rumpf)) == (413, 0, {"fehler": "Der Rumpf ist zu groß."})


# --- /gesund und Seiten -------------------------------------------------------------------------
def test_gesund_ohne_anmeldung_und_ohne_mehr(s):
    for app in (echte_app(s), echte_app(s, Holen(), seiten_offen=False)):
        r = TestClient(app).get("/gesund")
        assert (r.status_code, r.content) == (200, b'{"gesund":true}')
        assert "set-cookie" not in r.headers and "www-authenticate" not in r.headers
    assert TestClient(echte_app(s)).post("/gesund", json={}).status_code == 405


def test_seiten_ohne_seiten_offen_verlangen_die_anmeldung(s, monkeypatch, tmp_path):
    (tmp_path / "vm-chat.js").write_text("// leer", encoding="utf-8")
    monkeypatch.setattr(dienst, "VM_CHAT", tmp_path / "vm-chat.js")
    app = echte_app(s, seiten_offen=False)
    for weg in SEITEN:
        ohne = TestClient(app).get(weg)
        assert (ohne.status_code, ohne.headers.get("www-authenticate")) == (401, REALM), weg
        assert mit_wert(app, OHNE).get(weg).status_code == 403, weg
        assert mit_wert(app, MITGLIED).get(weg).status_code == 200, weg
        # Eine neue Person sieht die Seiten (leere Huellen), damit sie sich melden kann.
        assert mit_wert(app, NEU).get(weg).status_code == 200, weg
    assert mit_wert(app, MITGLIED).get("/web/gibtsnicht.js").status_code == 404
    assert TestClient(app).get("/web/gibtsnicht.js").status_code == 401


def test_seiten_sind_mit_der_vorgabe_offen(s, monkeypatch, tmp_path):
    (tmp_path / "vm-chat.js").write_text("// leer", encoding="utf-8")
    monkeypatch.setattr(dienst, "VM_CHAT", tmp_path / "vm-chat.js")
    app = echte_app(s, Holen())
    for weg in SEITEN:
        r = TestClient(app).get(weg)
        assert r.status_code == 200, weg
        if r.headers["content-type"].startswith("text/html"):
            assert "frame-ancestors 'none'" in r.headers["content-security-policy"], weg


# --- main ------------------------------------------------------------------------------------
_DSN = "postgresql://portfolio_dienst:geheimes-wort@127.0.0.1:5432/postgres"
_ABO_SCHLUESSEL = "abo-schluessel-geheim-0123456789"
_UMGEBUNG = ("PORTFOLIO_DSN_FILE", "PORTFOLIO_HOST", "PORTFOLIO_PORT", "PORTFOLIO_ABO_URL",
             "PORTFOLIO_ABO_SCHLUESSEL_FILE", "PORTFOLIO_ABO_SCHLUESSEL", "PORTFOLIO_ABO_MODELL",
             "VIBEMIND_ZUGANG_ORGANISATION", "VIBEMIND_ZUGANG_URL", "VIBEMIND_ZUGANG_STUFE_PORTFOLIO")


@pytest.fixture()
def umgebung(monkeypatch, tmp_path) -> Path:
    for name in _UMGEBUNG:
        monkeypatch.delenv(name, raising=False)
    (tmp_path / "dsn").write_text(_DSN + "\n", encoding="utf-8")
    (tmp_path / "abo").write_text(_ABO_SCHLUESSEL + "\n", encoding="utf-8")
    monkeypatch.setenv("PORTFOLIO_DSN_FILE", str(tmp_path / "dsn"))
    monkeypatch.setenv("PORTFOLIO_PORT", "8000")
    monkeypatch.setenv("VIBEMIND_ZUGANG_ORGANISATION", ORG)
    monkeypatch.setenv("VIBEMIND_ZUGANG_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("VIBEMIND_ZUGANG_STUFE_PORTFOLIO", "scharf")
    return tmp_path


@pytest.fixture()
def abo_umgebung(umgebung, monkeypatch) -> Path:
    monkeypatch.setenv("PORTFOLIO_ABO_URL", "http://127.0.0.1:9000/v1")
    monkeypatch.setenv("PORTFOLIO_ABO_SCHLUESSEL_FILE", str(umgebung / "abo"))
    return umgebung


class _Pool:
    """Statt des echten Pools: merkt sich, wie er gebaut und ob er geschlossen wurde. Verbindet nie."""

    gebaut: list[_Pool] = []

    def __init__(self, dsn: str, **angaben) -> None:
        self.dsn, self.angaben, self.geschlossen = dsn, angaben, False
        _Pool.gebaut.append(self)

    def connection(self, *args, **kwargs):
        raise AssertionError("main verbindet im Test nie")

    def close(self, *args, **kwargs) -> None:
        self.geschlossen = True


@pytest.fixture()
def ersetzt(monkeypatch):
    """Pool, Server und Einlass ersetzt; liefert, was main damit gebaut hat."""
    import psycopg_pool
    import uvicorn

    from spaces.zugang import einlass as einlass_modul

    _Pool.gebaut = []
    gebaut: dict = {"einlaesse": [], "app_bauen": [], "holen": _holen()}
    echt_einlass, echt_app_bauen = einlass_modul.Einlass, dienst.app_bauen

    class _Einlass(echt_einlass):
        def __init__(self, einstellungen, **angaben) -> None:
            assert angaben == {}            # main reicht nichts weiter, nur die Einstellungen
            super().__init__(einstellungen, holen=gebaut["holen"])
            gebaut["einlaesse"].append(self)

    def _app_bauen(*args, **kwargs):
        gebaut["app_bauen"].append((args, kwargs))
        return echt_app_bauen(*args, **kwargs)

    def _run(app, **angaben):
        gebaut.update(app=app, run=angaben, pool_offen=not _Pool.gebaut[-1].geschlossen)
        # Waehrend der Server laeuft: Seiten nur mit Anmeldung, ohne Bereich kein Zugang, /gesund offen.
        gebaut["seite"] = TestClient(app).get("/").status_code
        gebaut["ohne_bereich"] = mit_wert(app, OHNE).get("/v1/ich").status_code
        gebaut["gesund"] = TestClient(app).get("/gesund").status_code

    monkeypatch.setattr(psycopg_pool, "ConnectionPool", _Pool)
    monkeypatch.setattr(uvicorn, "run", _run)
    monkeypatch.setattr(einlass_modul, "Einlass", _Einlass)
    monkeypatch.setattr(dienst, "app_bauen", _app_bauen)
    return gebaut


def _ohne_geheimes(text: str, ordner: Path) -> None:
    for verboten in (str(ordner), _DSN, "geheimes-wort", _ABO_SCHLUESSEL, "abo-schluessel"):
        assert verboten not in text, verboten


def test_main_baut_alles_zusammen(umgebung, ersetzt, capsys):
    assert dienst.main([]) == 0
    [pool] = _Pool.gebaut
    assert pool.dsn == _DSN and (pool.angaben["min_size"], pool.angaben["max_size"]) == (1, 4)
    assert pool.angaben["kwargs"] == {"options": "-c lock_timeout=5000 -c statement_timeout=15000"}
    assert ersetzt["pool_offen"] and pool.geschlossen
    [(args, kwargs)] = ersetzt["app_bauen"]
    speicher, _wer = args
    assert isinstance(speicher, PgSpeicher) and speicher._pool is pool
    assert kwargs == {"seiten_offen": False}             # ohne Abo-Einstellungen keine Laeufe des Agenten
    [einlass] = ersetzt["einlaesse"]
    assert (einlass.einstellungen.dienst, einlass.einstellungen.stufe, einlass.einstellungen.organisation) == \
        ("portfolio", "scharf", ORG)
    run = ersetzt["run"]
    assert (run["host"], run["port"], run["access_log"], run["server_header"]) == ("127.0.0.1", 8000, False, False)
    assert (ersetzt["seite"], ersetzt["ohne_bereich"], ersetzt["gesund"]) == (401, 403, 200)
    assert ersetzt["holen"].werte == [OHNE]
    ausgabe = capsys.readouterr()
    _ohne_geheimes(ausgabe.out + ausgabe.err, umgebung)


def test_main_baut_die_abo_teile_nur_mit_abo_einstellungen(abo_umgebung, ersetzt, monkeypatch):
    monkeypatch.setenv("PORTFOLIO_ABO_MODELL", "ein-modell")
    assert dienst.main([]) == 0
    [(_, kwargs)] = ersetzt["app_bauen"]
    assert set(kwargs) == {"seiten_offen", "pruefer", "fuehrer", "planer", "auskunft", "starten"}
    assert kwargs["seiten_offen"] is False and kwargs["starten"] is dienst.im_faden
    teile = [kwargs["pruefer"], kwargs["fuehrer"], kwargs["planer"], kwargs["auskunft"]]
    assert [type(t) for t in teile] == [AboPruefer, AboFuehrer, AboPlaner, AboAuskunft]
    [anschluss] = {id(t._anschluss): t._anschluss for t in teile}.values()     # ein Anschluss fuer alle vier
    assert (anschluss.url, anschluss.schluessel, anschluss.modell) == ("http://127.0.0.1:9000/v1", _ABO_SCHLUESSEL,
                                                                       "ein-modell")


def test_main_bindet_den_eingestellten_rechner(umgebung, ersetzt, monkeypatch):
    monkeypatch.setenv("PORTFOLIO_HOST", "0.0.0.0")
    assert dienst.main([]) == 0
    assert ersetzt["run"]["host"] == "0.0.0.0"


@pytest.mark.parametrize("adresse", ["", "http://127.0.0.1:1/?x=1"])
def test_main_warnt_beim_start_ohne_gueltige_adresse_des_zugangs(umgebung, ersetzt, monkeypatch, caplog, adresse):
    monkeypatch.setenv("VIBEMIND_ZUGANG_URL", adresse)
    with caplog.at_level(logging.WARNING, logger="portfolio"):
        assert dienst.main([]) == 0
    warnungen = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING and r.name == "portfolio"]
    assert warnungen == ["Portfolio startet ohne gültige VIBEMIND_ZUGANG_URL: "
                         "der Dienst antwortet auf jede Anfrage mit 503."]
    assert ersetzt["ohne_bereich"] == 503


def test_main_warnt_nicht_mit_gueltiger_adresse(umgebung, ersetzt, caplog):
    with caplog.at_level(logging.WARNING, logger="portfolio"):
        assert dienst.main([]) == 0
    assert [r for r in caplog.records if r.levelno >= logging.WARNING and r.name == "portfolio"] == []


def test_main_schliesst_den_pool_auch_wenn_der_server_scheitert(umgebung, ersetzt, monkeypatch):
    import uvicorn

    def _scheitert(app, **angaben):
        raise RuntimeError("Server gescheitert")

    monkeypatch.setattr(uvicorn, "run", _scheitert)
    with pytest.raises(RuntimeError):
        dienst.main([])
    assert _Pool.gebaut[-1].geschlossen


@pytest.mark.parametrize("aenderung, name", [
    ({"PORTFOLIO_DSN_FILE": None}, "PORTFOLIO_DSN_FILE"),
    ({"PORTFOLIO_DSN_FILE": "gibtsnicht"}, "PORTFOLIO_DSN_FILE"),
    ({"VIBEMIND_ZUGANG_ORGANISATION": "Kein Kurzname"}, "VIBEMIND_ZUGANG_ORGANISATION"),
    ({"PORTFOLIO_PORT": None}, "PORTFOLIO_PORT"),
    ({"PORTFOLIO_PORT": "70000"}, "PORTFOLIO_PORT"),
    ({"PORTFOLIO_ABO_URL": "http://localhost:9000"}, "PORTFOLIO_ABO_URL"),
    ({"PORTFOLIO_ABO_SCHLUESSEL_FILE": None}, "PORTFOLIO_ABO_SCHLUESSEL_FILE"),
    ({"VIBEMIND_ZUGANG_STUFE_PORTFOLIO": "melden"}, "Der Portfolio-Space läuft nur auf der Stufe scharf."),
    ({"VIBEMIND_ZUGANG_STUFE_PORTFOLIO": None}, "Der Portfolio-Space läuft nur auf der Stufe scharf."),
])
def test_main_scheitert_an_den_einstellungen_mit_einer_zeile(abo_umgebung, ersetzt, monkeypatch, capsys,
                                                             aenderung, name):
    for variable, wert in aenderung.items():
        if wert is None:
            monkeypatch.delenv(variable)
        else:
            monkeypatch.setenv(variable, wert)
    rueckgabe = dienst.main([])
    ausgabe = capsys.readouterr()
    assert rueckgabe != 0
    assert ausgabe.out == ""
    zeilen = ausgabe.err.splitlines()
    assert len(zeilen) == 1 and name in zeilen[0]
    assert "Traceback" not in ausgabe.err
    _ohne_geheimes(ausgabe.err, abo_umgebung)
    assert "gibtsnicht" not in ausgabe.err and "9000" not in ausgabe.err
    assert _Pool.gebaut == [] and "app" not in ersetzt


def test_main_nimmt_keine_angaben_auf_der_befehlszeile(umgebung, ersetzt):
    """Geheimnisse kommen nur aus Dateien; eine Angabe auf der Befehlszeile gibt es nicht."""
    with pytest.raises(SystemExit):
        dienst.main(["--dsn-datei", "x"])
    assert _Pool.gebaut == []


@pytest.mark.filterwarnings("ignore:.*found in sys.modules after import of package:RuntimeWarning")
def test_start_als_modul_bildet_die_ablehnung_ab(umgebung, ersetzt, monkeypatch):
    """`python -m spaces.portfolio.dienst` laeuft als `__main__`, zutritt.py aber wirft `Abgelehnt` aus
    `spaces.portfolio.dienst`: der Start muss die App aus diesem Modul bauen, sonst wird jede Ablehnung ein 500."""
    monkeypatch.setattr(sys, "argv", ["dienst"])
    with pytest.raises(SystemExit) as info:
        runpy.run_module("spaces.portfolio.dienst", run_name="__main__")
    assert info.value.code == 0
    assert (ersetzt["seite"], ersetzt["ohne_bereich"]) == (401, 403)


def test_im_faden_ist_der_faden_der_vorschau():
    from spaces.portfolio.tests import vorschau
    assert vorschau.im_faden is dienst.im_faden
