"""Suchsaetze und Abschnitte aus einem Markenprofil (deploy/headless/vorbilder/vorbilder_themen.py)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ORDNER = Path(__file__).resolve().parents[1] / "deploy" / "headless" / "vorbilder"
sys.path.insert(0, str(ORDNER))

from vorbilder_themen import Suchsatz, abschnitt, themen_lesen  # noqa: E402

KOPF = "---\nakzent: #112233\n---\n"


# --- Suchsaetze -------------------------------------------------------------------------------------------

def test_saetze_und_sprache():
    t = themen_lesen(KOPF + "## Ton\nLocker.\n\n## Themen\n- Fahrrad selbst reparieren\n* en: bike repair tips\n"
                            "Rad im Winter\n\n## Stimme\n- kein Thema\n")
    assert t.saetze == [Suchsatz("Fahrrad selbst reparieren", "de"), Suchsatz("bike repair tips", "en"),
                        Suchsatz("Rad im Winter", "de")]
    assert t.ausgelassen == []


def test_bom_und_crlf():
    assert themen_lesen("\ufeff## Themen\r\n- Rad im Winter\r\n").saetze == [Suchsatz("Rad im Winter", "de")]


def test_fehlt_oder_leer():
    assert themen_lesen(KOPF).saetze == [] == themen_lesen("## Themen\n\n<!-- noch offen -->\n").saetze


@pytest.mark.parametrize("zeile", ["-", "*", "- ", "---", "- en:", "en: "])
def test_zeile_ohne_satz_zaehlt_nicht(zeile):
    t = themen_lesen(f"## Themen\n{zeile}\n- Rad im Winter\n")
    assert t.saetze == [Suchsatz("Rad im Winter", "de")] and t.ausgelassen == []


def test_leerraum_und_kommentar_in_der_zeile():
    t = themen_lesen("## Themen\n  -   Rad  im <!-- oder Herbst --> Winter  \n- EN:bike repair\n")
    assert t.saetze == [Suchsatz("Rad im Winter", "de"), Suchsatz("bike repair", "en")]


@pytest.mark.parametrize("zeile", ["en: - bike repair", "- en: * bike repair", "en:*-bike repair"])
def test_aufzaehlungszeichen_auch_nach_en(zeile):
    """Kein Satz beginnt mit ``-``, ``*`` oder Leerraum; die zweite Klasse der Suche setzt ``*`` vor ihre Saetze."""
    assert themen_lesen(f"## Themen\n{zeile}\n").saetze == [Suchsatz("bike repair", "en")]


def test_grenzen():
    t = themen_lesen("## Themen\n" + "".join(f"- Satz {i}\n" for i in range(8)) + "- " + "x" * 101 + "\n")
    assert [s.satz for s in t.saetze] == [f"Satz {i}" for i in range(6)]
    assert t.ausgelassen == ["Satz 6", "Satz 7", "x" * 101]


def test_zu_langer_satz_belegt_keinen_platz():
    t = themen_lesen("## Themen\n- " + "x" * 101 + "\n- en: " + "y" * 100 + "\n" + "".join(f"- Satz {i}\n" for i in range(5)))
    assert t.saetze[0] == Suchsatz("y" * 100, "en") and len(t.saetze) == 6
    assert t.ausgelassen == ["x" * 101]


def test_doppelte_ohne_gross_klein():
    assert len(themen_lesen("## Themen\n- Rad im Winter\n- rad im winter\n").saetze) == 1


def test_doppelte_gelten_nicht_als_ausgelassen():
    t = themen_lesen("## Themen\n" + "".join(f"- Satz {i}\n" for i in range(6)) + "- satz 0\n")
    assert len(t.saetze) == 6 and t.ausgelassen == []


def test_gleicher_satz_in_zwei_sprachen_sind_zwei_suchen():
    t = themen_lesen("## Themen\n- Bike Hacks\n- en: Bike Hacks\n")
    assert t.saetze == [Suchsatz("Bike Hacks", "de"), Suchsatz("Bike Hacks", "en")]


# --- Abschnitte -------------------------------------------------------------------------------------------

def test_abschnitt():
    assert abschnitt("## Zielgruppe\nFamilien.\n\n## Ton\nx", "Zielgruppe") == "Familien."


def test_abschnitt_fehlt():
    assert abschnitt(KOPF + "## Zielgruppen\nFamilien.\n", "Zielgruppe") == ""


def test_abschnitt_bom_und_crlf():
    assert abschnitt("\ufeff## Abgrenzung\r\nKein Rennsport.\r\nKeine Werbung.\r\n\r\n## Ton\r\nx\r\n", "Abgrenzung") == \
        "Kein Rennsport.\nKeine Werbung."


def test_nur_ueberschrift_zweiter_ebene_am_zeilenanfang_trennt():
    text = "## Zielgruppe\nFamilien.\n### Alter\n30 bis 45, siehe ## Ton\n ## Ton\n## Ton\nx"
    assert abschnitt(text, "Zielgruppe") == "Familien.\n### Alter\n30 bis 45, siehe ## Ton\n ## Ton"


def test_ueberschrift_im_kommentar_zaehlt_nicht():
    text = "<!-- Muster:\n## Zielgruppe\nBeispiel\n-->\n## Zielgruppe\nFamilien.\n<!--\n## Ton\n-->\nPendler.\n"
    assert abschnitt(text, "Zielgruppe").split() == ["Familien.", "Pendler."]
