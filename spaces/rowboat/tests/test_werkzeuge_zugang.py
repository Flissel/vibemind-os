"""Dienstschlüssel am Werkzeug-Dienst (deploy/headless/werkzeuge/server.py): zugang_aus, Zugangswache, bauen, main.

Vorbild ist die Zugangswache des Nachbarn ``auftraege/server.py``. Ohne Netz: GitHub, Gitea und die PC-Brücken sind
Attrappen."""
from __future__ import annotations

import importlib.util
import json
import logging
import sys
from pathlib import Path
from typing import Any

import anyio
import pytest
from starlette.responses import PlainTextResponse
from starlette.testclient import TestClient

ORDNER = Path(__file__).resolve().parents[1] / "deploy" / "headless" / "werkzeuge"
sys.path.insert(0, str(ORDNER))

# Eindeutiger Modulname: ein nacktes "server" kollidiert sonst mit anderen Testmodulen.
_spec = importlib.util.spec_from_file_location("werkzeuge_server_zugang", ORDNER / "server.py")
server = importlib.util.module_from_spec(_spec)
sys.modules["werkzeuge_server_zugang"] = server
_spec.loader.exec_module(server)

UMG = {"GITHUB_BESITZER": "Flissel=GITHUB_LESEN_FLISSEL,Vibemind-LAB=GITHUB_LESEN_VIBEMIND_LAB"}
SCHLUESSEL = "Zg7-" + "a1B2c3D4" * 5                  # 44 Zeichen, druckbares ASCII
UMG_ZUGANG = {**UMG, "WERKZEUGE_ZUGANG": SCHLUESSEL + "\n"}
SATZ_401 = {"fehler": "Nicht berechtigt."}
SATZ_503 = {"fehler": "Der Werkzeug-Dienst hat keinen Dienstschlüssel und nimmt keine Aufrufe an."}
WARNUNG = "Kein Dienstschlüssel (WERKZEUGE_ZUGANG): der Dienst nimmt keine Aufrufe an."
BASIS = "http://127.0.0.1:8150"
MCP_KOPF = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
LISTE = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
RICHTIG = {"Authorization": f"Bearer {SCHLUESSEL}"}


# --- zugang_aus ---------------------------------------------------------------------------------------------

def test_name_der_variable():
    assert server.ZUGANG_NAME == "WERKZEUGE_ZUGANG"


@pytest.mark.parametrize("wert, erwartet", [
    (SCHLUESSEL, SCHLUESSEL),                         # gesetzt und gültig
    ("", None),                                       # leer
    (" \t\r\n ", None),                               # nur Leerraum
    ("x" * 31, None),                                 # 31 Zeichen: zu kurz
    ("x" * 32, "x" * 32),                             # 32 Zeichen: genug
    ("a" * 20 + " " + "b" * 20, None),                # Leerzeichen mittendrin
    ("ä" + "a" * 40, None),                           # Umlaut
    ("a" * 40 + "\x7f", None),                        # Steuerzeichen DEL
    ("\n" + SCHLUESSEL + "\r\n", SCHLUESSEL),         # Zeilenende wird gestrippt
])
def test_zugang_aus(wert, erwartet):
    assert server.zugang_aus({server.ZUGANG_NAME: wert}) == erwartet


def test_zugang_aus_nicht_gesetzt():
    assert server.zugang_aus({}) is None
    assert server.zugang_aus(UMG) is None


class _Kaputt(dict):
    def get(self, *_a: Any, **_k: Any) -> Any:  # noqa: ANN401
        raise RuntimeError(SCHLUESSEL)


@pytest.mark.parametrize("umgebung", [_Kaputt(), {"WERKZEUGE_ZUGANG": 12345678901234567890123456789012345}, None])
def test_zugang_aus_wirft_nie(umgebung):
    assert server.zugang_aus(umgebung) is None


# --- Zugangswache gegen eine Probe-App ---------------------------------------------------------------------

