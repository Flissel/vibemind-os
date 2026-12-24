"""Der eine Lauf des Starters: Bereitschaft, Ablauf, Wächter und Stopp. Alles Eingesetzte ist eine Attrappe."""

from __future__ import annotations

import http.server
import logging
import socket
import subprocess
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import pytest

from spaces.desktop import app_start, blick
from spaces.desktop.starter import lauf as lauf_modul
from spaces.desktop.starter.auswertung import Merkmale
from spaces.desktop.starter.einstellungen import Einstellungen
from spaces.desktop.starter.lauf import ABSTAND_S, LEBENSZEICHEN_S, MINDESTENS_S, STARTZEIT_S, Starter, abo_da

A, B = "a" * 32, "b" * 32
AUFTRAG = "Schreibe den vertraulichen Satz"
GEDULD_S = 10.0


@pytest.fixture(autouse=True)
def schranke(monkeypatch):
    """Kein Test startet ein Programm oder liest Fenster. Der Verstoß zählt auch, wenn der Lauf ihn schluckt."""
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
    yield
    assert verstoesse == []


def _bis(bedingung, was: str):
    ende = time.monotonic() + GEDULD_S
    while not (wert := bedingung()):
        assert time.monotonic() < ende, f"nicht eingetreten: {was}"
        time.sleep(0.002)
    return wert


class Attrappe:
    """Steht für ``prozess.Programm``. Läuft, bis der Test es enden lässt oder der Starter es beendet."""

    def __init__(self, buehne: "Buehne", befehl, umgebung, ordner, gehirn_port) -> None:
        self.befehl, self.umgebung, self.ordner, self.gehirn_port = befehl, umgebung, ordner, gehirn_port
        self.ordner_war_leer = ordner.is_dir() and not any(ordner.iterdir())
        self._buehne = buehne
        self._endwert: int | None = None
        self.beendet = False

    def enden(self, endwert: int = 0) -> None:
        self._endwert = endwert

    def laeuft(self) -> bool:
        return self._endwert is None

    def endwert(self) -> int | None:
        return self._endwert

    def beenden(self) -> None:
        self.beendet = True
        if self._endwert is None:
            self._endwert = 1067

    def aufgeraeumt(self, frist_s: float) -> bool:
        return self._endwert is not None and not self._buehne.rest

    def merkmale(self) -> Merkmale:
        return self._buehne.merkmale

    def argument(self, name: str) -> str:
        return self.befehl[self.befehl.index(name) + 1]


class Buehne:
    """Ein Starter, dessen Umgebung der Test stellt."""

    def __init__(self, wurzel: Path) -> None:
        exe = wurzel / "bin" / "freefall-windows.exe"
        for datei in (exe, wurzel / "brain" / "python" / "python.exe"):
            datei.parent.mkdir(parents=True)
            datei.write_bytes(b"")
        self.jetzt = 1000.0
        self.merkmale = Merkmale()
        self.rest = False                            # läuft noch ein Rest, oder hält jemand die Ausgabe?
        self.not_aus = lambda: False
        self.abo = lambda: True
        self.port = lambda: True
        self.vorbereitung = lambda halt: None
        self.letzter_blick = lambda app: None
        self.beim_start = lambda: None
        self.port_fragen = 0
        self.vorbereitet: list[tuple[str, bool]] = []
        self.programme: list[Attrappe] = []
        self.e = Einstellungen(port=8183, gehirn_port=8184, exe=exe, abo_url="http://127.0.0.1:9/v1", modell="sonnet",
                               runden=10, schluessel="")
        self.starter = self.bauen(self.e)

    def bauen(self, e: Einstellungen) -> Starter:
        return Starter(e, programm=self._programm, vorbereiten=self._vorbereiten,
                       nachsehen=lambda app: self.letzter_blick(app), abo_da=lambda url: self.abo(),
                       port_frei=self._port_frei, not_aus=lambda: self.not_aus(), uhr=lambda: self.jetzt)

    def _port_frei(self, port: int) -> bool:
        assert port == 8184
        self.port_fragen += 1
        return self.port()

    def _vorbereiten(self, schluessel, *, trocken, halt):
        self.vorbereitet.append((schluessel, trocken))
        return self.vorbereitung(halt)

    def _programm(self, befehl, umgebung, ordner, *, gehirn_port):
        self.beim_start()
        self.programme.append(Attrappe(self, befehl, umgebung, ordner, gehirn_port))
        return self.programme[-1]

    def beginnen(self, kennung=A, auftrag=AUFTRAG, app="editor", trocken=False, grenze_s=480):
        return self.starter.beginnen(kennung, auftrag, app, trocken=trocken, grenze_s=grenze_s)

    def zustand(self) -> str | None:
        """Ohne ``stand()``: Das wäre ein Lebenszeichen."""
        return self.starter._lauf.zustand if self.starter._lauf else None

    def laufen(self, kennung=A, **angaben) -> Attrappe:
        assert self.beginnen(kennung, **angaben) is None
        _bis(lambda: self.zustand() == "laeuft", "Der Lauf läuft")
        return self.programme[-1]

    def ergebnis(self) -> dict:
        _bis(lambda: self.zustand() == "beendet", "Der Lauf ist beendet")
        return self.starter.stand()["lauf"]["ergebnis"]

    def grund(self) -> tuple[str, str]:
        e = self.ergebnis()
        return e["zustand"], e["grund"]


