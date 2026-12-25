"""Werte einer Marke am PC (Video-Setup je Marke, Aufgabe 6): Setup zu festen Werten, Stimme, Aufrufe der API.
Ohne Netz: jeder Aufruf geht ueber ein nachgebautes `oeffnen`."""
import dataclasses
import hashlib
import io
import json
import logging
import re
import urllib.error

import pytest

from spaces.marketing.claw import video_foliensatz, video_setup, video_slides
from spaces.marketing.claw.video_setup import Werte, stimme_fuer, werte

API = "https://vm.beispiel.test:5510"
SCHLUESSEL = "geheim-123"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


class Antwort(io.BytesIO):
    def __init__(self, roh: bytes, status: int = 200):
        super().__init__(roh)
        self.status = status
        self.headers = {}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Netz:
    """Nachgebautes oeffnen: zeichnet Methode, Adresse, Kopf und Rumpf auf und antwortet mit `antwort`."""

    def __init__(self, antwort=None, status: int = 200, fehler: Exception | None = None):
        self.antwort, self.status, self.fehler = antwort, status, fehler
        self.gesehen: list[dict] = []

    def __call__(self, req, timeout):
        self.gesehen.append({"methode": req.get_method(), "adresse": req.full_url,
                             "schluessel": req.get_header("X-bild-key"), "typ": req.get_header("Content-type"),
                             "rumpf": json.loads(req.data) if req.data else None, "zeit": timeout})
        if self.fehler is not None:
            raise self.fehler
        roh = self.antwort if isinstance(self.antwort, bytes) else json.dumps(self.antwort).encode()
        return Antwort(roh, self.status)


def setup(**felder) -> dict:
    """Setup wie video_setup_lesen (117) es liefert; ohne Angabe die Leerwerte einer Marke ohne Zeile."""
    s = {"foliensatz": None, "figur": None, "ohne_figur": False, "stimme": None, "bild_ordner": [],
         "code_ordner": [], "skills": {}, "hinweise": [], "figuren_gesperrt": []}
    s.update(felder)
    return s


def figur(kennung: str = "eule", **felder) -> dict:
    f = {"kennung": kennung, "name": kennung.capitalize(), "schild": "KI-Figur", "nennung": "",
         "quelle": "ablage", "fassung": "a" * 64, "bilder": 3}
    f.update(felder)
    return f


# --- Foliensatz ---------------------------------------------------------------------------------------------------

def test_foliensatz_erklaer_standard_skill_vorgabe():
    assert video_foliensatz.HAUS == ("standard", "erklaer")
    assert [video_foliensatz.art(n) for n in (None, "", "standard", "erklaer", "muster-erklaer")] == [
        "vorgabe", "vorgabe", "haus", "haus", "skill"]
    for vorgabe in (False, True):
        assert video_foliensatz.rahmen_an("erklaer", vorgabe) is True
        assert video_foliensatz.rahmen_an("standard", vorgabe) is False
        assert video_foliensatz.rahmen_an(None, vorgabe) is vorgabe
        assert video_foliensatz.rahmen_an("muster-erklaer", vorgabe) is vorgabe
    # dasselbe ueber werte(): Foliensatz und Art im Ergebnis, Rahmen nach Foliensatz, sonst Vorgabe des Rechners
    an = {"WERKBANK_ERKLAER": "1"}
    w = werte({"setup": setup(foliensatz="erklaer")}, {})
    assert (w.foliensatz, w.foliensatz_art, w.rahmen) == ("erklaer", "haus", True)
    w = werte({"setup": setup(foliensatz="standard")}, an)
    assert (w.foliensatz, w.foliensatz_art, w.rahmen) == ("standard", "haus", False)
    w = werte({"setup": setup(foliensatz="muster-erklaer")}, an)
    assert (w.foliensatz, w.foliensatz_art, w.rahmen) == ("muster-erklaer", "skill", True)
    w = werte({"setup": setup()}, {})
    assert (w.foliensatz, w.foliensatz_art, w.rahmen) == ("", "vorgabe", False)


# --- Ohne Setup wie heute -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("eingabe, umgebung, rahmen, figur", [
    ({}, {}, False, "tux"),
    ({"stil": "erklaer"}, {"WERKBANK_FIGUR": "Eule"}, True, "eule"),
    ({"figur": " Fuchs "}, {"WERKBANK_ERKLAER": "1", "WERKBANK_FIGUR": "eule"}, True, "fuchs"),
    ({"stil": "anders"}, {"WERKBANK_ERKLAER": " 1 ", "WERKBANK_FIGUR": ""}, True, "tux"),
])
def test_ohne_setup_wie_heute(eingabe, umgebung, rahmen, figur):
    w = werte({"mandant": "acme", "eingabe": eingabe}, umgebung)
    assert w == Werte(foliensatz="", foliensatz_art="vorgabe", rahmen=rahmen, figur=figur,
                      figur_name=figur.capitalize(), schild="KI-Figur", nennung="", figur_fassung="",
                      figur_quelle="haus", figur_art="mundbilder", figur_ausschnitt="mitte", stimme=None,
                      bild_ordner=None, code_ordner=None, skills={}, hinweise=())


def test_ohne_setup_liest_die_umgebung_des_prozesses(monkeypatch):
    monkeypatch.setenv("WERKBANK_ERKLAER", "1")
    monkeypatch.setenv("WERKBANK_FIGUR", "eule")
    w = werte({"eingabe": {}, "setup": None})
    assert (w.rahmen, w.figur) == (True, "eule")


@pytest.mark.parametrize("kaputt", [None, "x", [], ["setup"], 5])
def test_werk_kein_objekt_wie_leeres_werk(kaputt):
    umgebung = {"WERKBANK_ERKLAER": "1", "WERKBANK_FIGUR": "eule"}
    assert werte(kaputt, umgebung) == werte({}, umgebung)
    assert werte(kaputt, {}) == werte({}, {})


