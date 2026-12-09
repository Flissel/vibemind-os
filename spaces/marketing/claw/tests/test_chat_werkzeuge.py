"""Werkzeug-Server je Chat-Runde (Spec 2026-12-08-marketing-chat-gemeinsam-design.md Abschnitt 5 und 6).

Die Firma ist fest gebunden und fuer das Modell unsichtbar, der Server meldet nur den Satz eines Bereichs an, und
Schluessel stehen nie in einer Ausgabe. Alles mit erfundenen Werten (Firmen alpha/beta), ohne Netz und ohne Modell.
"""
from __future__ import annotations

import inspect
import io
import json
import logging
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from spaces.marketing.chat import arbeiter_api
from spaces.marketing.chat.arbeiter_api import ApiFehler, BittenApi
from spaces.marketing.claw import chat_werkzeuge
from spaces.marketing.chat.bereiche import BEREICHE, MARKE_HINWEIS
from spaces.marketing.claw.chat_werkzeuge import SERVER, UEBERGEBEN, gebunden, namen, werkzeuge

WURZEL = Path(__file__).resolve().parents[4]
SCHLUESSEL = "erfundener-schluessel-7f3a"
BITTE_ID = "00000000-0000-4000-8000-000000000001"
KEINE_ANTWORT = "Das Werkzeug hat gerade nicht geantwortet."


def _probe(firma: str, tage: int = 30) -> dict:
    """Liest etwas Erfundenes."""
    return {"ok": True, "firma": firma, "tage": tage}


class FalscheApi:
    """Steht fuer BittenApi; merkt sich jeden Aufruf."""

    def __init__(self, uebergeben_fehler: Exception | None = None):
        self.aufrufe: list[tuple] = []
        self.uebergeben_fehler = uebergeben_fehler

    def angelegt(self, bid, eintrag: dict) -> int:
        self.aufrufe.append(("angelegt", bid, eintrag))
        return 1

    def uebergeben(self, bid, bereich: str, bitte: str) -> str:
        self.aufrufe.append(("uebergeben", bid, bereich, bitte))
        if self.uebergeben_fehler is not None:
            raise self.uebergeben_fehler
        return "bitte:00000000-0000-4000-8000-000000000002"


# ─── gebunden ───────────────────────────────────────────────────────────


def test_firma_ist_gebunden_und_unsichtbar():
    fn = gebunden(_probe, "alpha")
    assert fn.__name__ == "_probe" and fn.__doc__ == _probe.__doc__
    sig = inspect.signature(fn)
    assert list(sig.parameters) == ["tage"]
    assert sig.parameters["tage"].default == 30 and sig.parameters["tage"].annotation is int
    assert "firma" not in fn.__annotations__
    assert fn.__annotations__.get("return") is dict
    assert fn(tage=7) == {"ok": True, "firma": "alpha", "tage": 7}
    assert fn() == {"ok": True, "firma": "alpha", "tage": 30}
    # Das Modell kann die Firma nicht setzen: ein mitgegebenes `firma` ist kein Aufruf mit beta.
    falsch = fn(firma="beta", tage=7)
    assert falsch["ok"] is False and "beta" not in json.dumps(falsch)


def test_werkzeug_das_wirft_antwortet_ok_false(caplog):
    def wirft(firma: str) -> dict:
        """Wirft."""
        raise RuntimeError(f"Verbindung mit X-Bild-Key {SCHLUESSEL} gescheitert")

    def kein_objekt(firma: str) -> dict:
        """Liefert eine Liste."""
        return ["nicht", "ein", "objekt"]

    with caplog.at_level(logging.DEBUG):
        a = gebunden(wirft, "alpha")()
        b = gebunden(kein_objekt, "alpha")()
    assert a == {"ok": False, "fehler": KEINE_ANTWORT}
    assert b == {"ok": False, "fehler": KEINE_ANTWORT}
    assert SCHLUESSEL not in caplog.text
    assert "RuntimeError" in caplog.text


