"""Tests der zwei Seiten: Auslieferung, Sicherheits-Koepfe, keine Fremd-Quellen."""
from __future__ import annotations

import re

import pytest

from spaces.zugang.dienst import WEB
from spaces.zugang.tests.hilfen import Welt

DATEIEN = ["verwaltung.html", "einladung.html", "verwaltung.js", "einladung.js", "stil.css"]


@pytest.fixture(scope="module")
def w() -> Welt:
    return Welt()


@pytest.mark.parametrize("pfad,art", [
    ("/verwaltung", "text/html"), ("/einladung", "text/html"), ("/web/verwaltung.js", "text/javascript"),
    ("/web/einladung.js", "text/javascript"), ("/web/stil.css", "text/css"),
])
def test_auslieferung_mit_koepfen(w, pfad, art):
    antwort = w.client.get(pfad)
    assert antwort.status_code == 200
    assert antwort.headers["content-type"].startswith(art)
    richtlinie = antwort.headers["content-security-policy"]
    assert "default-src 'self'" in richtlinie and "frame-ancestors 'none'" in richtlinie
    assert "unsafe" not in richtlinie
    assert antwort.headers["cache-control"] == "no-store"
    assert antwort.headers["x-content-type-options"] == "nosniff"
    assert antwort.headers["referrer-policy"] == "no-referrer"


@pytest.mark.parametrize("pfad", ["/web/dienst.py", "/web/..%2Fdienst.py", "/web/verwaltung.html", "/web/"])
def test_nur_die_drei_dateien(w, pfad):
    assert w.client.get(pfad).status_code == 404


@pytest.mark.parametrize("name", DATEIEN)
def test_keine_fremd_quellen_und_kein_dauerhafter_speicher(name):
    text = (WEB / name).read_text(encoding="utf-8")
    for verboten in ("http://", "https://", "//cdn", "localStorage", "sessionStorage", "document.cookie",
                     "innerHTML", "outerHTML", "insertAdjacentHTML", "eval(", "document.write"):
        assert verboten not in text, (name, verboten)


@pytest.mark.parametrize("name", ["verwaltung.html", "einladung.html"])
def test_seiten_ohne_eingebettetes_skript_oder_stil(name):
    text = (WEB / name).read_text(encoding="utf-8")
    assert re.findall(r"<script[^>]*>", text) == [f'<script src="/web/{name.replace(".html", ".js")}">']
    assert "<style" not in text and " style=" not in text and not re.search(r"\son\w+=", text)


def test_einladungsseite_ist_fuer_jeden_wert_dieselbe(w):
    assert w.client.get("/einladung").text == (WEB / "einladung.html").read_text(encoding="utf-8")
    assert w.client.get("/einladung/irgendwas").status_code == 404      # der Wert steht nie im Pfad


def test_jede_kennung_im_skript_gibt_es_auf_der_seite():
    for name in ("verwaltung", "einladung"):
        seite = (WEB / f"{name}.html").read_text(encoding="utf-8")
        skript = (WEB / f"{name}.js").read_text(encoding="utf-8")
        vorhanden = set(re.findall(r'id="([\w-]+)"', seite))
        benutzt = set(re.findall(r'\$\("([\w-]+)"\)', skript)) | set(re.findall(r'getElementById\("([\w-]+)"\)', skript))
        assert benutzt and benutzt <= vorhanden, (name, benutzt - vorhanden)


def test_jeder_weg_im_skript_ist_ein_weg_des_dienstes(w):
    wege = {r.path for r in w.app.routes}
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8") + (WEB / "einladung.js").read_text(encoding="utf-8")
    for anfang in set(re.findall(r'"(/v1/[a-z/]+)"', skript)):
        assert any(weg.startswith(anfang.rstrip("/")) for weg in wege), anfang


def test_verwaltung_kennt_den_eintritt_ueber_die_app():
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    assert "Angemeldet über die App" in skript
    assert "Die Anmeldung der App ist abgelaufen. Die App fragt gleich neu." in skript


def test_neue_organisation_braucht_keine_neue_anmeldung():
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    assert "bitte neu anmelden" not in skript
    assert "Organisation angelegt." in skript


def _funktion(skript: str, kopf: str) -> str:
    """Der Rumpf einer Funktion (oder eines Handlers) ab `kopf` bis zur naechsten Zeile, die mit zwei
    Leerzeichen und `}` beginnt."""
    anfang = skript.index(kopf)
    return skript[anfang:skript.index("\n  }", anfang)]


def test_im_app_modus_nie_das_anmeldeformular():
    # Das Zeichen app=1 (kein Geheimnis) kommt von der App. Das Formular steht verborgen in der Seite,
    # damit es auch nicht kurz aufblitzt; nur ohne Zeichen macht das Skript es sofort sichtbar.
    seite = (WEB / "verwaltung.html").read_text(encoding="utf-8")
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    assert re.search(r'<form id="anmelden"[^>]*\shidden[\s>]', seite)
    assert 'new URLSearchParams(location.search).get("app") === "1"' in skript
    assert re.search(r'\$\("anmelden"\)\.hidden = appZeichen;', skript)
    # nach einer gescheiterten Probe mit Zeichen: Meldung statt Formular
    assert "Der Zugangsdienst ist gerade nicht erreichbar. Den Reiter später erneut öffnen." in skript