# --- Figur aus der Ablage: wann Ablage und Fassung an figur_dateien gehen ------------------------------------------

class Bilder:
    """Nachgebautes holen fuer figur_ablage: liefert einen Satz, dessen Pruefsumme `fassung` ist."""

    def __init__(self, fehlt: str | None = None):
        self.satz = {t: PNG + t.encode() * 4 for t in ("zu", "halb", "offen")}
        self.fassung = hashlib.sha256(b"".join(self.satz[t] for t in ("zu", "halb", "offen"))).hexdigest()
        self.fehlt, self.aufrufe = fehlt, []

    def __call__(self, kennung, teil):
        self.aufrufe.append((kennung, teil))
        return None if teil == self.fehlt else self.satz[teil]


@pytest.fixture
def figuren_ablage(tmp_path, monkeypatch):
    ort = tmp_path / "figuren"
    monkeypatch.setenv("WERKBANK_FIGUREN_ABLAGE", str(ort))
    return ort


def ablage_werte(fassung: str, **anders) -> Werte:
    return dataclasses.replace(werte({"setup": setup(figur=figur("eule", fassung=fassung))}, {}), **anders)


def test_figur_ablage_geholt_und_geprueft(figuren_ablage):
    holen = Bilder()
    w = ablage_werte(holen.fassung)
    assert (w.figur, w.figur_quelle, w.figur_fassung) == ("eule", "ablage", holen.fassung)
    assert video_setup.figur_ablage(w, holen) == (figuren_ablage, holen.fassung)
    assert len(holen.aufrufe) == 3
    assert set(video_slides.figur_dateien("eule", figuren_ablage, holen.fassung).values()) == {
        figuren_ablage / "eule" / holen.fassung / f"{t}.png" for t in ("zu", "halb", "offen")}


def test_figur_ablage_quelle_nicht_ablage(figuren_ablage):
    holen = Bilder()
    for quelle in ("haus", "", "repo"):
        assert video_setup.figur_ablage(ablage_werte(holen.fassung, figur_quelle=quelle), holen) is None
    assert video_setup.figur_ablage(ablage_werte(holen.fassung, figur=None), holen) is None
    assert holen.aufrufe == []


@pytest.mark.parametrize("fassung", ["", "kurz", "A" * 64, "../" + "a" * 61])
def test_figur_ablage_fassung_ohne_muster(figuren_ablage, fassung):
    holen = Bilder()
    assert video_setup.figur_ablage(ablage_werte(fassung), holen) is None
    assert holen.aufrufe == []


def test_figur_ablage_satz_nicht_vollstaendig(figuren_ablage):
    holen = Bilder(fehlt="offen")
    assert video_setup.figur_ablage(ablage_werte(holen.fassung), holen) is None
    falsch = Bilder()                       # vollstaendig, aber ein anderer Satz als die Fassung
    assert video_setup.figur_ablage(ablage_werte("c" * 64), falsch) is None
    assert not (figuren_ablage / "eule" / ("c" * 64)).exists()


# --- Mit Setup ----------------------------------------------------------------------------------------------------

def test_auftrag_schaltet_rahmen_ein():
    w = werte({"eingabe": {"stil": "erklaer"}, "setup": setup(foliensatz="standard")}, {})
    assert w.rahmen is True
    # nur einschalten: ein Auftrag ohne stil laesst den Rahmen des Foliensatzes
    assert werte({"eingabe": {"stil": "standard"}, "setup": setup(foliensatz="erklaer")}, {}).rahmen is True


def test_ohne_figur():
    w = werte({"eingabe": {"figur": "tux"}, "setup": setup(ohne_figur=True)}, {"WERKBANK_FIGUR": "tux"})
    assert (w.figur, w.figur_name, w.schild, w.nennung, w.figur_fassung, w.figur_quelle) == (None, "", "", "", "", "")


def test_figur_des_setups():
    f = figur("eule", name="Eule Ella", schild="Maskottchen", nennung="Gezeichnet im Haus")
    w = werte({"eingabe": {}, "setup": setup(figur=f)}, {"WERKBANK_FIGUR": "tux"})
    assert (w.figur, w.figur_name, w.schild, w.nennung, w.figur_fassung, w.figur_quelle) == (
        "eule", "Eule Ella", "Maskottchen", "Gezeichnet im Haus", "a" * 64, "ablage")
    # leeres Schild bleibt leer (kein Schild), nicht die Vorgabe
    assert werte({"setup": setup(figur=figur(schild=""))}, {}).schild == ""
    # keine Figur gewaehlt, kein Hinweis: die Vorgabe des Rechners
    w = werte({"setup": setup()}, {"WERKBANK_FIGUR": "fuchs"})
    assert (w.figur, w.figur_name, w.schild, w.figur_quelle) == ("fuchs", "Fuchs", "KI-Figur", "haus")
    assert werte({"setup": setup()}, {}).figur == "tux"


def test_auftrag_figur_nur_wenn_erlaubt():
    eule = setup(figur=figur("eule"))
    assert werte({"eingabe": {"figur": "fremd"}, "setup": eule}, {}).figur == "eule"
    assert werte({"eingabe": {"figur": "Eule"}, "setup": eule}, {}).figur == "eule"
    w = werte({"eingabe": {"figur": "tux"}, "setup": eule}, {})
    assert (w.figur, w.figur_name, w.schild, w.figur_quelle, w.figur_fassung) == ("tux", "Tux", "KI-Figur", "haus", "")
    # ohne gewaehlte Figur gilt eine fremde Figur des Auftrags ebenso nicht
    assert werte({"eingabe": {"figur": "fremd"}, "setup": setup()}, {"WERKBANK_FIGUR": "tux"}).figur == "tux"