def test_angelegt_wird_gemeldet():
    eintrag = {"bereich": "plan", "bezug": {"bereich": "plan", "monat": "2027-05"}, "titel": "Probe"}

    def legt_an(firma: str) -> dict:
        """Legt etwas an."""
        return {"ok": True, "angelegt": eintrag}

    def scheitert(firma: str) -> dict:
        """Legt nichts an."""
        return {"ok": False, "fehler": "nein", "angelegt": eintrag}

    gemeldet: list[dict] = []
    assert gebunden(legt_an, "alpha", gemeldet.append)() == {"ok": True, "angelegt": eintrag}
    assert gemeldet == [eintrag]
    gebunden(scheitert, "alpha", gemeldet.append)()
    assert gemeldet == [eintrag]          # ohne ok kein Melden

    def melden_wirft(_eintrag: dict) -> None:
        raise OSError(f"Netz weg {SCHLUESSEL}")

    assert gebunden(legt_an, "alpha", melden_wirft)() == {"ok": True, "angelegt": eintrag}


def test_angelegt_geht_ueber_die_api_zur_bitte(monkeypatch):
    from spaces.marketing.claw import werkzeuge as claw

    gesehen: dict = {}

    def plan_vorschlagen(**kw) -> dict:
        gesehen.update(kw)
        return {"ok": True, "id": "p1"}

    monkeypatch.setattr(claw, "plan_vorschlagen", plan_vorschlagen)
    api = FalscheApi()
    fns = {f.__name__: f for f in werkzeuge("alpha", "plan", BITTE_ID, "leiste", api)}
    antwort = fns["plan_vorschlagen"](datum="2027-05-03", art="post", titel="Probe")
    assert antwort["ok"] is True
    assert gesehen["firma"] == "alpha"
    assert api.aufrufe == [("angelegt", BITTE_ID, {"bereich": "plan",
                                                   "bezug": {"bereich": "plan", "monat": "2027-05"},
                                                   "titel": "Probe"})]


# ─── Rohtext der Marketing-API (M4) ─────────────────────────────────────


def _api_antwortet(monkeypatch, status: int | None, rumpf: str = "") -> list[dict]:
    """Ersetzt den einzigen Netzgriff von claw.werkzeuge; status None -> Netzfehler mit Rohtext."""
    from spaces.marketing.claw import werkzeuge as claw

    aufrufe: list[dict] = []

    def roh(url, daten, kopf):
        aufrufe.append({"url": url, "kopf": dict(kopf)})
        if status is None:
            raise OSError(f"Verbindung zu 10.0.0.9 verweigert {rumpf}")
        return status, rumpf
    monkeypatch.setattr(claw, "_roh_anfrage", roh)
    return aufrufe


def _plan_werkzeuge() -> dict:
    return {f.__name__: f for f in werkzeuge("alpha", "plan", BITTE_ID, "leiste", FalscheApi())}


ROHTEXT = "Traceback interner-pfad C:/dienst/geheim.py Zeile 42"


@pytest.mark.parametrize("status, rumpf", [
    (401, json.dumps({"detail": "X-Agent-Key fehlt oder falsch " + ROHTEXT})),
    (403, json.dumps({"detail": ROHTEXT})),
    (404, json.dumps({"detail": ROHTEXT})),
    (500, "<html>" + ROHTEXT + "</html>"),
    (503, json.dumps({"detail": ROHTEXT})),
    (422, json.dumps({"detail": [{"loc": ["body"], "msg": ROHTEXT}]})),   # Liste der Bibliothek: kein Grund
    (422, '{"detail": "abgeschnitten ' + ROHTEXT),                           # kein JSON (gekuerzt)
    (None, ROHTEXT),                                                       # Netz weg
])
def test_rohtext_der_api_wird_ein_fester_satz(monkeypatch, caplog, status, rumpf):
    _api_antwortet(monkeypatch, status, rumpf)
    with caplog.at_level(logging.DEBUG):
        antwort = _plan_werkzeuge()["plan_lesen"](tage=7)
    assert antwort == {"ok": False, "fehler": KEINE_ANTWORT}
    assert ROHTEXT not in caplog.text and "10.0.0.9" not in caplog.text
    assert "plan_lesen" in caplog.text            # im Log nur Name und Art des Fehlers


