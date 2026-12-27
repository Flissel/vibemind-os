"""Marketing-Oberflaeche, Marke: Abschnitt "Video-Vorgaben" (Plan 2026-12-27-konzept-steuerung-stufe-1, Aufgabe 4):
Buendel und acht Felder als Auswahllisten, Absenden als Auftrag ohne Text, lesbare Namen im Vorschlag.
Ohne Datenbank und ohne Netz: daten.* sind Attrappen. Marken und Kennungen sind erfunden.

WELCHE KAPUTTE FASSUNG FAENGT DAS?
-------------------------------------------------------------------------
Eine Liste, die den gemeldeten Wert nicht vorbelegt (Absenden loeschte ihn still); ein Schluessel oder roher Wert auf
der Seite; ein Buendel, dessen Inhalt niemand erfaehrt oder dessen Zeile vom Code abweicht; die Behauptung, ohne
Buendel gelte fuer offene Felder etwas anderes als der Grundsatz; ein Auftrag ohne Aenderung; ein fehlendes Feld, das
als "entfernen" zaehlt; Absenden ohne CSRF oder in eine andere Marke als die der Seite; der Block in einer Einrichtung
oder in "Alle Marken"; Video-Werte, die "x von y" verschieben; deutsche Reste auf der englischen Seite.
"""
from __future__ import annotations

import re

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from spaces.marketing.api import marke as api_marke
from spaces.marketing.api import oberflaeche
from spaces.marketing.api.oberflaeche import daten, huelle, marke, marke_ansicht, marke_vorgaben
from spaces.marketing.claw import video_steuerung as vs
from spaces.marketing.tests.test_oberflaeche_marke import anmeldung, stufe

KEY = "test-ui-schluessel-vorgaben"
H = {"Authorization": f"Bearer {KEY}"}
SEITE = "/oberflaeche/marke"
WEG = f"{SEITE}/vorgaben"
VID = "55555555-aaaa-4bbb-8ccc-000000000005"
FIRMEN = [{"id": "vibemind", "name": "VibeMind", "aktiv": True, "einrichtung": None},
          {"id": "markeb", "name": "Marke B", "aktiv": True, "einrichtung": None}]
LEER = {s: "" for s in vs.MARKE_SCHLUESSEL}
# Schluessel und Werte, die als Wort nie auf der Seite stehen duerfen (die uebrigen sind zugleich deutsche Woerter)
ROH = ("nuechtern", "freundlich_sachlich", "erklaerung", "frage_antwort", "schritt_fuer_schritt", "quelle_nennen",
       "jung_locker", "video_")


@pytest.fixture(autouse=True)
def _einlass_zuruecksetzen():
    yield
    huelle.einlass_setzen(None)


@pytest.fixture
def v(monkeypatch):
    monkeypatch.setenv(huelle.SCHLUESSEL_ENV, KEY)
    g = {"marke": {"name": "VibeMind", "profil": {"werte": {}, "abschnitte": {}}}, "auftraege": [], "fehler": None}

    def bearbeiten(mandant, formular):
        if g["fehler"] is not None:
            raise g["fehler"]
        g["auftraege"].append((mandant, formular))
        return "auftrag-1"

    monkeypatch.setattr(daten, "firmen", lambda: FIRMEN)
    monkeypatch.setattr(daten, "marke", lambda m: g["marke"])
    monkeypatch.setattr(daten, "einrichtungen", lambda: [])
    monkeypatch.setattr(daten, "marke_bearbeiten", bearbeiten)
    return g


@pytest.fixture
def c():
    app = FastAPI()
    app.include_router(oberflaeche.router)
    return TestClient(app)


def _werte(v, **werte):
    v["marke"]["profil"]["werte"] = werte


def _abschnitt(text: str) -> str:
    return text.split('id="vorgaben"', 1)[1].split("</section>", 1)[0]


def _seite(c) -> str:
    r = c.get(SEITE, headers=H)
    assert r.status_code == 200
    return _abschnitt(r.text)


def _wahl(a: str, feld: str) -> list[tuple[str, str]]:
    liste = a.split(f'<select name="{feld}">', 1)[1].split("</select>", 1)[0]
    return re.findall(r'<option value="([^"]*)"(?: selected)?>([^<]*)</option>', liste)


