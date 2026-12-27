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

import html
import re

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from spaces.marketing.api import oberflaeche
from spaces.marketing.api.oberflaeche import daten, huelle, marke, marke_ansicht, sprache
from spaces.marketing.claw import einrichtung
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


def test_reiter_zahl_auf_dem_profil(c, d, monkeypatch):
    """Der Reiter "Diese Marke" liest bei jedem Aufruf die Liste aller Marken (Zahl am Reiter "Alle Marken"). Die
    Attrappe aus conftest liefert eine leere Liste, eigene Attrappen gewinnen; ein Lesefehler kostet nur die Zahl."""
    def _reiter(text: str) -> str:
        return text.split('<nav class="reiter"', 1)[1].split("</nav>", 1)[0]
    r = c.get(SEITE, headers=H)
    assert r.status_code == 200 and ">Alle Marken (0)</a>" in _reiter(r.text)
    monkeypatch.setattr(daten, "marken_alle", lambda: [{"id": "alpha", "name": "Alpha GmbH", "aktiv": True},
                                                       {"id": "beta", "name": "Beispiel Werkstatt", "aktiv": False}])
    assert ">Alle Marken (2)</a>" in _reiter(c.get(SEITE, headers=H).text)

    def _weg():
        raise daten.DatenFehler("nicht_erreichbar")
    monkeypatch.setattr(daten, "marken_alle", _weg)
    r = c.get(SEITE, headers=H)
    assert r.status_code == 200 and ">Alle Marken</a>" in _reiter(r.text) and r.text.count('class="gruppe"') == 4


def test_texte_beider_sprachen():
    assert set(marke_ansicht.TEXTE["de"]) == set(marke_ansicht.TEXTE["en"])
    assert marke_ansicht in oberflaeche.MODULE_MIT_TEXTEN


# --- Von Hand aendern je Gruppe (Task 4) --------------------------------------------------------
# Das lange Formular (14 Textfelder, 8 Werte) ist weg. Jede Gruppe hat leise "Von Hand ändern" mit nur ihren
# Feldern. Die API (/api/pult/marke/bearbeiten) erwartet das GANZE Formular und fuellt fehlende Abschnitte mit
# leerem Text: der Server setzt deshalb den jetzigen Stand zusammen und ueberschreibt nur die Felder der Gruppe.
# Faengt: ein Teilformular, das die anderen Abschnitte loescht; ein fremdes Feld, das mitgeht; ein Auftrag ohne
# Aenderung; ein Formular in der Einrichtung; das lange Formular, das wieder auftaucht.

def _ab(name: str) -> str:
    return f"ab{ABSCHNITT_REIHENFOLGE.index(name)}"


def _felder(text: str) -> dict:
    """Alle Felder des Bearbeiten-Formulars, wie ein Browser sie (ohne Knopf) schicken wuerde."""
    teil = text.split(f'action="{SEITE}/bearbeiten"', 1)[1].split("</form>", 1)[0]
    werte = {n: html.unescape(v) for n, v in re.findall(r'<input[^>]* name="([^"]+)" value="([^"]*)"', teil)}
    for n, v in re.findall(r'<textarea name="([^"]+)"[^>]*>(.*?)</textarea>', teil, flags=re.S):
        werte[n] = html.unescape(v)
    for n, auswahl in re.findall(r'<select name="([^"]+)">(.*?)</select>', teil, flags=re.S):
        gewaehlt = re.search(r'<option value="([^"]*)" selected>', auswahl)
        werte[n] = html.unescape(gewaehlt.group(1)) if gewaehlt else ""
    return werte


@pytest.fixture
def auftraege(monkeypatch):
    liste: list[tuple] = []
    monkeypatch.setattr(daten, "marke_bearbeiten", lambda m, formular: liste.append((m, formular)) or "auftrag-1")
    return liste


def _post(c, werte: dict):
    return c.post(f"{SEITE}/bearbeiten", headers=H, data=werte, follow_redirects=False)


