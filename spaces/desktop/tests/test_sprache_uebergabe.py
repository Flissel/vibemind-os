"""Übergabe an die Leitstelle: Zeichen, Klient und Not-Aus. Das Gehirn ist eine Attrappe am eigenen Rechner."""

from __future__ import annotations

import http.client
import json
import logging
import os
import subprocess
import sys
import threading
import urllib.error
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from spaces.desktop.sprache import uebergabe
from spaces.desktop.sprache.uebergabe import (
    Klient, LeitstelleSagtNein, LeitstelleWeg, lese_zeichen, not_aus_setzen, sprach_zeichen,
)

WURZEL = Path(__file__).resolve().parents[3]
K = "k" * 32
ZEIT = 1_700_000_000
SATZ = "Öffne den Editor"
FEST = "845ea770ea1b7dc6bfd123a8f006b11fa27ac2495511e00baf909146e0973bfe"
FEST_LESEN = "376ec45c3dd4aa0b76900cda052f4f0f3ca52f75e1b3b2d8c512336662d0ab99"
BRAIN = "http://127.0.0.1:5000"
KOPF = "X-Vibemind-Sprache"
ANGENOMMEN = {"ok": True, "id": "da-1", "zustand": "wartet", "platz": 1}


class Gehirn:
    """Steht für ``senden``: merkt sich jede Anfrage und gibt die gestellte Antwort."""

    def __init__(self, status=200, antwort=None) -> None:
        self.status, self.antwort = status, ANGENOMMEN if antwort is None else antwort
        self.anfragen: list[dict] = []

    def __call__(self, methode, url, koerper, koepfe, zeit_s):
        self.anfragen.append(dict(methode=methode, url=url, koerper=koerper, koepfe=koepfe, zeit_s=zeit_s))
        if isinstance(self.antwort, Exception):
            raise self.antwort
        roh = self.antwort if isinstance(self.antwort, bytes) else json.dumps(self.antwort).encode()
        return self.status, roh


def klient(gehirn, schluessel=K, jetzt=ZEIT + 0.7) -> Klient:
    return Klient(BRAIN, schluessel, senden=gehirn, uhr=lambda: jetzt)


# --- Zeichen -------------------------------------------------------------------------------


def test_die_zeichen_sind_festgeschrieben():        # dieselben Werte stehen im Test des Gehirns
    assert sprach_zeichen(K, SATZ, ZEIT) == f"{ZEIT}.{FEST}"
    assert lese_zeichen(K, ZEIT) == f"{ZEIT}.{FEST_LESEN}"


def test_eine_zeit_mit_nachkommastellen_gilt_als_ganze_sekunde():
    assert sprach_zeichen(K, SATZ, ZEIT + 0.9) == f"{ZEIT}.{FEST}"
    assert lese_zeichen(K, ZEIT + 0.9) == f"{ZEIT}.{FEST_LESEN}"


# --- Auftrag -------------------------------------------------------------------------------


def test_ein_auftrag_geht_mit_zeichen_ueber_den_gesendeten_text():
    gehirn = Gehirn(202)
    assert klient(gehirn).auftrag("  Öffne \n den   Editor ") == ANGENOMMEN
    [anfrage] = gehirn.anfragen
    assert (anfrage["methode"], anfrage["url"]) == ("POST", f"{BRAIN}/api/desktop/auftrag")
    assert json.loads(anfrage["koerper"]) == {"text": SATZ, "antwortweg": "sprache"}
    assert anfrage["koepfe"][KOPF] == f"{ZEIT}.{FEST}"
    assert anfrage["koepfe"]["Content-Type"] == "application/json"


def test_der_ausfuehrer_steht_nur_im_koerper_wenn_er_gesetzt_ist():
    gehirn = Gehirn(202)
    klient(gehirn).auftrag(SATZ, ausfuehrer="zweiter")
    assert json.loads(gehirn.anfragen[0]["koerper"])["ausfuehrer"] == "zweiter"


def test_ohne_schluessel_wird_nichts_gesendet():
    gehirn = Gehirn(202)
    for ruf in (lambda k: k.auftrag(SATZ), lambda k: k.bericht()):
        with pytest.raises(LeitstelleSagtNein) as nein:
            ruf(klient(gehirn, schluessel=""))
        assert nein.value.grund == "kein_schluessel"
    assert gehirn.anfragen == []