@pytest.fixture
def buehne(tmp_path):
    b = Buehne(tmp_path / "f")
    try:
        yield b
    finally:
        b.rest = False
        b.starter.schliessen()
        _bis(lambda: not [f for f in threading.enumerate() if f.name == "starter-lauf"], "Kein Faden bleibt übrig")


# --- Bereitschaft ---------------------------------------------------------------------------------------------------


def test_bereit(buehne):
    assert buehne.starter.bereit() is None
    assert buehne.starter.stand() == {"grund": None, "lauf": None}


def test_bereit_nennt_das_erste_hindernis(buehne):
    """Alle Hindernisse zugleich; eines nach dem anderen fällt weg."""
    e = buehne.e
    rest = {"port": e.port, "gehirn_port": e.gehirn_port, "modell": e.modell, "runden": e.runden, "schluessel": ""}
    buehne.port = buehne.abo = lambda: False
    allein = e.exe.parent.parent / "allein" / "bin" / "freefall-windows.exe"
    allein.parent.mkdir(parents=True)
    allein.write_bytes(b"")
    assert buehne.bauen(Einstellungen(exe=None, abo_url="", **rest)).bereit() == "zweiter_nicht_eingerichtet"
    assert buehne.bauen(Einstellungen(exe=allein, abo_url="", **rest)).bereit() == "zweiter_unvollstaendig"
    assert buehne.bauen(Einstellungen(exe=e.exe, abo_url="", **rest)).bereit() == "zweiter_nicht_eingerichtet"
    assert buehne.port_fragen == 0
    assert buehne.starter.bereit() == "zweiter_port_belegt"
    buehne.port = lambda: True
    assert buehne.starter.bereit() == "zweiter_abo_nicht_erreichbar"


@pytest.mark.parametrize("was, grund", [("port", "zweiter_port_belegt"), ("abo", "zweiter_abo_nicht_erreichbar")])
def test_wer_nicht_bereit_ist_beginnt_nicht(buehne, was, grund):
    setattr(buehne, was, lambda: False)
    assert buehne.beginnen() == grund
    assert buehne.zustand() is None and buehne.vorbereitet == []


def test_waehrend_eines_laufs_fragt_niemand_nach_dem_port(buehne):
    """Die Frage belegt ihn kurz: Das fremde Gehirn wiche auf einen anderen aus."""
    tor = threading.Event()
    buehne.vorbereitung = lambda halt: None if tor.wait(GEDULD_S) else "zu spät"
    assert buehne.beginnen() is None
    _bis(lambda: buehne.vorbereitet, "Vorbereitung läuft")
    for zustand in ("startet", "laeuft", "haelt_an"):
        _bis(lambda: buehne.zustand() == zustand, zustand)
        vorher = buehne.port_fragen
        assert buehne.starter.stand()["grund"] == buehne.starter.bereit() == "zweiter_beschaeftigt"
        assert buehne.port_fragen == vorher
        if zustand == "startet":
            tor.set()
        elif zustand == "laeuft":
            buehne.rest = True
            buehne.programme[0].enden()
    assert buehne.port_fragen == 2                   # einmal vor der Zusage, einmal vor dem Programm