class Probe:
    """Innere App: zählt HTTP-Aufrufe und beantwortet die Lebenszyklus-Nachrichten."""

    def __init__(self) -> None:
        self.http = 0
        self.lifespan = 0

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] == "lifespan":
            self.lifespan += 1
            while True:
                nachricht = await receive()
                if nachricht["type"] == "lifespan.startup":
                    await send({"type": "lifespan.startup.complete"})
                elif nachricht["type"] == "lifespan.shutdown":
                    await send({"type": "lifespan.shutdown.complete"})
                    return
        self.http += 1
        await PlainTextResponse("innen")(scope, receive, send)


def _wache(zugang: str | None = SCHLUESSEL) -> tuple[Any, Probe, TestClient]:
    probe = Probe()
    wache = server.Zugangswache(probe, zugang)
    return wache, probe, TestClient(wache, base_url=BASIS)


@pytest.mark.parametrize("kopf", [None, "Bearer falsch", f"Basic {SCHLUESSEL}", f"Bearer {SCHLUESSEL[:-1]}",
                                  f"Bearer {SCHLUESSEL}x", "Bearer", "", SCHLUESSEL])
def test_wache_ohne_richtigen_schluessel_401(kopf):
    _, probe, c = _wache()
    r = c.post("/mcp", json=LISTE, headers={} if kopf is None else {"Authorization": kopf})
    assert r.status_code == 401
    assert r.headers["WWW-Authenticate"] == "Bearer"
    assert r.json() == SATZ_401
    assert SCHLUESSEL not in r.text
    assert probe.http == 0


@pytest.mark.parametrize("wort", ["Bearer", "bearer", "BEARER"])
def test_wache_richtiger_schluessel_geht_durch(wort):
    _, probe, c = _wache()
    r = c.post("/mcp", json=LISTE, headers={"Authorization": f"{wort} {SCHLUESSEL}"})
    assert (r.status_code, r.text, probe.http) == (200, "innen", 1)


def test_wache_zwei_authorization_kopfzeilen_401():
    _, probe, c = _wache()
    kopf = [("Authorization", f"Bearer {SCHLUESSEL}"), ("Authorization", "Bearer falsch")]
    assert c.post("/mcp", json=LISTE, headers=kopf).status_code == 401
    kopf = [("Authorization", f"Bearer {SCHLUESSEL}"), ("Authorization", f"Bearer {SCHLUESSEL}")]
    assert c.post("/mcp", json=LISTE, headers=kopf).status_code == 401
    assert probe.http == 0


def test_wache_nur_get_health_ist_offen():
    _, probe, c = _wache()
    r = c.get("/health")
    assert (r.status_code, r.text, probe.http) == (200, "innen", 1)
    assert c.post("/health").status_code == 401
    assert c.head("/health").status_code == 401
    assert c.get("/health/x").status_code == 401
    assert c.get("/mcp").status_code == 401
    assert probe.http == 1


def test_wache_websocket_wird_mit_1008_geschlossen():
    for zugang in (SCHLUESSEL, None):
        probe = Probe()
        wache = server.Zugangswache(probe, zugang)
        gesendet: list[dict] = []

        async def senden(nachricht: dict) -> None:
            gesendet.append(nachricht)

        async def empfangen() -> dict:
            return {"type": "websocket.connect"}

        scope = {"type": "websocket", "path": "/mcp", "headers": [(b"authorization", f"Bearer {SCHLUESSEL}".encode())]}
        anyio.run(wache, scope, empfangen, senden)
        assert gesendet == [{"type": "websocket.close", "code": 1008}]
        assert probe.http == 0


def test_wache_reicht_lifespan_durch():
    for zugang in (SCHLUESSEL, None):
        wache, probe, _ = _wache(zugang)
        with TestClient(wache, base_url=BASIS):
            pass
        assert probe.lifespan == 1 and probe.http == 0


@pytest.mark.parametrize("methode, pfad, kopf", [
    ("POST", "/mcp", None), ("POST", "/mcp", f"Bearer {SCHLUESSEL}"), ("POST", "/mcp", "Basic xyz"),
    ("GET", "/mcp", None), ("POST", "/health", None), ("HEAD", "/health", None), ("GET", "/irgendwas", "Bearer x"),
])
@pytest.mark.parametrize("zugang", [None, "", "zu-kurz", "a" * 20 + " " + "b" * 20])
def test_wache_ohne_schluessel_503(zugang, methode, pfad, kopf):
    _, probe, c = _wache(zugang)
    r = c.request(methode, pfad, headers={} if kopf is None else {"Authorization": kopf})
    assert r.status_code == 503
    if methode != "HEAD":
        assert r.json() == SATZ_503
    assert SCHLUESSEL not in r.text
    assert probe.http == 0