def test_rennen_spaete_401_meldet_eine_frische_anmeldung_nicht_ab():
    # Entscheidend ist die Anmeldung, mit der die Anfrage ging, nicht die beim Eintreffen der Antwort.
    ruf = _funktion((WEB / "verwaltung.js").read_text(encoding="utf-8"), "async function ruf(")
    assert re.search(r"const gesendet = anmeldung;", ruf)
    assert re.search(r'"Bearer " \+ gesendet\.access_token', ruf)
    zeile = next(z for z in ruf.splitlines() if "abgemeldet(" in z)
    assert "gesendet" in zeile and "&& anmeldung)" not in zeile


def test_statuszeile_steht_vor_dem_laden():
    # Scheitert das Laden, darf der Reiter nicht "Nicht angemeldet." sagen.
    betreten = _funktion((WEB / "verwaltung.js").read_text(encoding="utf-8"), "async function betreten(")
    assert betreten.index('$("wer").textContent') < betreten.index("await ")


def test_organisation_angelegt_bleibt_stehen_wenn_das_nachladen_scheitert():
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    handler = skript[skript.index('$("org-neu").addEventListener'):]
    handler = handler[:handler.index("\n  });")]
    assert handler.index('melden("Organisation angelegt.", false)') < handler.index("await organisationenLaden()")
    assert '"Organisation angelegt. " + fehler.message' in handler


def test_verwaltung_ist_kein_ankreuzbarer_bereich():
    # "verwaltung" kommt nur ueber die Rolle; die Seite bietet es nie als Bereich an und sendet es nie mit.
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    assert 'const ROLLEN_BEREICH = "verwaltung";' in skript
    assert re.search(r"const ohneRolle = \(liste\) => liste\.filter\(\(b\) => b !== ROLLEN_BEREICH\);", skript)
    assert "orgBereiche = ohneRolle(daten.organization.bereiche);" in skript
    # Bereiche einer Organisation sind Chips statt Komma-Text: angeboten und gewaehlt nur ohne die Rolle.
    chips = _funktion(skript, "function bereichChips(")
    assert "ohneRolle(kennungen)" in chips and "ohneRolle(gewaehlt" in chips


def test_stil_setzt_hintergrund_und_schrift_selbst():
    # Ohne eigenen Hintergrund bleibt die Flaeche dahinter (z. B. der App-Reiter) hell, waehrend die
    # Schrift hell ist: weiss auf weiss. Die Seite setzt beides selbst, dunkel wie die App.
    stil = (WEB / "stil.css").read_text(encoding="utf-8")
    regel = re.search(r"(?m)^html\s*\{([^}]*)\}", stil)
    assert regel, "stil.css braucht eine Regel fuer html"
    assert re.search(r"background(-color)?\s*:\s*#0a0812\s*[;}]", regel.group(1) + ";")
    assert re.search(r"(?<![-\w])color\s*:\s*#f0e8ff\b", regel.group(1))


def _bereiche_tabelle(skript: str) -> dict[str, str]:
    """Die Tabelle BEREICHE aus verwaltung.js: Kennung -> Zeile."""
    anfang = skript.index("const BEREICHE = ")
    block = skript[anfang:skript.index("});", anfang)]
    return {m.group(1): m.group(0) for m in re.finditer(r'(?m)^\s+([a-z][a-z0-9_-]*): \{ name: "[^"]+", symbol: "[^"]+" \}', block)}


def test_bereiche_haben_namen_und_symbol():
    tabelle = _bereiche_tabelle((WEB / "verwaltung.js").read_text(encoding="utf-8"))
    for kennung in ("ideas", "sales", "marketing", "learning", "events", "abrechnung"):
        assert kennung in tabelle, kennung
    assert "verwaltung" not in tabelle


def test_organisationen_stehen_links():
    seite = (WEB / "verwaltung.html").read_text(encoding="utf-8")
    assert 'id="org-liste"' in seite and 'id="org-kopf"' in seite
    assert not re.search(r'<select[^>]*\bid="org"', seite)
    # was Teil 2 braucht: Unterreiter mit ihren Inhalten und die Chips mit Name und Symbol
    for kennung in ("reiter-mitglieder", "reiter-schluessel", "teil-mitglieder", "teil-schluessel"):
        assert f'id="{kennung}"' in seite, kennung
    assert "function bereichChips(kennungen, gewaehlt, { aendern" in (WEB / "verwaltung.js").read_text(encoding="utf-8")


def test_stil_ist_dunkel_wie_die_app():
    stil = (WEB / "stil.css").read_text(encoding="utf-8")
    assert re.search(r"color-scheme\s*:\s*dark\s*[;}]", stil)
    assert re.search(r"background(-color)?\s*:\s*#0a0812\b", stil)
