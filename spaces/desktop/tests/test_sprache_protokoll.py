"""Protokoll des Sprachdienstes: feste Felder, feste Codes, begrenzte Größe, und es hält nie etwas auf."""

from __future__ import annotations

import json
import logging
import threading
from datetime import datetime

import pytest

from spaces.desktop.app_start import PROGRAMME
from spaces.desktop.sprache.protokoll import AUSGAENGE, FELDER, Protokoll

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
                           "kein_ton", "spur", "ausgang", "programm", "bis_start_ms", "seit_loslassen_ms"] == list(FELDER)
    assert {k: w for k, w in zeile.items() if w is not None and k != "zeit"} == {
        "ausgang": "uebergeben", "spur": "gehirn", "ton_s": 1.235, "durchgaenge": 2}
    zeit = datetime.fromisoformat(zeile["zeit"])
    assert zeit.timestamp() == UM and zeit.utcoffset() == datetime.fromtimestamp(UM).astimezone().utcoffset()


def test_unbekanntes_feld_und_unbekannter_ausgang_werden_nicht_geschrieben(datei, caplog):
    """So kommt auch aus Versehen kein Satz hinein."""
    protokoll = Protokoll(datei)
    protokoll.schreibe(ausgang="stopp", spur="keine", satz=GEHEIM, zeit=GEHEIM)
    protokoll.schreibe(ausgang=GEHEIM, spur="keine")
    protokoll.schreibe(ausgang="stopp", spur=GEHEIM)
    protokoll.schreibe(ausgang="geoeffnet", spur="schnell", programm=GEHEIM)
    protokoll.schreibe(ausgang=[GEHEIM], spur="keine")
    protokoll.schreibe(spur="keine")
    assert [z["ausgang"] for z in zeilen(datei)] == ["stopp"]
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