def test_gruppe_formular_zeigt_nur_ihre_felder(c, d):
    r = c.get(f"{SEITE}?aendern=stimme", headers=H)
    assert r.status_code == 200 and r.text.count(f'action="{SEITE}/bearbeiten"') == 1
    stimme = _gruppe_html(r.text, "stimme")
    assert 'name="gruppe" value="stimme"' in stimme and 'name="stimme" value="warm und ruhig"' in stimme
    eigene = {_ab(n) for n in ("Ton", "Wörter", "Do & Don'ts", "Stimme")}
    assert set(re.findall(r'name="(ab\d+)"', r.text)) == eigene
    assert 'name="akzent"' not in r.text and '<select name="schrift_' not in r.text
    for n in [n for s, _, liste in marke_ansicht.GRUPPEN if s == "inhalt" for n in liste]:
        assert f'name="{_ab(n)}"' not in r.text, n
    assert "Ruhig und klar.</textarea>" in stimme                             # vorbefuellt
    # das Formular steht statt der Anzeige; die anderen Gruppen haben den leisen Verweis
    assert 'class="offen"' not in stimme and 'class="vorhanden"' not in stimme and "Von Hand ändern" not in stimme
    assert "An den Assistenten geben" in stimme and f'<a class="knopf leise" href="{SEITE}#gruppe-stimme">' in stimme
    for s in ("auftritt", "inhalt", "recht"):
        verweis = f'<a class="knopf leise" href="{SEITE}?aendern={s}#gruppe-{s}">Von Hand ändern</a>'
        assert verweis in _gruppe_html(r.text, s), s
    assert 'class="offen"' in _gruppe_html(r.text, "inhalt")


def test_auftritt_und_recht_formular(c, d):
    r = c.get(f"{SEITE}?aendern=auftritt", headers=H)
    werte = _felder(r.text)
    assert set(werte) == {"csrf", "gruppe", "akzent", "zweitfarbe", "grund", "text", "schrift_anzeige",
                          "schrift_text", "webseite", _ab("Bildstil")}                  # kein Logo-Feld
    assert werte["akzent"] == "#c2185b" and werte["schrift_anzeige"] == "playfair" and werte["grund"] == "#ffffff"
    assert werte["webseite"] == "https://beispiel.test" and werte["gruppe"] == "auftritt"
    r = c.get(f"{SEITE}?aendern=recht", headers=H)
    recht = _gruppe_html(r.text, "recht")
    assert set(_felder(r.text)) == {"csrf", "gruppe", _ab("Kontakt und Impressum")}
    assert "Rechtsangaben" in recht and "Beleg" in recht and "<details" not in recht
    c.cookies.set(sprache.COOKIE, "en")
    r = c.get(SEITE, headers=H)
    assert ">Change by hand</a>" in r.text and "Von Hand" not in r.text
    assert "Send to the assistant" in c.get(f"{SEITE}?aendern=inhalt", headers=H).text


def test_aendern_einer_gruppe_laesst_andere_unberuehrt(c, d, auftraege):
    roh = beispiel()
    roh["profil"]["abschnitte"] = {n: f"Text {i}: {n}" for i, n in enumerate(ABSCHNITT_REIHENFOLGE)}
    d["marke"] = roh
    vorher_werte, vorher_ab = marke.formular_werte(roh)
    werte = _felder(c.get(f"{SEITE}?aendern=stimme", headers=H).text)
    werte[_ab("Ton")] = "Neu:\r\nkurz und herzlich.  "
    werte["akzent"] = "#000000"                                   # fremdes Feld (Auftritt): wird ignoriert
    werte[_ab("Kurz gesagt")] = "Fremd"                           # fremder Abschnitt (Inhalt): wird ignoriert
    r = _post(c, werte)
    assert r.status_code == 303 and r.headers["location"] == f"{SEITE}?gesendet=1"
    (firma, formular), = auftraege
    assert firma == "alpha" and set(formular) == set(marke.WERTE) | {"abschnitte"}
    assert list(formular["abschnitte"]) == list(ABSCHNITT_REIHENFOLGE)          # alle 14
    assert formular["abschnitte"] == {**vorher_ab, "Ton": "Neu:\nkurz und herzlich."}
    assert formular["abschnitte"]["Kurz gesagt"] == "Text 0: Kurz gesagt"
    assert {n: formular[n] for n in marke.WERTE} == vorher_werte
    assert formular["akzent"] == "#c2185b" and formular["stimme"] == "warm und ruhig"
    from spaces.marketing.api import marke as api_marke                    # die API nimmt es so an
    assert api_marke._formular(formular)["abschnitte"] == formular["abschnitte"]


