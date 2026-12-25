"""Protokoll des Sprachdienstes: feste Felder, feste Codes, begrenzte Größe, und es hält nie etwas auf."""

from __future__ import annotations

import json
import logging
import threading
from datetime import datetime

import numpy as np
import pytest

from spaces.desktop.app_start import PROGRAMME
from spaces.desktop.sprache import protokoll as modul
from spaces.desktop.sprache.protokoll import AUSGAENGE, FELDER, ORTE, Protokoll

GEHEIM = "Kirschbaum"
UM = 1_700_000_000.25


@pytest.fixture
def datei(tmp_path):
    return tmp_path / "neuer ordner" / "protokoll.jsonl"


def zeilen(datei) -> list[dict]:
    return [json.loads(z) for z in datei.read_text(encoding="utf-8").splitlines()]


def test_eine_zeile_hat_genau_die_festen_felder_und_was_fehlt_ist_null(datei):
    Protokoll(datei, uhr=lambda: UM).schreibe(ausgang="uebergeben", spur="gehirn", ton_s=1.23456, durchgaenge=2)
    (zeile,) = zeilen(datei)
    assert list(zeile) == ["zeit", "ton_s", "erkennung_s", "durchgaenge", "geraten", "anteil", "sprache", "sicherheit",
                           "kein_ton", "ort", "spur", "ausgang", "programm", "bis_start_ms",
                           "seit_loslassen_ms"] == list(FELDER)
    assert {k: w for k, w in zeile.items() if w is not None and k != "zeit"} == {
        "ausgang": "uebergeben", "spur": "gehirn", "ton_s": 1.235, "durchgaenge": 2}
    zeit = datetime.fromisoformat(zeile["zeit"])
    assert zeit.timestamp() == UM and zeit.utcoffset() == datetime.fromtimestamp(UM).astimezone().utcoffset()


def test_unbekanntes_feld_und_unbekannter_ausgang_werden_nicht_geschrieben(datei, caplog):
    """So kommt auch aus Versehen kein Satz hinein."""
    protokoll = Protokoll(datei)
    protokoll.schreibe(ausgang="stopp", spur="keine", satz=GEHEIM)
    protokoll.schreibe(ausgang="stopp", spur="keine", zeit=GEHEIM)
    protokoll.schreibe(ausgang=GEHEIM, spur="keine")
    protokoll.schreibe(ausgang="stopp", spur=GEHEIM)
    protokoll.schreibe(ausgang="geoeffnet", spur="schnell", programm=GEHEIM)
    protokoll.schreibe(ausgang=[GEHEIM], spur="keine")
    protokoll.schreibe(spur="keine")
    assert [z["ausgang"] for z in zeilen(datei)] == ["stopp"]
    assert GEHEIM not in datei.read_text(encoding="utf-8") + caplog.text


def test_der_ort_der_erkennung_nur_mit_festem_code(datei, caplog):
    """Er sagt je Satz, ob die Aufnahme den PC verlassen hat. Ein freier Text käme so nie hinein."""
    protokoll = Protokoll(datei)
    for ort in ("prozessor", "karte", "dienst", None):
        protokoll.schreibe(ausgang="stopp", spur="keine", ort=ort)
    protokoll.schreibe(ausgang="stopp", spur="keine", ort=GEHEIM)
    protokoll.schreibe(ausgang="stopp", spur="keine", ort="")
    assert [z["ort"] for z in zeilen(datei)] == ["prozessor", "karte", "dienst", None] and list(ORTE) == [
        "prozessor", "karte", "dienst"]
    assert GEHEIM not in datei.read_text(encoding="utf-8") + caplog.text


def test_alle_ausgaenge_und_programme_sind_erlaubt(datei):
    protokoll = Protokoll(datei)
    for ausgang in AUSGAENGE:
        protokoll.schreibe(ausgang=ausgang, spur="schnell")
    for programm in PROGRAMME:
        protokoll.schreibe(ausgang="geoeffnet", spur="schnell", programm=programm)
    assert [z["ausgang"] for z in zeilen(datei)][:len(AUSGAENGE)] == [
        "stopp", "bericht", "nichts_verstanden", "kein_ton", "unsicher", "floskel", "zu_lang", "abgebrochen",
        "uebergeben", "abgelehnt", "gehirn_weg", "ungewiss", "fehler", "not_aus", "unbekanntes_programm", "geoeffnet",
        "vorgeholt", "gestartet_ohne_fenster", "trocken", "belegt", "abgeloest", "gescheitert"]
    assert [z["programm"] for z in zeilen(datei)][len(AUSGAENGE):] == list(PROGRAMME)


def test_ueber_der_grenze_wird_einmal_umbenannt(datei):
    """``protokoll.jsonl.1`` ersetzt die ältere: Es bleiben höchstens zwei Dateien."""
    Protokoll(datei).schreibe(ausgang="stopp", spur="keine", durchgaenge=1)
    protokoll = Protokoll(datei, hoechstens_bytes=2 * datei.stat().st_size)
    for nummer in range(2, 7):
        protokoll.schreibe(ausgang="stopp", spur="keine", durchgaenge=nummer)
    alt = datei.with_name("protokoll.jsonl.1")
    assert [z["durchgaenge"] for z in zeilen(alt)] == [3, 4]
    assert [z["durchgaenge"] for z in zeilen(datei)] == [5, 6]
    assert sorted(datei.parent.iterdir()) == [datei, alt]


