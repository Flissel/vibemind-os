"""Markenaussehen: aus der Antwort der Marketing-API werden Dateien, Ungueltiges faellt einzeln weg."""
from __future__ import annotations

import base64
import contextlib
import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from spaces.entwurf import aussehen, pfade

PNG = b"\x89PNG\r\n\x1a\nbild"
JPEG = b"\xff\xd8\xff\xe0bild"
ZWEI_MB = 2 * 1024 * 1024
LEER = dict.fromkeys(("akzent", "zweitfarbe", "grund", "text", "schrift_anzeige", "schrift_text",
                      "logo", "logo_dunkel"))


def daten_url(roh: bytes, art: str = "png") -> str:
    return f"data:image/{art};base64,{base64.b64encode(roh).decode()}"


def antwort(**felder) -> dict:
    return {"name": "Stadtfest Musterhausen", **LEER, **felder}


VOLL = antwort(akzent="#123abc", zweitfarbe="#95C11F", grund="#ffffff", text="#383838",
               schrift_anzeige="young-serif", schrift_text="dm-sans", logo=daten_url(PNG))


# --- aus_antwort ---


def test_volle_antwort():
    dateien = aussehen.aus_antwort(VOLL)
    assert set(dateien) == {"tokens.css", "DESIGN.md", "logo.png"}
    assert dateien["logo.png"] == PNG
    assert dateien["tokens.css"].decode() == (
        ":root {\n"
        "  --marke-akzent: #123abc;\n"
        "  --marke-zweitfarbe: #95C11F;\n"
        "  --marke-grund: #ffffff;\n"
        "  --marke-text: #383838;\n"
        "  --marke-schrift-anzeige: 'Young Serif', Georgia, serif;\n"
        "  --marke-schrift-text: 'DM Sans', Arial, Helvetica, sans-serif;\n"
        "}\n")
    design = dateien["DESIGN.md"].decode()
    for teil in ("Stadtfest Musterhausen", "#123abc", "#95C11F", "#ffffff", "#383838", "Young Serif", "DM Sans",
                 "--marke-akzent", "--marke-schrift-text", "logo.png"):
        assert teil in design
    assert "logo-dunkel" not in design


@pytest.mark.parametrize("wert", [None, [], "x", 5, {}, {"akzent": 5}, antwort(), antwort(name=None),
                                  antwort(akzent=["#123abc"], schrift_text=["dm-sans"], logo={"a": 1})])
def test_nichts_brauchbares_ist_neutral(wert):
    assert aussehen.aus_antwort(wert) == {}


@pytest.mark.parametrize("farbe", ["red; } body { display:none", "#123abc; } body { display:none }", "#123abc\n",
                                   "#12345", "#12", "rot", "#१२३४५६"])
def test_ungueltige_farbe_faellt_weg(farbe):
    dateien = aussehen.aus_antwort(antwort(akzent=farbe, text="#383838"))
    assert dateien["tokens.css"] == b":root {\n  --marke-text: #383838;\n}\n"
    assert farbe not in dateien["DESIGN.md"].decode()


@pytest.mark.parametrize("schrift", ["comic", "'x'; } body {", "DM Sans", ""])
def test_unbekannte_schrift_faellt_weg(schrift):
    dateien = aussehen.aus_antwort(antwort(schrift_anzeige=schrift, akzent="#123abc"))
    assert dateien["tokens.css"] == b":root {\n  --marke-akzent: #123abc;\n}\n"
    assert "schrift-anzeige" not in dateien["DESIGN.md"].decode()


@pytest.mark.parametrize("umbruch", ["\n", "\r\n", "\r", "\u2028", "\x85", "\x0b"])
def test_name_bleibt_eine_kurze_zeile(umbruch):
    name = f"Stadtfest{umbruch}# Ueberschrift{umbruch}" + "x" * 500
    design = aussehen.aus_antwort(antwort(name=name, akzent="#123abc"))["DESIGN.md"].decode()
    (zeile,) = [z for z in design.splitlines() if "Stadtfest" in z]
    assert "Stadtfest # Ueberschrift xxx" in zeile and not zeile.startswith("#")
    assert len(zeile) <= 120
    assert design.count("Ueberschrift") == 1


def test_name_mit_unsichtbaren_zeichen():
    # Ein einzelnes Surrogat kommt aus JSON ("\ud800") an und liesse sich nicht als UTF-8 schreiben.
    design = aussehen.aus_antwort(antwort(name="Stadt\ud800\u202e\x00fest", akzent="#123abc"))["DESIGN.md"].decode()
    assert "Stadtfest" in design


@pytest.mark.parametrize("name", [None, 5, "", " \n "])
def test_ohne_brauchbaren_namen(name):
    design = aussehen.aus_antwort(antwort(name=name, akzent="#123abc"))["DESIGN.md"].decode()
    assert "Name der Marke" not in design and "#123abc" in design


