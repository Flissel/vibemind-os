"""Der Sprachdienst als Dienst: HTTP an einem echten Anschluss, Zusammenbau, Fenster und Tasten, Strg+C.

Kein Test startet den Dienst mit eingeschaltetem Mikrofon, öffnet ein Fenster, liest eine Taste oder lädt ein Modell.
"""

from __future__ import annotations

import http.client
import json
import logging
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import weakref
from dataclasses import replace

import numpy as np
import pytest

from spaces.desktop import aufgaben
from spaces.desktop.sprache import dienst
from spaces.desktop.sprache.anzeige import FensterAnzeige, Meldung, StilleAnzeige
from spaces.desktop.sprache.aufnahme import KeinMikrofon, SounddeviceMikrofon
from spaces.desktop.sprache.dienstform import SCHLUESSEL_KOPF
from spaces.desktop.sprache.einstellungen import DIENST, laden
from spaces.desktop.sprache.erkenner import Erkannt
from spaces.desktop.sprache.erkenner_dienst import DienstErkenner, MitRueckfall
from spaces.desktop.sprache.schnell import SchnelleSpur
from spaces.desktop.tests.dienst_attrappe import ANTWORT, PFAD, freier_port, gestartet, nur_dieser_rechner

SATZ = "Öffne den Editor"
SCHLUESSEL = "erfundener-schluessel-der-sprache-0123456789"
WEGE = {("GET", "/healthz"), ("GET", "/stand"), ("POST", "/stopp")}


def bis(bedingung, was="") -> None:
    ende = time.monotonic() + 5
    while not bedingung():
        assert time.monotonic() < ende, f"kam nicht: {was}"
        time.sleep(0.005)


class Ablauf:
    def __init__(self) -> None:
        self.letzte = Meldung("laeuft", SATZ)
        self.ist_offen = True
        self.rufe: list = []
        self.fehler: Exception | None = None
        self.blind = False

    def anzeige_ausgefallen(self) -> None:
        self.blind = True
        self.rufe.append("blind")

    def offen(self) -> bool:
        return self.ist_offen

    def stopp(self, *, zuruf: bool = False) -> None:
        if self.fehler is not None:
            raise self.fehler
        self.rufe.append(("stopp", zuruf))

    def druck(self) -> None:
        self.rufe.append("druck")

    def los(self) -> None:
        self.rufe.append("los")

    def abbruch(self, grund: str) -> None:
        self.rufe.append(("abbruch", grund))


class Erkenner:
    def stand(self) -> str:
        return "nicht geladen"


def angaben(**mehr):
    return replace(laden({"VIBEMIND_SPRACHE_SCHLUESSEL": SCHLUESSEL}), port=0, **mehr)


DIENST_SCHLUESSEL = "erfundener-schluessel-des-dienstes-0123456789"


def beim_dienst(url: str, schluessel_datei=None, **mehr):
    """Einstellungen mit der Art ``dienst``; Adresse und Modell sind erfunden, die Adresse zeigt auf die Attrappe."""
    return angaben(erkennung=DIENST, dienst_url=url, dienst_modell="modell-a", dienst_schluessel_datei=schluessel_datei,
                   **mehr)


@pytest.fixture
def waechter(monkeypatch):
    """Jede Verbindung außer zu diesem Rechner lässt den Test scheitern."""
    yield from nur_dieser_rechner(monkeypatch)


@pytest.fixture
def schluessel_datei(tmp_path):
    datei = tmp_path / "dienst-schluessel"
    datei.write_text(DIENST_SCHLUESSEL + "\n", encoding="utf-8")
    return datei


@pytest.fixture(autouse=True)
def buch(monkeypatch, tmp_path):
    """Ein eigenes Aufgabenbuch: Kein Test liest oder schreibt das echte."""
    ordner = tmp_path / "buch"
    monkeypatch.setenv("VIBEMIND_DESKTOP_AUFGABEN_DIR", str(ordner))
    return ordner


@pytest.fixture
def ablauf():
    return Ablauf()


@pytest.fixture
def starten(ablauf):
    server = []

    def los(einstellungen=None, erkenner=None, **mehr):
        einer = dienst.server_bauen(einstellungen or angaben(**mehr), ablauf, StilleAnzeige(), erkenner or Erkenner())
        server.append(einer)
        threading.Thread(target=einer.serve_forever, args=(0.01,), daemon=True).start()
        return einer.server_address[1]

    yield los
    for einer in server:
        einer.shutdown()
        einer.server_close()


def ruf(port, methode, weg, koepfe=None, host="127.0.0.1", koerper=None):
    """Status, Körper als Text und Köpfe. ``host=None`` lässt den Host-Kopf weg."""
    verbindung = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        verbindung.putrequest(methode, weg, skip_host=True, skip_accept_encoding=True)
        for einer in host if isinstance(host, list) else [host]:
            if einer is not None:
                verbindung.putheader("Host", einer if ":" in einer else f"{einer}:{port}")
        for name, wert in (koepfe or {}).items():
            verbindung.putheader(name, wert)
        if koerper is not None:
            verbindung.putheader("Content-Length", str(len(koerper)))
        verbindung.endheaders(koerper)
        antwort = verbindung.getresponse()
        return antwort.status, antwort.read().decode("utf-8"), dict(antwort.getheaders())
    finally:
        verbindung.close()


