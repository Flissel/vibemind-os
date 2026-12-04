"""Tests fuer anmeldung.py: nur ES256 mit bekanntem Schluessel kommt durch."""
from __future__ import annotations

import pytest

from spaces.zugang.anmeldung import AnmeldungUngueltig, Konto, Pruefer
from spaces.zugang.tests.hilfen import (AUSSTELLER, KID, ZIELGRUPPE, Schluesselpaar,
                                        gueltiger_inhalt, roh_token)

PAAR = Schluesselpaar()
SUB = "22222222-2222-4222-8222-222222222222"


def pruefer(holen=None, uhr=None) -> Pruefer:
    args = {} if uhr is None else {"uhr": uhr}
    return Pruefer(AUSSTELLER, ZIELGRUPPE, holen or (lambda: PAAR.jwks), **args)


def test_gueltiges_token():
    konto = pruefer().pruefen(PAAR.token(SUB))
    assert isinstance(konto, Konto)
    assert konto.kennung == SUB
    assert konto.mail == "person@example.invalid"
    assert konto.ablauf > 0


def test_hs256_mit_oeffentlichem_schluessel_als_geheimnis():
    token = roh_token({"alg": "HS256", "typ": "JWT", "kid": KID}, gueltiger_inhalt(), PAAR.oeffentlich_pem)
    with pytest.raises(AnmeldungUngueltig):
        pruefer().pruefen(token)


def test_hs256_mit_irgendeinem_geheimnis():
    token = roh_token({"alg": "HS256", "typ": "JWT", "kid": KID}, gueltiger_inhalt(), b"gemeinsames-geheimnis")
    with pytest.raises(AnmeldungUngueltig):
        pruefer().pruefen(token)


@pytest.mark.parametrize("alg", ["none", "None", "NONE"])
def test_ohne_unterschrift(alg):
    token = roh_token({"alg": alg, "typ": "JWT", "kid": KID}, gueltiger_inhalt(), None)
    with pytest.raises(AnmeldungUngueltig):
        pruefer().pruefen(token)


def test_ablauf_mit_30_sekunden_spiel():
    jetzt = 1_900_000_000.0
    assert pruefer(uhr=lambda: jetzt).pruefen(PAAR.token(jetzt=jetzt, ablauf_in=-29)).kennung
    with pytest.raises(AnmeldungUngueltig):
        pruefer(uhr=lambda: jetzt).pruefen(PAAR.token(jetzt=jetzt, ablauf_in=-31))


@pytest.mark.parametrize("angaben", [
    {"iss": "https://anderswo.example.invalid/auth/v1"},
    {"iss": AUSSTELLER + "/"},
    {"aud": "anon"},
    {"sub": ""},
    {"exp": "morgen"},
])
def test_falsche_angaben(angaben):
    with pytest.raises(AnmeldungUngueltig):
        pruefer().pruefen(PAAR.token(**angaben))


@pytest.mark.parametrize("fehlt", ["exp", "sub", "iss", "aud"])
def test_fehlende_angabe(fehlt):
    with pytest.raises(AnmeldungUngueltig):
        pruefer().pruefen(PAAR.token(weglassen=(fehlt,)))


def test_fremdes_schluesselpaar_mit_gleicher_kid():
    fremd = Schluesselpaar()
    with pytest.raises(AnmeldungUngueltig):
        pruefer().pruefen(fremd.token())


def test_unbekannte_kid_und_holen_scheitert():
    def kaputt() -> dict:
        raise RuntimeError("Supabase weg")
    with pytest.raises(AnmeldungUngueltig):
        pruefer(holen=kaputt).pruefen(PAAR.token())


def test_holen_liefert_unsinn():
    for unsinn in (None, [], {"keys": "x"}, {"keys": [5, {"kty": "RSA"}, {"kty": "EC", "crv": "P-256"}]}):
        with pytest.raises(AnmeldungUngueltig):
            pruefer(holen=lambda u=unsinn: u).pruefen(PAAR.token())


def test_neue_kid_wird_nachgeholt_aber_hoechstens_einmal_je_minute():
    neu = Schluesselpaar(kid="test-kid-2")
    stand = {"jwks": PAAR.jwks, "rufe": 0, "zeit": 1_900_000_000.0}

    def holen() -> dict:
        stand["rufe"] += 1
        return stand["jwks"]

    p = Pruefer(AUSSTELLER, ZIELGRUPPE, holen, uhr=lambda: stand["zeit"])
    token_alt = PAAR.token(jetzt=stand["zeit"])
    token_neu = neu.token(jetzt=stand["zeit"])
    assert p.pruefen(token_alt).kennung
    assert stand["rufe"] == 1
    for _ in range(5):                       # unbekannte kid: kein Sturm auf die Supabase
        with pytest.raises(AnmeldungUngueltig):
            p.pruefen(token_neu)
    assert stand["rufe"] == 1
    stand["jwks"] = {"keys": PAAR.jwks["keys"] + neu.jwks["keys"]}
    stand["zeit"] += 61
    assert p.pruefen(token_neu).kennung
    assert stand["rufe"] == 2
    assert p.pruefen(token_alt).kennung       # der alte Schluessel gilt weiter


def test_bekannter_schluessel_ueberlebt_ausfall_der_supabase():
    stand = {"kaputt": False}

    def holen() -> dict:
        if stand["kaputt"]:
            raise RuntimeError("weg")
        return PAAR.jwks

    p = pruefer(holen=holen)
    assert p.pruefen(PAAR.token()).kennung
    stand["kaputt"] = True
    assert p.pruefen(PAAR.token()).kennung


@pytest.mark.parametrize("muell", ["", "...", "a.b.c", "x" * 9000, None, 5, b"abc"])
def test_muell(muell):
    with pytest.raises(AnmeldungUngueltig):
        pruefer().pruefen(muell)


@pytest.mark.parametrize("sub", ["abc", "", "1", "11111111-1111-4111-8111-11111111111", "x" * 36,
                                 "11111111-1111-4111-8111-111111111111; drop"])
def test_sub_muss_eine_konto_kennung_sein(sub):
    paar = Schluesselpaar()
    pruefer = Pruefer(AUSSTELLER, ZIELGRUPPE, lambda: paar.jwks)
    with pytest.raises(AnmeldungUngueltig):
        pruefer.pruefen(paar.token(sub))


def test_sub_wird_klein_geschrieben():
    paar = Schluesselpaar()
    pruefer = Pruefer(AUSSTELLER, ZIELGRUPPE, lambda: paar.jwks)
    assert pruefer.pruefen(paar.token("ABCDEF01-1111-4111-8111-111111111111")).kennung == "abcdef01-1111-4111-8111-111111111111"