@pytest.mark.parametrize("logo", [
    daten_url(b"GIF89a"),
    daten_url(b"<svg/>"),
    daten_url(b""),
    daten_url(JPEG, "png"),
    daten_url(PNG, "jpeg"),
    daten_url(PNG, "svg+xml"),
    daten_url(PNG)[:-3],
    daten_url(PNG) + "\n",
    "data:image/png;base64,!!!!",
    "data:image/png;base64,\u00e4\u00e4\u00e4\u00e4",
    "https://beispiel.test/logo.png",
    daten_url(PNG + bytes(ZWEI_MB + 1 - len(PNG))),
    daten_url(PNG + bytes(ZWEI_MB * 2)),
], ids=range(13))
def test_ungueltiges_logo_faellt_weg(logo):
    dateien = aussehen.aus_antwort(antwort(akzent="#123abc", logo=logo, logo_dunkel=daten_url(PNG)))
    assert set(dateien) == {"tokens.css", "DESIGN.md", "logo-dunkel.png"}
    assert "logo.png" not in dateien["DESIGN.md"].decode()


def test_logo_genau_an_der_grenze():
    roh = PNG + bytes(ZWEI_MB - len(PNG))
    assert aussehen.aus_antwort(antwort(logo=daten_url(roh)))["logo.png"] == roh


def test_jpeg_und_dunkles_logo():
    dateien = aussehen.aus_antwort(antwort(logo=daten_url(JPEG, "jpeg"), logo_dunkel=daten_url(JPEG, "jpeg")))
    assert set(dateien) == {"tokens.css", "DESIGN.md", "logo.jpg", "logo-dunkel.jpg"}
    assert dateien["logo.jpg"] == dateien["logo-dunkel.jpg"] == JPEG
    design = dateien["DESIGN.md"].decode()
    assert "logo.jpg" in design and "logo-dunkel.jpg" in design


def test_logo_endungen_liefert_der_dienst_aus():
    dateien = aussehen.aus_antwort(antwort(logo=daten_url(PNG), logo_dunkel=daten_url(JPEG, "jpeg")))
    for name in dateien:
        if name != "DESIGN.md":
            assert pfade.endung(pfade.teile(name)) in pfade.INHALTSTYPEN


# --- holen ---

SCHLUESSEL = "geheimer-schluessel-1"


@pytest.fixture
def warnungen(caplog):
    """Die geloggten Zeilen. Am Ende jedes Tests: nie der Schluessel, keine Ablaufspur."""
    caplog.set_level("DEBUG")
    yield lambda: [(r.levelname, r.getMessage()) for r in caplog.records]
    assert SCHLUESSEL not in caplog.text and "Traceback" not in caplog.text


def eine_warnung(grund):
    return [("WARNING", f"Markenaussehen nicht geholt: {grund}")]


@contextlib.contextmanager
def marketing(koerper=b"{}", status=200, **kopf):
    """Marketing-API, die auf alles dasselbe antwortet und Weg und Schluessel festhaelt."""
    anfragen = []

    class Griff(BaseHTTPRequestHandler):
        def do_GET(self):
            # Nicht self.path: http.server macht aus "//api" still "/api".
            anfragen.append((self.requestline.split()[1], self.headers.get("X-Aussehen-Key")))
            self.send_response(status)
            self.send_header("Content-Length", str(len(koerper)))
            for name, wert in kopf.items():
                self.send_header(name, wert)
            self.end_headers()
            with contextlib.suppress(OSError):  # der Client darf bei zu grossen Antworten auflegen
                self.wfile.write(koerper)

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
def rohe_antwort(anfang, stueck=b""):
    """Server, der `anfang` schickt und dann auflegt; mit `stueck` tropft er stattdessen weiter (hoechstens 2 s)."""
    schluss = threading.Event()

    def bedienen():
        with contextlib.suppress(OSError):  # der Client legt auf
            verbindung, _ = server.accept()
            with verbindung:
                verbindung.recv(65536)
                verbindung.sendall(anfang)
                for _ in range(100 if stueck else 0):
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
            server.close()
            faden.join(5)


@pytest.mark.parametrize("schraegstrich", ["", "/"])
def test_holen(schraegstrich, warnungen):
    with marketing(json.dumps(VOLL).encode()) as m:
        dateien = aussehen.holen(m.url + schraegstrich, "schluessel-1", "stadtfest_01")
    assert dateien == aussehen.aus_antwort(VOLL) != {}
    assert m.anfragen == [("/api/pult/marke/aussehen?mandant=stadtfest_01", "schluessel-1")]
    assert warnungen() == []


def test_holen_leeres_aussehen_ist_kein_fehler(warnungen):
    with marketing(json.dumps(antwort()).encode()) as m:
        assert aussehen.holen(m.url, SCHLUESSEL, "stadtfest") == {}
    assert warnungen() == []


def test_holen_mit_zwei_groessten_logos():
    logo = daten_url(PNG + bytes(ZWEI_MB - len(PNG)))
    with marketing(json.dumps(antwort(logo=logo, logo_dunkel=logo)).encode()) as m:
        assert {"logo.png", "logo-dunkel.png"} <= set(aussehen.holen(m.url, "k", "stadtfest"))


def test_holen_liest_nur_begrenzt(warnungen):
    with marketing(json.dumps(VOLL).encode() + b" " * (8 * 1024 * 1024)) as m:
        assert aussehen.holen(m.url, SCHLUESSEL, "stadtfest") == {}
    assert warnungen() == eine_warnung("Antwort zu gross")


