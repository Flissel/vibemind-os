"""Browser-Brücke am PC (spaces/rowboat/pc_browser/pcb_befehle.py): Befehle einordnen, Ergebnis säubern."""
from __future__ import annotations

import ipaddress
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc_browser"))

from pcb_befehle import (  # noqa: E402
    MAX_ROH_ZEICHEN,
    Abgelehnt,
    ausblenden,
    einordnen,
    ip_ist_lokal,
    kuerzen,
    ort_aus_adresse,
)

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


# --- Schlusswelle B: Lese-Befehle dürfen nichts auslösen ----------------------------------------------------------

@pytest.mark.parametrize("befehl, wort", [
    ("find Anmelden click", "click"), ("get text --all", "--all"), ("snapshot -i", "-i"), ("FIND x CLICK", "click"),
    ("find a eval", "eval"), ("get title Tab", "tab"), ("find x Fill", "fill"),
    ("find x -" + "y" * 40, "-" + "y" * 19),
])
def test_lese_befehl_mit_handeln_gesperrt_oder_schalter_abgelehnt(befehl, wort):
    with pytest.raises(Abgelehnt) as e:
        einordnen([befehl], "z")
    assert e.value.meldung == f"In einem Lese-Befehl ist dieses Wort nicht erlaubt: {wort}."
    assert len(wort) <= 20


@pytest.mark.parametrize("befehl", ["find role button", "find Preis", "get title", "snapshot", "find a-b",
                                    "find Klick-Zähler"])
def test_lese_befehl_ohne_solche_woerter_erlaubt(befehl):
    assert einordnen([befehl], "z")[0][0].klasse == "lesen"


def test_handeln_und_goto_bleiben_wie_bisher():
    assert einordnen(["click 3 --force"], "z")[0][0].klasse == "handeln"
    with pytest.raises(Abgelehnt) as e:
        einordnen(["goto https://example.org --flag"], "z")
    assert e.value.meldung == "goto erlaubt genau eine Adresse ohne Leerraum."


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
    ("goto http://93.184.216.34:8080", "goto http://93.184.216.34:8080", "93.184.216.34"),
    ("goto http://[2606:2800:0220:0001:0000:0000:0000:0001]/x", "goto http://[2606:2800:220:1::1]/x",
     "2606:2800:220:1::1"),
])
def test_goto_text_neu_gebaut(befehl, text, ziel):
    b = einordnen([befehl], "z")[0][0]
    assert (b.text, b.ziel, b.klasse) == (text, ziel, "oeffnen")


@pytest.mark.parametrize("adresse", [
    "http://localhost/", "http://LOCALHOST:8080/", "http://app.localhost/", "http://intranet/", "http://127.0.0.1/",
    "http://10.0.0.5/", "http://172.16.0.1/", "http://192.168.1.1/", "http://169.254.1.1/", "http://100.100.1.1/",
    "http://100.64.0.1/", "http://0.0.0.0/", "http://224.0.0.1/", "http://240.0.0.1/", "http://255.255.255.255/",
    "http://[::1]/", "http://[::]/", "http://[fd00::1]/", "http://[fc00::1]/", "http://[fe80::1]/", "http://[ff02::1]/",
    "http://[::ffff:127.0.0.1]/", "http://[::ffff:10.0.0.1]/", "http://[::ffff:100.64.0.1]/",
])
def test_goto_lokale_ziele_abgelehnt(adresse):
    with pytest.raises(Abgelehnt) as e:
        einordnen([f"goto {adresse}"], "z")
    assert e.value.meldung == "Diese Adresse ist über die Brücke nicht erlaubt."


@pytest.mark.parametrize("adresse, ziel", [
    ("https://example.org", "example.org"), ("http://93.184.216.34/", "93.184.216.34"),
    ("https://[2606:2800:220:1:248:1893:25c8:1946]/", "2606:2800:220:1:248:1893:25c8:1946"),
])
def test_goto_oeffentliche_ziele_erlaubt(adresse, ziel):
    assert einordnen([f"goto {adresse}"], "z")[0][0].ziel == ziel


@pytest.mark.parametrize("adresse", [
    "http://drucker.local/", "http://nas.lan/", "http://dienst.internal/", "http://fritz.box/", "http://x.fritz.box/",
    "http://geraet.ts.net/", "http://router.home.arpa/", "http://a.localdomain/", "http://wiki.intranet/",
    "http://pc.home/", "http://srv.corp/", "http://[2002:a00:1::1]/",
    "http://[2001:0:4136:e378:8000:63bf:a247:27dd]/", "http://[2002:5db8:d822::1]/", "http://[64:ff9b::5db8:d822]/",
])
def test_goto_interne_namen_abgelehnt(adresse):
    with pytest.raises(Abgelehnt) as e:
        einordnen([f"goto {adresse}"], "z")
    assert e.value.meldung == "Diese Adresse ist über die Brücke nicht erlaubt."


