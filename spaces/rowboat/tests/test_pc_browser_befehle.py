"""Browser-Brücke am PC (spaces/rowboat/pc_browser/pcb_befehle.py): Befehle einordnen, Ergebnis säubern."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc_browser"))

from pcb_befehle import MAX_ROH_ZEICHEN, Abgelehnt, ausblenden, einordnen, kuerzen  # noqa: E402

WERT = "A1b2C3d4E5f6G7h8I9j0K1l2M3"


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


@pytest.mark.parametrize("adresse", [
    "https://example.org\\@example.net/", "https://example.org\\x", "https://exämple.org/", "https://example.org/ä",
    "https://example.org:0/", "https://example.org:65536/", "https://example.org:abc/", "https://example.org:/",
    "https://example..org/", "https://-example.org/", "https://example-.org/", "https://example.org./",
    "https://.example.org/", "https://a_b.example.org/", "https://exa%6dple.org/", "https://127.1/",
    "https://0x7f.0.0.1/", "https://2130706433/", "https://010.0.0.1/", "https://[::1%25eth0]/", "https://[zz]/",
    "https://[::1]x/", "https://example.org:80:80/", "https://" + "a" * 64 + ".example.org/",
])
def test_goto_rechner_streng(adresse):
    with pytest.raises(Abgelehnt):
        einordnen([f"goto {adresse}"], "z")


@pytest.mark.parametrize("befehl, text, ziel", [
    ("GOTO HTTPS://Example.ORG:8443/a?b=1#teil", "goto https://example.org:8443/a?b=1#teil", "example.org"),
    ("goto https://example.org/a?b=1", "goto https://example.org/a?b=1", "example.org"),
    ("goto http://127.0.0.1:8080", "goto http://127.0.0.1:8080", "127.0.0.1"),
    ("goto http://[0:0::1]/x", "goto http://[::1]/x", "::1"),
])
def test_goto_text_neu_gebaut(befehl, text, ziel):
    b = einordnen([befehl], "z")[0][0]
    assert (b.text, b.ziel, b.klasse) == (text, ziel, "oeffnen")


@pytest.mark.parametrize("zeichen", ["\u202e", "\u200b", "\u2028", "\u2029", "\n", "\x85", "\ufeff"])
def test_unsichtbare_zeichen_abgelehnt(zeichen):
    with pytest.raises(Abgelehnt):
        einordnen(["snapshot"], f"Titel{zeichen} lesen")
    with pytest.raises(Abgelehnt):
        einordnen([f"find Anm{zeichen}elden"], "z")


def test_ausblenden_nur_werte():
    t = "API-Schlüssel: sk-abcDEF1234567890xyz\nToken\nA1b2C3d4E5f6G7h8I9j0K1l2M3\nName: Beispiel GmbH"
    r = ausblenden(t)
    assert "sk-abcDEF" not in r and "A1b2C3d4E5f6G7h8I9j0K1l2M3" not in r
    assert "API-Schlüssel:" in r and "Token" in r and "Name: Beispiel GmbH" in r and r.count("[ausgeblendet]") == 2
    assert ausblenden("Authorization: Bearer abc.def-ghi_123456") == "Authorization: Bearer [ausgeblendet]"
    assert ausblenden("Token-Verwaltung: hier neue Token anlegen") == "Token-Verwaltung: hier neue Token anlegen"
    assert ausblenden("API-Schluessel: A1b2C3d4E5f6G7h8I9j0K1l2M3") == "API-Schluessel: [ausgeblendet]"


def test_ausblenden_jeder_wert_im_umfeld_der_beschriftung():
    wert2 = "Z9y8X7w6V5u4T3s2R1q0P9o8N7"
    assert (ausblenden(f'secret = "prefix {WERT} und {wert2}"')
            == 'secret = "prefix [ausgeblendet] und [ausgeblendet]"')
    assert ausblenden(f"Passwort\n\n{WERT}") == "Passwort\n\n[ausgeblendet]"
    assert ausblenden(f"key\n1\n2\n{WERT}") == f"key\n1\n2\n{WERT}"
    assert ausblenden(f"Kennung {WERT}") == f"Kennung {WERT}"


@pytest.mark.parametrize("wert", [
    "sk_" + "live_" + "a1B2" * 6, "sk_" + "test_" + "a1B2" * 6, "rk_" + "live_" + "a1B2" * 6,
    "rk_" + "test_" + "a1B2" * 6, "gh" + "o_" + "a1B2" * 9, "gh" + "u_" + "a1B2" * 9, "gh" + "s_" + "a1B2" * 9,
    "gh" + "r_" + "a1B2" * 9, "gl" + "pat-" + "a1B2" * 5, "ey" + "JhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.abc_DEF-123",
])
def test_ausblenden_bekannte_formen(wert):
    assert ausblenden(f"x {wert} y") == "x [ausgeblendet] y"


FEINDLICH = {
    "a": lambda: "a" * 2_000_000,
    "schema": lambda: "a://" * 500_000,
    "beschriftung": lambda: "key " + "a1:" * 700_000,
    "bearer": lambda: "Bearer " * 300_000,
    "jwt": lambda: "eyJ" * 700_000,
    "zugang": lambda: "nutzer:" * 300_000 + "@",
}


@pytest.mark.parametrize("art", sorted(FEINDLICH))
def test_ausblenden_schnell_bei_feindlichem_text(art):
    roh = FEINDLICH[art]()
    start = time.perf_counter()
    r = ausblenden(roh)
    assert time.perf_counter() - start < 2
    assert len(r) <= MAX_ROH_ZEICHEN


def test_kuerzen():
    assert kuerzen("abc", 3) == ("abc", False) and kuerzen("abcd", 3) == ("abc", True)
