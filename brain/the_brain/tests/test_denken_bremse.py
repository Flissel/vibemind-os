"""Bremse fuer das Hintergrund-Denken (Befund 30.11.2026: 54 Fehlstarts in Folge, 16 bis 23 je
Stunde, und 2503 Aufrufe in sieben Tagen ohne Obergrenze). Nur Zeilen ohne Inhalt."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import denken_messung as dm  # noqa: E402

JETZT = datetime(2026, 11, 30, 12, 0, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _sauber(monkeypatch, tmp_path):
    monkeypatch.setenv("BRAIN_DENKEN_MESSUNG", str(tmp_path / "denken_messung.jsonl"))
    for name in ("BRAIN_DENKEN", "BRAIN_DENKEN_BIS", "BRAIN_DENKEN_TAGESGRENZE", "BRAIN_DENKEN_FEHLER_JE_STUNDE"):
        monkeypatch.delenv(name, raising=False)
    dm._bremse_stand.update({"schluessel": None, "bis": 0.0, "wert": None})


def schreibe(*eintraege):
    """(Minuten vor JETZT, Ergebnis) je Zeile, aelteste zuerst."""
    with dm.protokoll_pfad().open("a", encoding="utf-8", newline="\n") as f:
        for minuten, ergebnis in eintraege:
            f.write(json.dumps(dm.zeile("kurator", 30.0, ergebnis, 400, 0 if ergebnis == "fehler" else 300,
                                        fehler="OpenFangUnavailable" if ergebnis == "fehler" else "",
                                        jetzt=JETZT - timedelta(minutes=minuten))) + "\n")


def test_ohne_protokoll_und_nach_erfolgen_bremst_nichts():
    assert dm.bremse(JETZT) is None and dm.denken_an(JETZT) is True
    schreibe((30, "ok"), (20, "ok"), (10, "leer"))
    assert dm.stand(JETZT)["grund"] is None and dm.denken_an(JETZT) is True


@pytest.mark.parametrize("fehler, pause", [(1, 2), (2, 4), (3, 8), (4, 16), (5, 32), (6, 60), (54, 60)])
def test_nach_fehlern_in_folge_waechst_die_pause_bis_zur_obergrenze(monkeypatch, fehler, pause):
    monkeypatch.setenv("BRAIN_DENKEN_FEHLER_JE_STUNDE", "1000")       # hier zaehlt nur die Pause
    schreibe((200, "ok"), *[(100 + fehler - i, "fehler") for i in range(fehler)])   # letzter Fehler vor 101 min
    s = dm.stand(JETZT - timedelta(minutes=101) + timedelta(seconds=30))
    assert (s["fehler_in_folge"], s["pause_min"], s["grund"]) == (fehler, pause, "pause_nach_fehlern")
    # kurz vor Ablauf noch gebremst, danach frei
    kurz_davor = JETZT - timedelta(minutes=101) + timedelta(minutes=pause) - timedelta(seconds=5)
    assert dm.bremse(kurz_davor) == "pause_nach_fehlern" and dm.denken_an(kurz_davor) is False
    danach = kurz_davor + timedelta(seconds=10)
    assert dm.bremse(danach) is None


def test_ein_erfolg_hebt_die_pause_auf():
    schreibe((9, "fehler"), (8, "fehler"), (7, "fehler"), (1, "ok"))
    s = dm.stand(JETZT)
    assert (s["fehler_in_folge"], s["pause_min"], s["grund"]) == (0, 0, None)


def test_hoechstens_vier_fehlversuche_je_stunde(monkeypatch):
    # vier Fehler in der letzten Stunde, dazwischen Erfolge: keine Folge, aber die Stundengrenze greift
    schreibe((50, "fehler"), (49, "ok"), (40, "fehler"), (39, "ok"), (30, "fehler"), (29, "ok"), (20, "fehler"), (19, "ok"))
    s = dm.stand(JETZT)
    assert (s["fehler_in_folge"], s["fehler_letzte_stunde"], s["grund"]) == (0, 4, "fehler_je_stunde")
    assert dm.denken_an(JETZT) is False
    assert dm.stand(JETZT + timedelta(minutes=11))["grund"] is None            # der aelteste faellt heraus
    monkeypatch.setenv("BRAIN_DENKEN_FEHLER_JE_STUNDE", "5")
    assert dm.stand(JETZT)["grund"] is None


def test_tagesgrenze_zaehlt_alle_aufrufe_des_tages_und_gilt_nur_wenn_gesetzt(monkeypatch):
    schreibe((60 * 13, "ok"), (300, "ok"), (200, "leer"), (150, "fehler"), (100, "ok"))    # der erste war gestern
    s = dm.stand(JETZT)
    assert (s["heute"], s["tagesgrenze"], s["grund"]) == (4, None, None)                   # ohne Variable keine Grenze
    monkeypatch.setenv("BRAIN_DENKEN_TAGESGRENZE", "5")
    assert dm.stand(JETZT)["grund"] is None
    monkeypatch.setenv("BRAIN_DENKEN_TAGESGRENZE", "4")
    assert dm.stand(JETZT)["grund"] == "tagesgrenze" and dm.denken_an(JETZT) is False
    assert dm.stand(JETZT + timedelta(hours=12, minutes=1))["grund"] is None               # neuer Tag
    monkeypatch.setenv("BRAIN_DENKEN_TAGESGRENZE", "unsinn")
    assert dm.tagesgrenze() == 0 and dm.denken_an(JETZT) is False                          # unlesbar heisst kein Aufruf
    monkeypatch.setenv("BRAIN_DENKEN_TAGESGRENZE", "0")
    assert dm.denken_an(JETZT) is False


def test_der_befund_vom_30_november_waere_gebremst_worden(monkeypatch):
    # 54 Fehlstarts im Abstand von drei Minuten: mit der Bremse waeren es hoechstens vier je Stunde
    zugelassen, protokoll = 0, []
    start = JETZT - timedelta(hours=3)
    for schritt in range(60):                          # alle drei Minuten will der Kurator starten
        zeit = start + timedelta(minutes=3 * schritt)
        if dm.bremse(zeit) is None:
            zugelassen += 1
            with dm.protokoll_pfad().open("a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(dm.zeile("kurator", 30.0, "fehler", 400, 0, fehler="OpenFangUnavailable", jetzt=zeit)) + "\n")
    assert zugelassen <= 8, zugelassen                 # statt 60 in drei Stunden
    assert dm.stand(start + timedelta(hours=3))["fehler_in_folge"] == zugelassen


def test_grosses_protokoll_wird_nur_am_ende_gelesen_und_kaputte_zeilen_stoeren_nicht(monkeypatch):
    with dm.protokoll_pfad().open("w", encoding="utf-8", newline="\n") as f:
        alt = json.dumps(dm.zeile("kurator", 1.0, "ok", 1, 1, jetzt=JETZT - timedelta(days=3)))
        f.write((alt + "\n") * 6000)                   # weit mehr als das gelesene Ende
        f.write("kein json\n[1, 2]\n")
    schreibe((5, "ok"))
    monkeypatch.setenv("BRAIN_DENKEN_TAGESGRENZE", "3")
    s = dm.stand(JETZT)
    assert s["heute"] == 1 and s["grund"] is None
    assert len(dm._ende_lesen()) < 6000


def test_bremse_scheitert_nie_und_schaltet_das_denken_nicht_selbst_ab(monkeypatch):
    monkeypatch.setattr(dm, "stand", lambda jetzt=None: 1 / 0)
    assert dm.bremse(JETZT) is None and dm.denken_an(JETZT) is True


def test_die_bisherigen_schalter_gehen_vor(monkeypatch):
    monkeypatch.setenv("BRAIN_DENKEN", "0")
    assert dm.denken_an(JETZT) is False
    monkeypatch.delenv("BRAIN_DENKEN")
    dm.stopp_datei().write_text("", encoding="utf-8")
    assert dm.denken_an(JETZT) is False