def _gewaehlt(a: str, feld: str) -> list[str]:
    liste = a.split(f'<select name="{feld}">', 1)[1].split("</select>", 1)[0]
    return re.findall(r'<option value="([^"]*)" selected>', liste)


def _sichtbar(html: str) -> str:
    """Nur der Text, den ein Mensch liest: ohne Tags und damit ohne name= und value=."""
    return re.sub(r"<[^>]+>", " ", html)


def _post(c, felder, csrf=True, firma="vibemind", kopf=None):
    if firma is not None:
        felder = {"firma": firma, **felder}
    if csrf:
        felder = {**felder, "csrf": huelle.csrf_marke()}
    return c.post(WEG, headers=kopf or H, data=felder, follow_redirects=False)


# --- Anzeige ----------------------------------------------------------------------------------------------------

def test_abschnitt_ueber_video_mit_neun_listen(c, v):
    text = c.get(SEITE, headers=H).text
    assert text.index('id="unterlagen"') < text.index('id="vorgaben"') < text.index('id="video"')
    a = _abschnitt(text)
    assert "<h2>Video-Vorgaben</h2>" in a
    assert ("Wer zuschaut, wie der Text klingt und wie er erzählt. Gilt für neue Videos dieser Marke, solange das "
            "Konzept nichts anderes sagt.") in a
    assert re.findall(r'<select name="([^"]*)">', a) == list(vs.MARKE_SCHLUESSEL)
    assert a.count("<form") == 1 and f'<form method="post" action="{WEG}"' in a
    assert a.count('name="csrf"') == 1 and '<input type="hidden" name="firma" value="vibemind">' in a


def test_auswahl_kennt_genau_die_erlaubten_werte_mit_lesbaren_namen(c, v):
    a = _seite(c)
    buendel = _wahl(a, "video_buendel")
    # "bisher" ist dasselbe wie nichts gewaehlt: nur einmal in der Liste
    assert [w for w, _ in buendel] == ["", *(b for b in vs.BUENDEL if b != "bisher")]
    assert [t for _, t in buendel] == ["wie bisher (kein Bündel)", "Fortbildung", "Entscheider", "Jung und locker"]
    for s, werte in vs.WERTE.items():
        liste = _wahl(a, "video_" + s)
        assert [w for w, _ in liste] == ["", *werte], s
        assert liste[0][1] == "wie im Bündel", s
    assert ("fachperson", "Fachperson") in _wahl(a, "video_vorwissen")
    assert ("nuechtern", "nüchtern") in _wahl(a, "video_ton")
    assert ("sie", "Sie") in _wahl(a, "video_anrede")
    for roh in ROH:
        assert roh not in _sichtbar(a), roh


def test_nichts_gesetzt_leere_auswahl(c, v):
    for m in ({"name": "VibeMind"}, {}, {"profil": "kaputt"}, {"profil": {"werte": {"video_ton": 5}, "abschnitte": {}}}):
        v["marke"] = m
        a = _seite(c)
        assert all(_gewaehlt(a, s) == [""] for s in vs.MARKE_SCHLUESSEL)


def test_aktuelle_werte_vorgewaehlt(c, v):
    _werte(v, video_buendel="fortbildung", video_ton="locker", video_anrede="du", video_humor="sehr viel")
    a = _seite(c)
    assert _gewaehlt(a, "video_buendel") == ["fortbildung"]
    assert _gewaehlt(a, "video_ton") == ["locker"] and _gewaehlt(a, "video_anrede") == ["du"]
    assert _gewaehlt(a, "video_humor") == [""] and "sehr viel" not in a      # fremder Wert zaehlt als nicht gesetzt
    _werte(v, video_buendel="bisher")
    assert _gewaehlt(_seite(c), "video_buendel") == [""]


def test_offener_vorschlag_belegt_nichts_vor(c, v):
    """Wie jedes andere Formular der Seite: vorbelegt ist das Profil, nicht der offene Vorschlag."""
    _werte(v, video_ton="locker")
    v["marke"]["vorschlag"] = {"id": VID, "vorschlag": {"video_ton": "nuechtern", "aenderungen": [
        {"feld": "video_ton", "vorher": "locker", "nachher": "nuechtern"}]}}
    assert _gewaehlt(_seite(c), "video_ton") == ["locker"]


