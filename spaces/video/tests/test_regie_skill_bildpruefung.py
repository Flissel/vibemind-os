"""Bildpruefung der Probe-Folien (zweite Stufe nach der Textpruefung des Stilblatts) und Sperre beim Zuordnen.

Kein Modell, kein Netz, kein Rendern und kein Kindprozess: jeder Probe-Test nutzt ``RendererAttrappe``, die leere
Dateien schreibt und Markerleiste und Rahmen-Bereiche aus Tabellen liefert. Das Pruefskript im Browser kann hier nur
nach seinem Aufbau geprueft werden. Ergebnisse entstehen nur in Ablagen unter ``tmp_path`` (``<Ablage>/bildpruefung``),
nie in einem Skill-Ordner.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest

from spaces.marketing.claw import video_slides
from spaces.marketing.workers import video_rendern
from spaces.marketing.workers.video_rendern import RenderFehler
from spaces.video.regie.skills import ablage, bildpruefung, probe
from spaces.video.regie.skills.auftrag import Auftrag
from spaces.video.regie.skills.bildpruefung import (BEFUNDE, KONTRAST_SPIEL, MARKER, MARKER_STREIFEN, PRUEF_VERSION,
                                                    RAHMEN_ANTEIL_MAX, RAHMEN_AUSWAHL, RAHMEN_BEREICHE,
                                                    RAHMEN_EIGENSCHAFTEN, RAHMEN_KANAL_TOLERANZ, RAHMEN_SPIEL_PX,
                                                    SKILL_STIL_ID, STILBLATT_ATTRIBUT, UEBERLAUF_SPIEL_PX,
                                                    bereich_gleich, bild_freigabe, bild_stand, ergebnis_ordner,
                                                    ist_gesetzt, marke_summe, pruefskript, pruefstand,
                                                    werkbank_summe)
from spaces.video.regie.skills.huelle import marke_mit_skill, szene_html
from spaces.video.regie.skills.probe import (PROBE_DAUER_S, PROBE_ERKLAER, PROBE_SZENE, STANDBILD_BEI_S,
                                             probe_folien, probe_html, probe_inhalt)
from spaces.video.regie.skills.skill import GEPRUEFTE_DATEIEN, MUSTER_SKILL, Skill, skill_laden
from spaces.video.regie.skills.stilblatt import ERLAUBTE_KLASSEN, KONTRAST_MIN
from spaces.video.regie.skills.zuordnung import (Zuordnung, ZuordnungFehler, aussehen_waehlen, freigegebene_skills,
                                                 nicht_nutzbar, stand_hindernis, zuordnen)
from spaces.video.tests.regie_skill_hilfe import MAGENTA, RendererAttrappe, bild_bestanden, skill_kopieren

FREI = "freigegeben"
VORLAGEN = list(video_slides.VORLAGEN)
_SKRIPT_INNEN = slice(len("<script>"), -len("</script>"))
_SCHLUESSEL = ["skill", "mandant", "version", "pruefsumme", "womit", "bestanden", "folien", "fehler", "hinweise",
               "vorbestehend"]
_FOLIE = ["bild", "ueberlauf", "ausserhalb", "verdeckt", "kontrast", "rahmen", "rahmen_gleich", "skript_lief"]
_STIL = re.compile(r"<style([^>]*)>(.*?)</style>", re.S)


@pytest.fixture(autouse=True)
def _kein_kindprozess(monkeypatch: pytest.MonkeyPatch) -> None:
    """Jeder Versuch, einen Kindprozess zu starten, laesst den Test scheitern."""
    def verboten(*args: object, **kwargs: object) -> None:
        raise AssertionError("Test startet einen Kindprozess")

    monkeypatch.setattr(subprocess, "Popen", verboten)
    monkeypatch.setattr(subprocess, "run", verboten)


@pytest.fixture(autouse=True)
def _ablage(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Die Ablage aus der Umgebung ist ``tmp_path/ablage``; die echte wird nie beruehrt."""
    wurzel = tmp_path / "ablage"
    wurzel.mkdir(exist_ok=True)
    monkeypatch.setenv(ablage.ABLAGE_VAR, str(wurzel))
    return wurzel


def _kopie(tmp_path: Path, name: str = "bild-kopie", **anpassung: Any) -> Skill:
    """Ein Skill in der Ablage unter tmp_path, noch ohne Bildpruefung (die Probe schreibt ihr Ergebnis selbst)."""
    return skill_laden(skill_kopieren(tmp_path / "ablage", name, bild=False, **anpassung))


def _wurzel(s: Skill) -> Path:
    return Path(s.ordner).parent.parent


ALLG = "allgemein"
_FM = f"für Marke {ALLG}"
_NB = f"Skill bild-kopie: Bildprüfung {_FM} nicht bestanden: "


def _ziel(s: Skill, mandant: str = ALLG) -> Path:
    return _wurzel(s) / "bildpruefung" / s.name / mandant


def _ergebnis_datei(s: Skill, mandant: str = ALLG) -> Path:
    return _ziel(s, mandant) / "ergebnis.json"


def _bestehen(ordner: Path, *mandanten: str) -> Path:
    """Bestandenes Ergebnis nur fuer die genannten Marken (ohne Angabe: allgemein); gibt die erste Datei zurueck."""
    return bild_bestanden(ordner, mandanten=mandanten or (ALLG,))


def _gut(v: str) -> dict:
    return {"bild": f"{v}.png", "ueberlauf": False, "ausserhalb": False, "verdeckt": False, "kontrast": False,
            "rahmen": False, "rahmen_gleich": True, "skript_lief": True}


def _summe(daten: bytes) -> str:
    return hashlib.sha256(daten).hexdigest()


