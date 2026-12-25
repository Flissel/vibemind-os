"""Marketing-Oberflaeche, Marke: Abschnitt "Video" (Plan 2026-12-16-video-setup-je-marke, Aufgabe 4) mit Foliensatz,
Figur, Stimme samt Hoerprobe, zugeteilten Ordnern (nur Anzeige), Figuren dieser Marke, Hochladen und Vorschlaegen.
Ohne Datenbank, ohne Platte und ohne Netz: die Funktionen von api/video_setup.py sind Attrappen, die Hoerprobe ersetzt
stimmprobe_holen als Ganzes (nie der Abruf nach aussen). Marken (vibemind, markeb), Figuren und Stimmen-Kennungen
sind erfunden.

WELCHE KAPUTTE FASSUNG FAENGT DAS?
-------------------------------------------------------------------------
Ein Abschnitt, der die gewaehlten Werte nicht vorbelegt (Speichern setzte still alles auf die Vorgabe); eine Stimme
des Kontos ohne "konto:"; eine Hoerprobe von fremder Adresse oder mit Skript; Radioknoepfe statt der Auswahlliste,
eine gewaehlte, nicht gemeldete Stimme, die aus der Liste faellt, oder ein unmaskierter Stimmname; ein Formular,
obwohl 117 fehlt; ein Lesefehler, der die Markenseite umwirft; Kaestchen fuer Ordner oder Ordner-Felder im Formular;
der Besitzer einer fremden Figur oder irgendetwas einer anderen Marke im HTML; Speichern ohne CSRF oder in eine andere
Marke als die des Einlasses; ein Hochladen, das ein Bild verliert, oder ein Satz der API, der zum
Serverfehler wird; Loeschen ohne Bestaetigung; eine Hoerprobe-Route ohne Signatur oder mit eigenem oeffnen; deutsche
Reste auf der englischen Seite.
"""
from __future__ import annotations

import copy
import re
import urllib.parse

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from spaces.marketing.api import oberflaeche, video_setup
from spaces.marketing.api.oberflaeche import daten, huelle, marke, marke_video, medien
from spaces.marketing.tests.test_oberflaeche_marke import anmeldung, stufe
from spaces.marketing.tests.test_oberflaeche_marke_unterlagen import _mehrteilig

ECHT_LESEN = marke_video.setup_lesen      # vor der Attrappe aus conftest gemerkt
KEY = "test-ui-schluessel-video"
H = {"Authorization": f"Bearer {KEY}"}
SEITE = "/oberflaeche/marke"
WEG = f"{SEITE}/video"
FIRMEN = [{"id": "vibemind", "name": "VibeMind", "aktiv": True, "einrichtung": None},
          {"id": "markeb", "name": "Marke B", "aktiv": True, "einrichtung": None}]
S1, S2 = "Ton0001abcde", "Ton0002abcde"
VID = "44444444-aaaa-4bbb-8ccc-000000000004"
PNG = b"\x89PNG\r\n\x1a\nerfunden"


def stimme(nr: int, probe: bool = True) -> dict:
    return {"kennung": f"Ton{nr:04d}abcde", "name": f"Probe {nr}", "art": "premade", "sprache": "de",
            "hoerprobe": probe}


def stand() -> dict:
    return {
        "eingerichtet": True,
        "setup": {"foliensatz": "erklaer", "ohne_figur": False, "stimme": f"konto:{S1}",
                  "figur": {"kennung": "eule", "name": "Eule", "schild": "KI-Figur", "nennung": "",
                            "quelle": "ablage", "fassung": "a" * 64, "bilder": 3},
                  "bild_ordner": ["fotos"], "code_ordner": [], "skills": {}, "hinweise": [],
                  "figuren_gesperrt": []},
        "figuren": {
            "eigene": [{"kennung": "eule", "name": "Eule", "schild": "KI-Figur", "nennung": "", "quelle": "ablage",
                        "fassung": "a" * 64, "bilder": 3, "eigen": True, "freigegeben": True, "gewaehlt_von": 2}],
            "waehlbar": [{"kennung": "tux", "name": "Tux", "schild": "KI-Figur", "nennung": "", "quelle": "haus",
                          "fassung": "", "bilder": 3, "eigen": False}],
            "vorschlaege": [{"id": VID, "beschreibung": "Ein freundlicher Leuchtturm", "wozu": "Erklärvideos",
                             "preis_hinweis": "etwa 2 Euro", "angelegt_am": "2026-12-16T10:00:00+00:00",
                             "von": "Agent"}]},
        "auswahl": {"stimmen": [{"kennung": S1, "name": "Ruhig", "art": "premade", "sprache": "de", "hoerprobe": True},
                                {"kennung": S2, "name": "Hell", "art": "cloned", "sprache": "en", "hoerprobe": False}],
                    "foliensaetze": [{"name": "kurz_erklaert", "format": "erklaervideo",
                                      "fuehrt_zu": "Ein Erklärvideo in drei Minuten"}]},
    }


@pytest.fixture(autouse=True)
def _einlass_zuruecksetzen():
    yield
    huelle.einlass_setzen(None)


@pytest.fixture
def v(monkeypatch):
    monkeypatch.setenv(huelle.SCHLUESSEL_ENV, KEY)
    monkeypatch.setattr(daten, "firmen", lambda: FIRMEN)
    monkeypatch.setattr(daten, "marke", lambda m: {"name": "VibeMind"})
    monkeypatch.setattr(daten, "einrichtungen", lambda: [])
    monkeypatch.setattr(marke_video, "setup_lesen", ECHT_LESEN)
    g = {"stand": stand(), "je_marke": {}, "gelesen": [], "lese_fehler": None, "gespeichert": [], "angelegt": [],
         "freigabe": [], "geloescht": [], "stand_gesetzt": [], "proben": [], "fehler": None, "n": 2,
         "offen": True, "probe_fehler": None, "person": []}

    def _lesen(m):
        g["gelesen"].append(m)
        if g["lese_fehler"] is not None:
            raise g["lese_fehler"]
        return copy.deepcopy(g["je_marke"].get(m, g["stand"]))

    def _schreibend(name, antwort):
        def f(*werte, **benannt):
            g[name].append(werte + tuple(benannt.items()))
            if g["fehler"] is not None:
                raise g["fehler"]
            return antwort()
        return f

    monkeypatch.setattr(video_setup, "lesen", _lesen)
    monkeypatch.setattr(video_setup, "speichern", _schreibend("gespeichert", lambda: g["stand"]["setup"]))
    monkeypatch.setattr(video_setup, "figur_anlegen", _schreibend("angelegt", lambda: {"kennung": "eule_2"}))
    monkeypatch.setattr(video_setup, "figur_freigabe", _schreibend("freigabe", lambda: g["n"]))
    monkeypatch.setattr(video_setup, "figur_loeschen", _schreibend("geloescht", lambda: g["n"]))
    monkeypatch.setattr(video_setup, "vorschlag_stand", _schreibend("stand_gesetzt", lambda: g["offen"]))
    # Schluss-Fix F3: Widerruf einer Person sagt, ob der Ordner hier lag und weg ist
    g["ordner_weg"], g["widerrufen"] = video_setup.ORDNER_ENTFERNT, []
    monkeypatch.setattr(video_setup, "figur_loeschen_mit_ordner",
                        _schreibend("widerrufen", lambda: (g["n"], g["ordner_weg"])), raising=False)
    # Schluss-Fix F12: das Formular fuer Personen erst mit 121
    g["personen_da"] = True
    monkeypatch.setattr(video_setup, "personen_eingerichtet", lambda: g["personen_da"], raising=False)

    def _person(*werte, **benannt):
        """Wie person_anlegen: ohne bestaetigt genau True der Satz PERSON_EINWILLIGUNG."""
        g["person"].append(werte + tuple(benannt.items()))
        if g["fehler"] is not None:
            raise g["fehler"]
        if len(werte) < 6 or werte[5] is not True:
            raise HTTPException(422, video_setup.PERSON_EINWILLIGUNG)
        return {"kennung": "gesicht", "name": werte[1], "fassung": "b" * 64, "art": "person"}

    monkeypatch.setattr(video_setup, "person_anlegen", _person)

    def _probe(*werte, **benannt):
        g["proben"].append((werte, benannt))
        if g["probe_fehler"] is not None:
            raise g["probe_fehler"]
        return b"ID3erfundener-ton", "audio/mpeg"

    monkeypatch.setattr(video_setup, "stimmprobe_holen", _probe)
    return g