@pytest.mark.parametrize("status", [401, 404, 500])
def test_holen_abgelehnt(status, warnungen):
    with marketing(json.dumps(VOLL).encode(), status) as m:
        assert aussehen.holen(m.url, SCHLUESSEL, "stadtfest") == {}
    assert len(m.anfragen) == 1
    assert warnungen() == eine_warnung(f"HTTP {status}")


@pytest.mark.parametrize("koerper, grund", [
    (b"", "JSONDecodeError"),
    (b"<html>", "JSONDecodeError"),
    (b"[]", "Antwort ist kein JSON-Objekt"),
    (b"null", "Antwort ist kein JSON-Objekt"),
    (b"\xff\xfe\xfa", "UnicodeDecodeError"),
    (b"[" * 200_000, "RecursionError"),
    (b"9" * 5000, "ValueError"),
    (json.dumps(VOLL).encode()[:-5], "JSONDecodeError"),
], ids=range(8))
def test_holen_kein_brauchbares_json(koerper, grund, warnungen):
    with marketing(koerper) as m:
        assert aussehen.holen(m.url, SCHLUESSEL, "stadtfest") == {}
    assert warnungen() == eine_warnung(grund)


def test_holen_folgt_keiner_umleitung(warnungen):
    with marketing(json.dumps(VOLL).encode()) as ziel, marketing(status=302, Location=ziel.url + "/x") as m:
        assert aussehen.holen(m.url, SCHLUESSEL, "stadtfest") == {}
    assert len(m.anfragen) == 1 and ziel.anfragen == []
    assert warnungen() == eine_warnung("HTTP 302")


def test_holen_benutzt_keinen_proxy(monkeypatch):
    with marketing(json.dumps(VOLL).encode()) as proxy, marketing(json.dumps(VOLL).encode()) as m:
        monkeypatch.setenv("http_proxy", proxy.url)
        monkeypatch.delenv("no_proxy", raising=False)
        assert aussehen.holen(m.url, "k", "stadtfest") != {}
    assert proxy.anfragen == []


def test_holen_frist_gilt_auch_fuer_tropfende_antwort():
    with rohe_antwort(b"HTTP/1.0 200 OK\r\n\r\n{", b" ") as url:
        beginn = time.monotonic()
        assert aussehen.holen(url, "k", "stadtfest", frist_s=0.2) == {}
        assert time.monotonic() - beginn < 1.5


@pytest.mark.parametrize("roh", [
    b"",
    b"kein http\r\n\r\n",
    b"HTTP/1.1 200 OK\r\nContent-Length: 99\r\n\r\n{",
    b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n-1\r\n{}",
    b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n-5\r\n{}",
])
def test_holen_kaputtes_http(roh):
    with rohe_antwort(roh) as url:
        assert aussehen.holen(url, "k", "stadtfest", frist_s=5) == {}


def test_holen_nicht_erreichbar():
    with socket.socket() as s:  # gebunden, aber ohne listen: der Port bleibt belegt und stumm
        s.bind(("127.0.0.1", 0))
        assert aussehen.holen(f"http://127.0.0.1:{s.getsockname()[1]}", "k", "stadtfest", frist_s=0.2) == {}


@pytest.mark.parametrize("url", [None, "", "kaputt", "http://127.0.0.1:abc", "http://[::1", "http://127.0.0.1:1 2"])
def test_holen_kaputte_adresse(url, warnungen):
    assert aussehen.holen(url, SCHLUESSEL, "stadtfest") == {}
    ((stufe, text),) = warnungen()
    assert stufe == "WARNING" and text.endswith((": ValueError", ": InvalidURL"))


@pytest.mark.parametrize("schluessel, marke", [("", "stadtfest"), (None, "stadtfest"), (SCHLUESSEL, ""),
                                               (SCHLUESSEL, None), ("", ""), (None, None)])
def test_holen_ohne_schluessel_oder_marke_ist_absicht(schluessel, marke, warnungen):
    with marketing(json.dumps(VOLL).encode()) as m:
        assert aussehen.holen(m.url, schluessel, marke) == {}
    assert m.anfragen == [] and warnungen() == []


@pytest.mark.parametrize("schluessel, marke", [
    (" ", "stadtfest"), (SCHLUESSEL + "\r\nX-Fremd: 1", "stadtfest"), (SCHLUESSEL + "\u20ac", "stadtfest"),
    (SCHLUESSEL, "../x"), (SCHLUESSEL, "Stadtfest"), (SCHLUESSEL, "stadtfest\n"), (SCHLUESSEL, "-fest"),
    (SCHLUESSEL, "a&mandant=b"), (SCHLUESSEL, "a" * 65)])
def test_holen_ohne_anfrage(schluessel, marke, warnungen):
    with marketing(json.dumps(VOLL).encode()) as m:
        assert aussehen.holen(m.url, schluessel, marke) == {}
    assert m.anfragen == []
    assert warnungen() == eine_warnung("Schluessel oder Marke enthaelt unerlaubte Zeichen")
