"""Tests fuer kanaele.py: Nummern, Telegram-Kennungen, Verknuepfungs-Codes.

Alle Nummern und Kennungen sind erkennbar erfunden.
"""
from __future__ import annotations

import re

import pytest

from spaces.zugang.kanaele import (CODE_GILT_SEKUNDEN, CODE_LAENGE, CODE_ZEICHEN, KANAELE, NummerUngueltig,
                                   code_erzeugen, code_normalisieren, nummer_normalisieren,
                                   telegram_kennung_gueltig)
from spaces.zugang.schluessel import hash_von


@pytest.mark.parametrize("roh", ["+490000000001", "+49 000 0000001", "0049 000 0000001",
                                 "+49 (0) 000 000-0001", "+49/000.000.0001"])
def test_nummer_wird_international(roh):
    assert nummer_normalisieren(roh) == "+490000000001"


@pytest.mark.parametrize("roh", ["000 0000001", "+0490000000001", "+49123", "+49" + "0" * 13 + "1",
                                 "+49 000 000000l", "++490000000001", "49+0000000001", "", "+49\n0000000001",
                                 "+49\t0000000001"])
def test_nummer_ungueltig(roh):
    with pytest.raises(NummerUngueltig) as fehler:
        nummer_normalisieren(roh)
    assert not re.search(r"[0-9]", str(fehler.value))


@pytest.mark.parametrize("wert,ok", [("1000000001", True), ("0", False), ("01", False), ("-1", False),
                                     ("1" * 17, False), (1000000001, False), ("1e9", False)])
def test_telegram_kennung(wert, ok):
    assert telegram_kennung_gueltig(wert) is ok


def test_code_form_und_hash():
    anzeige, hash_wert = code_erzeugen()
    assert re.fullmatch(r"[A-HJ-NP-Z2-9]{5}-[A-HJ-NP-Z2-9]{5}", anzeige)
    assert hash_wert == hash_von(anzeige.replace("-", ""))
    assert len({code_erzeugen()[0] for _ in range(50)}) == 50


@pytest.mark.parametrize("roh,erwartet", [(" abcde-fghjk ", "ABCDEFGHJK"), ("ABCDE FGHJK", "ABCDEFGHJK"),
                                          ("ABCDEFGHJ", None), ("ABCDEFGHJ0", None), ("ABCDEFGHJI", None),
                                          (None, None), (123, None)])
def test_code_normalisieren(roh, erwartet):
    assert code_normalisieren(roh) == erwartet


def test_feste_werte():
    assert KANAELE == ("whatsapp", "telegram")
    assert CODE_ZEICHEN == "ABCDEFGHJKLMNPQRSTUVWXYZ23456789" and CODE_LAENGE == 10 and CODE_GILT_SEKUNDEN == 900
