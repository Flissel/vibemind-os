"""Marketing-Oberflaeche, Marke (08.12.): oben das Markenblatt (Logo, Farben, Schriften, Stimme), darunter vier
Gruppen mit Stand "x von y" statt 16 gleicher Kaesten. Ohne Datenbank und ohne Modell: daten.* sind Attrappen,
Firmen und Inhalte sind erfunden; nichts geht hinaus.

WELCHE KAPUTTE FASSUNG FAENGT DAS?
-------------------------------------------------------------------------
Ein Abschnitt, der in keiner oder in zwei Gruppen steht; ein Stand, der falsch zaehlt oder bei fremden Typen
wirft; leere Punkte als eigene Kaesten ("Noch leer") statt einer Zeile je Gruppe; aufgeklappte Rechtsangaben;
Schriften als Kennung statt als Familienname; eine Marke ohne Profil, die die Seite umwirft; Text aus dem Profil,
der unmaskiert auf der Seite landet; deutsche Gruppennamen auf der englischen Seite.
"""
from __future__ import annotations

import re

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from spaces.marketing.api import oberflaeche
from spaces.marketing.api.oberflaeche import daten, huelle, marke, marke_ansicht, sprache
from spaces.marketing.claw.markenprofil import ABSCHNITT_REIHENFOLGE

KEY = "test-ui-schluessel-marke-seite"
H = {"Authorization": f"Bearer {KEY}"}
FIRMEN = [{"id": "alpha", "name": "Alpha GmbH", "aktiv": True}]
LOGO = "data:image/png;base64,iVBORw0KGgo="
SEITE = "/oberflaeche/marke"


def beispiel() -> dict:
    """Auftritt 4 von 5 (ohne Bildstil), Stimme 2 von 5, Inhalt 5 von 8, Recht 2 von 3."""
    return {
        "mandant": "alpha", "name": "Alpha GmbH", "laeuft": False, "auftraege": [],
        "spiegel": {"gestalt": {"akzent": "#c2185b", "flaeche": "#fce4ec", "logo": LOGO,
                                "schriften": {"anzeige": "playfair", "text": "dm-sans"}},
                    "stand": "2026-12-01", "gespiegelt_am": "2026-12-01T08:00:00", "fehler": None},
        "profil": {"werte": {"grund": "#ffffff", "text": "#111111", "stimme": "warm und ruhig",
                             "webseite": "https://beispiel.test"},
                   "abschnitte": {"Kurz gesagt": "Wir reparieren Räder.\nSchnell.", "Wer wir sind": "Eine Werkstatt.",
                                  "Menschen": "Zwei Leute.", "Zielgruppe": "Pendler.", "Angebote": "Reparatur.",
                                  "Ton": "Ruhig und klar.", "Wörter": "", "Bildstil": "  "}},
        "abschnitt_namen": list(ABSCHNITT_REIHENFOLGE),
        "pflichtteil": {"impressum": "Alpha GmbH, Beispielweg 1", "abmelde_hinweis": "Abmelden mit einem Klick.",
                        "vermittlerangaben": "  "},
    }


@pytest.fixture
def d(monkeypatch):
    monkeypatch.setenv(huelle.SCHLUESSEL_ENV, KEY)
    monkeypatch.setattr(daten, "firmen", lambda: FIRMEN)
    stand = {"marke": beispiel()}
    monkeypatch.setattr(daten, "marke", lambda m: stand["marke"])
    monkeypatch.setattr(daten, "einrichtungen", lambda: [])
    return stand


@pytest.fixture
def c():
    app = FastAPI()
    app.include_router(oberflaeche.router)
    return TestClient(app)


def _gruppen(roh: dict) -> dict:
    werte, _ = marke.formular_werte(roh)
    _, ab = marke.profil_quelle(roh)
    return {g["gruppe"]: g for g in marke_ansicht.stand(werte, ab, roh["pflichtteil"], True)}


def _gruppe_html(text: str, schluessel: str) -> str:
    return text.split(f'id="gruppe-{schluessel}"', 1)[1].split("</section>", 1)[0]


# --- Modell -------------------------------------------------------------------------------------

def test_jeder_abschnitt_in_genau_einer_gruppe():
    abschnitte = [a for _, _, liste in marke_ansicht.GRUPPEN for a in liste]
    assert len(abschnitte) == len(set(abschnitte)) and set(abschnitte) == set(ABSCHNITT_REIHENFOLGE)
    felder = [f for _, liste, _ in marke_ansicht.GRUPPEN for f in liste]
    assert len(felder) == len(set(felder)) and set(felder) == set(marke.WERTE)
    assert [g for g, _, _ in marke_ansicht.GRUPPEN] == ["auftritt", "stimme", "inhalt", "recht"]


