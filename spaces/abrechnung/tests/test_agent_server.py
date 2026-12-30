"""Tests fuer den stdio-Server des Abrechnungs-Agenten (Pipeline Teil C, Aufgabe 4).

In-Prozess ueber `Server.antwort` mit Woerterbuch-Attrappe oder dem echten Dienst (`TestClient`, als
Agent), dazu ein echter Prozess ueber stdio ohne `PYTHONIOENCODING` gegen eine HTTP-Attrappe.
Alle Werte sind erfunden; der Schluessel hat nur die Form (`vmk_` + 43 x `A`)."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from spaces.abrechnung.agent import server as server_modul
from spaces.abrechnung.agent.anschluss import (
    CA_DATEI_VAR,
    NICHT_EINGERICHTET,
    NICHT_ERREICHBAR,
    SCHLUESSEL_DATEI_VAR,
    URL_VAR,
    Einstellung,
)
from spaces.abrechnung.agent.server import KEIN_AGENT, PROTOKOLLE, Server
from spaces.abrechnung.agent.werkzeuge import INTERN, NAMEN
from spaces.abrechnung.tests.test_agent_werkzeuge import Attrappe, Dienst

WURZEL = Path(__file__).resolve().parents[3]
SCHLUESSEL = "vmk_" + "A" * 43
A1 = "a" * 32
ICH_AGENT = {"name": "Agent", "art": "agent", "darf": ["lesen", "angebot_entwerfen"]}
ICH_MENSCH = {"name": "Betreiber", "art": "mensch", "darf": ["lesen", "angebot_entwerfen", "angebot_senden"]}
LOG_ZEILE = re.compile(r"abrechnung-agent werkzeug=[a-z_?]+ ergebnis=(ok|abgelehnt|intern) dauer_ms=\d+")

ZEILE = {"schluessel": "beratung", "menge_hundertstel": 100}
ARGUMENTE = {
    "preisliste_lesen": {},
    "projekt_lesen": {"slug": "probe-projekt"},
    "kontakt_lesen": {"kontakt_ref": "k-1"},
    "angebote_lesen": {},
    "angebotsentwurf_anlegen": {"projekt_ref": "probe-projekt", "zeilen": [ZEILE]},
    "angebotsentwurf_aendern": {"angebot_id": A1, "version": 1, "projekt_ref": "probe-projekt", "zeilen": [ZEILE]},
    "mails_pruefen": {},
    "projekte_auflisten": {},
}


# --- Hilfen -----------------------------------------------------------------------------------------

@pytest.fixture()
def umgebung(tmp_path: Path) -> dict[str, str]:
    datei = tmp_path / "agent.schluessel"
    datei.write_text(SCHLUESSEL + "\n", encoding="ascii")
    return {URL_VAR: "http://127.0.0.1:9", SCHLUESSEL_DATEI_VAR: str(datei)}


def zeile(methode: str, params: object = None, nummer: object = 1) -> str:
    nachricht: dict[str, object] = {"jsonrpc": "2.0", "id": nummer, "method": methode}
    if params is not None:
        nachricht["params"] = params
    return json.dumps(nachricht, ensure_ascii=False)


def aufruf(server: Server, name: str, argumente: object, nummer: int = 1) -> dict:
    antwort = server.antwort(zeile("tools/call", {"name": name, "arguments": argumente}, nummer))
    assert antwort is not None and antwort.isascii()
    daten = json.loads(antwort)
    assert daten["id"] == nummer and set(daten["result"]) == {"content", "isError"}
    assert len(daten["result"]["content"]) == 1 and daten["result"]["content"][0]["type"] == "text"
    return daten["result"]


def text(ergebnis: dict) -> str:
    return ergebnis["content"][0]["text"]


def mit_attrappe(umgebung: dict[str, str], attrappe: Attrappe) -> Server:
    return Server(umgebung, senden_bauen=lambda e: attrappe.senden)


# --- Ablauf wie Claude Code -------------------------------------------------------------------------

def test_ablauf_wie_claude_code(umgebung: dict[str, str]) -> None:
    dienst = Dienst()
    gebaut: list[Einstellung] = []

    def bauen(e: Einstellung):
        gebaut.append(e)
        return dienst.sender

    server = Server(umgebung, senden_bauen=bauen)
    zeilen = [
        zeile("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                             "clientInfo": {"name": "claude-code", "version": "0"}}, 0),
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        zeile("tools/list", None, 1),
        zeile("tools/call", {"name": "preisliste_lesen", "arguments": {}}, 2),
    ]
    antworten = [a for a in (server.antwort(z) for z in zeilen) if a is not None]

    assert len(antworten) == 3 and all(a.isascii() and "\n" not in a for a in antworten)
    init, liste, ruf = (json.loads(a) for a in antworten)
    assert init == {"jsonrpc": "2.0", "id": 0, "result": {
        "protocolVersion": "2025-06-18", "capabilities": {"tools": {}},
        "serverInfo": {"name": "abrechnung", "version": "1"}}}
    assert [w["name"] for w in liste["result"]["tools"]] == list(NAMEN)
    assert ruf["id"] == 2 and ruf["result"]["isError"] is False
    preisliste = json.loads(ruf["result"]["content"][0]["text"])
    assert preisliste["fassung"]["positionen"]
    assert gebaut and gebaut[0].url == "http://127.0.0.1:9"
    assert dienst.sender.status == [200, 200]       # /v1/ich, dann /v1/preisliste


@pytest.mark.parametrize("version, erwartet", [
    ("2024-11-05", "2024-11-05"), ("2025-03-26", "2025-03-26"), ("2025-06-18", "2025-06-18"),
    # unbekannt -> die neueste unterstuetzte Fassung
    ("2099-01-01", "2025-06-18"), ("2024-01-01", "2025-06-18"), (None, "2025-06-18"), (17, "2025-06-18"),
])
def test_protokoll_version(version: object, erwartet: str) -> None:
    assert PROTOKOLLE == ("2024-11-05", "2025-03-26", "2025-06-18")
    antwort = Server({}).antwort(zeile("initialize", {"protocolVersion": version}, 5))
    assert antwort is not None
    assert json.loads(antwort)["result"]["protocolVersion"] == erwartet


def test_jsonrpc_ränder() -> None:
    server = Server({})
    assert server.antwort(json.dumps({"jsonrpc": "2.0", "method": "notifications/cancelled",
                                      "params": {"requestId": 1}})) is None
    assert server.antwort("   ") is None
    assert json.loads(server.antwort(zeile("ping", None, "p1"))) == {"jsonrpc": "2.0", "id": "p1", "result": {}}
    unbekannt = json.loads(server.antwort(zeile("resources/list", None, 7)))
    assert unbekannt["id"] == 7 and unbekannt["error"]["code"] == -32601
    kaputt = json.loads(server.antwort("{kein json"))
    assert kaputt["id"] is None and kaputt["error"]["code"] == -32700
    ungueltig = json.loads(server.antwort(zeile("tools/call", [], 8)))
    assert ungueltig["id"] == 8 and ungueltig["error"]["code"] == -32602
    assert json.loads(server.antwort("[1, 2]"))["error"]["code"] == -32600
    # Antwort des Aufrufers auf eine eigene Anfrage: keine Antwort darauf.
    assert server.antwort(json.dumps({"jsonrpc": "2.0", "id": 3, "result": {}})) is None


@pytest.mark.parametrize("tief", ["[" * 100000, '{"a":' * 100000, "[" * 100000 + "]" * 100000],
                         ids=["liste-offen", "objekt-offen", "liste-zu"])
def test_tief_verschachtelte_zeile_ist_kaputt(tief: str, capfd: pytest.CaptureFixture[str]) -> None:
    server = Server({})
    antwort = server.antwort(tief)
    assert antwort is not None
    assert json.loads(antwort) == {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
    assert json.loads(server.antwort(zeile("ping", None, 9))) == {"jsonrpc": "2.0", "id": 9, "result": {}}
    assert capfd.readouterr().err == ""


class _Ein:
    def __init__(self, zeilen: list[bytes], ende: BaseException | None = None) -> None:
        self.zeilen, self.ende = list(zeilen), ende

    def readline(self) -> bytes:
        if self.zeilen:
            return self.zeilen.pop(0)
        if self.ende is not None:
            raise self.ende
        return b""


class _Aus:
    def __init__(self) -> None:
        self.daten = b""

    def write(self, b: bytes) -> int:
        self.daten += b
        return len(b)

    def flush(self) -> None:
        pass


class _Strom:
    def __init__(self, puffer: object) -> None:
        self.buffer = puffer


def _main(monkeypatch: pytest.MonkeyPatch, zeilen: list[bytes],
          ende: BaseException | None = None) -> tuple[int, bytes]:
    aus = _Aus()
    monkeypatch.setattr(sys, "stdin", _Strom(_Ein(zeilen, ende)))
    monkeypatch.setattr(sys, "stdout", _Strom(aus))
    monkeypatch.setattr(server_modul.os, "environ", {})
    return server_modul.main(), aus.daten


def test_main_letzte_sperre_bei_fehler_in_antwort(monkeypatch: pytest.MonkeyPatch,
                                                 capfd: pytest.CaptureFixture[str]) -> None:
    echt = Server.antwort

    def antwort(self: Server, z: str) -> str | None:
        if "kaputt" in z:
            raise RuntimeError("geheim-123")
        return echt(self, z)

    monkeypatch.setattr(Server, "antwort", antwort)
    code, daten = _main(monkeypatch, [zeile("ping", {"x": "kaputt"}, 1).encode() + b"\n",
                                      zeile("ping", None, 2).encode() + b"\n"])
    assert code == 0
    assert [json.loads(z) for z in daten.decode("ascii").splitlines()] == [
        {"jsonrpc": "2.0", "id": None, "error": {"code": -32603, "message": "Internal error"}},
        {"jsonrpc": "2.0", "id": 2, "result": {}}]
    assert "geheim-123" not in daten.decode("ascii") + capfd.readouterr().err


def test_main_strg_c_endet_still(monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]) -> None:
    code, daten = _main(monkeypatch, [zeile("ping", None, 1).encode() + b"\n"], KeyboardInterrupt())
    assert code == 130
    assert daten == b'{"jsonrpc":"2.0","id":1,"result":{}}\n'
    assert capfd.readouterr().err == ""


# --- Review Focus 2: nur ein Agent-Schluessel -------------------------------------------------------

def test_kein_agent_schluessel_sperrt_alles(umgebung: dict[str, str], capfd: pytest.CaptureFixture[str]) -> None:
    attrappe = Attrappe({("GET", "/v1/ich"): (200, ICH_MENSCH)})
    server = mit_attrappe(umgebung, attrappe)
    assert set(ARGUMENTE) == set(NAMEN)

    for nummer, name in enumerate(NAMEN, start=1):
        ergebnis = aufruf(server, name, ARGUMENTE[name], nummer)
        assert ergebnis["isError"] is True and text(ergebnis) == KEIN_AGENT, name

    assert attrappe.anfragen and set(attrappe.anfragen) == {("GET", "/v1/ich", None)}
    log = capfd.readouterr().err.splitlines()
    assert len(log) == len(NAMEN) and all(LOG_ZEILE.fullmatch(z) and "ergebnis=abgelehnt" in z for z in log)


@pytest.mark.parametrize("ich, erwartet", [
    ({"name": "Agent"}, NICHT_ERREICHBAR),                # ohne `art`: Antwort in falscher Form
    ({"name": "Agent", "art": "Agent"}, KEIN_AGENT),       # Gross-/Kleinschreibung zaehlt
    ({"name": "Agent", "art": "dienst"}, KEIN_AGENT),
    ({"name": "Agent", "art": 1}, NICHT_ERREICHBAR),
    (["agent"], NICHT_ERREICHBAR),
    (None, NICHT_ERREICHBAR),
])
def test_ich_ohne_art_agent_sperrt(umgebung: dict[str, str], ich: object, erwartet: str) -> None:
    attrappe = Attrappe({("GET", "/v1/ich"): (200, ich), ("GET", "/v1/angebote"): (200, [])})
    ergebnis = aufruf(mit_attrappe(umgebung, attrappe), "angebote_lesen", {})
    assert ergebnis["isError"] is True and text(ergebnis) == erwartet
    assert [a[1] for a in attrappe.anfragen] == ["/v1/ich"]


def test_agent_pruefung_einmal_je_prozess(umgebung: dict[str, str]) -> None:
    attrappe = Attrappe({("GET", "/v1/ich"): (200, ICH_AGENT), ("GET", "/v1/angebote"): (200, [])})
    server = mit_attrappe(umgebung, attrappe)
    for nummer in range(3):
        assert aufruf(server, "angebote_lesen", {}, nummer)["isError"] is False
    assert [a[1] for a in attrappe.anfragen] == ["/v1/ich", "/v1/angebote", "/v1/angebote", "/v1/angebote"]


def test_neuer_schluessel_wird_neu_geprueft(umgebung: dict[str, str]) -> None:
    """Die Datei wird je Aufruf neu gelesen; ein getauschter Schluessel gilt erst nach neuem `/v1/ich`."""
    attrappe = Attrappe({("GET", "/v1/ich"): (200, ICH_AGENT), ("GET", "/v1/angebote"): (200, [])})
    server = mit_attrappe(umgebung, attrappe)
    assert aufruf(server, "angebote_lesen", {})["isError"] is False

    Path(umgebung[SCHLUESSEL_DATEI_VAR]).write_text("vmk_" + "B" * 43 + "\r\n", encoding="ascii")
    attrappe.antworten[("GET", "/v1/ich")] = (200, ICH_MENSCH)
    ergebnis = aufruf(server, "angebote_lesen", {}, 2)
    assert ergebnis["isError"] is True and text(ergebnis) == KEIN_AGENT
    assert [a[1] for a in attrappe.anfragen] == ["/v1/ich", "/v1/angebote", "/v1/ich"]


def test_fehler_bei_ich_wird_neu_versucht(umgebung: dict[str, str]) -> None:
    attrappe = Attrappe({("GET", "/v1/ich"): (503, {}), ("GET", "/v1/angebote"): (200, [])})
    server = mit_attrappe(umgebung, attrappe)
    ergebnis = aufruf(server, "angebote_lesen", {})
    assert ergebnis["isError"] is True and text(ergebnis) == NICHT_ERREICHBAR

    attrappe.antworten[("GET", "/v1/ich")] = (200, ICH_AGENT)
    assert aufruf(server, "angebote_lesen", {}, 2)["isError"] is False
    assert aufruf(server, "angebote_lesen", {}, 3)["isError"] is False
    assert [a[1] for a in attrappe.anfragen] == ["/v1/ich", "/v1/ich", "/v1/angebote", "/v1/angebote"]


# --- Ohne Einstellung -------------------------------------------------------------------------------

def test_ohne_einstellung_liste_ja_aufruf_nein() -> None:
    gebaut: list[Einstellung] = []
    server = Server({}, senden_bauen=lambda e: gebaut.append(e))  # type: ignore[arg-type,return-value]

    liste = json.loads(server.antwort(zeile("tools/list")))
    assert [w["name"] for w in liste["result"]["tools"]] == list(NAMEN) and len(NAMEN) == 8

    ergebnis = aufruf(server, "preisliste_lesen", {}, 2)
    assert ergebnis["isError"] is True
    assert text(ergebnis) == NICHT_EINGERICHTET.format(name="ABRECHNUNG_AGENT_URL")
    assert gebaut == []


def test_ungueltige_einstellung_nennt_nur_den_namen(tmp_path: Path) -> None:
    server = Server({URL_VAR: "http://127.0.0.1:9", SCHLUESSEL_DATEI_VAR: str(tmp_path / "x.schluessel"),
                     CA_DATEI_VAR: str(tmp_path / "fehlt.pem")})
    ergebnis = aufruf(server, "preisliste_lesen", {})
    assert text(ergebnis) == NICHT_EINGERICHTET.format(name=CA_DATEI_VAR)
    assert str(tmp_path) not in json.dumps(ergebnis)


# --- Review Focus 3: Fehler beenden den Server nicht -----------------------------------------------

def test_server_ueberlebt_fehler(umgebung: dict[str, str], capfd: pytest.CaptureFixture[str]) -> None:
    attrappe = Attrappe({("GET", "/v1/ich"): (200, ICH_AGENT), ("GET", "/v1/preisliste"): (200, {
        "fassung": None, "pakete": []})})
    zuerst = [True]

    def senden(methode: str, pfad: str, rumpf: bytes | None) -> tuple[int, bytes]:
        if pfad == "/v1/preisliste" and zuerst[0]:
            zuerst[0] = False
            raise RuntimeError("geheim-123")
        return attrappe.senden(methode, pfad, rumpf)

    server = Server(umgebung, senden_bauen=lambda e: senden)
    eins = server.antwort(zeile("tools/call", {"name": "preisliste_lesen", "arguments": {}}, 1))
    zwei = server.antwort(zeile("tools/call", {"name": "preisliste_lesen", "arguments": {}}, 2))

    assert eins is not None and zwei is not None
    r1, r2 = json.loads(eins)["result"], json.loads(zwei)["result"]
    assert r1["isError"] is True and text(r1) == INTERN
    assert r2["isError"] is False and json.loads(text(r2)) == {"fassung": None, "pakete": []}
    aus = capfd.readouterr()
    assert "geheim-123" not in eins + zwei + aus.out + aus.err
    assert "Traceback" not in aus.err
    log = aus.err.splitlines()
    assert [LOG_ZEILE.fullmatch(z) is not None for z in log] == [True, True]
    assert "ergebnis=intern" in log[0] and "ergebnis=ok" in log[1]


@pytest.mark.parametrize("fehler", [RuntimeError("geheim-123"), ValueError("geheim-123"), KeyError("geheim-123")])
def test_fehler_beim_bauen_des_senders_ist_intern(umgebung: dict[str, str], fehler: Exception,
                                                   capfd: pytest.CaptureFixture[str]) -> None:
    def bauen(e: Einstellung):
        raise fehler

    ergebnis = aufruf(Server(umgebung, senden_bauen=bauen), "angebote_lesen", {})
    assert ergebnis["isError"] is True and text(ergebnis) == INTERN
    aus = capfd.readouterr()
    assert "geheim-123" not in aus.out + aus.err


def test_unerwarteter_fehler_in_antwort_bleibt_jsonrpc(monkeypatch: pytest.MonkeyPatch,
                                                      capfd: pytest.CaptureFixture[str]) -> None:
    def kaputt() -> list[dict]:
        raise RuntimeError("geheim-123")

    monkeypatch.setattr(server_modul, "katalog", kaputt)
    antwort = Server({}).antwort(zeile("tools/list", None, 4))
    assert antwort is not None
    daten = json.loads(antwort)
    assert daten["id"] == 4 and daten["error"]["code"] == -32603
    aus = capfd.readouterr()
    assert "geheim-123" not in antwort + aus.out + aus.err


def test_abgelehnt_intern_zaehlt_im_log_als_intern(umgebung: dict[str, str], monkeypatch: pytest.MonkeyPatch,
                                                   capfd: pytest.CaptureFixture[str]) -> None:
    """`werkzeuge` macht aus einem inneren `ValueError` ein `Abgelehnt(INTERN)`; das ist ein Fehler hier,
    keine Ablehnung, und zaehlt im Log als `intern`."""
    def ausfuehren(*args: object, **kwargs: object) -> str:
        raise server_modul.Abgelehnt(INTERN)

    monkeypatch.setattr(server_modul, "ausfuehren", ausfuehren)
    attrappe = Attrappe({("GET", "/v1/ich"): (200, ICH_AGENT)})
    ergebnis = aufruf(mit_attrappe(umgebung, attrappe), "angebote_lesen", {})
    assert ergebnis["isError"] is True and text(ergebnis) == INTERN
    log = capfd.readouterr().err.splitlines()
    assert len(log) == 1 and re.fullmatch(r"abrechnung-agent werkzeug=angebote_lesen ergebnis=intern dauer_ms=\d+",
                                          log[0])


# --- Log --------------------------------------------------------------------------------------------

def test_log_ohne_inhalt(umgebung: dict[str, str], capfd: pytest.CaptureFixture[str]) -> None:
    attrappe = Attrappe({("GET", "/v1/ich"): (200, ICH_AGENT),
                         ("POST", "/v1/angebote"): (201, {"id": A1, "stand": "entwurf", "version": 1})})
    ergebnis = aufruf(mit_attrappe(umgebung, attrappe), "angebotsentwurf_anlegen",
                      {"projekt_ref": "probe-projekt", "zeilen": [ZEILE]})
    assert ergebnis["isError"] is False

    aus = capfd.readouterr()
    log = aus.err.splitlines()
    assert len(log) == 1
    assert re.fullmatch(r"abrechnung-agent werkzeug=angebotsentwurf_anlegen ergebnis=ok dauer_ms=\d+", log[0])
    assert "probe-projekt" not in aus.err and SCHLUESSEL not in aus.err and "127.0.0.1" not in aus.err
    assert aus.out == ""


def test_log_nennt_fremden_werkzeugnamen_nicht(umgebung: dict[str, str], capfd: pytest.CaptureFixture[str]) -> None:
    attrappe = Attrappe({("GET", "/v1/ich"): (200, ICH_AGENT)})
    ergebnis = aufruf(mit_attrappe(umgebung, attrappe), "angebot_senden\nergebnis=ok geheim", {})
    assert ergebnis["isError"] is True
    log = capfd.readouterr().err.splitlines()
    assert log == [log[0]] and re.fullmatch(r"abrechnung-agent werkzeug=\? ergebnis=abgelehnt dauer_ms=\d+", log[0])


# --- Echter Prozess ueber stdio ---------------------------------------------------------------------

SCHWIERIG = "Prüfung → ✅ „Zitat“"
LANG = "Leistung " + ("äöü → 🚀 " * 9000)   # deutlich ueber 64 KB in einer Antwortzeile


class _Abrechnung(BaseHTTPRequestHandler):
    kopf: list[str] = []

    def _send(self, payload: object) -> None:
        roh = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(roh)))
        self.end_headers()
        self.wfile.write(roh)

    def do_GET(self) -> None:  # noqa: N802
        type(self).kopf.append(self.headers.get("Authorization", ""))
        if self.path == "/v1/ich":
            self._send(ICH_AGENT)
        elif self.path == "/v1/preisliste":
            self._send({"fassung": {"id": "f1", "gueltig_ab": "2026-12-01", "positionen": [
                {"schluessel": "pruefung", "name": SCHWIERIG, "einheit": "Stunde", "preis_cent": 100, "text": LANG}]},
                "pakete": []})
        else:
            self.send_error(404)

    def log_message(self, *args: object) -> None:
        pass


def test_stdio_robust(tmp_path: Path) -> None:
    _Abrechnung.kopf = []
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Abrechnung)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    datei = tmp_path / "agent.schluessel"
    datei.write_text(SCHLUESSEL + "\n", encoding="ascii")
    # Nur was Windows braucht, plus die drei Variablen: KEIN PYTHONIOENCODING, KEIN PYTHONUTF8.
    env = {name: os.environ[name] for name in ("PATH", "SYSTEMROOT") if name in os.environ}
    env.update({URL_VAR: f"http://127.0.0.1:{httpd.server_address[1]}", SCHLUESSEL_DATEI_VAR: str(datei),
                CA_DATEI_VAR: ""})
    zeilen = [
        zeile("initialize", {"protocolVersion": "2025-06-18"}, 0),
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        zeile("tools/call", {"name": "preisliste_lesen", "arguments": {}}, 1),
        "kein json",
        "\udcff",                                                    # wird beim Kodieren zum rohen Byte 0xFF
        "[" * 100000,
        zeile("tools/call", {"name": "projekt_lesen", "arguments": {"slug": "Prüfung → ✅"}}, 2),
        zeile("ping", None, 3),
    ]
    try:
        lauf = subprocess.run([sys.executable, "-m", "spaces.abrechnung.agent.server"],
                              input=("\n".join(zeilen) + "\n").encode("utf-8", "surrogateescape"), capture_output=True,
                              cwd=str(WURZEL), env=env, check=False, timeout=60)
    finally:
        httpd.shutdown()
        httpd.server_close()

    fehler = lauf.stderr.decode("utf-8", "replace")
    assert lauf.returncode == 0, fehler[-600:]
    assert lauf.stdout.isascii()
    ausgabe = lauf.stdout.decode("ascii").split("\n")
    assert ausgabe[-1] == "" and len(ausgabe) == 8           # sieben Antwortzeilen, jede mit "\n"
    antworten = [json.loads(z) for z in ausgabe[:-1]]
    assert [a.get("id") for a in antworten] == [0, 1, None, None, None, 2, 3]
    assert len(ausgabe[1]) > 65536
    preise = json.loads(antworten[1]["result"]["content"][0]["text"])
    assert antworten[1]["result"]["isError"] is False
    assert preise["fassung"]["positionen"][0]["name"] == SCHWIERIG
    assert preise["fassung"]["positionen"][0]["text"] == LANG
    assert [a["error"]["code"] for a in antworten[2:5]] == [-32700] * 3  # kein JSON, kein UTF-8, zu tief
    assert antworten[5]["result"]["isError"] is True                 # Form geprueft, nichts gesendet
    assert antworten[6] == {"jsonrpc": "2.0", "id": 3, "result": {}}
    assert _Abrechnung.kopf == [f"Bearer {SCHLUESSEL}"] * 2          # /v1/ich einmal, dann /v1/preisliste
    assert SCHLUESSEL not in fehler and "Traceback" not in fehler
    assert [LOG_ZEILE.fullmatch(z) is not None for z in fehler.splitlines()] == [True, True]