@pytest.fixture
def c():
    app = FastAPI()
    app.include_router(oberflaeche.router)
    return TestClient(app)


def _abschnitt(text: str) -> str:
    return text.split('id="video"', 1)[1].split("</section>", 1)[0]


def _post(c, pfad, felder, csrf=True, firma="vibemind", kopf=None):
    if firma is not None:
        felder = {"firma": firma, **felder}
    if csrf:
        felder = {**felder, "csrf": huelle.csrf_marke()}
    return c.post(pfad, headers=kopf or H, data=felder, follow_redirects=False)


def _hochladen(c, dateien, felder=None, firma="vibemind"):
    f = {"firma": firma, "csrf": huelle.csrf_marke(), **(felder or {})}
    body, ct = _mehrteilig(f, dateien)
    return c.post(f"{WEG}/figur", headers={**H, "content-type": ct}, content=body, follow_redirects=False)


def _ziel(code: str) -> str:
    return f"{SEITE}?video={code}#video"


# --- Anzeige ----------------------------------------------------------------------------------------------------

def test_abschnitt_zeigt_gewaehlte_werte(c, v):
    r = c.get(SEITE, headers=H)
    assert r.status_code == 200 and v["gelesen"] == ["vibemind"]
    assert r.text.index('id="unterlagen"') < r.text.index('id="video"')      # unter "Unterlagen"
    a = _abschnitt(r.text)
    assert "<h2>Video</h2>" in a
    # Foliensatz: Vorgabe, die beiden des Hauses, dann die gemeldeten Skills mit Format und Ziel; gewaehlt: erklaer
    wahl = a.split('<select name="foliensatz">', 1)[1].split("</select>", 1)[0]
    assert re.findall(r'<option value="([^"]*)"', wahl) == ["", "standard", "erklaer", "kurz_erklaert"]
    assert '<option value="erklaer" selected>Erklär-Rahmen mit Figur</option>' in wahl
    assert ">wie der Rechner es vorgibt</option>" in wahl and ">Schlicht</option>" in wahl
    assert ">kurz_erklaert · Erklärvideo · Ein Erklärvideo in drei Minuten</option>" in wahl
    assert "Ist ein Skill gewählt, nimmt die Werkbank die Vorgabe des Rechners." in a
    # Figur: Vorgabe, keine, eigene, waehlbare mit "freigegeben"; gewaehlt: eule
    wahl = a.split('<select name="figur">', 1)[1].split("</select>", 1)[0]
    assert re.findall(r'<option value="([^"]*)"', wahl) == ["", "-", "eule", "tux"]
    assert '<option value="eule" selected>Eule (eigene)</option>' in wahl
    assert '<option value="tux">Tux – freigegeben</option>' in wahl
    assert ">Vorgabe des Rechners</option>" in wahl and ">keine Figur</option>" in wahl
    # Stimme: "wie im Markenprofil" und jede gemeldete Stimme als konto:<kennung>; gewaehlt: S1
    wahl = _stimmwahl(a)
    assert '<option value="">wie im Markenprofil</option>' in wahl
    assert f'<option value="konto:{S1}" selected>Ruhig · premade · de</option>' in wahl
    assert f'<option value="konto:{S2}">Hell · cloned · en</option>' in wahl
    # Figuren dieser Marke: Name, Schild, Freigabe-Schalter mit Zahl, Loeschen mit Kaestchen; Vorschlag mit Verwerfen
    assert "<h3>Figuren dieser Marke</h3>" in a
    assert 'name="freigegeben" value="an" checked' in a and "von 2 anderen Marken gewählt" in a
    assert f'action="{WEG}/figur/loeschen"' in a and 'name="bestaetigt" value="an" required' in a
    assert "Ein freundlicher Leuchtturm" in a and "Erklärvideos" in a and "etwa 2 Euro" in a
    assert f'action="{WEG}/vorschlag"' in a and f'name="id" value="{VID}"' in a and ">Verwerfen</button>" in a
    # Neue Figur hochladen: mehrteilig, Name und die drei Bilder
    assert f'action="{WEG}/figur" enctype="multipart/form-data"' in a
    for feld in ("zu", "halb", "offen"):
        assert f'<input type="file" name="{feld}" accept="image/png,image/jpeg"' in a
    assert 'name="name"' in a
    # jedes Formular mit CSRF und der Marke der Seite (seit Plan 2026-12-24-avatar-lippen dazu: Person hochladen)
    formulare = a.count("<form")
    assert formulare == 6
    assert a.count('name="csrf"') == formulare
    assert a.count('<input type="hidden" name="firma" value="vibemind">') == formulare


def _stimmen_feld(a: str) -> str:
    """Das Feld Stimme: alles nach dem Feld Figur bis zum Knopf Speichern."""
    return a.split('<select name="figur">', 1)[1].split("</label>", 1)[1].split('<p class="knoepfe">', 1)[0]


def _stimmwahl(a: str) -> str:
    return a.split('<select name="stimme">', 1)[1].split("</select>", 1)[0]


def _gewaehlt(a: str) -> list[str]:
    return re.findall(r'<option value="([^"]*)" selected>', _stimmwahl(a))


def test_stimme_ist_eine_auswahlliste(c, v):
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert a.count('<select name="stimme">') == 1
    # Auswahlknoepfe gibt es nur im Formular einer Person (Einwilligung, Plan 2026-12-24-avatar-lippen)
    assert 'type="radio"' not in a.split(f'action="{WEG}/person"', 1)[0]
    feld = _stimmen_feld(a)
    # gebaut wie Foliensatz und Figur: Beschriftung mit Auswahlliste, kein eigener Rahmen, "Stimme" nur einmal
    assert feld.startswith('<label><span>Stimme</span> <select name="stimme">')
    assert "<fieldset" not in feld and "<legend" not in feld and feld.count("Stimme") == 1
    assert feld.index('<select name="stimme">') < feld.index("</label>") < feld.index("<details")
    wahl = _stimmwahl(a)
    assert re.findall(r'<option value="([^"]*)"', wahl) == ["", f"konto:{S1}", f"konto:{S2}"]
    assert re.findall(r"<option [^>]*>([^<]*)</option>", wahl) == ["wie im Markenprofil", "Ruhig · premade · de",
                                                                   "Hell · cloned · en"]
    # viele Stimmen: alle in derselben Liste, keine Grenze und kein Aufklappen der Auswahl
    v["stand"]["auswahl"]["stimmen"] = [stimme(n) for n in range(1, 14)]
    wahl = _stimmwahl(_abschnitt(c.get(SEITE, headers=H).text))
    assert re.findall(r'<option value="([^"]*)"', wahl) == [""] + [f"konto:Ton{n:04d}abcde" for n in range(1, 14)]
    assert ">Probe 13 · premade · de</option>" in wahl


def test_gewaehlte_stimme_ist_ausgewaehlt(c, v):
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert _gewaehlt(a) == [f"konto:{S1}"] and _stimmwahl(a).count(" selected") == 1
    v["stand"]["setup"]["stimme"] = f"konto:{S2}"
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert _gewaehlt(a) == [f"konto:{S2}"] and _stimmwahl(a).count(" selected") == 1
    v["stand"]["setup"]["stimme"] = None
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert _gewaehlt(a) == [""] and _stimmwahl(a).count(" selected") == 1
    assert '<option value="" selected>wie im Markenprofil</option>' in a


def test_unbekannte_gewaehlte_stimme_bleibt_waehlbar(c, v):
    """Ein Name aus dem Startskript, den die Liste des Kontos nicht kennt: eigene Option mit genau diesem Wert,
    gewaehlt, damit Speichern ohne Anfassen des Feldes ihn behaelt. Ihr Text sagt dazu, dass die Liste sie nicht
    kennt (stimme_nicht_gemeldet); der Wert bleibt der gespeicherte."""
    v["stand"]["setup"]["stimme"] = "anna"
    wahl = _stimmwahl(_abschnitt(c.get(SEITE, headers=H).text))
    assert re.findall(r'<option value="([^"]*)"', wahl) == ["", "anna", f"konto:{S1}", f"konto:{S2}"]
    assert '<option value="anna" selected>anna (nicht gemeldet)</option>' in wahl
    assert wahl.count(" selected") == 1
    v["stand"]["setup"]["stimme"] = "konto:AbCdEfGh12"                 # eine Stimme des Kontos, die nicht gemeldet ist
    wahl = _stimmwahl(_abschnitt(c.get(SEITE, headers=H).text))
    assert re.findall(r'<option value="([^"]*)"', wahl) == ["", "konto:AbCdEfGh12", f"konto:{S1}", f"konto:{S2}"]
    assert '<option value="konto:AbCdEfGh12" selected>konto:AbCdEfGh12 (nicht gemeldet)</option>' in wahl
    assert wahl.count(" selected") == 1