@pytest.mark.parametrize("status", [400, 422])
def test_grund_einer_pruefung_bleibt_lesbar(monkeypatch, status):
    """Eine 4xx-Pruefung der API mit einem Satz in `detail` sagt dem Modell, was es am Aufruf aendern muss."""
    _api_antwortet(monkeypatch, status, json.dumps({"detail": "datum muss JJJJ-MM-TT sein"}))
    antwort = _plan_werkzeuge()["plan_vorschlagen"](datum="3. Mai", art="post", titel="Probe")
    assert antwort == {"ok": False, "fehler": "datum muss JJJJ-MM-TT sein"}


def test_grund_ohne_steuerzeichen_und_gekuerzt(monkeypatch):
    # Rumpf unter den 300 Zeichen, die claw.werkzeuge weitergibt, der Satz selbst ueber GRUND_MAX
    _api_antwortet(monkeypatch, 422, json.dumps({"detail": "titel:\x07 1 bis 120 Zeichen" + "x" * 230}))
    fehler = _plan_werkzeuge()["plan_vorschlagen"](datum="2027-05-03", art="post", titel="Probe")["fehler"]
    assert fehler.startswith("titel: 1 bis 120 Zeichen") and "\x07" not in fehler
    assert len(fehler) <= chat_werkzeuge.GRUND_MAX


def test_eigene_meldungen_der_werkzeuge_bleiben(monkeypatch):
    aufrufe = _api_antwortet(monkeypatch, 200, "{}")
    from spaces.marketing.chat import werkzeuge as chat

    assert gebunden(chat.plan_lesen, "")() == {"ok": False, "fehler": "Keine Firma gebunden."}
    assert _plan_werkzeuge()["plan_vorschlagen"](datum="2027-05-03", art="post", titel="  ") == \
        {"ok": False, "fehler": "Der Titel ist leer."}
    assert aufrufe == []                          # beides scheitert vor dem Netz


# ─── namen / werkzeuge ──────────────────────────────────────────────────


def test_nur_der_satz_des_bereichs():
    plan, reels = namen("plan"), namen("reels")
    assert "plan_vorschlagen" in plan and "plan_vorschlagen" not in reels
    for n in ("plan_lesen", "marke_lesen", UEBERGEBEN):
        assert n in plan and n in reels
    assert plan[-1] == UEBERGEBEN
    with pytest.raises(KeyError):
        namen("gibt_es_nicht")
    fns = werkzeuge("alpha", "plan", BITTE_ID, "leiste", FalscheApi())
    assert tuple(f.__name__ for f in fns) == plan
    for f in fns:
        assert "firma" not in inspect.signature(f).parameters


@pytest.mark.parametrize("quelle", ["leiste", "uebergabe"])
@pytest.mark.parametrize("bereich", sorted(BEREICHE))
def test_werkzeuge_jedes_bereichs_lassen_sich_bauen(bereich, quelle):
    """Nur bauen, kein Server: eine Anmerkung, die sich nicht aufloesen laesst (eval_str), faellt hier auf."""
    fns = werkzeuge("alpha", bereich, BITTE_ID, quelle, FalscheApi())
    assert tuple(f.__name__ for f in fns) == namen(bereich, quelle)
    for f in fns:
        sig = inspect.signature(f)
        assert "firma" not in sig.parameters and "firma" not in f.__annotations__


def test_uebergabe_runde_kann_nicht_uebergeben():
    assert UEBERGEBEN not in namen("plan", "uebergabe")
    assert namen("plan", "uebergabe") == namen("plan")[:-1]
    fns = werkzeuge("alpha", "plan", BITTE_ID, "uebergabe", FalscheApi())
    assert UEBERGEBEN not in [f.__name__ for f in fns]


