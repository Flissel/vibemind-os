"""Schicht zum Entwurfswerkzeug: ganzer Weg gegen den Platzhalter, dazu kaputte und fremde Antworten."""
from __future__ import annotations

import contextlib
import json
import socket
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from spaces.entwurf.tests.platzhalter import Platzhalter
from spaces.entwurf.werkzeug import Datei, Werkzeug, WerkzeugFehler, oeffner

KENNUNG = "abcdefgh12345678"
TOKEN = "geheimes-token-123"


@pytest.fixture
def platzhalter():
    with Platzhalter() as p:
        yield p


@pytest.fixture
def werkzeug(platzhalter):
    return Werkzeug(platzhalter.url, platzhalter.token)


@pytest.fixture
def projekt(werkzeug):
    return werkzeug.projekt_anlegen(KENNUNG, "Stadtfest")


@contextlib.contextmanager
def feste_antwort(koerper=b"{}", status=200, **kopf):
    """Server, der auf alles dasselbe antwortet. `kopf` ueberschreibt auch Content-Length."""
    anfragen = []

    class Griff(BaseHTTPRequestHandler):
        def do_GET(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            anfragen.append(self.path)
            self.send_response(status)
            for name, wert in ({"Content_Length": str(len(koerper))} | kopf).items():
                self.send_header(name.replace("_", "-"), wert)
            self.end_headers()
            with contextlib.suppress(OSError):  # der Client darf bei zu grossen Antworten auflegen
                self.wfile.write(koerper)

        do_POST = do_GET

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Griff)
    faden = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
    faden.start()
    try:
        yield SimpleNamespace(url=f"http://127.0.0.1:{server.server_port}", anfragen=anfragen)
    finally:
        server.shutdown()
        server.server_close()
        faden.join()


@contextlib.contextmanager
def troepfelnd(anfang, stueck=b"x"):
    """Server, der beim ersten Mal nach `anfang` nur noch tropft (hoechstens 2 s), danach normal antwortet."""
    schluss = threading.Event()

    def bedienen():
        for tropft in (True, False):
            try:
                verbindung, _ = server.accept()
            except OSError:  # Test ist schon zu Ende
                return
            with verbindung, contextlib.suppress(OSError):  # der Client legt auf
                verbindung.recv(65536)
                if not tropft:
                    verbindung.sendall(b'HTTP/1.0 200 OK\r\n\r\n{"status": "running"}')
                    continue
                verbindung.sendall(anfang)
                for _ in range(100):
                    if schluss.wait(0.02):
                        break
                    verbindung.sendall(stueck)

    with socket.create_server(("127.0.0.1", 0)) as server:
        faden = threading.Thread(target=bedienen, daemon=True)
        faden.start()
        try:
            yield f"http://127.0.0.1:{server.getsockname()[1]}"
        finally:
            schluss.set()
            server.close()  # weckt ein wartendes accept
            faden.join(5)


@pytest.fixture
def tote_url():
    with socket.socket() as s:  # gebunden, aber ohne listen: der Port bleibt belegt und stumm
        s.bind(("127.0.0.1", 0))
        yield f"http://127.0.0.1:{s.getsockname()[1]}"


def test_platzhalter_liefert_auch_bei_sofortigem_erfolg(platzhalter, werkzeug, projekt):
    platzhalter.verlauf = ["succeeded"]
    lauf = werkzeug.lauf_starten(projekt, "Text")
    assert werkzeug.lauf_stand(lauf) == "succeeded"
    assert [d.pfad for d in werkzeug.dateien(projekt)] == ["index.html"]


def test_ganzer_weg(platzhalter, werkzeug):
    platzhalter.ergebnis = {"index.html": b"<!doctype html>\r\n<body>Fest</body>\n", "bilder/zelt.png": b"\x89PNG\x00"}
    projekt = werkzeug.projekt_anlegen(KENNUNG, "Stadtfest")
    assert projekt == f"entwurf-{KENNUNG}"
    assert platzhalter.projekte[projekt]["name"] == "Stadtfest"
    assert platzhalter.projekte[projekt]["ohne_rueckfragen"] is True

    werkzeug.hochladen(projekt, {"tokens.css": b":root{}", "logo.png": b"\x89PNG\r\n\x1a\n"})
    lauf = werkzeug.lauf_starten(projekt, "Baue eine Seite für das Stadtfest")
    assert platzhalter.laeufe[lauf]["projekt"] == projekt
    assert platzhalter.laeufe[lauf]["text"] == "Baue eine Seite für das Stadtfest"
    assert [werkzeug.lauf_stand(lauf) for _ in range(4)] == ["queued", "running", "succeeded", "succeeded"]

    dateien = werkzeug.dateien(projekt)
    assert {d.pfad for d in dateien} == {"tokens.css", "logo.png", "index.html", "bilder/zelt.png"}
    assert Datei("bilder/zelt.png", 5) in dateien
    for pfad, inhalt in platzhalter.ergebnis.items():
        assert werkzeug.datei_holen(projekt, pfad, 1000) == inhalt