def test_wache_ohne_schluessel_health_bleibt_offen():
    _, probe, c = _wache(None)
    r = c.get("/health")
    assert (r.status_code, r.text, probe.http) == (200, "innen", 1)


def test_schluessel_nicht_im_repr():
    wache = server.Zugangswache(Probe(), SCHLUESSEL)
    for text in (repr(wache), str(wache), repr(vars(wache))):
        assert SCHLUESSEL not in text
        assert SCHLUESSEL.encode() not in text.encode()


# --- Über die echte App aus bauen(...) ------------------------------------------------------------------------

class Netz:
    def __init__(self) -> None:
        self.aufrufe: list[tuple[str, str]] = []

    def get(self, url: str, kopf: dict[str, str]) -> tuple[int, Any]:
        self.aufrufe.append(("GET", url))
        if url.endswith("/user"):
            return 200, {"login": "Flissel"}
        return 200, [{"name": "vibemind", "private": True, "pushed_at": "2026-10-25T00:00:00Z"}]

    def senden(self, methode: str, url: str, kopf: dict[str, str], koerper: dict) -> tuple[int, dict]:
        self.aufrufe.append((methode, url))
        return 403, {}


TOKEN = "github_pat_NURLESEN123"


def test_bauen_liefert_mcp_und_die_huelle():
    aufbau = server.bauen(UMG_ZUGANG)
    assert isinstance(aufbau.app, server.Zugangswache)
    assert aufbau.mcp.settings.port == 8150
    assert {t.name for t in anyio.run(aufbau.mcp.list_tools)} >= {"github_repos", "pc_browser"}


@pytest.mark.parametrize("umgebung, zugang", [(UMG_ZUGANG, "gesetzt"), (UMG, "fehlt"),
                                              ({**UMG, "WERKZEUGE_ZUGANG": "kurz"}, "fehlt")])
def test_health_nennt_zugang(umgebung, zugang):
    with TestClient(server.bauen(umgebung).app, base_url=BASIS) as c:
        r = c.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "zugang": zugang}


def test_mcp_liste_mit_kopfzeile():
    with TestClient(server.bauen(UMG_ZUGANG).app, base_url=BASIS) as c:
        r = c.post("/mcp", json=LISTE, headers={**MCP_KOPF, **RICHTIG})
    assert r.status_code == 200, r.text
    assert {t["name"] for t in r.json()["result"]["tools"]} == \
        {fn.__name__ for fn in [*server.WERKZEUGE, *server.WERKZEUGE_NUR_CHAT]}


def test_mcp_werkzeugaufruf_mit_kopfzeile():
    netz = Netz()
    aufruf = {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
              "params": {"name": "github_repos", "arguments": {"besitzer": "Flissel"}}}
    umgebung = {**UMG_ZUGANG, "GITHUB_LESEN_FLISSEL": TOKEN}
    with TestClient(server.bauen(umgebung, get=netz.get, senden=netz.senden).app, base_url=BASIS) as c:
        r = c.post("/mcp", json=aufruf, headers={**MCP_KOPF, **RICHTIG})
    assert r.status_code == 200, r.text
    ergebnis = r.json()["result"]
    assert ergebnis.get("isError") is not True, ergebnis
    assert json.loads(ergebnis["content"][0]["text"])["repos"][0]["name"] == "vibemind"
    assert TOKEN not in r.text and SCHLUESSEL not in r.text


@pytest.mark.parametrize("kopf", [None, "Bearer falsch", f"Bearer {SCHLUESSEL[:32]}"])
def test_mcp_ohne_richtige_kopfzeile_401(kopf):
    netz = Netz()
    aufruf = {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
              "params": {"name": "github_repos", "arguments": {"besitzer": "Flissel"}}}
    umgebung = {**UMG_ZUGANG, "GITHUB_LESEN_FLISSEL": TOKEN}
    with TestClient(server.bauen(umgebung, get=netz.get, senden=netz.senden).app, base_url=BASIS) as c:
        vorher = len(netz.aufrufe)
        zusatz = {} if kopf is None else {"Authorization": kopf}
        assert c.post("/mcp", json=LISTE, headers={**MCP_KOPF, **zusatz}).status_code == 401
        r = c.post("/mcp", json=aufruf, headers={**MCP_KOPF, **zusatz})
    assert (r.status_code, r.json()) == (401, SATZ_401)
    assert len(netz.aufrufe) == vorher              # kein Werkzeug lief