def test_jeder_versuch_traegt_ein_frisches_zeichen():
    """Auch derselbe Satz in derselben Sekunde: Das Gehirn nimmt jedes Zeichen nur einmal."""
    gehirn = Gehirn(429, {"ok": False, "grund": "voll"})
    k = klient(gehirn)
    for _ in range(3):
        with pytest.raises(LeitstelleSagtNein):
            k.auftrag(SATZ)
    zeichen = [a["koepfe"][KOPF] for a in gehirn.anfragen]
    assert zeichen == [sprach_zeichen(K, SATZ, ZEIT + n) for n in range(3)]


@pytest.mark.parametrize("status, grund", [
    (403, "nicht_belegt"), (429, "voll"), (400, "zu_lang"), (503, "kein_ausfuehrer"), (503, "mehrere_prozesse")])
def test_eine_ablehnung_nennt_ihren_grund(status, grund):
    with pytest.raises(LeitstelleSagtNein) as nein:
        klient(Gehirn(status, {"ok": False, "grund": grund})).auftrag(SATZ)
    assert nein.value.grund == grund


@pytest.mark.parametrize("antwort", [{"detail": "Not Found"}, b"<html>", {"grund": "Ein ganzer Satz!"}, {"grund": 5}, []])
def test_eine_ablehnung_ohne_brauchbaren_grund_nennt_den_status(antwort):
    with pytest.raises(LeitstelleSagtNein) as nein:
        klient(Gehirn(404, antwort)).auftrag(SATZ)
    assert nein.value.grund == "http_404"


@pytest.mark.parametrize("status, antwort", [
    (500, b"Internal Server Error"), (202, b"kein json"), (202, b"\xff\xfe"), (202, []), (202, b"[" * 60_000),
    (202, {"ok": True}), (202, {"ok": True, "id": ""}), (202, {"ok": "ja", "id": "da-1"}),
    (202, json.dumps({**ANGENOMMEN, "x": "a" * 70_000}).encode())],
    ids=["absturz", "kein_json", "keine_schrift", "liste", "zu_tief", "ohne_kennung", "leere_kennung", "ok_ist_text",
         "zu_gross"])
def test_nach_einer_unbrauchbaren_antwort_ist_ungewiss_ob_der_auftrag_ankam(status, antwort):
    with pytest.raises(LeitstelleWeg) as weg:
        klient(Gehirn(status, antwort)).auftrag(SATZ)
    assert weg.value.ungewiss is True


@pytest.mark.parametrize("fehler, ungewiss", [
    (urllib.error.URLError(ConnectionRefusedError()), False),       # kam nie an
    (ConnectionRefusedError(), False),
    (urllib.error.URLError(TimeoutError()), True),
    (TimeoutError(), True), (ConnectionResetError(), True), (http.client.RemoteDisconnected(), True),
    (http.client.IncompleteRead(b""), True)])
def test_nicht_erreichbar_sagt_ob_der_auftrag_angekommen_sein_kann(fehler, ungewiss):
    gehirn = Gehirn(antwort=fehler)
    with pytest.raises(LeitstelleWeg) as weg:
        klient(gehirn).auftrag(SATZ)
    assert weg.value.ungewiss is ungewiss
    assert len(gehirn.anfragen) == 1        # nie von selbst noch einmal: Er kann angenommen sein


# --- Stand, Stopp, Bericht -----------------------------------------------------------------


def test_der_stand_eines_auftrags():
    gehirn = Gehirn(200, {"id": "da-1", "zustand": "laeuft"})
    assert klient(gehirn).stand("da-1") == {"id": "da-1", "zustand": "laeuft"}
    [anfrage] = gehirn.anfragen
    assert (anfrage["methode"], anfrage["url"]) == ("GET", f"{BRAIN}/api/desktop/auftrag/da-1")
    assert anfrage["koerper"] is None and KOPF not in anfrage["koepfe"]


def test_ein_unbekannter_auftrag_hat_keinen_stand():
    assert klient(Gehirn(404, {"ok": False, "grund": "unbekannt"})).stand("da-1") is None