def test_waehrend_eines_laufs_kehrt_bereit_sofort_zurueck(buehne, monkeypatch):
    """Auch die Installation wird dann nicht angesehen: Sie kann auf einem trägen Laufwerk liegen."""
    buehne.laufen()
    monkeypatch.setattr(lauf_modul, "installation", lambda exe: "zweiter_nicht_eingerichtet")
    assert buehne.starter.bereit() == "zweiter_beschaeftigt"


def test_zwei_fragen_nach_dem_port_stoeren_sich_nicht(buehne):
    """Zugleich gestellt hielte jede die andere für einen Halter."""
    zugleich, hoechstens = [], []

    def port():
        zugleich.append(1)
        hoechstens.append(len(zugleich))
        time.sleep(0.02)
        zugleich.pop()
        return True

    buehne.port = port
    faeden = [threading.Thread(target=buehne.starter.stand) for _ in range(5)]
    for f in faeden:
        f.start()
    for f in faeden:
        f.join(GEDULD_S)
    assert hoechstens == [1] * 5


def test_ein_lauf_beginnt_waehrend_jemand_nach_der_bereitschaft_fragt(buehne, monkeypatch):
    """Die Frage hat den Lauf noch nicht gesehen und kommt erst danach zum Port."""
    mitten, weiter = threading.Event(), threading.Event()
    echt = lauf_modul.installation

    def langsam(exe):
        if threading.current_thread().name == "frager":
            mitten.set()
            assert weiter.wait(GEDULD_S)
        return echt(exe)

    monkeypatch.setattr(lauf_modul, "installation", langsam)
    antworten: list = []
    frager = threading.Thread(target=lambda: antworten.append(buehne.starter.bereit()), name="frager")
    frager.start()
    try:
        assert mitten.wait(GEDULD_S)
        buehne.laufen()
        vorher = buehne.port_fragen
    finally:
        weiter.set()
        frager.join(GEDULD_S)
    assert antworten == ["zweiter_beschaeftigt"] and buehne.port_fragen == vorher


def test_ein_traeges_abo_haelt_weder_stand_noch_stopp_auf(buehne):
    tor, gefragt = threading.Event(), threading.Event()
    antworten: list = []

    def abo():
        gefragt.set()
        return tor.wait(GEDULD_S)

    buehne.abo = abo
    faden = threading.Thread(target=lambda: antworten.append(buehne.beginnen()))
    faden.start()
    try:
        assert gefragt.wait(GEDULD_S)
        beginn = time.monotonic()
        assert buehne.starter.stoppen(A) is True     # der Stopp überholt den Beginn
        buehne.abo = lambda: True
        assert buehne.starter.stand() == {"grund": None, "lauf": None}
        assert time.monotonic() - beginn < 1
    finally:
        tor.set()
        faden.join(GEDULD_S)
    assert antworten == ["gestoppt"] and buehne.vorbereitet == []


# --- Beginnen -------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("angaben", [
    {"kennung": "a" * 31}, {"kennung": "a" * 33}, {"kennung": "A" * 32}, {"kennung": "g" * 32}, {"kennung": A + "\n"},
    {"kennung": None}, {"auftrag": ""}, {"auftrag": "x" * 2001}, {"auftrag": " \n"}, {"auftrag": None}, {"app": None},
    {"grenze_s": 119}, {"grenze_s": 3601}, {"grenze_s": 480.0}, {"grenze_s": "480"}, {"grenze_s": True}])
def test_falscher_aufruf(buehne, angaben):
    assert buehne.beginnen(**angaben) == "zweiter_aufruf_falsch"
    assert buehne.zustand() is None


@pytest.mark.parametrize("angaben", [{"auftrag": "x"}, {"auftrag": "x" * 2000}, {"grenze_s": 120}, {"grenze_s": 3600}])
def test_gerade_noch_richtiger_aufruf(buehne, angaben):
    buehne.laufen(**angaben)