def test_unbekannte_gewaehlte_stimme_englisch(c, v):
    c.cookies.set("sprache", "en")
    v["stand"]["setup"]["stimme"] = "konto:AbCdEfGh12"
    wahl = _stimmwahl(_abschnitt(c.get(SEITE, headers=H).text))
    assert '<option value="konto:AbCdEfGh12" selected>konto:AbCdEfGh12 (not reported)</option>' in wahl
    assert "nicht gemeldet" not in wahl


def test_doppelte_kennung_nur_einmal(c, v):
    """Meldet die Liste dieselbe Kennung zweimal, zaehlt nur der erste Eintrag: eine Option, hoechstens eine Zeile
    mit Hoerprobe, nie zwei gewaehlte Optionen."""
    zweit = {"kennung": S1, "name": "Doppelt", "art": "cloned", "sprache": "en", "hoerprobe": True}
    v["stand"]["auswahl"]["stimmen"].append(zweit)
    a = _abschnitt(c.get(SEITE, headers=H).text)
    wahl = _stimmwahl(a)
    assert re.findall(r'<option value="([^"]*)"', wahl) == ["", f"konto:{S1}", f"konto:{S2}"]
    assert _gewaehlt(a) == [f"konto:{S1}"] and wahl.count(" selected") == 1
    assert ">Ruhig · premade · de</option>" in wahl and "Doppelt" not in a
    assert len(re.findall(r"<audio ", a)) == 1


def test_hoerproben_stehen_unter_der_auswahl(c, v, monkeypatch):
    a = _abschnitt(c.get(SEITE, headers=H).text)
    feld = _stimmen_feld(a)
    assert feld.index("</select>") < feld.index("<details")
    assert feld.count("<details") == 1 and a.count("<details") == 1
    proben = feld.split('<details class="aufklapp">', 1)[1].split("</details>", 1)[0]
    assert proben.startswith('<summary>Hörproben</summary><ul class="stimmen">')
    zeilen = re.findall(r"<li>(.*?)</li>", proben)
    assert len(zeilen) == 1                                       # nur S1 hat eine Hoerprobe
    assert zeilen[0].startswith("<span>Ruhig</span> <audio controls preload=\"none\" ")
    audios = re.findall(r"<audio [^>]*>", a)
    assert len(audios) == 1 and 'aria-label="Hörprobe: Ruhig"' in audios[0]
    assert f'src="{WEG}/stimmprobe/{S1}?' in audios[0]
    assert S2 + "?" not in a and "Hell</span>" not in a       # ohne Probe keine Adresse und keine Zeile
    assert "keine Hörprobe" not in a
    # gibt es keine einzige Hoerprobe, fehlt das <details>
    v["stand"]["auswahl"]["stimmen"] = [stimme(1, probe=False), stimme(2, probe=False)]
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert "<details" not in _stimmen_feld(a) and "Hörproben" not in a and "<audio" not in a
    assert re.findall(r'<option value="([^"]*)"', _stimmwahl(a)) == ["", "konto:Ton0001abcde",
                                                                     "konto:Ton0002abcde"]
    # Hoerprobe gemeldet, aber keine signierte Adresse (kein Schluessel): keine Zeile, wie bisher kein <audio>
    v["stand"]["auswahl"]["stimmen"] = [stimme(1)]
    assert "<audio" in _abschnitt(c.get(SEITE, headers=H).text)
    monkeypatch.setattr(marke_video, "probe_adresse", lambda firma, kennung, jetzt=None: None)
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert "<audio" not in a and "<details" not in a


def test_ohne_gemeldete_stimmen(c, v):
    v["stand"]["auswahl"]["stimmen"] = []
    v["stand"]["setup"]["stimme"] = None
    a = _abschnitt(c.get(SEITE, headers=H).text)
    feld = _stimmen_feld(a)
    assert re.findall(r'<option value="([^"]*)"', _stimmwahl(a)) == [""]
    assert feld.index("</select>") < feld.index('<p class="leer">Der Rechner hat noch keine Stimmen gemeldet.</p>')
    assert "<details" not in feld
    # die gewaehlte, nicht gemeldete Stimme bleibt in der Liste
    v["stand"]["setup"]["stimme"] = "anna"
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert re.findall(r'<option value="([^"]*)"', _stimmwahl(a)) == ["", "anna"] and _gewaehlt(a) == ["anna"]
    assert "Der Rechner hat noch keine Stimmen gemeldet." in a


def test_namen_werden_maskiert(c, v):
    v["stand"]["auswahl"]["stimmen"] = [{"kennung": S1, "name": '<b>"x"', "art": "premade", "sprache": "de",
                                         "hoerprobe": True}]
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert "<b>" not in a and '"x"' not in a
    assert f'<option value="konto:{S1}" selected>&lt;b&gt;&quot;x&quot; · premade · de</option>' in _stimmwahl(a)
    assert "<span>&lt;b&gt;&quot;x&quot;</span> <audio " in a
    assert 'aria-label="Hörprobe: &lt;b&gt;&quot;x&quot;"' in a
    v["stand"]["setup"]["stimme"] = '<b>"x"'                    # auch die unbekannte gewaehlte
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert "<b>" not in a
    assert '<option value="&lt;b&gt;&quot;x&quot;" selected>&lt;b&gt;&quot;x&quot; (nicht gemeldet)</option>' in a


def test_stimme_auswahl_englisch(c, v):
    c.cookies.set("sprache", "en")
    a = _abschnitt(c.get(SEITE, headers=H).text)
    feld = _stimmen_feld(a)
    assert feld.startswith("<label><span>Voice</span> ") and "<legend" not in feld and feld.count("Voice<") == 1
    assert '<option value="">as in the brand profile</option>' in _stimmwahl(a)
    assert "<summary>Voice samples</summary>" in feld and 'aria-label="Voice sample: Ruhig"' in feld
    assert "Hörprobe" not in a and "Stimme<" not in a


def test_nicht_eingerichtet_ohne_formular(c, v):
    v["stand"] = video_setup._leer()
    r = c.get(SEITE, headers=H)
    a = _abschnitt(r.text)
    assert r.status_code == 200 and "<form" not in a
    assert "Das Video-Setup ist auf diesem Stand noch nicht eingerichtet." in a


def test_nicht_lesbar_seite_bleibt(c, v):
    v["lese_fehler"] = HTTPException(503, "Marketing-Datenbank nicht erreichbar")
    r = c.get(SEITE, headers=H)
    assert r.status_code == 200 and 'class="markenblatt"' in r.text and 'id="unterlagen"' in r.text
    a = _abschnitt(r.text)
    assert "Das Video-Setup ist gerade nicht lesbar." in a and "<form" not in a
    assert "Marketing-Datenbank" not in a


def test_nichts_gemeldet_saetze(c, v):
    v["stand"]["auswahl"] = {"stimmen": [], "foliensaetze": []}
    v["stand"]["setup"].update(bild_ordner=[], code_ordner=[])
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert "Der Rechner hat noch keine Stimmen gemeldet." in a
    assert "Dieser Marke ist noch kein Ordner zugeteilt." in a
    assert "Der Rechner hat noch keine Ordner gemeldet." not in a
    assert "wie im Markenprofil" in a and '<option value="" selected>' not in _stimmwahl(a)
    assert "Ist ein Skill gewählt" not in a      # ohne Skill kein Satz dazu


