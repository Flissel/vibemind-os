"""Der Anschluss an den Starter (core/desktop_freefall.py).

Zuerst gegen einen nachgebauten Starter ohne Netz und ohne echte Uhr, dann über echte Sockets dieses Tests, zuletzt
gegen den wirklichen Dienst aus ``spaces/desktop/starter``. Das fremde Programm ist immer eine Attrappe.
"""
from __future__ import annotations

import ast
import errno
import http.client
import json
import logging
import re
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from core import desktop_ausfuehrer, desktop_freefall as modul, desktop_leitstelle, desktop_zielapp
from core.desktop_ausfuehrer import ADRESSE, ZweiterAusfuehrer, fahrer, fremd_fahren, haengt, halt_setzen
from core.desktop_bericht import einzelbericht, eintrag_aus_abschluss
from core.desktop_freefall import KOPF, StarterAnschluss, StarterFehler, zeichen
from core.desktop_schleife import ZEITGRENZE_SEKUNDEN
from core.desktop_sprache import SCHLUESSEL_NAME
from test_desktop_schleife import ROOT

if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))      # hinten: Vorn könnte ein Ordner der Wurzel einen des Gehirns verdecken

from spaces.desktop import app_start, blick  # noqa: E402
from spaces.desktop.starter import dienst, lauf as lauf_modul  # noqa: E402
from spaces.desktop.starter.auswertung import Merkmale  # noqa: E402
from spaces.desktop.starter.einstellungen import Einstellungen  # noqa: E402
from spaces.desktop.starter.lauf import Starter  # noqa: E402

SCHLUESSEL = "erfundener-schluessel-des-starters-0123456789"
AUFTRAG = "Schreibe im Editor den vertraulichen Satz"
KENNUNG = "dt-20260101-000000-abcdef"
JETZT = 1_700_000_000
FERTIG = {"zustand": "fertig", "grund": "zweiter_meldet_fertig", "ergebnis": "Steht da.", "schritte": 3}
ANDERER_LAUF = {"id": "f" * 32, "zustand": "laeuft", "ergebnis": None}
KEINE_ANTWORT = [TimeoutError(), ConnectionResetError(), (200, b"kein json"), (200, []), (500, {"ok": False}),
                 (200, {"ok": True}), (200, {"ok": False, "lauf": None}), (200, {"ok": True, "lauf": "x"}),
                 (200, {"ok": True, "lauf": {"id": 5, "zustand": "beendet"}}), (302, {"ok": True, "lauf": None}),
                 (403, {"ok": False, "grund": "zweiter_schluessel"}),
                 (200, b" " * (64 * 1024) + b'{"ok": true, "lauf": null}')]


def bis(bedingung):
    ende = time.monotonic() + 10
    while not (wert := bedingung()):
        assert time.monotonic() < ende, "nicht eingetreten"
        time.sleep(0.005)
    return wert


class Nachbau:
    """Ein Starter ohne Netz. ``bei`` legt je Weg fest, was statt der Regel geschieht (Wert, Fehler oder Funktion)."""

    def __init__(self, dauer: float = 3.0) -> None:
        self.jetzt, self.dauer = 0.0, dauer
        self.rufe: list[tuple[str, dict | None]] = []
        self.koepfe: list[dict] = []
        self.fristen: dict[str, float] = {}
        self.gemeldet: list[str] = []
        self.bei: dict = {}
        self.lauf: dict | None = None
        self.gesperrt: set[str] = set()
        self.ergebnis: object = FERTIG
        self.anschluss = StarterAnschluss(("127.0.0.1", 8183), schluessel=lambda: SCHLUESSEL, senden=self.senden,
                                          schlafen=self.schlafen, uhr=lambda: self.jetzt,
                                          wanduhr=lambda: JETZT + self.jetzt)

    def schlafen(self, sekunden: float) -> None:
        assert self.jetzt < 1000, "läuft endlos"
        self.jetzt += sekunden

    def senden(self, methode, weg, koerper, koepfe, zeit_s):
        assert koepfe[KOPF] in [zeichen(SCHLUESSEL, methode, weg, koerper, int(JETZT + self.jetzt) + n)
                                for n in range(20)]
        daten = json.loads(koerper) if koerper else None
        self.rufe.append((f"{methode} {weg}", daten))
        self.koepfe.append(koepfe)
        self.fristen[weg] = zeit_s
        antwort = self.bei.get(weg, self.regel)
        if callable(antwort):
            antwort = antwort(daten)
        if isinstance(antwort, tuple) and antwort[0] == "regel":
            antwort = self.regel(daten)
        if isinstance(antwort, Exception):
            raise antwort
        status, inhalt = antwort
        return status, inhalt if isinstance(inhalt, bytes) else json.dumps(inhalt).encode()

    def regel(self, daten):
        if daten is None:
            if self.lauf is not None and self.jetzt >= self.dauer:
                self.lauf = {**self.lauf, "zustand": "beendet", "ergebnis": self.ergebnis}
            return 200, {"ok": True, "dienst": "desktop-starter", "grund": None, "lauf": self.lauf}
        if "auftrag" in daten:
            if daten["id"] in self.gesperrt:
                return 409, {"ok": False, "grund": "gestoppt"}
            assert self.lauf is None, "zweiter Start"
            self.lauf = {"id": daten["id"], "zustand": "laeuft", "seit_s": 0, "ergebnis": None}
            return 200, {"ok": True}
        self.gesperrt.add(daten["id"])
        if self.lauf is not None and self.lauf["id"] == daten["id"]:
            self.dauer = 0.0
            self.ergebnis = {**FERTIG, "zustand": "abgebrochen", "grund": "gestoppt"}
        return 200, {"ok": True}

    def auftrag(self, text=AUFTRAG, halt=None, **mehr):
        return self.anschluss.auftrag(text, self.gemeldet.append, halt or threading.Event(), **mehr)

    def wege(self) -> list[str]:
        return [weg for weg, _ in self.rufe]


@pytest.fixture
def s():
    return Nachbau()


def ende(grund, zustand="fehlgeschlagen"):
    return {"zustand": zustand, "grund": grund, "ergebnis": ""}


# --- Zeichen --------------------------------------------------------------------------------


def test_zeichen_hat_genau_diesen_wert():
    """Derselbe feste Wert wie in ``test_starter_dienst.py``; von Hand gerechnet wird er dort."""
    assert zeichen("k" * 32, "POST", "/stopp", b"{}", 1_700_000_000) == (
        "1700000000.cb6290f55bf3cdc85677aa964c0bc22f96eca692af1d2996875bb7604766bd71")
    assert KOPF == dienst.KOPF


def test_gleiche_rufe_in_derselben_sekunde_haben_verschiedene_zeichen(s):
    for _ in range(3):
        s.anschluss.stopp()
    koepfe = [k[KOPF] for k in s.koepfe]
    assert [k.partition(".")[0] for k in koepfe] == [str(JETZT + n) for n in range(3)] and len(set(koepfe)) == 3


def test_viele_stopps_zugleich_haben_verschiedene_zeichen(s):
    faeden = [threading.Thread(target=s.anschluss.stopp) for _ in range(12)]
    for faden in faeden:
        faden.start()
    for faden in faeden:
        faden.join(5)
    assert len({k[KOPF] for k in s.koepfe}) == 12