def test_ein_lauf_von_anfang_bis_ende(buehne):
    tor = threading.Event()
    buehne.vorbereitung = lambda halt: None if tor.wait(GEDULD_S) else "zu spät"
    assert buehne.beginnen() is None                 # kehrt zurück, obwohl die Vorbereitung noch wartet
    buehne.jetzt += 3.7
    assert buehne.starter.stand() == {
        "grund": "zweiter_beschaeftigt", "lauf": {"id": A, "zustand": "startet", "seit_s": 3, "ergebnis": None}}
    tor.set()
    _bis(lambda: buehne.zustand() == "laeuft", "läuft")
    p = buehne.programme[0]
    assert p.befehl[0] == str(buehne.e.exe) and p.gehirn_port == 8184
    assert [p.argument(n) for n in ("--text", "--mode", "--private")] == [AUFTRAG, "background", "notepad"]
    assert p.umgebung["FREEFALL_MAX_SECONDS"] == p.argument("--seconds") == "396"
    assert p.ordner_war_leer and p.umgebung["FREEFALL_RUNS_DIR"] == str(p.ordner)
    buehne.merkmale = Merkmale(schritte=4, gesagt="Erledigt.")
    p.enden(0)
    assert buehne.ergebnis() == {
        "zustand": "fertig", "grund": "zweiter_meldet_fertig", "ergebnis": "Erledigt.", "schritte": 4}
    assert buehne.starter.stand()["grund"] is None   # bereit, und der letzte Lauf bleibt lesbar
    assert buehne.starter.stand()["lauf"]["id"] == A
    buehne.jetzt += 60                               # die Dauer bleibt stehen
    assert buehne.starter.stand()["lauf"]["seit_s"] == 3
    assert not p.ordner.exists()
    buehne.laufen(B)
    assert buehne.starter.stand()["lauf"] == {"id": B, "zustand": "laeuft", "seit_s": 0, "ergebnis": None}


@pytest.mark.parametrize("trocken, modus", [(True, "dry-run"), (False, "background")])
def test_trockenlauf_gilt_fuer_app_und_programm(buehne, trocken, modus):
    p = buehne.laufen(app="tabellenkalkulation", trocken=trocken)
    assert buehne.vorbereitet == [("tabellenkalkulation", trocken)]
    assert (p.argument("--mode"), p.argument("--private")) == (modus, "excel")


def test_die_auswertung_entscheidet_ueber_das_ergebnis(buehne):
    buehne.merkmale = Merkmale(fehler="etwas ging schief", schritte=2)
    buehne.laufen().enden(1)
    assert buehne.ergebnis() == {
        "zustand": "fehlgeschlagen", "grund": "zweiter_gescheitert", "ergebnis": "etwas ging schief", "schritte": 2}


def test_dieselbe_kennung_startet_nie_zweimal(buehne):
    p = buehne.laufen()
    assert buehne.beginnen() is None
    p.enden()
    buehne.ergebnis()
    assert buehne.beginnen() is None                 # auch danach: Sein Ergebnis steht schon da
    assert len(buehne.programme) == len(buehne.vorbereitet) == 1


def test_ein_anderer_lauf_wird_abgelehnt(buehne):
    buehne.laufen()
    assert buehne.beginnen(B) == "zweiter_beschaeftigt"
    assert buehne.starter.stand()["lauf"]["id"] == A and len(buehne.vorbereitet) == 1


def test_gleichzeitige_auftraege_geben_genau_einen_lauf(buehne):
    alle = threading.Barrier(8)
    buehne.abo = lambda: alle.wait(GEDULD_S) >= 0    # alle sind bereit, bevor der erste beginnt
    antworten: list = []
    faeden = [threading.Thread(target=lambda k=f"{n:032x}": antworten.append(buehne.beginnen(k))) for n in range(8)]
    for f in faeden:
        f.start()
    for f in faeden:
        f.join(GEDULD_S)
    assert sorted(antworten, key=str) == [None] + ["zweiter_beschaeftigt"] * 7
    _bis(lambda: buehne.zustand() == "laeuft", "läuft")
    assert len(buehne.programme) == 1