def test_stand_zaehlt():
    g = _gruppen(beispiel())
    assert (g["auftritt"]["fertig"], g["auftritt"]["gesamt"]) == (4, 5)
    offen = [p["schluessel"] for p in g["auftritt"]["punkte"] if not p["gefuellt"]]
    assert offen == ["Bildstil"]
    assert [p["art"] for p in g["auftritt"]["punkte"]] == ["logo", "farben", "schriften", "abschnitt", "wert"]
    assert [p["im_blatt"] for p in g["auftritt"]["punkte"]] == [True, True, True, False, True]
    assert [p["im_blatt"] for p in g["stimme"]["punkte"]] == [False, False, False, False, True]
    assert not any(p["im_blatt"] for s in ("inhalt", "recht") for p in g[s]["punkte"])
    assert (g["stimme"]["fertig"], g["stimme"]["gesamt"]) == (2, 5)
    assert (g["inhalt"]["fertig"], g["inhalt"]["gesamt"]) == (5, 8)
    assert (g["recht"]["fertig"], g["recht"]["gesamt"]) == (2, 3)
    assert marke_ansicht.vollstaendig(list(g.values())) == (13, 21)
    # Vermittlerangaben zaehlen nur, wenn sie da sind
    roh = beispiel()
    roh["pflichtteil"]["vermittlerangaben"] = "Registriert unter 123"
    g = _gruppen(roh)
    assert (g["recht"]["fertig"], g["recht"]["gesamt"]) == (3, 4)


def test_stand_wirft_nie():
    gruppen = marke_ansicht.stand(None, [], "x", None)
    assert [g["gruppe"] for g in gruppen] == ["auftritt", "stimme", "inhalt", "recht"]
    assert all(not p["gefuellt"] for g in gruppen for p in g["punkte"])
    assert [(g["fertig"], g["gesamt"]) for g in gruppen] == [(0, 5), (0, 5), (0, 8), (0, 3)]
    fremd = marke_ansicht.stand({"akzent": 7, "webseite": ["x"]}, {"Ton": None, "Bildstil": 3},
                                {"impressum": {"a": 1}}, True)
    assert sum(g["fertig"] for g in fremd) == 1                  # nur das Logo
    assert marke_ansicht.vollstaendig([]) == (0, 0)


def test_ungueltige_werte_zaehlen_nicht(c, d):
    def gefuellt(werte: dict) -> dict:
        auftritt = marke_ansicht.stand(werte, {}, {}, False)[0]
        return {p["schluessel"]: p["gefuellt"] for p in auftritt["punkte"]}
    # Farbe nur nach der Regel von huelle.farbfeld, Schrift nur als bekannte Kennung
    assert gefuellt({"akzent": "red", "schrift_anzeige": "inter", "schrift_text": "<b>"}) == {
        "logo": False, "farben": False, "schriften": False, "Bildstil": False, "webseite": False}
    erkannt = gefuellt({"akzent": " #C2185B ", "schrift_text": "dm-sans"})
    assert erkannt["farben"] and erkannt["schriften"]
    roh = beispiel()
    roh["spiegel"]["gestalt"] = {"akzent": "red", "schriften": {"anzeige": "inter"}}
    d["marke"] = roh
    r = c.get(SEITE, headers=H)
    auftritt = _gruppe_html(r.text, "auftritt")
    assert '<span class="stand">1 von 5</span>' in auftritt                    # nur die Webseite
    offen = auftritt.split('<p class="offen">', 1)[1]
    assert "Logo" in offen and "Farben" in offen and "Schriften" in offen
    blatt = r.text.split('class="markenblatt"', 1)[1].split("</section>", 1)[0]
    assert "inter" not in blatt and 'fill="red"' not in r.text


# --- Seite --------------------------------------------------------------------------------------