def test_figur_null_mit_hinweis():
    """Fix-Welle W2: die gewaehlte Figur darf die Marke nicht mehr nutzen -> das Video laeuft ohne Figur (wie Seite und
    117 es sagen), auch wenn die Vorgabe des Rechners tux ist."""
    nicht_mehr = setup(hinweise=["figur_nicht_mehr_erlaubt"])
    w = werte({"setup": nicht_mehr}, {})
    assert (w.figur, w.figur_name, w.schild) == (None, "", "") and w.hinweise == ("figur_nicht_mehr_erlaubt",)
    assert werte({"setup": nicht_mehr}, {"WERKBANK_FIGUR": "tux"}).figur is None
    w = werte({"setup": nicht_mehr}, {"WERKBANK_FIGUR": "eule"})
    assert (w.figur, w.figur_name, w.schild) == (None, "", "")
    # ein Auftrag mit tux, die die Marke nutzen darf, gilt weiter (wie heute); gesperrt nicht
    assert werte({"eingabe": {"figur": "tux"}, "setup": nicht_mehr}, {}).figur == "tux"
    gesperrt = setup(hinweise=["figur_nicht_mehr_erlaubt"], figuren_gesperrt=["tux"])
    assert werte({"eingabe": {"figur": "tux"}, "setup": gesperrt}, {}).figur is None


def test_vorgabe_figur_nur_wenn_erlaubt():
    """Fix-Welle W2: die Vorgabe des Rechners gilt nur, wenn sie nicht in figuren_gesperrt steht. Eine Figur, die die
    Datenbank nicht kennt (nur im Repository), steht dort nie und gilt wie heute."""
    tux_zu = setup(figuren_gesperrt=["tux"])
    w = werte({"setup": tux_zu}, {})
    assert (w.figur, w.figur_name, w.schild, w.figur_quelle) == (None, "", "", "")
    assert werte({"setup": tux_zu}, {"WERKBANK_FIGUR": "Tux"}).figur is None
    assert werte({"setup": tux_zu}, {"WERKBANK_FIGUR": "fuchs"}).figur == "fuchs"         # der Datenbank unbekannt
    assert werte({"setup": setup(figuren_gesperrt=["anker"])}, {}).figur == "tux"
    # die gewaehlte Figur liefert die Datenbank nur, wenn die Marke sie nutzen darf: sie gilt
    assert werte({"setup": setup(figur=figur("eule"), figuren_gesperrt=["tux"])}, {}).figur == "eule"


def test_auftrag_figur_gesperrt():
    """Fix-Welle W2: eine Figur aus dem Auftrag, die die Marke nicht nutzen darf, gilt nicht: dann die Figur der
    Marke, sonst die Vorgabe, wenn erlaubt, sonst keine."""
    tux_zu = setup(figuren_gesperrt=["tux"])
    assert werte({"eingabe": {"figur": "tux"}, "setup": tux_zu}, {}).figur is None
    assert werte({"eingabe": {"figur": "TUX"}, "setup": tux_zu}, {"WERKBANK_FIGUR": "tux"}).figur is None
    assert werte({"eingabe": {"figur": "tux"}, "setup": setup(figur=figur("eule"), figuren_gesperrt=["tux"])},
                 {}).figur == "eule"
    assert werte({"eingabe": {"figur": "tux"}, "setup": tux_zu}, {"WERKBANK_FIGUR": "fuchs"}).figur == "fuchs"
    # die gewaehlte Figur im Auftrag gilt, auch wenn sie (falsch) in der Liste stuende
    eule = setup(figur=figur("eule"), figuren_gesperrt=["eule"])
    assert werte({"eingabe": {"figur": "eule"}, "setup": eule}, {}).figur == "eule"


@pytest.mark.parametrize("kaputt", ["fehlt", "tux", None, {"tux": True}, 5])
def test_gesperrte_figuren_falsche_form_schliesst(kaputt):
    """Ohne figuren_gesperrt (aelteres 117) oder in falscher Form ist unbekannt, was die Marke nutzen darf: keine
    Vorgabe und keine Figur aus dem Auftrag (ausser der gewaehlten); die gewaehlte Figur gilt."""
    s = setup()
    if kaputt == "fehlt":
        del s["figuren_gesperrt"]
    else:
        s["figuren_gesperrt"] = kaputt
    assert werte({"setup": s}, {}).figur is None
    assert werte({"eingabe": {"figur": "tux"}, "setup": s}, {"WERKBANK_FIGUR": "fuchs"}).figur is None
    assert werte({"setup": {**s, "figur": figur("eule")}}, {}).figur == "eule"
    # Eintraege, die keine Zeichenkette sind, zaehlen nicht; die gueltigen schon
    assert werte({"setup": setup(figuren_gesperrt=[None, 3, "tux"])}, {}).figur is None


# --- Art und Ausschnitt der Figur (Avatar mit Lippen-Bewegung) -----------------------------------------------------

def test_werte_tragen_art_und_ausschnitt():
    setup = {"figur": {"kennung": "sprecherin", "name": "Sprecherin", "schild": "KI-generiert", "nennung": "",
                       "quelle": "ablage", "fassung": "a" * 64, "art": "person", "ausschnitt": "ende"}}
    w = video_setup.werte({"setup": setup}, {})
    assert (w.figur, w.figur_art, w.figur_ausschnitt) == ("sprecherin", "person", "ende")
    # jeder gueltige Ausschnitt geht durch, auch an einer Bildfigur
    for ausschnitt in ("anfang", "mitte", "ende"):
        w = werte({"setup": {"figur": figur("eule", art="mundbilder", ausschnitt=ausschnitt)}}, {})
        assert (w.figur_art, w.figur_ausschnitt) == ("mundbilder", ausschnitt)


