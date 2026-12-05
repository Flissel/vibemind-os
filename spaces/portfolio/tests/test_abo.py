"""Tests fuer abo.py. Von der Repo-Wurzel: python -m pytest spaces/portfolio/tests -q.

Ein kleiner Test-Server aus `http.server` auf 127.0.0.1 steht fuer den Shim; ein echtes Modell
wird nie gefragt, und der Schluessel ist ein Platzhalter.
"""
from __future__ import annotations

import json
import socket
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from spaces.portfolio.abo import AboAnschluss, AboFehler, anschluss_aus_umgebung

SCHLUESSEL = "s3"


class _Stub:
    """Was der Test-Server antwortet und was er gesehen hat."""

    def __init__(self) -> None:
        self.status = 200
        self.koerper = b""
        self.kopf: dict[str, str] = {}
        self.pause_s = 0.0
        self.anfragen: list[tuple[str, dict[str, str], bytes]] = []
        self.ende = threading.Event()
        self.url = ""

    def antwort(self, inhalt: object) -> None:
        self.status = 200
        self.koerper = json.dumps({"choices": [{"message": {"role": "assistant", "content": inhalt}}]}).encode()


@pytest.fixture
def stub() -> Iterator[_Stub]:
    zustand = _Stub()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802 - Name aus http.server
            laenge = int(self.headers.get("Content-Length") or 0)
            koerper = self.rfile.read(laenge)
            zustand.anfragen.append((self.path, dict(self.headers.items()), koerper))
            if zustand.pause_s:
                zustand.ende.wait(zustand.pause_s)
            try:
                self.send_response(zustand.status)
                for name, wert in zustand.kopf.items():
                    self.send_header(name, wert)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(zustand.koerper)))
                self.end_headers()
                self.wfile.write(zustand.koerper)
            except OSError:
                pass  # der Client hat nach seiner Zeitgrenze schon aufgelegt

        def log_message(self, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    faden = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
    faden.start()
    zustand.url = f"http://127.0.0.1:{server.server_address[1]}/v1"
    try:
        yield zustand
    finally:
        zustand.ende.set()
        server.shutdown()
        server.server_close()


def _anschluss(stub: _Stub, **mehr: object) -> AboAnschluss:
    return AboAnschluss(url=stub.url, schluessel=SCHLUESSEL, **mehr)  # type: ignore[arg-type]


def _fehler(stub: _Stub, **mehr: object) -> AboFehler:
    with pytest.raises(AboFehler) as info:
        _anschluss(stub, **mehr).json_fragen("Sei knapp.", [("user", "Wie steht es?")])
    return info.value


def test_json_mit_codezaun(stub: _Stub) -> None:
    stub.antwort('```json\n{"a": 1}\n```')
    assert _anschluss(stub).json_fragen("s", [("user", "u")]) == {"a": 1}


def test_codezaun_mit_klammern_im_text_drumherum(stub: _Stub) -> None:
    stub.antwort('Ergebnis {siehe unten}:\n```json\n{"a": {"b": [1, 2]}}\n```\nEnde {x}')
    assert _anschluss(stub).json_fragen("s", [("user", "u")]) == {"a": {"b": [1, 2]}}


def test_text_um_das_objekt(stub: _Stub) -> None:
    stub.antwort('Hier: {"a": 1} fertig')
    assert _anschluss(stub).json_fragen("s", [("user", "u")]) == {"a": 1}


def test_verschachteltes_objekt_ist_eines(stub: _Stub) -> None:
    stub.antwort('{"a": {"b": {"c": 2}}, "d": [{"e": 3}]}')
    assert _anschluss(stub).json_fragen("s", [("user", "u")]) == {"a": {"b": {"c": 2}}, "d": [{"e": 3}]}


def test_zwei_objekte_unbrauchbar(stub: _Stub) -> None:
    stub.antwort('{"a":1} {"b":2}')
    fehler = _fehler(stub)
    assert fehler.grund == "antwort_unbrauchbar" and str(fehler) == "antwort_unbrauchbar"


@pytest.mark.parametrize("inhalt", ["[1, 2]", '[{"a": 1}]', "42", "nur Text", "", "{kaputt"])
def test_liste_unbrauchbar(stub: _Stub, inhalt: str) -> None:
    stub.antwort(inhalt)
    assert str(_fehler(stub)) == "antwort_unbrauchbar"


@pytest.mark.parametrize("inhalt", ['{"a":1,"b":{"c":2},}', '{"a":{"b":1},"c":', '[{"a":1}, ',
                                    'Hier: [siehe] {"a": 1}', '[1] {"a": 1}'])
def test_kaputtes_oder_fremdes_auf_oberster_ebene_unbrauchbar(stub: _Stub, inhalt: str) -> None:
    # Ein inneres Objekt darf nie an die Stelle eines kaputten aeusseren treten.
    stub.antwort(inhalt)
    assert str(_fehler(stub)) == "antwort_unbrauchbar"


def test_klammern_im_textwert(stub: _Stub) -> None:
    stub.antwort('Bitte: {"t": "a } b {"} danke')
    assert _anschluss(stub).json_fragen("s", [("user", "u")]) == {"t": "a } b {"}


def test_zwei_objekte_in_einem_zaun_unbrauchbar(stub: _Stub) -> None:
    stub.antwort('```json\n{"a": 1}\n{"b": 2}\n```')
    assert str(_fehler(stub)) == "antwort_unbrauchbar"


@pytest.mark.parametrize("koerper", [b'kein json GEHEIMTEXT', b'{"choices": "GEHEIMTEXT"}'])
def test_unbrauchbar_ohne_ursache_und_kontext(stub: _Stub, koerper: bytes) -> None:
    # Weder Ursache noch Kontext duerfen den Antworttext (etwa JSONDecodeError.doc) mittragen.
    stub.koerper = koerper
    fehler = _fehler(stub)
    assert str(fehler) == "antwort_unbrauchbar"
    assert fehler.__cause__ is None and fehler.__context__ is None


def test_fehler_ohne_kontext_bei_http_und_inhalt(stub: _Stub) -> None:
    stub.status, stub.koerper = 401, b"GEHEIMTEXT"
    fehler = _fehler(stub)
    assert fehler.__cause__ is None and fehler.__context__ is None
    stub.antwort('{"a":1,} GEHEIMTEXT')
    fehler = _fehler(stub)
    assert fehler.__cause__ is None and fehler.__context__ is None


@pytest.mark.parametrize("zeitgrenze", [0, -1])
def test_zeitgrenze_mindestens_eine_sekunde(zeitgrenze: int) -> None:
    with pytest.raises(ValueError):
        AboAnschluss(url="http://127.0.0.1:8165/v1", schluessel=SCHLUESSEL, zeitgrenze_s=zeitgrenze)


@pytest.mark.parametrize("koerper", [b"kein json", b'{"choices": []}', b'{"choices": [{"message": {"content": null}}]}',
                                     b"[1]"])
def test_falsche_form_unbrauchbar(stub: _Stub, koerper: bytes) -> None:
    stub.koerper = koerper
    assert str(_fehler(stub)) == "antwort_unbrauchbar"


def test_bearer_und_form(stub: _Stub) -> None:
    stub.antwort('{"ok": true}')
    ergebnis = _anschluss(stub).json_fragen("Du bewertest.", [("user", "Frage 1"), ("assistant", "A"), ("user", "Frage 2")])
    assert ergebnis == {"ok": True}
    [(pfad, kopf, koerper)] = stub.anfragen
    assert pfad == "/v1/chat/completions"
    assert kopf["Authorization"] == f"Bearer {SCHLUESSEL}"
    daten = json.loads(koerper)
    assert daten["model"] == "claude-code-sonnet"
    assert daten["response_format"] == {"type": "json_object"}
    assert daten["messages"] == [
        {"role": "system", "content": "Du bewertest."},
        {"role": "user", "content": "Frage 1"},
        {"role": "assistant", "content": "A"},
        {"role": "user", "content": "Frage 2"},
    ]


def test_401_nicht_erreichbar(stub: _Stub) -> None:
    for status in (401, 403):
        stub.status, stub.koerper = status, b'{"error": "falscher Schluessel s3 GEHEIMTEXT"}'
        fehler = _fehler(stub)
        assert fehler.grund == "nicht_erreichbar" and str(fehler) == "nicht_erreichbar"
        assert SCHLUESSEL not in str(fehler) and "GEHEIMTEXT" not in str(fehler)
        assert fehler.__cause__ is None and fehler.__suppress_context__


def test_5xx_ohne_budget_nicht_erreichbar(stub: _Stub) -> None:
    stub.status, stub.koerper = 502, b'{"error": "claude -p abgestuerzt GEHEIMTEXT"}'
    assert str(_fehler(stub)) == "nicht_erreichbar"


def test_budget(stub: _Stub) -> None:
    stub.status = 503
    stub.koerper = json.dumps({"error": {"message": "budget: abgelehnt (Tagesgrenze erreicht) GEHEIMTEXT"}}).encode()
    fehler = _fehler(stub)
    assert fehler.grund == "budget" and str(fehler) == "budget"
    assert SCHLUESSEL not in str(fehler) and "GEHEIMTEXT" not in str(fehler) and "abgelehnt" not in str(fehler)
    assert fehler.__cause__ is None and fehler.__suppress_context__


def test_budget_als_klartext_und_als_inhalt(stub: _Stub) -> None:
    stub.status, stub.koerper = 500, b"budget: abgelehnt (Monatsgrenze)"
    assert str(_fehler(stub)) == "budget"
    stub.antwort("budget: abgelehnt (Tagesgrenze)")
    assert str(_fehler(stub)) == "budget"


def test_umleitung_wird_nicht_gefolgt(stub: _Stub) -> None:
    # Eine Umleitung truege den Schluessel weiter; sie gilt als nicht erreichbar.
    stub.status, stub.kopf, stub.koerper = 307, {"Location": stub.url + "/anderswo"}, b""
    assert str(_fehler(stub)) == "nicht_erreichbar"
    assert len(stub.anfragen) == 1


def test_zeitgrenze(stub: _Stub) -> None:
    stub.antwort('{"a": 1}')
    stub.pause_s = 3.0
    fehler = _fehler(stub, zeitgrenze_s=1)
    assert str(fehler) == "nicht_erreichbar"


def test_kein_server() -> None:
    with socket.socket() as frei:
        frei.bind(("127.0.0.1", 0))
        port = frei.getsockname()[1]
    anschluss = AboAnschluss(url=f"http://127.0.0.1:{port}/v1", schluessel=SCHLUESSEL, zeitgrenze_s=1)
    with pytest.raises(AboFehler) as info:
        anschluss.json_fragen("s", [("user", "u")])
    assert str(info.value) == "nicht_erreichbar" and str(port) not in str(info.value)


def test_schluessel_nicht_in_repr() -> None:
    anschluss = AboAnschluss(url="http://127.0.0.1:8165/v1", schluessel="geheim-xyz")
    assert "geheim-xyz" not in repr(anschluss)


def test_umgebung() -> None:
    url = "http://127.0.0.1:8165/v1"
    assert anschluss_aus_umgebung({}) is None
    assert anschluss_aus_umgebung({"PORTFOLIO_ABO_URL": url}) is None
    assert anschluss_aus_umgebung({"PORTFOLIO_ABO_SCHLUESSEL": SCHLUESSEL}) is None
    assert anschluss_aus_umgebung({"PORTFOLIO_ABO_URL": url, "PORTFOLIO_ABO_SCHLUESSEL": "  "}) is None
    for fremd in ("http://192.168.1.5:8165/v1", "https://127.0.0.1:8165/v1", "http://localhost:8165/v1",
                  "http://127.0.0.1.beispiel.invalid:8165/v1", "http://127.0.0.1:8165@beispiel.invalid/v1",
                  "http://127.0.0.1/v1", "http://127.0.0.1:/v1"):
        assert anschluss_aus_umgebung({"PORTFOLIO_ABO_URL": fremd, "PORTFOLIO_ABO_SCHLUESSEL": SCHLUESSEL}) is None, fremd

    voll = anschluss_aus_umgebung({"PORTFOLIO_ABO_URL": url + "/\r\n", "PORTFOLIO_ABO_SCHLUESSEL": SCHLUESSEL + "\r\n"})
    assert voll == AboAnschluss(url=url, schluessel=SCHLUESSEL)
    assert voll.modell == "claude-code-sonnet" and voll.zeitgrenze_s == 280

    mit_modell = anschluss_aus_umgebung({"PORTFOLIO_ABO_URL": url, "PORTFOLIO_ABO_SCHLUESSEL": SCHLUESSEL,
                                         "PORTFOLIO_ABO_MODELL": "claude-code-opus"})
    assert mit_modell is not None and mit_modell.modell == "claude-code-opus"