def test_jedes_buendel_sagt_was_drin_ist(c, v):
    a = _seite(c)
    zeilen = [_sichtbar(z) for z in re.findall(r"<li>(.*?)</li>", a)]
    assert len(zeilen) == 3
    for zeile, name in zip(zeilen, ("Fortbildung", "Entscheider", "Jung und locker"), strict=True):
        assert name in zeile
    assert ("Vorwissen: Fachperson · Ziel: etwas beibringen · Ton: freundlich und sachlich · Anrede: Sie · "
            "Humor: keiner · Spannung: ruhig · Erzählform: Erklärung · Belege: Quellen nennen") in zeilen[0]
    # die Zeilen kommen aus dem Code, nicht aus einem zweiten Text: je Feld der Name des Wertes im Buendel
    for zeile, b in zip(zeilen, ("fortbildung", "entscheider", "jung_locker"), strict=True):
        for s in vs.SCHLUESSEL:
            assert dict(_wahl(a, "video_" + s))[vs.BUENDEL[b][s]] in zeile, (b, s)


def test_ohne_buendel_nennt_die_seite_den_grundsatz(c, v):
    text = _sichtbar(_seite(c))
    assert "Ist gar nichts gewählt, bleibt alles wie bisher." in text
    satz = text.split("Ohne Bündel", 1)[1]
    assert ("Vorwissen: Laie · Ziel: bei der Entscheidung helfen · Ton: freundlich und sachlich · Anrede: Sie · "
            "Humor: leicht · Spannung: mittel · Erzählform: Erklärung · Belege: Quellen nur, wo es hilft") in satz


def test_nicht_in_einrichtung_und_nicht_in_alle_marken(c, v, monkeypatch):
    monkeypatch.setattr(daten, "einrichtungen", lambda: [{"id": "neu-1", "name": "Beispiel"}])
    for adresse in (f"{SEITE}?einrichtung=neu-1", f"{SEITE}?ansicht=alle"):
        r = c.get(adresse, headers=H)
        assert r.status_code == 200 and 'id="vorgaben"' not in r.text and "Video-Vorgaben" not in r.text


def test_zaehlung_bleibt(c, v):
    ohne = marke_ansicht.zaehlung(v["marke"], False)
    _werte(v, video_buendel="fortbildung", video_ton="locker")
    assert marke_ansicht.zaehlung(v["marke"], False) == ohne


def test_englisch(c, v):
    c.cookies.set("sprache", "en")
    _werte(v, video_ton="nuechtern")
    a = _seite(c)
    assert "<h2>Video settings</h2>" in a and '<option value="nuechtern" selected>matter-of-fact</option>' in a
    text = _sichtbar(a)
    for deutsch in (*ROH, "Bündel", "bisher", "Vorwissen", "Fachperson", "Erklärung", "Quellen", "Anrede", "keiner"):
        assert deutsch not in text, deutsch


def test_texte_vollstaendig():
    assert marke_vorgaben in oberflaeche.MODULE_MIT_TEXTEN
    for texte in marke_vorgaben.TEXTE.values():
        for s, werte in vs.WERTE.items():
            assert f"f_{s}" in texte and all(f"w_{s}_{w}" in texte for w in werte)
        assert all(f"w_buendel_{b}" in texte for b in vs.BUENDEL)


# --- Vorschlag --------------------------------------------------------------------------------------------------

def _tabelle(c, v, liste) -> list[list[str]]:
    v["marke"]["vorschlag"] = {"id": VID, "vorschlag": {"aenderungen": liste}}
    t = c.get(SEITE, headers=H).text.split('<table class="aenderungen">', 1)[1].split("</table>", 1)[0]
    return [re.findall(r"<td>(.*?)</td>", z) for z in re.findall(r"<tr>(<td>.*?)</tr>", t)]


AENDERUNGEN = [{"feld": "video_buendel", "vorher": "", "nachher": "jung_locker"},
               {"feld": "video_ton", "vorher": "nuechtern", "nachher": ""},
               {"feld": "video_buendel", "vorher": "bisher", "nachher": "<b>x</b>"},
               {"feld": "Ton", "vorher": "nuechtern", "nachher": "Ruhig"},
               {"feld": "akzent", "vorher": "", "nachher": "#000000"}]