def test_der_koerper_ist_utf8_und_das_zeichen_gilt_fuer_genau_ihn():
    gesendet = []

    def senden(methode, weg, koerper, koepfe, zeit_s):
        gesendet.append((koerper, koepfe))
        return 409, b'{"ok": false, "grund": "zweiter_port_belegt"}'

    anschluss = StarterAnschluss(("127.0.0.1", 1), schluessel=lambda: SCHLUESSEL, senden=senden, wanduhr=lambda: JETZT)
    anschluss.auftrag("Editor: Größe 😀", print, threading.Event())
    [(koerper, koepfe)] = gesendet
    assert "Größe 😀".encode() in koerper
    assert koepfe[KOPF] == dienst.zeichen(SCHLUESSEL, "POST", "/lauf", koerper, JETZT)
    assert SCHLUESSEL not in str(koepfe) and SCHLUESSEL.encode() not in koerper


# --- bereit ---------------------------------------------------------------------------------


@pytest.mark.parametrize(("antwort", "grund"), [
    ((200, {"ok": True, "grund": None, "lauf": None}), None),
    *[((200, {"ok": True, "grund": g, "lauf": None}), g) for g in (
        "zweiter_beschaeftigt", "zweiter_port_belegt", "zweiter_abo_nicht_erreichbar", "zweiter_unvollstaendig")],
    ((403, {"ok": False, "grund": "zweiter_schluessel"}), "zweiter_schluessel"),
    ((403, b""), "zweiter_schluessel"),
    ((403, {"ok": False, "grund": "nur_lokal"}), "zweiter_aufruf_falsch"),
    ((404, {"ok": False, "grund": "unbekannt"}), "zweiter_aufruf_falsch"),
    ((405, {"ok": False, "grund": "falsche_methode"}), "zweiter_aufruf_falsch"),
    ((413, {"ok": False, "grund": "zu_gross"}), "zweiter_aufruf_falsch"),
    ((400, {"ok": False, "grund": "zweiter_aufruf_falsch"}), "zweiter_aufruf_falsch"),
    *[(einer, "zweiter_nicht_erreichbar") for einer in (
        (404, b"<html>"), (500, {"ok": False}), (302, b""), (200, b"kein json"), (200, b"\xff"), (200, b"[" * 60_000),
        (200, []), (200, {}), (200, {"grund": None}), (200, {"ok": True}), (200, {"ok": True, "grund": 5}),
        (200, {"ok": True, "grund": "erfunden"}), (200, {"ok": True, "grund": "nur_lokal"}),
        (200, {"ok": True, "grund": ["gestoppt"]}), (200, b" " * 65_536 + b'{"ok": true, "grund": null}'),
        ConnectionRefusedError(), TimeoutError(), OSError(), RuntimeError("can't start new thread"), ValueError())],
], ids=lambda w: repr(w)[:50])
def test_bereit(s, antwort, grund):
    s.bei["/stand"] = antwort
    assert s.anschluss.bereit() == grund
    assert s.rufe == [("GET /stand", None)] and s.fristen["/stand"] <= 4


@pytest.mark.parametrize("schluessel", ["", "k" * 31])
def test_ohne_schluessel_wird_niemand_gefragt(schluessel):
    anschluss = StarterAnschluss(("127.0.0.1", 1), schluessel=lambda: schluessel, senden=lambda *a: pytest.fail("Ruf"))
    assert anschluss.bereit() == "zweiter_schluessel"
    assert anschluss.auftrag(AUFTRAG, print, threading.Event()) == ende("zweiter_schluessel")
    with pytest.raises(StarterFehler):
        anschluss.stopp()


def test_bereit_wirft_auch_nicht_wenn_der_schluessel_nicht_lesbar_ist():
    def schluessel():
        raise ValueError("embedded null character")

    assert StarterAnschluss(("127.0.0.1", 1), schluessel=schluessel).bereit() == "zweiter_nicht_erreichbar"


# --- auftrag --------------------------------------------------------------------------------


def test_ein_lauf_von_anfang_bis_ende(s):
    assert s.anschluss.kann_trocken is True
    assert s.auftrag(trocken=False) == FERTIG
    [(weg, daten), *staende] = s.rufe
    assert weg == "POST /lauf" and re.fullmatch("[0-9a-f]{32}", daten.pop("id"))
    assert daten == {"auftrag": AUFTRAG, "app": "editor", "trocken": False, "grenze_s": ZEITGRENZE_SEKUNDEN}
    assert staende == [("GET /stand", None)] * 4 and s.jetzt == 3


@pytest.mark.parametrize(("angabe", "erwartet"), [
    ({}, True), ({"trocken": True}, True), ({"trocken": False}, False), ({"trocken": None}, True),
    ({"trocken": 0}, True)])
def test_nur_ein_klares_nein_ist_kein_trockenlauf(s, angabe, erwartet):
    s.auftrag(**angabe)
    assert s.rufe[0][1]["trocken"] is erwartet


@pytest.mark.parametrize("text", ["Öffne den Browser", "Kopiere aus Excel nach Word", ""])
def test_ohne_ziel_app_wird_der_starter_nicht_gerufen(s, text):
    assert s.auftrag(text) == ende("keine_ziel_app") and s.rufe == []


def test_jeder_anschluss_hat_seine_eigene_kennung():
    erster, zweiter = Nachbau(), Nachbau()
    erster.auftrag()
    zweiter.auftrag()
    assert erster.rufe[0][1]["id"] != zweiter.rufe[0][1]["id"]


def test_ein_anschluss_faehrt_nur_einen_auftrag(s):
    s.auftrag()
    vorher = len(s.rufe)
    with pytest.raises(StarterFehler):
        s.auftrag()
    assert len(s.rufe) == vorher


def test_alle_fuenfzehn_sekunden_ein_lebenszeichen(s):
    s.dauer = 50
    s.auftrag()
    assert s.gemeldet == ["läuft seit 15 s", "läuft seit 30 s", "läuft seit 45 s"]


@pytest.mark.parametrize(("status", "grund", "erwartet"), [
    *[(409, g, g) for g in ("zweiter_beschaeftigt", "zweiter_port_belegt", "zweiter_aufruf_falsch",
                            "zweiter_abgebrochen", "zweiter_nicht_eingerichtet")],
    (400, "zweiter_aufruf_falsch", "zweiter_aufruf_falsch"), (403, "zweiter_schluessel", "zweiter_schluessel"),
    (403, "nur_lokal", "zweiter_aufruf_falsch"), (404, "unbekannt", "zweiter_aufruf_falsch"),
    (405, "falsche_methode", "zweiter_aufruf_falsch"), (413, "zu_gross", "zweiter_aufruf_falsch")])
def test_lehnt_der_starter_ab_begann_nichts(s, status, grund, erwartet):
    s.bei["/lauf"] = status, {"ok": False, "grund": grund}
    assert s.auftrag() == ende(erwartet) and s.wege() == ["POST /lauf"]


def test_eine_schon_angehaltene_kennung_beginnt_nicht(s):
    s.bei["/lauf"] = 409, {"ok": False, "grund": "gestoppt"}
    assert s.auftrag() == ende("gestoppt", "abgebrochen")