def test_eine_kennung_bleibt_ein_teil_des_weges():
    gehirn = Gehirn(200, {})
    klient(gehirn).stand("../stopp?x")
    assert gehirn.anfragen[0]["url"] == f"{BRAIN}/api/desktop/auftrag/..%2Fstopp%3Fx"


def test_der_stopp_braucht_keinen_schluessel():
    gehirn = Gehirn(200, {"ok": False, "text": "x"})
    assert klient(gehirn, schluessel="").stopp() == {"ok": False, "text": "x"}
    assert (gehirn.anfragen[0]["methode"], gehirn.anfragen[0]["url"]) == ("POST", f"{BRAIN}/api/desktop/stopp")
    assert KOPF not in gehirn.anfragen[0]["koepfe"]


def test_der_bericht_traegt_das_lesezeichen():
    gehirn = Gehirn(200, {"text": "Erledigt"})
    assert klient(gehirn).bericht() == {"text": "Erledigt"}
    [anfrage] = gehirn.anfragen
    assert (anfrage["methode"], anfrage["url"]) == ("GET", f"{BRAIN}/api/desktop/bericht")
    assert anfrage["koepfe"][KOPF] == f"{ZEIT}.{FEST_LESEN}"


def test_nur_der_stopp_darf_laenger_dauern():
    gehirn = Gehirn(200)
    k = klient(gehirn)
    k.auftrag(SATZ), k.stand("da-1"), k.bericht(), k.stopp()
    assert [a["zeit_s"] for a in gehirn.anfragen] == [5.0, 5.0, 5.0, 12.0]


@pytest.mark.parametrize("schluessel", [K, ""])
@pytest.mark.parametrize("status, antwort", [
    (200, {"id": "ping"}), (404, {"ok": False, "grund": "unbekannt"}), (404, []), (500, {"detail": "x"})])
def test_erreichbar_ist_das_gehirn_sobald_es_json_spricht(status, antwort, schluessel):
    gehirn = Gehirn(status, antwort)
    assert klient(gehirn, schluessel=schluessel).erreichbar() is True
    [anfrage] = gehirn.anfragen
    assert (anfrage["methode"], anfrage["url"]) == ("GET", f"{BRAIN}/api/desktop/auftrag/ping")
    assert anfrage["zeit_s"] == 1.5 and anfrage["koerper"] is None and KOPF not in anfrage["koepfe"]


@pytest.mark.parametrize("antwort", [
    b"<html>", b"", b"x" * 70_000, TimeoutError(), urllib.error.URLError(ConnectionRefusedError()),
    http.client.RemoteDisconnected(), ValueError("kaputte Adresse")],
    ids=["html", "leer", "zu_gross", "zeit_um", "abgewiesen", "getrennt", "unerwartet"])
def test_nicht_erreichbar_wirft_nie(antwort):
    gehirn = Gehirn(200, antwort)
    assert klient(gehirn).erreichbar() is False and len(gehirn.anfragen) == 1


def test_kein_repr_und_kein_fehlertext_zeigt_satz_oder_schluessel(caplog):
    caplog.set_level(logging.DEBUG)
    k = klient(Gehirn(antwort=TimeoutError()))
    with pytest.raises(LeitstelleWeg) as weg:
        k.auftrag(SATZ)
    for text in (repr(k), str(k), repr(weg.value), str(weg.value), repr(LeitstelleSagtNein("voll")), caplog.text):
        assert SATZ not in text and K not in text and FEST not in text


# --- Der echte Weg über urllib, gegen einen Server im Test ----------------------------------


@contextmanager
def server(antworten):
    """``antworten(handler)`` schreibt die Antwort; die besuchten Wege stehen in der Liste."""
    besucht: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            besucht.append(self.path)
            antworten(self)

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            self.do_GET()

        def log_message(self, *args):
            pass

    dienst = HTTPServer(("127.0.0.1", 0), Handler)
    faden = threading.Thread(target=dienst.serve_forever, args=(0.01,), daemon=True)
    faden.start()
    try:
        yield f"http://127.0.0.1:{dienst.server_port}", besucht
    finally:
        dienst.shutdown()
        dienst.server_close()
        faden.join(5)


def antworte(handler, status, koerper=b"{}", **koepfe):
    handler.send_response(status)
    for name, wert in koepfe.items():
        handler.send_header(name, wert)
    handler.send_header("Content-Length", str(len(koerper)))
    handler.end_headers()
    handler.wfile.write(koerper)