def test_ordner_nur_anzeige(c, v):
    v["stand"]["setup"].update(bild_ordner=["fotos", "logos"], code_ordner=["seite"])
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert "Ordner teilt der Betreiber zu." in a
    assert "Bilder aus: fotos, logos" in a and "Code aus: seite" in a
    assert 'name="bild_ordner"' not in a and 'name="code_ordner"' not in a and 'type="checkbox" name="ordner' not in a
    v["stand"]["setup"].update(code_ordner=[])
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert "Code aus: keiner" in a and "Dieser Marke ist noch kein Ordner zugeteilt." not in a


def test_hinweis_figur_nicht_mehr_erlaubt(c, v):
    v["stand"]["setup"].update(figur=None, hinweise=["figur_nicht_mehr_erlaubt"])
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert ("Die gewählte Figur ist nicht mehr freigegeben. Videos laufen ohne Figur, bis eine andere gewählt "
            "ist.") in a
    wahl = a.split('<select name="figur">', 1)[1].split("</select>", 1)[0]
    assert '<option value="" selected>' in wahl and " selected" not in wahl.split('value=""', 1)[1].split(
        "</option>", 1)[1]


def test_hinweis_foliensatz_und_skill_nicht_gemeldet(c, v):
    v["stand"]["setup"].update(foliensatz=None, hinweise=["foliensatz_nicht_gemeldet", "skill_nicht_gemeldet"])
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert ("Der gewählte Foliensatz wird vom Rechner nicht mehr gemeldet. Videos nehmen die Vorgabe des Rechners, "
            "bis er wieder gemeldet oder ein anderer gewählt ist.") in a
    assert "Ein Standard-Skill dieser Marke wird vom Rechner nicht mehr gemeldet." in a
    assert '<option value="" selected>wie der Rechner es vorgibt</option>' in a


def test_hinweis_stimme_nicht_gemeldet(c, v):
    """Fix-Welle G2: die gewaehlte Stimme des Kontos meldet der Rechner nicht mehr. Der Satz steht da, die Stimme
    bleibt gewaehlt (eigene Zeile, damit Speichern sie unveraendert mitschickt)."""
    v["stand"]["setup"].update(stimme="konto:Weg0001abcde", hinweise=["stimme_nicht_gemeldet"])
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert "Die gewählte Stimme gibt es im Konto nicht mehr. Videos warten, bis eine andere gewählt ist." in a
    assert ('<option value="konto:Weg0001abcde" selected>konto:Weg0001abcde (nicht gemeldet)</option>'
            in _stimmwahl(a))
    v["stand"]["setup"]["hinweise"] = []
    assert "Die gewählte Stimme gibt es im Konto nicht mehr." not in _abschnitt(c.get(SEITE, headers=H).text)


def test_gesperrte_figuren_stehen_nicht_auf_der_seite(c, v):
    """Fix-Welle W2: figuren_gesperrt braucht die Seite nicht; die Kennungen stehen nirgends im Abschnitt."""
    v["stand"]["setup"]["figuren_gesperrt"] = ["anker_haus"]
    assert "anker_haus" not in _abschnitt(c.get(SEITE, headers=H).text)


def test_keine_fremde_marke_im_abschnitt(c, v):
    """Marke vibemind waehlt eine Figur von markeb; markeb hat einen Ordner und einen Skill. Im HTML fuer vibemind
    steht nichts von markeb, auch wenn die Antwort (falsch) einen Besitzer naennte."""
    fremd = {"kennung": "leuchtturm", "name": "Leuchtturm", "schild": "KI-Figur", "nennung": "", "quelle": "ablage",
             "fassung": "b" * 64, "bilder": 1, "eigen": False, "besitzer": "markeb"}
    v["stand"]["figuren"]["waehlbar"].append(fremd)
    v["stand"]["setup"]["figur"] = {k: w for k, w in fremd.items() if k not in ("eigen", "besitzer")}
    b = stand()
    b["setup"].update(bild_ordner=["markeb_bilder"], code_ordner=["markeb_code"])
    b["auswahl"]["foliensaetze"] = [{"name": "markeb_reel", "format": "reel", "fuehrt_zu": "Reel von Marke B"}]
    v["je_marke"]["markeb"] = b
    r = c.get(SEITE, headers=H)
    a = _abschnitt(r.text)
    assert v["gelesen"] == ["vibemind"]
    assert '<option value="leuchtturm" selected>Leuchtturm – freigegeben</option>' in a
    for fremdes in ("markeb", "Marke B", "markeb_bilder", "markeb_code", "markeb_reel"):
        assert fremdes not in a


def test_nicht_auf_einrichtung_und_liste(c, v, monkeypatch):
    monkeypatch.setattr(daten, "einrichtungen", lambda: [{"id": "acme", "name": "Acme"}])
    r = c.get(f"{SEITE}?ansicht=alle", headers=H)
    assert r.status_code == 200 and 'id="video"' not in r.text
    r = c.get(f"{SEITE}?einrichtung=acme", headers=H)
    assert r.status_code == 200 and 'id="video"' not in r.text
    assert v["gelesen"] == []


def test_meldung_nach_weiterleitung(c, v):
    a = _abschnitt(c.get(f"{SEITE}?video=gespeichert", headers=H).text)
    assert '<p class="erfolg">Das Video-Setup ist gespeichert.</p>' in a
    a = _abschnitt(c.get(f"{SEITE}?video=<b>x</b>", headers=H).text)
    assert 'class="erfolg"' not in a and "<b>x</b>" not in a


# --- Speichern --------------------------------------------------------------------------------------------------

def test_speichern_ohne_csrf_abgelehnt(c, v):
    r = _post(c, WEG, {"foliensatz": "standard", "figur": "", "stimme": ""}, csrf=False)
    assert r.status_code == 403 and v["gespeichert"] == []


def test_speichern_ruft_speichern_mit_marke_des_einlasses(c, v):
    stufe("melden", {"vibemind", "markeb"})
    felder = {"foliensatz": "standard", "figur": "-", "stimme": f"konto:{S2}", "bild_ordner": "fremd"}
    # Formular nennt markeb, der Einlass legt vibemind fest: nichts gespeichert
    r = _post(c, WEG, felder, firma="markeb", kopf=anmeldung("vibemind"))
    assert r.status_code == 404 and v["gespeichert"] == []
    r = _post(c, WEG, felder, firma="vibemind", kopf=anmeldung("vibemind"))
    assert r.status_code == 303 and r.headers["location"] == _ziel("gespeichert")
    # Ordner gehen nie mit (die teilt der Betreiber zu); "-" heisst ausdruecklich ohne Figur
    assert v["gespeichert"] == [("vibemind", {"foliensatz": "standard", "figur": None, "ohne_figur": True,
                                              "stimme": f"konto:{S2}"}, marke.VON)]


def test_speichern_vorgaben_und_andere_marke_im_cookie(c, v):
    r = _post(c, WEG, {"foliensatz": "", "figur": "tux", "stimme": ""})
    assert r.status_code == 303
    assert v["gespeichert"][-1] == ("vibemind", {"foliensatz": None, "figur": "tux", "ohne_figur": False,
                                                  "stimme": None}, marke.VON)
    # die Seite wurde fuer markeb gebaut, das Cookie waehlt vibemind: nichts gespeichert
    r = _post(c, WEG, {"foliensatz": "", "figur": "", "stimme": ""}, firma="markeb")
    assert r.status_code == 422 and len(v["gespeichert"]) == 1


def test_speichern_satz_der_api(c, v):
    v["fehler"] = HTTPException(422, video_setup.FIGUR_NICHT_WAEHLBAR)
    r = _post(c, WEG, {"foliensatz": "", "figur": "leuchtturm", "stimme": ""})
    assert r.status_code == 422 and video_setup.FIGUR_NICHT_WAEHLBAR in r.text
    assert f'href="{SEITE}#video"' in r.text
    v["fehler"] = HTTPException(503, "Marketing-Datenbank nicht erreichbar")
    r = _post(c, WEG, {"foliensatz": "", "figur": "", "stimme": ""})
    assert r.status_code == 503


# --- Figuren ----------------------------------------------------------------------------------------------------

