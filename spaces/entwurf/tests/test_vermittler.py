"""Der Vermittler vor dem Modell, gegen eine Attrappe auf diesem Rechner. Kein Abo, kein Netz."""
from __future__ import annotations

import http.client
import json
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from spaces.entwurf.umgebung import attrappe, vermittler

ECHT = "sk-ant-oat01-" + "e" * 24
RUMPF = b'{"model": "m", "messages": []}'


@contextmanager
def laufend(dienst):
    faden = threading.Thread(target=dienst.serve_forever, args=(0.01,))
    faden.start()
    try:
        yield dienst.server_port
    finally:
        dienst.shutdown()
        dienst.server_close()
        faden.join()


@contextmanager
def ziel(antworten):
    """Ein Ziel, das jede Anfrage merkt und mit antworten(griff) antwortet."""
    gesehen = []

    class Griff(BaseHTTPRequestHandler):
        def do_POST(self):
            gesehen.append((self.path, list(self.headers.items()), self.rfile.read(int(self.headers["Content-Length"]))))
            antworten(self)

        def log_message(self, *_):
            pass

    with laufend(ThreadingHTTPServer(("127.0.0.1", 0), Griff)) as port, \
            laufend(vermittler.bauen(ECHT, f"http://127.0.0.1:{port}", 0)) as vorne:
        yield vorne, gesehen


def einfach(griff, status=200, rumpf=b"{}", **kopf):
    griff.send_response(status)
    for name, wert in kopf.items():
        griff.send_header(name.replace("_", "-"), wert)
    griff.send_header("Content-Length", str(len(rumpf)))
    griff.end_headers()
    griff.wfile.write(rumpf)


def anfrage(port, methode="POST", weg="/v1/messages", rumpf=RUMPF, kopf=None):
    verbindung = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        verbindung.request(methode, weg, rumpf, kopf or {})
        antwort = verbindung.getresponse()
        return antwort.status, dict(antwort.getheaders()), antwort.read()
    finally:
        verbindung.close()


def test_setzt_die_echte_anmeldung_ein_und_verwirft_die_mitgeschickte():
    with ziel(einfach) as (port, gesehen):
        kopf = {"Authorization": "Bearer platzhalter", "X-Api-Key": "fremd", "Cookie": "a=b", "anthropic-beta": "x-1"}
        assert anfrage(port, weg="/v1/messages?beta=true", kopf=kopf)[0] == 200
    [(weg, koepfe, rumpf)] = gesehen
    assert (weg, rumpf) == ("/v1/messages?beta=true", RUMPF)
    namen = [n.lower() for n, _ in koepfe]
    assert [w for n, w in koepfe if n.lower() == "authorization"] == [f"Bearer {ECHT}"]
    assert ("anthropic-beta", "x-1") in koepfe
    assert "x-api-key" not in namen and "cookie" not in namen


@pytest.mark.parametrize("methode, weg", [
    ("GET", "/v1/messages"), ("DELETE", "/v1/messages"), ("HEAD", "/"), ("OPTIONS", "/v1/messages"),
    ("POST", "/"), ("POST", "/v1/files"), ("GET", "/api/oauth/profile"), ("POST", "/v1/messages/"),
    ("POST", "/v1/messages/batches"), ("POST", "/v1/messages/../files"), ("POST", "/v1/messages%2F..%2Ffiles"),
    ("POST", "http://example.com/v1/messages"), ("POST", "@example.com/v1/messages"),
])
def test_andere_wege_bleiben_zu(methode, weg):
    with ziel(einfach) as (port, gesehen):
        assert anfrage(port, methode, weg)[0] == 403
    assert gesehen == []


@pytest.mark.parametrize("kopf, status", [
    ({"Content-Length": "abc"}, 411), ({"Content-Length": "-1"}, 411), ({"Transfer-Encoding": "chunked"}, 411),
    ({"Content-Length": str(vermittler.GROESSE + 1)}, 413),
])
def test_unklare_oder_zu_grosse_anfragen_gehen_nicht_weiter(kopf, status):
    with ziel(einfach) as (port, gesehen):
        assert anfrage(port, rumpf=None, kopf=kopf)[0] == status
    assert gesehen == []