# --- Vor dem Programm -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("grund", ["keine_ziel_app", "ziel_app_nicht_offen", "ziel_app_startet_nicht", "fenster_gesperrt"])
def test_ohne_ziel_app_startet_kein_programm(buehne, grund):
    buehne.vorbereitung = lambda halt: grund
    assert buehne.beginnen() is None
    assert buehne.ergebnis() == {"zustand": "fehlgeschlagen", "grund": grund, "ergebnis": "", "schritte": 0}
    assert buehne.programme == []


def test_der_port_wird_vor_dem_programm_noch_einmal_geprueft(buehne):
    """Der Start der App dauert bis zu 27 s."""
    def vorbereitung(halt):
        buehne.port = lambda: False

    buehne.vorbereitung = vorbereitung
    assert buehne.beginnen() is None
    assert buehne.grund() == ("fehlgeschlagen", "zweiter_port_belegt")
    assert buehne.programme == []


@pytest.mark.parametrize("trocken", [True, False])
@pytest.mark.parametrize("grund", ["fenster_gesperrt", "ziel_app_nicht_offen", "ziel_app_startet_nicht"])
def test_unmittelbar_vor_dem_programm_wird_noch_einmal_nach_den_fenstern_gesehen(buehne, grund, trocken):
    """Wiederhergestellte Dokumente kommen erst nach dem ersten Fenster."""
    def letzter_blick(app):
        assert app == "editor" and buehne.vorbereitet and buehne.port_fragen == 2       # nichts Langsames mehr danach
        return grund

    buehne.letzter_blick = letzter_blick
    assert buehne.beginnen(trocken=trocken) is None
    assert buehne.grund() == ("fehlgeschlagen", grund) and buehne.programme == []


def test_stopp_waehrend_des_letzten_blicks(buehne):
    buehne.letzter_blick = lambda app: buehne.starter.stoppen(A, frist_s=0) and None
    assert buehne.beginnen() is None
    assert buehne.grund() == ("abgebrochen", "gestoppt") and buehne.programme == []


@pytest.mark.parametrize("verbraucht, grenze_s, sekunden", [
    (0, 480, 400), (15, 480, 385), (15.2, 480, 384), (0, 120, 40), (20, 120, 30), (0, 3600, 3520)])
def test_zeit_fuer_das_programm(buehne, verbraucht, grenze_s, sekunden):
    assert (STARTZEIT_S, ABSTAND_S, MINDESTENS_S, LEBENSZEICHEN_S) == (60, 20, 30, 30.0)

    def vorbereitung(halt):
        buehne.jetzt += verbraucht

    buehne.vorbereitung = vorbereitung
    p = buehne.laufen(grenze_s=grenze_s)
    assert p.argument("--seconds") == p.umgebung["FREEFALL_MAX_SECONDS"] == str(sekunden)


@pytest.mark.parametrize("fehler", [OSError("nachgestellt"), RuntimeError("nachgestellt"), FileNotFoundError()])
def test_das_programm_startet_nicht(buehne, fehler, monkeypatch, tmp_path):
    ordner = tmp_path / "temp"
    ordner.mkdir()
    monkeypatch.setattr(lauf_modul.tempfile, "tempdir", str(ordner))

    def scheitern():
        assert len(list(ordner.iterdir())) == 1
        raise fehler

    buehne.beim_start = scheitern
    assert buehne.beginnen() is None
    assert buehne.grund() == ("fehlgeschlagen", "zweiter_abgebrochen")
    assert list(ordner.iterdir()) == []
    buehne.beim_start = lambda: None
    buehne.laufen(B)


# --- Fehler im Faden ------------------------------------------------------------------------------------------------


def test_ein_fehler_in_der_vorbereitung(buehne):
    def vorbereitung(halt):
        raise ValueError("nachgestellt")

    buehne.vorbereitung = vorbereitung
    assert buehne.beginnen() is None
    assert buehne.grund() == ("fehlgeschlagen", "zweiter_abgebrochen")