def test_mcp_ohne_schluessel_im_dienst_503():
    with TestClient(server.bauen(UMG).app, base_url=BASIS) as c:
        for kopf in ({}, RICHTIG, {"Authorization": "Bearer " + "x" * 40}):
            r = c.post("/mcp", json=LISTE, headers={**MCP_KOPF, **kopf})
            assert (r.status_code, r.json()) == (503, SATZ_503)


def test_schluessel_in_keinem_log_und_keiner_antwort(caplog):
    caplog.set_level(logging.DEBUG)
    antworten: list[str] = []
    aufbau = server.bauen(UMG_ZUGANG)
    with TestClient(aufbau.app, base_url=BASIS) as c:
        for kopf in ({}, {"Authorization": "Bearer falsch"}, {"Authorization": f"Basic {SCHLUESSEL}"},
                     {"Authorization": f"Bearer {SCHLUESSEL}x"}, RICHTIG):
            antworten.append(c.post("/mcp", json=LISTE, headers={**MCP_KOPF, **kopf}).text)
        antworten.append(c.get("/health").text)
    with TestClient(server.bauen(UMG).app, base_url=BASIS) as c:          # ohne Schlüssel im Dienst
        antworten.append(c.post("/mcp", json=LISTE, headers={**MCP_KOPF, **RICHTIG}).text)
    assert caplog.records                                                    # es wurde wirklich protokolliert
    assert SCHLUESSEL not in caplog.text
    assert all(SCHLUESSEL not in r.getMessage() and SCHLUESSEL not in repr(r.args) for r in caplog.records)
    assert all(SCHLUESSEL not in a for a in antworten)


def test_warnung_beim_start_ohne_schluessel(caplog):
    caplog.set_level(logging.INFO, logger="werkzeuge")
    server.bauen({**UMG, "WERKZEUGE_ZUGANG": "zu-kurz"})
    warnungen = [r for r in caplog.records if r.levelno == logging.WARNING and r.name == "werkzeuge"]
    assert [r.getMessage() for r in warnungen] == [WARNUNG]
    assert "zu-kurz" not in caplog.text
    caplog.clear()
    server.bauen(UMG_ZUGANG)
    assert WARNUNG not in caplog.text
    assert SCHLUESSEL not in caplog.text


# --- main ---------------------------------------------------------------------------------------------------

def test_main_startet_die_umhuellte_app(monkeypatch):
    import uvicorn
    from mcp.server.fastmcp import FastMCP

    gebaut: list = []
    gestartet: dict = {}
    echt = server.bauen

    def bauen(umgebung):  # noqa: ANN001, ANN202
        gebaut.append(echt({**UMG_ZUGANG, "WERKZEUGE_PORT": "8151"}))
        return gebaut[-1]

    monkeypatch.setattr(server, "bauen", bauen)
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: gestartet.update(app=app, **kw))
    monkeypatch.setattr(FastMCP, "run", lambda *a, **k: pytest.fail("main darf mcp.run nicht mehr benutzen"))
    log = logging.getLogger("werkzeuge")
    handler, propagate, stufe = list(log.handlers), log.propagate, log.level
    try:
        server.main()
    finally:
        log.handlers[:] = handler
        log.propagate = propagate
        log.setLevel(stufe)
    assert len(gebaut) == 1
    assert gestartet["app"] is gebaut[0].app
    assert isinstance(gestartet["app"], server.Zugangswache)
    assert (gestartet["host"], gestartet["port"], gestartet["log_level"]) == ("127.0.0.1", 8151, "warning")


@pytest.fixture(autouse=True)
def _aufraeumen():
    yield
    server.bauen(UMG)   # keinen Zustand mit Attrappen in andere Tests tragen