def test_upload_drei_dateien(c, v):
    r = _hochladen(c, [("zu", "zu.png", PNG + b"1"), ("halb", "halb.png", PNG + b"2"), ("offen", "o.png", PNG + b"3")],
                   {"name": "Eule"})
    assert r.status_code == 303 and r.headers["location"] == _ziel("figur_neu")
    assert v["angelegt"] == [("vibemind", "Eule", [PNG + b"1", PNG + b"2", PNG + b"3"], marke.VON)]
    # nur "zu" gefuellt (die leeren Felder schickt der Browser trotzdem mit): ein Bild
    r = _hochladen(c, [("zu", "zu.png", PNG + b"1"), ("halb", "", b""), ("offen", "", b"")], {"name": "Eule"})
    assert r.status_code == 303 and v["angelegt"][-1] == ("vibemind", "Eule", [PNG + b"1"], marke.VON)
    assert len(v["angelegt"]) == 2


@pytest.mark.parametrize("dateien", [
    [("zu", "zu.png", PNG + b"1"), ("offen", "o.png", PNG + b"3")],
    [("zu", "zu.png", PNG + b"1"), ("halb", "halb.png", PNG + b"2"), ("offen", "", b"")],
    [("halb", "halb.png", PNG + b"2"), ("offen", "o.png", PNG + b"3")],
])
def test_upload_zwei_von_drei_satz_der_anzahl(c, v, dateien):
    """Fix-Welle: zwei von drei Bildern sind weder eins noch drei. Die Seite sagt es mit dem Satz FIGUR_ANZAHL, bevor
    sie die API fragt (nicht "Ein Bild ist leer")."""
    r = _hochladen(c, dateien, {"name": "Eule"})
    assert r.status_code == 422 and video_setup.FIGUR_ANZAHL in r.text and video_setup.FIGUR_LEER not in r.text
    assert v["angelegt"] == []


def test_upload_ohne_csrf_oder_fremde_marke(c, v):
    body, ct = _mehrteilig({"firma": "vibemind", "name": "Eule"}, [("zu", "zu.png", PNG)])
    r = c.post(f"{WEG}/figur", headers={**H, "content-type": ct}, content=body, follow_redirects=False)
    assert r.status_code == 403
    r = _hochladen(c, [("zu", "zu.png", PNG)], {"name": "Eule"}, firma="markeb")
    assert r.status_code == 422 and v["angelegt"] == []


def test_upload_satz_der_api_auf_der_seite(c, v):
    v["fehler"] = HTTPException(422, video_setup.FIGUR_NICHT_QUADRATISCH)
    r = _hochladen(c, [("zu", "zu.png", PNG)], {"name": "Eule"})
    assert r.status_code == 422 and video_setup.FIGUR_NICHT_QUADRATISCH in r.text
    assert f'href="{SEITE}#video"' in r.text and len(v["angelegt"]) == 1
    # ohne "zu" sagt es die Seite mit dem Satz der API, ohne die API zu fragen
    v["fehler"] = None
    r = _hochladen(c, [("halb", "halb.png", PNG)], {"name": "Eule"})
    assert r.status_code == 422 and video_setup.FIGUR_ANZAHL in r.text and len(v["angelegt"]) == 1


def test_freigabe_zeigt_zahl(c, v):
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert "von 2 anderen Marken gewählt" in a
    v["stand"]["figuren"]["eigene"][0]["gewaehlt_von"] = 1
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert "von 1 anderen Marke gewählt" in a
    v["stand"]["figuren"]["eigene"][0].update(freigegeben=False, gewaehlt_von=0)
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert "anderen Marke" not in a and 'name="freigegeben" value="an">' in a
    # Schalter: angehakt gibt frei, sonst zurueck
    r = _post(c, f"{WEG}/figur/freigabe", {"kennung": "eule", "freigegeben": "an"})
    assert r.status_code == 303 and r.headers["location"] == _ziel("freigegeben")
    r = _post(c, f"{WEG}/figur/freigabe", {"kennung": "eule"})
    assert r.status_code == 303 and r.headers["location"] == _ziel("zurueckgenommen")
    assert v["freigabe"] == [("vibemind", "eule", True, marke.VON), ("vibemind", "eule", False, marke.VON)]


def test_loeschen_braucht_bestaetigung(c, v):
    r = _post(c, f"{WEG}/figur/loeschen", {"kennung": "eule"})
    assert r.status_code == 422 and v["geloescht"] == []
    r = _post(c, f"{WEG}/figur/loeschen", {"kennung": "eule", "bestaetigt": "an"})
    assert r.status_code == 303 and r.headers["location"] == _ziel("geloescht")
    assert v["geloescht"] == [("vibemind", "eule", marke.VON)]


def test_loeschen_nur_bei_hochgeladenen(c, v):
    v["stand"]["figuren"]["eigene"][0]["quelle"] = "haus"
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert f'action="{WEG}/figur/loeschen"' not in a and f'action="{WEG}/figur/freigabe"' in a


def test_vorschlag_verwerfen(c, v):
    r = _post(c, f"{WEG}/vorschlag", {"id": VID})
    assert r.status_code == 303 and r.headers["location"] == _ziel("verworfen")
    assert v["stand_gesetzt"] == [("vibemind", VID, "verworfen", marke.VON)]
    v["offen"] = False
    r = _post(c, f"{WEG}/vorschlag", {"id": VID})
    assert r.status_code == 422 and "Diesen Vorschlag gibt es nicht mehr offen." in r.text


# --- Person als Figur (Plan 2026-12-24-avatar-lippen, Aufgabe 3) -----------------------------------------------

CLIP = b"\x00\x00\x00\x18ftypmp42erfunden"
PERSON_FELDER = {"name": "Gesicht", "person": "Erfundene Person", "einwilligung_art": "schriftlich",
                 "bestaetigt": "an", "ausschnitt": "anfang"}
BESTAETIGUNG = "Ich bestätige: Diese Person hat der Nutzung ihres Bildes für KI-erzeugte Videos zugestimmt."


def person(**werte) -> dict:
    """Eigene Figur der Art person, wie video_figuren_fuer (121) sie liefert."""
    return {"kennung": "gesicht", "name": "Gesicht", "schild": "KI-generiert", "nennung": "", "quelle": "ablage",
            "fassung": "b" * 64, "bilder": 0, "eigen": True, "freigegeben": False, "art": "person",
            "gewaehlt_von": 0, "person": "Erfundene Person", "einwilligung_art": "schriftlich",
            "einwilligung_am": "2026-12-24T09:30:00.123456+00:00", **werte}


def _person_hochladen(c, dateien, felder=None, firma="vibemind", csrf=True):
    f = {"firma": firma, **({"csrf": huelle.csrf_marke()} if csrf else {}), **(felder or {})}
    body, ct = _mehrteilig(f, dateien)
    return c.post(f"{WEG}/person", headers={**H, "content-type": ct}, content=body, follow_redirects=False)


def _person_formular(a: str) -> str:
    return a.split(f'action="{WEG}/person"', 1)[1].split("</form>", 1)[0]


def _eintrag(a: str, kennung: str) -> str:
    """Der Listeneintrag einer eigenen Figur (an ihrem Feld kennung im ersten Formular)."""
    for li in a.split('<li class="figur">')[1:]:
        li = li.split("</li>", 1)[0]
        if f'name="kennung" value="{kennung}"' in li:
            return li
    raise AssertionError(kennung)


def test_formular_person_steht_da(c, v):
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert f'<form method="post" action="{WEG}/person" enctype="multipart/form-data"' in a
    # unter dem Formular zum Hochladen von Bildern
    assert a.index(f'action="{WEG}/figur"') < a.index(f'action="{WEG}/person"')
    f = _person_formular(a)
    assert f.count('name="csrf"') == 1 and '<input type="hidden" name="firma" value="vibemind">' in f
    assert '<input type="text" name="name" maxlength="60" required>' in f
    assert '<input type="text" name="person" maxlength="80" required>' in f
    assert '<input type="file" name="clip" accept="video/mp4,video/quicktime" required>' in f
    # zwei Auswahlknoepfe, keiner vorgewaehlt
    knoepfe = re.findall(r'<input type="radio" name="einwilligung_art" value="([^"]*)"([^>]*)>', f)
    assert [w for w, _ in knoepfe] == ["eigene", "schriftlich"]
    assert all("checked" not in rest for _, rest in knoepfe)
    # Pflicht-Kaestchen mit dem Satz der Bestaetigung
    assert f'<input type="checkbox" name="bestaetigt" value="an" required> {BESTAETIGUNG}</label>' in f
    # Ausschnitt: immer einer der drei, vorgewaehlt mitte
    wahl = f.split('<select name="ausschnitt">', 1)[1].split("</select>", 1)[0]
    assert re.findall(r'<option value="([^"]*)"', wahl) == ["anfang", "mitte", "ende"]
    assert re.findall(r'<option value="([^"]*)" selected>', wahl) == ["mitte"]
    assert "48 MB" in f and ">Hochladen</button>" in f


