"""Taste halten: der Zustandsautomat mit gestellter Uhr und gestellten Tasten. Keine echte Taste wird gelesen."""

from __future__ import annotations

import ctypes
import logging
from types import SimpleNamespace

import pytest

from spaces.desktop.sprache import taste
from spaces.desktop.sprache.taste import TastenWaechter

EIGENE, ESC, BUCHSTABE = 0xA3, 0x1B, 0x43


class Tisch:
    """Uhr, gedrückte Tasten und was der Wächter gemeldet hat."""

    def __init__(self, unten=()) -> None:
        self.jetzt = 0.0
        self.unten = set(unten)
        self.gemeldet: list = []
        self.nach_anderen_gefragt = 0
        self.scheitert: set[str] = set()
        self.waechter = TastenWaechter(
            taste_code=EIGENE, gedrueckt=lambda code: code in self.unten, andere=self._andere,
            auf_druck=lambda: self._melde("druck"), auf_los=lambda: self._melde("los"),
            auf_abbruch=lambda grund: self._melde(grund), auf_stopp=lambda: self._melde("stopp"),
            uhr=lambda: self.jetzt)

    def _andere(self) -> bool:
        self.nach_anderen_gefragt += 1
        return bool(self.unten - {EIGENE, ESC})

    def _melde(self, was: str) -> None:
        self.gemeldet.append(was)
        if was in self.scheitert:
            raise RuntimeError("geheimer Satz")

    def bei(self, zeit: float, *unten: int) -> list:
        self.jetzt, self.unten = zeit, set(unten)
        self.waechter.takt()
        return self.gemeldet


@pytest.fixture
def tisch() -> Tisch:
    t = Tisch()
    t.bei(0.0)
    return t


def test_die_festen_zeiten():
    assert (taste.MINDESTDAUER_S, taste.HOECHSTDAUER_S, taste.ESC_FENSTER_S, taste.TAKT_S) == (0.3, 60.0, 0.6, 0.02)


def test_druck_meldet_sofort_und_nur_einmal(tisch):
    assert tisch.bei(0.0, EIGENE) == ["druck"]
    assert tisch.bei(0.1, EIGENE) == ["druck"]


def test_loslassen_ab_der_mindestdauer_ist_eine_aufnahme(tisch):
    tisch.bei(0.0, EIGENE)
    assert tisch.bei(0.3) == ["druck", "los"]
    assert tisch.bei(0.4) == ["druck", "los"]


def test_vorher_loslassen_ist_zu_kurz(tisch):
    tisch.bei(0.0, EIGENE)
    assert tisch.bei(0.29) == ["druck", "zu_kurz"]


def test_andere_taste_dazwischen_bricht_sofort_ab_und_erst_ein_frischer_druck_zaehlt_wieder(tisch):
    tisch.bei(0.0, EIGENE)
    assert tisch.bei(1.0, EIGENE, BUCHSTABE) == ["druck", "kombination"]
    tisch.bei(1.1, EIGENE)
    assert tisch.bei(2.0) == ["druck", "kombination"]      # weder Loslassen noch Weiterhalten zählt
    assert tisch.bei(2.1, EIGENE) == ["druck", "kombination", "druck"]


def test_nach_60_sekunden_ist_es_zu_lang_und_erst_ein_frischer_druck_zaehlt_wieder(tisch):
    tisch.bei(0.0, EIGENE)
    assert tisch.bei(59.9, EIGENE) == ["druck"]
    assert tisch.bei(60.0, EIGENE) == ["druck", "zu_lang"]
    tisch.bei(130.0, EIGENE)
    assert tisch.bei(130.1) == ["druck", "zu_lang"]
    assert tisch.bei(130.2, EIGENE) == ["druck", "zu_lang", "druck"]


def test_eine_beim_start_gehaltene_taste_zaehlt_nicht():
    t = Tisch()
    t.bei(0.0, EIGENE)
    t.bei(1.0, EIGENE)
    assert t.bei(2.0) == []
    assert t.bei(2.1, EIGENE) == ["druck"]


def test_nach_anderen_tasten_wird_nur_waehrend_des_haltens_gefragt(tisch):
    tisch.bei(1.0, BUCHSTABE)
    tisch.bei(1.1, ESC)
    assert tisch.nach_anderen_gefragt == 0
    tisch.bei(2.0, EIGENE)
    assert tisch.nach_anderen_gefragt == 1


def test_ein_langsam_oeffnendes_mikrofon_macht_aus_antippen_keine_aufnahme(tisch, monkeypatch):
    def oeffnen() -> None:
        tisch.gemeldet.append("druck")
        tisch.jetzt += 1.0                                 # so lange steht der Faden, die Taste ist längst los

    monkeypatch.setattr(tisch.waechter, "_auf_druck", oeffnen)
    tisch.bei(0.0, EIGENE)
    assert tisch.bei(1.02) == ["druck", "zu_kurz"]


def esc_doppelt(tisch: Tisch, beginn: float, *dazu: int) -> list:
    for zeit, unten in ((0.0, True), (0.1, False), (0.3, True)):
        tisch.bei(beginn + zeit, *dazu, *([ESC] if unten else []))
    return tisch.gemeldet


def test_zweimal_esc_haelt_beim_zweiten_druck_an_und_zwar_einmal_je_paar(tisch):
    assert esc_doppelt(tisch, 1.0) == ["stopp"]            # ohne auf das Loslassen zu warten
    tisch.bei(1.4)
    assert tisch.bei(1.5, ESC) == ["stopp"]                # der dritte Druck beginnt ein neues Paar
    tisch.bei(1.6)
    assert tisch.bei(1.7, ESC) == ["stopp", "stopp"]