def test_werte_figur_des_hauses_erbt_art_der_person_nicht():
    """Gilt tux aus dem Auftrag statt der Person des Setups, ist tux eine Bildfigur mit Ausschnitt mitte."""
    person = setup(figur=figur("sprecherin", art="person", ausschnitt="anfang"))
    w = werte({"eingabe": {"figur": "tux"}, "setup": person}, {})
    assert (w.figur, w.figur_art, w.figur_ausschnitt) == ("tux", "mundbilder", "mitte")


@pytest.mark.parametrize("art,ausschnitt", [(None, None), ("hologramm", "oben"), (7, []), ("Person", "Ende"),
                                            ("fehlt", "fehlt")])
def test_werte_unbekannte_art_ist_bildfigur(art, ausschnitt):
    f = figur("eule", art=art, ausschnitt=ausschnitt)
    for feld, wert in (("art", art), ("ausschnitt", ausschnitt)):
        if wert == "fehlt":
            del f[feld]
    w = werte({"setup": setup(figur=f)}, {})
    assert (w.figur, w.figur_art, w.figur_ausschnitt) == ("eule", "mundbilder", "mitte")


def test_werte_ohne_figur_leer():
    person = figur("sprecherin", art="person", ausschnitt="ende")
    w = werte({"eingabe": {"figur": "sprecherin"}, "setup": setup(ohne_figur=True, figur=person)}, {})
    assert (w.figur, w.figur_art, w.figur_ausschnitt) == (None, "", "")
    # ebenso, wenn die Figur nicht mehr erlaubt ist und wenn das Setup nicht lesbar ist
    w = werte({"setup": setup(hinweise=["figur_nicht_mehr_erlaubt"])}, {})
    assert (w.figur, w.figur_art, w.figur_ausschnitt) == (None, "", "")
    w = werte({"setup": {"nicht_lesbar": True}}, {})
    assert (w.figur, w.figur_art, w.figur_ausschnitt) == (None, "", "")


def test_werte_ohne_setup_wie_heute():
    w = video_setup.werte({"eingabe": {}}, {})
    assert (w.figur, w.figur_art, w.figur_ausschnitt) == ("tux", "mundbilder", "mitte")


# --- Setup nicht lesbar (Fix-Welle W1) ------------------------------------------------------------------------------

NICHT_LESBAR = {"nicht_lesbar": True}


def test_nicht_lesbar_schliesst():
    """Ein Setup, das sich nicht lesen liess: keine Ordner (nie alle), keine Figur, keine Stimme aus dem Setup, Hinweis
    setup_nicht_lesbar (der Aufrufer laesst das Werk warten); sonst wie ein leeres Setup."""
    assert video_setup.SETUP_NICHT_LESBAR == "setup_nicht_lesbar"
    umgebung = {"WERKBANK_FIGUR": "tux", "WERKBANK_ERKLAER": "1"}
    w = werte({"eingabe": {"figur": "tux", "stil": "erklaer"}, "setup": dict(NICHT_LESBAR), "stimme": "anna"},
              umgebung)
    assert w == Werte(foliensatz="", foliensatz_art="vorgabe", rahmen=True, figur=None, figur_name="", schild="",
                      nennung="", figur_fassung="", figur_quelle="", figur_art="", figur_ausschnitt="", stimme=None,
                      bild_ordner=frozenset(),
                      code_ordner=frozenset(), skills={}, hinweise=("setup_nicht_lesbar",))
    assert werte({"setup": dict(NICHT_LESBAR)}, {}).rahmen is False
    # was sonst noch im Zeichen stuende, gilt nicht
    mehr = {**NICHT_LESBAR, **setup(bild_ordner=["doku"], figur=figur("eule"), stimme="anna", foliensatz="erklaer")}
    assert werte({"setup": mehr}, {}) == werte({"setup": dict(NICHT_LESBAR)}, {})
    assert stimme_fuer({"setup": mehr, "stimme": "ben"}, {}, NAMEN, KONTO) == ("ben", False)
    # ein Setup mit nicht_lesbar anders als True ist ein normales Setup
    assert werte({"setup": {**setup(), "nicht_lesbar": False}}, {}).hinweise == ()


def test_modulkopf_liste_fuer_den_anschluss():
    """G1 und W1: der Kopf nennt die Punkte fuer den Anschluss, ohne Zeilennummern."""
    kopf = video_setup.__doc__
    assert not re.search(r"\.py:\d+|:\d{2,}\b", kopf), kopf
    for teil in ("figur_ablage", "video_rendern", "video_clip_figur_setzen", "video_szene_clip_setzen",
                 "standard_ersatz=True", "setup_nicht_lesbar", "direkten Weg"):
        assert teil in kopf, teil


def test_ordner_mengen():
    w = werte({"setup": setup(bild_ordner=["doku", "bilder_a"], code_ordner=["src"])}, {})
    assert w.bild_ordner == frozenset({"doku", "bilder_a"}) and w.code_ordner == frozenset({"src"})
    w = werte({"setup": setup()}, {})
    assert w.bild_ordner == frozenset() and w.code_ordner == frozenset()      # leer heisst keine, nicht alle
    # falsche Form: keine Ordner (nie alle)
    w = werte({"setup": setup(bild_ordner="doku", code_ordner=None)}, {})
    assert w.bild_ordner == frozenset() and w.code_ordner == frozenset()


def test_stimme_und_skills_aus_dem_setup():
    w = werte({"setup": setup(stimme="konto:Abcd1234Efgh", skills={"erklaervideo": "muster-erklaer"})}, {})
    assert w.stimme == "konto:Abcd1234Efgh" and w.skills == {"erklaervideo": "muster-erklaer"}


def test_hinweis_foliensatz_nicht_gemeldet():
    w = werte({"setup": setup(foliensatz=None, hinweise=["foliensatz_nicht_gemeldet"])}, {"WERKBANK_ERKLAER": "1"})
    assert (w.foliensatz, w.foliensatz_art, w.rahmen) == ("", "vorgabe", True)
    assert w.hinweise == ("foliensatz_nicht_gemeldet",)
    assert w.figur == "tux"                       # der Hinweis betrifft die Figur nicht