def test_unveraendert_legt_keinen_auftrag_an(c, d, auftraege):
    for s, _, _ in marke_ansicht.GRUPPEN:
        werte = _felder(c.get(f"{SEITE}?aendern={s}", headers=H).text)
        assert werte["gruppe"] == s
        r = _post(c, werte)
        assert r.status_code == 303 and r.headers["location"] == f"{SEITE}?unveraendert=1", s
    werte = _felder(c.get(f"{SEITE}?aendern=auftritt", headers=H).text)
    assert _post(c, {**werte, "akzent": "#C2185B"}).headers["location"] == f"{SEITE}?unveraendert=1"  # gross/klein
    assert auftraege == []


def test_unbekannte_gruppe_422(c, d, auftraege):
    werte = _felder(c.get(f"{SEITE}?aendern=auftritt", headers=H).text)
    for gruppe in ("logo", "", "Auftritt", None):
        daten_ = {**werte, "akzent": "#000000"}
        if gruppe is None:
            daten_.pop("gruppe")
        else:
            daten_["gruppe"] = gruppe
        r = _post(c, daten_)
        assert r.status_code == 422 and "Diesen Bereich gibt es nicht" in r.text, gruppe
    assert auftraege == []
    # ?aendern mit unbekannter Gruppe zeigt einfach die Seite
    r = c.get(f"{SEITE}?aendern=logo", headers=H)
    assert r.status_code == 200 and "<form" in r.text and f'action="{SEITE}/bearbeiten"' not in r.text
    assert r.text.count(">Von Hand ändern</a>") == 4


def test_zu_langer_abschnitt_422(c, d, auftraege):
    werte = _felder(c.get(f"{SEITE}?aendern=inhalt", headers=H).text)
    r = _post(c, {**werte, _ab("Angebote"): "x" * 8001})
    assert r.status_code == 422 and "Angebote, höchstens 8000 Zeichen" in r.text
    werte = _felder(c.get(f"{SEITE}?aendern=auftritt", headers=H).text)
    r = _post(c, {**werte, "webseite": "https://beispiel.test/" + "x" * 300})
    assert r.status_code == 422 and "Webseite, höchstens 300 Zeichen" in r.text
    assert auftraege == []


def test_kein_langes_formular_mehr(c, d):
    for adresse in (SEITE, f"{SEITE}?neu=profil"):                           # alter Verweis: normale Ansicht
        r = c.get(adresse, headers=H)
        assert r.status_code == 200 and r.text.count('class="gruppe"') == 4, adresse
        # der Abschnitt Unterlagen (09.12.) hat sein eigenes Feld "Text einfügen"; gemeint ist das Profilformular
        ohne_unterlagen = re.sub(r'<section class="gruppe unterlagen".*?</section>', "", r.text, flags=re.S)
        assert "<textarea" not in ohne_unterlagen and f'action="{SEITE}/bearbeiten"' not in r.text
        assert 'id="neu-profil"' not in r.text and "Profil bearbeiten" not in r.text
        assert f'href="{SEITE}?neu=profil"' not in r.text
        assert r.text.count(">Von Hand ändern</a>") == 4


def test_gruppe_formular_maskiert(c, d):
    roh = beispiel()
    roh["profil"]["abschnitte"]["Kurz gesagt"] = "</textarea><script>x</script>"
    roh["profil"]["werte"]["webseite"] = '"><img src=x>'
    d["marke"] = roh
    for s in ("inhalt", "auftritt"):
        r = c.get(f"{SEITE}?aendern={s}", headers=H)
        assert "<script>x</script>" not in r.text and "<img src=x>" not in r.text and " style=" not in r.text
    assert _felder(c.get(f"{SEITE}?aendern=inhalt", headers=H).text)[_ab("Kurz gesagt")] == \
        "</textarea><script>x</script>"


def test_einrichtung_hat_kein_von_hand_aendern(c, d, monkeypatch):
    monkeypatch.setattr(daten, "einrichtungen", lambda: [{"id": "neu-1", "name": "Beispiel Werkstatt"}])
    for adresse in (f"{SEITE}?einrichtung=neu-1", f"{SEITE}?einrichtung=neu-1&aendern=stimme"):
        r = c.get(adresse, headers=H)
        assert r.status_code == 200 and r.text.count('class="gruppe"') == 4, adresse
        assert "Von Hand ändern" not in r.text and f'href="{SEITE}?aendern=' not in r.text
        assert f'action="{SEITE}/bearbeiten"' not in r.text and 'name="gruppe"' not in r.text
        assert 'class="offen"' in _gruppe_html(r.text, "stimme")              # die Anzeige bleibt