def test_fehler_des_modells_kommen_unveraendert_an():
    with ziel(lambda g: einfach(g, 429, b'{"type":"error"}', Retry_After="7", Set_Cookie="a=b")) as (port, _):
        status, kopf, rumpf = anfrage(port)
    assert (status, rumpf, kopf["Retry-After"]) == (429, b'{"type":"error"}', "7")
    assert "Set-Cookie" not in kopf


def test_folgt_keiner_umleitung():
    with ziel(lambda g: einfach(g, 307, b"", Location="http://127.0.0.1:9/")) as (port, gesehen):
        assert anfrage(port)[0] == 307
    assert len(gesehen) == 1


def test_strom_kommt_stueckweise_an():
    weiter = threading.Event()

    def strom(griff):
        griff.send_response(200)
        griff.send_header("Content-Type", "text/event-stream")
        griff.end_headers()
        griff.wfile.write(b"data: 1\n\n")
        assert weiter.wait(10)
        griff.wfile.write(b"data: 2\n\n")

    with ziel(strom) as (port, _):
        verbindung = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        verbindung.request("POST", "/v1/messages", RUMPF)
        antwort = verbindung.getresponse()
        try:
            assert antwort.read1(100) == b"data: 1\n\n"  # der Rest ist noch nicht geschrieben
        finally:
            weiter.set()
        assert antwort.read() == b"data: 2\n\n"
        verbindung.close()


def test_unerreichbares_ziel_und_protokoll_verraten_nichts(capfd):
    with laufend(vermittler.bauen(ECHT, "http://127.0.0.1:1", 0)) as port:
        status, _, rumpf = anfrage(port, weg="/v1/messages?geheim=1", kopf={"Authorization": "Bearer fremdwert"})
        anfrage(port, "GET", "/v1/%0a" + "x" * 300)
    assert status == 502 and json.loads(rumpf)["error"]["type"] == "vermittler"
    protokoll = capfd.readouterr().err
    assert "POST /v1/messages 502" in protokoll
    for wert in (ECHT, "geheim", "fremdwert", "x" * 100):
        assert wert not in protokoll and wert.encode() not in rumpf


@pytest.mark.parametrize("inhalt", [None, "", "falsch", "sk-ant-api03-" + "a" * 30, ECHT + " x", ECHT + "\nX-A: b", "sk-ant-oat01-ä" + "a" * 20])
def test_unbrauchbarer_schluessel_wird_ohne_inhalt_gemeldet(tmp_path, inhalt):
    datei = tmp_path / "schluessel"
    if inhalt is not None:
        datei.write_text(inhalt, encoding="utf-8")
    with pytest.raises(ValueError) as fehler:
        vermittler.schluessel_lesen(datei)
    assert "anmelden.ps1" in str(fehler.value)
    assert not inhalt or inhalt not in str(fehler.value)


def test_schluessel_mit_zeilenende(tmp_path):
    datei = tmp_path / "schluessel"
    datei.write_bytes(ECHT.encode() + b"\r\n")
    assert vermittler.schluessel_lesen(datei) == ECHT


def test_vorgabe_ist_das_modell_und_nur_dieser_rechner():
    assert vermittler.ZIEL == "https://api.anthropic.com"
    with vermittler.bauen(ECHT, port=0) as dienst:
        assert dienst.server_address[0] == "127.0.0.1"
        assert dienst.RequestHandlerClass.ziel == vermittler.ZIEL


@pytest.mark.parametrize("beim_modell, text", [(ECHT, "Anmeldung richtig"), ("sk-ant-oat01-" + "f" * 24, "Anmeldung falsch")])
def test_attrappe_erkennt_die_anmeldung(beim_modell, text):
    with laufend(attrappe.bauen(beim_modell, 0)) as hinten, \
            laufend(vermittler.bauen(ECHT, f"http://127.0.0.1:{hinten}", 0)) as port:
        werkzeug = json.dumps({"tools": [{"name": "Bash"}], "messages": []}).encode()
        assert b'"tool_use"' in anfrage(port, rumpf=werkzeug)[2]
        assert text.encode() in anfrage(port)[2]