@pytest.mark.parametrize("werte", [{"ton_s": object()}, {}], ids=["nicht_schreibbar", "ordner"])
def test_schreiben_wirft_nie_und_sagt_nur_die_art(datei, caplog, werte):
    if not werte:
        datei.mkdir(parents=True)
    with caplog.at_level(logging.DEBUG):
        Protokoll(datei).schreibe(ausgang="stopp", spur="keine", **werte)
    assert [s.levelno for s in caplog.records] == [logging.WARNING]
    assert str(datei.parent) not in caplog.text and datei.name not in caplog.text     # im Pfad steht der Benutzer


def test_laesst_sich_an_der_grenze_nicht_umbenennen_wird_trotzdem_angehaengt(datei, monkeypatch):
    """Windows lehnt es ab, solange jemand die Datei liest."""
    def gesperrt(*_):
        raise PermissionError

    protokoll = Protokoll(datei, hoechstens_bytes=1)
    with monkeypatch.context() as m:
        m.setattr(modul.os, "replace", gesperrt)
        for nummer in (1, 2):
            protokoll.schreibe(ausgang="stopp", spur="keine", durchgaenge=nummer)
    assert [z["durchgaenge"] for z in zeilen(datei)] == [1, 2]
    protokoll.schreibe(ausgang="stopp", spur="keine", durchgaenge=3)     # danach geht es wieder
    assert [z["durchgaenge"] for z in zeilen(datei)] == [3]


@pytest.mark.parametrize("wert, erwartet", [
    (float("nan"), None), (float("inf"), None), (float("-inf"), None), (np.float32("nan"), None),
    (np.float32(0.25), 0.25), (np.float64(0.12345), 0.123), (np.int64(3), 3)])
def test_jede_zahl_wird_gueltiges_json(datei, wert, erwartet):
    Protokoll(datei).schreibe(ausgang="stopp", spur="keine", sicherheit=wert)

    def ungueltig(name):
        raise AssertionError(name)

    zeile = json.loads(datei.read_text(encoding="utf-8"), parse_constant=ungueltig)
    assert zeile["sicherheit"] == erwartet


def test_zwei_faeden_schreiben_ganze_zeilen(datei):
    protokoll = Protokoll(datei)

    def lauf():
        for _ in range(50):
            protokoll.schreibe(ausgang="stopp", spur="keine")

    faeden = [threading.Thread(target=lauf) for _ in range(4)]
    for f in faeden:
        f.start()
    for f in faeden:
        f.join(10)
    assert len(zeilen(datei)) == 200


# --- Schreiber ---


class Haengt:
    """Ein Protokoll, dessen Schreiben erst weitergeht, wenn der Test es will."""

    def __init__(self) -> None:
        self.da, self.weiter = threading.Event(), threading.Event()
        self.zeilen: list[tuple] = []

    def schreibe(self, *, zeit, nummer) -> None:
        self.da.set()
        assert self.weiter.wait(10)
        self.zeilen.append((nummer, zeit))


def test_der_schreiber_haelt_niemanden_auf_und_merkt_sich_die_zeit_des_einreihens():
    jetzt = [100.0]
    ziel = Haengt()
    schreiber = modul.Schreiber(ziel, uhr=lambda: jetzt[0])
    for nummer in range(3):
        schreiber.reihe_ein(nummer=nummer)
        jetzt[0] += 10
    assert ziel.da.wait(5) and ziel.zeilen == []
    schreiber.warte(0.01)               # begrenzt, auch wenn es hängt
    ziel.weiter.set()
    schreiber.warte(5)
    assert ziel.zeilen == [(0, 100.0), (1, 110.0), (2, 120.0)]
    schreiber.reihe_ein(nummer=3)       # auch nach dem Warten kann noch eine kommen
    schreiber.warte(5)
    assert ziel.zeilen[-1] == (3, 130.0)
    assert not [f for f in threading.enumerate() if f.name == "sprache-protokoll"]


def test_ist_die_reihe_voll_faellt_die_neue_zeile_weg(caplog):
    ziel = Haengt()
    schreiber = modul.Schreiber(ziel, hoechstens=2)
    schreiber.reihe_ein(nummer=0)
    assert ziel.da.wait(5)              # sie ist aus der Reihe heraus und hängt
    for nummer in range(1, 5):
        schreiber.reihe_ein(nummer=nummer)
    ziel.weiter.set()
    schreiber.warte(5)
    assert [nummer for nummer, _ in ziel.zeilen] == [0, 1, 2]
    assert caplog.text.count("Protokoll") == 2


def test_startet_kein_faden_kommt_die_zeile_mit_der_naechsten(monkeypatch):
    ziel = Haengt()
    ziel.weiter.set()
    schreiber = modul.Schreiber(ziel)
    with monkeypatch.context() as m:
        m.setattr(threading.Thread, "start", lambda faden: (_ for _ in ()).throw(RuntimeError("kein Speicher")))
        schreiber.reihe_ein(nummer=0)
        schreiber.warte(5)
    schreiber.reihe_ein(nummer=1)
    schreiber.warte(5)
    assert [nummer for nummer, _ in ziel.zeilen] == [0, 1]