def test_abgewiesen_heisst_es_kam_nichts_an(s):
    s.bei["/lauf"] = ConnectionRefusedError()
    assert s.auftrag() == ende("zweiter_nicht_erreichbar") and s.wege() == ["POST /lauf"]


def test_ein_unlesbares_zeichen_im_auftrag_geht_nie_hinaus(s):
    assert s.auftrag("Editor \ud800") == ende("zweiter_aufruf_falsch") and s.rufe == []


@pytest.mark.parametrize(("ergebnis", "erwartet"), [
    ({**FERTIG, "mehr": 1, "schritte": 0}, {**FERTIG, "schritte": 0}),
    ({**FERTIG, "schritte": None}, {**FERTIG, "schritte": 0}),
    ({**FERTIG, "schritte": True}, {**FERTIG, "schritte": 0}),
    (None, ende("zweiter_abgebrochen")), ("fertig", ende("zweiter_abgebrochen"))], ids=repr)
def test_das_ergebnis_des_starters_kommt_heraus(s, ergebnis, erwartet):
    s.ergebnis = ergebnis
    assert s.auftrag() == erwartet


# --- Verlorene Antwort auf den Start ----------------------------------------------------------


VERLOREN = [TimeoutError(), ConnectionResetError(), (200, b""), (500, b""), (200, {"ok": False}),
            (409, {"ok": False, "grund": "erfunden"}), (404, b"<html>"), (302, b"")]


@pytest.mark.parametrize("antwort", VERLOREN, ids=repr)
def test_kam_der_start_an_wird_der_lauf_gefunden(s, antwort):
    def lauf(daten):
        s.regel(daten)
        return antwort

    s.bei["/lauf"] = lauf
    assert s.auftrag() == FERTIG
    assert s.wege().count("POST /lauf") == 1 and "POST /stopp" not in s.wege()


@pytest.mark.parametrize("fremd", [None, ANDERER_LAUF], ids=["keiner", "fremd"])
@pytest.mark.parametrize("antwort", VERLOREN, ids=repr)
def test_kam_der_start_nicht_an_wird_seine_kennung_gesperrt(s, antwort, fremd):
    s.bei["/lauf"], s.lauf, s.dauer = antwort, fremd, 1000
    assert s.auftrag() == ende("zweiter_abgebrochen")
    assert s.wege() == ["POST /lauf", "GET /stand", "POST /stopp"]
    assert s.gesperrt == {s.rufe[0][1]["id"]}               # käme er jetzt noch an, begänne nichts


@pytest.mark.parametrize("antwort", [(503, {"ok": False, "grund": "reagiert_nicht"}), TimeoutError()], ids=repr)
def test_laesst_sich_die_kennung_nicht_sperren_kehrt_der_auftrag_nicht_zurueck(s, antwort):
    s.bei["/lauf"], s.bei["/stopp"] = TimeoutError(), antwort
    with pytest.raises(StarterFehler) as fehler:
        s.auftrag()
    assert fehler.value.grund == "zweiter_abgebrochen"


def test_nach_verlorenem_start_zaehlt_erst_eine_antwort(s):
    """Der Starter ist kurz weg und kennt den Lauf danach doch."""
    def stand(_):
        return TimeoutError() if s.jetzt < 5 else ("regel",)

    def lauf(daten):
        s.regel(daten)
        return TimeoutError()

    s.bei |= {"/lauf": lauf, "/stand": stand}
    assert s.auftrag() == FERTIG and "POST /stopp" not in s.wege()


# --- Ausfall und Neustart des Starters ----------------------------------------------------------


@pytest.mark.parametrize("ausfall", KEINE_ANTWORT, ids=lambda w: repr(w)[:60])
def test_ein_ausfall_von_fuenf_sekunden_aendert_nichts(s, ausfall):
    s.dauer = 12
    s.bei["/stand"] = lambda _: ausfall if 3 <= s.jetzt < 8 else ("regel",)
    assert s.auftrag() == FERTIG


@pytest.mark.parametrize("ausfall", [*KEINE_ANTWORT, ConnectionRefusedError()], ids=lambda w: repr(w)[:60])
def test_ein_ausfall_von_einundzwanzig_sekunden_wirft(s, ausfall):
    s.dauer = 100
    s.bei["/stand"] = lambda _: ausfall if 3 <= s.jetzt < 24 else ("regel",)
    with pytest.raises(StarterFehler) as fehler:
        s.auftrag()
    assert fehler.value.grund == "zweiter_abgebrochen" and s.jetzt == 22      # zuletzt geantwortet bei 2


def test_mehrere_kurze_ausfaelle_zaehlen_nicht_zusammen(s):
    s.dauer = 100
    s.bei["/stand"] = lambda _: TimeoutError() if s.jetzt % 15 else ("regel",)
    assert s.auftrag() == FERTIG


@pytest.mark.parametrize("danach", [None, ANDERER_LAUF], ids=["keiner", "fremd"])
def test_neu_gestartet_kennt_der_starter_den_lauf_nicht_mehr(s, danach):
    def stand(_):
        if s.jetzt >= 2:
            s.lauf = danach
        return ("regel",)

    s.bei["/stand"] = stand
    s.dauer = 100
    assert s.auftrag() == ende("zweiter_abgebrochen") and "POST /stopp" not in s.wege()


def test_im_ausfall_gibt_es_kein_lebenszeichen(s):
    s.dauer = 40
    s.bei["/stand"] = lambda _: TimeoutError() if 14 <= s.jetzt < 25 else ("regel",)
    s.auftrag()
    assert s.gemeldet == ["läuft seit 25 s", "läuft seit 30 s"]


# --- stopp ----------------------------------------------------------------------------------


def test_stopp_ist_gut_bei_200_und_wenn_der_starter_weg_ist(s):
    s.anschluss.stopp()
    s.bei["/stopp"] = ConnectionRefusedError()
    s.anschluss.stopp()
    assert s.wege() == ["POST /stopp"] * 2 and s.fristen["/stopp"] > 4         # so lange wartet der Starter selbst


@pytest.mark.parametrize("antwort", [
    (503, {"ok": False, "grund": "reagiert_nicht"}), (403, {"ok": False, "grund": "zweiter_schluessel"}),
    (400, {"ok": False, "grund": "zweiter_aufruf_falsch"}), (404, {}), (500, b""), (302, b""), (200, b""),
    (200, {"ok": False}), (200, {"ok": 1}), TimeoutError(), ConnectionResetError(), OSError()], ids=repr)
def test_jede_andere_antwort_auf_den_stopp_wirft(s, antwort):
    s.bei["/stopp"] = antwort
    with pytest.raises(StarterFehler):
        s.anschluss.stopp()


def test_ein_stopp_vor_dem_auftrag_sperrt_ihn(s):
    s.anschluss.stopp()
    assert s.auftrag() == ende("gestoppt", "abgebrochen") and s.wege() == ["POST /stopp"]
    [kennung] = s.gesperrt
    assert re.fullmatch("[0-9a-f]{32}", kennung)


def test_ein_halt_vor_dem_auftrag_startet_nichts(s):
    halt = threading.Event()
    halt.set()
    assert s.auftrag(halt=halt) == ende("gestoppt", "abgebrochen") and s.rufe == []