def test_hochladen_laesst_bytes_unveraendert(platzhalter, werkzeug, projekt):
    dateien = {
        "zeilen.css": b"\r\n--\r\na\r\n\r\nb\n--grenze--\r\n",
        "logo.png": bytes(range(256)),
        "leer.css": b"",
        'über "uns".css': b"x",
    }
    werkzeug.hochladen(projekt, dateien)
    assert platzhalter.projekte[projekt]["dateien"] == dateien


def test_hochladen_ohne_dateien_fragt_nicht_an(platzhalter, werkzeug, projekt):
    vorher = list(platzhalter.anfragen)
    werkzeug.hochladen(projekt, {})
    assert platzhalter.anfragen == vorher


def test_umlaute_und_leerzeichen_im_pfad(platzhalter, werkzeug, projekt):
    platzhalter.projekte[projekt]["dateien"]["seiten/über uns.html"] = b"<p>Hallo"
    assert [d.pfad for d in werkzeug.dateien(projekt)] == ["seiten/über uns.html"]
    assert werkzeug.datei_holen(projekt, "seiten/über uns.html", 100) == b"<p>Hallo"


def test_datei_holen_haelt_die_grenze(platzhalter, werkzeug, projekt):
    platzhalter.projekte[projekt]["dateien"]["index.html"] = b"0123456789"
    assert werkzeug.datei_holen(projekt, "index.html", 9) is None
    assert werkzeug.datei_holen(projekt, "index.html", 10) == b"0123456789"


def test_dateien_ohne_brauchbare_groesse():
    eintraege = [{"path": "a.css"}, {"path": "b.css", "size": "7"}, {"path": "c.css", "size": True},
                 {"path": "d.css", "size": -1}, {"path": "e.css", "size": 0}]
    with feste_antwort(json.dumps({"files": eintraege}).encode()) as server:
        assert [d.groesse for d in Werkzeug(server.url, TOKEN).dateien("p")] == [None, None, None, None, 0]


@pytest.mark.parametrize("koerper", [b'{"id": "p1"}', b'{"project": {"id": "p1"}}'])
def test_projektkennung_aus_der_antwort(koerper):
    with feste_antwort(koerper) as server:
        assert Werkzeug(server.url, TOKEN).projekt_anlegen(KENNUNG, "Stadtfest") == "p1"


@pytest.mark.parametrize("koerper", [b"{}", b'{"project": {}}'])
def test_projektkennung_faellt_auf_die_eigene_zurueck(koerper):
    with feste_antwort(koerper) as server:
        assert Werkzeug(server.url, TOKEN).projekt_anlegen(KENNUNG, "Stadtfest") == f"entwurf-{KENNUNG}"


def test_falscher_token(platzhalter):
    with pytest.raises(WerkzeugFehler) as fehler:
        Werkzeug(platzhalter.url, TOKEN).projekt_anlegen(KENNUNG, "Stadtfest")
    assert fehler.value.art == "abgelehnt"
    assert "401" in str(fehler.value)
    assert TOKEN not in str(fehler.value)


def test_nichts_lauscht(tote_url):
    with pytest.raises(WerkzeugFehler) as fehler:
        Werkzeug(tote_url, TOKEN, frist_s=0.2).lauf_stand("lauf-1")
    assert fehler.value.art == "nicht_erreichbar"


def test_zeitueberschreitung():
    with socket.socket() as s:  # nimmt an, antwortet nie
        s.bind(("127.0.0.1", 0))
        s.listen()
        with pytest.raises(WerkzeugFehler) as fehler:
            Werkzeug(f"http://127.0.0.1:{s.getsockname()[1]}", TOKEN, frist_s=0.1).lauf_stand("lauf-1")
    assert fehler.value.art == "nicht_erreichbar"