@pytest.mark.parametrize("adresse", [
    "https://localnews.example.org/", "https://example.land/", "https://homepage.example.org/",
    "https://corporate.example.org/", "https://box.example.org/",
])
def test_goto_aehnliche_namen_erlaubt(adresse):
    assert einordnen([f"goto {adresse}"], "z")[0][0].klasse == "oeffnen"


@pytest.mark.parametrize("adresse, lokal", [
    ("93.184.216.34", False), ("2606:2800:220:1:248:1893:25c8:1946", False), ("10.0.0.1", True),
    ("127.0.0.1", True), ("::1", True), ("::ffff:10.0.0.1", True), ("2002:0a00:0001::1", True),
    ("2002:5db8:d822::1", True), ("64:ff9b::a00:1", True), ("64:ff9b::5db8:d822", True),
    ("2001:0:4136:e378:8000:63bf:f5ff:fffe", True), ("2001:0:4136:e378:8000:63bf:a247:27dd", True),
    ("::ffff:93.184.216.34", False), ("100.64.0.1", True), ("kein-ip", True), ("", True),
    ("[::1]", True), ("010.0.0.1", True),
])
def test_ip_ist_lokal(adresse, lokal):
    assert ip_ist_lokal(adresse) is lokal


def test_ip_ist_lokal_teredo_mit_oeffentlichem_client():
    adresse = "2001:0:4136:e378:8000:63bf:a247:27dd"
    teredo = ipaddress.IPv6Address(adresse).teredo
    assert teredo is not None and teredo[1].is_global
    assert ip_ist_lokal(adresse) is True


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


BEKANNTE_FORMEN = [
    "sk" + "-abcDEF1234567890xyz", "sk_" + "live_" + "a1B2" * 6, "sk_" + "test_" + "a1B2" * 6,
    "rk_" + "live_" + "a1B2" * 6, "rk_" + "test_" + "a1B2" * 6, "gh" + "p_" + "a1B2" * 9, "gh" + "o_" + "a1B2" * 9,
    "gh" + "u_" + "a1B2" * 9, "gh" + "s_" + "a1B2" * 9, "gh" + "r_" + "a1B2" * 9,
    "github" + "_pat_" + "a1B2" * 6, "gl" + "pat-" + "a1B2" * 5, "xo" + "xb-" + "1234-a1B2c3", "xo" + "xp-" + "a1B2" * 4,
    "AK" + "IA" + "ABCD1234EFGH5678", "AI" + "za" + "a1B2" * 9, "ey" + "JhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.abc_DEF-123",
    "-----BEGIN " + "PRIVATE KEY-----\nMIIEv\n-----END " + "PRIVATE KEY-----",
    "-----BEGIN " + "RSA PRIVATE KEY-----\nMIIEv\n-----END " + "RSA PRIVATE KEY-----",
]


@pytest.mark.parametrize("vorne", [" ", "_", "-"], ids=["leer", "unterstrich", "strich"])
@pytest.mark.parametrize("wert", BEKANNTE_FORMEN)
def test_ausblenden_bekannte_formen(vorne, wert):
    assert ausblenden(f"x{vorne}{wert} y") == f"x{vorne}[ausgeblendet] y"


@pytest.mark.parametrize("zwischen", ["\n", "\u00a0", " " * 200, "\t \t"], ids=["zeile", "nbsp", "viele", "tab"])
def test_ausblenden_bearer_mit_beliebigem_leerraum(zwischen):
    assert ausblenden(f"Bearer{zwischen}abc.def-ghi_123456") == f"Bearer{zwischen}[ausgeblendet]"
    assert ausblenden(f"Bearer Bearer{zwischen}abc.def-ghi_123456") == f"Bearer Bearer{zwischen}[ausgeblendet]"


def test_ausblenden_bearer_und_authorization_als_beschriftung():
    assert ausblenden(f"Bearer:\n-\n{WERT}") == "Bearer:\n-\n[ausgeblendet]"
    assert ausblenden(f"Authorization\n{WERT}") == "Authorization\n[ausgeblendet]"


@pytest.mark.parametrize("laenge", [8, 300, 5000])
def test_ausblenden_url_zugang_jede_laenge(laenge):
    wort = ("p1" * laenge)[:laenge]
    assert ausblenden(f"siehe https://nutzer:{wort}@example.org/x") == "siehe https://[ausgeblendet]@example.org/x"
    assert ausblenden("https://example.org:8080/x") == "https://example.org:8080/x"


def test_ausblenden_url_zugang_ohne_nutzer():
    wort = "p1" * 6
    assert ausblenden(f"redis://:{wort}@example.org:6379/0") == "redis://[ausgeblendet]@example.org:6379/0"
    assert ausblenden("https://example.org:8080/x") == "https://example.org:8080/x"
    assert ausblenden("http://[2606:2800:220:1::1]:8080/x") == "http://[2606:2800:220:1::1]:8080/x"


@pytest.mark.parametrize("trenner", [",", "/a?next=", ";", "|"])
def test_ausblenden_url_zugang_nach_url_mit_port(trenner):
    wort = "p1" * 6
    roh = f"https://example.org:8080{trenner}https://nutzer:{wort}@example.org/"
    assert ausblenden(roh) == f"https://example.org:8080{trenner}https://[ausgeblendet]@example.org/"