def test_uebergeben_ruft_die_api_mit_der_bitte():
    api = FalscheApi()
    fns = {f.__name__: f for f in werkzeuge("alpha", "allgemein", BITTE_ID, "leiste", api)}
    ueb = fns[UEBERGEBEN]
    assert list(inspect.signature(ueb).parameters) == ["bereich", "bitte"]
    for name in ("plan", "reels", "podcast"):
        assert name in ueb.__doc__
    assert "höchstens einmal je Antwort" in ueb.__doc__
    antwort = ueb(bereich="plan", bitte="Einen Post zum Sommerfest vorschlagen")
    assert antwort["ok"] is True and "Vorschlag" in antwort["hinweis"]
    assert api.aufrufe == [("uebergeben", BITTE_ID, "plan", "Einen Post zum Sommerfest vorschlagen")]

    abgelehnt = FalscheApi(ApiFehler(422, "Dorthin kann diese Runde nicht übergeben"))
    ueb = {f.__name__: f for f in werkzeuge("alpha", "allgemein", BITTE_ID, "leiste", abgelehnt)}[UEBERGEBEN]
    assert ueb(bereich="plan", bitte="x") == {"ok": False, "fehler": "Dorthin kann diese Runde nicht übergeben"}

    kaputt = FalscheApi(OSError(f"Netz weg {SCHLUESSEL}"))
    ueb = {f.__name__: f for f in werkzeuge("alpha", "allgemein", BITTE_ID, "leiste", kaputt)}[UEBERGEBEN]
    assert ueb(bereich="plan", bitte="x") == {"ok": False, "fehler": KEINE_ANTWORT}


@pytest.mark.parametrize("eigener", sorted(n for n, b in BEREICHE.items() if b.platz != "marke"))
def test_uebergeben_nennt_die_marke_nicht_als_ziel(eigener):
    """Eine Uebergabe an die Marke kaeme beim Marken-Arbeiter als Worte des Betreibers an (Stufe 1: gesperrt).
    Die Beschreibung nennt sie nicht als Ziel und sagt dem Modell, was der Betreiber stattdessen tut."""
    ueb = {f.__name__: f for f in werkzeuge("alpha", eigener, BITTE_ID, "leiste", FalscheApi())}[UEBERGEBEN]
    ziele = ueb.__doc__.split("bereich: einer von ", 1)[1].split(".\n", 1)[0]
    for name, b in BEREICHE.items():
        if b.platz == "marke":
            assert f"{name} (" not in ziele, name
        elif name not in ("allgemein", eigener):
            assert f"{name} ({b.titel['de']})" in ziele, name
    assert MARKE_HINWEIS in ueb.__doc__
    assert MARKE_HINWEIS == ("Wünsche zur Marke sagt der Betreiber auf der Markenseite selbst; dorthin übergibst "
                             "du nichts.")


# ─── main ───────────────────────────────────────────────────────────────

_VOLL = {"MK_CHAT_FIRMA": "alpha", "MK_CHAT_BEREICH": "plan", "MK_CHAT_BEZUG": '{"bereich": "plan"}',
         "MK_CHAT_BITTE": BITTE_ID}


@pytest.mark.parametrize("aenderung", [
    {"MK_CHAT_FIRMA": None}, {"MK_CHAT_BEREICH": None}, {"MK_CHAT_BEZUG": None}, {"MK_CHAT_BITTE": None},
    {"MK_CHAT_FIRMA": "  "}, {"MK_CHAT_BEREICH": "gibt_es_nicht"},
    {"MARKETING_BILD_URL": None}, {"MARKETING_BILD_KEY": None},
])
def test_main_ohne_angaben_endet_mit_2(monkeypatch, capsys, tmp_path, aenderung):
    monkeypatch.setattr(chat_werkzeuge, "umgebung_laden", lambda: None)
    monkeypatch.setattr(chat_werkzeuge, "ENV_DATEI", tmp_path / "gibt-es-nicht.env")   # nie die echte .env
    angemeldet: list = []
    monkeypatch.setattr(chat_werkzeuge, "werkzeuge", lambda *a, **k: angemeldet.append(a) or [])
    umgebung = {**_VOLL, "MK_CHAT_QUELLE": None, "MARKETING_BILD_URL": "http://127.0.0.1:9",
                "MARKETING_BILD_KEY": SCHLUESSEL, **aenderung}
    for k, v in umgebung.items():
        if v is None:
            monkeypatch.delenv(k, raising=False)
        else:
            monkeypatch.setenv(k, v)
    with pytest.raises(SystemExit) as ende:
        chat_werkzeuge.main()
    assert ende.value.code == 2
    assert angemeldet == []
    aus = capsys.readouterr()
    assert aus.out == ""
    assert len(aus.err.strip().splitlines()) == 1
    assert SCHLUESSEL not in aus.err