def test_ein_fehler_im_waechter_beendet_das_programm(buehne):
    """Etwa: Der Ordner des Aufgabenbuchs ist nicht mehr zu finden. Ohne Not-Aus läuft nichts weiter."""
    p = buehne.laufen()

    def kaputt():
        raise ValueError("nachgestellt")

    buehne.not_aus = kaputt
    assert buehne.grund() == ("fehlgeschlagen", "zweiter_abgebrochen")
    assert p.beendet


def test_ein_fehler_beim_aufraeumen_laesst_es_weiter_versuchen(buehne):
    p = buehne.laufen()
    echt, gerufen = p.aufgeraeumt, []

    def einmal_kaputt(frist_s):
        gerufen.append(frist_s)
        if len(gerufen) == 1:
            raise OSError("nachgestellt")
        return echt(frist_s)

    p.aufgeraeumt = einmal_kaputt
    p.enden(0)
    assert buehne.grund() == ("fertig", "zweiter_meldet_fertig") and len(gerufen) == 2


def test_es_gibt_keinen_faden_mehr(buehne, monkeypatch):
    def scheitern(self):
        raise RuntimeError("can't start new thread")

    with monkeypatch.context() as m:
        m.setattr(threading.Thread, "start", scheitern)
        assert buehne.beginnen() == "zweiter_abgebrochen"
    assert buehne.starter.stand() == {"grund": None, "lauf": None}


# --- Stopp ----------------------------------------------------------------------------------------------------------


def test_stopp_vor_dem_beginn(buehne):
    assert buehne.starter.stoppen(A) is True
    assert buehne.beginnen() == "gestoppt"
    assert buehne.vorbereitet == []
    buehne.laufen(B)


def test_die_letzten_hundert_angehaltenen_bleiben_gesperrt(buehne):
    assert buehne.starter.stoppen(B) is True
    for n in range(100):
        for _ in range(3):                           # Wiederholungen verdrängen keine andere
            assert buehne.starter.stoppen(f"{n:032x}") is True
    assert buehne.beginnen(f"{0:032x}") == buehne.beginnen(f"{99:032x}") == "gestoppt"
    buehne.laufen(B)


def test_stopp_waehrend_der_vorbereitung(buehne):
    buehne.vorbereitung = lambda halt: "gestoppt" if halt.wait(GEDULD_S) else "zu spät"
    assert buehne.beginnen() is None
    beginn = time.monotonic()
    assert buehne.starter.stoppen(A) is True
    assert time.monotonic() - beginn < 1
    assert buehne.grund() == ("abgebrochen", "gestoppt")
    assert buehne.programme == [] and buehne.beginnen() == "gestoppt"


def test_stopp_am_ende_der_vorbereitung(buehne):
    """Die App war im selben Augenblick da."""
    buehne.vorbereitung = lambda halt: None if halt.wait(GEDULD_S) else "zu spät"
    assert buehne.beginnen() is None
    assert buehne.starter.stoppen(A) is True
    assert buehne.grund() == ("abgebrochen", "gestoppt") and buehne.programme == []


def test_stopp_genau_beim_start_des_programms(buehne):
    """Der Zaun: Das Programm entsteht gerade, noch hält es niemand in der Hand."""
    mitten, weiter = threading.Event(), threading.Event()

    def start():
        mitten.set()
        assert weiter.wait(GEDULD_S)

    buehne.beim_start = start
    assert buehne.beginnen() is None
    assert mitten.wait(GEDULD_S)
    assert buehne.starter.stoppen(A, frist_s=0.05) is False
    weiter.set()
    assert buehne.starter.stoppen(A) is True
    assert buehne.programme[0].beendet and buehne.grund() == ("abgebrochen", "gestoppt")


def test_stopp_mitten_im_lauf(buehne, monkeypatch):
    monkeypatch.setattr(lauf_modul, "TAKT_S", 60)    # der Stopp wartet nicht auf den nächsten Takt
    p = buehne.laufen()
    beginn = time.monotonic()
    assert buehne.starter.stoppen(A) is True
    assert time.monotonic() - beginn < 2
    assert p.beendet and buehne.grund() == ("abgebrochen", "gestoppt")
    assert buehne.starter.stoppen(A) is True


