"""Tests fuer schluessel.py."""
from __future__ import annotations

import re

import pytest

from spaces.zugang import schluessel


def test_erzeugen_hat_die_form_des_gateways():
    klartext, hash_wert = schluessel.erzeugen()
    assert re.fullmatch(r"vmk_[A-Za-z0-9_-]{43}", klartext)
    assert schluessel.hash_von(klartext) == hash_wert
    assert re.fullmatch(r"[0-9a-f]{64}", hash_wert)


def test_zwei_schluessel_sind_verschieden():
    assert schluessel.erzeugen()[0] != schluessel.erzeugen()[0]


def test_eigener_vorsatz():
    klartext, _ = schluessel.erzeugen("abc_")
    assert schluessel.form_gueltig(klartext, "abc_")
    assert not schluessel.form_gueltig(klartext)


def test_hash_ist_sha256():
    assert schluessel.hash_von("abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


@pytest.mark.parametrize("wert", [
    "", "vmk_", "x" * 47, "vmk_" + "a" * 42, "vmk_" + "a" * 44, "vmk_" + "a" * 42 + " ",
    "vmk_" + "a" * 42 + "\n", "vmk_" + "a" * 42 + "+", "VMK_" + "a" * 43, None, 5,
])
def test_falsche_form_wird_abgelehnt(wert):
    assert schluessel.form_gueltig(wert) is False


def test_richtige_form():
    assert schluessel.form_gueltig("vmk_" + "aB3_-" * 8 + "abc") is True


def test_einladung():
    klartext, hash_wert = schluessel.einladung_erzeugen()
    assert re.fullmatch(r"[A-Za-z0-9_-]{43}", klartext)
    assert schluessel.hash_von(klartext) == hash_wert
    assert schluessel.einladung_form_gueltig(klartext)
    assert not schluessel.einladung_form_gueltig(klartext + "x")
    assert not schluessel.einladung_form_gueltig("../" + klartext[3:])