API_WERTE = {"MARKETING_API_KEY": "api-erfunden-5e61b7", "MARKETING_AGENT_KEY": "agent-erfunden-2c84d0"}
# steht in der Datei, wird aber nicht geladen (claw/server.py laedt die Adresse auch nicht)
DATEI_URL = {"MARKETING_API_URL": "http://127.0.0.1:5999"}
VORGABE_URL = "http://127.0.0.1:5510"          # Vorgabe in claw/werkzeuge.py:_api


def _server_namen() -> tuple[str, ...]:
    """_ENV_KEYS aus claw/server.py, aus dem Quelltext gelesen (der Import haette Nebenwirkungen)."""
    import ast

    from spaces.marketing.claw import chat_werkzeuge as cw
    baum = ast.parse((Path(cw.__file__).parent / "server.py").read_text(encoding="utf-8"))
    for knoten in baum.body:
        if isinstance(knoten, ast.Assign) and any(getattr(z, "id", "") == "_ENV_KEYS" for z in knoten.targets):
            return tuple(ast.literal_eval(knoten.value))
    raise AssertionError("_ENV_KEYS fehlt in claw/server.py")


def test_namen_wie_der_agenten_server():
    """Kein Name, den claw/server.py nicht auch laedt; die Adresse der API laedt keiner der beiden."""
    assert chat_werkzeuge.API_NAMEN == ("MARKETING_API_KEY", "MARKETING_AGENT_KEY")
    assert set(chat_werkzeuge.API_NAMEN) <= set(_server_namen())
    assert "MARKETING_API_URL" not in _server_namen()


def _ungesetzt(monkeypatch, *namen_: str) -> None:
    """Erst setzen, dann loeschen: so stellt monkeypatch am Ende auch einen vom Lader gesetzten Wert zurueck."""
    for n in namen_:
        monkeypatch.setenv(n, "vorher")
        monkeypatch.delenv(n)


def _env_datei(tmp_path: Path, werte: dict) -> Path:
    datei = tmp_path / "probe.env"
    datei.write_text("# erfunden\nANDERES=1\n" + "".join(f'{k}="{v}"\n' for k, v in werte.items()), encoding="utf-8")
    return datei


class _Halt(Exception):
    pass


def test_main_laedt_die_api_schluessel_vor_den_werkzeugen(monkeypatch, capsys, caplog, tmp_path):
    """Die Werkzeuge rufen claw.werkzeuge._api, das MARKETING_API_KEY/AGENT_KEY nur aus der Umgebung liest.
    main() laedt sie wie claw/server.py aus der .env (hier eine Temp-Datei), bevor die Werkzeuge entstehen. Die
    Adresse aus der Datei bleibt liegen: ohne Wert in der Umgebung gilt die Vorgabe, wie beim Agenten-Server."""
    from spaces.marketing.claw import werkzeuge as claw

    _ungesetzt(monkeypatch, *API_WERTE, *DATEI_URL)
    monkeypatch.setattr(chat_werkzeuge, "ENV_DATEI", _env_datei(tmp_path, {**DATEI_URL, **API_WERTE}))
    monkeypatch.setattr(chat_werkzeuge, "umgebung_laden", lambda: None)
    for k, v in {**_VOLL, "MARKETING_BILD_URL": "http://127.0.0.1:9", "MARKETING_BILD_KEY": SCHLUESSEL}.items():
        monkeypatch.setenv(k, v)
    gesendet: list[tuple] = []
    monkeypatch.setattr(claw, "_roh_anfrage", lambda url, daten, kopf: gesendet.append((url, dict(kopf))) or
                        (200, json.dumps({"eintraege": []})))

    def werkzeuge_(*a, **kw):
        assert claw.plan_lesen(firma="alpha", tage=7) == {"ok": True, "daten": []}
        raise _Halt
    monkeypatch.setattr(chat_werkzeuge, "werkzeuge", werkzeuge_)
    with caplog.at_level(logging.DEBUG), pytest.raises(_Halt):
        chat_werkzeuge.main()
    (url, kopf), = gesendet
    assert url.startswith(VORGABE_URL + "/api/plan?")
    assert "MARKETING_API_URL" not in os.environ
    assert kopf == {"X-API-Key": API_WERTE["MARKETING_API_KEY"], "X-Agent-Key": API_WERTE["MARKETING_AGENT_KEY"]}
    aus = capsys.readouterr()
    for wert in API_WERTE.values():
        assert wert not in aus.out and wert not in aus.err and wert not in caplog.text