def test_ein_stopp_haelt_den_eigenen_lauf_an(s):
    s.dauer = 100
    echt = s.schlafen

    def schlafen(sekunden):
        echt(sekunden)
        if s.jetzt == 5:
            s.anschluss.stopp()

    s.anschluss._schlafen = schlafen
    assert s.auftrag() == {**FERTIG, "zustand": "abgebrochen", "grund": "gestoppt"}
    assert {d["id"] for _, d in s.rufe if d} == s.gesperrt and s.jetzt == 5


@pytest.mark.parametrize("stopp", [ConnectionRefusedError(), (200, {"ok": True})], ids=repr)
def test_nach_gelungenem_stopp_wartet_niemand_zwanzig_sekunden_auf_einen_toten_starter(s, stopp):
    s.dauer = 100
    s.bei["/stopp"] = stopp
    s.bei["/stand"] = lambda _: ConnectionRefusedError() if s.jetzt >= 3 else ("regel",)
    echt = s.schlafen

    def schlafen(sekunden):
        echt(sekunden)
        if s.jetzt == 3:
            s.anschluss.stopp()

    s.anschluss._schlafen = schlafen
    with pytest.raises(StarterFehler):
        s.auftrag()
    assert s.jetzt == 3


def test_ein_gelungener_stopp_weckt_den_wartenden_auftrag(monkeypatch):
    """Mit der wirklichen Pause: Sonst ginge die Frist des Haltens für das Warten drauf."""
    monkeypatch.setattr(modul, "TAKT_S", 30)
    s = Nachbau(dauer=1000)
    s.anschluss = StarterAnschluss(("127.0.0.1", 1), schluessel=lambda: SCHLUESSEL, senden=s.senden,
                                   wanduhr=lambda: JETZT)
    antworten = []
    faden = threading.Thread(target=lambda: antworten.append(s.auftrag()), daemon=True)
    faden.start()
    bis(lambda: "GET /stand" in s.wege())
    s.anschluss.stopp()
    faden.join(5)
    assert [a["grund"] for a in antworten] == ["gestoppt"]


def test_widerspricht_der_starter_dem_stopp_wird_weiter_gewartet_ohne_zu_kreiseln(monkeypatch):
    """``stopp`` wurde abgewiesen, der Starter lebt aber doch: Der Auftrag bleibt und fragt nicht pausenlos."""
    monkeypatch.setattr(modul, "TAKT_S", 0.05)
    s = Nachbau(dauer=1000)
    s.anschluss = StarterAnschluss(("127.0.0.1", 1), schluessel=lambda: SCHLUESSEL, senden=s.senden,
                                   wanduhr=lambda: JETZT)
    s.bei["/stopp"] = ConnectionRefusedError()
    faden = threading.Thread(target=s.auftrag, daemon=True)
    faden.start()
    bis(lambda: "GET /stand" in s.wege())
    s.anschluss.stopp()
    vorher = len(s.rufe)
    time.sleep(0.5)
    assert faden.is_alive() and len(s.rufe) - vorher <= 14
    s.dauer = 0
    faden.join(5)
    assert not faden.is_alive()


# --- Der wirkliche HTTP-Weg -----------------------------------------------------------------


@pytest.fixture
def anschluss_an():
    """Ein Server dieses Tests, der auf jede Anfrage tut, was der Test will."""
    offen, schluss = [], threading.Event()

    def bauen(antworten):
        horcher = socket.create_server(("127.0.0.1", 0))
        offen.append(horcher)
        anfragen = []

        def bedienen():
            while True:
                try:
                    verbindung, _ = horcher.accept()
                except OSError:
                    return
                with verbindung:
                    verbindung.settimeout(5)
                    try:
                        anfragen.append(verbindung.recv(65536))
                        antworten(verbindung, schluss)
                    except OSError:
                        pass

        threading.Thread(target=bedienen, name="test-server", daemon=True).start()
        port = horcher.getsockname()[1]
        return StarterAnschluss(("127.0.0.1", port), schluessel=lambda: SCHLUESSEL), anfragen, port

    yield bauen
    schluss.set()
    for horcher in offen:
        horcher.close()


def troepfeln(kopf):
    def antworten(verbindung, schluss):
        verbindung.sendall(kopf)
        while not schluss.wait(0.02):
            verbindung.sendall(b" ")
    return antworten


@pytest.mark.parametrize("antworten", [
    lambda verbindung, schluss: schluss.wait(10),
    troepfeln(b"HTTP/1.0 200 OK\r\nConnection: close\r\n\r\n"),
    troepfeln(b"HTTP/1.1 200 OK\r\nContent-Length: 60000\r\n\r\n"),
    troepfeln(b"HTTP/1.1 200 OK\r\nX-Lang: "),
], ids=["stumm", "Koerper", "Koerper mit Laenge", "Kopf"])
def test_bereit_haengt_an_keiner_antwort(anschluss_an, monkeypatch, antworten):
    monkeypatch.setattr(modul, "BEREIT_S", 0.3)
    anschluss, _, _ = anschluss_an(antworten)
    beginn = time.monotonic()
    assert anschluss.bereit() == "zweiter_nicht_erreichbar"
    assert time.monotonic() - beginn < 2
    bis(lambda: not [f for f in threading.enumerate() if f.name == "desktop-starter-ruf"])     # keiner bleibt hängen


# --- Mehrere Adressen ------------------------------------------------------------------------

ZIEL = ("host.docker.internal", 8183)
ABGEWIESEN, STUMM = ConnectionRefusedError(errno.ECONNREFUSED, "x"), "stumm"
UNERREICHBAR = OSError(errno.ENETUNREACH, "x")


@pytest.fixture
def adressen(monkeypatch):
    """Hinter ``ZIEL`` stehen Adressen, deren Verbinden tut, was der Test sagt: ein Fehler, ``STUMM`` bis zum Ablauf
    der eigenen Frist, eine Funktion oder eine wirkliche Adresse dieses Tests."""
    plan, versucht, echt, aufloesen = [], [], socket.socket, socket.getaddrinfo

    class Leitung(echt):
        def connect(self, adresse):
            if not str(adresse[0]).startswith("192.0.2."):
                return super().connect(adresse)
            nummer = int(adresse[0].rpartition(".")[2])
            versucht.append(nummer)
            was = plan[nummer]
            if was is STUMM:
                time.sleep(self.gettimeout())
                raise TimeoutError("timed out")
            if isinstance(was, Exception):
                raise was
            return super().connect(was() if callable(was) else was)

    def getaddrinfo(host, port, *rest, **mehr):
        if host != ZIEL[0]:
            return aufloesen(host, port, *rest, **mehr)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (f"192.0.2.{n}", port)) for n in range(len(plan))]

    monkeypatch.setattr(socket, "socket", Leitung)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)

    def setzen(*neu):
        plan[:] = neu
        return versucht

    return setzen


def an(ziel=ZIEL):
    return StarterAnschluss(ziel, schluessel=lambda: SCHLUESSEL)