def test_hinweis_skill_nicht_gemeldet_und_unbekannte():
    w = werte({"setup": setup(skills={}, hinweise=["skill_nicht_gemeldet", "neu_unbekannt",
                                                    "figur_nicht_mehr_erlaubt"])}, {})
    assert w.hinweise == ("skill_nicht_gemeldet", "neu_unbekannt", "figur_nicht_mehr_erlaubt")
    assert w.skills == {}


def test_werte_ist_eingefroren():
    w = werte({"setup": setup()}, {})
    with pytest.raises(AttributeError):
        w.figur = "eule"


# --- Stimme -------------------------------------------------------------------------------------------------------

NAMEN = frozenset({"standard", "anna", "ben"})
KONTO = frozenset({"Abcd1234Efgh"})


def test_stimme_reihenfolge():
    werk = {"stimme_wahl": "ben", "stimme": "anna", "setup": setup(stimme="konto:Abcd1234Efgh")}
    assert stimme_fuer(werk, {"stimme_wahl": "anna"}, NAMEN, KONTO) == ("anna", False)            # Szene
    assert stimme_fuer(werk, {}, NAMEN, KONTO) == ("ben", False)                                 # Werk
    werk = {"stimme": "anna", "setup": setup(stimme="konto:Abcd1234Efgh")}
    assert stimme_fuer(werk, {"stimme_wahl": ""}, NAMEN, KONTO) == ("konto:Abcd1234Efgh", False)  # Setup
    werk = {"stimme": "anna", "setup": setup()}
    assert stimme_fuer(werk, {}, NAMEN, KONTO) == ("anna", False)                                # Markenprofil
    assert stimme_fuer({}, {}, NAMEN, KONTO) == ("standard", False)                              # standard


def test_stimme_gewaehlt_unbekannt_wartet_wie_heute():
    assert stimme_fuer({"setup": setup(stimme="cara")}, {}, NAMEN, KONTO) == ("cara", True)
    assert stimme_fuer({"stimme_wahl": "cara"}, {}, NAMEN, KONTO) == ("cara", True)
    assert stimme_fuer({"setup": setup(stimme="anna")}, {}, None, KONTO) == ("anna", True)     # nicht feststellbar
    assert stimme_fuer({}, {"stimme_wahl": "Ungueltig!"}, NAMEN, KONTO) == ("Ungueltig!", True)
    # Markenstimme: wartet nie; auf dem direkten Weg spricht eine nicht eingetragene als standard
    assert stimme_fuer({"stimme": "cara"}, {}, NAMEN, KONTO) == ("cara", False)
    assert stimme_fuer({"stimme": "cara"}, {}, NAMEN, KONTO, standard_ersatz=True) == ("standard", False)
    assert stimme_fuer({"stimme": "cara"}, {}, None, KONTO, standard_ersatz=True) == ("cara", False)


def test_konto_stimme_unbekannt_wartet():
    assert stimme_fuer({"setup": setup(stimme="konto:Zzzz9999Yyyy")}, {}, NAMEN, KONTO) == ("konto:Zzzz9999Yyyy", True)
    assert stimme_fuer({"setup": setup(stimme="konto:kurz")}, {}, NAMEN, frozenset({"kurz"})) == ("konto:kurz", True)
    assert stimme_fuer({}, {"stimme_wahl": "konto:Abcd1234Efgh"}, NAMEN, KONTO) == ("konto:Abcd1234Efgh", False)


def test_konto_nicht_feststellbar_wartet():
    assert stimme_fuer({"setup": setup(stimme="konto:Abcd1234Efgh")}, {}, NAMEN, None) == ("konto:Abcd1234Efgh", True)


def test_konto_ueber_den_sprech_dienst_wartet():
    """W3: auf dem Weg ueber den Sprech-Dienst uebergibt der Aufrufer eine leere Menge fuer konto; eine Wahl
    konto:<kennung> gilt dann als unbekannt und die Szene wartet. Mit der Kennung in der Menge wird sie genommen."""
    for werk, szene in (({"setup": setup(stimme="konto:Abcd1234Efgh")}, {}),
                        ({"stimme_wahl": "konto:Abcd1234Efgh"}, {}), ({}, {"stimme_wahl": "konto:Abcd1234Efgh"})):
        assert stimme_fuer(werk, szene, NAMEN, frozenset()) == ("konto:Abcd1234Efgh", True)
        assert stimme_fuer(werk, szene, NAMEN, KONTO) == ("konto:Abcd1234Efgh", False)
    assert "leere Menge" in stimme_fuer.__doc__ and "Sprech-Dienst" in stimme_fuer.__doc__


def test_stimme_nicht_gemeldet_wird_durchgereicht():
    w = werte({"setup": setup(stimme="konto:Zzzz9999Yyyy", hinweise=["stimme_nicht_gemeldet"])}, {})
    assert w.stimme == "konto:Zzzz9999Yyyy" and w.hinweise == ("stimme_nicht_gemeldet",)


# --- Aufrufe der API ----------------------------------------------------------------------------------------------

BASIS = API + "/api/marke/arbeiter/video-setup"


def test_holen_gibt_den_inhalt_von_setup():
    netz = Netz({"setup": setup(stimme="anna")})
    assert video_setup.holen(API + "/", f" {SCHLUESSEL}\r\n", "acme", oeffnen=netz) == setup(stimme="anna")
    g = netz.gesehen[0]
    assert (g["methode"], g["adresse"], g["schluessel"], g["rumpf"]) == ("GET", BASIS + "/marke/acme", SCHLUESSEL, None)
    assert g["zeit"] == video_setup.ZEIT_S