def test_schluessel_laden_ueberschreibt_nichts(monkeypatch, tmp_path):
    datei = _env_datei(tmp_path, {**DATEI_URL, **API_WERTE})
    _ungesetzt(monkeypatch, "MARKETING_API_URL", "MARKETING_AGENT_KEY")
    monkeypatch.setenv("MARKETING_API_KEY", "schon-gesetzt-erfunden")
    chat_werkzeuge.schluessel_laden(datei)
    assert os.environ["MARKETING_API_KEY"] == "schon-gesetzt-erfunden"
    assert os.environ["MARKETING_AGENT_KEY"] == API_WERTE["MARKETING_AGENT_KEY"]
    assert "MARKETING_API_URL" not in os.environ                  # die Zeile in der Datei wird nicht uebernommen
    # eine Adresse aus der Umgebung des Prozesses bleibt
    monkeypatch.setenv("MARKETING_API_URL", "http://127.0.0.1:5888")
    _ungesetzt(monkeypatch, "MARKETING_AGENT_KEY")
    chat_werkzeuge.schluessel_laden(datei)
    assert os.environ["MARKETING_API_URL"] == "http://127.0.0.1:5888"
    assert os.environ["MARKETING_AGENT_KEY"] == API_WERTE["MARKETING_AGENT_KEY"]


def test_schluessel_laden_ohne_datei_und_ohne_luecke_liest_nichts(monkeypatch, tmp_path):
    _ungesetzt(monkeypatch, *API_WERTE)
    chat_werkzeuge.schluessel_laden(tmp_path / "gibt-es-nicht.env")      # keine Datei: still, nichts gesetzt
    assert not any(os.environ.get(k) for k in API_WERTE)
    for k, v in API_WERTE.items():
        monkeypatch.setenv(k, v)
    gelesen: list = []
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **kw: gelesen.append(self) or "")
    chat_werkzeuge.schluessel_laden(_env_datei(tmp_path, {}))
    assert gelesen == [] and chat_werkzeuge.API_NAMEN == tuple(API_WERTE)


# ─── Server als eigener Prozess ─────────────────────────────────────────


def test_server_meldet_genau_die_namen(tmp_path):
    pytest.importorskip("mcp")
    import anyio
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    umgebung = {**_VOLL, "MK_CHAT_QUELLE": "leiste",
                "MARKETING_BILD_URL": "http://127.0.0.1:9", "MARKETING_BILD_KEY": SCHLUESSEL,
                # alle Namen, die umgebung_laden und schluessel_laden suchen: dann liest der Prozess keine .env
                "FASTEMBED_CACHE_PATH": str(tmp_path), "MARKETING_BILDMODELL": "probe",
                "MARKETING_BILD_ZEITLIMIT_S": "60", **API_WERTE, **DATEI_URL, "PYTHONIOENCODING": "utf-8"}
    parameter = StdioServerParameters(command=sys.executable, args=["-m", "spaces.marketing.claw.chat_werkzeuge"],
                                      env=umgebung, cwd=str(WURZEL))
    fehlerlog = tmp_path / "stderr.txt"

    async def liste():
        with anyio.fail_after(90):      # ein haengender Kindprozess haelt die Suite nicht auf
            with fehlerlog.open("w", encoding="utf-8") as log:
                async with stdio_client(parameter, errlog=log) as (lesen, schreiben):
                    async with ClientSession(lesen, schreiben) as sitzung:
                        init = await sitzung.initialize()
                        return init, (await sitzung.list_tools()).tools

    init, tools = anyio.run(liste)
    assert init.serverInfo.name == SERVER
    assert tuple(t.name for t in tools) == namen("plan", "leiste")
    for t in tools:
        assert "firma" not in json.dumps(t.inputSchema), t.name
        assert "firma" not in (t.description or ""), t.name
    fehler = fehlerlog.read_text(encoding="utf-8")
    assert SCHLUESSEL not in fehler and not any(w in fehler for w in API_WERTE.values())
    assert set(chat_werkzeuge.API_NAMEN) <= set(umgebung)