def _womit(s: Skill, marke: dict | None = None) -> dict:
    texte = b"".join(f"{d}\n{(probe.video_slides._ORDNER / d).read_text(encoding='utf-8')}\n".encode("utf-8")
                     for d in ("stil.css", "erklaer.css"))
    wirksam = json.dumps(marke_mit_skill(marke or {}, s), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return {"skript": _summe(pruefskript().encode("utf-8")), "inhalt": _summe(probe.PROBE_INHALT.read_bytes()),
            "werkbank": _summe(texte), "marke": _summe(wirksam.encode("utf-8"))}


def _skill_ordner_unberuehrt(s: Skill) -> None:
    assert sorted(p.name for p in Path(s.ordner).iterdir()) == ["SKILL.md", "herkunft.json", "stil.json",
                                                                "stilblatt.css"]


def _muster_nicht_beschrieben() -> None:
    assert sorted(p.name for p in MUSTER_SKILL.iterdir()) == ["SKILL.md", "herkunft.json", "stil.json",
                                                             "stilblatt.css"]


# --- Pruefsumme -------------------------------------------------------------------------------


def _texte(ordner: Path) -> dict[str, str]:
    return {d: (ordner / d).read_bytes().decode("utf-8-sig").replace("\r\n", "\n") for d in GEPRUEFTE_DATEIEN}


def test_gepruefte_dateien() -> None:
    assert GEPRUEFTE_DATEIEN == ("SKILL.md", "stil.json", "stilblatt.css")


def test_pruefsumme_byteform(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "summe", bild=False)
    texte = _texte(ordner)
    roh = "".join(f"{d}\n{texte[d]}\n" for d in GEPRUEFTE_DATEIEN).encode("utf-8")
    assert skill_laden(ordner).pruefsumme == hashlib.sha256(roh).hexdigest()


def _aendern(datei: Path, alt: str, neu: str) -> None:
    text = datei.read_text(encoding="utf-8")
    assert alt in text, (datei.name, alt)
    datei.write_text(text.replace(alt, neu, 1), encoding="utf-8", newline="\n")


def test_pruefsumme_deckt_die_drei_dateien(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "summe", bild=False)
    basis = skill_laden(ordner).pruefsumme
    assert skill_laden(ordner).pruefsumme == basis and len(basis) == 64
    gesehen = {basis}
    aenderungen = [("SKILL.md", "description: ", "description:  "),          # Kopf: ein Leerzeichen mehr
                   ("SKILL.md", "\n\n", "\n\n\n"),                             # Rumpf
                   ("stil.json", '"version": 1', '"version":  1'),
                   ("stilblatt.css", "/* Einblendung", "/*  Einblendung")]
    for datei, alt, neu in aenderungen:
        vorher = (ordner / datei).read_bytes()
        _aendern(ordner / datei, alt, neu)
        summe = skill_laden(ordner).pruefsumme
        assert summe not in gesehen, (datei, alt)
        gesehen.add(summe)
        (ordner / datei).write_bytes(vorher)
    assert skill_laden(ordner).pruefsumme == basis


@pytest.mark.parametrize("datei", GEPRUEFTE_DATEIEN)
def test_pruefsumme_ohne_bom_und_crlf(tmp_path: Path, datei: str) -> None:
    ordner = skill_kopieren(tmp_path, "summe", bild=False)
    basis = skill_laden(ordner).pruefsumme
    text = (ordner / datei).read_text(encoding="utf-8")
    (ordner / datei).write_bytes(text.replace("\n", "\r\n").encode("utf-8"))
    assert skill_laden(ordner).pruefsumme == basis
    (ordner / datei).write_bytes(b"\xef\xbb\xbf" + text.encode("utf-8"))
    assert skill_laden(ordner).pruefsumme == basis


def test_pruefsumme_ohne_herkunft_und_fremde_dateien(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "summe", stand="entwurf", bild=False)
    basis = skill_laden(ordner).pruefsumme
    _aendern(ordner / "herkunft.json", '"entwurf"', '"freigegeben"')
    (ordner / "probe").mkdir()
    (ordner / "probe" / "titel.png").write_bytes(b"png")
    bild_bestanden(ordner)
    assert skill_laden(ordner).stand == FREI and skill_laden(ordner).pruefsumme == basis


# --- Marker, Bereiche, Ort des Ergebnisses ----------------------------------------------------


def test_konstanten() -> None:
    assert PRUEF_VERSION == 1
    assert MARKER == {"ueberlauf": (12, 12), "ausserhalb": (36, 12), "verdeckt": (60, 12), "kontrast": (84, 12),
                      "rahmen": (108, 12), "lief": (132, 12)}
    assert BEFUNDE == ("ueberlauf", "ausserhalb", "verdeckt", "kontrast", "rahmen")
    assert MARKER_STREIFEN == (0, 0, 144, 24)
    assert (RAHMEN_KANAL_TOLERANZ, RAHMEN_ANTEIL_MAX) == (8, 0.001)
    assert (UEBERLAUF_SPIEL_PX, KONTRAST_SPIEL, RAHMEN_SPIEL_PX) == (2, 0.05, 0.5)
    assert (SKILL_STIL_ID, STILBLATT_ATTRIBUT) == ("probe-skill", "data-probe-stilblatt")
    assert "probe-marker" not in ERLAUBTE_KLASSEN
    assert RAHMEN_AUSWAHL == (".kopfzeile", ".schild", ".stufen", ".leuchtlinie", ".fortschritt", ".figur",
                              ".figurname", ".blende")
    assert set(RAHMEN_EIGENSCHAFTEN) == {
        "display", "visibility", "opacity", "color", "backgroundColor", "backgroundImage", "borderRadius",
        "fontFamily", "fontSize", "fontWeight", "transform", "boxShadow", "filter",
        *(f"border{s}{a}" for s in ("Top", "Right", "Bottom", "Left") for a in ("Color", "Width", "Style"))}


_FALSCHE_NAMEN = ("..", "../x", "a/b", "a\\b", "", "Gross", "x" * 41, "märke", "firma-а", " firma-a", None, 3)


def test_ergebnis_ordner_nur_fuer_gueltige_namen(tmp_path: Path) -> None:
    assert ergebnis_ordner(tmp_path, "bild-kopie", "firma-a") == tmp_path / "bildpruefung" / "bild-kopie" / "firma-a"
    assert ergebnis_ordner(tmp_path, "bild-kopie", ALLG) == tmp_path / "bildpruefung" / "bild-kopie" / ALLG
    for falsch in _FALSCHE_NAMEN:
        with pytest.raises(ValueError):
            ergebnis_ordner(tmp_path, falsch, ALLG)                            # type: ignore[arg-type]
        with pytest.raises(ValueError):
            ergebnis_ordner(tmp_path, "bild-kopie", falsch)                    # type: ignore[arg-type]


def test_ist_gesetzt() -> None:
    assert ist_gesetzt((255, 0, 255), "magenta") and ist_gesetzt((250, 80, 210), "magenta")
    assert ist_gesetzt((200, 90, 200), "magenta")
    assert not ist_gesetzt((255, 255, 255), "magenta") and not ist_gesetzt((199, 0, 255), "magenta")
    assert not ist_gesetzt((255, 91, 255), "magenta") and not ist_gesetzt((255, 0, 199), "magenta")
    assert ist_gesetzt((0, 255, 0), "gruen") and ist_gesetzt((90, 200, 90), "gruen")
    assert not ist_gesetzt((91, 255, 0), "gruen") and not ist_gesetzt((0, 199, 0), "gruen")
    assert not ist_gesetzt((0, 255, 91), "gruen") and not ist_gesetzt((255, 0, 255), "gruen")
    with pytest.raises(ValueError):
        ist_gesetzt((0, 255, 0), "blau")


def test_bereich_gleich_toleranz() -> None:
    a = bytes([100]) * 3000                                         # 1000 Pixel
    assert bereich_gleich(a, a)
    assert bereich_gleich(a, bytes([108]) * 3000) and bereich_gleich(a, bytes([92]) * 3000)
    ein_pixel = bytes([109, 100, 100]) + a[3:]                       # 0,1 % der Pixel +9
    assert bereich_gleich(a, ein_pixel)
    zwei_pixel = bytes([100, 109, 100, 100, 100, 91]) + a[6:]       # 0,2 % der Pixel um 9 daneben
    assert not bereich_gleich(a, zwei_pixel)
    assert not bereich_gleich(a, a[:-3]) and not bereich_gleich(a[:-3], a)
    assert not bereich_gleich(b"", b"") and not bereich_gleich(a[:-1], a[:-1])


def test_rahmen_bereiche_im_bild_und_neben_den_markern() -> None:
    assert RAHMEN_BEREICHE and len(set(RAHMEN_BEREICHE)) == len(RAHMEN_BEREICHE)
    mx, my, mb, mh = MARKER_STREIFEN
    for x, y, b, h in RAHMEN_BEREICHE:
        assert all(isinstance(z, int) and not isinstance(z, bool) for z in (x, y, b, h))
        assert b > 0 and h > 0 and 0 <= x and x + b <= 1920 and 0 <= y and y + h <= 1080
        assert x >= mx + mb or x + b <= mx or y >= my + mh or y + h <= my, (x, y, b, h)
    assert len(MARKER) == 6
    for name, (x, y) in MARKER.items():
        assert mx <= x - 12 and x + 12 <= mx + mb and my <= y - 12 and y + 12 <= my + mh, name


# --- womit: woran das Ergebnis gemessen wurde -------------------------------------------------


def test_pruefstand_und_summen(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    erwartet = _womit(s)
    assert pruefstand() == {"skript": erwartet["skript"], "inhalt": erwartet["inhalt"]}
    assert werkbank_summe() == erwartet["werkbank"]
    assert marke_summe(None, s) == marke_summe({}, s) == erwartet["marke"]
    marke = {"akzent": "#123456", "logo": "ä"}
    kanonisch = json.dumps(marke_mit_skill(marke, s), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    assert marke_summe(marke, s) == _summe(kanonisch.encode("utf-8")) != marke_summe(None, s)
    assert marke_summe({"akzent": "kaputt"}, s) == marke_summe(None, s)       # ungueltige Werte: Ersatz des Skills


def test_womit_im_ergebnis(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    marke = {"akzent": "#123456", "logo": "x"}
    ergebnis = probe_folien(s, renderer=RendererAttrappe(), marke=marke)
    assert list(ergebnis) == _SCHLUESSEL
    assert ergebnis["womit"] == _womit(s, marke) and list(ergebnis["womit"]) == ["skript", "inhalt", "werkbank",
                                                                                 "marke"]
    assert probe_folien(s, renderer=RendererAttrappe())["womit"] == _womit(s)
    assert _womit(s) != _womit(s, marke)


# --- das Pruefskript (nur nach Aufbau pruefbar) -----------------------------------------------


def _innen() -> str:
    return pruefskript()[_SKRIPT_INNEN]


def _funktion(innen: str, name: str) -> str:
    """Rumpf der Funktion ``name`` im Skript (bis zur schliessenden Klammer auf gleicher Einrueckung)."""
    anfang = innen.index(f"  function {name}(")
    return innen[anfang:innen.index("\n  }\n", anfang) + 4]


def test_pruefskript_setzt_grenzen_aus_python() -> None:
    skript = pruefskript()
    assert f"var KONTRAST_MIN = {KONTRAST_MIN};" in skript and "__" not in skript
    assert "var UEBERLAUF_SPIEL = 2;" in skript and "var KONTRAST_SPIEL = 0.05;" in skript
    assert "var RAHMEN_SPIEL = 0.5;" in skript
    assert f'var SKILL_STIL_ID = "{SKILL_STIL_ID}";' in skript
    assert f'var STILBLATT_ATTRIBUT = "{STILBLATT_ATTRIBUT}";' in skript
    assert f'var RAHMEN = "{",".join(RAHMEN_AUSWAHL)}";' in skript
    for name in RAHMEN_EIGENSCHAFTEN:
        assert f'"{name}"' in skript, name
    assert "probe-marker" in skript and "2147483647" in skript
    assert "http" not in skript.lower() and "://" not in skript and "url(" not in skript and "@import" not in skript
    assert skript == pruefskript() and probe.pruefskript() == skript


def test_pruefskript_ist_ein_lesbares_skript() -> None:
    skript = pruefskript()
    assert skript.startswith("<script>") and skript.endswith("</script>")
    innen = skript[_SKRIPT_INNEN]
    assert "</" not in innen and "<!--" not in innen and "<script" not in innen
    assert innen.count("\n") > 150                              # mehrzeilig, mit Kommentaren, nicht verdichtet
    assert innen.count("(") == innen.count(")") and innen.count("{") == innen.count("}")
    assert innen.count("[") == innen.count("]")
    assert "document.fonts.ready" in innen and '"use strict"' in innen


def test_pruefskript_misst_den_endzustand() -> None:
    innen = _innen()
    for teil in ("animation-duration:0s!important", "animation-delay:0s!important",
                 "animation-iteration-count:1!important", "animation-play-state:running!important",
                 "transition:none!important", "pointer-events:auto!important"):
        assert teil in innen, teil
    assert "animation:none" not in innen.replace(" ", "") and "transform:none" not in innen.replace(" ", "")
    assert "getComputedStyle" in innen and ".remove()" in innen


def test_pruefskript_misst_zweimal_in_derselben_seite() -> None:
    innen = _innen()
    reihe = ["block.disabled = true;", "neuBerechnen(wurzel);", "var ohne = zustand(alle, wurzel);",
             "block.disabled = false;", "neuBerechnen(wurzel);", "var mit = zustand(alle, wurzel);",
             "befund = vergleichen(ohne, mit);"]
    stelle = innen.index("if (block === null) {")
    assert "befund = absolutBewerten(zustand(alle, wurzel));" in innen[stelle:stelle + 200]
    for teil in reihe:
        stelle = innen.index(teil, stelle) + len(teil)
    assert "getElementById(SKILL_STIL_ID)" in innen and "getAttribute(STILBLATT_ATTRIBUT)" in innen
    finally_teil = innen[innen.index("} finally {"):]
    assert finally_teil.index("block.disabled = false;") < finally_teil.index(".remove()")


def test_pruefskript_wirft_wenn_der_block_fehlt() -> None:
    innen = _innen()
    ja = innen[innen.index('if (art === "ja") {'):innen.index('} else if (art === "nein") {')]
    assert "gefunden === null" in ja and "throw new Error(" in ja
    nein = innen[innen.index('} else if (art === "nein") {'):]
    nein = nein[:nein.index("vorlaeufig = ")]
    assert "gefunden !== null" in nein and nein.count("throw new Error(") == 2     # Block unerwartet; Art fehlt
    for name in ("absolutBewerten", "vergleichen"):
        rumpf = _funktion(innen, name)
        assert "if (texte === 0) {" in rumpf and "throw new Error(" in rumpf, name


def test_pruefskript_textelement_ohne_ausnahmeliste() -> None:
    rumpf = _funktion(_innen(), "istTextElement")
    assert "RAHMEN" not in rumpf and "closest" not in rumpf
    assert "eigenerText(e)" in rumpf and "rechtecke > 0" in rumpf and "istMarker(e)" in rumpf


def test_pruefskript_vergleich_je_element() -> None:
    rumpf = _funktion(_innen(), "vergleichen")
    # Ueberlauf je Kasten und Achse: mit Skill ueber der Schwelle und um mehr als die Schwelle schlimmer als ohne
    assert ("m.kasten[achse] > UEBERLAUF_SPIEL && m.kasten[achse] - a.kasten[achse] > UEBERLAUF_SPIEL" in rumpf)
    # unsichtbar gemacht: ohne Skill vergleichbarer Text, mit Skill weg -> ausserhalb, auch bei gleichem Kontrast
    assert "if (vergleichbar && m.weg) {\n        befund.ausserhalb = true;" in rumpf
    # kein Vergleichswert: absolut wie in einer Folie ohne Block
    assert "if (!vergleichbar) {\n        textAbsolut(m, befund);" in rumpf
    assert "kastenAbsolut(m, befund);" in rumpf
    # schlechter als ohne: Lage, Verdeckung, Kontrast
    assert "if (m.aus && !a.aus) {" in rumpf and "if (m.verdeckt && !a.verdeckt) {" in rumpf
    assert "m.kontrast < a.kontrast - KONTRAST_SPIEL" in rumpf and "a.kontrast >= KONTRAST_MIN" in rumpf
    assert "a.eingaben !== m.eingaben" in rumpf
    assert "rahmenAnders(a.rahmen, m.rahmen)" in rumpf and "befund.rahmen = true;" in rumpf
    absolut = _funktion(_innen(), "absolutBewerten")
    assert "textAbsolut(m, befund);" in absolut and "kastenAbsolut(m, befund);" in absolut
    assert "rahmen" not in absolut.replace("leererBefund", "")
    text_absolut = _funktion(_innen(), "textAbsolut")
    assert "m.kontrast === null || m.kontrast < KONTRAST_MIN" in text_absolut


def test_pruefskript_rahmen_vergleich() -> None:
    innen = _innen()
    rumpf = _funktion(innen, "rahmenAnders")
    assert "> RAHMEN_SPIEL" in rumpf and "RAHMEN_EIGENSCHAFTEN" in rumpf
    assert "e.closest(RAHMEN) !== null" in _funktion(innen, "zustand")
    werte = _funktion(innen, "rahmenWerte")
    assert "getBoundingClientRect" in werte and "RAHMEN_EIGENSCHAFTEN" in werte


def test_pruefskript_aufbau_der_messung() -> None:
    innen = _innen()
    assert "elementsFromPoint" in innen and "elementFromPoint(" not in innen
    assert "try {" in innen and "catch (" in innen and "finally {" in innen
    assert "#FF00FF" in innen and "#00FF00" in innen and 'pointer-events:none' in innen
    assert 'getElementById("szene")' in innen
    for name, (x, _) in MARKER.items():
        assert f'"{name}": {x}' in innen, name
    for klasse in (".schritt", ".bewegung", ".inhalt", ".kopf", ".unter", ".zahlzeile", ".zitat", ".von",
                   ".punkte li", ".spalte", ".agenda li", ".codekarte", ".ausgang", ".bildschirm"):
        assert klasse in innen, klasse
    assert "backgroundImage" in innen and "visibility" in innen and "opacity" in innen
    # "lief" wird zuletzt gesetzt: nach der Schleife ueber die Befunde, im try
    assert innen.rindex('"lief"') > innen.index("BEFUNDE.forEach")
    letzter_try = innen.rindex("try {")
    assert letzter_try < innen.index("BEFUNDE.forEach") < innen.rindex('"lief"') < innen.rindex("catch (")


@pytest.mark.parametrize("vorlage", VORLAGEN)
def test_probe_html_traegt_das_pruefskript(vorlage: str) -> None:
    html = probe_html(vorlage, skill_laden(MUSTER_SKILL))
    assert html.count(pruefskript()) == 1 and html.index(pruefskript()) < html.index("</body>")
    assert html.count("</body>") == 1


def _einzeln(v: str, s: Skill | None, marke: dict) -> str:
    plan = [video_slides.Schritt(v, probe_inhalt()[v], 0.0, PROBE_DAUER_S, [])]
    return szene_html(dict(PROBE_SZENE), plan, marke, "ton.wav", PROBE_DAUER_S, s, erklaer=dict(PROBE_ERKLAER))


@pytest.mark.parametrize("vorlage", VORLAGEN)
def test_probe_html_eigener_block_fuer_das_stilblatt(vorlage: str) -> None:
    s = skill_laden(MUSTER_SKILL)
    marke = {"akzent": "#123456"}
    html = probe_html(vorlage, s, marke)
    einzeln = _einzeln(vorlage, s, marke)
    (attribute, css), = _STIL.findall(einzeln)
    (attr_werkbank, css_werkbank), (attr_skill, css_skill) = _STIL.findall(html)
    assert attr_werkbank == attribute and attr_skill == f' id="{SKILL_STIL_ID}"'
    assert css_werkbank + css_skill == css and css_skill == f"\n/* skill: {s.name} */\n{s.stilblatt}\n"
    assert '</style><style id="probe-skill">' in html                     # direkt nach dem Stil der Werkbank
    assert html.count(f'<div id="szene" {STILBLATT_ATTRIBUT}="ja" ') == 1
    zurueck = (html.replace('</style><style id="probe-skill">', "").replace(f' {STILBLATT_ATTRIBUT}="ja"', "")
               .replace(pruefskript() + "\n", ""))
    assert zurueck == einzeln


def test_probe_html_ohne_block() -> None:
    s = skill_laden(MUSTER_SKILL)
    ohne = probe_html("titel", None, marke_mit_skill({}, s))
    assert f'<div id="szene" {STILBLATT_ATTRIBUT}="nein" ' in ohne and f'id="{SKILL_STIL_ID}"' not in ohne
    assert len(_STIL.findall(ohne)) == 1
    leer = dataclasses.replace(s, stilblatt=" \n")                          # Skill ohne Stilblatt: einmal, absolut
    html = probe_html("titel", leer)
    assert f'{STILBLATT_ATTRIBUT}="nein"' in html and f'id="{SKILL_STIL_ID}"' not in html
    assert len(_STIL.findall(html)) == 1


# --- Probe mit und ohne Stilblatt -------------------------------------------------------------


def _erwartete_aufrufe(s: Skill, vorlagen: list[str], ohne: bool = True) -> list[tuple]:
    aufrufe: list[tuple] = []
    for v in vorlagen:
        aufrufe += [("rendern", v, "mit"),
                    ("standbild", v, "mit", STANDBILD_BEI_S, _ziel(s) / f"{v}.png"),
                    ("bereich", v, "mit", STANDBILD_BEI_S, MARKER_STREIFEN),
                    *[("bereich", v, "mit", STANDBILD_BEI_S, b) for b in RAHMEN_BEREICHE]]
        if ohne:
            aufrufe += [("rendern", v, "ohne"), ("bereich", v, "ohne", STANDBILD_BEI_S, MARKER_STREIFEN),
                        *[("bereich", v, "ohne", STANDBILD_BEI_S, b) for b in RAHMEN_BEREICHE]]
    return aufrufe


def _bestanden(s: Skill, folien: dict | None = None, **rest: Any) -> dict:
    return {"skill": s.name, "mandant": ALLG, "version": PRUEF_VERSION, "pruefsumme": s.pruefsumme,
            "womit": _womit(s), "bestanden": True, "folien": folien or {v: _gut(v) for v in VORLAGEN}, "fehler": [],
            "hinweise": [],
            "vorbestehend": [], **rest}


def test_probe_rendert_mit_und_ohne(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    r = RendererAttrappe()
    ergebnis = probe_folien(s, renderer=r)
    assert len([a for a in r.aufrufe if a[0] == "rendern"]) == 18
    assert r.aufrufe == _erwartete_aufrufe(s, VORLAGEN)
    assert ergebnis == _bestanden(s)
    assert json.loads(_ergebnis_datei(s).read_text(encoding="utf-8")) == ergebnis
    assert sorted(p.name for p in _ziel(s).iterdir()) == sorted(
        [f"{v}.png" for v in VORLAGEN] + ["ergebnis.json"])               # der Render ohne Skill laesst kein Bild
    assert bild_freigabe(s) is None and bild_freigabe(s, _wurzel(s)) is None
    _skill_ordner_unberuehrt(s)                                             # nichts im Skill-Ordner
    _muster_nicht_beschrieben()


def test_probe_mit_ablage_aus_dem_aufruf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    s = _kopie(tmp_path)
    anders = tmp_path / "andere-ablage"
    anders.mkdir()
    monkeypatch.delenv(ablage.ABLAGE_VAR)
    ergebnis = probe_folien(s, renderer=RendererAttrappe(), wurzel=anders)
    assert ergebnis["bestanden"] is True and (anders / "bildpruefung" / s.name / ALLG / "ergebnis.json").is_file()
    assert not (tmp_path / "ablage" / "bildpruefung").exists()
    assert bild_freigabe(s) == "Skill bild-kopie: Bildprüfung fehlt."            # keine Ablage in der Umgebung
    assert bild_freigabe(s, anders) is None and bild_freigabe(s, tmp_path / "ablage") is not None


def test_probe_ohne_ablage_schreibt_nichts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    s = _kopie(tmp_path)
    monkeypatch.delenv(ablage.ABLAGE_VAR)
    r = RendererAttrappe()
    ergebnis = probe_folien(s, renderer=r)
    assert ergebnis["bestanden"] is False and ergebnis["folien"] == {} and r.aufrufe == []
    assert len(ergebnis["fehler"]) == 1 and "Ablage" in ergebnis["fehler"][0]
    assert list(ergebnis) == _SCHLUESSEL and ergebnis["womit"] is None
    _skill_ordner_unberuehrt(s)


def test_probe_mit_ungueltigem_namen_schreibt_nichts(tmp_path: Path) -> None:
    s = dataclasses.replace(_kopie(tmp_path), name="../flucht")
    r = RendererAttrappe()
    ergebnis = probe_folien(s, renderer=r)
    assert ergebnis["skill"] is None and ergebnis["mandant"] is None and ergebnis["bestanden"] is False
    assert r.aufrufe == []
    assert not (tmp_path / "ablage" / "bildpruefung").exists() and not (tmp_path / "flucht").exists()


def test_render_ohne_ist_dieselbe_folie_ohne_stilblatt(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    r = RendererAttrappe()
    marke = {"akzent": "#123456"}
    probe_folien(s, renderer=r, marke=marke)
    for v in VORLAGEN:
        mit, ohne = r.bauordner[(v, "mit")], r.bauordner[(v, "ohne")]
        assert mit["html"] == probe_html(v, s, marke)
        assert ohne["html"] == probe_html(v, None, marke_mit_skill(marke, s))
        assert f'{STILBLATT_ATTRIBUT}="ja"' in mit["html"] and f'{STILBLATT_ATTRIBUT}="nein"' in ohne["html"]
        assert ohne["schriften"] == mit["schriften"] and mit["ordner"] != ohne["ordner"]
        assert not mit["ordner"].exists() and not ohne["ordner"].exists()


def test_ergebnis_json_form(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    befunde = {("code", "mit"): {"kontrast"}, ("code", "ohne"): {"kontrast"}}
    ergebnis = probe_folien(s, renderer=RendererAttrappe(befunde=befunde))
    roh = _ergebnis_datei(s).read_bytes()
    assert roh == (json.dumps(ergebnis, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    daten = json.loads(roh)
    assert list(daten) == _SCHLUESSEL and list(daten["womit"]) == ["skript", "inhalt", "werkbank", "marke"]
    assert list(daten["folien"]) == VORLAGEN
    assert all(list(f) == _FOLIE for f in daten["folien"].values())
    assert daten["vorbestehend"] == [{"folie": "code", "befund": "kontrast"}]
    assert b"\r" not in roh and str(tmp_path).encode("utf-8") not in roh
    assert str(tmp_path.as_posix()).encode("utf-8") not in roh
    assert os.environ.get("COMPUTERNAME", "\0").encode() not in roh
    probe_folien(s, renderer=RendererAttrappe(befunde=befunde))
    assert _ergebnis_datei(s).read_bytes() == roh


def test_ohne_stilblatt_nur_einmal(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path / "ablage", "ohne-blatt", bild=False)
    (ordner / "stilblatt.css").write_text("  \n", encoding="utf-8")
    s = skill_laden(ordner)
    befunde = {("titel", "mit"): {"ausserhalb", "verdeckt", "kontrast", "rahmen"}}
    r = RendererAttrappe(befunde=befunde, rahmen_anders={"zahl"})
    ergebnis = probe_folien(s, renderer=r)
    assert len([a for a in r.aufrufe if a[0] == "rendern"]) == 9
    assert r.aufrufe == _erwartete_aufrufe(s, VORLAGEN, ohne=False)
    assert ergebnis["fehler"] == [] and ergebnis["hinweise"] == [] and ergebnis["bestanden"] is True
    assert ergebnis["vorbestehend"] == []
    assert ergebnis["folien"]["titel"] == {**_gut("titel"), "ausserhalb": True, "verdeckt": True, "kontrast": True,
                                           "rahmen": True, "rahmen_gleich": None}
    assert all(f["rahmen_gleich"] is None for f in ergebnis["folien"].values())


def test_ohne_stilblatt_zaehlt_der_ueberlauf(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path / "ablage", "ohne-blatt", bild=False)
    (ordner / "stilblatt.css").write_text("", encoding="utf-8")
    ergebnis = probe_folien(skill_laden(ordner), renderer=RendererAttrappe({"agenda": MAGENTA}))
    assert ergebnis["fehler"] == ["Probe-Folie agenda: Text läuft über."] and ergebnis["bestanden"] is False


# --- das Pruefskript lief nicht ---------------------------------------------------------------


@pytest.mark.parametrize("arten", [("mit",), ("ohne",), ("mit", "ohne")], ids=["mit", "ohne", "beide"])
def test_skript_lief_nicht(tmp_path: Path, arten: tuple[str, ...]) -> None:
    s = _kopie(tmp_path)
    befunde = {("zitat", "mit"): {"ueberlauf", "verdeckt"}, ("zitat", "ohne"): {"kontrast"}}
    r = RendererAttrappe(befunde=befunde, ohne_lauf={("zitat", art) for art in arten}, rahmen_anders={"zitat"})
    ergebnis = probe_folien(s, renderer=r)
    assert ergebnis["fehler"] == ["Probe-Folie zitat: Das Prüfskript lief nicht."]
    assert ergebnis["hinweise"] == [] and ergebnis["vorbestehend"] == [] and ergebnis["bestanden"] is False
    assert ergebnis["folien"]["zitat"] == {"bild": "zitat.png", "ueberlauf": None, "ausserhalb": None,
                                           "verdeckt": None, "kontrast": None, "rahmen": None, "rahmen_gleich": None,
                                           "skript_lief": False}
    assert all(ergebnis["folien"][v] == _gut(v) for v in VORLAGEN if v != "zitat")
    assert bild_freigabe(s) == _NB + "Probe-Folie zitat: Das Prüfskript lief nicht."


def test_skript_lief_nicht_ohne_stilblatt(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path / "ablage", "ohne-blatt", bild=False)
    (ordner / "stilblatt.css").write_text("", encoding="utf-8")
    ergebnis = probe_folien(skill_laden(ordner), renderer=RendererAttrappe(ohne_lauf={("code", "mit")}))
    assert ergebnis["fehler"] == ["Probe-Folie code: Das Prüfskript lief nicht."] and ergebnis["bestanden"] is False


# --- Befunde: im Render mit Skill Fehler, im Vergleichsrender vorbestehend --------------------


_SAETZE = {"ueberlauf": "Probe-Folie {v}: Text läuft über.",
           "ausserhalb": "Probe-Folie {v}: Das Stilblatt schiebt Text aus dem Bild.",
           "verdeckt": "Probe-Folie {v}: Das Stilblatt verdeckt Text.",
           "kontrast": "Probe-Folie {v}: Das Stilblatt senkt den Kontrast unter {k:g}.",
           "rahmen": "Probe-Folie {v}: Das Stilblatt verändert den Marken-Rahmen."}


def _satz(befund: str, v: str) -> str:
    return _SAETZE[befund].format(v=v, k=KONTRAST_MIN)


def _vorbestehend(v: str, befund: str) -> str:
    return f"Probe-Folie {v}: {befund} vorbestehend (auch ohne Stilblatt)."


@pytest.mark.parametrize("befund", BEFUNDE)
def test_befund_im_render_mit_skill_ist_fehler(tmp_path: Path, befund: str) -> None:
    s = _kopie(tmp_path)
    ergebnis = probe_folien(s, renderer=RendererAttrappe(befunde={("vergleich", "mit"): {befund}}))
    assert ergebnis["fehler"] == [_satz(befund, "vergleich")]
    assert ergebnis["hinweise"] == [] and ergebnis["vorbestehend"] == [] and ergebnis["bestanden"] is False
    assert ergebnis["folien"]["vergleich"] == {**_gut("vergleich"), befund: True}


@pytest.mark.parametrize("befund", ["ueberlauf", "ausserhalb", "verdeckt", "kontrast"])
def test_befund_auch_im_vergleichsrender_bleibt_fehler(tmp_path: Path, befund: str) -> None:
    """Das Skript vergleicht jedes Element mit sich selbst; ein Befund im Vergleichsrender verdeckt nichts mehr."""
    beide = {("vergleich", "mit"): {befund}, ("vergleich", "ohne"): {befund}}
    ergebnis = probe_folien(_kopie(tmp_path), renderer=RendererAttrappe(befunde=beide))
    assert ergebnis["fehler"] == [_satz(befund, "vergleich")] and ergebnis["bestanden"] is False
    assert ergebnis["hinweise"] == [_vorbestehend("vergleich", befund)]
    assert ergebnis["vorbestehend"] == [{"folie": "vergleich", "befund": befund}]


@pytest.mark.parametrize("befund", ["ueberlauf", "ausserhalb", "verdeckt", "kontrast"])
def test_befund_nur_im_vergleichsrender_ist_vorbestehend(tmp_path: Path, befund: str) -> None:
    s = _kopie(tmp_path)
    ergebnis = probe_folien(s, renderer=RendererAttrappe(befunde={("vergleich", "ohne"): {befund}}))
    assert ergebnis["fehler"] == [] and ergebnis["bestanden"] is True
    assert ergebnis["hinweise"] == [_vorbestehend("vergleich", befund)]
    assert ergebnis["vorbestehend"] == [{"folie": "vergleich", "befund": befund}]
    assert ergebnis["folien"]["vergleich"] == _gut("vergleich")
    assert bild_freigabe(s) is None


def test_vorbestehend_in_folien_und_marker_reihenfolge(tmp_path: Path) -> None:
    befunde = {("code", "ohne"): {"kontrast", "ueberlauf", "rahmen"}, ("titel", "ohne"): {"verdeckt"},
               ("agenda", "ohne"): {"ausserhalb", "kontrast"}}
    ergebnis = probe_folien(_kopie(tmp_path), renderer=RendererAttrappe(befunde=befunde))
    erwartet = [("titel", "verdeckt"), ("agenda", "ausserhalb"), ("agenda", "kontrast"), ("code", "ueberlauf"),
                ("code", "kontrast")]
    assert [VORLAGEN.index(v) for v, _ in erwartet] == sorted(VORLAGEN.index(v) for v, _ in erwartet)
    assert ergebnis["vorbestehend"] == [{"folie": v, "befund": b} for v, b in erwartet]
    assert ergebnis["hinweise"] == [_vorbestehend(v, b) for v, b in erwartet]
    assert ergebnis["fehler"] == [] and ergebnis["bestanden"] is True


def test_kontrast_satz_nennt_die_grenze(tmp_path: Path) -> None:
    ergebnis = probe_folien(_kopie(tmp_path), renderer=RendererAttrappe(befunde={("zahl", "mit"): {"kontrast"}}))
    assert ergebnis["fehler"] == ["Probe-Folie zahl: Das Stilblatt senkt den Kontrast unter 4.5."]


def test_mehrere_befunde_einer_folie_in_fester_reihenfolge(tmp_path: Path) -> None:
    ergebnis = probe_folien(_kopie(tmp_path), renderer=RendererAttrappe(befunde={("titel", "mit"): set(BEFUNDE)},
                                                                       rahmen_anders={"titel"}))
    assert ergebnis["fehler"] == [_satz(b, "titel") for b in BEFUNDE]           # der Rahmen nur einmal


# --- Rahmen -----------------------------------------------------------------------------------


def test_rahmen_veraendert_im_bild(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    ergebnis = probe_folien(s, renderer=RendererAttrappe(rahmen_anders={"stichpunkte"}))
    assert ergebnis["fehler"] == ["Probe-Folie stichpunkte: Das Stilblatt verändert den Marken-Rahmen."]
    eintrag = ergebnis["folien"]["stichpunkte"]
    assert ergebnis["bestanden"] is False and eintrag["rahmen_gleich"] is False and eintrag["rahmen"] is False
    assert bild_freigabe(s).startswith(_NB + "Probe-Folie stichpunkte:")


def test_rahmen_veraendert_laut_skript(tmp_path: Path) -> None:
    ergebnis = probe_folien(_kopie(tmp_path), renderer=RendererAttrappe(befunde={("zahl", "mit"): {"rahmen"}}))
    assert ergebnis["fehler"] == ["Probe-Folie zahl: Das Stilblatt verändert den Marken-Rahmen."]
    assert ergebnis["folien"]["zahl"]["rahmen"] is True and ergebnis["folien"]["zahl"]["rahmen_gleich"] is True


def test_rahmen_nur_ein_bereich_weicht_ab(tmp_path: Path) -> None:
    letzter = RAHMEN_BEREICHE[-1]
    anders = bytes([60]) * (letzter[2] * letzter[3] * 3)
    r = RendererAttrappe(bereich_ersatz={("ausgaenge", "mit", letzter): anders})
    ergebnis = probe_folien(_kopie(tmp_path), renderer=r)
    assert ergebnis["fehler"] == ["Probe-Folie ausgaenge: Das Stilblatt verändert den Marken-Rahmen."]


def test_marker_streifen_zaehlt_nicht_zum_rahmen(tmp_path: Path) -> None:
    r = RendererAttrappe()
    probe_folien(_kopie(tmp_path), renderer=r)
    mx, my, mb, mh = MARKER_STREIFEN
    bereiche = {a[4] for a in r.aufrufe if a[0] == "bereich"}
    assert bereiche == {MARKER_STREIFEN, *RAHMEN_BEREICHE}
    for x, y, b, h in bereiche - {MARKER_STREIFEN}:
        assert x >= mx + mb or x + b <= mx or y >= my + mh or y + h <= my


# --- jede Folie fuer sich: Fehler im Render ohne Skill und beim Lesen -------------------------


def _nur_diese_folie(s: Skill, ergebnis: dict, vorlage: str) -> str:
    assert sorted(p.name for p in _ziel(s).glob("*.png")) == sorted(f"{v}.png" for v in VORLAGEN if v != vorlage)
    assert list(ergebnis["folien"]) == [v for v in VORLAGEN if v != vorlage]
    satz, = ergebnis["fehler"]
    assert satz.startswith(f"Probe-Folie {vorlage}: ") and len(satz) > len(f"Probe-Folie {vorlage}: ") + 5
    assert ergebnis["bestanden"] is False
    assert json.loads(_ergebnis_datei(s).read_text(encoding="utf-8")) == ergebnis
    return satz


def test_fehler_im_render_ohne_skill(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    r = RendererAttrappe(ausnahme=("rendern", "agenda", RenderFehler("Render kaputt"), "ohne"))
    satz = _nur_diese_folie(s, probe_folien(s, renderer=r), "agenda")
    assert "Render kaputt" in satz and "ohne Stilblatt" in satz
    assert ("rendern", "code", "ohne") in r.aufrufe
    assert bild_freigabe(s).startswith(_NB + "Probe-Folie agenda:")


@pytest.mark.parametrize("ausnahme", [RenderFehler("Bereich kaputt"), OSError(5, "E/A")], ids=["renderfehler", "os"])
@pytest.mark.parametrize("art", ["mit", "ohne"])
def test_marker_lesen_scheitert(tmp_path: Path, ausnahme: Exception, art: str) -> None:
    s = _kopie(tmp_path)
    _nur_diese_folie(s, probe_folien(s, renderer=RendererAttrappe(ausnahme=("bereich", "zahl", ausnahme, art))),
                     "zahl")


_ODD = {
    "zu-kurz": b"\x00" * 10,
    "zu-lang": b"\x00" * (MARKER_STREIFEN[2] * MARKER_STREIFEN[3] * 3 + 3),
    "text": "kein Bild",
    "none": None,
    "liste": [0, 255, 0],
    "tupel": (0, 255, 0),
    "zahl": 7,
}


@pytest.mark.parametrize("wert", list(_ODD.values()), ids=list(_ODD))
@pytest.mark.parametrize("art", ["mit", "ohne"])
def test_seltsame_rueckgabe_des_renderers(tmp_path: Path, wert: object, art: str) -> None:
    s = _kopie(tmp_path)
    ergebnis = probe_folien(s, renderer=RendererAttrappe(bereich_ersatz={("zitat", art): wert}))
    _nur_diese_folie(s, ergebnis, "zitat")


@pytest.mark.parametrize("wert", [b"\x00" * 5, "x", None], ids=["kurz", "text", "none"])
def test_seltsamer_rahmen_bereich(tmp_path: Path, wert: object) -> None:
    s = _kopie(tmp_path)
    r = RendererAttrappe(bereich_ersatz={("titel", "ohne", RAHMEN_BEREICHE[0]): wert})
    _nur_diese_folie(s, probe_folien(s, renderer=r), "titel")


def test_bytearray_gilt_als_bytes(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    streifen = RendererAttrappe()
    streifen._vorlage, streifen._art = "titel", "mit"
    r = RendererAttrappe(bereich_ersatz={("titel", "mit", MARKER_STREIFEN): bytearray(streifen._streifen())})
    assert probe_folien(s, renderer=r)["bestanden"] is True


# --- bestanden nur, wenn alles lief -----------------------------------------------------------


def test_ergebnis_nicht_schreibbar_heisst_nicht_bestanden(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    s = _kopie(tmp_path)

    def ersetzen(*args: object, **kwargs: object) -> None:
        raise PermissionError(13, "Zugriff verweigert")

    monkeypatch.setattr(probe.os, "replace", ersetzen)
    ergebnis = probe_folien(s, renderer=RendererAttrappe())
    assert ergebnis["bestanden"] is False and len(ergebnis["fehler"]) == 1
    assert not _ergebnis_datei(s).exists() and bild_freigabe(s) == f"Skill bild-kopie: Bildprüfung fehlt {_FM}."


def test_ohne_hyperframes_kein_ergebnis_und_das_alte_bleibt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    s = _kopie(tmp_path)
    werkbank = tmp_path / "werkbank"
    werkbank.mkdir()
    monkeypatch.setattr(video_rendern, "WERKBANK", werkbank)
    monkeypatch.setattr(video_rendern, "eingerichtet", lambda: False)
    ergebnis = probe_folien(s)
    assert ergebnis == {"skill": "bild-kopie", "mandant": ALLG, "version": PRUEF_VERSION, "pruefsumme": s.pruefsumme,
                        "womit": None,
                        "bestanden": False, "folien": {}, "fehler": ["HyperFrames ist nicht eingerichtet."],
                        "hinweise": [], "vorbestehend": []}
    assert not (_wurzel(s) / "bildpruefung").exists() and not (werkbank / "renders").exists()

    alt = _bestehen(s.ordner).read_bytes()
    probe_folien(s)
    assert _ergebnis_datei(s).read_bytes() == alt
    assert bild_freigabe(s) is None                    # gebunden an die Pruefsumme: gilt nur fuer genau diese Fassung
    (Path(s.ordner) / "stilblatt.css").write_text(s.stilblatt + "\n.kopf { font-style: italic; }\n",
                                                  encoding="utf-8")
    assert bild_freigabe(skill_laden(s.ordner)).endswith("ist veraltet (der Skill wurde seit der Probe geändert).")


def test_muster_skill_wird_in_der_ablage_geprueft(tmp_path: Path) -> None:
    muster = skill_laden(MUSTER_SKILL)
    paket = Path(probe.__file__).resolve().parent
    vorher = sorted(p.relative_to(paket) for p in paket.rglob("*") if "__pycache__" not in p.parts)
    ergebnis = probe_folien(muster, renderer=RendererAttrappe())
    assert ergebnis["bestanden"] is True
    assert (tmp_path / "ablage" / "bildpruefung" / "muster-erklaer" / ALLG / "ergebnis.json").is_file()
    nachher = sorted(p.relative_to(paket) for p in paket.rglob("*") if "__pycache__" not in p.parts)
    assert nachher == vorher
    _muster_nicht_beschrieben()
    assert bild_freigabe(muster) is None


# --- Ort im Speicher: Verknuepfungen und Dateien werden nicht beschrieben --------------------


def _verknuepfen(link: Path, ziel: Path, ordner: bool = True) -> bool:
    """Symbolischer Link, fuer Ordner unter Windows sonst eine Junction; False, wenn keins von beiden geht."""
    try:
        os.symlink(ziel, link, target_is_directory=ordner)
        return True
    except (OSError, NotImplementedError):
        pass
    if ordner and os.name == "nt":
        try:
            import _winapi
            _winapi.CreateJunction(str(ziel), str(link))
            return True
        except (ImportError, AttributeError, OSError):
            return False
    return False


def _entknuepfen(link: Path) -> None:
    """Nur die Verknuepfung entfernen, nie ihr Ziel."""
    os.rmdir(link) if os.name == "nt" else link.unlink()


@pytest.mark.parametrize("stufe", ["bildpruefung", "skill"])
def test_probe_schreibt_nicht_durch_eine_datei(tmp_path: Path, stufe: str) -> None:
    s = _kopie(tmp_path)
    eintrag = _wurzel(s) / "bildpruefung"
    if stufe == "skill":
        eintrag.mkdir()
        eintrag = eintrag / s.name
    eintrag.write_bytes(b"keine Probe")
    r = RendererAttrappe()
    ergebnis = probe_folien(s, renderer=r)
    assert r.aufrufe == [] and ergebnis["folien"] == {} and ergebnis["bestanden"] is False
    assert len(ergebnis["fehler"]) == 1 and "Verknüpfung oder kein Ordner" in ergebnis["fehler"][0]
    assert eintrag.read_bytes() == b"keine Probe"


@pytest.mark.parametrize("stufe", ["bildpruefung", "skill"])
def test_probe_schreibt_nicht_durch_eine_verknuepfung(tmp_path: Path, stufe: str) -> None:
    s = _kopie(tmp_path)
    anderswo = tmp_path / "anderswo"
    anderswo.mkdir()
    link = _wurzel(s) / "bildpruefung"
    if stufe == "skill":
        link.mkdir()
        link = link / s.name
    if not _verknuepfen(link, anderswo):
        pytest.skip("Die Plattform erlaubt hier weder Link noch Junction.")
    try:
        r = RendererAttrappe()
        ergebnis = probe_folien(s, renderer=r)
        assert ergebnis["folien"] == {} and len(ergebnis["fehler"]) == 1 and r.aufrufe == []
        assert list(anderswo.iterdir()) == []
    finally:
        _entknuepfen(link)


# --- Sperre: bild_freigabe --------------------------------------------------------------------


def test_freigabe_fehlt_veraltet_nicht_bestanden(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    assert bild_freigabe(s) == "Skill bild-kopie: Bildprüfung fehlt."
    datei = _bestehen(s.ordner)
    assert datei == _ergebnis_datei(s) and bild_freigabe(s) is None

    daten = json.loads(datei.read_text(encoding="utf-8"))
    datei.write_text(json.dumps({**daten, "bestanden": False, "fehler": ["Probe-Folie zitat: Das Stilblatt "
                                                                         "verdeckt Text.", "zweiter"]}),
                     encoding="utf-8")
    assert bild_freigabe(s) == (_NB + "Probe-Folie zitat: Das Stilblatt "
                                "verdeckt Text.")
    datei.write_text(json.dumps({**daten, "bestanden": False, "fehler": ["x" * 300]}), encoding="utf-8")
    satz = bild_freigabe(s)
    assert satz.startswith(_NB + "x")
    assert len(satz) == len(_NB) + 200 and satz.endswith("…")

    datei.write_text("kein json", encoding="utf-8")
    assert bild_freigabe(s) == f"Skill bild-kopie: Bildprüfung fehlt {_FM}."

    _bestehen(s.ordner)
    (Path(s.ordner) / "stilblatt.css").write_text(s.stilblatt + " ", encoding="utf-8")
    geaendert = skill_laden(s.ordner)
    assert bild_freigabe(geaendert) == (f"Skill bild-kopie: Bildprüfung {_FM} ist veraltet (der Skill wurde seit "
                                        "der Probe geändert).")
    assert bild_freigabe(s) is None                     # der alte Stand hat seine Probe


_PRUEFUNG_GEAENDERT = f"Skill bild-kopie: Bildprüfung {_FM} ist veraltet (die Prüfung selbst wurde seither geändert)."


def test_altes_pruefskript_gilt_nicht(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    s = _kopie(tmp_path)
    assert probe_folien(s, renderer=RendererAttrappe())["bestanden"] is True
    assert bild_freigabe(s) is None
    with monkeypatch.context() as m:
        m.setattr(bildpruefung, "_SKRIPT_QUELLE", bildpruefung._SKRIPT_QUELLE.replace("EINZUG = 4", "EINZUG = 5"))
        assert bild_freigabe(s) == _PRUEFUNG_GEAENDERT
    assert bild_freigabe(s) is None


def test_alter_probe_inhalt_gilt_nicht(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    s = _kopie(tmp_path)
    probe_folien(s, renderer=RendererAttrappe())
    kopie = tmp_path / "probe_inhalt.json"
    kopie.write_bytes(probe.PROBE_INHALT.read_bytes().replace(b"Musterfirma", b"Musterfirmb", 1))
    monkeypatch.setattr(bildpruefung, "PROBE_INHALT_DATEI", kopie)
    assert bild_freigabe(s) == _PRUEFUNG_GEAENDERT
    kopie.unlink()
    assert bild_freigabe(s) == "Skill bild-kopie: Bildprüfung fehlt."          # nicht lesbar: nie frei


def test_womit_werkbank_und_marke_werden_nur_vermerkt(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    datei = _bestehen(s.ordner)
    daten = json.loads(datei.read_text(encoding="utf-8"))
    daten["womit"] = {**daten["womit"], "werkbank": "1" * 64, "marke": "2" * 64}
    datei.write_text(json.dumps(daten), encoding="utf-8")
    assert bild_freigabe(s) is None


@pytest.mark.parametrize("stilblatt", ["", " ", "\n\t \n"])
def test_leeres_stilblatt_braucht_keine_bildpruefung(tmp_path: Path, stilblatt: str) -> None:
    s = dataclasses.replace(_kopie(tmp_path), stilblatt=stilblatt)
    assert bild_freigabe(s) is None


def _gut_daten(s: Skill) -> dict:
    return {"skill": s.name, "mandant": ALLG, "version": PRUEF_VERSION, "pruefsumme": s.pruefsumme,
            "womit": _womit(s), "bestanden": True, "folien": {}, "fehler": [], "hinweise": [], "vorbestehend": []}


def test_gefaelschtes_ergebnis_im_skill_ordner_zaehlt_nie(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    for ort in ("probe", "bildpruefung"):
        (Path(s.ordner) / ort).mkdir()
        (Path(s.ordner) / ort / "ergebnis.json").write_text(json.dumps(_gut_daten(s)), encoding="utf-8")
    (Path(s.ordner) / "bildpruefung" / s.name).mkdir()
    (Path(s.ordner) / "bildpruefung" / s.name / "ergebnis.json").write_text(json.dumps(_gut_daten(s)),
                                                                           encoding="utf-8")
    assert bild_freigabe(s) == "Skill bild-kopie: Bildprüfung fehlt."

    probe_folien(s, renderer=RendererAttrappe(befunde={("zitat", "mit"): {"verdeckt"}}))
    assert bild_freigabe(s) == (_NB + "Probe-Folie zitat: Das Stilblatt "
                                "verdeckt Text.")


def test_ergebnis_mit_falscher_pruefsumme(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    _ziel(s).mkdir(parents=True)
    _ergebnis_datei(s).write_text(json.dumps({**_gut_daten(s), "pruefsumme": "0" * 64}), encoding="utf-8")
    assert bild_freigabe(s) == (f"Skill bild-kopie: Bildprüfung {_FM} ist veraltet (der Skill wurde seit der "
                                "Probe geändert).")


def test_leere_pruefsumme_passt_nie(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    datei = _bestehen(s.ordner)
    daten = json.loads(datei.read_text(encoding="utf-8"))
    datei.write_text(json.dumps({**daten, "pruefsumme": ""}), encoding="utf-8")
    leer = dataclasses.replace(s, pruefsumme="")
    assert bild_freigabe(leer) is not None


_FEHLT = f"fehlt {_FM}."
_NICHT = f"{_FM} nicht bestanden: "
_VERALTET = f"{_FM} ist veraltet (die Prüfung selbst"
# je Fall: was in ergebnis.json steht (bytes, dict-Aenderung oder Sonderfall) und welcher Satz erwartet ist
_SELTSAM: dict[str, tuple[Any, str]] = {
    "kein-json": (b"{nicht json", _FEHLT),
    "nan": (b'{"version": 1, "pruefsumme": "x", "bestanden": NaN}', _FEHLT),
    "unendlich": (b'{"version": Infinity}', _FEHLT),
    "liste": (b"[1, 2, 3]", _FEHLT),
    "text": (b'"bestanden"', _FEHLT),
    "leer": (b"", _FEHLT),
    "kein-utf8": (b'{"version": 1, "x": "\xff\xfe"}', _FEHLT),
    "zu-gross": ("zu-gross", _FEHLT),
    "zu-tief": (b"[" * 100_000 + b"]" * 100_000, _FEHLT),
    "ohne-skill": ({"skill": None}, _FEHLT),
    "anderer-skill": ({"skill": "fremd"}, _FEHLT),
    "ohne-mandant": ({"mandant": None}, _FEHLT),
    "andere-marke": ({"mandant": "firma-b"}, _FEHLT),
    "marke-gross": ({"mandant": "ALLGEMEIN"}, _FEHLT),
    "ohne-version": ({"version": None}, _FEHLT),
    "version-text": ({"version": "1"}, _FEHLT),
    "version-wahr": ({"version": True}, _FEHLT),
    "version-2": ({"version": 2}, _FEHLT),
    "version-float": ({"version": 1.0}, _FEHLT),
    "pruefsumme-zahl": ({"pruefsumme": 123}, _FEHLT),
    "pruefsumme-leer": ({"pruefsumme": ""}, _FEHLT),
    "pruefsumme-fehlt": ({"pruefsumme": None}, _FEHLT),
    "womit-fehlt": ({"womit": None}, _FEHLT),
    "womit-text": ({"womit": "x"}, _FEHLT),
    "womit-liste": ({"womit": ["skript"]}, _FEHLT),
    "womit-ohne-skript": ({"womit": "ohne-skript"}, _FEHLT),
    "womit-skript-zahl": ({"womit": "skript-zahl"}, _FEHLT),
    "womit-anderes-skript": ({"womit": "anderes-skript"}, _VERALTET),
    "womit-anderer-inhalt": ({"womit": "anderer-inhalt"}, _VERALTET),
    "bestanden-text": ({"bestanden": "true"}, _NICHT),
    "bestanden-eins": ({"bestanden": 1}, _NICHT),
    "bestanden-fehlt": ({"bestanden": None}, _NICHT),
    "bestanden-liste": ({"bestanden": [True]}, _NICHT),
    "fehler-kein-text": ({"bestanden": False, "fehler": [{"satz": 1}]}, _NICHT),
    "fehler-keine-liste": ({"bestanden": False, "fehler": "kaputt"}, _NICHT),
}
_WOMIT_FAELLE = {"ohne-skript": lambda w: {k: v for k, v in w.items() if k != "skript"},
                 "skript-zahl": lambda w: {**w, "skript": 1},
                 "anderes-skript": lambda w: {**w, "skript": "a" * 64},
                 "anderer-inhalt": lambda w: {**w, "inhalt": "b" * 64}}


@pytest.mark.parametrize("fall", list(_SELTSAM))
def test_seltsames_ergebnis_ist_nie_frei(tmp_path: Path, fall: str) -> None:
    s = _kopie(tmp_path)
    _ziel(s).mkdir(parents=True)
    inhalt, erwartet = _SELTSAM[fall]
    if inhalt == "zu-gross":
        daten = _gut_daten(s)
        daten["polster"] = "x" * (256 * 1024)
        roh = json.dumps(daten).encode("utf-8")
    elif isinstance(inhalt, dict):
        daten = _gut_daten(s)
        for k, v in inhalt.items():
            if v is None:
                daten.pop(k)
            elif k == "womit" and isinstance(v, str) and v in _WOMIT_FAELLE:
                daten[k] = _WOMIT_FAELLE[v](daten[k])
            else:
                daten[k] = v
        roh = json.dumps(daten).encode("utf-8")
    else:
        roh = inhalt
    _ergebnis_datei(s).write_bytes(roh)
    satz = bild_freigabe(s)
    assert satz is not None and satz.startswith(f"Skill bild-kopie: Bildprüfung {erwartet}"), satz


def test_gutes_ergebnis_ist_frei(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    _ziel(s).mkdir(parents=True)
    _ergebnis_datei(s).write_text(json.dumps(_gut_daten(s)), encoding="utf-8")
    assert bild_freigabe(s) is None


def test_ergebnis_als_ordner_oder_eintraege_als_datei(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    _ergebnis_datei(s).mkdir(parents=True)
    assert bild_freigabe(s) == f"Skill bild-kopie: Bildprüfung fehlt {_FM}."
    s2 = _kopie(tmp_path, "zweite")
    _ziel(s2).parent.mkdir(parents=True)
    _ziel(s2).write_bytes(json.dumps(_gut_daten(s2)).encode("utf-8"))                # die Marke ist eine Datei
    assert bild_freigabe(s2) == "Skill zweite: Bildprüfung fehlt."
    assert bild_freigabe(s2, mandant=ALLG) == f"Skill zweite: Bildprüfung fehlt {_FM}." and bild_stand(s2) == {}
    andere = tmp_path / "andere"
    (andere / "skills").mkdir(parents=True)
    (andere / "bildpruefung").write_bytes(b"x")
    assert bild_freigabe(s, andere) == "Skill bild-kopie: Bildprüfung fehlt."


@pytest.mark.parametrize("stufe", ["bildpruefung", "skill", "marke", "datei"])
def test_ergebnis_hinter_verknuepfung_zaehlt_nicht(tmp_path: Path, stufe: str) -> None:
    s = _kopie(tmp_path)
    anderswo = tmp_path / "anderswo"
    (anderswo / s.name / ALLG).mkdir(parents=True)
    (anderswo / s.name / ALLG / "ergebnis.json").write_text(json.dumps(_gut_daten(s)), encoding="utf-8")
    bp = _wurzel(s) / "bildpruefung"
    if stufe == "bildpruefung":
        link, ziel, ordner = bp, anderswo, True
    elif stufe == "skill":
        bp.mkdir()
        link, ziel, ordner = bp / s.name, anderswo / s.name, True
    elif stufe == "marke":
        (bp / s.name).mkdir(parents=True)
        link, ziel, ordner = _ziel(s), anderswo / s.name / ALLG, True
    else:
        _ziel(s).mkdir(parents=True)
        link, ziel, ordner = _ergebnis_datei(s), anderswo / s.name / ALLG / "ergebnis.json", False
    if not _verknuepfen(link, ziel, ordner):
        pytest.skip("Die Plattform erlaubt hier weder Link noch Junction.")
    try:
        assert bild_freigabe(s, mandant=ALLG) == f"Skill bild-kopie: Bildprüfung fehlt {_FM}."
        if stufe == "datei":
            assert bild_freigabe(s) == f"Skill bild-kopie: Bildprüfung fehlt {_FM}."
            assert bild_stand(s) == {ALLG: f"Skill bild-kopie: Bildprüfung fehlt {_FM}."}
        else:
            assert bild_freigabe(s) == "Skill bild-kopie: Bildprüfung fehlt." and bild_stand(s) == {}
    finally:
        if ordner:
            _entknuepfen(link)
        else:
            link.unlink()
    assert (anderswo / s.name / ALLG / "ergebnis.json").is_file()


def test_freigabe_wirft_nie(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    s = _kopie(tmp_path)
    _bestehen(s.ordner)

    def kaputt(*args: object, **kwargs: object) -> None:
        raise PermissionError(13, "Zugriff verweigert")

    with monkeypatch.context() as m:
        m.setattr(Path, "open", kaputt)                                 # auch der Probe-Inhalt ist unlesbar
        assert bild_freigabe(s) == "Skill bild-kopie: Bildprüfung fehlt."
        assert bild_freigabe(s, mandant=ALLG) == f"Skill bild-kopie: Bildprüfung fehlt {_FM}."
        assert bild_stand(s) == {ALLG: f"Skill bild-kopie: Bildprüfung fehlt {_FM}."}
    assert bild_freigabe(s) is None and bild_freigabe(s, mandant=ALLG) is None and bild_stand(s) == {ALLG: None}
    for name in (None, "../bild-kopie", "Bild-Kopie", 7):
        seltsam = dataclasses.replace(s, name=name)                          # type: ignore[arg-type]
        assert bild_freigabe(seltsam) == "Skill ?: Bildprüfung fehlt."
    ohne_text = dataclasses.replace(s, stilblatt=None)  # type: ignore[arg-type]
    assert bild_freigabe(ohne_text) == "Skill bild-kopie: Bildprüfung fehlt."
    assert bild_freigabe(s, tmp_path / "gibt-es-nicht") == "Skill bild-kopie: Bildprüfung fehlt."
    assert bild_freigabe(s, 42) == "Skill bild-kopie: Bildprüfung fehlt."            # type: ignore[arg-type]


# --- Sperre beim Zuordnen ---------------------------------------------------------------------


def test_zuordnung_sperrt_ohne_bildpruefung(tmp_path: Path) -> None:
    skill_kopieren(tmp_path, "ohne-bild", mandant="firma-a", stand=FREI, bild=False)
    with pytest.raises(ZuordnungFehler, match="Bildprüfung fehlt"):
        zuordnen(Auftrag(mandant="firma-a", skill="ohne-bild"), wurzel=tmp_path)

    ablage.zuordnung_datei(tmp_path).write_text(json.dumps({"version": 1, "standard": {
        "firma-a": {"erklaervideo": "ohne-bild"}}}), encoding="utf-8")
    z = zuordnen(Auftrag(mandant="firma-a"), wurzel=tmp_path)
    assert z.skill is None and z.stufe == 6 and "ohne-bild" in z.grund and "Bildprüfung fehlt" in z.grund

    skill, hinweise = aussehen_waehlen(Auftrag(mandant="firma-a", foliensatz="ohne-bild"), Zuordnung(None, 6, "x"),
                                       wurzel=tmp_path)
    assert skill is None and len(hinweise) == 1 and "ohne-bild" in hinweise[0] and "Bildprüfung" in hinweise[0]
    assert freigegebene_skills(tmp_path) == [] and freigegebene_skills(tmp_path, mandant="firma-a") == []

    _bestehen(skill_kopieren(tmp_path, "ohne-bild", mandant="firma-a", stand=FREI, bild=False), "firma-a")
    assert zuordnen(Auftrag(mandant="firma-a", skill="ohne-bild"), wurzel=tmp_path).skill.name == "ohne-bild"
    assert [e["name"] for e in freigegebene_skills(tmp_path)] == ["ohne-bild"]


def test_zuordnen_liest_das_ergebnis_aus_derselben_ablage(tmp_path: Path) -> None:
    """Skill in Ablage A, bestandenes Ergebnis nur in der Ablage der Umgebung: fuer A gilt das nicht."""
    a = tmp_path / "a"
    ordner = skill_kopieren(a, "zwei-orte", mandant="firma-a", stand=FREI, bild=False)
    bild_bestanden(ordner, tmp_path / "ablage", mandanten=("firma-a",))
    with pytest.raises(ZuordnungFehler, match="Bildprüfung fehlt"):
        zuordnen(Auftrag(mandant="firma-a", skill="zwei-orte"), wurzel=a)
    assert freigegebene_skills(a) == []
    s = skill_laden(ordner)
    assert stand_hindernis(s, auch_entwurf=False) is None                         # Ablage der Umgebung
    assert stand_hindernis(s, auch_entwurf=False, wurzel=a) == "Skill zwei-orte: Bildprüfung fehlt."
    assert nicht_nutzbar(s, mandant="firma-a", zielformat="erklaervideo", auch_entwurf=False, wurzel=a) is not None
    _bestehen(ordner, "firma-a")
    assert zuordnen(Auftrag(mandant="firma-a", skill="zwei-orte"), wurzel=a).skill.name == "zwei-orte"


def test_gefaelschter_skill_ordner_wird_nicht_zugeordnet(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "faelschung", mandant="firma-a", stand=FREI, bild=False)
    s = skill_laden(ordner)
    (ordner / "probe").mkdir()
    (ordner / "probe" / "ergebnis.json").write_text(json.dumps(_gut_daten(s)), encoding="utf-8")
    with pytest.raises(ZuordnungFehler, match="Bildprüfung fehlt"):
        zuordnen(Auftrag(mandant="firma-a", skill="faelschung"), wurzel=tmp_path)


def test_sperre_gilt_auch_fuer_entwuerfe(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "entwurf-ohne-bild", mandant="firma-a", stand="entwurf", bild=False)
    s = skill_laden(ordner)
    assert stand_hindernis(s, auch_entwurf=True, wurzel=tmp_path) == "Skill entwurf-ohne-bild: Bildprüfung fehlt."
    assert stand_hindernis(s, auch_entwurf=False, wurzel=tmp_path) == ("Skill entwurf-ohne-bild ist ein Entwurf, "
                                                                       "nicht freigegeben.")
    assert nicht_nutzbar(s, mandant="firma-a", zielformat="erklaervideo", auch_entwurf=True,
                         wurzel=tmp_path) is not None
    with pytest.raises(ZuordnungFehler, match="Bildprüfung fehlt"):
        zuordnen(Auftrag(mandant="firma-a", skill="entwurf-ohne-bild"), wurzel=tmp_path, auch_entwurf=True)
    skill, hinweise = aussehen_waehlen(Auftrag(mandant="firma-a", foliensatz="entwurf-ohne-bild"),
                                       Zuordnung(None, 6, "x"), wurzel=tmp_path, auch_entwurf=True)
    assert skill is None and "Bildprüfung" in hinweise[0]
    _bestehen(ordner, "firma-a")
    assert stand_hindernis(skill_laden(ordner), auch_entwurf=True, wurzel=tmp_path) is None
    assert stand_hindernis(skill_laden(ordner), auch_entwurf=True, wurzel=tmp_path, mandant="firma-a") is None


def test_sperre_veraltet_beim_zuordnen(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "geaendert", mandant="firma-a", stand=FREI, bild_fuer=("firma-a",))
    assert zuordnen(Auftrag(mandant="firma-a", skill="geaendert"), wurzel=tmp_path).skill is not None
    _aendern(ordner / "stilblatt.css", "/* Einblendung", "/*  Einblendung")
    with pytest.raises(ZuordnungFehler, match="veraltet"):
        zuordnen(Auftrag(mandant="firma-a", skill="geaendert"), wurzel=tmp_path)


def test_zugeordneter_skill_ohne_bild_gibt_kein_aussehen(tmp_path: Path) -> None:
    skill_kopieren(tmp_path, "spaeter-ohne", mandant="firma-a", stand=FREI, bild_fuer=("firma-a",))
    z = zuordnen(Auftrag(mandant="firma-a", skill="spaeter-ohne"), wurzel=tmp_path)
    (tmp_path / "bildpruefung" / "spaeter-ohne" / "firma-a" / "ergebnis.json").unlink()
    skill, hinweise = aussehen_waehlen(Auftrag(mandant="firma-a"), z, wurzel=tmp_path)
    assert skill is None and hinweise == ["Zugeordneter Skill spaeter-ohne gibt das Aussehen nicht vor: Skill "
                                          "spaeter-ohne: Bildprüfung fehlt für Marke firma-a."]


# --- je Marke ---------------------------------------------------------------------------------


def _ergebnis_aendern(datei: Path, **aenderung: Any) -> None:
    daten = json.loads(datei.read_text(encoding="utf-8"))
    datei.write_text(json.dumps({**daten, **aenderung}), encoding="utf-8")


def test_ergebnis_einer_marke_gilt_nicht_fuer_eine_andere(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    _bestehen(s.ordner, "firma-a")
    assert bild_freigabe(s, mandant="firma-a") is None
    assert bild_freigabe(s, mandant="firma-b") == "Skill bild-kopie: Bildprüfung fehlt für Marke firma-b."
    assert bild_freigabe(s, mandant=ALLG) == f"Skill bild-kopie: Bildprüfung fehlt {_FM}."
    assert bild_freigabe(s) is None
    assert bild_stand(s) == {"firma-a": None}


def test_probe_je_marke_in_eigenem_ordner(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    marke = {"akzent": "#123456"}
    a = probe_folien(s, mandant="firma-a", marke=marke, renderer=RendererAttrappe())
    b = probe_folien(s, mandant="firma-b", renderer=RendererAttrappe(befunde={("titel", "mit"): {"verdeckt"}}))
    assert list(a) == _SCHLUESSEL and a["mandant"] == "firma-a" and a["bestanden"] is True
    assert b["mandant"] == "firma-b" and b["bestanden"] is False
    assert a["womit"]["marke"] == marke_summe(marke, s) and b["womit"]["marke"] == marke_summe(None, s)
    for m in ("firma-a", "firma-b"):
        assert json.loads(_ergebnis_datei(s, m).read_text(encoding="utf-8"))["mandant"] == m
        assert len(list(_ziel(s, m).glob("*.png"))) == len(VORLAGEN)
    assert sorted(p.name for p in (_wurzel(s) / "bildpruefung" / s.name).iterdir()) == ["firma-a", "firma-b"]
    nicht = "Skill bild-kopie: Bildprüfung für Marke firma-b nicht bestanden: Probe-Folie titel: Das Stilblatt " \
            "verdeckt Text."
    assert bild_freigabe(s, mandant="firma-a") is None and bild_freigabe(s, mandant="firma-b") == nicht
    assert bild_freigabe(s) is None                                    # eine Marke bestanden genuegt ohne Marke
    assert bild_stand(s) == {"firma-a": None, "firma-b": nicht}
    _skill_ordner_unberuehrt(s)


def test_marke_summe_im_aufruf(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    marke = {"akzent": "#123456"}
    probe_folien(s, mandant="firma-a", marke=marke, renderer=RendererAttrappe())
    assert bild_freigabe(s, mandant="firma-a", marke_summe=marke_summe(marke, s)) is None
    anders = marke_summe({"akzent": "#654321"}, s)
    assert bild_freigabe(s, mandant="firma-a", marke_summe=anders) == (
        "Skill bild-kopie: Bildprüfung für Marke firma-a ist veraltet (die Werte der Marke wurden seither geändert).")
    assert bild_freigabe(s, marke_summe=anders) is None                # ohne Marke gilt marke_summe nicht
    assert bild_stand(s) == {"firma-a": None}


def test_ohne_marke_der_satz_der_ersten_marke(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    _bestehen(s.ordner, "firma-b", "firma-a", "firma-c")
    _ergebnis_datei(s, "firma-c").write_bytes(b"{kaputt")               # eine unlesbare Marke sperrt keine andere
    _ergebnis_aendern(_ergebnis_datei(s, "firma-a"), bestanden=False, fehler=["eins"])
    assert bild_freigabe(s) is None                                    # firma-b ist bestanden
    _ergebnis_aendern(_ergebnis_datei(s, "firma-b"), bestanden=False, fehler=["zwei"])
    assert bild_freigabe(s) == "Skill bild-kopie: Bildprüfung für Marke firma-a nicht bestanden: eins"
    assert bild_stand(s) == {"firma-a": "Skill bild-kopie: Bildprüfung für Marke firma-a nicht bestanden: eins",
                             "firma-b": "Skill bild-kopie: Bildprüfung für Marke firma-b nicht bestanden: zwei",
                             "firma-c": "Skill bild-kopie: Bildprüfung fehlt für Marke firma-c."}


def test_feld_mandant_muss_dem_ordner_gleichen(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    _bestehen(s.ordner, "firma-a", "firma-b")
    _ergebnis_aendern(_ergebnis_datei(s, "firma-b"), mandant="firma-a")
    assert bild_freigabe(s, mandant="firma-b") == "Skill bild-kopie: Bildprüfung fehlt für Marke firma-b."
    assert bild_freigabe(s, mandant="firma-a") is None
    (_ziel(s, "firma-a") / "ergebnis.json").unlink()
    assert bild_freigabe(s) == "Skill bild-kopie: Bildprüfung fehlt für Marke firma-a."


@pytest.mark.parametrize("falsch", ["../x", "", "Firma-A", "FIRMA-A", "märke", "firma-а", " firma-a", "a/b", "..",
                                    "x" * 41, 7], ids=repr)
def test_ungueltige_marke_baut_keinen_pfad(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, falsch: object) -> None:
    s = _kopie(tmp_path)
    _bestehen(s.ordner, "firma-a")
    gesehen: list[str] = []
    echt = Path.__truediv__

    def teilen(self: Path, teil: object) -> Path:
        gesehen.append(str(teil))
        return echt(self, teil)                                        # type: ignore[arg-type]

    with monkeypatch.context() as m:
        m.setattr(Path, "__truediv__", teilen)
        assert bild_freigabe(s, mandant=falsch) == "Skill bild-kopie: Bildprüfung fehlt."  # type: ignore[arg-type]
        r = RendererAttrappe()
        ergebnis = probe_folien(s, mandant=falsch, renderer=r)          # type: ignore[arg-type]
    assert str(falsch) not in gesehen or falsch == ""
    assert r.aufrufe == [] and ergebnis["bestanden"] is False and ergebnis["mandant"] is None
    assert list(ergebnis) == _SCHLUESSEL and len(ergebnis["fehler"]) == 1 and "Marke" in ergebnis["fehler"][0]
    assert sorted(p.name for p in (_wurzel(s) / "bildpruefung" / s.name).iterdir()) == ["firma-a"]


def test_bild_stand_uebergeht_fremde_eintraege(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    _bestehen(s.ordner, "firma-a")
    ordner = _wurzel(s) / "bildpruefung" / s.name
    (ordner / "Gross").mkdir()
    (ordner / "datei").write_bytes(b"x")
    (ordner / ".versteckt").mkdir()
    anderswo = tmp_path / "anderswo"
    anderswo.mkdir()
    verknuepft = _verknuepfen(ordner / "verknuepft", anderswo)
    try:
        assert bild_stand(s) == {"firma-a": None}
        assert bild_freigabe(s, mandant="datei") == "Skill bild-kopie: Bildprüfung fehlt für Marke datei."
        if verknuepft:
            assert bild_freigabe(s, mandant="verknuepft") == "Skill bild-kopie: Bildprüfung fehlt für Marke verknuepft."
    finally:
        if verknuepft:
            _entknuepfen(ordner / "verknuepft")
    assert bild_stand(dataclasses.replace(s, name="../x")) == {} and bild_stand(s, tmp_path / "leer") == {}
    leer = dataclasses.replace(s, stilblatt="")
    assert bild_stand(leer) == {"firma-a": None} and bild_freigabe(leer, mandant="firma-b") is None


def test_skill_gilt_nur_fuer_die_marke_mit_bestandener_pruefung(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "zwei-marken", mandant=ALLG, stand=FREI, bild_fuer=("firma-a", "firma-b"))
    _ergebnis_aendern(tmp_path / "bildpruefung" / "zwei-marken" / "firma-b" / "ergebnis.json", bestanden=False,
                      fehler=["Probe-Folie zitat: Das Stilblatt verdeckt Text."])
    assert zuordnen(Auftrag(mandant="firma-a", skill="zwei-marken"), wurzel=tmp_path).skill.name == "zwei-marken"
    assert zuordnen(Auftrag(mandant=" FIRMA-A ", skill="zwei-marken"), wurzel=tmp_path).skill is not None
    with pytest.raises(ZuordnungFehler, match="für Marke firma-b nicht bestanden"):
        zuordnen(Auftrag(mandant="firma-b", skill="zwei-marken"), wurzel=tmp_path)
    with pytest.raises(ZuordnungFehler, match="fehlt für Marke firma-c"):
        zuordnen(Auftrag(mandant="firma-c", skill="zwei-marken"), wurzel=tmp_path)
    skill, hinweise = aussehen_waehlen(Auftrag(mandant="firma-b", foliensatz="zwei-marken"), Zuordnung(None, 6, "x"),
                                       wurzel=tmp_path)
    assert skill is None and "für Marke firma-b nicht bestanden" in hinweise[0]
    skill, hinweise = aussehen_waehlen(Auftrag(mandant="firma-a", foliensatz="zwei-marken"), Zuordnung(None, 6, "x"),
                                       wurzel=tmp_path)
    assert skill is not None and hinweise == []
    # die Meldung sagt nur, ob ein Skill freigegeben ist, nicht fuer welche Marke er geprueft ist
    assert [e["name"] for e in freigegebene_skills(tmp_path)] == ["zwei-marken"]
    assert [e["name"] for e in freigegebene_skills(tmp_path, mandant="firma-c")] == ["zwei-marken"]
    s = skill_laden(ordner)
    assert nicht_nutzbar(s, mandant="firma-a", zielformat="erklaervideo", auch_entwurf=False, wurzel=tmp_path) is None
    assert stand_hindernis(s, auch_entwurf=False, wurzel=tmp_path, mandant="firma-b").endswith("nicht bestanden: "
                                                                                              "Probe-Folie zitat: "
                                                                                              "Das Stilblatt "
                                                                                              "verdeckt Text.")


def test_marke_summe_beim_zuordnen(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "mit-summe", mandant="firma-a", stand=FREI, bild_fuer=("firma-a",))
    s = skill_laden(ordner)
    gleich = marke_summe(None, s)                                       # so schreibt bild_bestanden womit.marke
    anders = marke_summe({"akzent": "#123456"}, s)
    auftrag = Auftrag(mandant="firma-a", skill="mit-summe")
    assert zuordnen(auftrag, wurzel=tmp_path, marke_summe=gleich).skill is not None
    with pytest.raises(ZuordnungFehler, match="Werte der Marke"):
        zuordnen(auftrag, wurzel=tmp_path, marke_summe=anders)
    skill, hinweise = aussehen_waehlen(Auftrag(mandant="firma-a", foliensatz="mit-summe"), Zuordnung(None, 6, "x"),
                                       wurzel=tmp_path, marke_summe=anders)
    assert skill is None and "Werte der Marke" in hinweise[0]
    assert stand_hindernis(s, auch_entwurf=False, wurzel=tmp_path, mandant="firma-a", marke_summe=gleich) is None


def test_fremder_skill_nennt_den_mandanten_vor_der_bildpruefung(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "fremd", mandant="firma-a", stand=FREI, bild_fuer=("firma-a",))
    s = skill_laden(ordner)
    assert nicht_nutzbar(s, mandant="firma-b", zielformat="erklaervideo", auch_entwurf=False,
                         wurzel=tmp_path) == "Skill fremd gehört einem anderen Mandanten."
