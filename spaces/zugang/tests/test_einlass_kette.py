"""Die Kette: Anmeldung an der Vorschau, Probedienst hinter dem Einlass, alles ueber HTTP."""
from __future__ import annotations

import json
import os
import queue
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from spaces.zugang import einlass
from spaces.zugang.tests import probedienst, vorschau
from spaces.zugang.tests.hilfen import Welt

ADA = "ada@example.invalid"
ALT = "alt-schluessel-der-probe"
WURZEL = Path(__file__).resolve().parents[3]

# Ohne Zwischenrechner aus der Umgebung: die Anfragen gehen direkt an 127.0.0.1.
_OEFFNER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def abrufen(url: str, wert: str | None = None, koerper: dict | None = None) -> tuple[int, str]:
    kopf = {"Authorization": "Bearer " + wert} if wert is not None else {}
    daten = None
    if koerper is not None:
        daten, kopf["Content-Type"] = json.dumps(koerper).encode(), "application/json"
    anfrage = urllib.request.Request(url, data=daten, headers=kopf, method="POST" if daten else "GET")
    try:
        with _OEFFNER.open(anfrage, timeout=10) as antwort:
            return antwort.status, antwort.read().decode()
    except urllib.error.HTTPError as fehler:
        with fehler:
            return fehler.code, fehler.read().decode()


class Vorschau:
    def __init__(self) -> None:
        self.welt = vorschau.welt_bauen()
        self.server = vorschau.server_bauen(self.welt, 0)
        self.faden = threading.Thread(target=self.server.run, daemon=True)
        self.faden.start()
        bis = time.monotonic() + 10
        while not self.server.started:
            assert time.monotonic() < bis, "Vorschau startet nicht"
            time.sleep(0.01)
        port = self.server.servers[0].sockets[0].getsockname()[1]
        self.adresse = f"http://127.0.0.1:{port}"

    def anmelden(self, mail: str = ADA) -> str:
        status, text = abrufen(self.adresse + "/v1/anmelden", koerper={"mail": mail, "passwort": Welt.PASSWORT})
        assert status == 200, text
        return json.loads(text)["access_token"]

    def befehl(self, zeile: str) -> None:
        assert vorschau.befehl(self.welt, zeile).startswith("ok "), zeile

    def ende(self) -> None:
        self.server.should_exit = True
        self.faden.join(10)