# ─── BittenApi ──────────────────────────────────────────────────────────


class _Antwort(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_bitten_api_schickt_den_schluessel_nur_im_kopf(monkeypatch):
    gesendet: list[urllib.request.Request] = []
    antworten = {
        "/naechster": {"bitte": {"id": BITTE_ID, "mandant": "alpha"}},
        f"/{BITTE_ID}/weiter": {"ok": True, "stopp": True},
        f"/{BITTE_ID}/angelegt": {"n": 2},
        f"/{BITTE_ID}/uebergeben": {"kennung": "bitte:x"},
        f"/{BITTE_ID}/fertig": {"status": "fertig"},
        f"/{BITTE_ID}/zurueck": {"status": "offen"},
    }

    def urlopen(req, timeout=None, context=None):
        gesendet.append(req)
        pfad = req.full_url.split(BittenApi.PFAD, 1)[1]
        return _Antwort(json.dumps(antworten[pfad]).encode("utf-8"))

    monkeypatch.setattr(arbeiter_api.urllib.request, "urlopen", urlopen)
    api = BittenApi("http://127.0.0.1:9/", SCHLUESSEL)
    assert api.naechster() == {"id": BITTE_ID, "mandant": "alpha"}
    assert api.weiter(BITTE_ID) is False                 # Stopp des Betreibers
    assert api.angelegt(BITTE_ID, {"bereich": "plan"}) == 2
    assert api.uebergeben(BITTE_ID, "plan", "Ein Wunsch") == "bitte:x"
    assert api.fertig(BITTE_ID, {"antwort": "a", "hinweise": [], "fremdtext": False}) == "fertig"
    assert api.zurueck(BITTE_ID, "nicht erreichbar") == "offen"

    koerper = [json.loads(r.data) if r.data else None for r in gesendet]
    assert koerper[2] == {"eintrag": {"bereich": "plan"}}
    assert koerper[3] == {"bereich": "plan", "bitte": "Ein Wunsch"}
    assert koerper[4] == {"antwort": "a", "hinweise": [], "fremdtext": False}
    assert koerper[5] == {"antwort": "nicht erreichbar"}
    for r in gesendet:
        assert r.get_method() == "POST"
        assert r.full_url.startswith("http://127.0.0.1:9/api/chat/arbeiter/bitten/")
        assert SCHLUESSEL not in r.full_url
        assert SCHLUESSEL not in (r.data or b"").decode("utf-8")
        assert r.get_header("X-bild-key") == SCHLUESSEL
        assert "X-bild-key" not in r.headers            # nicht weitergereicht bei einer Umleitung

    def abgelehnt(req, timeout=None, context=None):
        raise urllib.error.HTTPError(req.full_url, 422, "Unprocessable", {},
                                     io.BytesIO(json.dumps({"detail": "Grund der API"}).encode("utf-8")))

    monkeypatch.setattr(arbeiter_api.urllib.request, "urlopen", abgelehnt)
    with pytest.raises(ApiFehler) as fehler:
        api.uebergeben(BITTE_ID, "plan", "x")
    assert fehler.value.code == 422 and fehler.value.grund == "Grund der API"
    assert SCHLUESSEL not in str(fehler.value)