def test_person_hochladen_ruft_api(c, v):
    r = _person_hochladen(c, [("clip", "clip.mp4", CLIP)], PERSON_FELDER)
    assert r.status_code == 303 and r.headers["location"] == _ziel("person_neu")
    assert v["person"] == [("vibemind", "Gesicht", CLIP, "Erfundene Person", "schriftlich", True, "anfang",
                            marke.VON)]
    a = _abschnitt(c.get(f"{SEITE}?video=person_neu", headers=H).text)
    assert '<p class="erfolg">Die Person ist als Figur angelegt. Sie gilt nur für diese Marke.</p>' in a
    # ein Satz der API kommt auf die Seite (422), nichts weiter
    v["fehler"] = HTTPException(422, video_setup.PERSON_KEIN_VIDEO)
    r = _person_hochladen(c, [("clip", "bild.mp4", PNG)], PERSON_FELDER)
    assert r.status_code == 422 and video_setup.PERSON_KEIN_VIDEO in r.text and f'href="{SEITE}#video"' in r.text


def test_person_ohne_kaestchen(c, v):
    felder = {k: w for k, w in PERSON_FELDER.items() if k != "bestaetigt"}
    r = _person_hochladen(c, [("clip", "clip.mp4", CLIP)], felder)
    assert r.status_code == 422 and video_setup.PERSON_EINWILLIGUNG in r.text
    assert v["person"] == [("vibemind", "Gesicht", CLIP, "Erfundene Person", "schriftlich", False, "anfang",
                            marke.VON)]
    # ein anderer Wert als "an" ist ebenso nicht bestaetigt
    r = _person_hochladen(c, [("clip", "clip.mp4", CLIP)], {**felder, "bestaetigt": "ja"})
    assert r.status_code == 422 and v["person"][-1][5] is False


def test_person_ohne_datei(c, v):
    r = _person_hochladen(c, [], PERSON_FELDER)
    assert r.status_code == 422 and video_setup.PERSON_LEER in r.text
    # ein leeres Dateifeld schickt der Browser trotzdem mit: ebenso keine Datei
    r = _person_hochladen(c, [("clip", "", b"")], PERSON_FELDER)
    assert r.status_code == 422 and video_setup.PERSON_LEER in r.text
    assert v["person"] == []


def test_person_zu_gross(c, v, monkeypatch):
    assert marke_video.PERSON_KOERPER_MAX == video_setup.PERSON_BYTES_MAX + 64 * 1024
    gelesen = []

    async def _nie(self):          # der Koerper darf gar nicht erst gelesen werden
        gelesen.append(1)
        yield b""
    body, ct = _mehrteilig({"firma": "vibemind", "csrf": huelle.csrf_marke(), **PERSON_FELDER},
                           [("clip", "clip.mp4", CLIP)])
    monkeypatch.setattr("starlette.requests.Request.stream", _nie)
    r = c.post(f"{WEG}/person", headers={**H, "content-type": ct,
                                         "content-length": str(marke_video.PERSON_KOERPER_MAX + 1)},
               content=body, follow_redirects=False)
    assert r.status_code == 413 and gelesen == [] and v["person"] == []
    # der eigene Satz zum Clip (die Zahl aus der Grenze der API), nicht der Satz der Bilder
    assert marke_video.TEXTE["de"]["f_person_zu_gross"] in r.text
    assert "Der Clip ist zu groß. Erlaubt sind bis zu 48 MB. Hochgeladen wurde nichts." in r.text
    assert marke_video.TEXTE["de"]["f_zu_gross"] not in r.text
    c.cookies.set("sprache", "en")
    r = c.post(f"{WEG}/person", headers={**H, "content-type": ct,
                                         "content-length": str(marke_video.PERSON_KOERPER_MAX + 1)},
               content=body, follow_redirects=False)
    assert r.status_code == 413 and "The clip is too large. Up to 48 MB is allowed. Nothing was uploaded." in r.text
    # das Hochladen von Bildern bleibt beim Satz der Bilder
    c.cookies.set("sprache", "de")
    r = c.post(f"{WEG}/figur", headers={**H, "content-type": ct,
                                        "content-length": str(marke_video.FIGUR_KOERPER_MAX + 1)},
               content=body, follow_redirects=False)
    assert r.status_code == 413 and marke_video.TEXTE["de"]["f_zu_gross"] in r.text
    assert marke_video.TEXTE["de"]["f_person_zu_gross"] not in r.text
    assert gelesen == [] and v["person"] == [] and v["angelegt"] == []


def test_person_fremde_marke(c, v):
    r = _person_hochladen(c, [("clip", "clip.mp4", CLIP)], PERSON_FELDER, csrf=False)
    assert r.status_code == 403
    r = _person_hochladen(c, [("clip", "clip.mp4", CLIP)], PERSON_FELDER, firma="markeb")
    assert r.status_code == 422 and marke_video.TEXTE["de"]["f_firma"] in r.text
    assert v["person"] == []


def test_liste_zeigt_person(c, v):
    v["stand"]["figuren"]["eigene"].append(person())
    li = _eintrag(_abschnitt(c.get(SEITE, headers=H).text), "gesicht")
    assert '<p class="titel">Gesicht</p>' in li
    assert "Person: Erfundene Person" in li and "Schriftliche Einwilligung am 24.12.2026" in li
    # kein Schalter zur Freigabe; Loeschen heisst Widerrufen, daneben der Satz zu fertigen Videos
    assert 'name="freigegeben"' not in li and "/figur/freigabe" not in li
    assert f'action="{WEG}/figur/loeschen"' in li and 'name="bestaetigt" value="an" required' in li
    assert ">Einwilligung widerrufen und löschen</button>" in li
    assert "Fertige Videos mit dieser Person bleiben bestehen." in li
    # die andere Art der Einwilligung
    v["stand"]["figuren"]["eigene"][-1]["einwilligung_art"] = "eigene"
    li = _eintrag(_abschnitt(c.get(SEITE, headers=H).text), "gesicht")
    assert "Eigene Einwilligung am 24.12.2026" in li and "Schriftliche" not in li


def test_liste_bildfigur_unveraendert(c, v):
    """Der Eintrag einer Bildfigur, wie er vor Aufgabe 3 aussah, Zeichen fuer Zeichen; mit Feld art (121) wie ohne."""
    kopf = f'{marke.csrf_feld()}<input type="hidden" name="firma" value="vibemind">'
    feld = '<input type="hidden" name="kennung" value="eule">'
    vorher = ('<p class="titel">Eule</p><p class="meta">Schild: KI-Figur · von 2 anderen Marken gewählt</p>'
              f'<div class="marke-aktionen"><form method="post" action="{WEG}/figur/freigabe" class="anlegen">'
              f'{kopf}{feld}<label><input type="checkbox" name="freigegeben" value="an" checked> Für andere Marken '
              'freigegeben</label> <button type="submit" class="leise">Speichern</button></form>'
              f'<form method="post" action="{WEG}/figur/loeschen" class="anlegen">{kopf}{feld}<label>'
              '<input type="checkbox" name="bestaetigt" value="an" required> Ja, löschen</label> '
              '<button type="submit" class="leise">Löschen</button></form></div>')
    assert _eintrag(_abschnitt(c.get(SEITE, headers=H).text), "eule") == vorher
    v["stand"]["figuren"]["eigene"][0]["art"] = "mundbilder"
    v["stand"]["figuren"]["eigene"].append(person())
    assert _eintrag(_abschnitt(c.get(SEITE, headers=H).text), "eule") == vorher


def test_auswahl_nennt_person(c, v):
    v["stand"]["figuren"]["eigene"].append(person(name="<b>", person="<i>x</i>"))
    a = _abschnitt(c.get(SEITE, headers=H).text)
    wahl = a.split('<select name="figur">', 1)[1].split("</select>", 1)[0]
    assert re.findall(r'<option value="([^"]*)"', wahl) == ["", "-", "eule", "gesicht", "tux"]
    assert '<option value="gesicht">&lt;b&gt; (eigene Person)</option>' in wahl
    assert '<option value="eule" selected>Eule (eigene)</option>' in wahl
    li = _eintrag(a, "gesicht")
    assert '<p class="titel">&lt;b&gt;</p>' in li and "Person: &lt;i&gt;x&lt;/i&gt;" in li
    assert "<b>" not in a and "<i>" not in a