def test_eine_fremde_kennung_haelt_nichts_an(buehne):
    p = buehne.laufen()
    assert buehne.starter.stoppen(B) is True
    time.sleep(0.1)
    assert buehne.zustand() == "laeuft" and not p.beendet
    p.enden()
    assert buehne.grund()[0] == "fertig"
    assert buehne.beginnen(B) == "gestoppt"


def test_was_noch_haelt_haelt_den_starter_an(buehne):
    """Ein Rest des Programms ist noch da: Der Lauf ist nicht vorbei, und nichts Neues beginnt."""
    buehne.rest = True
    buehne.laufen()
    assert buehne.starter.stoppen(A, frist_s=0.1) is False
    stand = buehne.starter.stand()
    assert stand["grund"] == "zweiter_beschaeftigt"
    assert stand["lauf"]["zustand"] == "haelt_an" and stand["lauf"]["ergebnis"] is None
    assert buehne.beginnen(B) == "zweiter_beschaeftigt"
    buehne.rest = False
    assert buehne.starter.stoppen(A) is True
    assert buehne.grund() == ("abgebrochen", "gestoppt")
    buehne.laufen(B)


def test_auch_nach_einem_guten_ende_wird_gewartet(buehne):
    buehne.rest = True
    buehne.laufen().enden(0)
    _bis(lambda: buehne.zustand() == "haelt_an", "hält an")
    assert buehne.starter.stoppen(A, frist_s=0.05) is False
    buehne.rest = False
    assert buehne.grund() == ("fertig", "zweiter_meldet_fertig")     # es war vor dem Stopp fertig


def test_schliessen_haelt_an_und_laesst_nichts_mehr_beginnen(buehne):
    p = buehne.laufen()
    buehne.starter.schliessen()
    assert p.beendet and buehne.zustand() == "beendet"
    assert buehne.beginnen(B) == "gestoppt" and len(buehne.vorbereitet) == 1
    buehne.starter.schliessen()


def test_waehrend_des_schliessens_sind_die_antworten_ehrlich(buehne):
    """Das Programm hält noch an: Der Starter ist nicht frei, und kein Stopp ist bestätigt."""
    buehne.rest = True
    buehne.laufen()
    faden = threading.Thread(target=buehne.starter.schliessen, daemon=True)
    faden.start()
    _bis(lambda: buehne.zustand() == "haelt_an", "hält an")
    stand = buehne.starter.stand()
    assert (stand["grund"], stand["lauf"]["ergebnis"]) == ("zweiter_beschaeftigt", None)
    assert buehne.starter.stoppen(A, frist_s=0.05) is False and buehne.beginnen(B) == "gestoppt"
    buehne.rest = False
    faden.join(GEDULD_S)
    stand = buehne.starter.stand()
    assert (stand["grund"], stand["lauf"]["zustand"]) == ("zweiter_nicht_erreichbar", "beendet")
    assert buehne.starter.stoppen(A) is True and len(buehne.programme) == 1


def test_ein_geschlossener_starter_ist_nie_bereit(buehne):
    buehne.starter.schliessen()
    assert buehne.starter.stand() == {"grund": "zweiter_nicht_erreichbar", "lauf": None}


# --- Wächter --------------------------------------------------------------------------------------------------------


def test_not_aus_mitten_im_lauf(buehne):
    p = buehne.laufen()
    buehne.not_aus = lambda: True
    assert buehne.grund() == ("abgebrochen", "not_aus") and p.beendet


def test_not_aus_vor_dem_lauf_startet_auch_die_app_nicht(buehne):
    buehne.not_aus = lambda: True
    assert buehne.beginnen() is None
    assert buehne.grund() == ("abgebrochen", "not_aus")
    assert buehne.vorbereitet == [] and buehne.programme == []


def test_not_aus_waehrend_der_vorbereitung(buehne):
    def vorbereitung(halt):
        buehne.not_aus = lambda: True

    buehne.vorbereitung = vorbereitung
    assert buehne.beginnen() is None
    assert buehne.grund() == ("abgebrochen", "not_aus") and buehne.programme == []