# --- Einrichtung: Fortschritt und klare Worte (Task 7) ------------------------------------------
# Der Kopf einer Einrichtung zeigt "n von 6 fertig" mit Balken, je Schritt Haken oder Kreis und was fehlt in
# Worten. Schritt 7 (Zusammenfassung und Bestaetigung) ist der Knopf "Marke anlegen": nie gezaehlt, nie gelistet.
# Faengt: technische Feldnamen auf der Seite; Schritt 7 in Zahl oder Liste; eine zweite Zaehlregel neben der Liste
# aller Marken; ein Balken mit style-Attribut oder Breite ausserhalb der Grenzen; ein Stand fremden Typs, der die
# Seite umwirft; unbekannte Namen, die verschwinden oder unmaskiert landen; eine geaenderte Anlegen-Regel.

EIN = "neu-1"


def _kopf(text: str) -> str:
    return text.split('<section class="karte einrichtung">', 1)[1].split("</section>", 1)[0]


def _liste(text: str) -> str:
    return _kopf(text).split('<ol class="einrichtung-schritte">', 1)[1].split("</ol>", 1)[0]


def _worte(teil: str) -> str:
    """Nur der Text (Tags weg, Maskierung bleibt): so liest der Betreiber die Zeile."""
    return re.sub(r"<[^>]+>", "", teil)


def _einrichtung(c, d, monkeypatch, stand, **mehr) -> str:
    monkeypatch.setattr(daten, "einrichtungen", lambda: [{"id": EIN, "name": "Probe Bäckerei"}])
    d["marke"] = {"name": "Probe Bäckerei", "einrichtung": "laeuft", "laeuft": False, "auftraege": [],
                  "einrichtung_stand": stand, **mehr}
    r = c.get(f"{SEITE}?einrichtung={EIN}", headers=H)
    assert r.status_code == 200
    return r.text


def _echter_stand(**pflichtteil) -> dict:
    """Wie die API (claw.einrichtung.stand): Name und Webseite da, Wer und was da, sonst alles offen -> 2 von 6."""
    profil = {"werte": {"webseite": "https://probe.test"}, "abschnitte": {n: "Text" for n in einrichtung.FELDER[3]}}
    return einrichtung.stand("Probe Bäckerei", profil, False, pflichtteil, {})


def _stand(*schritte: tuple) -> dict:
    """Schritte als (nr, erledigt, offen); Titel wie die API."""
    titel = dict(einrichtung.SCHRITTE)
    return {"schritte": [{"nr": nr, "titel": titel.get(nr, "?"), "erledigt": fertig, "offen": offen}
                         for nr, fertig, offen in schritte], "naechster": 2, "abschliessbar": False}


def test_fortschritt_zaehlt_ohne_bestaetigung(c, d, monkeypatch):
    stand = _echter_stand()
    assert [s["nr"] for s in stand["schritte"]] == [1, 2, 3, 4, 5, 6, 7]
    text = _einrichtung(c, d, monkeypatch, stand)
    kopf = _kopf(text)
    assert "2 von 6 fertig</p>" in kopf and '<p class="fortschritt"><span class="balken"><svg' in kopf
    liste = _liste(text)
    assert liste.count("<li") == 6
    assert "✓ Name und Webseite" in liste and "✓ Wer und was" in liste
    assert "○ Pflichtangaben für Newsletter" in liste and "○ Aussehen" in liste and "○ Belege" in liste
    assert "Zusammenfassung und Bestätigung" not in text and "bestaetigung" not in text
    assert "Schritt 2 von" not in text and "Schritt 7" not in text
    assert marke.einrichtung_fortschritt(stand) == (2, 6)