def test_texte_zweisprachig(c, v):
    neu = ("figur_person", "p_titel", "p_hinweis", "p_name", "p_person", "p_clip", "p_ausschnitt", "a_anfang",
           "a_mitte", "a_ende", "p_einwilligung", "e_eigene", "e_schriftlich", "p_bestaetigt", "m_person_neu",
           "l_person", "l_eigene", "l_schriftlich", "widerrufen", "videos_bleiben", "f_person_zu_gross", "g_p_leer",
           "g_p_zu_gross", "g_p_kein_video", "g_p_name", "g_p_einwilligung", "g_p_ausschnitt")
    for schluessel in neu:
        assert schluessel in marke_video.TEXTE["de"] and schluessel in marke_video.TEXTE["en"], schluessel
    assert set(marke_video.TEXTE["de"]) == set(marke_video.TEXTE["en"])
    # die englische Seite: Formular, Liste und Satz der API auf Englisch, ohne die deutschen Saetze
    c.cookies.set("sprache", "en")
    v["stand"]["figuren"]["eigene"].append(person())
    a = _abschnitt(c.get(SEITE, headers=H).text)
    for schluessel in neu:
        if not schluessel.startswith(("g_", "m_", "f_")) and "{" not in marke_video.TEXTE["en"][schluessel]:
            assert marke_video.TEXTE["en"][schluessel] in a, schluessel
    assert "Written consent on 24 Dec 2026" in a and "Gesicht (own person)" in a
    for schluessel in neu:
        if not schluessel.startswith("g_") and "{" not in marke_video.TEXTE["de"][schluessel]:
            assert marke_video.TEXTE["de"][schluessel] not in a or marke_video.TEXTE["de"][schluessel] == \
                marke_video.TEXTE["en"][schluessel], schluessel
    r = _person_hochladen(c, [], PERSON_FELDER)
    assert r.status_code == 422 and marke_video.TEXTE["en"]["g_p_leer"] in r.text
    assert video_setup.PERSON_LEER not in r.text


# --- Schluss-Fix F3, F4, F12 -------------------------------------------------------------------------------------

def test_widerruf_person_ordner_weg(c, v, caplog):
    v["stand"]["figuren"]["eigene"].append(person())
    li = _eintrag(_abschnitt(c.get(SEITE, headers=H).text), "gesicht")
    assert '<input type="hidden" name="art" value="person">' in li
    r = _post(c, f"{WEG}/figur/loeschen", {"kennung": "gesicht", "art": "person", "bestaetigt": "an"})
    assert r.status_code == 303 and r.headers["location"] == _ziel("geloescht")
    assert v["widerrufen"] == [("vibemind", "gesicht", marke.VON)] and v["geloescht"] == []
    assert not caplog.records


def test_widerruf_person_clip_liegt_anderswo(c, v, caplog):
    caplog.set_level("WARNING")
    v["ordner_weg"] = video_setup.ORDNER_NICHT_HIER
    r = _post(c, f"{WEG}/figur/loeschen", {"kennung": "gesicht", "art": "person", "bestaetigt": "an"})
    assert r.status_code == 303 and r.headers["location"] == _ziel("widerrufen_anderswo")
    assert "widerrufen_anderswo" in marke_video.MELDUNGEN
    # eine Warnung ohne Kennung, ohne Marke und ohne Namen
    assert caplog.records and all(r.levelname == "WARNING" for r in caplog.records)
    assert "gesicht" not in caplog.text and "vibemind" not in caplog.text
    a = _abschnitt(c.get(f"{SEITE}?video=widerrufen_anderswo", headers=H).text)
    satz = marke_video.TEXTE["de"]["m_widerrufen_anderswo"]
    assert f'<p class="fehler">{satz}</p>' in a and '<p class="erfolg">' not in a
    for teil in ("Einwilligung ist widerrufen", "Eintrag ist gelöscht", "hochgeladene Clip",
                 "anderen Zugang", "Betreiber"):
        assert teil in satz, teil
    assert "Die Figur ist gelöscht." not in a
    c.cookies.set("sprache", "en")
    a = _abschnitt(c.get(f"{SEITE}?video=widerrufen_anderswo", headers=H).text)
    assert marke_video.TEXTE["en"]["m_widerrufen_anderswo"] in a and satz not in a


def test_widerruf_person_clip_blieb_hier_liegen(c, v, caplog):
    """Schluss-Fix B5: lag der Ordner hier und liess sich nicht entfernen, sagt die Seite genau das - nicht, der Clip
    liege anderswo. Den Fehler samt Klasse loggt video_setup; die Route fuegt keine Zeile hinzu."""
    caplog.set_level("WARNING")
    v["ordner_weg"] = video_setup.ORDNER_BLIEB
    r = _post(c, f"{WEG}/figur/loeschen", {"kennung": "gesicht", "art": "person", "bestaetigt": "an"})
    assert r.status_code == 303 and r.headers["location"] == _ziel("widerrufen_blieb")
    assert "widerrufen_blieb" in marke_video.MELDUNGEN and "widerrufen_blieb" in marke_video.WARNUNGEN
    assert v["widerrufen"] == [("vibemind", "gesicht", marke.VON)] and not caplog.records
    a = _abschnitt(c.get(f"{SEITE}?video=widerrufen_blieb", headers=H).text)
    satz = marke_video.TEXTE["de"]["m_widerrufen_blieb"]
    assert f'<p class="fehler">{satz}</p>' in a and '<p class="erfolg">' not in a
    for teil in ("Einwilligung ist widerrufen", "Eintrag ist gelöscht", "liegt aber noch an diesem Zugang",
                 "nicht entfernen", "Betreiber muss ihn von Hand entfernen"):
        assert teil in satz, teil
    # ein zweiter Widerruf geht ueber die Seite nicht (der Eintrag ist geloescht): kein "noch einmal"
    assert "noch einmal" not in satz and "versuch" not in satz.lower()
    assert marke_video.TEXTE["de"]["m_widerrufen_anderswo"] not in a and "anderen Zugang" not in satz
    c.cookies.set("sprache", "en")
    a = _abschnitt(c.get(f"{SEITE}?video=widerrufen_blieb", headers=H).text)
    en = marke_video.TEXTE["en"]["m_widerrufen_blieb"]
    assert en in a and satz not in a
    for teil in ("still stored at this access point", "could not be removed", "operator has to remove it by hand"):
        assert teil in en, teil
    assert not re.search(r"\b(again|try)\b", en, re.IGNORECASE)


def test_loeschen_bildfigur_bleibt_beim_alten_weg(c, v):
    """Eine Bildfigur (auch mit einem Feld art, das nicht person ist) geht wie bisher ueber figur_loeschen."""
    for art in (None, "mundbilder", "Person"):
        felder = {"kennung": "eule", "bestaetigt": "an", **({"art": art} if art else {})}
        r = _post(c, f"{WEG}/figur/loeschen", felder)
        assert r.status_code == 303 and r.headers["location"] == _ziel("geloescht")
    assert v["geloescht"] == [("vibemind", "eule", marke.VON)] * 3 and v["widerrufen"] == []


def test_widerruf_person_ohne_bestaetigung_und_mit_absage(c, v):
    r = _post(c, f"{WEG}/figur/loeschen", {"kennung": "gesicht", "art": "person"})
    assert r.status_code == 422 and v["widerrufen"] == []
    v["fehler"] = HTTPException(422, "Figuren: Unbekannte Figur oder nicht die eigene.")
    r = _post(c, f"{WEG}/figur/loeschen", {"kennung": "gesicht", "art": "person", "bestaetigt": "an"})
    assert r.status_code == 422 and "Figuren: Unbekannte Figur oder nicht die eigene." in r.text


