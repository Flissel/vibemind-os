"""Steuerung und Serverbasis: wer hineinkommt, was angenommen wird, und dass keine Antwort etwas verraet."""
from __future__ import annotations

import http.client
import json
import logging
import re
import socket
import threading
import time
from pathlib import Path

import pytest

from spaces.entwurf import netz, steuerung
from spaces.entwurf.ablage import Ablage
from spaces.entwurf.pfade import KENNUNG

SCHLUESSEL = "probe-schluessel-stadtfest"
GEHEIM = "Losbude mit Riesenrad"
VIER_WEGE = [("POST", "/auftraege"), ("GET", "/auftraege/{k}"), ("POST", "/auftraege/{k}/abbrechen"),
             ("GET", "/health")]
METHODEN = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "TRACE", "CONNECT", "STADTFEST", "get"]


class Laufend:
    """Ein gestarteter Server; `anfrage` nimmt http.client, `roh` schickt Bytes, wie sie sind."""

    def __init__(self, server: netz.Server) -> None:
        self.server = server
        self.port = server.server_port
        self._faden = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
        self._faden.start()

    def schliessen(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self._faden.join()

    def anfrage(self, methode, weg, koerper=None, *, ohne=(), **koepfe):
        """Status, Koepfe und Koerper. `ohne` laesst Koepfe weg, Unterstriche in Namen werden zu Strichen."""
        alle = {"X-Entwurf-Key": SCHLUESSEL}
        if koerper is not None:
            if not isinstance(koerper, bytes):
                koerper = json.dumps(koerper).encode()
            alle |= {"Content-Type": "application/json", "Content-Length": str(len(koerper))}
        alle |= {name.replace("_", "-"): wert for name, wert in koepfe.items()}
        verbindung = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            verbindung.putrequest(methode, weg, skip_host="Host" in alle or "Host" in ohne, skip_accept_encoding=True)
            for name, wert in alle.items():
                if name not in ohne:
                    verbindung.putheader(name, wert)
            verbindung.endheaders(koerper)
            antwort = verbindung.getresponse()
            return antwort.status, antwort.headers, antwort.read()
        finally:
            verbindung.close()

    def json(self, methode, weg, koerper=None, **rest):
        status, _, inhalt = self.anfrage(methode, weg, koerper, **rest)
        return status, json.loads(inhalt)

    def roh(self, daten: bytes, *, senden_beenden=False) -> bytes:
        with socket.create_connection(("127.0.0.1", self.port), timeout=10) as verbindung:
            verbindung.sendall(daten)
            if senden_beenden:
                verbindung.shutdown(socket.SHUT_WR)
            antwort = b""
            while stueck := verbindung.recv(65536):
                antwort += stueck
        return antwort

    def kopf(self, zeile="POST /auftraege HTTP/1.1", *weitere) -> bytes:
        zeilen = [zeile, f"Host: 127.0.0.1:{self.port}", f"X-Entwurf-Key: {SCHLUESSEL}",
                  "Content-Type: application/json", *weitere]
        return "\r\n".join(zeilen).encode() + b"\r\n\r\n"


def status_von(antwort: bytes) -> int:
    treffer = re.match(rb"HTTP/1\.[01] ([0-9]{3}) ", antwort)
    assert treffer, antwort[:80]
    return int(treffer[1])


@pytest.fixture
def ablage(tmp_path: Path) -> Ablage:
    return Ablage(tmp_path / "daten")


@pytest.fixture
def dienst(ablage):
    laufend = Laufend(steuerung.bauen(ablage, SCHLUESSEL, 0))
    yield laufend
    laufend.schliessen()


def bestellung(**aenderung):
    werte = {"titel": "Stadtfest", "beschreibung": "Eine Seite zum Stadtfest",
             "herkunft": {"art": "ideen", "kennung": "idee-1"}}
    return werte | aenderung


def eintragen(ablage, kennung="idee-1"):
    return ablage.anlegen("Stadtfest", GEHEIM, "", "ideen", kennung)[0].kennung


def anzahl(ablage) -> int:
    return len(ablage._liste("1=1"))


# --- Bestellen ---

def test_bestellen(dienst, ablage):
    status, antwort = dienst.json("POST", "/auftraege", bestellung(marke="stadtfest"))
    assert status == 201
    assert KENNUNG.fullmatch(antwort["auftrag"])
    assert antwort == {"auftrag": antwort["auftrag"], "stand": "wartet", "schon_bestellt": False}
    auftrag = ablage.hole(antwort["auftrag"])
    assert (auftrag.titel, auftrag.beschreibung, auftrag.marke) == ("Stadtfest", "Eine Seite zum Stadtfest", "stadtfest")
    assert (auftrag.herkunft_art, auftrag.herkunft_kennung) == ("ideen", "idee-1")


def test_gleiche_herkunft_liefert_den_offenen_auftrag(dienst, ablage):
    erste = dienst.json("POST", "/auftraege", bestellung())[1]["auftrag"]
    assert dienst.json("POST", "/auftraege", bestellung(titel="Anders")) == (
        200, {"auftrag": erste, "stand": "wartet", "schon_bestellt": True})
    ablage.beginnen(erste)
    assert dienst.json("POST", "/auftraege", bestellung()) == (
        200, {"auftrag": erste, "stand": "baut", "schon_bestellt": True})
    ablage.beenden(erste, "fehler")
    status, neu = dienst.json("POST", "/auftraege", bestellung())
    assert status == 201 and neu["auftrag"] != erste


@pytest.mark.parametrize("aenderung", [
    {"beschreibung": "ä" * 300_000},
    {"beschreibung": "🎡" * 300_000},  # im JSON 12 Zeichen je Zeichen, der groesste erlaubte Koerper
    {"beschreibung": "Zeile\r\n\tZeile\n"},
    {"titel": "x" * 200},
    {"titel": "Straße 🎡 & <b>"},
    {"marke": None}, {"marke": ""}, {"marke": "a" * 64},
    {"herkunft": {"art": "rowboat", "kennung": "k" * 300}},
], ids=["lang", "lang-emoji", "umbrueche", "titel-200", "titel-zeichen", "marke-null", "marke-leer", "marke-64",
        "rowboat"])
def test_erlaubte_werte(dienst, ablage, aenderung):
    status, antwort = dienst.json("POST", "/auftraege", bestellung(**aenderung))
    assert status == 201
    auftrag = ablage.hole(antwort["auftrag"])
    for feld in aenderung.keys() & {"titel", "beschreibung"}:
        assert getattr(auftrag, feld) == aenderung[feld]
    assert auftrag.marke == (aenderung.get("marke") or "")


@pytest.mark.parametrize("aenderung", [
    {"beschreibung": "x" * 300_001}, {"beschreibung": ""}, {"beschreibung": " \n\t "}, {"beschreibung": 7},
    {"beschreibung": None}, {"beschreibung": "a\ud800"},
    {"titel": ""}, {"titel": "  "}, {"titel": "x" * 201}, {"titel": "a\nb"}, {"titel": "a\r"}, {"titel": "a\tb"},
    {"titel": "a\x00b"}, {"titel": "a\x7f"}, {"titel": "a\x85b"}, {"titel": "a\u2028b"}, {"titel": "\udfffa"},
    {"titel": True}, {"titel": ["Stadtfest"]},
    {"marke": "A B"}, {"marke": "stadtfest\n"}, {"marke": "\ud800"}, {"marke": 0}, {"marke": False}, {"marke": []},
    {"marke": "a" * 65},
    {"herkunft": None}, {"herkunft": "ideen"}, {"herkunft": []}, {"herkunft": {}}, {"herkunft": {"art": "ideen"}},
    {"herkunft": {"kennung": "idee-1"}},
    *({"herkunft": {"art": art, "kennung": "idee-1"}} for art in ("sonst", "", None, True, ["ideen"], "Ideen")),
    *({"herkunft": {"art": "ideen", "kennung": kennung}}
      for kennung in ("", " ", "k" * 301, 1, True, None, "a\x00", "a\nb", "a\ud800")),
    {"herkunft": {"art": "ideen", "kennung": "idee-1", "mehr": 1}},
    {"unbekannt": 1},
], ids=lambda aenderung: next(iter(aenderung)))
def test_abgelehnte_werte(dienst, ablage, aenderung):
    status, antwort = dienst.json("POST", "/auftraege", bestellung(**aenderung))
    assert status == 400
    assert list(antwort) == ["fehler"] and antwort["fehler"]
    assert anzahl(ablage) == 0


@pytest.mark.parametrize("feld", ["titel", "beschreibung", "herkunft"])
def test_pflichtfeld_fehlt(dienst, ablage, feld):
    werte = bestellung()
    del werte[feld]
    assert dienst.json("POST", "/auftraege", werte)[0] == 400
    assert anzahl(ablage) == 0


@pytest.mark.parametrize("koerper", [
    b"", b"kein json", b"[]", b'"text"', b"null", b"1", b"{", b"\xff\xfe", b"\xef\xbb\xbf{}", b"[" * 200_000,
    b'{"a":' * 100_000, b"9" * 5000, b'{"titel": "\xed\xa0\x80"}',
], ids=["leer", "text", "liste", "zeichenkette", "null", "zahl", "offen", "kein-utf8", "bom", "tief", "tief-objekt",
        "riesenzahl", "surrogat-bytes"])
def test_kein_json_objekt(dienst, ablage, koerper):
    status, antwort = dienst.json("POST", "/auftraege", koerper)
    assert status == 400 and list(antwort) == ["fehler"]
    assert anzahl(ablage) == 0


@pytest.mark.parametrize("typ", ["text/plain", "application/x-www-form-urlencoded", "multipart/form-data; boundary=x",
                                 "application/jsonx", ""])
def test_falscher_inhaltstyp(dienst, ablage, typ):
    assert dienst.json("POST", "/auftraege", bestellung(), Content_Type=typ)[0] == 415
    assert dienst.json("POST", "/auftraege", bestellung(), ohne=["Content-Type"])[0] == 415
    assert anzahl(ablage) == 0


def test_inhaltstyp_mit_zeichensatz(dienst):
    assert dienst.json("POST", "/auftraege", bestellung(), Content_Type="Application/JSON; charset=utf-8")[0] == 201


# --- Laenge des Koerpers ---

@pytest.mark.parametrize(("koepfe", "erwartet"), [
    ([], 411),
    (["Transfer-Encoding: chunked"], 411),
    (["Transfer-Encoding: chunked", "Content-Length: 2"], 400),
    (["Content-Length: 2", "Content-Length: 2"], 400),
    (["Content-Length: 2", "Content-Length: 40"], 400),
    (["Content-Length: -1"], 400),
    (["Content-Length: +2"], 400),
    (["Content-Length: 2, 2"], 400),
    (["Content-Length: 0x2"], 400),
    (["Content-Length: \xb2"], 400),
    (["Content-Length:"], 400),
    ([f"Content-Length: {4 * 1024 * 1024 + 1}"], 413),
    (["Content-Length: " + "9" * 5000], 413),
], ids=lambda wert: str(wert)[:50])
def test_laenge_im_kopf(dienst, ablage, koepfe, erwartet):
    # Kein Koerper folgt: Laese der Dienst ihn trotzdem, kaeme hier keine Antwort.
    beginn = time.monotonic()
    antwort = dienst.roh(dienst.kopf("POST /auftraege HTTP/1.1", *koepfe))
    assert status_von(antwort) == erwartet
    assert b"\r\nConnection: close\r\n" in antwort
    assert time.monotonic() - beginn < 5
    assert anzahl(ablage) == 0


def test_grosser_koerper_bekommt_die_antwort_auch_ungelesen(dienst):
    # Schloesse der Server sofort, saehe der Client unter Windows einen Verbindungsabbruch.
    assert dienst.json("POST", "/auftraege", b"x" * (4 * 1024 * 1024 + 1))[0] == 413
    assert dienst.json("POST", "/auftraege", b"x" * 3_000_000, X_Entwurf_Key="falsch")[0] == 401


def test_koerper_kuerzer_als_angekuendigt(dienst, ablage):
    daten = json.dumps(bestellung()).encode()  # fuer sich eine gueltige Bestellung
    kopf = dienst.kopf("POST /auftraege HTTP/1.1", f"Content-Length: {len(daten) + 1}")
    assert status_von(dienst.roh(kopf + daten, senden_beenden=True)) == 400
    assert anzahl(ablage) == 0


def test_koerper_bleibt_aus(dienst, monkeypatch):
    monkeypatch.setattr(netz.Anfrage, "timeout", 0.1)
    assert status_von(dienst.roh(dienst.kopf("POST /auftraege HTTP/1.1", "Content-Length: 50") + b"{")) == 408


# --- Wer hineinkommt ---

@pytest.mark.parametrize(("methode", "weg"), VIER_WEGE)
@pytest.mark.parametrize("schluessel", [None, "", "falsch", SCHLUESSEL + "x", SCHLUESSEL.upper(), "schlüssel",
                                        "schlüssel".encode(), b"\xff\x80"])
def test_ohne_richtigen_schluessel(dienst, ablage, methode, weg, schluessel):
    kennung = eintragen(ablage)
    koerper = bestellung(herkunft={"art": "ideen", "kennung": "idee-2"}) if weg == "/auftraege" else None
    kopf = {"ohne": ["X-Entwurf-Key"]} if schluessel is None else {"X_Entwurf_Key": schluessel}
    status, antwort = dienst.json(methode, weg.format(k=kennung), koerper, **kopf)
    assert status == 401 and list(antwort) == ["fehler"]
    assert anzahl(ablage) == 1 and ablage.hole(kennung).stand == "wartet"


def test_schluessel_mit_umlaut_passt_auf_seine_bytes(ablage):
    laufend = Laufend(steuerung.bauen(ablage, "schlüssel-stadtfest", 0))
    try:
        assert laufend.json("GET", "/health", X_Entwurf_Key="schlüssel-stadtfest".encode())[0] == 200
        assert laufend.json("GET", "/health", X_Entwurf_Key="schlüssel-stadtfest")[0] == 401  # latin-1
    finally:
        laufend.schliessen()


def test_leerer_schluessel_ist_verboten(ablage):
    with pytest.raises(ValueError):
        steuerung.bauen(ablage, "", 0)


@pytest.mark.parametrize("herkunft", ["null", "http://127.0.0.1:8181", "https://example.org", ""])
@pytest.mark.parametrize(("methode", "weg"), [*VIER_WEGE, ("OPTIONS", "/auftraege"), ("GET", "/gibt-es-nicht")])
def test_origin_wird_immer_abgelehnt(dienst, ablage, methode, weg, herkunft):
    kennung = eintragen(ablage)
    koerper = bestellung(herkunft={"art": "ideen", "kennung": "idee-2"}) if weg == "/auftraege" else None
    status, koepfe, _ = dienst.anfrage(methode, weg.format(k=kennung), koerper, Origin=herkunft)
    assert status == 403
    assert not [name for name in koepfe if name.lower().startswith("access-control-")]
    assert anzahl(ablage) == 1 and ablage.hole(kennung).stand == "wartet"


def test_formular_einer_fremden_seite(dienst):
    status = dienst.anfrage("POST", "/auftraege", b"--x--\r\n", Origin="https://example.org",
                            Content_Type="multipart/form-data; boundary=x")[0]
    assert status == 403


@pytest.mark.parametrize("rechner", ["example.org", "127.0.0.1:1", "127.0.0.1", "localhost", "", "example.org:{p}",
                                     "127.0.0.1:{p}.example.org", "localhost.:{p}", "[::1]:{p}", "0.0.0.0:{p}"])
def test_fremder_host(dienst, rechner):
    assert dienst.json("GET", "/health", Host=rechner.format(p=dienst.port))[0] == 403


def test_host(dienst):
    assert dienst.json("GET", "/health", ohne=["Host"])[0] == 403
    assert dienst.json("GET", "/health", Host=f"localhost:{dienst.port}")[0] == 200
    assert dienst.json("GET", "/health", Host=f"127.0.0.1:{dienst.port}")[0] == 200


@pytest.mark.parametrize(("doppelt", "erwartet"), [
    ("Host: 127.0.0.1:{p}", 403), ("Host: example.org", 403), ("X-Entwurf-Key: " + SCHLUESSEL, 401),
    ("X-Entwurf-Key: falsch", 401), ("Origin: null\r\nOrigin: null", 403), ("Content-Type: application/json", 415),
])
def test_doppelte_koepfe(dienst, ablage, doppelt, erwartet):
    kopf = dienst.kopf("POST /auftraege HTTP/1.1", "Content-Length: 2", doppelt.format(p=dienst.port))
    assert status_von(dienst.roh(kopf + b"{}")) == erwartet
    assert anzahl(ablage) == 0


def test_reihenfolge_der_pruefung(dienst):
    assert dienst.anfrage("GET", "/x", Host="example.org", X_Entwurf_Key="falsch")[0] == 403
    assert dienst.anfrage("GET", "/x", Origin="null", X_Entwurf_Key="falsch")[0] == 403
    assert dienst.anfrage("GET", "/x", X_Entwurf_Key="falsch")[0] == 401
    assert dienst.anfrage("GET", "/x")[0] == 404


@pytest.mark.parametrize("methode", METHODEN)
def test_jede_methode_wird_geprueft(dienst, methode):
    assert dienst.anfrage(methode, "/health", Host="example.org")[0] == 403
    assert dienst.anfrage(methode, "/health", Origin="null")[0] == 403
    assert dienst.anfrage(methode, "/health", ohne=["X-Entwurf-Key"])[0] == 401
    assert dienst.anfrage(methode, "/health")[0] == (200 if methode == "GET" else 405)
    assert dienst.anfrage(methode, "/gibt-es-nicht")[0] == 404


@pytest.mark.parametrize("stoerung", [b"Unsinn ohne Trenner", b"Origin : null", b"A: b\r\rC: d"])
def test_unlesbare_kopfzeile_verdeckt_nichts(dienst, stoerung):
    # Der Parser hoert bei solchen Zeilen auf; ein Origin dahinter fiele sonst nicht auf.
    zeilen = [b"GET /health HTTP/1.1", f"Host: 127.0.0.1:{dienst.port}".encode(),
              f"X-Entwurf-Key: {SCHLUESSEL}".encode(), stoerung, b"Origin: null"]
    assert status_von(dienst.roh(b"\r\n".join(zeilen) + b"\r\n\r\n")) == 400


@pytest.mark.parametrize("typ", ["multipart/x; boundary=x", "message/rfc822", "message/delivery-status"])
def test_inhaltstyp_verdeckt_kein_origin(dienst, typ):
    # Der Mailparser liest sonst, was nach "--x--" kommt, als Teil einer Nachricht.
    zeilen = ["GET /health HTTP/1.1", f"Host: 127.0.0.1:{dienst.port}", f"X-Entwurf-Key: {SCHLUESSEL}",
              f"Content-Type: {typ}", "--x--", "Origin: null"]
    assert status_von(dienst.roh("\r\n".join(zeilen).encode() + b"\r\n\r\n")) == 400


@pytest.mark.parametrize("typ", [b"multipart/x; boundary*=idna'de'%ff..", b"multipart/x; boundary*=a\x00b'de'x"])
def test_unlesbarer_inhaltstyp_bekommt_eine_antwort(dienst, typ):
    def senden(zeile, *weitere):
        return status_von(dienst.roh(dienst.kopf(zeile, *weitere).replace(b"application/json", typ)))

    assert senden("GET /health HTTP/1.1") == 200
    assert senden("GET /health HTTP/1.1", "Origin: null") == 403
    assert senden("POST /auftraege HTTP/1.1", "Content-Length: 2") == 415


def test_langer_inhaltstyp_kostet_keine_rechenzeit(dienst):
    typ = 'multipart/x; a="' + ";" * 65_000
    beginn = time.monotonic()
    for _ in range(5):  # zusammen einige Sekunden, wenn der Mailparser die Parameter zerlegt
        assert dienst.anfrage("GET", "/health", X_Entwurf_Key="falsch", Content_Type=typ)[0] == 401
    assert time.monotonic() - beginn < 1.5


# --- Wege ---

def test_gesund(dienst):
    status, koepfe, inhalt = dienst.anfrage("GET", "/health")
    assert (status, json.loads(inhalt)) == (200, {"status": "ok"})
    assert koepfe["Content-Type"] == "application/json"
    assert koepfe["Connection"] == "close"


@pytest.mark.parametrize("weg", [
    "/", "/auftraege/", "/health/", "/health?x=1", "/auftraege/aaaaaaaaaaaaaaaa", "/auftraege/AAAAAAAAAAAAAAAA",
    "/auftraege/../x", "/auftraege/..%2fx", "/auftraege/%00", "/auftraege/a/b/c", "http://127.0.0.1/health", "*",
])
def test_unbekannter_weg(dienst, weg):
    # Aus einer ganzen Adresse naehme http.client sonst den Host.
    status, antwort = dienst.json("GET", weg, Host=f"127.0.0.1:{dienst.port}")
    assert status == 404 and list(antwort) == ["fehler"]


def test_falsche_methode(dienst, ablage):
    kennung = eintragen(ablage)
    for methode, weg, erlaubt in [("GET", "/auftraege", "POST"), ("DELETE", f"/auftraege/{kennung}", "GET"),
                                  ("GET", f"/auftraege/{kennung}/abbrechen", "POST"), ("POST", "/health", "GET")]:
        status, koepfe, _ = dienst.anfrage(methode, weg)
        assert (status, koepfe["Allow"]) == (405, erlaubt)
    assert ablage.hole(kennung).stand == "wartet"


def test_head_hat_keinen_koerper(dienst):
    antwort = dienst.roh(dienst.kopf("HEAD /health HTTP/1.1"))
    assert status_von(antwort) == 405
    assert antwort.endswith(b"\r\n\r\n")


# --- Zeigen und Abbrechen ---

def test_zeigen_wartet(dienst, ablage):
    kennung = eintragen(ablage)
    status, _, inhalt = dienst.anfrage("GET", f"/auftraege/{kennung}")
    assert status == 200
    assert json.loads(inhalt) == {"auftrag": kennung, "titel": "Stadtfest", "stand": "wartet", "fassung": 0,
                                  "dauer_s": None, "fehler": "", "ohne_markenaussehen": False, "vermerke": []}
    assert GEHEIM.encode() not in inhalt


def test_zeigen_nach_dem_lauf(tmp_path):
    jetzt = [time.time() - 100]
    ablage = Ablage(tmp_path / "daten", lambda: jetzt[0])
    laufend = Laufend(steuerung.bauen(ablage, SCHLUESSEL, 0))
    try:
        fertig, gescheitert = eintragen(ablage, "a"), eintragen(ablage, "b")
        for kennung in (fertig, gescheitert):
            ablage.beginnen(kennung)
        dauer = laufend.json("GET", f"/auftraege/{fertig}")[1]["dauer_s"]
        assert type(dauer) is int and 100 <= dauer <= 110  # laeuft noch: bis jetzt
        jetzt[0] += 42.9
        ablage.merken(fertig, ohne_marke=True, vermerke=["Zwei Dateien fehlen"], projekt_id="geheimes-projekt")
        ablage.beenden(fertig, "fertig", fassung=1)
        ablage.beenden(gescheitert, "fehler", fehler="Der Lauf hat zu lange gedauert")
        assert laufend.json("GET", f"/auftraege/{fertig}")[1] == {
            "auftrag": fertig, "titel": "Stadtfest", "stand": "fertig", "fassung": 1, "dauer_s": 42, "fehler": "",
            "ohne_markenaussehen": True, "vermerke": ["Zwei Dateien fehlen"]}
        zweiter = laufend.json("GET", f"/auftraege/{gescheitert}")[1]
        assert (zweiter["stand"], zweiter["fehler"]) == ("fehler", "Der Lauf hat zu lange gedauert")
    finally:
        laufend.schliessen()


def test_dauer_ist_nie_negativ(tmp_path):
    ablage = Ablage(tmp_path / "daten", lambda: time.time() + 1000)  # die Uhr wurde zurueckgestellt
    laufend = Laufend(steuerung.bauen(ablage, SCHLUESSEL, 0))
    try:
        kennung = eintragen(ablage)
        ablage.beginnen(kennung)
        assert laufend.json("GET", f"/auftraege/{kennung}")[1]["dauer_s"] == 0
    finally:
        laufend.schliessen()


def test_abbrechen(dienst, ablage):
    wartend, bauend = eintragen(ablage, "a"), eintragen(ablage, "b")
    ablage.beginnen(bauend)
    for kennung in (wartend, bauend):
        assert dienst.json("POST", f"/auftraege/{kennung}/abbrechen") == (
            200, {"auftrag": kennung, "stand": "abgebrochen"})
        assert ablage.hole(kennung).stand == "abgebrochen"
        status, antwort = dienst.json("POST", f"/auftraege/{kennung}/abbrechen")
        assert status == 409 and list(antwort) == ["fehler"]
    assert dienst.json("GET", f"/auftraege/{wartend}")[1]["dauer_s"] is None  # nie gestartet


@pytest.mark.parametrize("kennung", ["aaaaaaaaaaaaaaaa", "AAAAAAAAAAAAAAAA", ".."])
def test_abbrechen_unbekannt(dienst, kennung):
    assert dienst.json("POST", f"/auftraege/{kennung}/abbrechen")[0] == 404


# --- Fehlerantworten verraten nichts ---

@pytest.mark.parametrize(("zeilen", "erwartet"), [
    (b"STADTFEST\r\n\r\n", 400),
    (b"POST /stadtfest\r\n\r\n", 400),
    (b"GET /stadtfest HTTP/stadtfest\r\n\r\n", 400),
    (b"GET /stadtfest zu viele Teile HTTP/1.1\r\n\r\n", 400),
    (b"GET /stadtfest HTTP/2.0\r\n\r\n", 505),
    (b"STADTFEST / HTTP/1.1\r\n\r\n", 403),
    (b"GET /" + b"stadtfest" * 8000 + b" HTTP/1.1\r\n\r\n", 414),
    (b"GET / HTTP/1.1\r\nStadtfest: " + b"stadtfest" * 8000 + b"\r\n\r\n", 431),
    (b"GET / HTTP/1.1\r\n" + b"Stadtfest: stadtfest\r\n" * 200 + b"\r\n", 431),
    (b"GET /stadtfest\r\n\r\n", 403),
    (b"GET /stadtfest HTTP/0.9\r\n\r\n", 403),
    (b"GET / HTTP/0.9\r\nStadtfest: " + b"stadtfest" * 8000 + b"\r\n\r\n", 431),
], ids=lambda wert: str(wert)[:40])
def test_eigene_fehler_der_basisklasse(ablage, monkeypatch, zeilen, erwartet, capfd):
    monkeypatch.setattr(netz.Anfrage, "koepfe", {"X-Probe": "immer"})
    laufend = Laufend(steuerung.bauen(ablage, SCHLUESSEL, 0))
    try:
        antwort = laufend.roh(zeilen)
    finally:
        laufend.schliessen()
    assert status_von(antwort) == erwartet
    kopf, _, inhalt = antwort.partition(b"\r\n\r\n")
    assert b"stadtfest" not in antwort.lower()
    assert kopf.count(b"X-Probe: immer") == 1 and kopf.count(b"Connection: close") == 1
    assert b"Python" not in kopf and b"BaseHTTP" not in kopf
    assert list(json.loads(inhalt)) == ["fehler"]
    assert capfd.readouterr().err == ""


def test_zusatzkoepfe_auf_jeder_antwort(ablage, monkeypatch):
    monkeypatch.setattr(netz.Anfrage, "koepfe", {"X-Probe": "immer"})
    laufend = Laufend(steuerung.bauen(ablage, SCHLUESSEL, 0))
    monkeypatch.setattr(ablage, "hole", lambda _: 1 / 0)
    try:
        for erwartet, methode, weg, rest in [
            (200, "GET", "/health", {}), (201, "POST", "/auftraege", {"koerper": bestellung()}),
            (400, "POST", "/auftraege", {"koerper": []}), (401, "GET", "/health", {"X_Entwurf_Key": "falsch"}),
            (403, "GET", "/health", {"Origin": "null"}), (404, "GET", "/x", {}), (405, "PUT", "/health", {}),
            (500, "GET", "/auftraege/aaaaaaaaaaaaaaaa", {}),
        ]:
            status, koepfe, _ = laufend.anfrage(methode, weg, **rest)
            assert (status, koepfe.get_all("X-Probe")) == (erwartet, ["immer"])
    finally:
        laufend.schliessen()


def test_unerwarteter_fehler(dienst, ablage, monkeypatch, caplog, capfd):
    def kaputt(*_):
        raise RuntimeError(GEHEIM + SCHLUESSEL)

    monkeypatch.setattr(ablage, "anlegen", kaputt)
    with caplog.at_level(logging.DEBUG):
        status, antwort = dienst.json("POST", "/auftraege", bestellung(beschreibung=GEHEIM))
    assert (status, antwort) == (500, {"fehler": "Unerwarteter Fehler im Entwurfsdienst"})
    assert "RuntimeError" in caplog.text
    assert GEHEIM not in caplog.text and SCHLUESSEL not in caplog.text and "Traceback" not in caplog.text
    assert capfd.readouterr().err == ""


def test_fehler_beim_lesen_der_koepfe(dienst, monkeypatch, caplog, capfd):
    def kaputt(*_, **__):
        raise RuntimeError(GEHEIM)

    monkeypatch.setattr(http.client, "parse_headers", kaputt)
    antwort = dienst.roh(b"GET /health HTTP/1.1\r\n\r\n")
    assert status_von(antwort) == 500
    assert json.loads(antwort.partition(b"\r\n\r\n")[2]) == {"fehler": "Unerwarteter Fehler im Entwurfsdienst"}
    assert "RuntimeError" in caplog.text and GEHEIM not in caplog.text
    assert capfd.readouterr().err == ""


def test_kein_zugriffslog(dienst, ablage, caplog, capfd):
    with caplog.at_level(logging.DEBUG):
        kennung = dienst.json("POST", "/auftraege", bestellung(titel=GEHEIM))[1]["auftrag"]
        dienst.json("GET", f"/auftraege/{kennung}")
        dienst.json("GET", "/geheimer-weg", X_Entwurf_Key="falsch")
    ausgabe = caplog.text + "".join(capfd.readouterr())
    assert ausgabe == ""


# --- Serverbasis ---

class _Probe(netz.Anfrage):
    def bearbeiten(self) -> None:
        if self.path == "/kopf":
            self.antworten(200, b"ok", "text/plain", {"X-Eigen": "nicht latin-1: 🎡"})
        elif self.path == "/weg":
            raise ConnectionResetError(GEHEIM)
        elif self.path == "/danach":
            self.antworten(200, b"ok", "text/plain")
            raise RuntimeError(GEHEIM)
        else:
            self.antworten(200, b"ok", "text/plain", {"X-Eigen": "eigen"})


@pytest.fixture
def probe():
    laufend = Laufend(netz.Server((netz.HOST, 0), _Probe))
    yield laufend
    laufend.schliessen()


def test_antworten(probe):
    status, koepfe, inhalt = probe.anfrage("GET", "/")
    assert (status, koepfe["X-Eigen"], koepfe["Content-Type"], inhalt) == (200, "eigen", "text/plain", b"ok")
    status, koepfe, inhalt = probe.anfrage("HEAD", "/")
    assert (status, koepfe["Content-Length"], inhalt) == (200, "2", b"")


def test_scheitern_mitten_in_der_antwort(probe, caplog, capfd):
    status, koepfe, _ = probe.anfrage("GET", "/kopf")  # noch nichts gesendet: saubere 500
    assert status == 500 and koepfe.get_all("Content-Type") == ["application/json"]
    assert probe.roh(probe.kopf("GET /danach HTTP/1.1")).count(b"HTTP/1.") == 1  # schon gesendet: keine zweite
    assert probe.roh(probe.kopf("GET /weg HTTP/1.1")) == b""
    assert GEHEIM not in caplog.text
    assert capfd.readouterr().err == ""


def test_stumme_verbindung_endet(dienst, monkeypatch):
    assert netz.Anfrage.timeout == 30
    monkeypatch.setattr(netz.Anfrage, "timeout", 0.1)
    assert dienst.roh(b"") == b""
    assert dienst.roh(b"GET /health HTTP/1.1\r\nHost: ") == b""


def test_nachlauf_ist_begrenzt(dienst, monkeypatch):
    # Der Client schliesst nicht von selbst; der Faden darf trotzdem nicht haengen bleiben.
    monkeypatch.setattr(netz, "_NACHLAUF_S", 0.05)
    vorher = set(threading.enumerate())
    with socket.create_connection(("127.0.0.1", dienst.port), timeout=10) as verbindung:
        verbindung.sendall(dienst.kopf("GET /health HTTP/1.1"))
        while verbindung.recv(65536):
            pass
        ende = time.monotonic() + 5
        while (neue := set(threading.enumerate()) - vorher) and time.monotonic() < ende:
            time.sleep(0.01)
        assert not neue


def test_nur_lokal_und_nur_einmal_je_port(dienst, ablage):
    assert dienst.server.server_address == ("127.0.0.1", dienst.port)
    with pytest.raises(OSError):
        steuerung.bauen(ablage, SCHLUESSEL, dienst.port)


def test_port_laesst_sich_nicht_uebernehmen(dienst):
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        assert dienst.server.socket.getsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE)
    with socket.socket() as fremd:
        fremd.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        with pytest.raises(OSError):
            fremd.bind(("127.0.0.1", dienst.port))