def test_holen_ohne_117_none():
    """None (wie heute, ohne Setup) gibt es nur noch bei Status 200 mit {"setup": null} (117 fehlt)."""
    assert video_setup.holen(API, SCHLUESSEL, "acme", oeffnen=Netz({"setup": None})) is None


@pytest.mark.parametrize("netz", [
    Netz({"detail": "Not Found"}, status=404),                   # fremder Dienst, Proxy, falsche Basisadresse, alte API
    Netz(fehler=urllib.error.HTTPError(BASIS, 404, "Not Found", {}, None)),
])
def test_holen_404_schliesst(netz):
    """Nachtrag 16.12.: 404 ist nicht mehr "kein Setup", sondern das Zeichen nicht_lesbar (eine Kopie je Aufruf);
    `werte` mit dem Ergebnis schliesst: keine Ordner, keine Figur, Hinweis setup_nicht_lesbar."""
    setup_404 = video_setup.holen(API, SCHLUESSEL, "acme", oeffnen=netz)
    assert setup_404 == NICHT_LESBAR and setup_404 is not video_setup.NICHT_LESBAR
    w = werte({"setup": setup_404}, {})
    assert w.bild_ordner == frozenset() and w.code_ordner == frozenset()
    assert w.figur is None and w.hinweise == ("setup_nicht_lesbar",)


@pytest.mark.parametrize("netz", [
    Netz({"detail": "Marketing-Datenbank nicht erreichbar"}, status=503),
    Netz({"detail": "Unbekannter Mandant"}, status=422),
    Netz({"setup": setup()}, status=201),
    Netz({"setup": "kein Objekt"}),
    Netz({"anders": 1}),
    Netz(b"kein json"),
    Netz(b"[]"),
    Netz(b"x" * (video_setup.ANTWORT_MAX + 1)),
    Netz(fehler=urllib.error.HTTPError(BASIS, 401, "nein", {}, None)),
    Netz(fehler=urllib.error.HTTPError(BASIS, 503, "weg", {}, None)),
    Netz(fehler=urllib.error.URLError("weg")),
    Netz(fehler=TimeoutError()),
    Netz(fehler=RuntimeError("irgendwas")),
])
def test_holen_fehler_nicht_lesbar(netz):
    """Fix-Welle W1: jeder andere Fehler wird das Zeichen nicht_lesbar (nie None: das hiesse alle Ordner)."""
    assert video_setup.holen(API, SCHLUESSEL, "acme", oeffnen=netz) == NICHT_LESBAR
    w = werte({"setup": video_setup.holen(API, SCHLUESSEL, "acme", oeffnen=netz)}, {})
    assert w.bild_ordner == frozenset() and w.hinweise == ("setup_nicht_lesbar",)


def test_holen_gibt_jedesmal_ein_neues_zeichen():
    erstes = video_setup.holen(API, SCHLUESSEL, "acme", oeffnen=Netz(b"kaputt"))
    erstes["nicht_lesbar"] = False
    assert video_setup.holen(API, SCHLUESSEL, "acme", oeffnen=Netz(b"kaputt")) == NICHT_LESBAR


def test_holen_mandant_geht_nur_nach_dem_muster_in_die_adresse():
    """Eine Kennung gegen das Muster geht nie in die Adresse; das Ergebnis schliesst (nicht_lesbar, nie None)."""
    netz = Netz({"setup": setup()})
    for mandant in ("../pult", "ACME", "", None, "acme/x", "a" * 42):
        assert video_setup.holen(API, SCHLUESSEL, mandant, oeffnen=netz) == NICHT_LESBAR
    assert netz.gesehen == []


def test_foliensaetze_melden():
    saetze = [{"name": "muster-erklaer", "format": "erklaervideo", "fuehrt_zu": "Ein kurzes Erklaervideo.",
               "mandant": "allgemein"},
              {"name": "acme-reel", "format": "reel", "fuehrt_zu": "", "mandant": "acme"}]
    netz = Netz({"ok": True, "anzahl": 2})
    assert video_setup.foliensaetze_melden(API, SCHLUESSEL, saetze, oeffnen=netz) is True
    g = netz.gesehen[0]
    assert (g["methode"], g["adresse"], g["schluessel"], g["typ"]) == (
        "POST", BASIS + "/foliensaetze", SCHLUESSEL, "application/json")
    assert g["rumpf"] == {"saetze": saetze}


def test_foliensaetze_ohne_mandant_wie_gekommen_und_false():
    saetze = [{"name": "muster-erklaer", "format": "erklaervideo", "fuehrt_zu": "x"}]
    netz = Netz({"detail": "Meldung: Ungültiger Eintrag."}, status=422)
    assert video_setup.foliensaetze_melden(API, SCHLUESSEL, saetze, oeffnen=netz) is False
    assert netz.gesehen[0]["rumpf"] == {"saetze": saetze}                 # kein Feld erfunden


def test_ordner_melden():
    netz = Netz({"ok": True, "bild": 2, "code": 1})
    assert video_setup.ordner_melden(API, SCHLUESSEL, ["doku", "bilder_a"], ["src"], oeffnen=netz) is True
    g = netz.gesehen[0]
    assert (g["methode"], g["adresse"], g["schluessel"]) == ("POST", BASIS + "/ordner", SCHLUESSEL)
    assert g["rumpf"] == {"bild": ["doku", "bilder_a"], "code": ["src"]}


SZENE_ID = "0b7f4c2e-1111-4222-8333-944455556666"


@pytest.mark.parametrize("figur", ["eule", None])
def test_clip_figur_melden(figur):
    """Video-Setup-Anschluss, Teil 5: die Figur am Clip (video_clip_figur_setzen ueber /clip-figur), ohne Figur null."""
    netz = Netz({"ok": True})
    assert video_setup.clip_figur_melden(API, SCHLUESSEL, SZENE_ID, 2, figur, oeffnen=netz) is True
    g = netz.gesehen[0]
    assert (g["methode"], g["adresse"], g["schluessel"]) == ("POST", BASIS + "/clip-figur", SCHLUESSEL)
    assert g["rumpf"] == {"szene": SZENE_ID, "variante": 2, "figur": figur}