def test_satz_am_widerruf_nennt_videos_in_arbeit(c, v):
    """Schluss-Fix F4: fertige Videos bleiben; Videos in Arbeit behalten die schon gebauten Szenen mit der Person
    und werden damit fertig; wer das nicht will, verwirft sie vorher."""
    de, en = marke_video.TEXTE["de"]["videos_bleiben"], marke_video.TEXTE["en"]["videos_bleiben"]
    for teil in ("Fertige Videos", "in Arbeit", "schon gebauten Szenen", "verwirf"):
        assert teil in de, teil
    for teil in ("Finished videos", "in progress", "already built", "discard"):
        assert teil in en, teil
    v["stand"]["figuren"]["eigene"].append(person())
    li = _eintrag(_abschnitt(c.get(SEITE, headers=H).text), "gesicht")
    assert de in li


def test_person_formular_erst_mit_121(c, v):
    v["personen_da"] = False
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert f'action="{WEG}/person"' not in a and marke_video.TEXTE["de"]["p_titel"] not in a
    assert f'action="{WEG}/figur"' in a                       # das Hochladen von Bildern bleibt
    v["personen_da"] = True
    assert f'action="{WEG}/person"' in _abschnitt(c.get(SEITE, headers=H).text)


def test_person_formular_probe_scheitert(c, v, monkeypatch):
    def kaputt():
        raise RuntimeError("psql failed")
    monkeypatch.setattr(video_setup, "personen_eingerichtet", kaputt)
    r = c.get(SEITE, headers=H)
    assert r.status_code == 200 and f'action="{WEG}/person"' not in _abschnitt(r.text)
    assert f'action="{WEG}/figur"' in _abschnitt(r.text)


# --- Hoerprobe --------------------------------------------------------------------------------------------------

def _probe_adresse(c) -> str:
    a = _abschnitt(c.get(SEITE, headers=H).text)
    return re.search(r'<audio [^>]*src="([^"]+)"', a).group(1).replace("&amp;", "&")


def test_stimmprobe_route_reicht_durch(c, v):
    adresse = _probe_adresse(c)
    # ohne Anmeldung (das <audio> traegt keinen Bearer): die Signatur ist die Berechtigung
    r = c.get(adresse)
    assert r.status_code == 200 and r.content == b"ID3erfundener-ton"
    assert r.headers["content-type"] == "audio/mpeg"
    assert r.headers["cache-control"] == "private, max-age=86400"
    assert r.headers["x-content-type-options"] == "nosniff"
    # genau ein Aufruf mit der Kennung, ohne eigenes oeffnen
    assert v["proben"] == [((S1,), {})]
    # falsche Signatur, andere Kennung mit derselben Signatur, ungueltige Kennung: nichts geholt
    weg, _, frage = adresse.partition("?")
    q = dict(urllib.parse.parse_qsl(frage))
    assert c.get(weg + "?" + urllib.parse.urlencode({**q, "sig": "0" * 64})).status_code == 403
    assert c.get(f"{WEG}/stimmprobe/{S2}?{frage}").status_code == 403
    assert c.get(f"{WEG}/stimmprobe/kurz?{frage}").status_code == 404
    assert len(v["proben"]) == 1
    # keine Hoerprobe (404 der API) und Datenbank weg (503) bleiben ohne Text
    v["probe_fehler"] = HTTPException(404, "Keine Hörprobe")
    r = c.get(adresse)
    assert r.status_code == 404 and r.content == b""
    v["probe_fehler"] = HTTPException(503, "Marketing-Datenbank nicht erreichbar")
    assert c.get(adresse).status_code == 503


def test_probe_adresse_bleibt_im_zeitfenster_gleich(c, v):
    """Fix-Welle: bis ist auf ein festes Zeitfenster abgerundet; die Adresse bleibt ueber Seitenaufrufe gleich (der
    Browser nimmt die Hoerprobe aus dem Cache). Die Obergrenze (2 h und die Toleranz) bleibt."""
    fenster = marke_video.PROBE_FENSTER_S
    start = 1_800_000_000 - 1_800_000_000 % fenster            # Anfang eines Fensters (gerechnet ab nun + 2 h)
    start -= medien.GUELTIG_S % fenster
    eins = marke_video.probe_adresse("vibemind", S1, jetzt=start)
    assert eins == marke_video.probe_adresse("vibemind", S1, jetzt=start + 1)
    assert eins == marke_video.probe_adresse("vibemind", S1, jetzt=start + fenster - 1)
    assert eins != marke_video.probe_adresse("vibemind", S1, jetzt=start + fenster)
    for jetzt in (start, start + 1, start + fenster - 1, start + 12345):
        bis = int(dict(urllib.parse.parse_qsl(marke_video.probe_adresse("vibemind", S1, jetzt=jetzt)
                                              .partition("?")[2]))["bis"])
        assert jetzt + medien.GUELTIG_S - fenster < bis <= jetzt + medien.GUELTIG_S and bis % fenster == 0
    assert 0 < fenster <= 30 * 60
    # zwei Aufrufe der Seite: dieselbe Adresse, und die Route nimmt sie an
    assert _probe_adresse(c) == _probe_adresse(c)
    assert c.get(_probe_adresse(c)).status_code == 200


def test_kein_skript_und_keine_fremde_adresse(c, v):
    r = c.get(SEITE, headers=H)
    a = _abschnitt(r.text)
    assert "<script" not in a and "storage.googleapis.com" not in a and "http" not in a
    assert re.findall(r'(?:src|href|action)="(?!/oberflaeche/)', a) == []
    assert "media-src 'self'" in r.headers["content-security-policy"]


def test_englisch(c, v):
    c.cookies.set("sprache", "en")
    v["stand"]["setup"]["hinweise"] = ["figur_nicht_mehr_erlaubt", "foliensatz_nicht_gemeldet",
                                       "skill_nicht_gemeldet", "stimme_nicht_gemeldet"]
    v["stand"]["setup"]["code_ordner"] = []
    a = _abschnitt(c.get(SEITE, headers=H).text)
    for satz in ("Slide set", "as the computer sets it", "Plain", "Explainer frame with figure",
                 "computer default", "no figure", "– shared", "as in the brand profile", "Voice samples",
                 "Figures of this brand", "chosen by 2 other brands", "Upload a new figure", "Discard",
                 "Folders are assigned by the operator.", "Images from: fotos", "Code from: none",
                 "The chosen figure is no longer shared.",
                 "The chosen voice is no longer in the account. Videos wait until another one is chosen."):
        assert satz in a, satz
    sichtbar = re.sub(r"<[^>]+>", " ", a)        # Feldnamen (freigegeben, stimme) sind kein Text der Seite
    for wort in ("Foliensatz", "Stimme", "Figuren", "freigegeben", "Hörprobe", "Rechner", "Ordner", "Speichern",
                 "Verwerfen", "Löschen", "gewählt"):
        assert wort not in sichtbar, wort
    # ein Satz der API kommt in der Sprache der Seite
    v["fehler"] = HTTPException(422, video_setup.FIGUR_NICHT_QUADRATISCH)
    r = _hochladen(c, [("zu", "zu.png", PNG)], {"name": "Eule"})
    assert r.status_code == 422 and "Figures: The images must be square." in r.text
    assert video_setup.FIGUR_NICHT_QUADRATISCH not in r.text


def test_stilregel_fuer_figuren():
    """Video-Setup-Anschluss, Teil 6: li.figur hat eigene Regeln im Stylesheet, passend zur Stimmenliste (Zeile mit
    Abstand 12px, Kaestchen und Text nebeneinander in normaler Schrift, der Satz zu den Videos einer Person auf eigener
    Zeile). Die Figur steht in ul.unterlagen-liste."""
    html = marke_video._eigene_figur(_k_probe(), "", {"kennung": "eule", "name": "Eule", "quelle": "ablage"})
    assert html.startswith('<li class="figur">')
    stil = huelle.STIL
    assert "ul.unterlagen-liste li.figur .marke-aktionen { gap: 12px; }" in stil
    assert ("ul.unterlagen-liste li.figur .anlegen label { display: flex; align-items: center; gap: 6px; "
            "font-weight: 400; }") in stil
    assert "ul.unterlagen-liste li.figur .marke-aktionen p.meta { flex-basis: 100%; margin: 0; }" in stil


def _k_probe():
    from starlette.requests import Request
    anfrage = Request({"type": "http", "method": "GET", "path": "/", "headers": [], "query_string": b""})
    return huelle.Kontext(request=anfrage, sprache="de", firma="vibemind")