@pytest.mark.parametrize("anfang", [
    b"", b"HTTP/1.0 200 OK\r\nX-Lang: ", b"HTTP/1.0 200 OK\r\nContent-Length: 9999\r\n\r\n",
    b"HTTP/1.0 200 OK\r\n\r\n",
], ids=["statuszeile", "kopf", "koerper", "koerper-ohne-laenge"])
def test_frist_gilt_fuer_die_ganze_anfrage(anfang):
    with troepfelnd(anfang) as url:
        werkzeug = Werkzeug(url, TOKEN, frist_s=0.3)
        beginn = time.monotonic()
        with pytest.raises(WerkzeugFehler) as fehler:
            werkzeug.lauf_stand("lauf-1")
        assert time.monotonic() - beginn < 1
        assert fehler.value.art == "nicht_erreichbar"
        # Die Frist zaehlt je Anfrage: Nach der abgelaufenen gelingt die naechste.
        assert werkzeug.lauf_stand("lauf-1") == "running"


def test_frist_gilt_auch_beim_senden():
    with socket.create_server(("127.0.0.1", 0)) as server:  # nimmt an, liest nie
        beginn = time.monotonic()
        with pytest.raises(WerkzeugFehler) as fehler:
            Werkzeug(f"http://127.0.0.1:{server.getsockname()[1]}", TOKEN, frist_s=0.3).hochladen(
                "p", {"gross.png": bytes(30 * 1024 * 1024)})
        assert time.monotonic() - beginn < 1
    assert fehler.value.art == "nicht_erreichbar"


# -1 ist ein eigener Fall: http.client liest dann ohne Grenze bis zum Ende der Verbindung.
@pytest.mark.parametrize("groesse", [b"-5", b"-1"])
def test_negative_blockgroesse(groesse):
    with feste_antwort(groesse + b"\r\n{}\r\n0\r\n\r\n", Transfer_Encoding="chunked") as server:
        werkzeug = Werkzeug(server.url, TOKEN)
        for aufruf in (lambda: werkzeug.lauf_stand("lauf-1"), lambda: werkzeug.datei_holen("p", "index.html", 100)):
            with pytest.raises(WerkzeugFehler) as fehler:
                aufruf()
            assert fehler.value.art == "antwort"
        werkzeug.lauf_abbrechen("lauf-1")
        assert len(server.anfragen) == 3


def test_antwort_in_bloecken():
    with feste_antwort(b"3\r\nabc\r\n2\r\nde\r\n0\r\n\r\n", Transfer_Encoding="chunked") as server:
        werkzeug = Werkzeug(server.url, TOKEN)
        assert werkzeug.datei_holen("p", "index.html", 5) == b"abcde"
        assert werkzeug.datei_holen("p", "index.html", 4) is None


def test_abgerissener_koerper_ist_kein_ergebnis():
    with feste_antwort(b"<p>halb", Content_Length="100") as server:
        with pytest.raises(WerkzeugFehler) as fehler:
            Werkzeug(server.url, TOKEN).datei_holen("p", "index.html", 1000)
    assert fehler.value.art == "nicht_erreichbar"


@pytest.mark.parametrize("koerper", [
    b"<html>", b"", b"\xff", b"[]", b"{}", b'{"runId": 7}', b'{"runId": ""}', b'{"runId": "../x"}',
    b'{"runId": "a/b"}', b'{"runId": "a\\n"}', b'{"runId": "' + b"a" * 129 + b'"}',
    b"[" * 200_000, b'{"runId": "a", "x": "' + b"x" * (5 * 1024 * 1024) + b'"}',
], ids=lambda koerper: repr(koerper[:20]))
def test_unbrauchbare_antwort_auf_den_start(koerper):
    with feste_antwort(koerper, 202) as server:
        with pytest.raises(WerkzeugFehler) as fehler:
            Werkzeug(server.url, TOKEN).lauf_starten("p", "Text")
    assert fehler.value.art == "antwort"


@pytest.mark.parametrize("aufruf, koerper", [
    (lambda w: w.projekt_anlegen(KENNUNG, "Stadtfest"), b'{"project": {"id": "../x"}}'),
    (lambda w: w.projekt_anlegen(KENNUNG, "Stadtfest"), b'{"id": ""}'),
    (lambda w: w.lauf_stand("lauf-1"), b'{"status": "irgendwas"}'),
    (lambda w: w.lauf_stand("lauf-1"), b"{}"),
    (lambda w: w.dateien("p"), b"{}"),
    (lambda w: w.dateien("p"), b'{"files": ["index.html"]}'),
    (lambda w: w.dateien("p"), b'{"files": [{"path": 7}]}'),
])
def test_unbrauchbare_antworten(aufruf, koerper):
    with feste_antwort(koerper) as server, pytest.raises(WerkzeugFehler) as fehler:
        aufruf(Werkzeug(server.url, TOKEN))
    assert fehler.value.art == "antwort"