@pytest.mark.parametrize("plan", [
    [ABGEWIESEN, UNERREICHBAR],                             # so gemessen im Container ohne IPv6
    [UNERREICHBAR, ABGEWIESEN], [ABGEWIESEN], [ABGEWIESEN, ABGEWIESEN], [UNERREICHBAR, ABGEWIESEN, UNERREICHBAR],
    *[[ABGEWIESEN, OSError(nummer, "x")] for nummer in (
        errno.ENETUNREACH, errno.EHOSTUNREACH, errno.EADDRNOTAVAIL, errno.EAFNOSUPPORT, 10051, 10065, 10049, 10047)],
], ids=repr)
def test_ein_toter_starter_ist_an_jeder_reihenfolge_der_adressen_zu_erkennen(adressen, plan):
    versucht = adressen(*plan)
    an().stopp()
    assert versucht == list(range(len(plan)))
    assert an().auftrag(AUFTRAG, print, threading.Event()) == ende("zweiter_nicht_erreichbar")


@pytest.mark.parametrize("plan", [
    [], [UNERREICHBAR], [UNERREICHBAR, UNERREICHBAR], [TimeoutError()], [ABGEWIESEN, TimeoutError()],
    [TimeoutError(), ABGEWIESEN], [ABGEWIESEN, OSError(errno.EACCES, "x")], [ConnectionResetError(), ABGEWIESEN],
    [ABGEWIESEN, socket.gaierror(11001, "x")]], ids=repr)
def test_sonst_gilt_der_starter_nie_als_weg(adressen, plan):
    adressen(*plan)
    with pytest.raises(StarterFehler):
        an().stopp()
    with pytest.raises(OSError) as fehler:
        modul._senden(ZIEL, "GET", "/stand", b"", {}, 1.0)
    assert not isinstance(fehler.value, ConnectionRefusedError)


def test_eine_gescheiterte_namensaufloesung_heisst_nicht_weg(monkeypatch):
    def getaddrinfo(*_, **__):
        raise socket.gaierror(11001, "x")

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    with pytest.raises(StarterFehler):
        an().stopp()


@pytest.mark.parametrize("zuerst", [[UNERREICHBAR], [ABGEWIESEN], [STUMM]], ids=repr)
def test_die_naechste_adresse_kommt_noch_dran(adressen, anschluss_an, monkeypatch, zuerst):
    """Auch nach einer, die nie antwortet: Jede bekommt ihren Teil der Frist, zusammen bleibt es bei der einen."""
    monkeypatch.setattr(modul, "BEREIT_S", 1.0)
    inhalt = b'{"ok": true, "grund": null, "lauf": null}'
    _, anfragen, port = anschluss_an(lambda verbindung, schluss: verbindung.sendall(
        b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(inhalt) + inhalt))
    versucht = adressen(*zuerst, ("127.0.0.1", port))
    beginn = time.monotonic()
    assert an().bereit() is None
    assert time.monotonic() - beginn < 1.0 and versucht == [0, 1] and len(anfragen) == 1


def test_die_frist_gilt_fuer_alle_adressen_zusammen(adressen, monkeypatch):
    monkeypatch.setattr(modul, "BEREIT_S", 0.4)
    versucht = adressen(*[STUMM] * 4)
    beginn = time.monotonic()
    assert an().bereit() == "zweiter_nicht_erreichbar"
    assert time.monotonic() - beginn < 1.5
    bis(lambda: not [f for f in threading.enumerate() if f.name == "desktop-starter-ruf"])
    assert 3 <= len(versucht) <= 4


@pytest.mark.parametrize("wo", ["sendall", "recv_into"])
def test_ein_fehler_nach_dem_verbinden_heisst_nie_es_kam_nichts_an(adressen, anschluss_an, monkeypatch, wo):
    _, _, port = anschluss_an(lambda verbindung, schluss: None)
    adressen(ABGEWIESEN, ("127.0.0.1", port))
    klasse = socket.socket
    echt = getattr(klasse, wo)
    ruf = "desktop-starter-ruf"

    def scheitern(leitung, *args, **kwargs):
        if threading.current_thread().name == ruf:
            raise ConnectionRefusedError(errno.ECONNREFUSED, "x")
        return echt(leitung, *args, **kwargs)

    monkeypatch.setattr(klasse, wo, scheitern, raising=False)
    with pytest.raises(OSError) as fehler:
        modul._senden(ZIEL, "POST", "/lauf", b"{}", {}, 2.0)
    assert not isinstance(fehler.value, ConnectionRefusedError)
    with pytest.raises(StarterFehler):
        an().stopp()


def test_reisst_die_verbindung_ab_wirft_der_stopp(anschluss_an):
    anschluss, anfragen, _ = anschluss_an(lambda verbindung, schluss: None)
    with pytest.raises(StarterFehler):
        anschluss.stopp()
    assert len(anfragen) == 1


@pytest.mark.parametrize("wo", ["Namensaufloesung", "Verbinden"])
def test_was_aufgegeben_ist_geht_nicht_doch_noch_hinaus(adressen, anschluss_an, monkeypatch, wo):
    _, anfragen, port = anschluss_an(lambda verbindung, schluss: None)
    frei = threading.Event()

    def spaet(*_, **__):
        frei.wait(10)
        return ("127.0.0.1", port) if wo == "Verbinden" else [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))]

    adressen(spaet)
    if wo != "Verbinden":
        monkeypatch.setattr(socket, "getaddrinfo", spaet)
    monkeypatch.setattr(modul, "BEREIT_S", 0.1)
    beginn = time.monotonic()
    try:
        assert an().bereit() == "zweiter_nicht_erreichbar" and time.monotonic() - beginn < 2
        time.sleep(0.05)                                    # ``join`` kehrt mitunter kurz vor der Frist zurück
    finally:
        frei.set()
    bis(lambda: not [f for f in threading.enumerate() if f.name == "desktop-starter-ruf"])
    time.sleep(0.05)
    assert [a for a in anfragen if a] == []
    assert wo == "Verbinden" or anfragen == []          # nach der Frist wird nicht einmal mehr verbunden


# --- Fremder Text in Fehlern -------------------------------------------------------------------


def alles_von(fehler):
    """Der Fehler samt allem, was an ihm hängt."""
    gesehen = []
    while fehler is not None and fehler not in gesehen:
        gesehen.append(fehler)
        assert fehler.__cause__ is None or fehler.__cause__ is fehler.__context__
        fehler = fehler.__context__
    return " ".join(f"{einer!r} {einer.args}" for einer in gesehen)


def test_eine_fremde_statuszeile_steht_in_keinem_fehler(anschluss_an):
    anschluss, _, _ = anschluss_an(lambda verbindung, schluss: verbindung.sendall(b"Fremder Satz ohne Status\r\n\r\n"))
    with pytest.raises(StarterFehler) as fehler:
        anschluss.stopp()
    assert "Fremd" not in alles_von(fehler.value)


def test_auch_beim_sperren_eines_verlorenen_starts_nicht(s):
    s.bei["/lauf"] = TimeoutError()
    s.bei["/stopp"] = http.client.BadStatusLine("Fremder Satz")
    with pytest.raises(StarterFehler) as fehler:
        s.auftrag()
    assert "Fremd" not in alles_von(fehler.value) and fehler.value.grund == "zweiter_abgebrochen"