def test_konto_stimmen_melden():
    stimmen = [{"kennung": "Abcd1234Efgh", "name": "Anna", "art": "premade", "sprache": "de",
                "probe": "https://storage.googleapis.com/probe/anna.mp3"}]
    netz = Netz({"ok": True, "anzahl": 1})
    assert video_setup.konto_stimmen_melden(API, SCHLUESSEL, stimmen, oeffnen=netz) is True
    g = netz.gesehen[0]
    assert (g["methode"], g["adresse"], g["schluessel"]) == ("POST", BASIS + "/konto-stimmen", SCHLUESSEL)
    assert g["rumpf"] == {"stimmen": stimmen}


def test_figur_vorschlagen():
    netz = Netz({"id": "0b7f4c2e-1111-4222-8333-944455556666"})
    assert video_setup.figur_vorschlagen(API, SCHLUESSEL, "acme", "Eine freundliche Eule mit Brille",
                                         "Erklaervideos", "etwa 2 Euro", oeffnen=netz) is True
    g = netz.gesehen[0]
    assert (g["methode"], g["adresse"], g["schluessel"]) == ("POST", BASIS + "/figur-vorschlag", SCHLUESSEL)
    assert g["rumpf"] == {"mandant": "acme", "beschreibung": "Eine freundliche Eule mit Brille",
                          "wozu": "Erklaervideos", "preis_hinweis": "etwa 2 Euro"}
    assert video_setup.figur_vorschlagen(API, SCHLUESSEL, "acme", "x", "", "", oeffnen=Netz({"id": ""})) is False


@pytest.mark.parametrize("name, aufruf", [
    ("foliensaetze", lambda o: video_setup.foliensaetze_melden(API, SCHLUESSEL, [], oeffnen=o)),
    ("ordner", lambda o: video_setup.ordner_melden(API, SCHLUESSEL, [], [], oeffnen=o)),
    ("stimmen", lambda o: video_setup.konto_stimmen_melden(API, SCHLUESSEL, [], oeffnen=o)),
    ("vorschlag", lambda o: video_setup.figur_vorschlagen(API, SCHLUESSEL, "acme", "x", "", "", oeffnen=o)),
    ("clip-figur", lambda o: video_setup.clip_figur_melden(API, SCHLUESSEL, SZENE_ID, 2, "eule", oeffnen=o)),
])
def test_melden_fehler_false(name, aufruf):
    assert aufruf(Netz({"detail": "x"}, status=503)) is False
    assert aufruf(Netz({"ok": False})) is False
    assert aufruf(Netz(fehler=urllib.error.HTTPError(BASIS, 500, "kaputt", {}, None))) is False
    assert aufruf(Netz(fehler=OSError("weg"))) is False
    assert aufruf(Netz(b"<html>")) is False


def test_figur_bild_holen():
    netz = Netz(PNG)
    assert video_setup.figur_bild_holen(API, SCHLUESSEL, "eule", "halb", oeffnen=netz) == PNG
    g = netz.gesehen[0]
    assert (g["methode"], g["adresse"], g["schluessel"]) == ("GET", BASIS + "/figuren/eule/halb", SCHLUESSEL)


def test_figur_bild_holen_fehler_none():
    netz = Netz(PNG)
    for kennung, bild in (("../eule", "zu"), ("Eule", "zu"), ("eule", "ganz"), ("eule", "../zu"), (None, "zu")):
        assert video_setup.figur_bild_holen(API, SCHLUESSEL, kennung, bild, oeffnen=netz) is None
    assert netz.gesehen == []                                  # nichts ging in eine Adresse
    assert video_setup.figur_bild_holen(API, SCHLUESSEL, "eule", "zu", oeffnen=Netz(PNG, status=404)) is None
    gross = Netz(PNG + b"\x00" * (4 * 1024 * 1024))
    assert video_setup.figur_bild_holen(API, SCHLUESSEL, "eule", "zu", oeffnen=gross) is None
    assert video_setup.figur_bild_holen(API, SCHLUESSEL, "eule", "zu", oeffnen=Netz(b"")) is None
    assert video_setup.figur_bild_holen(API, SCHLUESSEL, "eule", "zu",
                                        oeffnen=Netz(fehler=urllib.error.URLError("weg"))) is None


# --- Clip einer Person und Liste der Personen (Avatar mit Lippen-Bewegung) ------------------------------------------

CLIP = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64
FASSUNG = "f" * 64


def test_clip_und_personen_feste_werte():
    assert video_setup.PFAD_FIGUR_CLIP == video_setup.PRAEFIX + "/figuren/{kennung}/clip"
    assert video_setup.PFAD_PERSONEN == video_setup.PRAEFIX + "/personen"
    assert video_setup.CLIP_BYTES_MAX == 48 * 1024 * 1024
    assert video_setup.CLIP_ZEIT_S == 300