@pytest.mark.parametrize("status", [301, 302, 307, 308])
@pytest.mark.parametrize("aufruf", [
    lambda w: w.lauf_starten("p", "Text"), lambda w: w.datei_holen("p", "index.html", 100),
])
def test_umleitung_wird_nicht_verfolgt(status, aufruf):
    with feste_antwort() as ziel, feste_antwort(status=status, Location=f"{ziel.url}/x") as server:
        with pytest.raises(WerkzeugFehler) as fehler:
            aufruf(Werkzeug(server.url, TOKEN))
    assert fehler.value.art == "abgelehnt"
    assert str(status) in str(fehler.value)
    assert ziel.anfragen == []


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_umleitung_mit_kaputtem_ziel(status):
    with feste_antwort(status=status, Location="http://[") as server, pytest.raises(WerkzeugFehler) as fehler:
        Werkzeug(server.url, TOKEN).lauf_stand("lauf-1")
    assert (fehler.value.art, fehler.value.status) == ("abgelehnt", status)


def test_haken_laeuft_vor_der_antwort(platzhalter, werkzeug, projekt):
    lauf = werkzeug.lauf_starten(projekt, "Text")
    gesehen = []

    def haken(methode, pfad):
        gesehen.append((methode, pfad))
        platzhalter.verlauf = ["failed"]

    platzhalter.haken = haken
    assert werkzeug.lauf_stand(lauf) == "failed"
    assert gesehen == [("GET", f"/api/runs/{lauf}")] == platzhalter.anfragen[-1:]


def test_unbekannter_lauf(werkzeug):
    assert werkzeug.lauf_stand("lauf-99") == "unbekannt"


def test_abbrechen(platzhalter, werkzeug, projekt):
    lauf = werkzeug.lauf_starten(projekt, "Text")
    werkzeug.lauf_abbrechen(lauf)
    assert werkzeug.lauf_stand(lauf) == "canceled"


def test_abbrechen_wirft_nie(platzhalter, werkzeug, projekt, tote_url):
    platzhalter.abbruch_wirkt = False
    lauf = werkzeug.lauf_starten(projekt, "Text")
    werkzeug.lauf_abbrechen(lauf)
    assert platzhalter.anfragen[-1] == ("POST", f"/api/runs/{lauf}/cancel")
    assert werkzeug.lauf_stand(lauf) == "queued"
    Werkzeug(tote_url, TOKEN, frist_s=0.2).lauf_abbrechen(lauf)


@pytest.mark.parametrize("url", [
    "http://example.org:7456", "https://127.0.0.1:7456", "http://127.0.0.1@example.org", "http://127.0.0.1",
    "http://127.0.0.1:7456@example.org", "http://127.0.0.1:7456/pfad", "http://127.0.0.1:7456\n",
    "http://127.0.0.1:0", "http://127.0.0.1:65536", "http://localhost:7456", "",
])
def test_fremde_adresse(url):
    with pytest.raises(ValueError):
        Werkzeug(url, "t")


@pytest.mark.parametrize("token", ["", "geheim\n", "geheim\r\nX: 1", "geheim€"])
def test_token_der_nicht_in_einen_kopf_passt(token):
    # http.client nennt den Kopf samt Token im Fehlertext, darum faellt das schon hier auf.
    with pytest.raises(ValueError) as fehler:
        Werkzeug("http://127.0.0.1:7456", token)
    assert "geheim" not in str(fehler.value)


@pytest.fixture
def toter_proxy(monkeypatch, tote_url):
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.setenv("HTTP_PROXY", tote_url)
    assert urllib.request.getproxies()["http"] == tote_url


def test_proxy_der_umgebung_gilt_nicht(toter_proxy, platzhalter):
    assert Werkzeug(platzhalter.url, platzhalter.token, frist_s=2).projekt_anlegen(KENNUNG, "Stadtfest")


def test_oeffner_ohne_proxy_und_ohne_umleitung(toter_proxy):
    with feste_antwort(b"ziel") as ziel, feste_antwort(status=302, Location=ziel.url) as server:
        with oeffner().open(ziel.url, timeout=2) as antwort:
            assert antwort.read() == b"ziel"
        with pytest.raises(urllib.error.HTTPError) as fehler:
            oeffner().open(server.url, timeout=2)
        fehler.value.close()
        assert fehler.value.code == 302
        assert len(ziel.anfragen) == 1
