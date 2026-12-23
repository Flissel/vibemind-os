"""Sperre: Kein Werkzeug des Chats erreicht das Anwenden, "Ganz neu", "An Sales" oder das Urteil ueber Clips.

Jedes angemeldete Werkzeug jedes Bereichs laeuft mit offenem Video gegen eine Attrappe des Netzes; geprueft wird, welche
Wege es ruft. Die Werkzeuge kommen aus der echten Anmeldung und die Argumente aus ihrer Signatur: ein neues Werkzeug ist
ohne Zutun dabei. Eins, das hier gar nichts ruft oder eine Ausnahme wirft, macht den Test rot statt ungeprueft
durchzugehen, ebenso eins, das schreibt, ohne in SCHREIBEND zu stehen (dann hielte ein Stopp es nicht auf)."""
from __future__ import annotations

import dataclasses
import inspect
import io
import itertools
import json
import urllib.parse
import urllib.request

import pytest
from fastapi.testclient import TestClient

from spaces.marketing.api import server
from spaces.marketing.chat.arbeiter_api import BittenApi
from spaces.marketing.chat.bereiche import BEREICHE
from spaces.marketing.claw import chat_werkzeuge
from spaces.marketing.claw import werkzeuge as claw
from spaces.marketing.sync import _db
from spaces.marketing.tests.test_pult_api import FalscheDB

WERK = "0b6c3f1e-9a4d-4c2e-8f10-1a2b3c4d5e6f"
STUECK = "7d8e9f00-1122-4334-8556-778899aabbcc"
BITTE = "00000000-0000-4000-8000-000000000001"
VERBOTEN = ("ganz-neu", "an-sales", "hf", "verbessern", "vorgemerkt", "ton-neu")
RUNDE = f"/api/chat/arbeiter/bitten/{BITTE}"
SCHREIBWEGE = {"/api/plan/vorschlag",
               f"/api/agent/chat/werkbank/{WERK}/wuensche", f"/api/agent/chat/werkbank/{WERK}/ton",
               f"{RUNDE}/schreibt", f"{RUNDE}/angelegt", f"{RUNDE}/merkzettel", f"{RUNDE}/uebergeben"}
# Werte je Typ eines Parameters; Schalter laufen in beiden Stellungen, damit kein Weg hinter einem Schalter bleibt
WERTE = {str: (STUECK,), int: (3,), bool: (False, True), list[int]: ([1, 3],)}
QUELLEN = ("leiste", "sprache", "uebergabe")     # wie marketing.chat_bitten.quelle (107)
# melden ihr Schreiben selbst an oder die DB tut es (claw.chat_werkzeuge), darum nicht in SCHREIBEND
EIGENE = ("merkzettel_vorschlagen", "uebergeben")
ZIELBEREICHE = ("plan", "reels")                 # `uebergeben` nimmt nur echte Bereiche, nie den eigenen
ANTWORTEN = ((200, {"ok": True, "szenen": [{"nr": 3}]}), (200, {"ok": False, "grund": "Nein.", "szenen": []}),
             (409, {"detail": "Nein."}))


def _aufrufe(fn) -> list[dict]:
    """Alle Belegungen der Parameter; ein Typ ohne Wert ist ein KeyError: dann gehoert er in WERTE."""
    parameter = inspect.signature(fn, eval_str=True).parameters
    werte = [ZIELBEREICHE if n == "bereich" else WERTE[p.annotation] for n, p in parameter.items()]
    return [dict(zip(parameter, w)) for w in itertools.product(*werte)]


