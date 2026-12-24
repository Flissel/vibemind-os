"""Der Starter als Dienst: Zeichen, Wege und Schutz an einem echten Anschluss, Start, Strg+C.

Kein Test startet ein Programm oder eine App: Der Lauf dahinter ist eine Attrappe oder ein echter ``Starter`` mit
eingesetzten Attrappen. Die Ports vergibt das System.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import logging
import runpy
import signal
import socket
import subprocess
import sys
import threading
import time
from functools import partial

import pytest

from spaces.desktop import app_start, blick
from spaces.desktop.sprache.uebergabe import lese_zeichen, sprach_zeichen
from spaces.desktop.starter import dienst
from spaces.desktop.starter.auswertung import Merkmale
from spaces.desktop.starter.dienst import FENSTER_S, KOPF, server_bauen, zeichen
from spaces.desktop.starter.einstellungen import Einstellungen
from spaces.desktop.starter.lauf import Starter

SCHLUESSEL = "erfundener-schluessel-des-starters-0123456789"
JETZT = 1_700_000_000
A, B = "a" * 32, "b" * 32
AUFTRAG = "Schreibe den vertraulichen Satz"
ERGEBNIS = "Vertrauliches Ergebnis"
LAUF = {"id": A, "auftrag": AUFTRAG, "app": "editor", "trocken": True, "grenze_s": 480}
STAND = {"grund": None, "lauf": {"id": A, "zustand": "beendet", "seit_s": 3, "ergebnis": {"text": ERGEBNIS}}}
KOERPER = {("GET", "/stand"): b"", ("POST", "/lauf"): json.dumps(LAUF).encode(),
           ("POST", "/stopp"): json.dumps({"id": A}).encode()}
GEDULD_S = 5.0

alle_wege = pytest.mark.parametrize("methode, weg", sorted(KOERPER))


@pytest.fixture(autouse=True)
def schranke(monkeypatch):
    """Kein Test startet ein Programm oder liest Fenster. Der Verstoß zählt auch, wenn der Code ihn schluckt."""
    verstoesse = []

    def verboten(name):
        def rufen(*_, **__):
            verstoesse.append(name)
            raise AssertionError(f"Echter Aufruf: {name}")
        return rufen

    monkeypatch.setattr(subprocess, "Popen", verboten("Popen"))
    monkeypatch.setattr(app_start, "starten", verboten("starten"))
    monkeypatch.setattr(blick, "sichtbare_fenster", verboten("sichtbare_fenster"))
    yield
    assert verstoesse == []


def bis(bedingung, was: str):
    ende = time.monotonic() + GEDULD_S
    while not (wert := bedingung()):
        assert time.monotonic() < ende, f"kam nicht: {was}"
        time.sleep(0.005)
    return wert


def nein(status: int, grund: str):
    return status, {"ok": False, "grund": grund}


def ruf(port, jetzt, methode, weg, koerper=b"", *, mit=None, host="127.0.0.1", koepfe=(), laenge=None):
    """Status und JSON. ``mit``: die Werte des Zeichen-Kopfs; ohne Angabe ein frisches, gültiges Zeichen."""
    if isinstance(koerper, dict):
        koerper = json.dumps(koerper).encode()
    if mit is None:
        mit = [zeichen(SCHLUESSEL, methode, weg, koerper, int(jetzt))]
    verbindung = http.client.HTTPConnection("127.0.0.1", port, timeout=GEDULD_S * 2)
    try:
        verbindung.putrequest(methode, weg, skip_host=True, skip_accept_encoding=True)
        for einer in host if isinstance(host, list) else [host]:
            if einer is not None:
                verbindung.putheader("Host", einer if ":" in einer else f"{einer}:{port}")
        for einer in mit:
            verbindung.putheader(KOPF, einer)
        for name, wert in koepfe:
            verbindung.putheader(name, wert)
        if koerper or methode == "POST" or laenge is not None:
            verbindung.putheader("Content-Length", str(len(koerper)) if laenge is None else laenge)
        verbindung.endheaders(koerper or None)
        antwort = verbindung.getresponse()
        roh = antwort.read()
        assert antwort.getheader("Cache-Control") == "no-store"
        return antwort.status, json.loads(roh) if roh else None
    finally:
        verbindung.close()


def angaben(**mehr) -> Einstellungen:
    return Einstellungen(**{"port": 0, "gehirn_port": 8184, "exe": None, "abo_url": "", "modell": "sonnet",
                            "runden": 10, "schluessel": SCHLUESSEL} | mehr)


class Lauf:
    """Steht für ``Starter``: merkt sich jeden Aufruf und antwortet, was der Test will."""

    def __init__(self) -> None:
        self.rufe: list = []
        self.grund: str | None = None
        self.gestoppt = True
        self.fehler: Exception | None = None

    def stand(self):
        self.rufe.append("stand")
        if self.fehler is not None:
            raise self.fehler
        return STAND

    def beginnen(self, kennung, auftrag, app, *, trocken, grenze_s):
        self.rufe.append(("beginnen", kennung, auftrag, app, trocken, grenze_s))
        return self.grund

    def stoppen(self, kennung):
        self.rufe.append(("stoppen", kennung))
        return self.gestoppt


class Dienst:
    def __init__(self, starter, **mehr) -> None:
        self.jetzt = float(JETZT)
        self.server = server_bauen(angaben(**mehr), starter, uhr=lambda: self.jetzt)
        self.port = self.server.server_address[1]
        self.faden = threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True)
        self.faden.start()

    def ruf(self, methode, weg, koerper=b"", **mehr):
        return ruf(self.port, self.jetzt, methode, weg, koerper, **mehr)

    def schliessen(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.faden.join(GEDULD_S)


@pytest.fixture
def lauf():
    return Lauf()


@pytest.fixture
def bauen():
    dienste = []

    def los(starter, **mehr) -> Dienst:
        dienste.append(Dienst(starter, **mehr))
        return dienste[-1]

    yield los
    for einer in dienste:
        einer.schliessen()


@pytest.fixture
def d(bauen, lauf):
    return bauen(lauf)


# --- Zeichen --------------------------------------------------------------------------------


FESTER_WERT = "1700000000.cb6290f55bf3cdc85677aa964c0bc22f96eca692af1d2996875bb7604766bd71"


def test_zeichen_hat_genau_diesen_wert():
    """Die Gegenseite im Gehirn hält denselben Wert fest. Gerechnet hier ein zweites Mal, HMAC nach RFC 2104."""
    schluessel = b"k" * 32 + b"\0" * 32         # auf die Blockgröße von SHA-256 aufgefüllt
    stoff = (b"starter-v1\n1700000000\nPOST /stopp\n"
             b"44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a")       # SHA-256 von {}
    innen = hashlib.sha256(bytes(b ^ 0x36 for b in schluessel) + stoff).digest()
    aussen = hashlib.sha256(bytes(b ^ 0x5C for b in schluessel) + innen).hexdigest()
    assert zeichen("k" * 32, "POST", "/stopp", b"{}", 1_700_000_000) == FESTER_WERT == f"1700000000.{aussen}"


def test_namen_die_die_gegenseite_kennt():
    assert (KOPF, FENSTER_S) == ("X-Vibemind-Starter", 60)


# --- Wege -----------------------------------------------------------------------------------


def test_stand(d, lauf):
    assert d.ruf("GET", "/stand") == (200, {"ok": True, "dienst": "desktop-starter", **STAND})
    assert lauf.rufe == ["stand"]


@pytest.mark.parametrize("trocken", [True, False])
def test_lauf_beginnt(d, lauf, trocken):
    assert d.ruf("POST", "/lauf", LAUF | {"trocken": trocken}) == (200, {"ok": True})
    assert lauf.rufe == [("beginnen", A, AUFTRAG, "editor", trocken, 480)]
    assert lauf.rufe[0][4] is trocken


@pytest.mark.parametrize("grund", ["zweiter_beschaeftigt", "zweiter_aufruf_falsch", "gestoppt"])
def test_lauf_beginnt_nicht(d, lauf, grund):
    lauf.grund = grund
    assert d.ruf("POST", "/lauf", LAUF) == nein(409, grund)


def test_stopp(d, lauf):
    assert d.ruf("POST", "/stopp", {"id": A}) == (200, {"ok": True})
    assert lauf.rufe == [("stoppen", A)]


def test_stopp_der_nicht_ankommt_ist_nie_ein_ok(d, lauf):
    lauf.gestoppt = False
    assert d.ruf("POST", "/stopp", {"id": A}) == nein(503, "reagiert_nicht")


@pytest.mark.parametrize("weg", ["/", "/healthz", "/stand/", "/stand?a=1", "/lauf/x", "http://127.0.0.1/stand"])
@pytest.mark.parametrize("methode", ["GET", "POST"])
def test_alles_andere_ist_404(d, lauf, methode, weg):
    assert d.ruf(methode, weg) == nein(404, "unbekannt")
    assert lauf.rufe == []


@pytest.mark.parametrize("methode, weg", [
    (methode, weg) for methode in ("GET", "POST", "PUT", "DELETE", "HEAD", "OPTIONS", "QUATSCH")
    for weg in ("/stand", "/lauf", "/stopp") if (methode, weg) not in KOERPER])
def test_falsche_methode_ist_405(d, lauf, methode, weg):
    assert d.ruf(methode, weg)[0] == 405
    assert lauf.rufe == []


# --- Körper ---------------------------------------------------------------------------------


@pytest.mark.parametrize("weg, koerper", [
    *[("/lauf", {n: w for n, w in LAUF.items() if n != fehlt}) for fehlt in LAUF],
    ("/lauf", LAUF | {"programm": "x"}),
    ("/lauf", LAUF | {"id": 1}), ("/lauf", LAUF | {"id": None}), ("/lauf", LAUF | {"auftrag": [AUFTRAG]}),
    ("/lauf", LAUF | {"app": {}}),
    ("/lauf", LAUF | {"trocken": 0}), ("/lauf", LAUF | {"trocken": 1}), ("/lauf", LAUF | {"trocken": "false"}),
    ("/lauf", LAUF | {"trocken": None}),
    ("/lauf", LAUF | {"grenze_s": True}), ("/lauf", LAUF | {"grenze_s": 480.0}), ("/lauf", LAUF | {"grenze_s": "480"}),
    ("/stopp", {}), ("/stopp", {"id": 1}), ("/stopp", {"id": None}), ("/stopp", {"id": A, "auftrag": AUFTRAG}),
    *[(weg, roh) for weg in ("/lauf", "/stopp") for roh in (
        b"", b"{", b"[]", b"null", b'"id"', b'["id"]', b"\xff\xfe\xfd", b"[" * 16_000,
        b'{"id": ' + b"9" * 5000 + b"}")],
])
def test_falscher_koerper_ist_400(d, lauf, caplog, weg, koerper):
    assert d.ruf("POST", weg, koerper) == nein(400, "zweiter_aufruf_falsch")
    assert lauf.rufe == [] and caplog.text == ""


@pytest.mark.parametrize("kennung", ["", "A" * 32, "kein hex", "a" * 5000, "a" * 31, A + "\n"],
                         ids=["leer", "groß", "kein hex", "zu lang", "zu kurz", "Zeilenende"])
def test_ein_stopp_mit_unzulaessiger_kennung_ist_400(d, lauf, kennung):
    """Ein „ok“ hieße für den Aufrufer, dass nichts mehr läuft."""
    assert d.ruf("POST", "/stopp", {"id": kennung}) == nein(400, "zweiter_aufruf_falsch")
    assert lauf.rufe == []


def test_koerper_bis_16_kb(d, lauf):
    leer = len(json.dumps(LAUF | {"auftrag": ""}))
    satz = "a" * (16 * 1024 - leer)
    assert d.ruf("POST", "/lauf", LAUF | {"auftrag": satz}) == (200, {"ok": True})
    assert lauf.rufe[0][2] == satz


@pytest.mark.parametrize("bytes_", [16 * 1024 + 1, 60_000, 1024 * 1024])
def test_ein_zu_grosser_koerper_ist_413_und_die_antwort_kommt_an(d, lauf, bytes_):
    """Bliebe er ungelesen, risse Windows die Verbindung oft vor der Antwort ab, aber nicht immer: darum mehrmals."""
    for _ in range(20):
        assert d.ruf("POST", "/lauf", b"a" * bytes_) == nein(413, "zu_gross")
    assert lauf.rufe == []


@pytest.mark.parametrize("laenge", [str(1024 * 1024 + 1), "9" * 30, "9" * 5000], ids=len)
def test_ein_riesiger_koerper_ist_413_ohne_ihn_zu_lesen(d, lauf, laenge):
    """Die Antwort kommt, obwohl kein Byte des Körpers unterwegs ist."""
    assert d.ruf("POST", "/lauf", laenge=laenge) == nein(413, "zu_gross")
    assert lauf.rufe == []


@pytest.mark.parametrize("laenge", ["", "-1", "+2", "zwei", "1e3", "\xb2"])
def test_eine_unlesbare_laenge_ist_400(d, lauf, laenge):
    assert d.ruf("POST", "/stopp", laenge=laenge.encode("latin-1")) == nein(400, "zweiter_aufruf_falsch")
    assert lauf.rufe == []


def test_zwei_laengen_sind_400(d, lauf):
    koepfe = [("Content-Length", str(len(KOERPER["POST", "/stopp"])))]
    assert d.ruf("POST", "/stopp", koepfe=koepfe) == nein(400, "zweiter_aufruf_falsch")
    assert lauf.rufe == []


def test_ein_abgerissener_koerper_ist_400(d, lauf):
    """Auch wenn das Zeichen zu dem passt, was ankam."""
    koerper = KOERPER["POST", "/stopp"]
    kopf = zeichen(SCHLUESSEL, "POST", "/stopp", koerper, JETZT)
    with socket.create_connection(("127.0.0.1", d.port), timeout=GEDULD_S) as roh:
        roh.sendall(f"POST /stopp HTTP/1.1\r\nHost: 127.0.0.1:{d.port}\r\n{KOPF}: {kopf}\r\n"
                    f"Content-Length: {len(koerper) + 1}\r\n\r\n".encode() + koerper)
        roh.shutdown(socket.SHUT_WR)
        antwort = b"".join(iter(lambda: roh.recv(4096), b""))
    assert b" 400 " in antwort.splitlines()[0] and lauf.rufe == []


# --- Zeichen an der Tür ---------------------------------------------------------------------


@alle_wege
@pytest.mark.parametrize("faelschung", [
    "ohne", "leer", "Unsinn", "falscher Schlüssel", "zu alt", "zu neu", "anderer Körper", "anderer Weg",
    "andere Methode", "andere Zeit", "führende Null", "Großbuchstaben", "angehängt", "zwei Köpfe", "nicht ASCII",
    "nicht ASCII angehängt",
    "Sprachdienst", "Sprachdienst lesen"])
def test_ohne_gueltiges_zeichen_ist_403(d, lauf, methode, weg, faelschung):
    koerper = KOERPER[methode, weg]
    gut = zeichen(SCHLUESSEL, methode, weg, koerper, JETZT)
    mit = {
        "ohne": [],
        "leer": [""],
        "Unsinn": ["unsinn"],
        "falscher Schlüssel": [zeichen("x" * 32, methode, weg, koerper, JETZT)],
        "zu alt": [zeichen(SCHLUESSEL, methode, weg, koerper, JETZT - FENSTER_S - 1)],
        "zu neu": [zeichen(SCHLUESSEL, methode, weg, koerper, JETZT + FENSTER_S + 1)],
        "anderer Körper": [zeichen(SCHLUESSEL, methode, weg, koerper + b" ", JETZT)],
        "anderer Weg": [zeichen(SCHLUESSEL, methode, "/anders", koerper, JETZT)],
        "andere Methode": [zeichen(SCHLUESSEL, "PUT", weg, koerper, JETZT)],
        "andere Zeit": [f"{JETZT + 1}.{gut.partition('.')[2]}"],
        "führende Null": ["0" + gut],
        "Großbuchstaben": [gut.upper()],
        "angehängt": [gut + "0"],
        "zwei Köpfe": [gut, gut],
        "nicht ASCII": [gut[:-1].encode() + b"\xb2"],
        "nicht ASCII angehängt": [gut.encode() + b"\xb2"],
        "Sprachdienst": [sprach_zeichen(SCHLUESSEL, koerper.decode(), JETZT)],
        "Sprachdienst lesen": [lese_zeichen(SCHLUESSEL, JETZT)],
    }[faelschung]
    assert d.ruf(methode, weg, koerper, mit=mit) == nein(403, "zweiter_schluessel")
    assert lauf.rufe == []


@alle_wege
@pytest.mark.parametrize("schluessel", ["", SCHLUESSEL])
def test_ohne_eigenen_schluessel_gilt_kein_zeichen(bauen, lauf, methode, weg, schluessel):
    koerper = KOERPER[methode, weg]
    mit = [zeichen(schluessel, methode, weg, koerper, JETZT)]
    assert bauen(lauf, schluessel="").ruf(methode, weg, koerper, mit=mit) == nein(403, "zweiter_schluessel")
    assert lauf.rufe == []


def test_das_zeichen_wird_vor_dem_json_geprueft(d):
    assert d.ruf("POST", "/lauf", b"{", mit=[]) == nein(403, "zweiter_schluessel")


@pytest.mark.parametrize("versatz", [-FENSTER_S, FENSTER_S])
def test_am_rand_des_fensters_gilt_es_noch(d, versatz):
    mit = [zeichen(SCHLUESSEL, "GET", "/stand", b"", JETZT + versatz)]
    assert d.ruf("GET", "/stand", mit=mit)[0] == 200


@pytest.mark.parametrize("weg", ["/lauf", "/stopp"])
def test_bei_post_gilt_ein_zeichen_genau_einmal(d, lauf, weg):
    koerper = KOERPER["POST", weg]
    mit = [zeichen(SCHLUESSEL, "POST", weg, koerper, JETZT)]
    assert d.ruf("POST", weg, koerper, mit=mit)[0] == 200
    assert d.ruf("POST", weg, koerper, mit=mit) == nein(403, "zweiter_schluessel")
    assert len(lauf.rufe) == 1


def test_bei_get_gilt_es_im_fenster_wieder(d):
    mit = [zeichen(SCHLUESSEL, "GET", "/stand", b"", JETZT)]
    assert [d.ruf("GET", "/stand", mit=mit)[0] for _ in range(2)] == [200, 200]


def test_ein_zeichen_aus_der_zukunft_bleibt_bis_zu_seinem_ende_verbraucht(d):
    """Es gilt von 60 s vor bis 60 s nach seiner Zeit, also zwei Minuten lang. Dazwischen kommen andere."""
    koerper = KOERPER["POST", "/stopp"]
    mit = [zeichen(SCHLUESSEL, "POST", "/stopp", koerper, JETZT + FENSTER_S)]
    assert d.ruf("POST", "/stopp", koerper, mit=mit)[0] == 200
    for vergangen in (1, FENSTER_S, FENSTER_S + 1, 2 * FENSTER_S):
        d.jetzt = JETZT + vergangen
        assert d.ruf("POST", "/stopp", {"id": B})[0] == 200
        assert d.ruf("POST", "/stopp", koerper, mit=mit) == nein(403, "zweiter_schluessel")


def test_auch_eine_zurueckgestellte_uhr_macht_es_nicht_wieder_gueltig(d):
    koerper = KOERPER["POST", "/stopp"]
    mit = [zeichen(SCHLUESSEL, "POST", "/stopp", koerper, JETZT)]
    assert d.ruf("POST", "/stopp", koerper, mit=mit)[0] == 200
    d.jetzt = JETZT + 600.0
    assert d.ruf("POST", "/stopp", {"id": B})[0] == 200
    d.jetzt = float(JETZT)
    assert d.ruf("POST", "/stopp", koerper, mit=mit) == nein(403, "zweiter_schluessel")


def test_verbrauchte_zeichen_sammeln_sich_nicht_fuer_immer(d):
    for _ in range(5):
        assert d.ruf("POST", "/stopp", {"id": A})[0] == 200
        d.jetzt += 2 * dienst.GEMERKT_S
    assert len(d.server.verbraucht._bis) == 1


def test_von_gleichzeitigen_mit_demselben_zeichen_kommt_genau_eine_durch(d, lauf):
    class Traege(dict):
        """Lässt zwischen Nachsehen und Eintragen den anderen Fäden Zeit."""

        def __contains__(self, name) -> bool:
            drin = super().__contains__(name)
            time.sleep(0.05)
            return drin

    d.server.verbraucht._bis = Traege()
    koerper = KOERPER["POST", "/lauf"]
    mit = [zeichen(SCHLUESSEL, "POST", "/lauf", koerper, JETZT)]
    zugleich, status = threading.Barrier(5), []

    def rufen():
        zugleich.wait(GEDULD_S)
        status.append(d.ruf("POST", "/lauf", koerper, mit=mit)[0])

    faeden = [threading.Thread(target=rufen) for _ in range(5)]
    for faden in faeden:
        faden.start()
    for faden in faeden:
        faden.join(GEDULD_S * 2)
    assert sorted(status) == [200] + [403] * 4 and len(lauf.rufe) == 1


# --- Nur dieser Rechner, nie eine Webseite --------------------------------------------------


@pytest.mark.parametrize("host", [None, "boese.example", "boese.example:80", "127.0.0.1:1", "localhost:1",
                                  "host.docker.internal:1", "x.host.docker.internal", "[::1]:80",
                                  ["127.0.0.1", "boese.example"], ["127.0.0.1", "127.0.0.1"]])
@alle_wege
def test_fremder_host_ist_403(d, lauf, host, methode, weg):
    assert d.ruf(methode, weg, KOERPER[methode, weg], host=host) == nein(403, "nur_lokal")
    assert lauf.rufe == []


@pytest.mark.parametrize("host", ["localhost", "host.docker.internal", "Host.Docker.Internal"])
def test_aus_dem_container_geht_es_auch(d, host):
    assert d.ruf("GET", "/stand", host=host)[0] == 200


@pytest.mark.parametrize("kopf", [("Origin", "http://boese.example"), ("Origin", "null"), ("Origin", ""),
                                  ("Sec-Fetch-Site", "cross-site"), ("Sec-Fetch-Site", "none")])
@alle_wege
def test_aus_einer_webseite_ist_403(d, lauf, kopf, methode, weg):
    assert d.ruf(methode, weg, KOERPER[methode, weg], koepfe=[kopf]) == nein(403, "nur_lokal")
    assert lauf.rufe == []


def test_nur_an_diesem_rechner_und_der_port_gehoert_ihm_allein(d, lauf):
    assert d.server.server_address[0] == "127.0.0.1"
    if sys.platform == "win32":
        assert d.server.socket.getsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE)
    with pytest.raises(OSError):
        server_bauen(angaben(port=d.port), lauf)
    with socket.socket() as fremd:      # auch nicht mit der Angabe, mit der Windows sonst teilen ließe
        fremd.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        with pytest.raises(OSError):
            fremd.bind(("127.0.0.1", d.port))


@pytest.mark.parametrize("wo", ["erste Zeile", "Köpfe", "Körper", "zu großer Körper"])
def test_eine_troepfelnde_anfrage_endet_mit_ihrer_zeit(d, lauf, monkeypatch, wo):
    """Die Grenze gilt für die ganze Anfrage: Ein Byte dann und wann verlängert sie nicht."""
    assert dienst._Anfrage.timeout == 5.0
    monkeypatch.setattr(dienst._Anfrage, "timeout", 0.4)
    bis_zum_koerper = f"POST /stopp HTTP/1.1\r\nHost: 127.0.0.1:{d.port}\r\nContent-Length: "
    anfang = {"erste Zeile": "", "Köpfe": "POST /stopp HTTP/1.1\r\n",
              "Körper": f"{bis_zum_koerper}9999\r\n\r\n", "zu großer Körper": f"{bis_zum_koerper}99999\r\n\r\n"}[wo]
    with socket.create_connection(("127.0.0.1", d.port), timeout=0.05) as roh:
        roh.sendall(anfang.encode())
        beginn, offen = time.monotonic(), True
        while offen:
            assert time.monotonic() - beginn < GEDULD_S, "Die Verbindung blieb offen"
            try:
                roh.sendall(b"a")
                offen = roh.recv(4096) != b""
            except TimeoutError:
                pass
            except OSError:
                offen = False
    assert lauf.rufe == []


def test_auftrag_ergebnis_und_anfrage_stehen_in_keinem_log(d, lauf, capfd, caplog):
    caplog.set_level(logging.DEBUG)
    d.ruf("POST", "/lauf", LAUF)
    d.ruf("POST", "/lauf", LAUF | {"trocken": "vertraulich"})
    d.ruf("GET", "/vertraulich?a=vertraulich", koepfe=[("X-Vertraulich", "vertraulich")])
    d.ruf("GET", "/stand")
    with socket.create_connection(("127.0.0.1", d.port), timeout=GEDULD_S) as roh:
        roh.sendall(b"vertraulich vertraulich vertraulich vertraulich\r\n\r\n")
        while roh.recv(4096):
            pass
    lauf.fehler = RuntimeError(f"{AUFTRAG} {ERGEBNIS}")
    with pytest.raises((http.client.HTTPException, OSError)):       # ohne Antwort, nie ein falsches „ok“
        d.ruf("GET", "/stand")
    bis(lambda: "RuntimeError" in caplog.text, "Warnung")
    assert {eintrag.name for eintrag in caplog.records} == {"desktop.starter.dienst"}
    gesagt = (caplog.text + "".join(capfd.readouterr())).casefold()
    assert "vertraulich" not in gesagt and SCHLUESSEL not in gesagt


# --- Mit einem echten Starter ---------------------------------------------------------------


class Programm:
    """Steht für ``prozess.Programm``: läuft, bis der Starter es beendet."""

    def __init__(self, *_, **__) -> None:
        self.beendet = threading.Event()

    def laeuft(self) -> bool:
        return not self.beendet.is_set()

    def endwert(self) -> int | None:
        return 1067 if self.beendet.is_set() else None

    def beenden(self) -> None:
        self.beendet.set()

    def aufgeraeumt(self, frist_s: float) -> bool:
        return self.beendet.is_set()

    def merkmale(self) -> Merkmale:
        return Merkmale()


@pytest.fixture
def eingerichtet(tmp_path):
    """Angaben mit einem Programm, das nur dem Namen nach da ist."""
    exe = tmp_path / "bin" / "freefall-windows.exe"
    for datei in (exe, tmp_path / "brain" / "python" / "python.exe"):
        datei.parent.mkdir(parents=True)
        datei.write_bytes(b"")
    return {"exe": exe, "abo_url": "http://127.0.0.1:9/v1"}


def echter_starter(e: Einstellungen, abo_da=lambda url: True) -> Starter:
    return Starter(e, programm=Programm, vorbereiten=lambda *_, **__: None, nachsehen=lambda app: None, abo_da=abo_da,
                   port_frei=lambda port: True, not_aus=lambda: False)


@pytest.mark.parametrize("methode, weg, danach", [("GET", "/stand", 200), ("POST", "/lauf", 409)])
def test_ein_stopp_kommt_durch_waehrend_ein_anderer_aufruf_haengt(bauen, eingerichtet, methode, weg, danach):
    """Ohne Lauf fragt der Starter den Abo-Zugang, und der kann sich mit der Antwort Zeit lassen."""
    gefragt, weiter, antwort = threading.Event(), threading.Event(), []

    def abo_da(url):
        gefragt.set()
        return weiter.wait(GEDULD_S * 2)

    d = bauen(echter_starter(angaben(**eingerichtet), abo_da), **eingerichtet)
    haengend = threading.Thread(target=lambda: antwort.append(d.ruf(methode, weg, KOERPER[methode, weg])))
    haengend.start()
    try:
        assert gefragt.wait(GEDULD_S)
        beginn = time.monotonic()
        assert d.ruf("POST", "/stopp", {"id": A}) == (200, {"ok": True})
        assert time.monotonic() - beginn < 2 and antwort == []
    finally:
        weiter.set()
        haengend.join(GEDULD_S)
    status, daten = antwort[0]
    assert status == danach
    assert daten["grund"] == ("gestoppt" if weg == "/lauf" else None)   # der Stopp galt auch dem, der unterwegs war


def test_lauf_stand_und_stopp_am_echten_starter(bauen, eingerichtet):
    d = bauen(echter_starter(angaben(**eingerichtet)), **eingerichtet)
    assert d.ruf("GET", "/stand")[1] == {"ok": True, "dienst": "desktop-starter", "grund": None, "lauf": None}
    assert d.ruf("POST", "/lauf", LAUF) == (200, {"ok": True})
    bis(lambda: d.ruf("GET", "/stand")[1]["lauf"]["zustand"] == "laeuft", "Der Lauf läuft")
    assert d.ruf("POST", "/lauf", LAUF | {"id": B}) == nein(409, "zweiter_beschaeftigt")
    assert d.ruf("POST", "/stopp", {"id": A}) == (200, {"ok": True})
    stand = d.ruf("GET", "/stand")[1]["lauf"]
    assert (stand["zustand"], stand["ergebnis"]["grund"]) == ("beendet", "gestoppt")


def test_viele_anfragen_zugleich_werden_nicht_abgewiesen():
    """Eine Abweisung heißt für das Gehirn: Der Starter ist weg und mit ihm sein Programm."""
    server = server_bauen(angaben(), Lauf())               # nimmt noch niemanden an: So sieht ein Stau aus
    leitungen = []
    try:
        for _ in range(60):
            leitungen.append(socket.create_connection(("127.0.0.1", server.server_address[1]), timeout=GEDULD_S))
    finally:
        for eine in leitungen:
            eine.close()
        server.server_close()


# --- main -----------------------------------------------------------------------------------


@pytest.fixture
def umgebung(monkeypatch):
    for name in ("DESKTOP_STARTER_PORT", "DESKTOP_FREEFALL_PORT", "DESKTOP_FREEFALL_EXE", "DESKTOP_FREEFALL_ABO_URL",
                 "DESKTOP_FREEFALL_MODELL", "DESKTOP_FREEFALL_RUNDEN", "SPRACHE_SCHLUESSEL", "SPRACHE_SCHLUESSEL_FILE"):
        monkeypatch.delenv(f"VIBEMIND_{name}", raising=False)
    vorher = set(threading.enumerate())
    yield monkeypatch
    bis(lambda: not {f for f in threading.enumerate() if f not in vorher and f.name.startswith("starter")}, "Fäden")


def test_eine_falsche_einstellung_ist_ein_satz_und_rueckgabe_2(umgebung, capsys):
    umgebung.setenv("VIBEMIND_DESKTOP_FREEFALL_MODELL", "geheim geheim")
    assert dienst.main([]) == 2
    aus, gesagt = capsys.readouterr()
    assert aus == "" and gesagt.startswith("VIBEMIND_DESKTOP_FREEFALL_MODELL: erlaubt ") and gesagt.count("\n") == 1
    assert "geheim" not in gesagt


def test_ein_belegter_port_ist_ein_satz_und_rueckgabe_2(umgebung, capsys):
    with socket.socket() as fremd:
        fremd.bind(("127.0.0.1", 0))
        fremd.listen()
        port = fremd.getsockname()[1]
        umgebung.setenv("VIBEMIND_DESKTOP_STARTER_PORT", str(port))
        assert dienst.main([]) == 2
    gesagt = capsys.readouterr().err
    assert str(port) in gesagt and "VIBEMIND_DESKTOP_STARTER_PORT" in gesagt and gesagt.count("\n") == 1


@pytest.fixture
def betreiben(umgebung):
    """Ruft ``main``; nebenher bedient der Test den Dienst, danach kommt Strg+C."""
    def los(e: Einstellungen, bedienen, server: list | None = None) -> None:
        server = [] if server is None else server
        fehler: list = []

        def merken(*teile):
            server.append(server_bauen(*teile))
            return server[-1]

        def nebenher():
            try:
                bis(lambda: server, "Server")
                port = server[0].server_address[1]
                bedienen(lambda *anfrage: ruf(port, time.time(), *anfrage))
            except BaseException as f:
                fehler.append(f)
            finally:
                signal.raise_signal(signal.SIGINT)

        umgebung.setattr(dienst, "laden", lambda: e)
        umgebung.setattr(dienst, "server_bauen", merken)
        handler = signal.getsignal(signal.SIGINT)
        helfer = threading.Thread(target=nebenher)
        helfer.start()
        assert dienst.main([]) == 0
        helfer.join(GEDULD_S)
        assert fehler == [] and server[0].socket.fileno() == -1
        assert signal.getsignal(signal.SIGINT) is handler

    return los


def test_strg_c_haelt_erst_den_lauf_an_und_schliesst_dann_http(umgebung, betreiben, eingerichtet, capsys):
    """Weist der Port schon ab, solange das Programm noch klickt, hält das Gehirn den Platz für frei."""
    e = angaben(**eingerichtet)
    starter, server, reihenfolge = echter_starter(e), [], []
    schliessen = starter.schliessen

    def mitschreiben():
        frage = partial(ruf, server[0].server_address[1], time.time())
        assert frage("GET", "/stand")[1]["lauf"]["zustand"] == "laeuft"
        schliessen()
        reihenfolge.append(starter._lauf.zustand)
        status, stand = frage("GET", "/stand")             # bis zuletzt antwortet er, und zwar ehrlich
        reihenfolge.append((status, stand["grund"], stand["lauf"]["zustand"]))
        reihenfolge.append(frage("POST", "/lauf", LAUF | {"id": B}))

    def bedienen(rufe):
        assert rufe("POST", "/lauf", LAUF) == (200, {"ok": True})
        bis(lambda: starter._lauf.zustand == "laeuft", "Der Lauf läuft")

    umgebung.setattr(starter, "schliessen", mitschreiben)
    umgebung.setattr(dienst, "Starter", lambda _: starter)
    betreiben(e, bedienen, server)
    assert reihenfolge == ["beendet", (200, "zweiter_nicht_erreichbar", "beendet"), nein(409, "gestoppt")]
    assert starter._lauf.ergebnis.grund == "gestoppt"
    gesagt = capsys.readouterr().err
    assert "Strg+C" in gesagt and "wird beendet" in gesagt and "VIBEMIND_" not in gesagt
    assert SCHLUESSEL not in gesagt and "vertraulich" not in gesagt.casefold()


def test_ohne_programm_laeuft_er_und_sagt_es(betreiben, capsys):
    gesehen = []
    betreiben(angaben(), lambda rufe: gesehen.append(rufe("GET", "/stand")))
    assert gesehen == [(200, {"ok": True, "dienst": "desktop-starter", "grund": "zweiter_nicht_eingerichtet",
                              "lauf": None})]
    gesagt = capsys.readouterr().err
    assert "VIBEMIND_DESKTOP_FREEFALL_EXE" in gesagt and "VIBEMIND_DESKTOP_FREEFALL_ABO_URL" in gesagt
    assert "VIBEMIND_SPRACHE_SCHLUESSEL" not in gesagt


def test_ein_unvollstaendiges_programm_nennt_er(betreiben, eingerichtet, capsys):
    (eingerichtet["exe"].parent.parent / "brain" / "python" / "python.exe").unlink()
    betreiben(angaben(**eingerichtet), lambda rufe: None)
    gesagt = capsys.readouterr().err
    assert "unvollständig" in gesagt and "VIBEMIND_DESKTOP_FREEFALL_ABO_URL" not in gesagt


def test_ohne_schluessel_laeuft_er_und_sagt_es(betreiben, eingerichtet, capsys):
    gesehen = []
    betreiben(angaben(**eingerichtet, schluessel=""), lambda rufe: gesehen.append(rufe("GET", "/stand")))
    assert gesehen == [nein(403, "zweiter_schluessel")]
    gesagt = capsys.readouterr().err
    assert "VIBEMIND_SPRACHE_SCHLUESSEL" in gesagt and "VIBEMIND_DESKTOP_FREEFALL_EXE" not in gesagt


def test_aufruf_als_modul(umgebung, capsys):
    umgebung.setenv("VIBEMIND_DESKTOP_STARTER_PORT", "80")
    umgebung.setattr(sys, "argv", ["starter"])
    with pytest.raises(SystemExit) as ende:
        runpy.run_module("spaces.desktop.starter", run_name="__main__")
    assert ende.value.code == 2 and "VIBEMIND_DESKTOP_STARTER_PORT" in capsys.readouterr().err