class Probe:
    def __init__(self, server) -> None:
        self.server = server
        self.url = f"http://127.0.0.1:{server.server_address[1]}"
        self.faden = threading.Thread(target=server.serve_forever, daemon=True)
        self.faden.start()

    def ende(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.faden.join(10)


@pytest.fixture()
def kette():
    v = Vorschau()
    proben: list[Probe] = []
    ausgabe: list[str] = []
    meldungen: list[str] = []

    def probe(stufe: str = "scharf", organisation: str = "acme", alt: str | None = None, **mehr) -> Probe:
        einstellungen = einlass.einstellungen_lesen({
            "VIBEMIND_ZUGANG_URL": v.adresse, "VIBEMIND_ZUGANG_ORGANISATION": organisation,
            "VIBEMIND_ZUGANG_STUFE_PROBE": stufe}, "probe")
        e = einlass.Einlass(einstellungen, melder=meldungen.append, **mehr)
        p = Probe(probedienst.server_bauen(e, "marketing", alt, 0, ausgabe=ausgabe.append))
        proben.append(p)
        return p

    v.probe, v.ausgabe, v.meldungen = probe, ausgabe, meldungen
    yield v
    for p in proben:
        p.ende()
    v.ende()


def test_anmeldung_oeffnet(kette):
    p = kette.probe()
    status, text = abrufen(p.url + "/", kette.anmelden())
    assert status == 200
    assert "<title>Probedienst</title>" in text
    assert kette.ausgabe == ["probe 200 zugang"]


def test_falsche_organisation(kette):
    wert = kette.anmelden()
    assert abrufen(kette.probe(organisation="andere").url + "/", wert)[0] == 403
    assert kette.ausgabe == ["probe 403 -"]


def test_bereich_entzogen(kette):
    p, wert = kette.probe(merken_s=0), kette.anmelden()
    assert abrufen(p.url + "/", wert)[0] == 200
    kette.befehl(f"bereiche acme {ADA} ideas")
    assert abrufen(p.url + "/", wert)[0] == 403


def test_gesperrt(kette):
    p, wert = kette.probe(merken_s=0), kette.anmelden()
    kette.befehl(f"sperren acme {ADA}")
    assert abrufen(p.url + "/", wert)[0] == 403
    kette.befehl(f"entsperren acme {ADA}")
    assert abrufen(p.url + "/", wert)[0] == 200


def test_ohne_wert(kette):
    status, text = abrufen(kette.probe().url + "/")
    assert status == 401
    assert text.count("\n") == 1 and "<" not in text
    assert kette.ausgabe == ["probe 401 -"]


def test_gesund_ohne_pruefung():
    rufe: list[str] = []

    def holen(*_a):
        rufe.append("gefragt")
        return 401, b"{}"

    e = einlass.Einlass(einlass.Einstellungen("probe", "scharf", "", ""), holen=holen, melder=lambda _z: None)
    ausgabe: list[str] = []
    p = Probe(probedienst.server_bauen(e, "marketing", None, 0, ausgabe=ausgabe.append))
    try:
        assert abrufen(p.url + "/gesund") == (200, "ok")
        assert abrufen(p.url + "/")[0] == 503, "ohne Einstellungen ist alles andere zu"
    finally:
        p.ende()
    assert rufe == []


def test_titel_waehlbar():
    e = einlass.Einlass(einlass.Einstellungen("probe", "aus", "", ""), melder=lambda _z: None)
    seiten = []
    for mehr in ({}, {"titel": "Marketing <&> Probe"}):
        p = Probe(probedienst.server_bauen(e, "marketing", ALT, 0, ausgabe=lambda _z: None, **mehr))
        try:
            seiten.append(abrufen(p.url + "/", ALT))
        finally:
            p.ende()
    assert seiten[0][0] == 200 and "<title>Probedienst</title>" in seiten[0][1]
    assert seiten[1][0] == 200 and "<title>Marketing &lt;&amp;&gt; Probe</title>" in seiten[1][1]
    assert probedienst.parser_bauen().parse_args(["--port", "1", "--bereich", "b", "--titel", "x" * 80]).titel == "x" * 80
    with pytest.raises(SystemExit) as ende:
        probedienst.parser_bauen().parse_args(["--port", "1", "--bereich", "b", "--titel", "x" * 81])
    assert ende.value.code == 2


def test_melden_mit_altem_schluessel(kette):
    p = kette.probe(stufe="melden", alt=ALT)
    assert abrufen(p.url + "/", ALT)[0] == 200
    assert abrufen(p.url + "/", ALT + "x")[0] == 401
    assert kette.ausgabe == ["probe 200 alt", "probe 401 -"]


def test_scharf_nimmt_den_alten_schluessel_nicht(kette):
    assert abrufen(kette.probe(alt=ALT).url + "/", ALT)[0] == 401


@pytest.mark.parametrize("stufe, status", [("melden", 200), ("scharf", 401)])
def test_alter_schluessel_geht_nie_an_den_zugangsdienst(kette, stufe, status):
    gefragt: list[str] = []

    def holen(adresse: str, organisation: str, wert: str):
        gefragt.append(wert)
        return einlass.http_holen(adresse, organisation, wert)

    p = kette.probe(stufe=stufe, alt=ALT, holen=holen)
    assert abrufen(p.url + "/", ALT)[0] == status
    assert gefragt == []
    assert kette.ausgabe == [f"probe {status} {'alt' if status == 200 else '-'}"]
    assert [z.split(" art=")[1] for z in kette.meldungen] == [
        f"alter_schluessel ueber={'alt' if status == 200 else '-'} anzahl=1"]
    wert = kette.anmelden()
    assert abrufen(p.url + "/", wert)[0] == 200
    assert gefragt == [wert], "eine Anmeldung wird weiter gefragt"


def test_ausgabe_ohne_wert(kette):
    wert = kette.anmelden()
    p, fremd = kette.probe(alt=ALT), kette.probe(organisation="andere")
    for url in (p.url + "/", p.url + "/irgendwo?x=1", fremd.url + "/"):
        abrufen(url, wert)
    abrufen(p.url + "/", ALT)
    text = "\n".join(kette.ausgabe + kette.meldungen)
    assert len(kette.ausgabe) == 4
    for geheim in (wert, ALT, kette.adresse, "127.0.0.1"):
        assert geheim not in text


def _freier_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _zeile(prozess: subprocess.Popen, zeilen: "queue.Queue[str]") -> str:
    try:
        return zeilen.get(timeout=10)
    except queue.Empty:
        prozess.kill()
        pytest.fail("keine Zeile vom Probedienst (nicht sofort geschrieben?)")


def test_befehlszeile_wie_der_beweis(kette, tmp_path):
    datei = tmp_path / "alt.txt"
    datei.write_text(ALT + "\n", encoding="utf-8")
    port = _freier_port()
    env = dict(os.environ, VIBEMIND_ZUGANG_URL=kette.adresse, VIBEMIND_ZUGANG_ORGANISATION="acme",
               VIBEMIND_ZUGANG_STUFE_PROBE="melden")
    zeilen: "queue.Queue[str]" = queue.Queue()
    with subprocess.Popen(
            [sys.executable, "-m", "spaces.zugang.tests.probedienst", "--port", str(port), "--bereich", "marketing",
             "--alt-schluessel-datei", str(datei), "--ende-bei-eof"],
            cwd=WURZEL, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True) as prozess:
        leser = threading.Thread(target=lambda: [zeilen.put(z.rstrip("\n")) for z in prozess.stdout], daemon=True)
        leser.start()
        try:
            url = f"http://127.0.0.1:{port}"
            bis = time.monotonic() + 15
            while True:
                try:
                    if abrufen(url + "/gesund")[0] == 200:
                        break
                except OSError:
                    pass
                assert time.monotonic() < bis, "Probedienst startet nicht"
                time.sleep(0.05)
            assert abrufen(url + "/", ALT)[0] == 200
            assert _zeile(prozess, zeilen) == "probe 200 alt"
            assert abrufen(url + "/", kette.anmelden())[0] == 200
            assert _zeile(prozess, zeilen) == "probe 200 zugang"
            prozess.stdin.close()
            assert prozess.wait(10) == 0, "endet, sobald die Standardeingabe schliesst"
        finally:
            if prozess.poll() is None:
                prozess.kill()
                prozess.wait(10)
            leser.join(10)
    assert zeilen.empty(), "nur je Anfrage eine Zeile"