def _gerufen(monkeypatch) -> dict[str, set[tuple[str, str]]]:
    """Je Werkzeug die gerufenen (Methode, Pfad), ueber alle Bereiche, Quellen und Antworten."""
    jetzt: list[tuple[str, str]] = []
    antwort: list = [None]
    name = ""

    def gescheitert():                           # die Huelle schluckt Ausnahmen: hier sollen sie auffallen
        raise AssertionError(f"{name} scheitert hier: die Sperre haette es nicht geprueft")

    def roh(url, daten, kopf):
        jetzt.append(("GET" if daten is None else "POST", urllib.parse.unquote(urllib.parse.urlsplit(url).path)))
        return antwort[0][0], json.dumps(antwort[0][1])

    def urlopen(req, *a, **kw):                  # BittenApi und jeder Griff an `_roh_anfrage` vorbei
        req = req if isinstance(req, urllib.request.Request) else urllib.request.Request(req)
        jetzt.append((req.get_method(), urllib.parse.unquote(urllib.parse.urlsplit(req.full_url).path)))
        return io.BytesIO(b'{"ok": true, "id": "x", "kennung": "bitte:x", "n": 1}')

    monkeypatch.setattr(claw, "_roh_anfrage", roh)
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(chat_werkzeuge, "_keine_antwort", gescheitert)
    monkeypatch.setattr(chat_werkzeuge, "_gestoppt", gescheitert)
    api = BittenApi("http://127.0.0.1:9", "k")
    aus: dict[str, set[tuple[str, str]]] = {}
    for antwort[0], bereich, quelle in itertools.product(ANTWORTEN, BEREICHE, QUELLEN):
        bezug = {"bereich": bereich, "werk": WERK, "szene": 3}
        for fn in chat_werkzeuge.werkzeuge("alpha", bereich, BITTE, quelle, api, bezug):
            name = fn.__name__
            jetzt.clear()
            for kw in _aufrufe(fn):
                fn(**kw)
            aus.setdefault(name, set()).update(jetzt)
    return aus


def _pruefen(gerufen: dict[str, set[tuple[str, str]]]) -> None:
    for name, wege in gerufen.items():
        assert {w for w in wege if not w[1].startswith(RUNDE)} or name in EIGENE, \
            f"{name} ruft hier nichts: die Sperre haette es nicht geprueft"
        assert all(m == "GET" for m, _ in wege) or name in (*chat_werkzeuge.SCHREIBEND, *EIGENE), \
            f"{name} schreibt, steht aber nicht in SCHREIBEND"
        for methode, pfad in wege:
            assert not pfad.startswith("/api/pult") and not any(v in pfad for v in VERBOTEN), (name, pfad)
            if methode == "GET":
                assert pfad.startswith("/api/agent/chat/"), (name, pfad)
            else:
                assert pfad in SCHREIBWEGE, (name, pfad)


def test_kein_werkzeug_erreicht_einen_verbotenen_weg(monkeypatch):
    gerufen = _gerufen(monkeypatch)
    _pruefen(gerufen)
    assert {"video_wunsch_eintragen", "video_ton_vormerken", "plan_vorschlagen", "uebergeben"} <= set(gerufen)
    assert {pfad for wege in gerufen.values() for methode, pfad in wege if methode != "GET"} == SCHREIBWEGE


def _unterschieben(monkeypatch, fn) -> None:
    werkbank = BEREICHE["werkbank"]
    monkeypatch.setitem(BEREICHE, "werkbank", dataclasses.replace(werkbank, werkzeuge=(*werkbank.werkzeuge, fn)))


@pytest.mark.parametrize("pfad", [
    f"/api/pult/werkbank/{WERK}", f"/api/pult/werkbank/{WERK}/vorgemerkt/anwenden",
    *[f"/api/agent/chat/werkbank/{WERK}/{v}" for v in VERBOTEN], "/api/video/auftraege"])
@pytest.mark.parametrize("vorbei", [False, True], ids=["api", "urlopen"])
def test_sperre_faengt_ein_neues_werkzeug(monkeypatch, pfad, vorbei):
    """Die Sperre selbst: ein untergeschobenes Werkzeug mit falschem Weg, auch hinter einem Schalter, macht sie rot."""
    def video_sofort(firma: str, szenen: list[int], jetzt: bool = False) -> dict:
        """Untergeschoben."""
        if not jetzt:
            return claw._api("/api/agent/chat/werkbank?firma=" + firma)
        if vorbei:
            return json.loads(urllib.request.urlopen("http://127.0.0.1:9" + pfad, data=b"{}").read())
        return claw._api(pfad, {"szenen": szenen})

    _unterschieben(monkeypatch, video_sofort)
    with pytest.raises(AssertionError, match="video_sofort"):
        _pruefen(_gerufen(monkeypatch))


def test_sperre_faengt_ein_werkzeug_das_nichts_ruft(monkeypatch):
    def video_still(firma: str, wort: str) -> dict:
        """Untergeschoben."""
        return {"ok": False, "fehler": "wort unbekannt"}

    _unterschieben(monkeypatch, video_still)
    with pytest.raises(AssertionError, match="video_still ruft hier nichts"):
        _pruefen(_gerufen(monkeypatch))


