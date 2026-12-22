"""Browser-Brücke am PC (spaces/rowboat/pc_browser/pcb_befehle.py): Befehle einordnen, Ergebnis säubern."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc_browser"))

from pcb_befehle import Abgelehnt, ausblenden, einordnen, kuerzen  # noqa: E402


def test_klassen():
    b, zweck = einordnen(["snapshot", "find Anmelden", "get title", "goto https://example.org/a?b=1"], " Titel lesen ")
    assert [x.klasse for x in b] == ["lesen", "lesen", "lesen", "oeffnen"]
    assert b[3].ziel == "example.org" and zweck == "Titel lesen"
    assert [x.klasse for x in einordnen(["CLICK 3", "fill 2 abc"], "z")[0]] == ["handeln", "handeln"]


@pytest.mark.parametrize("wort", ["eval", "upload", "download", "pdf", "screenshot", "console", "requests",
                                  "tab", "browser", "hover", "frei erfunden"])
def test_gesperrt_und_unbekannt(wort):
    with pytest.raises(Abgelehnt) as e:
        einordnen(["snapshot", f"{wort} x"], "z")
    assert e.value.meldung == f"Dieser Befehl ist über die Brücke nicht erlaubt: {wort.split()[0]}."


@pytest.mark.parametrize("befehle", [None, "snapshot", [], ["snapshot"] * 11, [1], [""], ["   "],
                                     ["x" * 2001], ["snapshot\neval 1"], ["snapshot\r"], ["get\ttitle\x00"]])
def test_form_abgelehnt(befehle):
    with pytest.raises(Abgelehnt):
        einordnen(befehle, "z")


@pytest.mark.parametrize("zweck", [None, "", "   ", "x" * 201, 5])
def test_zweck_abgelehnt(zweck):
    with pytest.raises(Abgelehnt):
        einordnen(["snapshot"], zweck)


@pytest.mark.parametrize("adresse", ["", "javascript:alert(1)", "file:///C:/x", "chrome://settings", "about:blank",
                                     "example.org", "https://", "https://nutzer:wort@example.org/", "ftp://example.org"])
def test_goto_abgelehnt(adresse):
    with pytest.raises(Abgelehnt):
        einordnen([f"goto {adresse}".strip()], "z")


@pytest.mark.parametrize("befehl", ["goto https://example.org extra", "goto https://example.org --flag",
                                    "goto https://example.org/a b", "goto  https://example.org  x",
                                    "goto https://exa mple.org/"])
def test_goto_nur_eine_adresse_ohne_leerraum(befehl):
    with pytest.raises(Abgelehnt):
        einordnen([befehl], "z")


def test_ausblenden_nur_werte():
    t = "API-Schlüssel: sk-abcDEF1234567890xyz\nToken\nA1b2C3d4E5f6G7h8I9j0K1l2M3\nName: Beispiel GmbH"
    r = ausblenden(t)
    assert "sk-abcDEF" not in r and "A1b2C3d4E5f6G7h8I9j0K1l2M3" not in r
    assert "API-Schlüssel:" in r and "Token" in r and "Name: Beispiel GmbH" in r and r.count("[ausgeblendet]") == 2
    assert ausblenden("Authorization: Bearer abc.def-ghi_123456") == "Authorization: Bearer [ausgeblendet]"
    assert ausblenden("Token-Verwaltung: hier neue Token anlegen") == "Token-Verwaltung: hier neue Token anlegen"
    assert ausblenden("API-Schluessel: A1b2C3d4E5f6G7h8I9j0K1l2M3") == "API-Schluessel: [ausgeblendet]"


def test_kuerzen():
    assert kuerzen("abc", 3) == ("abc", False) and kuerzen("abcd", 3) == ("abc", True)
