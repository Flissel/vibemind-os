"""Einlass: Einstellungen, Auskunft fragen und merken, nach Stufe entscheiden."""
from __future__ import annotations

import pytest

from spaces.zugang import einlass

STUFE = "VIBEMIND_ZUGANG_STUFE_MARKETING"
ADRESSE = "https://zugang.example.invalid"
ORG = "acme"


def lesen(**werte: str) -> einlass.Einstellungen:
    return einlass.einstellungen_lesen(werte, "marketing")


# --- Task 1: Einstellungen und Stufen ----------------------------------------------------------

def test_stufe_fehlt_oder_leer_ist_aus():
    assert lesen().stufe == "aus"
    assert lesen(**{STUFE: "  "}).stufe == "aus"


def test_stufe_gross_und_mit_rand():
    assert lesen(**{STUFE: " Melden "}).stufe == "melden"
    assert lesen(**{STUFE: "SCHARF"}).stufe == "scharf"
    assert lesen(**{STUFE: "Aus"}).stufe == "aus"


@pytest.mark.parametrize("wert", ["an", "true", "1", "scharff", "meldenn", "off"])
def test_unbekannte_stufe_ist_scharf(wert):
    assert lesen(**{STUFE: wert}).stufe == "scharf"


def test_stufe_gilt_je_dienst():
    env = {STUFE: "scharf"}
    assert einlass.einstellungen_lesen(env, "coding").stufe == "aus"
    assert einlass.einstellungen_lesen(env, "marketing").stufe == "scharf"
    assert einlass.einstellungen_lesen(env, "Marketing").dienst == "marketing"


@pytest.mark.parametrize("roh, erwartet", [
    ("https://zugang.example.invalid/", "https://zugang.example.invalid"),
    ("  https://zugang.example.invalid  ", "https://zugang.example.invalid"),
    ("https://zugang.example.invalid:8443/unter/", "https://zugang.example.invalid:8443/unter"),
    ("http://127.0.0.1:8173", "http://127.0.0.1:8173"),
    ("http://localhost:8173/", "http://localhost:8173"),
    ("http://[::1]:8173", "http://[::1]:8173"),
    ("http://zugang.example.invalid", ""),
    ("ftp://zugang.example.invalid", ""),
    ("https://nutzer:wort@zugang.example.invalid", ""),
    ("https://zugang.example.invalid/?a=1", ""),
    ("https://zugang.example.invalid/#x", ""),
    ("https://", ""),
    ("nix", ""),
    ("", ""),
])
def test_adresse(roh, erwartet):
    assert lesen(VIBEMIND_ZUGANG_URL=roh).adresse == erwartet


@pytest.mark.parametrize("roh, erwartet", [
    ("acme", "acme"), (" acme ", "acme"), ("a-1", "a-1"),
    ("Acme", ""), ("a", ""), ("acme org", ""), ("1acme", ""), ("", ""), ("a" * 64, ""),
])
def test_organisation(roh, erwartet):
    assert lesen(VIBEMIND_ZUGANG_ORGANISATION=roh).organisation == erwartet


def test_vollstaendig():
    assert not lesen().vollstaendig
    assert not lesen(VIBEMIND_ZUGANG_URL=ADRESSE).vollstaendig
    assert not lesen(VIBEMIND_ZUGANG_ORGANISATION=ORG).vollstaendig
    assert lesen(VIBEMIND_ZUGANG_URL=ADRESSE, VIBEMIND_ZUGANG_ORGANISATION=ORG).vollstaendig