@pytest.mark.parametrize("laenge", [600, 5000])
def test_ausblenden_jwt_mit_langem_kopf(laenge):
    jwt = "ey" + "J" + ("a1" * laenge)[:laenge] + ".eyJzdWIiOiIxIn0.abc_DEF-123"
    assert ausblenden(f"x {jwt} y") == "x [ausgeblendet] y"
    assert ausblenden(f"x_{jwt}.weiter y") == "x_[ausgeblendet].weiter y"


@pytest.mark.parametrize("text", ["www.example.org", "Version 1.2.3", "a.b.c", "keyJar.bb.cc", "eyJ.a.b",
                                  "datei_eyJx.tar.gz"])
def test_ausblenden_punkte_ohne_jwt_bleiben(text):
    assert ausblenden(text) == text


FEINDLICH = {
    "a": lambda: "a" * 2_000_000,
    "schema": lambda: "a://" * 500_000,
    "beschriftung": lambda: "key " + "a1:" * 700_000,
    "bearer": lambda: "Bearer " * 300_000,
    "bearer_leerraum": lambda: "Bearer" + " " * 2_000_000,
    "jwt": lambda: "eyJ" * 700_000,
    "jwt_unterstrich": lambda: "_eyJ" * 500_000,
    "jwt_nutzlast": lambda: "_eyJaa" * 100 + "." + "a" * 2_000_000,
    "jwt_viele_teile": lambda: "eyJaa." * 400_000,
    "punkte": lambda: "a." * 1_000_000,
    "zugang_viele_ports": lambda: "https://example.org:8080|" * 100_000,
    "gh_unterstrich": lambda: "_ghp_" * 400_000,
    "zugang": lambda: "nutzer:" * 300_000 + "@",
    "zugang_nutzer_lang": lambda: "a://" + "u" * 2_000_000,
    "zugang_wort_lang": lambda: "a://u:" + "p" * 2_000_000,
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


# --- Ort des Arbeits-Tabs aus seiner Adresse -------------------------------------------------------------------

@pytest.mark.parametrize("adresse, rechner", [
    ("https://example.org/a?b=1#c", "example.org"),
    ("http://Example.ORG:8080/", "example.org"),
    ("https://www.example.org", "www.example.org"),
])
def test_ort_aus_adresse_oeffentlich(adresse, rechner):
    assert ort_aus_adresse(adresse) == rechner


@pytest.mark.parametrize("adresse", [
    "about:blank", "chrome://settings/", "chrome-extension://abc/popup.html", "file:///C:/geheim.txt",
    "view-source:https://example.org/", "data:text/html,x", "javascript:alert(1)",
    "http://localhost:8080/", "http://127.0.0.1/", "http://192.168.1.5/", "http://10.0.0.7:3000/x",
    "http://[::1]/", "https://user:geheim@example.org/", "", None, 5,
])
def test_ort_aus_adresse_nie_fuer_browserseiten_dateien_und_das_eigene_netz(adresse):
    assert ort_aus_adresse(adresse) is None


def test_ort_aus_adresse_lange_adressen_sind_in_ordnung():
    assert ort_aus_adresse("https://example.org/suche?q=" + "a" * 5000) == "example.org"
    assert ort_aus_adresse("https://example.org/" + "a" * MAX_ROH_ZEICHEN) is None      # über der Grenze für Befehle


def test_ort_aus_adresse_gleicht_dem_ziel_von_goto():
    for adresse in ("https://example.org/pfad", "http://sub.example.com:81/"):
        assert ort_aus_adresse(adresse) == einordnen([f"goto {adresse}"], "z")[0][0].ziel


# --- Die Ablehnung trägt Befehlswort und Zusatz (für das Log des Dienstes) ----------------------------------------

@pytest.mark.parametrize("befehle, wort, zusatz", [
    (["scroll down"], "scroll", None),
    (["eval 1"], "eval", None),
    (["Snapshot -i"], "snapshot", "-i"),
    (["get text --max all"], "get", "--max"),
    (["find CLICK"], "find", "click"),
    (["goto ftp://x.example"], "goto", None),
    (["goto"], "goto", None),
])
def test_ablehnung_traegt_befehlswort_und_zusatz(befehle, wort, zusatz):
    with pytest.raises(Abgelehnt) as e:
        einordnen(befehle, "z")
    assert (e.value.wort, e.value.zusatz) == (wort, zusatz)


@pytest.mark.parametrize("befehle, zweck", [([], "z"), ("kein Liste", "z"), ([1], "z"), (["snapshot"], ""),
                                            ([" "], "z"), (["x"] * 11, "z")])
def test_ablehnung_der_form_traegt_kein_befehlswort(befehle, zweck):
    with pytest.raises(Abgelehnt) as e:
        einordnen(befehle, zweck)
    assert e.value.wort is None and e.value.zusatz is None
