"""Tests fuer modell.py. Von der Repo-Wurzel: python -m pytest spaces/abrechnung/tests -q."""
from __future__ import annotations

import dataclasses
from datetime import datetime, timezone

import pytest

from spaces.abrechnung import druck
from spaces.abrechnung.modell import (
    Angebot,
    Aussteller,
    Fassung,
    Kunde,
    Paket,
    PaketZeile,
    Position,
    Urheber,
    VerlaufsEintrag,
    Vertrag,
    Zeile,
    menge_gueltig,
    preis_gueltig,
    schluessel_gueltig,
)


@pytest.mark.parametrize("w,ok", [
    ("beratung", True), ("a1_b", True),
    ("a", False), ("Beratung", False), ("1a", False), ("a" * 32, False), ("", False), (None, False),
    ("beratung\n", False),
])
def test_schluessel_gueltig(w, ok):
    assert schluessel_gueltig(w) is ok


@pytest.mark.parametrize("w,ok", [
    (0, True), (10_000_000, True),
    (-1, False), (10_000_001, False), (1.5, False), ("5", False), (True, False),
])
def test_preis_gueltig(w, ok):
    assert preis_gueltig(w) is ok


@pytest.mark.parametrize("w,ok", [
    (1, True), (100_000, True),
    (0, False), (100_001, False), (1.0, False), (False, False),
])
def test_menge_gueltig(w, ok):
    assert menge_gueltig(w) is ok


def test_kein_feld_ist_eine_kommazahl():
    klassen = (Position, Fassung, PaketZeile, Paket, Kunde, Zeile, Aussteller, Angebot, Vertrag, VerlaufsEintrag)
    assert not [f.name for k in klassen for f in dataclasses.fields(k) if "float" in str(f.type)]


def test_angebot_an_projekt_und_steuernummer_am_kunden():
    """Ein Angebot an ein Projekt hat keinen Kunden; Projekt, Sales-Kontakt und Steuernummer sind
    sonst leer."""
    k = Kunde("k1", "Probe GmbH", "Probeweg 1", "", "")
    assert (k.steuernummer, k.version) == ("", 1)
    a = Angebot("a1", None, "entwurf", (), 30, datetime(2026, 12, 5, tzinfo=timezone.utc), projekt_ref="probe-projekt")
    assert (a.kunde_id, a.projekt_ref, a.kontakt_ref) == (None, "probe-projekt", "")
    assert dataclasses.replace(a, kunde_id="k1", projekt_ref="").kontakt_ref == ""


def test_vertrag_ohne_ausgang_der_weitergabe():
    """Ein neuer Vertrag hat keinen Ausgang der Weitergabe: weder weitergegeben noch abgelehnt."""
    v = Vertrag("v1", "a1", "k1", datetime(2026, 12, 5, tzinfo=timezone.utc), Urheber("Fenja", "mensch"))
    assert (v.weitergegeben_am, v.weitergabe_abgelehnt_am, v.weitergabe_abgelehnt_grund) == (None, None, None)
    jetzt = datetime(2026, 12, 6, tzinfo=timezone.utc)
    assert dataclasses.replace(v, weitergegeben_am=jetzt).weitergegeben_am == jetzt


def test_angebot_traegt_den_aussteller_als_letztes_feld():
    """Ein Angebot hat erst ab dem Senden einen Aussteller. `druck` gibt dieselbe Klasse weiter."""
    a = Angebot("a1", "k1", "entwurf", (), 30, datetime(2026, 12, 5, tzinfo=timezone.utc))
    assert a.aussteller is None and dataclasses.fields(Angebot)[-1].name == "aussteller"
    assert [f.name for f in dataclasses.fields(Aussteller)] == ["name", "anschrift", "mail", "hinweis"]
    assert druck.Aussteller is Aussteller


def test_repr_zeigt_keine_firmendaten():
    au = Aussteller("Probe GmbH", "Probeweg 1", "probe@example.org", "Probehinweis")
    a = Angebot("a1", "k1", "gesendet", (), 30, datetime(2026, 12, 5, tzinfo=timezone.utc), aussteller=au)
    for text in (repr(au), str(au), repr(a), repr(dataclasses.replace(a, version=2))):
        assert "robe" not in text, text