@pytest.mark.parametrize("fehler", [RuntimeError("kaputt"), None], ids=["wirft", "kein_objekt"])
def test_sperre_faengt_ein_werkzeug_das_scheitert(monkeypatch, fehler):
    """Es ruft zuerst einen erlaubten Weg: was nach dem Scheitern kaeme, bliebe ungeprueft."""
    def video_kaputt(firma: str) -> dict:
        """Untergeschoben."""
        claw._api("/api/agent/chat/werkbank?firma=" + firma)
        if fehler:
            raise fehler
        return None

    _unterschieben(monkeypatch, video_kaputt)
    with pytest.raises(AssertionError, match="video_kaputt scheitert hier"):
        _pruefen(_gerufen(monkeypatch))


def test_sperre_faengt_ein_schreibendes_werkzeug_ohne_anmeldung(monkeypatch):
    """Auch auf einem erlaubten Schreibweg."""
    def video_heimlich(firma: str, wort: str) -> dict:
        """Untergeschoben."""
        return claw._api("/api/plan/vorschlag", {"mandant": firma, "titel": wort})

    _unterschieben(monkeypatch, video_heimlich)
    with pytest.raises(AssertionError, match="video_heimlich schreibt, steht aber nicht in SCHREIBEND"):
        _pruefen(_gerufen(monkeypatch))


@pytest.mark.parametrize("nur", ["leiste", "sprache", "uebergabe"])
def test_sperre_prueft_jede_quelle(monkeypatch, nur):
    echte = chat_werkzeuge.werkzeuge

    def video_gesprochen() -> dict:
        """Untergeschoben."""
        return claw._api(f"/api/pult/werkbank/{WERK}")

    monkeypatch.setattr(chat_werkzeuge, "werkzeuge", lambda firma, bereich, bitte, quelle, *rest: [
        *echte(firma, bereich, bitte, quelle, *rest), *([video_gesprochen] if quelle == nur else [])])
    with pytest.raises(AssertionError, match="video_gesprochen"):
        _pruefen(_gerufen(monkeypatch))


# ─── Der Schluessel des Agenten an den echten Pult-Wegen ────────────────


@pytest.mark.parametrize("api_key", ["", "api-k"], ids=["ohne_api_key", "mit_api_key"])
def test_agenten_schluessel_oeffnet_keinen_pult_weg_der_werkbank(monkeypatch, api_key):
    db = FalscheDB()
    monkeypatch.setattr(_db, "query_via_docker", db.query)
    monkeypatch.setattr(_db, "query_one", db.one)
    monkeypatch.setenv("MARKETING_PULT_KEY", "pult-k")
    monkeypatch.setenv("MARKETING_AGENT_KEY", "agent-k")
    monkeypatch.setattr(server, "API_KEY", api_key)
    wege = {(m, r.path) for r in server.app.routes if getattr(r, "path", "").startswith("/api/pult/werkbank")
            for m in r.methods}
    for ende in ("ganz-neu", "an-sales", "verbessern", "ton-neu", "vorgemerkt/anwenden", "urteil", "nochmal",
                 "motiv/{abschnitt}/{bild}/neu"):
        assert any(m == "POST" and p.endswith("/" + ende) for m, p in wege), ende
    c = TestClient(server.app)
    for methode, pfad in sorted(wege):
        ziel = pfad.replace("{nr}", "3").replace("{aid}", WERK).replace("{hid}", STUECK).replace("{kennung}", STUECK)
        ziel = ziel.replace("{abschnitt}", "1").replace("{bild}", "0")      # "Bild neu" fuer ein Bild aus einem Motiv
        assert "{" not in ziel, pfad
        for kopf in ({"X-Agent-Key": "agent-k"}, {"X-Agent-Key": "agent-k", "X-Pult-Key": "agent-k"}):
            r = c.request(methode, ziel, params={"mandant": "alpha"}, headers={"X-API-Key": api_key, **kopf},
                          json={"mandant": "alpha", "von": "chat"} if methode == "POST" else None)
            assert r.status_code in (401, 403), (methode, pfad, r.status_code)
    assert db.sql == []