# --- HTTP -----------------------------------------------------------------------------------


def test_healthz(starten):
    status, text, _ = ruf(starten(), "GET", "/healthz")
    assert (status, json.loads(text)) == (200, {
        "ok": True, "dienst": "desktop-sprache", "mikrofon": False, "erkenner": "nicht geladen", "schluessel": True,
        "schnell": "aus", "not_aus": False, "erkennung": "lokal", "dienst_schluessel": None})
    assert SCHLUESSEL not in text


@pytest.mark.parametrize("da", [True, False])
def test_healthz_nennt_die_art_dienst_und_ob_sein_schluessel_da_ist(starten, waechter, schluessel_datei, da):
    if not da:
        schluessel_datei.unlink()
    einstellungen = beim_dienst(f"http://127.0.0.1:{freier_port()}{PFAD}", schluessel_datei)
    erkenner = MitRueckfall(DienstErkenner(einstellungen.dienst_url, "modell-a", schluessel_datei, 3.0), Erkenner())
    status, text, _ = ruf(starten(einstellungen, erkenner), "GET", "/healthz")
    daten = json.loads(text)
    assert (status, daten["erkennung"], daten["dienst_schluessel"]) == (200, "dienst", da)
    assert DIENST_SCHLUESSEL not in text and "modell-a" not in text and PFAD not in text


def test_healthz_bei_dienst_auch_ohne_teil_fuer_den_dienst(starten):
    """Eine Attrappe ohne ``dienst`` bricht die Auskunft nicht; ob ein Schlüssel da ist, weiß dann niemand."""
    daten = json.loads(ruf(starten(beim_dienst(f"http://127.0.0.1:1{PFAD}")), "GET", "/healthz")[1])
    assert (daten["erkennung"], daten["dienst_schluessel"]) == ("dienst", None)


def test_healthz_nennt_mikrofon_und_fehlenden_schluessel(starten):
    daten = json.loads(ruf(starten(mikrofon=True, schluessel=""), "GET", "/healthz")[1])
    assert (daten["mikrofon"], daten["schluessel"]) == (True, False)


def test_healthz_sagt_mikrofon_aus_sobald_die_anzeige_fehlt(starten, ablauf):
    port = starten(mikrofon=True)
    ablauf.blind = True
    assert json.loads(ruf(port, "GET", "/healthz")[1])["mikrofon"] is False


@pytest.mark.parametrize("schnell", ["aus", "trocken", "an"])
def test_healthz_nennt_die_schnelle_spur_und_den_not_aus(starten, buch, schnell):
    port = starten(schnell=schnell)
    assert json.loads(ruf(port, "GET", "/healthz")[1])["schnell"] == schnell
    buch.mkdir()
    (buch / "STOP").touch()         # auch das Gehirn oder der Betreiber kann ihn setzen, während der Dienst läuft
    status, text, _ = ruf(port, "GET", "/healthz")
    assert (status, json.loads(text)["not_aus"]) == (200, True) and "buch" not in text


@pytest.mark.parametrize("ursache", ["kein Ordner eingestellt", "nicht lesbar"])
def test_ist_der_not_aus_nicht_lesbar_sagt_healthz_null(starten, monkeypatch, caplog, ursache):
    if ursache == "nicht lesbar":
        def not_aus():
            raise PermissionError(13, "geheim", "C:/geheim/STOP")

        monkeypatch.setattr(aufgaben, "not_aus", not_aus)
    else:
        monkeypatch.delenv("VIBEMIND_DESKTOP_AUFGABEN_DIR")
        monkeypatch.delenv("LOCALAPPDATA", raising=False)
    status, text, _ = ruf(starten(), "GET", "/healthz")
    assert (status, json.loads(text)["not_aus"]) == (200, None)
    assert "geheim" not in text + caplog.text


def test_stand_nennt_art_und_offen_aber_nie_den_text(starten, ablauf):
    """Den Weg kann jedes Programm am Rechner rufen, und in der Meldung steht der gesprochene Satz."""
    port = starten()
    status, text, koepfe = ruf(port, "GET", "/stand")
    assert (status, json.loads(text)) == (200, {"art": "laeuft", "offen": True})
    assert koepfe["Cache-Control"] == "no-store"
    ablauf.letzte, ablauf.ist_offen = Meldung("bericht", "Erledigt."), False
    assert json.loads(ruf(port, "GET", "/stand")[1]) == {"art": "bericht", "offen": False}


def test_stopp_gilt_wie_ein_zuruf(starten, ablauf):
    status, text, _ = ruf(starten(), "POST", "/stopp")
    assert (status, json.loads(text)) == (200, {"ok": True})
    assert ablauf.rufe == [("stopp", True)]


def test_es_gibt_genau_drei_wege_und_keiner_nimmt_text_oder_ton(ablauf):
    with dienst.server_bauen(angaben(), ablauf, StilleAnzeige(), Erkenner()) as server:
        assert {(methode, weg) for weg, (methode, _) in server.wege.items()} == WEGE
        for _, antworte in server.wege.values():
            assert antworte.__code__.co_argcount == 0       # nichts aus der Anfrage kommt dort an


