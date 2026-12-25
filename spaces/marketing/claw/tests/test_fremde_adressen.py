"""Erkennung fremder Adressen (claw/fremde_adressen.py): reine Funktionen, ohne Netz."""
import pytest

from spaces.marketing.claw import fremde_adressen as fa

MARKE = "https://example.invalid/a"


# ---------------------------------------------------------------- Haertung 2/3: vollstaendige Endungsliste

def test_endungsliste_liegt_im_repo_vollstaendig_und_ascii():
    zeilen = [z for z in fa.ENDUNGSDATEI.read_text(encoding="ascii").splitlines() if z and not z.startswith("#")]
    assert len(zeilen) >= 1400 and len(set(zeilen)) == len(zeilen)
    assert all(z == z.lower() and z.isascii() and " " not in z for z in zeilen)
    assert fa.ENDUNGEN == frozenset(zeilen)
    for e in ("de", "com", "berlin", "app", "shop", "xn--qxam"):        # dazu internationalisierte in Punycode
        assert e in fa.ENDUNGEN, e
    assert sum(z.startswith("xn--") for z in zeilen) >= 100


@pytest.mark.parametrize("text", [
    "Mehr auf fremd.berlin", "Neu: fremd.shop", "Alles auf fremd.app.", "Siehe fremd.xn--qxam",
    "Siehe fremd.\u03b5\u03bb",                                    # dieselbe Endung als Unicode
    "Jetzt fremd.example.com:8080 oeffnen", "Mehr: example.com?ref=post", "Mehr: example.com#angebot",
    "Mehr: fremd.example.invalid:8443",                            # unbekannte Endung, aber mit Port
    "Mehr: fremd.example.invalid?x=1", "Mehr: fremd.example.invalid#a",
    "Archiv: daten.zip", "Video: clip.mov",                       # bewusst keine Ausnahme (beliebte Taeuschung)
])
def test_nackte_hosts_mit_vollstaendiger_liste_und_port_frage_raute(text):
    assert fa.fremd(text, MARKE) is True


SAETZE_DE = [
    "Unser neues Whitepaper erklaert, wie Teams 2027 planen. Jetzt lesen!",
    "Am 3.1. geht es los, Treffpunkt 9.30 Uhr in Halle 2.",
    "Die Preise starten bei 9,99 Euro pro Monat (zzgl. MwSt.).",
    "Wir sind die Muster GmbH & Co.KG aus dem Sueden.",
    "Neu in Version 2.1.0: schnellere Suche, z.B. nach Kunden.",
    "Release v3.2.0-rc1 steht bereit, Version 1.2.final folgt.",
    "Alles Wichtige steht im README.md und in setup.py.",
    "Gebaut mit Node.js, Vue.js und ASP.NET, getestet mit main.rs und build.sh.",
    "Die Datei bericht.pdf liegt im Anhang, die Folien als folien.pptx.",
    "Ca. 30 % mehr Reichweite, d.h. mehr Anfragen, u.a. aus Oesterreich.",
    "Das Team (5 Leute) arbeitet an Stufe 2/3, im Q3/2026 kommt Teil 2.",
    "Fragen? Ruft uns an oder schreibt uns im Chat.",
    "Der Bericht liegt unter mein_bericht.zip im Teamordner.",
    "Siehe Kapitel 3.2.1 im Handbuch, S. 12 f.",
    "Wir starten am 25.12./26.12. mit 1.299,00 Euro Budget.",
]
SAETZE_EN = [
    "Our new guide explains how teams plan for 2027. Read it now!",
    "Join us at 9.30 a.m. on Jan. 3rd, e.g. in Hall 2.",
    "Prices start at 9.99 per month, i.e. less than a coffee.",
    "Built with Node.js, Next.js and ASP.NET Core 8.0.",
    "See README.md and Main.java for details.",
    "We shipped v2.1.0 today: faster search, better filters.",
    "Mr. and Dr. Muster will talk about AI at 5 p.m.",
    "The U.S. and the U.K. markets grew by 3.5 % in Q2.",
    "Download the slides (slides.pdf) after the talk.",
    "That's a 10/10 from us, and/or a 9.5/10 at least.",
]


@pytest.mark.parametrize("text", SAETZE_DE + SAETZE_EN)
def test_gewoehnliche_beitragssaetze_schlagen_nicht_an(text):
    assert fa.fremd(text, MARKE) is False