def test_offenes_in_klaren_worten(c, d, monkeypatch):
    stand = _stand((1, True, []), (2, False, ["impressum", "vermittler", "schrift_anzeige"]),
                   (7, False, ["bestaetigung"]))
    text = _einrichtung(c, d, monkeypatch, stand)
    liste = _liste(text)
    assert "○ Pflichtangaben für Newsletter – es fehlt: Impressum, Frage: Vermittler ja oder nein, Schrift für " \
           "Überschriften" in _worte(liste)
    assert "schrift_anzeige" not in text and "bestaetigung" not in text
    assert "1 von 2 fertig" in _kopf(text)
    # jeder Name der API in Worten, kein technischer Name in der Liste
    namen = list(marke.OFFEN_NAMEN)
    assert set(namen) == {"name", "webseite", "impressum", "abmelde_hinweis", "vermittler", "vermittlerangaben",
                          "akzent", "zweitfarbe", "grund", "text", "schrift_anzeige", "schrift_text", "logo"}
    liste = _liste(_einrichtung(c, d, monkeypatch, _stand((4, False, namen))))
    for name in namen:
        assert re.search(rf"\b{name}\b", liste) is None, name
    for wort in ("Name", "Webseite", "Abmeldehinweis", "Vermittlerangaben", "Akzentfarbe", "Flächenfarbe",
                 "Grundfarbe", "Textfarbe", "Schrift für Text", "Logo"):
        assert wort in liste, wort
    # Abschnittsnamen bleiben, wie sie sind
    liste = _liste(_einrichtung(c, d, monkeypatch, _stand((5, False, ["Ton", "Do & Don'ts"]))))
    assert "○ Stimme – es fehlt: Ton, " + huelle.e("Do & Don'ts") in _worte(liste)


def test_unbekanntes_offenes_bleibt_sichtbar(c, d, monkeypatch):
    stand = _stand((3, False, ["zauberfeld", "<b>neu</b>", 7, None, "impressum"]))
    text = _einrichtung(c, d, monkeypatch, stand)
    liste = _liste(text)
    assert "es fehlt: zauberfeld, &lt;b&gt;neu&lt;/b&gt;, Impressum" in liste
    assert "<b>neu</b>" not in text
    # erledigte Schritte nennen nichts, ein offener ohne Liste nur seinen Titel
    liste = _liste(_einrichtung(c, d, monkeypatch, _stand((1, True, ["webseite"]), (4, False, []))))
    assert "es fehlt" not in liste and "✓ Name und Webseite</li>" in liste and "○ Aussehen</li>" in liste


def _balken(text: str) -> tuple[int, int]:
    svg = _kopf(text).split('<span class="balken">', 1)[1].split("</svg>", 1)[0]
    grund = re.search(r'<rect class="balken-grund"[^>]* width="(\d+)"', svg)
    voll = re.search(r'<rect class="balken-voll"[^>]* width="(\d+)"', svg)
    assert svg.count("<rect") == 2 and grund and voll
    return int(voll.group(1)), int(grund.group(1))


def test_balken_ohne_style_attribut(c, d, monkeypatch):
    rumpf = _einrichtung(c, d, monkeypatch, _echter_stand()).split("<body", 1)[1]
    assert "style=" not in rumpf
    voll, gesamt = _balken(rumpf)
    assert gesamt > 0 and voll == round(gesamt * 2 / 6)
    keiner = _stand(*((n, False, ["x"]) for n in range(1, 8)))
    text = _einrichtung(c, d, monkeypatch, keiner)
    assert "0 von 6 fertig" in text and _balken(text)[0] == 0
    alle = _stand(*((n, n != 7, [] if n != 7 else ["bestaetigung"]) for n in range(1, 8)))
    text = _einrichtung(c, d, monkeypatch, alle)
    voll, gesamt = _balken(text)
    assert "6 von 6 fertig" in text and voll == gesamt and "style=" not in text.split("<body", 1)[1]


def test_einrichtung_stand_fremder_typen(c, d, monkeypatch):
    for stand in (None, "x", [], {"schritte": "x"}, {"schritte": None}, {"schritte": []},
                  {"schritte": [None, 3, {"nr": 7, "erledigt": True}]}):
        text = _einrichtung(c, d, monkeypatch, stand)
        assert 'class="fortschritt"' not in text and "einrichtung-schritte" not in text, stand
        assert 'action="/oberflaeche/marke/einrichtung/abbrechen"' in text
    stand = {"schritte": [None, {"nr": "1", "erledigt": True}, {"nr": True, "erledigt": True}, {"nr": 1.0},
                          {"nr": 2, "erledigt": "ja", "offen": "impressum"}, {"nr": 9, "erledigt": True},
                          {"nr": 0, "erledigt": True}, {"nr": 3, "erledigt": True, "titel": None}]}
    text = _einrichtung(c, d, monkeypatch, stand)
    assert "1 von 2 fertig" in text and _liste(text).count("<li") == 2
    assert "es fehlt" not in text and "○ Pflichtangaben für Newsletter" in text and "✓ Wer und was" in text
    assert marke.einrichtung_fortschritt(stand) == (1, 2) and marke.einrichtung_fortschritt(None) == (0, 0)