def test_seite_zeigt_markenblatt_und_vier_gruppen(c, d):
    r = c.get(SEITE, headers=H)
    assert r.status_code == 200
    assert r.text.count('class="markenblatt"') == 1 and r.text.count('class="gruppe"') == 4
    blatt = r.text.split('class="markenblatt"', 1)[1].split("</section>", 1)[0]
    assert "Playfair Display" in blatt and "DM Sans" in blatt and "playfair" not in blatt
    assert blatt.count('class="farbe-gross"') == 4 and 'fill="#c2185b"' in blatt and "#fce4ec" in blatt
    assert f'<img src="{LOGO}"' in blatt and "warm und ruhig" in blatt and "https://beispiel.test" in blatt
    assert "<a href=\"https://beispiel.test" not in r.text                     # Webseite als Text, kein Link
    assert "Stand: 2026-12-01" in blatt
    assert '<span class="stand">4 von 5</span>' in _gruppe_html(r.text, "auftritt")
    assert '<span class="stand">5 von 8</span>' in _gruppe_html(r.text, "inhalt")
    assert 'class="karten"' not in r.text and "Noch leer" not in r.text
    assert r.text.index('class="markenblatt"') < r.text.index('id="gruppe-auftritt"') \
        < r.text.index('id="gruppe-stimme"') < r.text.index('id="gruppe-inhalt"') < r.text.index('id="gruppe-recht"')
    assert "Wir reparieren Räder.<br>Schnell." in _gruppe_html(r.text, "inhalt")
    for technisch in ("schrift_anzeige", "zweitfarbe", "abmelde_hinweis", "vermittlerangaben", ">akzent<"):
        assert technisch not in r.text.split("<form", 1)[0] + r.text.split("</form>")[-1]


def test_leeres_je_gruppe_in_einer_zeile(c, d):
    r = c.get(SEITE, headers=H)
    for schluessel in ("auftritt", "stimme", "inhalt", "recht"):
        assert _gruppe_html(r.text, schluessel).count('<p class="offen">') == 1, schluessel
    stimme = _gruppe_html(r.text, "stimme").split('<p class="offen">', 1)[1].split("</p>", 1)[0]
    assert stimme.startswith("Noch offen: ") and "→" in stimme
    assert huelle.e("Do & Don'ts") in stimme and "Wörter" in stimme and "Ton" not in stimme
    # eine vollstaendige Gruppe hat keine solche Zeile
    roh = beispiel()
    roh["profil"]["abschnitte"].update({n: "Text" for n in ABSCHNITT_REIHENFOLGE})
    roh["pflichtteil"]["abmelde_hinweis"] = "Abmelden mit einem Klick."
    d["marke"] = roh
    r = c.get(SEITE, headers=H)
    for schluessel in ("auftritt", "stimme", "inhalt", "recht"):
        assert 'class="offen"' not in _gruppe_html(r.text, schluessel), schluessel
    assert '<span class="stand">5 von 5</span>' in _gruppe_html(r.text, "auftritt")


def test_rechtsangaben_eingeklappt(c, d):
    r = c.get(SEITE, headers=H)
    recht = _gruppe_html(r.text, "recht")
    assert '<details class="aufklapp recht">' in recht and '<details class="aufklapp recht" open' not in recht
    assert "Alpha GmbH, Beispielweg 1" in recht.split('<details class="aufklapp recht">', 1)[1]


def _summary(text: str) -> str:
    return _gruppe_html(text, "recht").split("<summary>", 1)[1].split("</summary>", 1)[0]


def test_rechtsangaben_ueberschrift_nur_pflichtteil(c, d):
    # Pflichtteil vollstaendig, nur der Profil-Abschnitt "Kontakt und Impressum" fehlt
    r = c.get(SEITE, headers=H)
    assert _summary(r.text) == "Rechtsangaben ansehen (vollständig)"
    recht = _gruppe_html(r.text, "recht")
    assert '<span class="stand">2 von 3</span>' in recht
    assert "Kontakt und Impressum" in recht.split('<p class="offen">', 1)[1]
    c.cookies.set(sprache.COOKIE, "en")
    assert _summary(c.get(SEITE, headers=H).text) == "Show legal details (complete)"
    # Impressum fehlt: die Ueberschrift nennt es
    roh = beispiel()
    roh["pflichtteil"]["impressum"] = ""
    d["marke"] = roh
    assert _summary(c.get(SEITE, headers=H).text) == "Show legal details (missing: Imprint)"
    c.cookies.set(sprache.COOKIE, "de")
    assert _summary(c.get(SEITE, headers=H).text) == "Rechtsangaben ansehen (es fehlt: Impressum)"