# ---------------------------------------------------------------- Haertung 2/2: Schema ueberall, :// fail-closed

@pytest.mark.parametrize("text", [
    "Mehr unterhttps://fremd.example.invalid/x",                  # Schema direkt hinter einem Wortzeichen
    "Mehr_https://fremd.example.invalid/x",
    "Linkhttps://example.invalid/a",                              # auch vor dem eigenen Host: Schema unklar
    "Siehe ://fremd.example.invalid",                             # :// ohne Schema
    "Siehe hxxp ://fremd",
    "Kaputt: https://[::1/x",                                     # nicht lesbar
])
def test_schema_ueberall_und_jedes_fremde_doppelpunkt_schraegstriche(text):
    assert fa.fremd(text, MARKE) is True


def test_eigener_link_mit_schema_bleibt_erlaubt():
    assert fa.fremd("Mehr: https://example.invalid/a und (https://example.invalid/a).", MARKE) is False


# ---------------------------------------------------------------- Haertung 2/4: Schema, Host, Port und Pfad

@pytest.mark.parametrize("text", [
    "https://example.invalid/a", "https://example.invalid/a/", "https://example.invalid/a/b",
    "https://example.invalid/a?x=1", "https://example.invalid/a#y", "Mehr: example.invalid/a.",
    "www.example.invalid/a", "HTTPS://Example.Invalid/a", "https://example.invalid:443/a",
    "[Beitrag](https://example.invalid/a/b)", "//example.invalid/a/b",
])
def test_marke_mit_pfad_erlaubt_nur_adressen_unter_dem_pfad(text):
    assert fa.fremd(text, MARKE) is False


@pytest.mark.parametrize("text", [
    "https://example.invalid/b", "https://example.invalid/ab", "https://example.invalid/", "https://example.invalid",
    "Mehr: example.invalid/b", "http://example.invalid/a", "https://example.invalid:8443/a", "//example.invalid/b",
    "www.example.invalid", "Mehr auf example.invalid.", "https://example.invalid/A",
    "https://example.invalid/b/a",
])
def test_marke_mit_pfad_alles_andere_ist_fremd(text):
    assert fa.fremd(text, MARKE) is True


@pytest.mark.parametrize("link", ["https://example.invalid", "https://example.invalid/"])
def test_marke_ohne_pfad_erlaubt_jeden_pfad_des_hosts(link):
    for text in ("https://example.invalid/b", "Mehr auf example.invalid.", "example.invalid/irgendwas",
                 "https://www.example.invalid/x?y=1", "[Seite](example.invalid/z)"):
        assert fa.fremd(text, link) is False, text
    for text in ("https://fremd.example.invalid", "https://example.invalid:8443/x", "http://example.invalid/x"):
        assert fa.fremd(text, link) is True, text


def test_marke_mit_port_und_schraegstrich_am_ende():
    link = "https://example.invalid:8443/a/"
    assert fa.fremd("https://example.invalid:8443/a/b", link) is False
    assert fa.fremd("https://example.invalid/a/b", link) is True


# ---------------------------------------------------------------- Haertung 2/1: am Server streng, im Arbeiter trennen

@pytest.mark.parametrize("text", ["Mehr auf fremd.Com", "Mehr auf fremd.De.", "Das war es.Info folgt morgen.",
                                  "Neu ist die App.Link und mehr.", "FREMD.COM"])
def test_schreibweise_der_endung_ist_keine_ausnahme(text):
    assert fa.fremd(text, MARKE) is True


@pytest.mark.parametrize("vorher, nachher", [
    ("Das war es.Info folgt morgen.", "Das war es. Info folgt morgen."),
    ("Neu ist die App.Link und mehr.", "Neu ist die App. Link und mehr."),
    ("Mehr auf fremd.Com", "Mehr auf fremd. Com"),
    ("Ende.Der Rest.Und mehr", "Ende. Der Rest. Und mehr"),
    ("Mehr: https://example.invalid/a/Bild.Jpg und gut.So", "Mehr: https://example.invalid/a/Bild.Jpg und gut. So"),
    ("[Mehr](https://example.invalid/a/Teil.Zwei).Danach", "[Mehr](https://example.invalid/a/Teil.Zwei). Danach"),
])
def test_punkt_trennen_setzt_ein_leerzeichen_ausser_in_der_eigenen_adresse(vorher, nachher):
    assert fa.punkt_trennen(vorher, MARKE) == nachher
    assert fa.punkt_trennen(nachher, MARKE) == nachher                     # zweimal ist wie einmal