def test_figur_clip_holen(caplog):
    caplog.set_level(logging.DEBUG)
    netz = Netz(CLIP)
    assert video_setup.figur_clip_holen(API + "/", f" {SCHLUESSEL}\n", "sprecherin_2", oeffnen=netz) == CLIP
    g = netz.gesehen[0]
    assert (g["methode"], g["adresse"], g["schluessel"], g["zeit"]) == (
        "GET", BASIS + "/figuren/sprecherin_2/clip", SCHLUESSEL, video_setup.CLIP_ZEIT_S)
    # die anderen Abrufe behalten ihr Zeitlimit
    bild = Netz(PNG)
    video_setup.figur_bild_holen(API, SCHLUESSEL, "eule", "zu", oeffnen=bild)
    assert bild.gesehen[0]["zeit"] == video_setup.ZEIT_S == 60
    # Kennung ausserhalb des Musters: None ohne Anfrage
    for kennung in ("../eule", "Eule", "eule/clip", "a" * 31, "", None, 7):
        assert video_setup.figur_clip_holen(API, SCHLUESSEL, kennung, oeffnen=netz) is None
    assert len(netz.gesehen) == 1
    # Status 404 (auch als HTTPError), leerer Rumpf, mehr als CLIP_BYTES_MAX, Netzfehler: None
    for fehler in (Netz(CLIP, status=404), Netz(b""), Netz(CLIP + b"\x00" * video_setup.CLIP_BYTES_MAX),
                   Netz(fehler=urllib.error.HTTPError(f"{BASIS}?k={SCHLUESSEL}", 404, SCHLUESSEL, {}, None)),
                   Netz(fehler=urllib.error.URLError(SCHLUESSEL)), Netz(fehler=TimeoutError(SCHLUESSEL))):
        assert video_setup.figur_clip_holen(API, SCHLUESSEL, "eule", oeffnen=fehler) is None
    assert caplog.records, "Fehler sollen eine Logzeile hinterlassen"
    assert SCHLUESSEL not in caplog.text and "sprecherin_2" not in caplog.text and "eule" not in caplog.text


def test_personen_holen():
    liste = {"personen": [{"kennung": "a", "fassung": FASSUNG}, {"kennung": "b_2", "fassung": "0" * 64}]}
    netz = Netz(liste)
    menge = video_setup.personen_holen(API, SCHLUESSEL, oeffnen=netz)
    assert menge == frozenset({("a", FASSUNG), ("b_2", "0" * 64)})
    g = netz.gesehen[0]
    assert (g["methode"], g["adresse"], g["schluessel"]) == ("GET", BASIS + "/personen", SCHLUESSEL)
    # doppelte Eintraege ergeben eine Menge
    doppelt = Netz({"personen": [{"kennung": "a", "fassung": FASSUNG}, {"kennung": "a", "fassung": FASSUNG}]})
    gleich = video_setup.personen_holen(API, SCHLUESSEL, oeffnen=doppelt)
    assert gleich == frozenset({("a", FASSUNG)}) and isinstance(gleich, frozenset)
    # die Liste sagt: keine Personen -> leere Menge, nicht None
    leer = video_setup.personen_holen(API, SCHLUESSEL, oeffnen=Netz({"personen": []}))
    assert leer == frozenset() and leer is not None


@pytest.mark.parametrize("eintrag", [
    "a", None, ["a", FASSUNG], {"fassung": FASSUNG}, {"kennung": "a"}, {"kennung": 7, "fassung": FASSUNG},
    {"kennung": "A", "fassung": FASSUNG}, {"kennung": "../a", "fassung": FASSUNG},
    {"kennung": "a" * 31, "fassung": FASSUNG}, {"kennung": "", "fassung": FASSUNG},
    {"kennung": "a", "fassung": "F" * 64}, {"kennung": "a", "fassung": "f" * 63},
    {"kennung": "a", "fassung": None}, {"kennung": "a", "fassung": "f" * 64 + "\n"},
])
def test_personen_holen_ein_falscher_eintrag_macht_die_liste_unlesbar(eintrag, caplog):
    """Ein Eintrag mit falscher Form oder falschem Muster: die ganze Liste ist nicht lesbar (None), nie eine gekuerzte
    Menge, denn das Aufraeumen loescht jede Person, die nicht in der Menge steht."""
    caplog.set_level(logging.DEBUG)
    roh = {"personen": [{"kennung": "a", "fassung": FASSUNG}, eintrag]}
    assert video_setup.personen_holen(API, SCHLUESSEL, oeffnen=Netz(roh)) is None
    assert caplog.records and SCHLUESSEL not in caplog.text


@pytest.mark.parametrize("netz", [
    Netz({"personen": []}, status=503), Netz({"personen": []}, status=404), Netz({"personen": []}, status=204),
    Netz(fehler=urllib.error.HTTPError(BASIS, 503, "weg", {}, None)), Netz(fehler=urllib.error.URLError("weg")),
    Netz(fehler=OSError("weg")), Netz(b"<html>"), Netz(b""), Netz(b"[]"), Netz({}), Netz({"personen": None}),
    Netz({"personen": {"kennung": "a", "fassung": FASSUNG}}), Netz({"personen": "a"}),
    Netz({"personen": [{"kennung": "a", "fassung": FASSUNG}]}, status=500),
    Netz(b'{"personen": []}' + b" " * video_setup.ANTWORT_MAX),
])
def test_personen_holen_nicht_lesbar_none(netz, caplog):
    caplog.set_level(logging.DEBUG)
    assert video_setup.personen_holen(API, SCHLUESSEL, oeffnen=netz) is None
    assert caplog.records and SCHLUESSEL not in caplog.text


def test_schluessel_nie_im_log(caplog):
    caplog.set_level(logging.DEBUG)
    fehler = [Netz(fehler=urllib.error.HTTPError(f"{BASIS}?k={SCHLUESSEL}", 401, SCHLUESSEL, {}, None)),
              Netz(fehler=urllib.error.URLError(SCHLUESSEL)), Netz(fehler=RuntimeError(SCHLUESSEL)),
              Netz({"detail": SCHLUESSEL}, status=422)]
    for netz in fehler:
        assert video_setup.holen(API, SCHLUESSEL, "acme", oeffnen=netz) == NICHT_LESBAR
        assert video_setup.ordner_melden(API, SCHLUESSEL, [], [], oeffnen=netz) is False
        assert video_setup.figur_bild_holen(API, SCHLUESSEL, "eule", "zu", oeffnen=netz) is None
    assert caplog.records, "Fehler sollen eine Logzeile hinterlassen"
    assert SCHLUESSEL not in caplog.text