def test_vorschlagstabelle_lesbar(c, v):
    assert _tabelle(c, v, AENDERUNGEN) == [
        ["Video: Bündel", "kein Bündel", "Jung und locker"],
        ["Video: Ton", "nüchtern", "nicht festgelegt"],
        ["Video: Bündel", "kein Bündel", "unbekannter Wert"],
        ["Ton", "nuechtern", "Ruhig"],                      # ein Abschnitt des Profils: sein Text bleibt, wie er ist
        ["Akzentfarbe", "", "#000000"]]


def test_vorschlagstabelle_englisch(c, v):
    c.cookies.set("sprache", "en")
    assert _tabelle(c, v, AENDERUNGEN)[:3] == [
        ["Video: Preset", "no preset", "Young and casual"],
        ["Video: Tone", "matter-of-fact", "not set"],
        ["Video: Preset", "no preset", "unknown value"]]


# --- Absenden ---------------------------------------------------------------------------------------------------

def test_absenden_legt_auftrag_an(c, v):
    _werte(v, video_ton="locker", akzent="#000000")
    felder = {**LEER, "video_buendel": "fortbildung", "video_ton": "locker"}
    r = _post(c, {**felder, "fremd": "x"})
    assert r.status_code == 303 and r.headers["location"] == f"{SEITE}?gesendet=1"
    assert v["auftraege"] == [("vibemind", {"video": felder})]
    assert api_marke._formular(v["auftraege"][0][1]) == {"video": felder}        # genau die Form der API


def test_leeren_entfernt(c, v):
    _werte(v, video_ton="locker")
    assert _post(c, LEER).headers["location"] == f"{SEITE}?gesendet=1"
    assert v["auftraege"] == [("vibemind", {"video": LEER})]


@pytest.mark.parametrize("werte", [{}, {"video_buendel": "bisher"}, {"video_buendel": "entscheider", "video_humor": "leicht"}])
def test_ohne_aenderung_kein_auftrag(c, v, werte):
    _werte(v, **werte)
    a = _seite(c)
    r = _post(c, {s: _gewaehlt(a, s)[0] for s in vs.MARKE_SCHLUESSEL})
    assert r.status_code == 303 and r.headers["location"] == f"{SEITE}?unveraendert=1" and v["auftraege"] == []


@pytest.mark.parametrize("felder", [
    {**LEER, "video_ton": "lustig"}, {**LEER, "video_ton": "du"}, {**LEER, "video_buendel": "<b>x</b>"},
    {s: "" for s in vs.MARKE_SCHLUESSEL if s != "video_belege"}, {}])
def test_ungueltig_oder_unvollstaendig_abgelehnt(c, v, felder):
    r = _post(c, felder)
    assert r.status_code == 422 and v["auftraege"] == [] and "<b>x</b>" not in r.text
    assert "Geändert wurde nichts." in r.text and f'href="{SEITE}#vorgaben"' in r.text


def test_csrf_und_marke_der_seite(c, v):
    felder = {**LEER, "video_ton": "locker"}
    assert _post(c, felder, csrf=False).status_code == 403
    for firma in ("markeb", None):                       # Seite fuer eine andere Marke gebaut, oder Feld fehlt
        assert _post(c, felder, firma=firma).status_code == 422
    assert c.post(WEG, data=felder).status_code == 401
    stufe("melden", {"vibemind", "markeb"})
    assert _post(c, felder, firma="markeb", kopf=anmeldung("vibemind")).status_code == 404
    assert v["auftraege"] == []
    assert _post(c, felder, kopf=anmeldung("vibemind")).status_code == 303
    assert v["auftraege"] == [("vibemind", {"video": felder})]


def test_absage_der_api_ist_eine_seite(c, v):
    v["fehler"] = daten.DatenFehler("abgelehnt", "Der Assistent arbeitet gerade")
    r = _post(c, {**LEER, "video_ton": "locker"})
    assert r.status_code == 422 and "Der Assistent arbeitet gerade" in r.text