def test_auftritt_wiederholt_das_markenblatt_nicht(c, d):
    roh = beispiel()
    roh["profil"]["abschnitte"].update({n: "Text" for n in ABSCHNITT_REIHENFOLGE})
    d["marke"] = roh
    r = c.get(SEITE, headers=H)
    auftritt = _gruppe_html(r.text, "auftritt")
    assert auftritt.count('class="vorhanden"') == 1
    assert '<p class="vorhanden">Im Markenblatt: Logo, Farben, Schriften, Webseite</p>' in auftritt
    assert re.search(r"#[0-9A-Fa-f]{6}", auftritt) is None
    for wiederholt in ("Playfair Display", "DM Sans", "https://beispiel.test", "<dt>Logo", "<dt>Farben"):
        assert wiederholt not in auftritt, wiederholt
    assert "<dt>Bildstil</dt>" in auftritt                                  # Textpunkte bleiben
    stimme = _gruppe_html(r.text, "stimme")
    assert '<p class="vorhanden">Im Markenblatt: Sprechstimme</p>' in stimme and "warm und ruhig" not in stimme
    assert "<dt>Ton</dt>" in stimme
    blatt = r.text.split('class="markenblatt"', 1)[1].split("</section>", 1)[0]
    for gezeigt in ("Playfair Display", "DM Sans", "https://beispiel.test", "#c2185b", "warm und ruhig", LOGO):
        assert gezeigt in blatt, gezeigt
    # nur die gefuellten werden genannt, offene stehen weiter in "Noch offen"
    roh["spiegel"]["gestalt"].pop("logo")
    roh["profil"]["werte"]["webseite"] = ""
    r = c.get(SEITE, headers=H)
    auftritt = _gruppe_html(r.text, "auftritt")
    assert '<p class="vorhanden">Im Markenblatt: Farben, Schriften</p>' in auftritt
    assert "Logo, Webseite" in auftritt.split('<p class="offen">', 1)[1]
    c.cookies.set(sprache.COOKIE, "en")
    auftritt = _gruppe_html(c.get(SEITE, headers=H).text, "auftritt")
    assert '<p class="vorhanden">On the brand sheet: Colours, Fonts</p>' in auftritt
    d["marke"] = {}
    assert 'class="vorhanden"' not in c.get(SEITE, headers=H).text


def test_marke_ohne_profil_laedt(c, d):
    for roh in ({"name": "Beta AG"}, {}, {"spiegel": "kaputt", "profil": [], "pflichtteil": None,
                                         "abschnitt_namen": "x", "profil_hinweise": None}):
        d["marke"] = roh
        r = c.get(SEITE, headers=H)
        assert r.status_code == 200 and "Noch kein Branding" in r.text
        assert r.text.count('class="gruppe"') == 4 and r.text.count('<p class="offen">') == 4
        assert '<span class="stand">0 von 5</span>' in _gruppe_html(r.text, "auftritt")
        assert '<details class="aufklapp recht"' not in r.text                  # nichts zum Aufklappen


def test_name_und_text_maskiert(c, d):
    roh = beispiel()
    roh["name"] = "<b>Alpha</b>"
    roh["profil"]["abschnitte"]["Kurz gesagt"] = "<script>x</script>"
    roh["profil"]["werte"]["stimme"] = '"><img src=x>'
    roh["profil"]["werte"]["webseite"] = "javascript:alert(1)<i>"
    roh["pflichtteil"]["impressum"] = "<u>Impressum</u>"
    roh["spiegel"]["gestalt"]["logo_dunkel"] = "javascript:alert(1)"
    roh["profil_hinweise"] = ["<em>Hinweis</em>"]
    d["marke"] = roh
    r = c.get(SEITE, headers=H)
    assert r.status_code == 200
    assert "<script>x</script>" not in r.text and "&lt;script&gt;x&lt;/script&gt;" in r.text
    for roh_text in ("<b>Alpha</b>", "<img src=x>", "<i>", "<u>Impressum</u>", "<em>Hinweis</em>"):
        assert roh_text not in r.text, roh_text
    assert 'src="javascript:' not in r.text and " style=" not in r.text


def test_englisch(c, d):
    c.cookies.set(sprache.COOKIE, "en")
    r = c.get(SEITE, headers=H)
    assert r.status_code == 200 and "Brand sheet" in r.text
    assert "Look" in _gruppe_html(r.text, "auftritt") and "Legal and contact" in _gruppe_html(r.text, "recht")
    assert '<span class="stand">4 of 5</span>' in _gruppe_html(r.text, "auftritt")
    assert "Still missing: " in _gruppe_html(r.text, "inhalt")
    for deutsch in ("Markenblatt", "Auftritt", "Recht und Kontakt", ">Inhalt<", "Noch offen", " von 5<"):
        assert deutsch not in r.text, deutsch


def test_einrichtung_zeigt_die_neue_ansicht(c, d, monkeypatch):
    monkeypatch.setattr(daten, "einrichtungen", lambda: [{"id": "neu-1", "name": "Beispiel Werkstatt"}])
    r = c.get(f"{SEITE}?einrichtung=neu-1", headers=H)
    assert r.status_code == 200 and 'class="markenblatt"' in r.text and r.text.count('class="gruppe"') == 4


def test_texte_beider_sprachen():
    assert set(marke_ansicht.TEXTE["de"]) == set(marke_ansicht.TEXTE["en"])
    assert marke_ansicht in oberflaeche.MODULE_MIT_TEXTEN