def test_kein_proxy_keine_weiterleitung_und_der_richtige_host(anschluss_an, monkeypatch):
    for name in ("HTTP_PROXY", "http_proxy", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://127.0.0.1:1")
    _, dort, zielport = anschluss_an(lambda verbindung, schluss: None)
    weiter = f"HTTP/1.1 302 Found\r\nLocation: http://127.0.0.1:{zielport}/stand\r\nContent-Length: 0\r\n\r\n"
    anschluss, hier, port = anschluss_an(lambda verbindung, schluss: verbindung.sendall(weiter.encode()))
    assert anschluss.bereit() == "zweiter_nicht_erreichbar"
    [anfrage] = hier
    assert anfrage.startswith(b"GET /stand HTTP/1.1\r\n") and f"\r\nHost: 127.0.0.1:{port}\r\n".encode() in anfrage
    assert dort == []


def test_eine_riesige_antwort_wird_nicht_gelesen(anschluss_an):
    def antworten(verbindung, schluss):
        verbindung.sendall(b"HTTP/1.0 200 OK\r\n\r\n" + b" " * 70_000 + b'{"ok": true, "grund": null, "lauf": null}')

    assert anschluss_an(antworten)[0].bereit() == "zweiter_nicht_erreichbar"


# --- In der Fahrt ---------------------------------------------------------------------------


def offenes_buch(name, argumente):
    return {"id": argumente["task_id"], "zustand": "laeuft", "trocken": False, "not_aus": False}


@pytest.fixture
def kurz(monkeypatch):
    monkeypatch.setattr(desktop_ausfuehrer, "ordner", lambda: None)
    monkeypatch.setattr(desktop_ausfuehrer, "TAKT_S", 0.01)
    monkeypatch.setattr(desktop_ausfuehrer, "NACHWACHT_S", 0.02)
    monkeypatch.setattr(desktop_ausfuehrer, "HALT_WARTET_S", 10.0)
    monkeypatch.setattr(modul, "TAKT_S", 0.01)
    yield
    bis(lambda: not haengt())


def fahren(s, monkeypatch, spur=None):
    monkeypatch.setattr(desktop_ausfuehrer, "_erreichbar", lambda ziel, zeit_s: True)
    zweiter = ZweiterAusfuehrer("http://127.0.0.1:8183", verbindung=s.anschluss)
    return fremd_fahren(zweiter)(KENNUNG, AUFTRAG, werkzeug=offenes_buch, spur=spur)


def test_antwortet_der_starter_nicht_mehr_endet_die_fahrt_ohne_schritte(s, kurz, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    spur = []
    s.dauer = 500
    s.bei["/stand"] = lambda _: ConnectionRefusedError() if s.jetzt > 40 else ("regel",)
    ergebnis = fahren(s, monkeypatch, spur.append)
    assert (ergebnis["zustand"], ergebnis["grund"], ergebnis["aufrufe"]) == ("fehlgeschlagen", "zweiter_abgebrochen", 0)
    assert len(spur) == 2 and s.wege()[-1] == "POST /stopp" and not haengt()
    assert einzelbericht(eintrag_aus_abschluss(ergebnis)).endswith(
        "Der zweite Ausführer brach unerwartet ab. (zweiter Ausführer, 0 Schritte)")
    assert "vertraulich" not in caplog.text and SCHLUESSEL not in caplog.text


def test_laesst_er_sich_auch_nicht_anhalten_bleibt_der_platz_belegt(s, kurz, monkeypatch):
    geht = threading.Event()
    s.dauer = 500
    s.bei["/stand"] = lambda _: TimeoutError() if s.jetzt > 2 else ("regel",)
    s.bei["/stopp"] = lambda _: ("regel",) if geht.is_set() else TimeoutError()
    try:
        assert fahren(s, monkeypatch)["grund"] == "reagiert_nicht" and haengt()
    finally:
        geht.set()


def test_ohne_ziel_app_steht_der_grund_im_abschluss(s, kurz, monkeypatch):
    monkeypatch.setattr(modul, "ziel_app", lambda text: None)
    ergebnis = fahren(s, monkeypatch)
    assert (ergebnis["grund"], ergebnis["aufrufe"]) == ("keine_ziel_app", 0) and "POST /lauf" not in s.wege()


# --- fahrer ---------------------------------------------------------------------------------


@pytest.fixture
def gebaut(monkeypatch):
    alle = []

    class Merkt(ZweiterAusfuehrer):
        def __init__(self, adresse, **mehr):
            super().__init__(adresse, **mehr)
            alle.append((self, mehr))

    monkeypatch.setattr(desktop_ausfuehrer, "ZweiterAusfuehrer", Merkt)
    return alle


@pytest.mark.parametrize("adresse", ["http://127.0.0.1:8183", " http://localhost:8183/ ",
                                     "http://host.docker.internal:8183"])
def test_mit_zulaessiger_adresse_haengt_der_anschluss_daran(gebaut, adresse):
    fahrer("zweiter", {ADRESSE: adresse})
    fahrer("zweiter", {ADRESSE: adresse})
    [(zweiter, mehr), (_, anderer)] = gebaut
    assert isinstance(mehr["verbindung"], StarterAnschluss) and zweiter.nimmt_trocken is zweiter.kann_trocken is True
    assert mehr["verbindung"] is not anderer["verbindung"]   # je Auftrag eine eigene Kennung


@pytest.mark.parametrize(("adresse", "grund"), [
    (None, "zweiter_nicht_eingerichtet"), ("", "zweiter_nicht_eingerichtet"),
    ("http://192.0.2.7:8183", "zweiter_adresse_unzulaessig"), ("http://127.0.0.1:8765", "zweiter_adresse_unzulaessig")])
def test_ohne_zulaessige_adresse_gibt_es_keinen_anschluss(gebaut, adresse, grund):
    fahrer("zweiter", {} if adresse is None else {ADRESSE: adresse})
    [(zweiter, mehr)] = gebaut
    assert mehr == {} and zweiter.bereit() == grund


def test_der_schluessel_wird_bei_jedem_ruf_neu_gelesen(gebaut, tmp_path, monkeypatch):
    monkeypatch.setattr(desktop_ausfuehrer, "_erreichbar", lambda ziel, zeit_s: True)
    datei, werte = tmp_path / "schluessel", {ADRESSE: "http://127.0.0.1:8183"}
    werte[f"{SCHLUESSEL_NAME}_FILE"] = str(datei)
    fahrer("zweiter", werte)
    [(zweiter, mehr)] = gebaut
    gesehen = []

    def senden(methode, weg, koerper, koepfe, zeit_s):
        zeit = int(koepfe[KOPF].partition(".")[0])
        gesehen.append(koepfe[KOPF] == zeichen("n" * 32, methode, weg, koerper, zeit))
        return 200, b'{"ok": true, "grund": null, "lauf": null}'

    mehr["verbindung"]._senden = senden
    assert zweiter.bereit() == "zweiter_schluessel" and gesehen == []
    datei.write_text("n" * 32 + "\n", encoding="utf-8")
    assert zweiter.bereit() is None and gesehen == [True]
    datei.write_bytes(b"\xff" * 40)
    assert zweiter.bereit() == "zweiter_schluessel"


def test_das_gehirn_fuehrt_kein_modul_des_starters_ein():
    for datei in (modul.__file__, desktop_zielapp.__file__, desktop_ausfuehrer.__file__):
        for knoten in ast.walk(ast.parse(Path(datei).read_text(encoding="utf-8"))):
            namen = [knoten.module or ""] if isinstance(knoten, ast.ImportFrom) else (
                [a.name for a in knoten.names] if isinstance(knoten, ast.Import) else [])
            assert not [n for n in namen if n.startswith("spaces")]


# --- Gegen den wirklichen Dienst ------------------------------------------------------------


class Programm:
    """Steht für das fremde Programm; endet, wenn der Test es will oder der Starter es beendet."""

    def __init__(self, befehl, umgebung, ordner, *, gehirn_port) -> None:
        self.befehl, self.wert, self.beendet = befehl, None, False

    def laeuft(self):
        return self.wert is None

    def endwert(self):
        return self.wert

    def beenden(self):
        self.beendet = True
        self.wert = 1067 if self.wert is None else self.wert

    def aufgeraeumt(self, frist_s):
        return self.wert is not None

    def merkmale(self):
        return Merkmale(schritte=3, gesagt="Steht da.")


class Echt:
    def __init__(self, wurzel) -> None:
        exe = wurzel / "bin" / "freefall-windows.exe"
        for datei in (exe, wurzel / "brain" / "python" / "python.exe"):
            datei.parent.mkdir(parents=True)
            datei.write_bytes(b"")
        self.programme: list[Programm] = []
        e = Einstellungen(port=0, gehirn_port=8184, exe=exe, abo_url="http://127.0.0.1:9/v1", modell="sonnet",
                          runden=10, schluessel=SCHLUESSEL)
        self.starter = Starter(e, programm=self._programm, vorbereiten=lambda app, *, trocken, halt: None,
                               nachsehen=lambda app: None, abo_da=lambda url: True, port_frei=lambda port: True,
                               not_aus=lambda: False)
        self.server = dienst.server_bauen(e, self.starter)
        self.port = self.server.server_address[1]
        self.faden = threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True)
        self.faden.start()

    def _programm(self, *args, **kwargs):
        self.programme.append(Programm(*args, **kwargs))
        return self.programme[-1]

    def anschluss(self, schluessel=SCHLUESSEL, **mehr):
        return StarterAnschluss(("127.0.0.1", self.port), schluessel=lambda: schluessel, **mehr)

    def schliessen(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.faden.join(5)
        self.starter.schliessen()


@pytest.fixture
def d(tmp_path, monkeypatch, kurz):
    verstoesse = []

    def verboten(name):
        def rufen(*_, **__):
            verstoesse.append(name)
            raise AssertionError(f"Echter Aufruf: {name}")
        return rufen

    monkeypatch.setattr(subprocess, "Popen", verboten("Popen"))
    monkeypatch.setattr(app_start, "starten", verboten("starten"))
    monkeypatch.setattr(blick, "sichtbare_fenster", verboten("sichtbare_fenster"))
    monkeypatch.setattr(lauf_modul, "TAKT_S", 0.01)
    einer = Echt(tmp_path / "f")
    yield einer
    einer.schliessen()
    bis(lambda: not [f for f in threading.enumerate() if f.name == "starter-lauf"])
    assert verstoesse == []


def im_faden(arbeit):
    ergebnisse: list = []

    def lauf():
        try:
            ergebnisse.append(arbeit())
        except Exception as fehler:  # noqa: BLE001 - der Test sieht nach
            ergebnisse.append(fehler)

    faden = threading.Thread(target=lauf, daemon=True)
    faden.start()
    return faden, ergebnisse


@pytest.mark.parametrize(("trocken", "modus"), [(True, "dry-run"), (False, "background")])
def test_echt_ein_lauf_von_anfang_bis_ende(d, trocken, modus):
    anschluss, text = d.anschluss(), "Editor: Größe „ß“ " + "😀" * 400
    assert anschluss.bereit() is None
    faden, ergebnisse = im_faden(lambda: anschluss.auftrag(text, print, threading.Event(), trocken=trocken))
    [programm] = bis(lambda: d.programme)
    assert d.anschluss().bereit() == "zweiter_beschaeftigt"
    assert d.anschluss().auftrag(text, print, threading.Event())["grund"] == "zweiter_beschaeftigt"
    programm.wert = 0
    faden.join(5)
    assert ergebnisse == [FERTIG] and len(d.programme) == 1
    befehl = programm.befehl
    assert (befehl[befehl.index("--text") + 1], befehl[befehl.index("--mode") + 1]) == (text, modus)
    assert befehl[befehl.index("--private") + 1] == "notepad"


def test_echt_ein_stopp_haelt_an_auch_mehrfach_in_derselben_sekunde(d):
    anschluss = d.anschluss()
    faden, ergebnisse = im_faden(lambda: anschluss.auftrag(AUFTRAG, print, threading.Event()))
    [programm] = bis(lambda: d.programme)
    for _ in range(3):
        anschluss.stopp()                                   # ein verbrauchtes Zeichen würfe hier
    faden.join(5)
    assert programm.beendet and ergebnisse[0]["zustand"] == "abgebrochen" and ergebnisse[0]["grund"] == "gestoppt"


def test_echt_ein_falscher_schluessel(d):
    anschluss = d.anschluss("ein-anderer-erfundener-schluessel-0123456789")
    assert anschluss.bereit() == "zweiter_schluessel"
    assert anschluss.auftrag(AUFTRAG, print, threading.Event()) == ende("zweiter_schluessel")
    with pytest.raises(StarterFehler):
        anschluss.stopp()
    assert d.programme == []


@pytest.mark.parametrize("kam_an", [True, False])
def test_echt_die_antwort_auf_den_start_geht_verloren(d, kam_an):
    start = []

    def senden(methode, weg, *rest):
        if weg != "/lauf":
            return modul._senden(("127.0.0.1", d.port), methode, weg, *rest)
        start.append((methode, weg, *rest))
        if kam_an:
            modul._senden(("127.0.0.1", d.port), methode, weg, *rest)
        raise TimeoutError

    anschluss = d.anschluss(senden=senden)
    faden, ergebnisse = im_faden(lambda: anschluss.auftrag(AUFTRAG, print, threading.Event()))
    if kam_an:
        bis(lambda: d.programme)[0].wert = 0
        faden.join(5)
        assert ergebnisse == [FERTIG] and len(d.programme) == 1
    else:
        faden.join(5)
        assert ergebnisse == [ende("zweiter_abgebrochen")]
        # Jetzt kommt der verspätete Start doch noch an, mit seinem damals gültigen Zeichen.
        status, antwort = modul._senden(("127.0.0.1", d.port), *start[0])
        assert (status, json.loads(antwort)["grund"]) == (409, "gestoppt") and d.programme == []


def test_echt_die_ganze_fahrt_ueber_den_schalter(d):
    werte = {ADRESSE: f"http://127.0.0.1:{d.port}", SCHLUESSEL_NAME: SCHLUESSEL}
    faden, ergebnisse = im_faden(lambda: fahrer("zweiter", werte)(KENNUNG, AUFTRAG, werkzeug=offenes_buch))
    bis(lambda: d.programme)[0].wert = 0
    faden.join(5)
    assert (ergebnisse[0]["zustand"], ergebnisse[0]["ergebnis"], ergebnisse[0]["aufrufe"]) == ("fertig", "Steht da.", 3)

    faden, ergebnisse = im_faden(lambda: fahrer("zweiter", werte)(KENNUNG, AUFTRAG, werkzeug=offenes_buch))
    programm = bis(lambda: d.programme[1:])[0]
    assert halt_setzen(KENNUNG) is True
    faden.join(5)
    [ergebnis] = ergebnisse
    assert (ergebnis["zustand"], ergebnis["grund"], ergebnis["aufrufe"]) == ("abgebrochen", "gestoppt", 3)
    assert programm.beendet and not haengt()


def test_echt_stirbt_der_starter_endet_die_fahrt_und_der_platz_wird_frei(d, monkeypatch):
    monkeypatch.setattr(modul, "STILLE_S", 0.2)
    werte = {ADRESSE: f"http://127.0.0.1:{d.port}", SCHLUESSEL_NAME: SCHLUESSEL}
    faden, ergebnisse = im_faden(lambda: fahrer("zweiter", werte)(KENNUNG, AUFTRAG, werkzeug=offenes_buch))
    bis(lambda: d.programme)
    d.schliessen()
    faden.join(20)
    bis(lambda: not haengt())
    [ergebnis] = ergebnisse
    assert (ergebnis["zustand"], ergebnis["grund"], ergebnis["aufrufe"]) == ("fehlgeschlagen", "zweiter_abgebrochen", 0)


def test_echt_stirbt_der_starter_wie_im_container_gemessen_wird_der_platz_frei(d, adressen, monkeypatch):
    """IPv4 abgewiesen, IPv6 nicht erreichbar: Der letzte Fehler allein sagt nicht, dass er weg ist."""
    monkeypatch.setattr(modul, "STILLE_S", 0.2)
    lebt = threading.Event()
    lebt.set()

    def ipv4():
        if not lebt.is_set():
            raise ConnectionRefusedError(errno.ECONNREFUSED, "x")
        return "127.0.0.1", d.port

    adressen(ipv4, UNERREICHBAR)
    werte = {ADRESSE: f"http://{ZIEL[0]}:{d.port}", SCHLUESSEL_NAME: SCHLUESSEL}
    faden, ergebnisse = im_faden(lambda: fahrer("zweiter", werte)(KENNUNG, AUFTRAG, werkzeug=offenes_buch))
    bis(lambda: d.programme)
    lebt.clear()
    try:
        faden.join(20)
        [ergebnis] = ergebnisse
        assert (ergebnis["zustand"], ergebnis["grund"]) == ("fehlgeschlagen", "zweiter_abgebrochen") and not haengt()
        assert "Der zweite Ausführer brach unerwartet ab." in einzelbericht(eintrag_aus_abschluss(ergebnis))
    finally:
        lebt.set()                                          # sonst hielte die Nachwache den Platz über den Test hinaus


# --- Ein Lauf, den ein früheres Gehirn begonnen hat -------------------------------------------


@pytest.fixture
def rest(d, monkeypatch):
    """Der Stopp eines Gehirns, das von keiner Fahrt weiß, an den echten Starter."""
    monkeypatch.setenv(ADRESSE, f"http://127.0.0.1:{d.port}")
    monkeypatch.setenv(SCHLUESSEL_NAME, SCHLUESSEL)
    return desktop_ausfuehrer.rest_anhalten


def test_ein_vergessener_lauf_wird_angehalten(d, rest):
    faden, _ = im_faden(lambda: d.anschluss().auftrag(AUFTRAG, print, threading.Event(), trocken=False))
    [programm] = bis(lambda: d.programme)
    assert rest() is True
    assert programm.beendet and d.starter.stand()["lauf"]["zustand"] == "beendet"
    assert rest() is None                                   # beendet ist nichts mehr, das liefe
    faden.join(5)


def test_zwei_stopps_zugleich_stoeren_sich_nicht(d, rest):
    """In derselben Sekunde trügen beide dasselbe Zeichen, und das gilt nur einmal."""
    faden, _ = im_faden(lambda: d.anschluss().auftrag(AUFTRAG, print, threading.Event()))
    bis(lambda: d.programme)
    beide = [im_faden(rest) for _ in range(2)]
    for einer, _ in beide:
        einer.join(10)
    assert sorted(str(e[0]) for _, e in beide) == ["None", "True"]
    faden.join(5)


def test_ohne_lauf_gibt_es_nichts_anzuhalten(rest):
    assert rest() is None


def test_nimmt_der_starter_den_schluessel_nicht_ist_nichts_bestaetigt(d, rest, monkeypatch):
    monkeypatch.setenv(SCHLUESSEL_NAME, "ein-anderer-erfundener-schluessel-0123456789")
    assert rest() is False


def test_bestaetigt_der_starter_das_anhalten_nicht_ist_es_offen(d, rest, monkeypatch):
    faden, _ = im_faden(lambda: d.anschluss().auftrag(AUFTRAG, print, threading.Event()))
    bis(lambda: d.programme)
    monkeypatch.setattr(d.starter, "stoppen", lambda kennung: False)
    assert rest() is False
    monkeypatch.undo()
    d.starter.schliessen()
    faden.join(5)


@pytest.mark.parametrize("adresse", [None, "", "http://192.0.2.1:8183", "http://127.0.0.1:8765"])
def test_ohne_zulaessige_adresse_wird_niemand_gefragt(monkeypatch, adresse):
    if adresse is None:
        monkeypatch.delenv(ADRESSE, raising=False)
    else:
        monkeypatch.setenv(ADRESSE, adresse)
    monkeypatch.setattr(socket, "socket", None)             # jeder Versuch würfe
    assert desktop_ausfuehrer.rest_anhalten() is None


def test_laeuft_kein_starter_dauert_der_stopp_nicht_laenger(monkeypatch):
    """Unter Windows weist ein Port ohne Dienst erst nach 2 s ab."""
    with socket.socket() as einer:
        einer.bind(("127.0.0.1", 0))
        port = einer.getsockname()[1]
    monkeypatch.setenv(ADRESSE, f"http://127.0.0.1:{port}")
    monkeypatch.setenv(SCHLUESSEL_NAME, SCHLUESSEL)
    beginn = time.monotonic()
    assert desktop_ausfuehrer.rest_anhalten() is None
    assert time.monotonic() - beginn < 0.5


def test_auch_wer_erst_beim_rufen_abweist_ist_weg():
    def senden(*_):
        raise ConnectionRefusedError

    assert StarterAnschluss(ZIEL, schluessel=lambda: SCHLUESSEL, senden=senden).rest_anhalten() is None


@pytest.mark.parametrize("antwort", [
    (200, b"{}"), (200, b'{"ok": true, "lauf": 7}'), (404, b'{"ok": false, "grund": "unbekannt"}'), (500, b""),
    TimeoutError()])
def test_eine_unlesbare_antwort_ist_kein_nein(antwort):
    def senden(*_):
        if isinstance(antwort, Exception):
            raise antwort
        return antwort

    assert StarterAnschluss(ZIEL, schluessel=lambda: SCHLUESSEL, senden=senden).rest_anhalten() is False


def test_die_leitstelle_im_betrieb_fragt_den_starter(monkeypatch):
    monkeypatch.setattr(desktop_leitstelle, "_EINZIGE", None)
    assert desktop_leitstelle.leitstelle()._rest_anhalten is desktop_ausfuehrer.rest_anhalten