@pytest.mark.parametrize("text", ["ASP.NET und Node.js", "z.B. so", "Muster GmbH & Co.KG", "EXAMPLE.COM", "9.30 Uhr",
                                  "Version 2.1.0", "Ende. Der Rest"])
def test_punkt_trennen_laesst_namen_und_abkuerzungen(text):
    assert fa.punkt_trennen(text, MARKE) == text


def test_nach_dem_trennen_ist_der_text_nicht_mehr_fremd():
    for text in ("Das war es.Info folgt morgen.", "Mehr auf fremd.Com"):
        assert fa.fremd(fa.punkt_trennen(text, MARKE), MARKE) is False


# ---------------------------------------------------------------- Haertung 3/1: Punkt-Segmente und Rueckstrich im Pfad

@pytest.mark.parametrize("pfad", ["/a/../b", "/a/%2e%2e/b", "/a/.%2e/b", "/a/..\\b", "/a/%2E%2E/b", "/a/./b",
                                  "/a/%252e%252e/b", "/a\\b", "/a/%5cb", "/a/%5Cb", "/a/..", "/a/.."])
def test_punkt_segmente_und_rueckstrich_sind_fremd(pfad):
    for vorne in ("https://example.invalid", "example.invalid", "//example.invalid"):
        assert fa.fremd(f"Mehr: {vorne}{pfad} lesen", MARKE) is True, vorne + pfad
    assert fa.fremd(f"Mehr: https://example.invalid{pfad}", "https://example.invalid") is True


# ---------------------------------------------------------------- Haertung 3/2: Unterstrich und Bindestrich am Rand

@pytest.mark.parametrize("text", [
    "Mehr: _fremd.com", "Mehr: fremd.com_", "Mehr: -fremd.com-", "Mehr: __fremd.com/x", "Mehr: a_b.fremd.com",
    "Mehr: a_b.fremd.com/x", "Mehr: mein_bericht.zip/x", "Mehr: mein_bericht.zip:8080", "Mehr: mein_bericht.zip?x",
    "Mehr: mein_bericht.zip#x", "Mehr: a.mein_bericht.zip", "Mehr: notes.md/x", "Mehr: a.notes.md",
])
def test_rand_zeichen_sind_kein_beweis_gegen_einen_host(text):
    assert fa.fremd(text, MARKE) is True


@pytest.mark.parametrize("text", ["Der Bericht liegt unter mein_bericht.zip im Teamordner.", "Siehe README.md.",
                                  "Lies setup.py und main.rs, dann build.sh."])
def test_einzelne_dateinamen_mit_gelisteter_endung_bleiben(text):
    assert fa.fremd(text, MARKE) is False


# ---------------------------------------------------------------- Haertung 3/3: Versionen und IPv4

@pytest.mark.parametrize("text", ["Mehr: 1.2.com", "Mehr: 1.2.com/x", "Mehr: 203.0.113.5/x", "Mehr: 203.0.113.5:8080",
                                  "Mehr: 203.0.113.5", "Mehr: v1.2.com", "Mehr: 1.2.final/x", "Mehr: 1.2.dev",
                                  "Mehr: 0x7f.0x0.0x0.0x1/x", "Mehr: 0177.0.0.1/x"])
def test_versionsausnahme_nur_ohne_rest_und_ip_ist_fremd(text):
    assert fa.fremd(text, MARKE) is True


@pytest.mark.parametrize("text", ["Neu in 2.1.0.", "Release v3.2.final ist da.", "Version 1.2.final folgt.",
                                  "Note 9.5/10.", "Kapitel 3.2.1 lesen."])
def test_versionen_bleiben(text):
    assert fa.fremd(text, MARKE) is False


# ---------------------------------------------------------------- Haertung 3/4: Host beginnt an jedem neuen Wort

@pytest.mark.parametrize("text", ["Infos/bit.ly/abc", "Mehr...bit.ly/abc", "und/fremd.com", "Ende.fremd.com/x",
                                  "(siehe fremd.com)", "x/y/fremd.com/z", "Mehr.bit.ly/abc"])
def test_host_nach_schraegstrich_oder_punkt_wird_geprueft(text):
    assert fa.fremd(text, MARKE) is True