def test_was_im_koerper_steht_bewirkt_nichts(starten, ablauf, capfd, caplog):
    port = starten()
    ablauf.letzte = Meldung("bereit", "")
    try:
        ruf(port, "POST", "/stopp", koerper=json.dumps({"text": "geheimer Satz"}).encode())
    except OSError:
        pass            # Windows darf die Verbindung abbrechen, wenn der Dienst den Körper nicht liest
    bis(lambda: ablauf.rufe == [("stopp", True)], "Stopp")
    assert json.loads(ruf(port, "GET", "/stand")[1]) == {"art": "bereit", "offen": True}
    assert "geheim" not in caplog.text + "".join(capfd.readouterr())


@pytest.mark.parametrize("weg", ["/", "/auftrag", "/healthz/", "/stand?text=a", "/stopp/x", "http://127.0.0.1/stand"])
@pytest.mark.parametrize("methode", ["GET", "POST"])
def test_alles_andere_ist_404(starten, ablauf, methode, weg):
    assert ruf(starten(), methode, weg)[0] == 404
    assert ablauf.rufe == []


@pytest.mark.parametrize("methode", ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS", "QUATSCH"])
@pytest.mark.parametrize("weg", ["/healthz", "/stand", "/stopp"])
def test_falsche_methode_ist_405(starten, ablauf, methode, weg):
    if (methode, weg) in WEGE:
        return
    status, text, koepfe = ruf(starten(), methode, weg)
    assert (status, koepfe["Allow"]) == (405, "POST" if weg == "/stopp" else "GET")
    assert SATZ not in text and ablauf.rufe == []


def test_auf_head_folgt_kein_koerper(starten):
    port = starten()
    with socket.create_connection(("127.0.0.1", port), timeout=5) as roh:
        roh.sendall(f"HEAD /healthz HTTP/1.0\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
        antwort = b"".join(iter(lambda: roh.recv(4096), b""))
    assert b" 405 " in antwort and antwort.endswith(b"\r\n\r\n")


@pytest.mark.parametrize("host", [None, "boese.example", "boese.example:80", "127.0.0.1:1", "[::1]:80",
                                  ["127.0.0.1", "boese.example"]])
@pytest.mark.parametrize("methode, weg", sorted(WEGE))
def test_fremder_host_ist_403(starten, ablauf, host, methode, weg):
    status, text, _ = ruf(starten(), methode, weg, host=host)
    assert status == 403
    assert SATZ not in text and ablauf.rufe == []


def test_localhost_geht_auch(starten):
    assert ruf(starten(), "GET", "/healthz", host="localhost")[0] == 200


@pytest.mark.parametrize("kopf", [{"Origin": "http://boese.example"}, {"Origin": "null"}, {"Origin": ""},
                                  {"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "none"}])
@pytest.mark.parametrize("methode, weg", sorted(WEGE))
def test_aus_einer_webseite_ist_403(starten, ablauf, kopf, methode, weg):
    status, text, _ = ruf(starten(), methode, weg, kopf)
    assert status == 403
    assert SATZ not in text and ablauf.rufe == []


def test_nichts_aus_einer_anfrage_steht_im_log(starten, ablauf, capfd, caplog):
    port = starten()
    ruf(port, "GET", "/geheim?a=geheim", {"X-Geheim": "geheim"})
    with socket.create_connection(("127.0.0.1", port), timeout=5) as roh:
        roh.sendall(b"geheim geheim geheim geheim\r\n\r\n")
        while roh.recv(4096):
            pass
    ablauf.fehler = RuntimeError("geheim")
    with pytest.raises((http.client.HTTPException, OSError)):       # ohne Antwort, nie ein falsches „ok“
        ruf(port, "POST", "/stopp")
    bis(lambda: "RuntimeError" in caplog.text, "Warnung")
    assert "geheim" not in (caplog.text + "".join(capfd.readouterr())).casefold()


def test_nur_an_diesem_rechner_und_der_port_gehoert_ihm_allein(ablauf):
    with dienst.server_bauen(angaben(), ablauf, StilleAnzeige(), Erkenner()) as server:
        adresse, port = server.server_address
        assert adresse == "127.0.0.1"
        if sys.platform == "win32":
            assert server.socket.getsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE)
        with pytest.raises(OSError):
            dienst.server_bauen(replace(angaben(), port=port), ablauf, StilleAnzeige(), Erkenner())
        with socket.socket() as fremd:      # auch nicht mit der Angabe, mit der Windows sonst teilen ließe
            fremd.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            with pytest.raises(OSError):
                fremd.bind(("127.0.0.1", port))


# --- Zusammenbau ----------------------------------------------------------------------------


@pytest.fixture
def keine_tasten(monkeypatch):
    """Statt des echten Lesens: Der Test sagt, was unten ist."""
    unten: set[int] = set()
    codes = []

    def windows_tasten(code):
        codes.append(code)
        return (lambda c: c in unten), (lambda: False)

    monkeypatch.setattr(dienst, "windows_tasten", windows_tasten)
    return unten, codes


def test_ohne_schalter_kein_mikrofon_kein_fenster_keine_tasten(keine_tasten):
    teile = dienst._bauen(angaben())
    try:
        assert isinstance(teile.anzeige, StilleAnzeige) and isinstance(teile.ablauf._mikrofon, KeinMikrofon)
        assert teile.tasten is None and keine_tasten[1] == []
    finally:
        teile.ablauf.schliessen()


def test_mit_schalter_alles_da_aber_noch_nichts_an(keine_tasten):
    teile = dienst._bauen(angaben(mikrofon=True, taste_code=0x77, bedenkzeit_s=2.5))
    try:
        assert isinstance(teile.anzeige, FensterAnzeige) and isinstance(teile.ablauf._mikrofon, SounddeviceMikrofon)
        assert teile.ablauf._bedenkzeit_s == 2.5 and keine_tasten[1] == [0x77]
        assert not [f for f in threading.enumerate() if f.name == "sprache-tasten"]
    finally:
        teile.ablauf.schliessen()


def test_das_protokoll_liegt_wo_die_einstellung_es_will(tmp_path):
    datei = tmp_path / "protokoll.jsonl"
    teile = dienst._bauen(angaben(protokoll=datei))
    try:
        teile.ablauf.druck()                # ohne Mikrofon ist der Satz gleich vorbei
    finally:
        teile.ablauf.schliessen()
    assert [json.loads(z)["ausgang"] for z in datei.read_text(encoding="utf-8").splitlines()] == ["fehler"]


def test_vorgabe_ist_lokal_und_baut_den_erkenner_des_pcs(starten):
    einstellungen = laden({"VIBEMIND_SPRACHE_SCHLUESSEL": SCHLUESSEL})
    teile = dienst._bauen(replace(einstellungen, port=0))
    try:
        assert einstellungen.erkennung == "lokal" and type(teile.erkenner) is dienst.WhisperErkenner
        daten = json.loads(ruf(starten(replace(einstellungen, port=0), teile.erkenner), "GET", "/healthz")[1])
        assert (daten["erkennung"], daten["dienst_schluessel"]) == ("lokal", None)
    finally:
        teile.ablauf.schliessen()


def test_ohne_angabe_schreibt_der_ablauf_kein_protokoll():
    teile = dienst._bauen(angaben())
    try:
        assert teile.ablauf._schreiber is None
    finally:
        teile.ablauf.schliessen()


# --- Schnelle Spur --------------------------------------------------------------------------

NAMEN = "Editor, Chrome, Explorer, Word, Excel, PowerPoint"


class KeinGehirn:
    def __init__(self, *_) -> None:
        self.gefragt = 0

    def erreichbar(self) -> bool:
        self.gefragt += 1
        return False


@pytest.fixture
def zusammenbau(monkeypatch):
    """``_bauen`` ohne Gehirn und ohne Windows. ``gestartet``: was an ``app_start.ausfuehren`` ginge."""
    gestartet, teile = [], []

    def starten(programm, modus, *, darf):
        gestartet.append((programm, modus))
        return {"getan": "gestartet", "fenster_da": True, "vorn": True, "verdeckt_von": None,
                "gesperrt_uebersprungen": 0}

    monkeypatch.setattr(dienst, "SchnelleSpur", lambda *, trocken: SchnelleSpur(trocken=trocken, starten=starten))
    monkeypatch.setattr(dienst, "Klient", KeinGehirn)

    def sprich(schnell, satz="Öffne Word") -> tuple[str, str]:
        """Baut den Dienst, gibt ihm einen erkannten Satz und wartet auf das Ende. Gibt die letzte Meldung."""
        eins = dienst._bauen(angaben(schnell=schnell))
        teile.append(eins)
        monkeypatch.setattr(eins.erkenner, "erkenne", lambda ton: Erkannt(satz, "de", -0.2, 0.0))
        eins.ablauf.verarbeite(np.zeros(1600, dtype="float32"))
        bis(lambda: not eins.ablauf.offen(), "Ende des Satzes")
        return eins.ablauf.letzte.art, eins.ablauf.letzte.text

    yield sprich, gestartet, teile
    for eins in teile:
        eins.ablauf.schliessen()


@pytest.mark.parametrize("schnell, meldung, starts, zustaende", [
    ("aus", ("fehler", "Das Gehirn ist nicht erreichbar. Nichts gestartet."), [], []),
    ("trocken", ("hinweis", "Trockenlauf: Word öffnen. Nichts ausgeführt."), [], [("fertig", True)]),
    ("an", ("hinweis", "Word ist offen."), [("word", "oeffnen")], [("fertig", False)])])
def test_der_schalter_entscheidet_wer_einen_befehl_ausfuehrt(zusammenbau, buch, schnell, meldung, starts, zustaende):
    sprich, gestartet, teile = zusammenbau
    assert sprich(schnell) == meldung and gestartet == starts
    eintraege = [json.loads(datei.read_text(encoding="utf-8")) for datei in buch.glob("dt-*.json")]
    assert [(e["zustand"], e["trocken"]) for e in eintraege] == zustaende
    assert teile[0].ablauf._klient.gefragt == (schnell == "aus")


@pytest.mark.parametrize("schnell", ["aus", "trocken", "an"])
def test_liegt_der_not_aus_startet_unabhaengig_vom_schalter_nichts(zusammenbau, buch, schnell):
    sprich, gestartet, teile = zusammenbau
    buch.mkdir()
    (buch / "STOP").touch()
    art, text = sprich(schnell)
    assert art == "fehler" and text.startswith("Der Not-Aus ist gesetzt.")
    assert gestartet == [] and teile[0].ablauf._klient.gefragt == 0


@pytest.mark.parametrize("schnell, hinweis", [("aus", None), ("trocken", NAMEN), ("an", NAMEN)])
def test_ohne_schnelle_spur_kein_hinweis(monkeypatch, zusammenbau, schnell, hinweis):
    angegeben, (_, _, teile) = [], zusammenbau

    class Merker(dienst.WhisperErkenner):
        def __init__(self, modell, **mehr) -> None:
            angegeben.append(mehr.get("hinweis"))
            super().__init__(modell, **mehr)

    monkeypatch.setattr(dienst, "WhisperErkenner", Merker)
    teile.append(dienst._bauen(angaben(schnell=schnell)))
    assert angegeben == [hinweis]


@pytest.mark.parametrize("geraet", ["prozessor", "automatisch"])
def test_der_erkenner_bekommt_das_eingestellte_geraet(zusammenbau, geraet):
    _, _, teile = zusammenbau
    teile.append(dienst._bauen(angaben(geraet=geraet)))
    assert teile[-1].erkenner._geraet == geraet


# --- Erkennen über einen Dienst -------------------------------------------------------------

LOKAL_SATZ = "Öffne Excel"          # was der Erkenner des PCs hört; er darf nie im Log stehen


class LokalerErkenner:
    """Steht für den WhisperErkenner, ohne Modell."""

    def __init__(self, modell, **mehr) -> None:
        self.gerufen = 0

    def erkenne(self, ton):
        self.gerufen += 1
        return Erkannt(LOKAL_SATZ, "de", -0.2, 0.0, ort="prozessor")

    def stand(self) -> str:
        return "geladen"


@pytest.fixture
def mit_dienst(monkeypatch, zusammenbau, waechter):
    """``_bauen`` mit der Art ``dienst`` und einem lokalen Erkenner ohne Modell. ``sprich`` gibt die letzte Meldung."""
    _, _, teile = zusammenbau
    monkeypatch.setattr(dienst, "WhisperErkenner", LokalerErkenner)

    def bauen(url, schluessel_datei=None):
        eins = dienst._bauen(beim_dienst(url, schluessel_datei, schnell="trocken"))
        teile.append(eins)
        return eins

    def sprich(eins) -> tuple[str, str]:
        eins.ablauf.verarbeite(np.zeros(1600, dtype="float32"))
        bis(lambda: not eins.ablauf.offen(), "Ende des Satzes")
        return eins.ablauf.letzte.art, eins.ablauf.letzte.text

    return bauen, sprich


def test_der_schalter_dienst_schickt_den_satz_an_den_dienst(mit_dienst, schluessel_datei, caplog):
    bauen, sprich = mit_dienst
    caplog.set_level(logging.DEBUG)
    with gestartet(antwort={**ANTWORT, "text": "Öffne Word."}) as attrappe:
        eins = bauen(attrappe.url, schluessel_datei)
        assert isinstance(eins.erkenner, MitRueckfall) and isinstance(eins.erkenner.dienst, DienstErkenner)
        assert isinstance(eins.erkenner.lokal, LokalerErkenner)
        meldung = sprich(eins)
    assert meldung == ("hinweis", "Trockenlauf: Word öffnen. Nichts ausgeführt.")
    (anfrage,) = attrappe.anfragen
    assert (anfrage.pfad, anfrage.koepfe[SCHLUESSEL_KOPF]) == (PFAD, DIENST_SCHLUESSEL)
    assert eins.erkenner.lokal.gerufen == 0
    assert not [s for s in caplog.records if s.levelno >= logging.WARNING]
    assert DIENST_SCHLUESSEL not in caplog.text


@pytest.mark.parametrize("fall", ["kein Schlüssel", "kein Dienst"])
def test_ohne_schluessel_oder_dienst_erkennt_der_pc_ueber_den_ganzen_ablauf(mit_dienst, schluessel_datei, caplog,
                                                                             capfd, fall):
    bauen, sprich = mit_dienst
    caplog.set_level(logging.DEBUG)
    if fall == "kein Schlüssel":
        schluessel_datei.unlink()
    with gestartet() as attrappe:
        url = attrappe.url if fall == "kein Schlüssel" else f"http://127.0.0.1:{freier_port()}{PFAD}"
        eins = bauen(url, schluessel_datei)
        meldung = sprich(eins)
    assert meldung == ("hinweis", "Trockenlauf: Excel öffnen. Nichts ausgeführt.")
    assert eins.erkenner.lokal.gerufen == 1 and attrappe.anfragen == []
    warnungen = [s.getMessage() for s in caplog.records if s.levelno >= logging.WARNING]
    assert len(warnungen) == 1 and warnungen[0].startswith("Der PC erkennt diesen Satz selbst: ")
    aus = capfd.readouterr()
    for geheim in ("Excel", DIENST_SCHLUESSEL, url):
        assert geheim not in caplog.text + aus.out + aus.err


# --- Fenster und Tasten ---------------------------------------------------------------------

TASTE, ESC = 0xA3, 0x1B


class Fenster:
    """Wie ``FensterAnzeige.laufen``: meldet sich bereit und bleibt, bis der Test es beendet oder kaputt macht."""

    def __init__(self, *, vorher: Exception | None = None, waehrend: Exception | None = None) -> None:
        self.vorher, self.waehrend = vorher, waehrend
        self.steht, self.weiter = threading.Event(), threading.Event()

    def laufen(self, bereit) -> None:
        if self.vorher is not None:
            raise self.vorher
        assert not [f for f in threading.enumerate() if f.name == "sprache-tasten"], "Tasten vor dem Fenster"
        bereit()
        self.steht.set()
        assert self.weiter.wait(5)
        if self.waehrend is not None:
            raise self.waehrend


@pytest.fixture
def tasten(ablauf, keine_tasten):
    einer = dienst._Tasten(ablauf, TASTE)
    yield einer
    einer.schliessen()
    assert not [f for f in threading.enumerate() if f.name == "sprache-tasten"]


def druecke(unten: set, code: int) -> None:
    unten.add(code)
    time.sleep(0.08)
    unten.discard(code)
    time.sleep(0.08)


def test_erst_steht_das_fenster_dann_werden_tasten_gelesen(ablauf, tasten, keine_tasten, capsys):
    unten, _ = keine_tasten
    fenster, ende = Fenster(), threading.Event()
    haupt = threading.Thread(target=dienst._mit_fenster, args=(fenster, ablauf, tasten, ende.is_set))
    haupt.start()
    assert fenster.steht.wait(5)
    time.sleep(0.08)
    druecke(unten, TASTE)
    bis(lambda: ablauf.rufe == ["druck", ("abbruch", "zu_kurz")], "Druck und Antippen")
    ende.set()
    fenster.weiter.set()
    haupt.join(5)
    assert not haupt.is_alive() and capsys.readouterr().err == ""
    assert not ablauf.blind


@pytest.mark.parametrize("wann", ["vorher", "waehrend", "ohne Fehler zu"])
def test_ohne_fenster_erfaehrt_es_der_ablauf_und_esc_haelt_weiter_an(ablauf, tasten, keine_tasten, capsys, wann):
    unten, _ = keine_tasten
    fenster = Fenster(**({wann: RuntimeError(SATZ)} if wann in ("vorher", "waehrend") else {}))
    fenster.weiter.set()
    dienst._mit_fenster(fenster, ablauf, tasten, lambda: False)
    gesagt = capsys.readouterr().err
    assert "Anzeige" in gesagt and "Esc" in gesagt and SATZ not in gesagt
    assert ablauf.rufe == ["blind"]
    time.sleep(0.08)
    druecke(unten, ESC)
    druecke(unten, ESC)
    bis(lambda: ("stopp", False) in ablauf.rufe, "Stopp per Esc")


@pytest.mark.parametrize("kaputt", [True, False])
def test_vom_fenster_bleibt_nichts_was_ein_anderer_faden_wegraeumen_koennte(ablauf, tasten, kaputt):
    """tkinter bricht den ganzen Prozess ab, wenn ein anderer Faden sein Fenster aufräumt."""
    reste = []

    class Mit(Fenster):
        def laufen(self, bereit):
            kreis = Fenster()           # wie bei tkinter: Teile, die sich gegenseitig festhalten
            kreis.selbst = kreis
            reste.append(weakref.ref(kreis))
            if kaputt:
                raise RuntimeError

    dienst._mit_fenster(Mit(), ablauf, tasten, lambda: not kaputt)
    assert reste[0]() is None


# --- main -----------------------------------------------------------------------------------


@pytest.fixture
def umgebung(monkeypatch, tmp_path):
    for name in ("PORT", "BRAIN_URL", "MODELL", "MIKROFON", "TASTE", "BEDENKZEIT", "SCHLUESSEL", "SCHLUESSEL_FILE",
                 "SCHNELL", "ERKENNUNG", "DIENST_URL", "DIENST_MODELL", "DIENST_SCHLUESSEL_FILE", "DIENST_FRIST"):
        monkeypatch.delenv(f"VIBEMIND_SPRACHE_{name}", raising=False)
    monkeypatch.setenv("VIBEMIND_DESKTOP_AUFGABEN_DIR", str(tmp_path))
    monkeypatch.setenv("VIBEMIND_SPRACHE_PROTOKOLL", str(tmp_path / "protokoll.jsonl"))
    vorher = set(threading.enumerate())
    yield monkeypatch
    bis(lambda: not {f for f in threading.enumerate() if f not in vorher and f.name.startswith("sprache")}, "Fäden")


@pytest.mark.parametrize("name, wert", [("PORT", "80"), ("BRAIN_URL", "http://nutzer:geheim@127.0.0.1:5000"),
                                        ("MODELL", "geheim"), ("TASTE", "geheim"), ("BEDENKZEIT", "geheim"),
                                        ("SCHNELL", "geheim")])
def test_eine_falsche_einstellung_ist_ein_satz_und_rueckgabe_2(umgebung, capsys, name, wert):
    umgebung.setenv(f"VIBEMIND_SPRACHE_{name}", wert)
    umgebung.setenv("VIBEMIND_SPRACHE_SCHLUESSEL", SCHLUESSEL)
    assert dienst.main([]) == 2
    aus, gesagt = capsys.readouterr()
    assert aus == "" and gesagt.startswith(f"VIBEMIND_SPRACHE_{name}: erlaubt ") and gesagt.count("\n") == 1
    assert "geheim" not in gesagt and SCHLUESSEL not in gesagt


def test_ein_belegter_port_ist_ein_satz_und_rueckgabe_2(umgebung, capsys):
    with socket.socket() as fremd:
        fremd.bind(("127.0.0.1", 0))
        fremd.listen()
        port = fremd.getsockname()[1]
        umgebung.setenv("VIBEMIND_SPRACHE_PORT", str(port))
        assert dienst.main([]) == 2
    gesagt = capsys.readouterr().err
    assert str(port) in gesagt and "VIBEMIND_SPRACHE_PORT" in gesagt and "Traceback" not in gesagt


def test_der_schluessel_steht_nach_dem_laden_nicht_mehr_in_der_umgebung(umgebung):
    """Sonst erbten ihn Word und Chrome, wenn die schnelle Spur sie startet."""
    umgebung.setenv("VIBEMIND_SPRACHE_SCHLUESSEL", SCHLUESSEL)
    gesehen = []

    def belegt(einstellungen, *_):
        kind = subprocess.run([sys.executable, "-c", "import os; print('VIBEMIND_SPRACHE_SCHLUESSEL' in os.environ)"],
                              capture_output=True, text=True, timeout=60)
        gesehen.append((einstellungen.schluessel, "VIBEMIND_SPRACHE_SCHLUESSEL" in os.environ, kind.stdout.strip()))
        raise OSError

    umgebung.setattr(dienst, "server_bauen", belegt)
    assert dienst.main([]) == 2
    assert gesehen == [(SCHLUESSEL, False, "False")]


def bis_strg_c(umgebung, einstellungen) -> tuple[list, list]:
    """Ruft ``main`` mit diesen Einstellungen, fragt ``/healthz`` und ``/stand`` und drückt dann Strg+C."""
    umgebung.setattr(dienst, "laden", lambda: einstellungen)
    server, gesehen = [], []
    bauen = dienst.server_bauen

    def merken(*teile):
        server.append(bauen(*teile))
        return server[-1]

    def bedienen():
        try:
            bis(lambda: server, "Server")
            port = server[0].server_address[1]
            gesehen.append(json.loads(ruf(port, "GET", "/healthz")[1]))
            gesehen.append(json.loads(ruf(port, "GET", "/stand")[1]))
        finally:
            signal.raise_signal(signal.SIGINT)

    umgebung.setattr(dienst, "server_bauen", merken)
    handler = signal.getsignal(signal.SIGINT)
    helfer = threading.Thread(target=bedienen)
    helfer.start()
    assert dienst.main([]) == 0
    helfer.join(5)
    assert signal.getsignal(signal.SIGINT) is handler
    assert server[0].socket.fileno() == -1
    return gesehen, server


def test_ohne_mikrofon_laeuft_er_und_endet_sauber_bei_strg_c(umgebung, capsys):
    gesehen, _ = bis_strg_c(umgebung, angaben())
    assert gesehen == [{"ok": True, "dienst": "desktop-sprache", "mikrofon": False, "erkenner": "nicht geladen",
                        "schluessel": True, "schnell": "aus", "not_aus": False, "erkennung": "lokal",
                        "dienst_schluessel": None}, {"art": "bereit", "offen": False}]
    gesagt = capsys.readouterr().err
    assert "Mikrofon aus" in gesagt and "45 Sekunden" in gesagt and SCHLUESSEL not in gesagt
    assert "PC" not in gesagt          # bei lokal verlässt nichts den PC, also sagt er dazu nichts


def test_bei_dienst_sagt_er_beim_start_dass_aufnahmen_den_pc_verlassen(umgebung, waechter, schluessel_datei, capsys):
    url = f"http://127.0.0.1:{freier_port()}{PFAD}"
    gesehen, _ = bis_strg_c(umgebung, beim_dienst(url, schluessel_datei))
    assert (gesehen[0]["erkennung"], gesehen[0]["dienst_schluessel"]) == ("dienst", True)
    gesagt = capsys.readouterr().err
    (satz,) = [zeile for zeile in gesagt.splitlines() if "verlässt den PC" in zeile or "verlassen den PC" in zeile]
    assert "Dienst" in satz
    for geheim in (url, PFAD, "127.0.0.1:" + url.split(":")[2].split("/")[0], "modell-a", DIENST_SCHLUESSEL):
        assert geheim not in gesagt


class Mikrofon:
    def __init__(self) -> None:
        self.verlauf: list[str] = []

    def beginnen(self) -> None:
        self.verlauf.append("beginnen")

    def beenden(self):
        self.verlauf.append("beenden")

    def verwerfen(self) -> None:
        self.verlauf.append("verwerfen")


@pytest.fixture
def mit_mikrofon(umgebung, keine_tasten):
    """``main`` mit eingeschaltetem Mikrofon, aber ohne eines: Fenster, Tasten und Mikrofon sind Attrappen."""
    unten, _ = keine_tasten
    mikrofon, server, fenster = Mikrofon(), [], []

    class OhneFenster(FensterAnzeige):
        kaputt = threading.Event()

        def __init__(self) -> None:
            super().__init__()
            self.zu = False
            fenster.append(self)

        def laufen(self, bereit) -> None:
            bereit()
            while self._schritt(time.monotonic()) is not None:
                if self.kaputt.is_set():
                    raise RuntimeError(SATZ)
                time.sleep(0.005)
            self.zu = True

    bauen = dienst.server_bauen

    def merken(*teile):
        server.append(bauen(*teile))
        return server[-1]

    umgebung.setattr(dienst, "server_bauen", merken)
    umgebung.setattr(dienst, "laden", lambda: angaben(mikrofon=True, taste_code=TASTE))
    umgebung.setattr(dienst, "FensterAnzeige", OhneFenster)
    umgebung.setattr(dienst, "SounddeviceMikrofon", lambda: mikrofon)

    def laufen(bedienen) -> list:
        """Ruft ``main``; nebenher bedient ``bedienen`` den Dienst, danach kommt Strg+C."""
        fehler: list = []

        def nebenher():
            try:
                bis(lambda: server, "Server")
                port = server[0].server_address[1]
                bis(lambda: ruf(port, "GET", "/healthz")[0] == 200, "Dienst")
                time.sleep(0.08)        # eine beim Start gehaltene Taste zählt nicht
                bedienen(port, unten)
            except BaseException as f:
                fehler.append(f)
            finally:
                signal.raise_signal(signal.SIGINT)

        helfer = threading.Thread(target=nebenher)
        helfer.start()
        handler = signal.getsignal(signal.SIGINT)
        assert dienst.main([]) == 0
        helfer.join(5)
        assert fehler == [] and server[0].socket.fileno() == -1
        assert signal.getsignal(signal.SIGINT) is handler
        assert not [f for f in threading.enumerate() if f.name.startswith("sprache")]

    return laufen, mikrofon, fenster, OhneFenster


def test_main_mit_mikrofon_bis_strg_c(mit_mikrofon, capsys):
    laufen, mikrofon, fenster, _ = mit_mikrofon

    def bedienen(port, unten):
        assert json.loads(ruf(port, "GET", "/healthz")[1])["mikrofon"] is True
        druecke(unten, TASTE)
        bis(lambda: mikrofon.verlauf == ["beginnen", "verwerfen"], "Antippen")

    laufen(bedienen)
    assert [f.zu for f in fenster] == [True]        # das Fenster bekam gesagt, dass Schluss ist
    gesagt = capsys.readouterr().err
    assert "Mikrofon an" in gesagt and "Anzeige" not in gesagt


def test_main_wenn_das_fenster_ausfaellt(mit_mikrofon, capsys):
    laufen, mikrofon, fenster, klasse = mit_mikrofon

    def bedienen(port, unten):
        unten.add(TASTE)
        bis(lambda: mikrofon.verlauf == ["beginnen"], "Aufnahme")
        klasse.kaputt.set()
        bis(lambda: mikrofon.verlauf == ["beginnen", "verwerfen"], "Aufnahme verworfen")
        unten.discard(TASTE)
        assert json.loads(ruf(port, "GET", "/healthz")[1])["mikrofon"] is False
        time.sleep(0.08)
        druecke(unten, TASTE)
        assert ruf(port, "POST", "/stopp")[0] == 200    # anhalten geht weiter

    laufen(bedienen)
    assert mikrofon.verlauf == ["beginnen", "verwerfen"]
    gesagt = capsys.readouterr().err
    assert gesagt.count("Die Anzeige ist ausgefallen (RuntimeError)") == 1 and SATZ not in gesagt


def test_faellt_das_fenster_aus_startet_schon_vor_dem_aufraeumen_nichts_mehr(monkeypatch):
    """Aufräumen kann dauern; bis dahin liefe eine Bedenkzeit ab, die niemand mehr sieht."""
    ablauf, dabei = Ablauf(), []
    monkeypatch.setattr(dienst.gc, "collect", lambda: dabei.append(ablauf.blind))

    class Kaputt:
        def laufen(self, bereit):
            raise RuntimeError

    class Tasten:
        def starten(self):
            pass

    dienst._mit_fenster(Kaputt(), ablauf, Tasten(), lambda: False)
    assert dabei == [True]


def test_waehrend_des_schliessens_behauptet_niemand_mehr_einen_stopp(umgebung):
    """Der Ablauf nimmt beim Schließen keinen Stopp mehr an: Dann darf auch ``POST /stopp`` nicht mehr antworten."""
    umgebung.setattr(dienst, "laden", angaben)
    server, reihenfolge = [], []
    bauen = dienst.server_bauen

    def merken(einstellungen, ablauf, anzeige, erkenner):
        server.append(bauen(einstellungen, ablauf, anzeige, erkenner))
        schliessen = ablauf.schliessen
        umgebung.setattr(ablauf, "schliessen", lambda: (reihenfolge.append(server[0].socket.fileno()), schliessen()))
        return server[-1]

    umgebung.setattr(dienst, "server_bauen", merken)

    def beenden():
        bis(lambda: server, "Server")
        try:
            ruf(server[0].server_address[1], "GET", "/healthz")
        finally:
            signal.raise_signal(signal.SIGINT)

    helfer = threading.Thread(target=beenden)
    helfer.start()
    assert dienst.main([]) == 0
    helfer.join(5)
    assert reihenfolge == [-1]