def test_gleiche_zahl_wie_liste_aller_marken(c, d, monkeypatch):
    from spaces.marketing.api.oberflaeche import marken_liste
    for stand, zahl in ((_echter_stand(), "2 von 6"),
                        (_stand(*((n, n in (1, 2, 5), ["x"]) for n in range(1, 8))), "3 von 6"),
                        (_stand((1, True, []), (2, False, ["impressum"])), "1 von 2"),
                        ({"schritte": [{"nr": True, "erledigt": True}, {"nr": 4, "erledigt": True}]}, "1 von 1")):
        eintrag = {"id": EIN, "name": "Probe Bäckerei", "aktiv": False, "einrichtung": "laeuft",
                   "einrichtung_stand": stand}
        monkeypatch.setattr(daten, "marken_alle", lambda e=eintrag: [e])
        liste = c.get(f"{SEITE}?ansicht=alle", headers=H).text
        assert f"Schritte: {zahl} fertig" in liste, zahl
        assert f"{zahl} fertig</p>" in _kopf(_einrichtung(c, d, monkeypatch, stand)), zahl
    # eine Regel: die Liste fragt dieselbe Funktion
    monkeypatch.setattr(marke, "einrichtung_fortschritt", lambda stand: (5, 9))
    assert "Schritte: 5 von 9 fertig" in c.get(f"{SEITE}?ansicht=alle", headers=H).text
    assert not hasattr(marken_liste, "SCHRITTE_BIS")                       # keine eigene Grenze mehr in der Liste


def test_anlegen_regel_unveraendert(c, d, monkeypatch):
    anlegen = 'action="/oberflaeche/marke/einrichtung/abschliessen"'
    offen = _echter_stand()                                    # 2 von 6, aber abschliessbar ist allein die API
    for abschliessbar, mehr, erwartet in ((True, {}, True), (False, {}, False), ("ja", {}, False), (1, {}, False),
                                          (True, {"laeuft": True}, False), (True, {"uebernahme": "laeuft"}, False)):
        text = _einrichtung(c, d, monkeypatch, {**offen, "abschliessbar": abschliessbar}, **mehr)
        assert (anlegen in text) is erwartet, (abschliessbar, mehr)
        assert 'action="/oberflaeche/marke/einrichtung/abbrechen"' in text
        if mehr:
            assert "Der Assistent arbeitet gerade" in text
        elif not erwartet:
            assert "Anlegen geht, sobald Name und Rechtsangaben vollständig sind." in text
    assert anlegen in _einrichtung(c, d, monkeypatch, {"abschliessbar": True})    # auch ganz ohne Schritte


def test_englisch_einrichtung(c, d, monkeypatch):
    c.cookies.set(sprache.COOKIE, "en")
    stand = _echter_stand()
    text = _einrichtung(c, d, monkeypatch, stand)
    kopf = _kopf(text)
    assert "2 of 6 done</p>" in kopf and "Probe Bäckerei – in setup" in kopf
    liste = _liste(text)
    assert "✓ Name and website" in liste and "✓ Who and what" in liste
    assert "○ Legal details for newsletters – missing: Imprint, Unsubscribe notice, Question: intermediary yes or " \
           "no" in _worte(liste)
    for deutsch in (" von 6", "fertig", "es fehlt", "Pflichtangaben", "Aussehen", "Impressum", "Frage:",
                    "Zusammenfassung"):
        assert deutsch not in kopf, deutsch
    liste = _liste(_einrichtung(c, d, monkeypatch, _stand((4, False, ["akzent", "schrift_anzeige", "logo"]))))
    assert "○ Look – missing: Accent colour, Heading font, Logo" in _worte(liste)


def _recht_einrichtung(c, d, monkeypatch, pflichtteil: dict, vermittler) -> str:
    """Einrichtungsseite mit dem echten Stand der API (claw.einrichtung.stand) und demselben Pflichtteil im Profil."""
    profil = {"werte": {"webseite": "https://probe.test"}, "abschnitte": {n: "Text" for n in einrichtung.FELDER[3]}}
    stand = einrichtung.stand("Probe Bäckerei", profil, False, pflichtteil, {"vermittler": vermittler})
    return _einrichtung(c, d, monkeypatch, stand, profil=profil, pflichtteil=pflichtteil)