@pytest.mark.parametrize("text", ["Mehr: example.invalid/a/b.com/c", "Mehr: https://example.invalid/a/notes.md",
                                  "Mehr: example.invalid/a/bericht.zip", "[Mehr](example.invalid/a/x.de)"])
def test_pfad_der_eigenen_adresse_schlaegt_nicht_selbst_an(text):
    assert fa.fremd(text, MARKE) is False


@pytest.mark.parametrize("text", ["Schreib an hallo@example.invalid", "https://x@example.invalid/a",
                                  "https://example.invalid@fremd.com/a", "example.invalid/a@fremd.com",
                                  "https://:@example.invalid/a", "https://example.invalid/a?an=x@y"])
def test_at_zeichen_ist_immer_fremd_auch_mit_eigenem_host(text):
    """Bewusst: eine E-Mail-Adresse und jeder Nutzerteil sind fremd, auch mit dem Host der Marke."""
    assert fa.fremd(text, MARKE) is True


# ---------------------------------------------------------------- Haertung 3: Gegenversuch (Umgehungen der Pruefung)

UMGEHUNGEN = [
    "FREMD.COM/x", "Fremd.Com", "https://FREMD.com",                                # Gross/Klein
    "fremd.xn--p1ai/x", "fremd.\u0440\u0444", "https://xn--fremd-9ua.com",           # Punycode und Unicode
    "fremd\u3002com/x", "fremd\uff0ecom", "fremd\uff61com/x", "https://fremd\u3002com",  # Unicode-Punkte
    "\uff46\uff52\uff45\uff4d\uff44.com", "\uff48\uff54\uff54\uff50\uff53://fremd.com",  # Vollbreite
    "https\uff1a//fremd.com",
    "https://example.invalid@fremd.com", "https://example.invalid:443@fremd.com/a",     # Nutzerteil
    "https://fremd.com@example.invalid/a", "https://example.invalid%40fremd.com/a",
    "fremd\u200b.com/x", "fre\u00admd.com", "fremd.\u200dcom", "\u2060fremd.com",      # unsichtbare Zeichen
    "https://fremd\u200b.com",
    "https://[::1]/a", "https://[2001:db8::1]/a", "//[::1]/a",                          # IPv6
    "https://3232235777/a", "https://0x7f000001/a", "https://127.1/a",                  # dezimal/hexadezimal
    "https:////fremd.com", "https:/fremd.com", "https:fremd.com", "https:\\\\fremd.com",  # Schraegstriche
    "https://example.invalid/a//fremd.com", "https://example.invalid//fremd.com",
    "https://example.invalid/a?weiter=https://fremd.com", "https://example.invalid/a?weiter=//fremd.com",
    "https://example.invalid/a?weiter=https%3A%2F%2Ffremd.com",
    "https://fremd%2Ecom/x", "https://example%2Einvalid/a", "https://ex%61mple.invalid/a",  # Prozent im Host
    "www.fremd.com", "WWW.fremd.com", "www1.fremd.com", "https://www.www.example.invalid/a",  # www.-Varianten
    "https://example.invalid.fremd.com/a", "example.invalid.fremd.com/a",                 # eigene als Unterdomain
    "https://fremd.example.invalid/a", "fremd.example.invalid/a", "https://wwwexample.invalid/a",  # umgekehrt
    "https://ex\u0430mple.invalid/a",                                                    # kyrillisches a
    "javascript:alert(1)", "JAVASCRIPT:x", "data:text/html,x", "Linkhttps:/fremd.com",   # andere Schemata
    "http://example.invalid/a", "https://example.invalid:8443/a", "wss://example.invalid/a",
    "<https://fremd.com>", "[x]( <https://fremd.com> )", "<a href='//fremd.com'>x</a>",  # Hüllen
    "fremd.com.", "fremd.com:", "fremd.com:8080/x", "\uff20fremd", "a@fremd\u3002com",
]


@pytest.mark.parametrize("text", UMGEHUNGEN)
def test_gegenversuch_umgehungen_schlagen_an(text):
    assert fa.fremd(f"Mehr: {text} jetzt", MARKE) is True
    assert fa.fremd(text, MARKE) is True


def test_gegenversuch_hat_mindestens_dreissig_faelle():
    assert len(UMGEHUNGEN) >= 30