def test_fragt_niemand_mehr_endet_der_lauf(buehne):
    p = buehne.laufen()
    for _ in range(3):
        buehne.jetzt += 29
        buehne.starter.stand()
    buehne.jetzt += 30
    time.sleep(0.1)
    assert buehne.zustand() == "laeuft"
    buehne.jetzt += 1
    assert buehne.grund() == ("fehlgeschlagen", "zweiter_abgebrochen") and p.beendet


def test_die_eigene_uhr(buehne):
    p = buehne.laufen()
    for _ in range(18):
        buehne.jetzt += 26
        buehne.starter.stand()
    buehne.jetzt += 6                                # 474 von 475 s
    buehne.starter.stand()
    time.sleep(0.1)
    assert buehne.zustand() == "laeuft"
    buehne.jetzt += 1
    assert buehne.grund() == ("fehlgeschlagen", "zeitgrenze") and p.beendet


# --- Log ------------------------------------------------------------------------------------------------------------


def test_nichts_fremdes_im_log(buehne, caplog):
    caplog.set_level(logging.DEBUG)
    buehne.merkmale = Merkmale(gesagt="fremde Antwort", fehler="fremder Fehler")
    buehne.laufen().enden(1)
    buehne.ergebnis()

    def scheitern():
        raise OSError(f"{AUFTRAG} fremder Fehler")

    buehne.beim_start = scheitern
    assert buehne.beginnen(B) is None
    buehne.ergebnis()
    assert A in caplog.text and B in caplog.text
    assert "vertraulich" not in caplog.text and "fremde" not in caplog.text
    assert AUFTRAG not in repr(buehne.starter._lauf)


# --- Abo-Zugang -----------------------------------------------------------------------------------------------------


@contextmanager
def _gegenstelle(status: int, kopf: dict[str, str] | None = None):
    wege: list[str] = []

    class Antwort(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            wege.append(self.path)
            self.send_response(status if self.path == "/healthz" else 200)
            for name, wert in (kopf or {}).items():
                self.send_header(name, wert)
            self.end_headers()

        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Antwort)
    faden = threading.Thread(target=server.serve_forever, args=(0.02,))
    faden.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1", wege
    finally:
        server.shutdown()
        server.server_close()
        faden.join(GEDULD_S)


@pytest.mark.parametrize("status, da", [(200, True), (204, False), (404, False), (500, False), (503, False)])
def test_abo_da(status, da):
    with _gegenstelle(status) as (url, wege):
        assert abo_da(url) is da
        assert wege == ["/healthz"]


def test_abo_da_folgt_keiner_weiterleitung():
    with _gegenstelle(302, {"Location": "/woanders"}) as (url, wege):
        assert abo_da(url) is False
        assert wege == ["/healthz"]


def test_abo_da_nutzt_keinen_proxy(monkeypatch):
    with _gegenstelle(503) as (proxy, wege), _gegenstelle(200) as (url, _):
        for name in ("no_proxy", "NO_PROXY"):
            monkeypatch.delenv(name, raising=False)
        for name in ("http_proxy", "HTTP_PROXY", "ALL_PROXY"):
            monkeypatch.setenv(name, proxy.removesuffix("/v1"))
        assert abo_da(url) is True
        assert wege == []


def test_abo_da_wenn_niemand_antwortet():
    with socket.socket() as s:                       # nimmt an, sagt aber nichts
        s.bind(("127.0.0.1", 0))
        s.listen()
        url = f"http://127.0.0.1:{s.getsockname()[1]}/v1"
        beginn = time.monotonic()
        assert abo_da(url, zeit_s=0.2) is False
        assert time.monotonic() - beginn < 2
    assert abo_da(url, zeit_s=0.2) is False          # und jetzt hört niemand mehr


def test_abo_da_bei_einer_antwort_die_kein_http_ist():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        s.settimeout(GEDULD_S)

        def antworten():
            verbindung, _ = s.accept()
            with verbindung:
                verbindung.recv(1000)
                verbindung.sendall(b"kein http\r\n\r\n")

        faden = threading.Thread(target=antworten)
        faden.start()
        assert abo_da(f"http://127.0.0.1:{s.getsockname()[1]}/v1") is False
        faden.join(GEDULD_S)