def test_ein_auftrag_ueber_die_echte_leitung():
    gesehen = {}

    def antworten(handler):
        gesehen.update({name.lower(): wert for name, wert in handler.headers.items()})
        antworte(handler, 202, json.dumps(ANGENOMMEN).encode())

    with server(antworten) as (adresse, besucht):
        assert Klient(adresse, K, uhr=lambda: ZEIT).auftrag(SATZ) == ANGENOMMEN
    assert besucht == ["/api/desktop/auftrag"]
    assert gesehen[KOPF.lower()] == f"{ZEIT}.{FEST}"


def test_eine_ablehnung_ueber_die_echte_leitung():
    with server(lambda h: antworte(h, 503, b'{"ok": false, "grund": "geschlossen"}')) as (adresse, _):
        with pytest.raises(LeitstelleSagtNein) as nein:
            Klient(adresse, K).auftrag(SATZ)
    assert nein.value.grund == "geschlossen"


def test_keine_weiterleitung_wird_verfolgt():
    with server(lambda h: antworte(h, 302, Location="/anderswo")) as (adresse, besucht):
        with pytest.raises(LeitstelleSagtNein) as nein:
            Klient(adresse, K).stopp()
    assert nein.value.grund == "http_302"
    assert besucht == ["/api/desktop/stopp"]


def test_ein_proxy_der_umgebung_wird_nicht_benutzt():
    """In einem eigenen Prozess: urllib liest den Proxy schon beim Laden des Moduls."""
    ruf = "import sys; from spaces.desktop.sprache.uebergabe import Klient; print(Klient(sys.argv[1], '').stand('da-1'))"
    with server(lambda h: antworte(h, 200, b'{"wer": "proxy"}')) as (proxy, ueber_proxy):
        with server(lambda h: antworte(h, 200, b'{"wer": "gehirn"}')) as (adresse, _):
            lauf = subprocess.run([sys.executable, "-c", ruf, adresse], cwd=WURZEL, capture_output=True, text=True,
                                  timeout=30, env={**os.environ, "http_proxy": proxy, "no_proxy": ""})
    assert lauf.stdout.strip() == "{'wer': 'gehirn'}", lauf.stderr
    assert ueber_proxy == []


def test_von_einer_zu_grossen_antwort_wird_nur_der_anfang_gelesen():
    with server(lambda h: antworte(h, 200, b"x" * 100_000)) as (adresse, _):
        status, roh = uebergabe._senden("GET", adresse, None, {}, 5.0)
    assert status == 200 and len(roh) == 64 * 1024 + 1


def test_die_zeitgrenze_gilt():
    weiter = threading.Event()
    with server(lambda h: weiter.wait(5)) as (adresse, _):
        try:
            with pytest.raises(OSError):
                uebergabe._senden("GET", adresse, None, {}, 0.1)
        finally:
            weiter.set()


# --- Not-Aus -------------------------------------------------------------------------------


def test_der_not_aus_legt_die_datei_stop_an(tmp_path, monkeypatch):
    monkeypatch.setenv("VIBEMIND_DESKTOP_AUFGABEN_DIR", str(tmp_path / "neu"))
    assert not_aus_setzen() is True
    assert (tmp_path / "neu" / "STOP").is_file()


def test_eine_vorhandene_datei_stop_bleibt(tmp_path, monkeypatch):
    monkeypatch.setenv("VIBEMIND_DESKTOP_AUFGABEN_DIR", str(tmp_path))
    (tmp_path / "STOP").write_text("schon da", encoding="utf-8")
    assert not_aus_setzen() is True
    assert (tmp_path / "STOP").read_text(encoding="utf-8") == "schon da"


def test_ein_gescheiterter_not_aus_sagt_es(tmp_path, monkeypatch, caplog):
    datei = tmp_path / "datei"
    datei.write_text("", encoding="utf-8")
    monkeypatch.setenv("VIBEMIND_DESKTOP_AUFGABEN_DIR", str(datei))
    assert not_aus_setzen() is False
    monkeypatch.delenv("VIBEMIND_DESKTOP_AUFGABEN_DIR")
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    assert not_aus_setzen() is False
    assert "AufgabenFehler" in caplog.text and str(datei) not in caplog.text