def test_die_zeit_zaehlt_von_druck_zu_druck(tisch):
    tisch.bei(0.0, ESC)
    tisch.bei(0.5)
    assert tisch.bei(0.6, ESC) == ["stopp"]


def test_zweimal_esc_zu_langsam_haelt_nicht_an_aber_der_zweite_druck_beginnt_ein_neues_paar(tisch):
    tisch.bei(1.0, ESC)
    tisch.bei(1.1)
    assert tisch.bei(1.7, ESC) == []
    tisch.bei(1.8)
    assert tisch.bei(2.0, ESC) == ["stopp"]


def test_esc_halten_ist_ein_einziger_druck(tisch):
    for zeit in (1.0, 1.2, 1.4, 1.6):
        tisch.bei(zeit, ESC)
    assert tisch.bei(1.7) == []


def test_ein_beim_start_gehaltenes_esc_zaehlt_nicht():
    t = Tisch()
    t.bei(0.0, ESC)
    t.bei(0.1)
    assert t.bei(0.2, ESC) == []


def test_zweimal_esc_geht_auch_waehrend_der_aufnahme_und_ist_keine_kombination(tisch):
    tisch.bei(0.0, EIGENE)
    assert esc_doppelt(tisch, 1.0, EIGENE) == ["druck", "stopp"]


def test_scheitert_der_druck_gibt_es_kein_loslassen_und_der_naechste_druck_geht(tisch, caplog):
    tisch.scheitert = {"druck"}
    tisch.bei(0.0, EIGENE)
    tisch.bei(1.0, EIGENE, BUCHSTABE)
    assert tisch.bei(2.0) == ["druck"]
    tisch.scheitert = set()
    tisch.bei(3.0, EIGENE)
    assert tisch.bei(4.0) == ["druck", "druck", "los"]
    assert "RuntimeError" in caplog.text and "geheimer Satz" not in caplog.text


@pytest.mark.parametrize("ende, zeit, unten", [
    ("los", 1.0, ()), ("zu_kurz", 0.1, ()), ("kombination", 1.0, (EIGENE, BUCHSTABE)), ("zu_lang", 60.0, (EIGENE,))])
def test_scheitert_das_ende_wird_es_nicht_wiederholt_und_der_naechste_druck_geht(tisch, ende, zeit, unten):
    tisch.scheitert = {ende}
    tisch.bei(0.0, EIGENE)
    tisch.bei(zeit, *unten)
    tisch.bei(zeit + 1, *unten)
    assert tisch.bei(zeit + 2) == ["druck", ende]
    assert tisch.bei(zeit + 3, EIGENE) == ["druck", ende, "druck"]


def test_scheitert_der_stopp_laeuft_die_aufnahme_weiter(tisch):
    tisch.scheitert = {"stopp"}
    tisch.bei(0.0, EIGENE)
    esc_doppelt(tisch, 1.0, EIGENE)
    assert tisch.bei(2.0) == ["druck", "stopp", "los"]


# windows_tasten, mit nachgebautem user32

@pytest.fixture
def zustand(monkeypatch) -> dict[int, int]:
    """Rückgabe von GetAsyncKeyState je Taste; als c_short ist „unten“ negativ."""
    werte: dict[int, int] = {}

    def lesen(code: int) -> int:
        return werte.get(code, 0)

    monkeypatch.setattr(taste, "ctypes", SimpleNamespace(
        WinDLL=lambda name: SimpleNamespace(GetAsyncKeyState=lesen), c_int=ctypes.c_int, c_short=ctypes.c_short))
    return werte


def test_unten_ist_nur_das_oberste_bit(zustand):
    gedrueckt, andere = taste.windows_tasten(EIGENE)
    zustand[EIGENE] = zustand[BUCHSTABE] = 1               # „seit der letzten Frage gedrückt“ zählt nicht
    assert not gedrueckt(EIGENE) and not andere()
    zustand[EIGENE] = zustand[BUCHSTABE] = -32768
    assert gedrueckt(EIGENE) is True and andere() is True


@pytest.mark.parametrize("code, zaehlt", [
    (0x00, False), (0x01, True), (0xA2, True), (0xFE, True), (0xFF, False),
    (EIGENE, False), (0x11, False), (ESC, False)])
def test_welche_taste_als_andere_zaehlt(zustand, code, zaehlt):
    zustand[code] = -32768
    assert taste.windows_tasten(EIGENE)[1]() is zaehlt


@pytest.mark.parametrize("code", [0x13, 0x77, 0x78], ids=["pause", "f8", "f9"])
def test_nur_bei_der_strg_taste_gibt_es_kombinationen(zustand, code):
    """Sonst verwürfe jeder Klick und jede Taste der laufenden Automatisierung die Aufnahme."""
    zustand[BUCHSTABE] = zustand[0x01] = zustand[code] = -32768
    gedrueckt, andere = taste.windows_tasten(code)
    assert andere() is False and gedrueckt(code) is True


def test_welche_taste_unten_ist_steht_nirgends(zustand, caplog):
    zustand[BUCHSTABE] = -32768
    with caplog.at_level(logging.DEBUG):
        assert taste.windows_tasten(EIGENE)[1]() is True
    assert caplog.records == []