def test_einrichtung_recht_vermittlerangaben_fehlen(c, d, monkeypatch):
    """Vermittler ja, Angaben leer: die Schritte sagen "es fehlt: Vermittlerangaben", also darf die Gruppe Recht
    nicht "vollständig" sagen (vorher zaehlte sie Vermittlerangaben nur, wenn sie gefuellt waren)."""
    pflicht = {"impressum": "Probe Bäckerei, Musterweg 2", "abmelde_hinweis": einrichtung.ABMELDE_VORGABE,
               "vermittlerangaben": ""}
    text = _recht_einrichtung(c, d, monkeypatch, pflicht, True)
    assert "○ Pflichtangaben für Newsletter – es fehlt: Vermittlerangaben" in _worte(_liste(text))
    kopf = _summary(text)
    assert "vollständig" not in kopf and kopf == "Rechtsangaben ansehen (es fehlt: Vermittlerangaben)"
    assert "Rechtsangaben ansehen (vollständig)" not in text
    c.cookies.set(sprache.COOKIE, "en")
    kopf = _summary(_recht_einrichtung(c, d, monkeypatch, pflicht, True))
    assert kopf == "Show legal details (missing: Intermediary details)"


def test_einrichtung_recht_abmeldehinweis_ohne_platzhalter(c, d, monkeypatch):
    """Hinweis ohne {abmeldelink}: fuer die Einrichtung fehlt der Abmeldehinweis, auch wenn Text dasteht."""
    pflicht = {"impressum": "Probe Bäckerei, Musterweg 2", "abmelde_hinweis": "Abmelden per Mail an uns."}
    text = _recht_einrichtung(c, d, monkeypatch, pflicht, False)
    assert "○ Pflichtangaben für Newsletter – es fehlt: Abmeldehinweis" in _worte(_liste(text))
    kopf = _summary(text)
    assert "vollständig" not in kopf and kopf == "Rechtsangaben ansehen (es fehlt: Abmeldehinweis)"
    # Schritt 2 erledigt: dann sagt auch die Gruppe "vollständig"
    pflicht["abmelde_hinweis"] = einrichtung.ABMELDE_VORGABE
    text = _recht_einrichtung(c, d, monkeypatch, pflicht, False)
    assert "✓ Pflichtangaben für Newsletter" in _liste(text)
    assert _summary(text) == "Rechtsangaben ansehen (vollständig)"
    # Schritt 2 offen ohne Namen: nie "vollständig"
    text = _einrichtung(c, d, monkeypatch, _stand((2, False, [])), pflichtteil=pflicht)
    assert _summary(text) == "Rechtsangaben ansehen (noch nicht fertig)"


def test_aktive_marke_recht_unveraendert(c, d):
    """Ausserhalb einer Einrichtung (kein einrichtung_stand) bleibt die Regel der Gruppe: Hinweis ohne {abmeldelink}
    und leere Vermittlerangaben gelten dort nicht als fehlend."""
    assert "{abmeldelink}" not in d["marke"]["pflichtteil"]["abmelde_hinweis"]
    d["marke"]["einrichtung_stand"] = None
    r = c.get(SEITE, headers=H)
    assert r.status_code == 200 and _summary(r.text) == "Rechtsangaben ansehen (vollständig)"
    assert '<span class="stand">2 von 3</span>' in _gruppe_html(r.text, "recht")


def test_schritt_titel_wie_die_api():
    titel = {nr: t for nr, t in einrichtung.SCHRITTE if nr <= marke.EINRICHTUNG_SCHRITTE_BIS}
    assert {nr: marke.TEXTE["de"][schluessel] for nr, schluessel in marke.SCHRITT_TITEL.items()} == titel
    assert set(marke.SCHRITT_TITEL) == set(range(1, 7)) and 7 not in marke.SCHRITT_TITEL
    assert all(marke.TEXTE["en"][s] != marke.TEXTE["de"][s] for s in marke.SCHRITT_TITEL.values())
    assert set(marke.OFFEN_NAMEN.values()) <= set(marke.TEXTE["de"])
    assert set(marke.TEXTE["de"]) == set(marke.TEXTE["en"])
