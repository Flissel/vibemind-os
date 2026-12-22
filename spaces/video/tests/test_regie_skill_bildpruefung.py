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
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from spaces.marketing.claw import video_slides
from spaces.marketing.workers import video_rendern
from spaces.marketing.workers.video_rendern import RenderFehler
from spaces.video.regie.skills import ablage, bildpruefung, grenzen, probe, stilblatt
from spaces.video.regie.skills.auftrag import Auftrag
from spaces.video.regie.skills.bildpruefung import (BEFUNDE, KONTRAST_SPIEL, MARKER, MARKER_STREIFEN, PROBE_FOLIEN,
                                                    PROBE_LAYOUTS, PRUEF_VERSION, RAHMEN_ANTEIL_MAX, RAHMEN_AUSWAHL,
                                                    RAHMEN_BEREICHE,
                                                    RAHMEN_EIGENSCHAFTEN, RAHMEN_KANAL_TOLERANZ, RAHMEN_SPIEL_PX,
                                                    SKILL_STIL_ATTRIBUT, SKILL_STIL_ID, STILBLATT_ATTRIBUT,
                                                    UEBERLAUF_SPIEL_PX,
                                                    bereich_gleich, bild_freigabe, bild_stand, ergebnis_ordner,
                                                    ist_gesetzt, marke_summe, pruefskript, pruefstand,
                                                    werkbank_summe)
from spaces.video.regie.skills.freigabe import freigabe_stand
from spaces.video.regie.skills.huelle import marke_mit_skill, stil_lader, szene_html
from spaces.video.regie.skills.probe import (PROBE_DAUER_S, PROBE_ERKLAER, STANDBILD_BEI_S, probe_folien, probe_html,
                                             probe_inhalt, probe_szene)
from spaces.video.regie.skills.skill import GEPRUEFTE_DATEIEN, MUSTER_SKILL, Skill, skill_laden
from spaces.video.regie.skills.stilblatt import ERLAUBTE_KLASSEN, KONTRAST_MIN
from spaces.video.regie.skills.zuordnung import (Zuordnung, ZuordnungFehler, aussehen_waehlen, freigegebene_skills,
                                                 nicht_nutzbar, stand_hindernis, zuordnen)
from spaces.video.tests.regie_skill_hilfe import (HF_ATTRIBUTE, MAGENTA, RendererAttrappe, bestandene_folien,
                                                  bild_bestanden, freigabe_eintragen, skill_kopieren, skill_stil,
                                                  wie_hyperframes)

FREI = "freigegeben"
VORLAGEN = list(grenzen.VORLAGEN)
FOLIEN = list(PROBE_FOLIEN)
# (vorlage, layout, Schluessel) je Probe-Folie, in der Reihenfolge der Probe (die vollen zuletzt)
_PAARE = [(v, n, f) for f, (v, n, _) in bildpruefung.PROBE_FOLIEN_ART.items()]
_PNGS = sorted(f"{f}.png" for f in FOLIEN)
_SKRIPT_INNEN = slice(len("<script>"), -len("</script>"))
_SCHLUESSEL = ["skill", "mandant", "version", "pruefsumme", "womit", "bestanden", "folien", "fehler", "hinweise",
               "vorbestehend"]
# Version 6 (Fix-Runde 6) hat "ersatzwerte" angefuegt und in "skript_lief" den Render "nur_marke" (Render A);
# Version 8 "sichtbarkeit" und in "skript_lief" die Messbilder
_FOLIE = ["bild", "ueberlauf", "ausserhalb", "verdeckt", "kontrast", "rahmen", "rahmen_gleich", "skript_lief",
          "sichtbarkeit", "ersatzwerte"]
_LIEF = ["mit", "ohne", "nur_marke", "kenn", "grund", "kenn_ohne", "grund_ohne"]
_MESS_JA = {"kenn": True, "grund": True, "kenn_ohne": None, "grund_ohne": None}      # mit Stilblatt, nichts auffaellig
_MESS_NEIN = {"kenn": None, "grund": None, "kenn_ohne": None, "grund_ohne": None}    # ohne Stilblatt
_SICHT = {"felder": 1, "kleinster_mit": 1.0, "kleinster_ohne": None, "auffaellig": [], "verdeckt": []}
_ERSATZ = ["mit_ersatz", "nur_marke", "bild_gleich"]
_KEINER = {"ueberlauf": False, "ausserhalb": False, "verdeckt": False, "kontrast": False}
# Werte einer Marke, bei denen der Muster-Skill keine Ersatzwerte setzt (alle vier gueltig): kein Render A
_VOLL = {"akzent": "#123456", "schrift_anzeige": "playfair", "schrift_text": "dm-sans", "grund_art": "hell"}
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


def _gut(f: str) -> dict:
    """Eine bestandene Folie mit Stilblatt fuer allgemein (Version 8): fuenf Renders, B und A ohne Befund, das eine
    Textfeld der Attrappe ganz sichtbar."""
    return {"bild": f"{f}.png", "ueberlauf": False, "ausserhalb": False, "verdeckt": False, "kontrast": False,
            "rahmen": False, "rahmen_gleich": True,
            "skript_lief": {"mit": True, "ohne": True, "nur_marke": True, **_MESS_JA}, "sichtbarkeit": dict(_SICHT),
            "ersatzwerte": {"mit_ersatz": dict(_KEINER), "nur_marke": dict(_KEINER), "bild_gleich": None}}


def _summe(daten: bytes) -> str:
    return hashlib.sha256(daten).hexdigest()


_WERKBANK_ORDNER = Path(video_slides.__file__).resolve().parent.parent / "video_werkbank" / "vorlagen"
_HUELLE = Path(bildpruefung.__file__).resolve().parent / "huelle.py"
_SKILLS = Path(bildpruefung.__file__).resolve().parent
_PRUEF_CODE = {"stilblatt.py": _SKILLS / "stilblatt.py", "selektoren.py": _SKILLS / "selektoren.py",
               "probe.py": _SKILLS / "probe.py", "bildpruefung.py": _SKILLS / "bildpruefung.py"}


def _werkbank(vorlagen: Path = _WERKBANK_ORDNER, slides: Path = Path(video_slides.__file__),
              huelle: Path = _HUELLE) -> str:
    """Die erwartete womit.werkbank, hier unabhaengig nachgerechnet: je Datei Name, Laenge und Bytes (CRLF als LF)."""
    dateien = sorted((f"vorlagen/{p.relative_to(vorlagen).as_posix()}", p) for p in vorlagen.rglob("*") if p.is_file())
    roh = b""
    for name, pfad in [*dateien, ("video_slides.py", slides), ("huelle.py", huelle)]:
        daten = pfad.read_bytes().replace(b"\r\n", b"\n")
        roh += f"{name}\n{len(daten)}\n".encode("utf-8") + daten + b"\n"
    return _summe(roh)


def _skript(code: dict[str, Path] | None = None) -> str:
    """Die erwartete womit.skript, hier unabhaengig nachgerechnet: das Pruefskript, dann stilblatt.py, selektoren.py,
    probe.py und bildpruefung.py, je Name, Laenge und Bytes (CRLF als LF), wie womit.werkbank (Entscheidungen M und
    Runde 5)."""
    roh = b""
    for name, daten in [("pruefskript", pruefskript().encode("utf-8")),
                        *((n, p.read_bytes().replace(b"\r\n", b"\n")) for n, p in (code or _PRUEF_CODE).items())]:
        roh += f"{name}\n{len(daten)}\n".encode("utf-8") + daten + b"\n"
    return _summe(roh)


def _womit(s: Skill, marke: dict | None = None) -> dict:
    wirksam = json.dumps(marke_mit_skill(marke or {}, s), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return {"skript": _skript(), "inhalt": _summe(probe.PROBE_INHALT.read_bytes()),
            "werkbank": _werkbank(), "marke": _summe(wirksam.encode("utf-8")),
            "kodierung": "crf0-444"}       # die Probe rendert verlustfrei (probe.PROBE_KODIERUNG, Abnahme Lauf 2)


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
    assert PRUEF_VERSION == 8
    assert PROBE_LAYOUTS == (0, 1, 2) and len(FOLIEN) == 29 == len(set(FOLIEN))
    assert FOLIEN == [f for _, _, f in _PAARE] and bildpruefung.folie_schluessel("agenda", 1) == "agenda-v1"
    assert FOLIEN[:27] == [f"{v}-v{n}" for v in VORLAGEN for n in PROBE_LAYOUTS]
    assert FOLIEN[27:] == ["code-voll-v1", "agenda-voll-v1"] and bildpruefung.PROBE_VOLL == (("code", 1), ("agenda", 1))
    assert (bildpruefung.FOLIE_ATTRIBUT, bildpruefung.MESSBILD_ATTRIBUT) == ("data-probe-folie", "data-probe-messbild")
    assert bildpruefung.MESSBILDER == ("kenn", "grund")
    assert MARKER == {"ueberlauf": (12, 12), "ausserhalb": (36, 12), "verdeckt": (60, 12), "kontrast": (84, 12),
                      "rahmen": (108, 12), "lief": (132, 12)}
    assert BEFUNDE == ("ueberlauf", "ausserhalb", "verdeckt", "kontrast", "rahmen")
    assert MARKER_STREIFEN == (0, 0, 144, 24)
    assert bildpruefung.BILD_OHNE_STREIFEN == ((144, 0, 1776, 24), (0, 24, 1920, 1056))
    assert (RAHMEN_KANAL_TOLERANZ, RAHMEN_ANTEIL_MAX) == (8, 0.001)
    assert (UEBERLAUF_SPIEL_PX, KONTRAST_SPIEL, RAHMEN_SPIEL_PX) == (2, 0.05, 0.5)
    assert (SKILL_STIL_ID, STILBLATT_ATTRIBUT) == ("probe-skill", "data-probe-stilblatt")
    assert SKILL_STIL_ATTRIBUT == "data-skill-stil"
    assert "probe-marker" not in ERLAUBTE_KLASSEN
    assert RAHMEN_AUSWAHL == (".kopfzeile", ".schild", ".stufen", ".leuchtlinie", ".fortschritt", ".figur",
                              ".figurname", ".blende")
    assert set(RAHMEN_EIGENSCHAFTEN) == {
        "display", "visibility", "opacity", "color", "backgroundColor", "backgroundImage", "borderRadius",
        "fontFamily", "fontSize", "fontWeight", "transform", "boxShadow", "filter",
        *(f"border{s}{a}" for s in ("Top", "Right", "Bottom", "Left") for a in ("Color", "Width", "Style"))}


_FALSCHE_NAMEN = ("..", "../x", "a/b", "a\\b", "", "Gross", "x" * 42, "märke", "firma-а", " firma-a", None, 3)


def test_ergebnis_ordner_nur_fuer_gueltige_namen(tmp_path: Path) -> None:
    assert ergebnis_ordner(tmp_path, "bild-kopie", "firma-a") == tmp_path / "bildpruefung" / "bild-kopie" / "firma-a"
    assert ergebnis_ordner(tmp_path, "bild-kopie", ALLG) == tmp_path / "bildpruefung" / "bild-kopie" / ALLG
    for falsch in _FALSCHE_NAMEN:
        with pytest.raises(ValueError):
            ergebnis_ordner(tmp_path, falsch, ALLG)                            # type: ignore[arg-type]
        with pytest.raises(ValueError):
            ergebnis_ordner(tmp_path, "bild-kopie", falsch)                    # type: ignore[arg-type]
    for falsch in ("1marke", "0", "_a", "-a"):                    # eine Marke beginnt mit einem Buchstaben
        with pytest.raises(ValueError):
            ergebnis_ordner(tmp_path, "bild-kopie", falsch)
    # die laengste Marke (41 Zeichen) ist genau ein Ordner unter bildpruefung/<name>/, ohne Punkt und Trenner
    lang = "m" + "x" * 40
    ziel = ergebnis_ordner(tmp_path, "bild-kopie", lang)
    assert ziel == tmp_path / "bildpruefung" / "bild-kopie" / lang and ziel.parent.parent.parent == tmp_path
    assert not {".", "/", "\\", ":"} & set(lang)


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
    assert set(RAHMEN_BEREICHE) == set(PROBE_LAYOUTS)
    mx, my, mb, mh = MARKER_STREIFEN
    for layout, bereiche in RAHMEN_BEREICHE.items():
        assert bereiche and len(set(bereiche)) == len(bereiche), layout
        for x, y, b, h in bereiche:
            assert all(isinstance(z, int) and not isinstance(z, bool) for z in (x, y, b, h))
            assert b > 0 and h > 0 and 0 <= x and x + b <= 1920 and 0 <= y and y + h <= 1080
            assert x >= mx + mb or x + b <= mx or y >= my + mh or y + h <= my, (x, y, b, h)
    assert len(MARKER) == 6
    for name, (x, y) in MARKER.items():
        assert mx <= x - 12 and x + 12 <= mx + mb and my <= y - 12 and y + 12 <= my + mh, name


def _schneidet(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def _liegt_in(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    return b[0] <= a[0] and a[0] + a[2] <= b[0] + b[2] and b[1] <= a[1] and a[1] + a[3] <= b[1] + b[3]


# Kaesten (x, y, breite, hoehe) aus stil.css und erklaer.css; der Erklaer-Rahmen legt .schritt auf y 120-1010
_SCHRITT = (0, 120, 1920, 890)
_DEKO = {1: (56, 148, 1808, 834),        # .erklaer .v1 .deko { inset: 28px 56px } im Schritt, Linie 2px innen
         2: (0, 120, 320, 890)}          # .erklaer .v2 .deko { width: 320px }, top 0, bottom 0
_NUMMER = (72, 750, 400, 200)            # .v2 .deko .nummer: left 72px, bottom 60px, 200px hoch (line-height 1)
_SCHILD = {0: (160, 104, 90, 36), 1: (160, 104, 90, 36), 2: (420, 104, 90, 36)}   # die Pille, mindestens so gross


@pytest.mark.parametrize("layout", PROBE_LAYOUTS)
def test_rahmen_bereiche_je_layout_ohne_deko_und_nummer(layout: int) -> None:
    """Keine Flaeche enthaelt Pixel von .deko oder .nummer (beides darf ein Stilblatt gestalten); im Schritt liegt
    nur die Flaeche im Schild der Stufe (z-index 6, deckender Grund ueber dem Inhalt)."""
    im_schritt = [b for b in RAHMEN_BEREICHE[layout] if _schneidet(b, _SCHRITT)]
    assert len(im_schritt) == 1 and _liegt_in(im_schritt[0], _SCHILD[layout])
    kaesten = {0: (), 1: (_DEKO[1],), 2: (_DEKO[2], _NUMMER)}[layout]           # v0 hat keine .deko
    for bereich in RAHMEN_BEREICHE[layout]:
        for kasten in kaesten:
            assert not _schneidet(bereich, kasten), (layout, bereich, kasten)


def test_schild_in_v2_rechts_der_akzentflaeche() -> None:
    schild = {n: [b for b in RAHMEN_BEREICHE[n] if _schneidet(b, _SCHRITT)][0] for n in PROBE_LAYOUTS}
    assert schild[0] == schild[1] and schild[2][0] - schild[0][0] == 420 - 160        # .erklaer.layout-v2 .schild
    assert schild[2][1:] == schild[0][1:]


def test_rahmen_bereiche_quellen_stimmen() -> None:
    """Die Zahlen hinter den Flaechen stehen so in stil.css und erklaer.css der Werkbank."""
    stil = (video_slides._ORDNER / "stil.css").read_text(encoding="utf-8")
    erklaer = (video_slides._ORDNER / "erklaer.css").read_text(encoding="utf-8")
    for teil in (".erklaer .schritt { top: 120px; bottom: 70px; }", ".erklaer .v1 .deko { inset: 28px 56px; }",
                 ".erklaer .v2 .deko { width: 320px; }", ".erklaer.layout-v2 .schild { left: 420px; }",
                 ".erklaer .v2 .deko .nummer { bottom: 60px; }", "left: 160px; top: 104px; z-index: 6;",
                 "padding: 6px 22px;", "font-size: 24px;", "bottom: 64px; height: 3px;",
                 "left: 56px; top: 34px; right: 56px; height: 44px;"):
        assert teil in erklaer, teil
    for teil in (".v1 .deko { position: absolute; inset: 56px; border: 2px solid var(--linie); }",
                 ".v2 .deko { position: absolute; left: 0; top: 0; bottom: 0; width: 440px;",
                 ".v2 .deko .nummer { position: absolute; left: 72px;", "font-size: 200px; line-height: 1;",
                 ".fortschritt { position: absolute; left: 0; right: 0; bottom: 0; height: 6px;"):
        assert teil in stil, teil


_NICHT_SICHTBAR = ("Die Bildpruefung sieht nicht, was ein Element ausserhalb seines Kastens malt oder wie es Gemaltes "
                   "veraendert: box-shadow, outline, text-shadow, filter, backdrop-filter, clip-path, mask, "
                   "mix-blend-mode, -webkit-text-fill-color, -webkit-text-stroke, text-indent, Pseudo-Elemente. "
                   "Eine neue Eigenschaft braucht zuerst eine Bildpruefung, die ihre Wirkung sieht. Keine erlaubte "
                   "Eigenschaft bewegt Text in Ruhe; in der Zeit erscheint Text hoechstens frueher als in der "
                   "Werkbank, nie spaeter, bewegt sich hoechstens 0,4 s und wartet unsichtbar, denn jede Einblendung "
                   "haelt bis zu ihrem Takt einen Anfang mit opacity 0. Eine Eigenschaft, die mehr tut, braucht "
                   "zuerst eine Probe, die die Ebenen echter Seiten zeigt (Karte, Logo, Figur, Bilder), und ein "
                   "Messskript, das die Zeit sieht.")
_BEWEGT_NICHT = ("Keine erlaubte Eigenschaft bewegt Text in Ruhe; in der Zeit erscheint Text hoechstens frueher als "
                 "in der Werkbank, nie spaeter, bewegt sich hoechstens 0,4 s (jede Regel, die eine Einblendung "
                 "skill-… nennt, setzt ihre Dauer selbst, Regel Q der Textpruefung; sonst gaelte die laengere einer "
                 "Regel der Werkbank) und wartet unsichtbar, denn jede Einblendung haelt bis zu ihrem Takt einen "
                 "Anfang mit opacity 0. Eine Eigenschaft, die mehr tut, "
                 "braucht zuerst eine Probe, die die Ebenen echter Seiten zeigt (Karte, Logo, Figur, Bilder), und ein "
                 "Messskript, das die Zeit sieht.")


def test_eigenschaften_der_textpruefung_sind_festgeschrieben() -> None:
    # seit Fix-Runde 4 ohne text-align, justify-content, align-items (Entscheidung K)
    erwartet = {"border-style", "border-radius", "font-style",
                "animation", "animation-name", "animation-duration", "animation-delay", "animation-timing-function",
                "animation-fill-mode", "text-decoration",
                # Farben, Name fuer Name (nicht aus dem Modul, damit eine neue Farb-Eigenschaft hier auffaellt)
                "color", "background", "background-color", "border-color", "text-decoration-color",
                "border-top-color", "border-right-color", "border-bottom-color", "border-left-color"}
    assert set(stilblatt._EIGENSCHAFTEN) == erwartet, _NICHT_SICHTBAR
    assert len(stilblatt._EIGENSCHAFTEN) == len(set(stilblatt._EIGENSCHAFTEN)), _NICHT_SICHTBAR
    for name in ("box-shadow", "outline", "text-shadow", "filter", "backdrop-filter", "clip-path", "mask",
                 "mix-blend-mode", "-webkit-text-fill-color", "-webkit-text-stroke", "text-indent",
                 "text-align", "justify-content", "align-items"):
        assert name not in stilblatt._EIGENSCHAFTEN, _NICHT_SICHTBAR
    doku = " ".join((bildpruefung.__doc__ or "").split())
    assert "box-shadow, outline, text-shadow, filter, backdrop-filter, clip-path, mask" in doku
    assert _BEWEGT_NICHT in doku, _NICHT_SICHTBAR


# --- womit: woran das Ergebnis gemessen wurde -------------------------------------------------


def test_pruefstand_und_summen(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    erwartet = _womit(s)
    assert pruefstand() == {k: erwartet[k] for k in ("skript", "inhalt", "werkbank")}
    assert werkbank_summe() == erwartet["werkbank"]
    namen = [n for n, _ in bildpruefung.werkbank_dateien()]
    assert namen[-2:] == ["video_slides.py", "huelle.py"] and "vorlagen/rahmen.html" in namen
    assert "vorlagen/stil.css" in namen and namen[:-2] == sorted(namen[:-2])
    assert list(bildpruefung.PRUEF_CODE) == ["stilblatt.py", "selektoren.py", "probe.py", "bildpruefung.py"]
    assert {n: Path(p).resolve() for n, p in bildpruefung.PRUEF_CODE.items()} == _PRUEF_CODE
    assert bildpruefung.skript_summe() == erwartet["skript"] != _summe(pruefskript().encode("utf-8"))
    assert marke_summe(None, s) == marke_summe({}, s) == erwartet["marke"]
    marke = {"akzent": "#123456", "logo": "ä"}
    kanonisch = json.dumps(marke_mit_skill(marke, s), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    assert marke_summe(marke, s) == _summe(kanonisch.encode("utf-8")) != marke_summe(None, s)
    assert marke_summe({"akzent": "kaputt"}, s) == marke_summe(None, s)       # ungueltige Werte: Ersatz des Skills


def test_womit_im_ergebnis(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    marke = {"akzent": "#123456", "logo": "x"}
    ergebnis = probe_folien(s, renderer=RendererAttrappe(), mandant="firma-a", marke=marke)
    assert list(ergebnis) == _SCHLUESSEL
    assert ergebnis["womit"] == _womit(s, marke) and list(ergebnis["womit"]) == ["skript", "inhalt", "werkbank",
                                                                                 "marke", "kodierung"]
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
    return szene_html(probe_szene(0), plan, marke, "ton.wav", PROBE_DAUER_S, s, erklaer=dict(PROBE_ERKLAER))


_KODIERT = re.compile(rf' {SKILL_STIL_ATTRIBUT}="([^"]*)" ')


@pytest.mark.parametrize("vorlage", VORLAGEN)
def test_probe_html_und_echtes_video_gehen_denselben_weg(vorlage: str) -> None:
    """Probe und echtes Video (``szene_html``): dasselbe Datenattribut, dasselbe Lade-Skript; die Probe setzt nur
    ``STILBLATT_ATTRIBUT`` und danach das Pruefskript."""
    s = skill_laden(MUSTER_SKILL)
    marke = {"akzent": "#123456"}
    html = probe_html(vorlage, s, marke)
    einzeln = _einzeln(vorlage, s, marke)
    assert _KODIERT.findall(html) == _KODIERT.findall(einzeln) and len(_KODIERT.findall(html)) == 1
    assert skill_stil(html) == skill_stil(einzeln) == f"\n/* skill: {s.name} */\n{s.stilblatt}\n"
    assert html.count(stil_lader()) == 1 == einzeln.count(stil_lader())
    assert html.index(stil_lader()) < html.index(pruefskript()) < html.index("</body>")   # Lade-Skript zuerst
    assert _STIL.findall(html) == _STIL.findall(einzeln) and len(_STIL.findall(html)) == 1
    assert "/* skill:" not in _STIL.findall(html)[0][1] and f'id="{SKILL_STIL_ID}"' not in html
    kennung = f'{bildpruefung.FOLIE_ATTRIBUT}="{vorlage}-v0" '
    assert html.count(f'<div id="szene" {kennung}{STILBLATT_ATTRIBUT}="ja" {SKILL_STIL_ATTRIBUT}="') == 1
    zurueck = html.replace(f' {kennung}{STILBLATT_ATTRIBUT}="ja"', "").replace(pruefskript() + "\n", "")
    assert zurueck == einzeln


def test_probe_html_ohne_block() -> None:
    s = skill_laden(MUSTER_SKILL)
    ohne = probe_html("titel", None, marke_mit_skill({}, s))
    assert f'<div id="szene" {bildpruefung.FOLIE_ATTRIBUT}="titel-v0" {STILBLATT_ATTRIBUT}="nein" ' in ohne
    assert f'id="{SKILL_STIL_ID}"' not in ohne and f'{bildpruefung.MESSBILD_ATTRIBUT}="' not in ohne
    assert len(_STIL.findall(ohne)) == 1 and SKILL_STIL_ATTRIBUT not in ohne and stil_lader() not in ohne
    leer = dataclasses.replace(s, stilblatt=" \n")                          # Skill ohne Stilblatt: einmal, absolut
    html = probe_html("titel", leer)
    assert f'{STILBLATT_ATTRIBUT}="nein"' in html and f'id="{SKILL_STIL_ID}"' not in html
    assert len(_STIL.findall(html)) == 1 and SKILL_STIL_ATTRIBUT not in html and stil_lader() not in html


def _attribut_weg(echt: Any) -> Any:
    def ohne_attribut(*args: Any, **kwargs: Any) -> str:
        return _KODIERT.sub(" ", echt(*args, **kwargs))
    return ohne_attribut


def _attribut_dazu(echt: Any) -> Any:
    def mit_attribut(*args: Any, **kwargs: Any) -> str:
        return echt(*args, **kwargs).replace('<div id="szene" ', f'<div id="szene" {SKILL_STIL_ATTRIBUT}="QQ==" ', 1)
    return mit_attribut


def test_ja_genau_dann_wenn_datenattribut_und_stilblatt(monkeypatch: pytest.MonkeyPatch) -> None:
    """M3: "ja" steht genau dann in der Seite, wenn das Datenattribut gesetzt ist UND der Skill ein Stilblatt hat
    (nicht nur Leerraum). Passt beides nicht zusammen, ist es ein ValueError, nie still "nein" oder "ja"."""
    s = skill_laden(MUSTER_SKILL)
    leer = dataclasses.replace(s, stilblatt=" \n")
    assert f'{STILBLATT_ATTRIBUT}="ja"' in probe_html("titel", s)
    assert f'{STILBLATT_ATTRIBUT}="nein"' in probe_html("titel", leer)
    assert f'{STILBLATT_ATTRIBUT}="nein"' in probe_html("titel", None)
    echt = probe.szene_html
    monkeypatch.setattr(probe, "szene_html", _attribut_weg(echt))       # Skill mit Stilblatt, Seite ohne Attribut
    with pytest.raises(ValueError, match="Datenattribut"):
        probe_html("titel", s)
    monkeypatch.setattr(probe, "szene_html", _attribut_dazu(echt))      # Seite mit Attribut, Skill ohne Stilblatt
    for skill in (None, leer):
        with pytest.raises(ValueError, match="Datenattribut"):
            probe_html("titel", skill)


def test_probe_ohne_datenattribut_besteht_nie(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """M3, ganze Probe: fehlt bei einem Skill mit Stilblatt das Datenattribut, rendert keine Folie mit dem Skill und
    die Probe ist nicht bestanden (die Attrappe allein haette die Folge der Renders nur verschoben)."""
    s = _kopie(tmp_path)
    monkeypatch.setattr(probe, "szene_html", _attribut_weg(probe.szene_html))
    r = RendererAttrappe()
    ergebnis = probe_folien(s, renderer=r)
    assert ergebnis["bestanden"] is False and ergebnis["folien"] == {}
    assert len(ergebnis["fehler"]) == len(FOLIEN) and all("Datenattribut" in f for f in ergebnis["fehler"])
    assert r.aufrufe == []


# --- HyperFrames schreibt die <style>-Bloecke im Kopf um (Befund der Abnahme) -------------------------------------


@pytest.mark.parametrize("layout", PROBE_LAYOUTS)
@pytest.mark.parametrize("vorlage", VORLAGEN)
def test_umschreiben_durch_hyperframes_laesst_attribut_und_skripte_stehen(vorlage: str, layout: int) -> None:
    s = skill_laden(MUSTER_SKILL)
    html = probe_html(vorlage, s, None, layout)
    neu = wie_hyperframes(html)
    kopf = neu[:neu.index("</head>")]
    bloecke = _STIL.findall(kopf)
    assert len(bloecke) == 1 + len(HF_ATTRIBUTE) and all(f"<style {a}>" in kopf for a in HF_ATTRIBUTE)
    assert "id=" not in "".join(attr for attr, _ in bloecke)                 # keine id ueberlebt
    assert neu != html
    # Datenattribut, Lade-Skript und Pruefskript sind danach unveraendert da, in derselben Reihenfolge
    assert _KODIERT.findall(neu) == _KODIERT.findall(html) and skill_stil(neu) == skill_stil(html)
    assert neu.count(stil_lader()) == 1 and neu.count(pruefskript()) == 1
    assert neu.index(stil_lader()) < neu.index(pruefskript()) < neu.index("</body>")
    assert neu[neu.index("</head>"):] == html[html.index("</head>"):]
    # Den Block mit der id gibt es in keiner der beiden Seiten als Text: er entsteht erst zur Laufzeit
    assert f'id="{SKILL_STIL_ID}"' not in html and f'id="{SKILL_STIL_ID}"' not in neu


def test_pruefskript_sucht_den_block_nur_ueber_die_id_des_lade_skripts() -> None:
    innen = _innen()
    lader = stil_lader()
    # das Lade-Skript setzt genau diese id an das Stilelement, das es ans Ende des Kopfs haengt
    assert f'var ID = "{SKILL_STIL_ID}";' in lader and "stil.id = ID;" in lader
    assert "document.head.appendChild(stil);" in lader
    # das Pruefskript sucht ihn nur ueber diese id: kein Suchen nach Inhalt oder Art, kein Abschalten anderer Bloecke
    assert innen.count("getElementById(SKILL_STIL_ID)") == 1
    for verboten in ("styleSheets", "getElementsByTagName", 'querySelectorAll("style', "querySelector(\"style",
                     "/* skill:", "textContent.indexOf", "innerHTML", "SKILL_STIL_ATTRIBUT", "data-skill-stil"):
        assert verboten not in innen, verboten
    assert set(re.findall(r"(\w+)\.disabled", innen)) == {"block"}
    # zusatz: der Stil der Messbilder, den das Skript selbst anlegt (nur mit MESSBILD_ATTRIBUT), nie gelesen
    assert re.findall(r"(\w+)\.textContent", innen) == ["zusatz", "vorlaeufig"]
    assert "<style" not in innen


def test_pruefskript_verlangt_genau_einen_block() -> None:
    """I1 (c): im Fall "ja" genau ein Element mit der id des Lade-Skripts (gezaehlt ueber die id, nie ueber den
    Inhalt); zwei Bloecke werfen, dann fehlt "lief" (ein zweiter Block bliebe beim Abschalten aktiv)."""
    innen = _innen()
    ja = innen[innen.index('if (art === "ja") {'):innen.index('} else if (art === "nein") {')]
    zaehlen = 'document.querySelectorAll("#" + SKILL_STIL_ID).length !== 1'
    assert zaehlen in ja
    stelle = ja.index(zaehlen)
    assert "throw new Error(" in ja[stelle:stelle + 160]
    assert ja.index(zaehlen) < ja.index("block = gefunden;")
    assert innen.count("querySelectorAll(") == 2                     # dazu nur die feste Liste unter .wurzel


# --- Probe mit und ohne Stilblatt -------------------------------------------------------------


def _erwartete_aufrufe(s: Skill, ohne: bool = True, marke: bool = True, mandant: str = ALLG) -> list[tuple]:
    """Die Aufrufe der Attrappe je Folie: der Render mit Skill, mit ``ohne`` der Vergleich ohne Stilblatt (B), mit
    ``marke`` Render A (die Marke allein), mit ``ohne`` zuletzt Kennbild und Grundbild (nur Markerleiste und ganzes
    Bild; ohne Befund der Sichtbarkeit keine Messbilder ohne Stilblatt). Das ganze Bild ohne die Markerleiste lesen
    mit Stilblatt alle normalen Renders, ohne Stilblatt nur, wenn Ersatzwerte wirken (``marke``); ohne Stilblatt ist der
    Render mit Skill selbst B."""
    ganz = list(bildpruefung.BILD_OHNE_STREIFEN)

    def gelesen(f: str, art: str, flaechen: list) -> list[tuple]:
        return [("bereich", f, art, STANDBILD_BEI_S, b) for b in (MARKER_STREIFEN, *flaechen)]

    aufrufe: list[tuple] = []
    for _, n, f in _PAARE:
        aufrufe += [("rendern", f, "mit"), ("standbild", f, "mit", STANDBILD_BEI_S, _ziel(s, mandant) / f"{f}.png"),
                    *gelesen(f, "mit", [*RAHMEN_BEREICHE[n], *(ganz if ohne or marke else [])])]
        if ohne:
            aufrufe += [("rendern", f, "ohne"), *gelesen(f, "ohne", [*RAHMEN_BEREICHE[n], *ganz])]
        if marke:
            aufrufe += [("rendern", f, "marke"), *gelesen(f, "marke", [*RAHMEN_BEREICHE[n], *ganz])]
        if ohne:
            for art in bildpruefung.MESSBILDER:
                aufrufe += [("rendern", f, art), *gelesen(f, art, ganz)]
    return aufrufe


def test_hilfe_schreibt_dieselbe_form_wie_die_probe() -> None:
    assert bestandene_folien() == {f: _gut(f) for f in FOLIEN}


def _bestanden(s: Skill, folien: dict | None = None, **rest: Any) -> dict:
    return {"skill": s.name, "mandant": ALLG, "version": PRUEF_VERSION, "pruefsumme": s.pruefsumme,
            "womit": _womit(s), "bestanden": True, "folien": folien or {f: _gut(f) for f in FOLIEN}, "fehler": [],
            "hinweise": [],
            "vorbestehend": [], **rest}


def test_probe_rendert_mit_und_ohne(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    r = RendererAttrappe()
    ergebnis = probe_folien(s, renderer=r)
    # fuer allgemein wirken Ersatzwerte immer: C, B, A, Kennbild, Grundbild (vor Pruef-Version 8: 81 = 3 * 27)
    assert len([a for a in r.aufrufe if a[0] == "rendern"]) == 5 * len(FOLIEN) == 145
    assert r.aufrufe == _erwartete_aufrufe(s)
    assert ergebnis == _bestanden(s)
    assert json.loads(_ergebnis_datei(s).read_text(encoding="utf-8")) == ergebnis
    assert sorted(p.name for p in _ziel(s).iterdir()) == sorted([*_PNGS, "ergebnis.json"])   # ohne Skill kein Bild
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
    probe_folien(s, renderer=r, mandant="firma-a", marke=marke)
    for v, n, f in _PAARE:
        voll = bildpruefung.PROBE_FOLIEN_ART[f][2]
        mit, ohne = r.bauordner[(f, "mit")], r.bauordner[(f, "ohne")]
        assert mit["html"] == probe_html(v, s, marke, n, voll=voll)
        assert ohne["html"] == probe_html(v, None, marke_mit_skill(marke, s), n, voll=voll)
        for art in bildpruefung.MESSBILDER:                     # die Messbilder: dieselbe Seite mit dem Skill
            assert r.bauordner[(f, art)]["html"] == probe_html(v, s, marke, n, voll=voll, messbild=art)
            assert r.bauordner[(f, art)]["schriften"] == mit["schriften"]
        assert f'{STILBLATT_ATTRIBUT}="ja"' in mit["html"] and f'{STILBLATT_ATTRIBUT}="nein"' in ohne["html"]
        assert ohne["schriften"] == mit["schriften"] and mit["ordner"] != ohne["ordner"]
        assert not mit["ordner"].exists() and not ohne["ordner"].exists()


def test_ergebnis_json_form(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    befunde = {("code-v1", "mit"): {"kontrast"}, ("code-v1", "ohne"): {"kontrast"}, ("code-v1", "marke"): {"kontrast"}}
    ergebnis = probe_folien(s, renderer=RendererAttrappe(befunde=befunde))
    roh = _ergebnis_datei(s).read_bytes()
    assert roh == (json.dumps(ergebnis, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    daten = json.loads(roh)
    assert list(daten) == _SCHLUESSEL and list(daten["womit"]) == ["skript", "inhalt", "werkbank", "marke",
                                                                              "kodierung"]
    assert list(daten["folien"]) == FOLIEN
    assert all(list(f) == _FOLIE for f in daten["folien"].values())
    assert all(list(f["skript_lief"]) == _LIEF for f in daten["folien"].values())
    assert all(list(f["ersatzwerte"]) == _ERSATZ and list(f["ersatzwerte"]["mit_ersatz"]) == list(_KEINER)
               and list(f["ersatzwerte"]["nur_marke"]) == list(_KEINER) for f in daten["folien"].values())
    assert daten["vorbestehend"] == [{"folie": "code-v1", "befund": "kontrast"}]
    assert b"\r" not in roh and str(tmp_path).encode("utf-8") not in roh
    assert str(tmp_path.as_posix()).encode("utf-8") not in roh
    assert os.environ.get("COMPUTERNAME", "\0").encode() not in roh
    probe_folien(s, renderer=RendererAttrappe(befunde=befunde))
    assert _ergebnis_datei(s).read_bytes() == roh


def test_ohne_stilblatt_nur_einmal(tmp_path: Path) -> None:
    """Ohne Stilblatt und ohne Ersatzwerte (eine Marke mit allen vier gueltigen Werten): ein Render je Folie, nur der
    Ueberlauf zaehlt. Fuer allgemein wirken die Ersatzwerte immer; das pruefen die Tests der Fix-Runde 6."""
    ordner = skill_kopieren(tmp_path / "ablage", "ohne-blatt", bild=False)
    (ordner / "stilblatt.css").write_text("  \n", encoding="utf-8")
    s = skill_laden(ordner)
    befunde = {("titel-v1", "mit"): {"ausserhalb", "verdeckt", "kontrast", "rahmen"}}
    r = RendererAttrappe(befunde=befunde, rahmen_anders={"zahl"})
    ergebnis = probe_folien(s, renderer=r, mandant="firma-a", marke=_VOLL)
    assert len([a for a in r.aufrufe if a[0] == "rendern"]) == len(FOLIEN)
    assert r.aufrufe == _erwartete_aufrufe(s, ohne=False, marke=False, mandant="firma-a")
    assert ergebnis["fehler"] == [] and ergebnis["hinweise"] == [] and ergebnis["bestanden"] is True
    assert ergebnis["vorbestehend"] == []
    assert ergebnis["folien"]["titel-v1"] == {**_gut("titel-v1"), "ausserhalb": True, "verdeckt": True,
                                              "kontrast": True, "rahmen": True, "rahmen_gleich": None,
                                              "skript_lief": {"mit": True, "ohne": None, "nur_marke": None,
                                                              **_MESS_NEIN},
                                              "sichtbarkeit": None, "ersatzwerte": None}
    assert all(f["rahmen_gleich"] is None and f["sichtbarkeit"] is None
               and f["skript_lief"] == {"mit": True, "ohne": None, "nur_marke": None, **_MESS_NEIN}
               for f in ergebnis["folien"].values())


def test_ohne_stilblatt_zaehlt_der_ueberlauf(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path / "ablage", "ohne-blatt", bild=False)
    (ordner / "stilblatt.css").write_text("", encoding="utf-8")
    s = skill_laden(ordner)
    ergebnis = probe_folien(s, renderer=RendererAttrappe({"agenda-v2": MAGENTA}), mandant="firma-a", marke=_VOLL)
    assert ergebnis["fehler"] == ["Probe-Folie agenda-v2: Text läuft über."] and ergebnis["bestanden"] is False
    # fuer allgemein wirken die Ersatzwerte: derselbe Ueberlauf, den Render A nicht zeigt, kommt von ihnen
    ergebnis = probe_folien(s, renderer=RendererAttrappe({"agenda-v2": MAGENTA}))
    assert ergebnis["fehler"] == ["Probe-Folie agenda-v2: Die Ersatzwerte des Skills führen zu: Überlauf."]


# --- das Pruefskript lief nicht ---------------------------------------------------------------


@pytest.mark.parametrize("arten", [("mit",), ("ohne",), ("mit", "ohne"), ("kenn",), ("grund",)],
                         ids=["mit", "ohne", "beide", "kennbild", "grundbild"])
def test_skript_lief_nicht(tmp_path: Path, arten: tuple[str, ...]) -> None:
    s = _kopie(tmp_path)
    befunde = {("zitat-v1", "mit"): {"ueberlauf", "verdeckt"}, ("zitat-v1", "ohne"): {"kontrast"}}
    r = RendererAttrappe(befunde=befunde, ohne_lauf={("zitat-v1", art) for art in arten}, rahmen_anders={"zitat-v1"})
    ergebnis = probe_folien(s, renderer=r)
    assert ergebnis["fehler"] == ["Probe-Folie zitat-v1: Das Prüfskript lief nicht."]
    assert ergebnis["hinweise"] == [] and ergebnis["vorbestehend"] == [] and ergebnis["bestanden"] is False
    assert ergebnis["folien"]["zitat-v1"] == {"bild": "zitat-v1.png", "ueberlauf": None, "ausserhalb": None,
                                              "verdeckt": None, "kontrast": None, "rahmen": None,
                                              "rahmen_gleich": None,
                                              "skript_lief": {"mit": "mit" not in arten, "ohne": "ohne" not in arten,
                                                              "nur_marke": True, "kenn": "kenn" not in arten,
                                                              "grund": "grund" not in arten, "kenn_ohne": None,
                                                              "grund_ohne": None},
                                              "sichtbarkeit": None, "ersatzwerte": None}
    assert all(ergebnis["folien"][f] == _gut(f) for f in FOLIEN if f != "zitat-v1")
    assert bild_freigabe(s) == _NB + "Probe-Folie zitat-v1: Das Prüfskript lief nicht."


def test_skript_lief_nicht_ohne_stilblatt(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path / "ablage", "ohne-blatt", bild=False)
    (ordner / "stilblatt.css").write_text("", encoding="utf-8")
    ergebnis = probe_folien(skill_laden(ordner), renderer=RendererAttrappe(ohne_lauf={("code-v0", "mit")}))
    assert ergebnis["fehler"] == ["Probe-Folie code-v0: Das Prüfskript lief nicht."]
    assert ergebnis["bestanden"] is False
    assert ergebnis["folien"]["code-v0"]["skript_lief"] == {"mit": False, "ohne": None, "nur_marke": True,
                                                            **_MESS_NEIN}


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


_V = "vergleich-v2"


@pytest.mark.parametrize("befund", BEFUNDE)
def test_befund_im_render_mit_skill_ist_fehler(tmp_path: Path, befund: str) -> None:
    s = _kopie(tmp_path)
    ergebnis = probe_folien(s, renderer=RendererAttrappe(befunde={(_V, "mit"): {befund}}))
    assert ergebnis["fehler"] == [_satz(befund, _V)]
    assert ergebnis["hinweise"] == [] and ergebnis["vorbestehend"] == [] and ergebnis["bestanden"] is False
    assert ergebnis["folien"][_V] == {**_gut(_V), befund: True}


@pytest.mark.parametrize("befund", ["ueberlauf", "ausserhalb", "verdeckt", "kontrast"])
def test_befund_auch_im_vergleichsrender_bleibt_fehler(tmp_path: Path, befund: str) -> None:
    """Das Skript vergleicht jedes Element mit sich selbst; ein Befund im Vergleichsrender verdeckt nichts mehr.
    Vorbestehend ist er nur, weil auch Render A (die Marke allein) ihn zeigt, mit gleichem Bild."""
    beide = {(_V, "mit"): {befund}, (_V, "ohne"): {befund}, (_V, "marke"): {befund}}
    ergebnis = probe_folien(_kopie(tmp_path), renderer=RendererAttrappe(befunde=beide))
    assert ergebnis["fehler"] == [_satz(befund, _V)] and ergebnis["bestanden"] is False
    assert ergebnis["hinweise"] == [_vorbestehend(_V, befund)]
    assert ergebnis["vorbestehend"] == [{"folie": _V, "befund": befund}]


@pytest.mark.parametrize("befund", ["ueberlauf", "ausserhalb", "verdeckt", "kontrast"])
def test_befund_nur_im_vergleichsrender_ist_vorbestehend(tmp_path: Path, befund: str) -> None:
    """Vorbestehend: der Vergleichsrender B und Render A (die Marke allein) zeigen den Befund, mit gleichem Bild."""
    s = _kopie(tmp_path)
    ergebnis = probe_folien(s, renderer=RendererAttrappe(befunde={(_V, "ohne"): {befund}, (_V, "marke"): {befund}}))
    assert ergebnis["fehler"] == [] and ergebnis["bestanden"] is True
    assert ergebnis["hinweise"] == [_vorbestehend(_V, befund)]
    assert ergebnis["vorbestehend"] == [{"folie": _V, "befund": befund}]
    beide = {**_KEINER, befund: True}
    assert ergebnis["folien"][_V] == {**_gut(_V), "ersatzwerte": {"mit_ersatz": beide, "nur_marke": beide,
                                                                   "bild_gleich": True}}
    assert bild_freigabe(s) is None


def test_vorbestehend_in_folien_und_marker_reihenfolge(tmp_path: Path) -> None:
    befunde = {(f, art): b for art in ("ohne", "marke")
               for f, b in (("code-v0", {"kontrast", "ueberlauf", "rahmen"}), ("titel-v2", {"verdeckt"}),
                            ("agenda-v1", {"ausserhalb", "kontrast"}))}
    ergebnis = probe_folien(_kopie(tmp_path), renderer=RendererAttrappe(befunde=befunde))
    erwartet = [("titel-v2", "verdeckt"), ("agenda-v1", "ausserhalb"), ("agenda-v1", "kontrast"),
                ("code-v0", "ueberlauf"), ("code-v0", "kontrast")]
    assert [FOLIEN.index(v) for v, _ in erwartet] == sorted(FOLIEN.index(v) for v, _ in erwartet)
    assert ergebnis["vorbestehend"] == [{"folie": v, "befund": b} for v, b in erwartet]
    assert ergebnis["hinweise"] == [_vorbestehend(v, b) for v, b in erwartet]
    assert ergebnis["fehler"] == [] and ergebnis["bestanden"] is True


def test_kontrast_satz_nennt_die_grenze(tmp_path: Path) -> None:
    ergebnis = probe_folien(_kopie(tmp_path), renderer=RendererAttrappe(befunde={("zahl-v0", "mit"): {"kontrast"}}))
    assert ergebnis["fehler"] == ["Probe-Folie zahl-v0: Das Stilblatt senkt den Kontrast unter 4.5."]


def test_mehrere_befunde_einer_folie_in_fester_reihenfolge(tmp_path: Path) -> None:
    r = RendererAttrappe(befunde={("titel-v0", "mit"): set(BEFUNDE)}, rahmen_anders={"titel-v0"})
    ergebnis = probe_folien(_kopie(tmp_path), renderer=r)
    assert ergebnis["fehler"] == [_satz(b, "titel-v0") for b in BEFUNDE]        # der Rahmen nur einmal


# --- Rahmen -----------------------------------------------------------------------------------


def test_rahmen_veraendert_im_bild(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    ergebnis = probe_folien(s, renderer=RendererAttrappe(rahmen_anders={"stichpunkte-v1"}))
    assert ergebnis["fehler"] == ["Probe-Folie stichpunkte-v1: Das Stilblatt verändert den Marken-Rahmen."]
    eintrag = ergebnis["folien"]["stichpunkte-v1"]
    assert ergebnis["bestanden"] is False and eintrag["rahmen_gleich"] is False and eintrag["rahmen"] is False
    assert bild_freigabe(s).startswith(_NB + "Probe-Folie stichpunkte-v1:")


def test_rahmen_veraendert_laut_skript(tmp_path: Path) -> None:
    ergebnis = probe_folien(_kopie(tmp_path), renderer=RendererAttrappe(befunde={("zahl-v2", "mit"): {"rahmen"}}))
    assert ergebnis["fehler"] == ["Probe-Folie zahl-v2: Das Stilblatt verändert den Marken-Rahmen."]
    eintrag = ergebnis["folien"]["zahl-v2"]
    assert eintrag["rahmen"] is True and eintrag["rahmen_gleich"] is True


@pytest.mark.parametrize("nummer", [0, 1, 2, 3], ids=["kopf", "schild", "fuss", "fortschritt"])
@pytest.mark.parametrize("layout", PROBE_LAYOUTS)
def test_rahmen_nur_ein_bereich_weicht_ab(tmp_path: Path, layout: int, nummer: int) -> None:
    bereich = RAHMEN_BEREICHE[layout][nummer]
    anders = bytes([60]) * (bereich[2] * bereich[3] * 3)
    r = RendererAttrappe(bereich_ersatz={(f"ausgaenge-v{layout}", "mit", bereich): anders})
    ergebnis = probe_folien(_kopie(tmp_path), renderer=r)
    assert ergebnis["fehler"] == [f"Probe-Folie ausgaenge-v{layout}: Das Stilblatt verändert den Marken-Rahmen."]


def test_jede_folie_liest_die_bereiche_ihres_layouts(tmp_path: Path) -> None:
    r = RendererAttrappe()
    probe_folien(_kopie(tmp_path), renderer=r)
    for _, n, f in _PAARE:
        for art in ("mit", "ohne", "marke", *bildpruefung.MESSBILDER):
            gelesen = [a[4] for a in r.aufrufe if a[0] == "bereich" and a[1] == f and a[2] == art]
            rahmen = [] if art in bildpruefung.MESSBILDER else list(RAHMEN_BEREICHE[n])   # Messbilder: kein Rahmen
            assert gelesen == [MARKER_STREIFEN, *rahmen, *bildpruefung.BILD_OHNE_STREIFEN], (f, art)


def test_marker_streifen_zaehlt_nicht_zum_rahmen(tmp_path: Path) -> None:
    r = RendererAttrappe()
    probe_folien(_kopie(tmp_path), renderer=r)
    mx, my, mb, mh = MARKER_STREIFEN
    bereiche = {a[4] for a in r.aufrufe if a[0] == "bereich"}
    assert bereiche == {MARKER_STREIFEN, *(b for n in PROBE_LAYOUTS for b in RAHMEN_BEREICHE[n]),
                        *bildpruefung.BILD_OHNE_STREIFEN}
    for x, y, b, h in bereiche - {MARKER_STREIFEN}:
        assert x >= mx + mb or x + b <= mx or y >= my + mh or y + h <= my


# --- jede Folie fuer sich: Fehler im Render ohne Skill und beim Lesen -------------------------


def _nur_diese_folie(s: Skill, ergebnis: dict, folie: str) -> str:
    assert sorted(p.name for p in _ziel(s).glob("*.png")) == sorted(f"{f}.png" for f in FOLIEN if f != folie)
    assert list(ergebnis["folien"]) == [f for f in FOLIEN if f != folie]
    satz, = ergebnis["fehler"]
    assert satz.startswith(f"Probe-Folie {folie}: ") and len(satz) > len(f"Probe-Folie {folie}: ") + 5
    assert ergebnis["bestanden"] is False
    assert json.loads(_ergebnis_datei(s).read_text(encoding="utf-8")) == ergebnis
    return satz


def test_fehler_im_render_ohne_skill(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    r = RendererAttrappe(ausnahme=("rendern", "agenda-v1", RenderFehler("Render kaputt"), "ohne"))
    satz = _nur_diese_folie(s, probe_folien(s, renderer=r), "agenda-v1")
    assert "Render kaputt" in satz and "ohne Stilblatt" in satz
    assert ("rendern", "code-v0", "ohne") in r.aufrufe
    assert bild_freigabe(s).startswith(_NB + "Probe-Folie agenda-v1:")


@pytest.mark.parametrize("ausnahme", [RenderFehler("Bereich kaputt"), OSError(5, "E/A")], ids=["renderfehler", "os"])
@pytest.mark.parametrize("art", ["mit", "ohne"])
def test_marker_lesen_scheitert(tmp_path: Path, ausnahme: Exception, art: str) -> None:
    s = _kopie(tmp_path)
    r = RendererAttrappe(ausnahme=("bereich", "zahl-v2", ausnahme, art))
    _nur_diese_folie(s, probe_folien(s, renderer=r), "zahl-v2")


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
    ergebnis = probe_folien(s, renderer=RendererAttrappe(bereich_ersatz={("zitat-v0", art): wert}))
    _nur_diese_folie(s, ergebnis, "zitat-v0")


@pytest.mark.parametrize("wert", [b"\x00" * 5, "x", None], ids=["kurz", "text", "none"])
def test_seltsamer_rahmen_bereich(tmp_path: Path, wert: object) -> None:
    s = _kopie(tmp_path)
    r = RendererAttrappe(bereich_ersatz={("titel-v1", "ohne", RAHMEN_BEREICHE[1][0]): wert})
    _nur_diese_folie(s, probe_folien(s, renderer=r), "titel-v1")


def test_bytearray_gilt_als_bytes(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    streifen = RendererAttrappe()
    streifen._vorlage, streifen._folie, streifen._art = "titel", "titel-v0", "mit"
    r = RendererAttrappe(bereich_ersatz={("titel-v0", "mit", MARKER_STREIFEN): bytearray(streifen._streifen())})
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


def test_womit_marke_ohne_mandant_nur_vermerkt_werkbank_zaehlt(tmp_path: Path) -> None:
    """Ohne mandant zaehlen die Werte der Marke nicht; die Werkbank zaehlt immer (Entscheidung J)."""
    s = _kopie(tmp_path)
    datei = _bestehen(s.ordner)
    daten = json.loads(datei.read_text(encoding="utf-8"))
    daten["womit"] = {**daten["womit"], "marke": "2" * 64}
    datei.write_text(json.dumps(daten), encoding="utf-8")
    assert bild_freigabe(s) is None
    daten["womit"] = {**daten["womit"], "werkbank": "1" * 64}
    datei.write_text(json.dumps(daten), encoding="utf-8")
    assert bild_freigabe(s) == _WERKBANK_GEAENDERT


@pytest.mark.parametrize("stilblatt", ["", " ", "\n\t \n"])
def test_leeres_stilblatt_braucht_eine_bildpruefung(tmp_path: Path, stilblatt: str) -> None:
    """Fix-Runde 6: ein leeres Stilblatt ist kein Freibrief mehr; frei ohne Ergebnis nur fuer eine Marke, fuer die
    der Skill nichts aendert."""
    s = dataclasses.replace(_kopie(tmp_path), stilblatt=stilblatt)
    assert bild_freigabe(s) == "Skill bild-kopie: Bildprüfung fehlt."
    assert bild_freigabe(s, mandant=ALLG) == f"Skill bild-kopie: Bildprüfung fehlt {_FM}."
    assert bild_freigabe(s, mandant="firma-a", marke=_VOLL) is None


def _gut_daten(s: Skill) -> dict:
    return {"skill": s.name, "mandant": ALLG, "version": PRUEF_VERSION, "pruefsumme": s.pruefsumme,
            "womit": _womit(s), "bestanden": True, "folien": bestandene_folien(), "fehler": [], "hinweise": [],
            "vorbestehend": []}


def test_gefaelschtes_ergebnis_im_skill_ordner_zaehlt_nie(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    for ort in ("probe", "bildpruefung"):
        (Path(s.ordner) / ort).mkdir()
        (Path(s.ordner) / ort / "ergebnis.json").write_text(json.dumps(_gut_daten(s)), encoding="utf-8")
    (Path(s.ordner) / "bildpruefung" / s.name).mkdir()
    (Path(s.ordner) / "bildpruefung" / s.name / "ergebnis.json").write_text(json.dumps(_gut_daten(s)),
                                                                           encoding="utf-8")
    assert bild_freigabe(s) == "Skill bild-kopie: Bildprüfung fehlt."

    probe_folien(s, renderer=RendererAttrappe(befunde={("zitat-v0", "mit"): {"verdeckt"}}))
    assert bild_freigabe(s) == (_NB + "Probe-Folie zitat-v0: Das Stilblatt "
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
    "version-1": ({"version": 1}, _FEHLT),                   # Pruefversion 1: neun Folien, nur Layout v0
    "version-2": ({"version": 2}, _FEHLT),                   # Pruefversion 2: womit.werkbank nur die zwei Stile
    "version-3": ({"version": 3}, _FEHLT),                   # Pruefversion 3: womit.skript ohne den Code der Probe
    "version-4": ({"version": 4}, _FEHLT),                   # Pruefversion 4: ohne bildpruefung.py, ohne Regel N
    "version-5": ({"version": 5}, _FEHLT),                   # Pruefversion 5: ohne Render A der Marke allein
    "version-6": ({"version": 6}, _FEHLT),                   # Pruefversion 6: Block des Skills als <style> im HTML
    "version-7": ({"version": 7}, _FEHLT),                   # Pruefversion 7: ohne Sichtbarkeit und volle Folien
    "version-9": ({"version": 9}, _FEHLT),
    "version-float": ({"version": 8.0}, _FEHLT),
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
    "fehler-keine-liste": ({"bestanden": False, "fehler": "kaputt"}, _FEHLT),
    # bestanden leitet die Sperre selbst ab: das Feld allein genuegt nie
    "fehler-trotz-bestanden": ({"fehler": ["Probe-Folie zahl-v1: Text läuft über."]}, _NICHT),
    "fehler-fehlt": ({"fehler": None}, _FEHLT),
    "bestanden-falsch-ohne-fehler": ({"bestanden": False}, _NICHT),
    "folien-leer": ({"folien": {}}, _NICHT),
    "folien-fehlen": ({"folien": None}, _FEHLT),
    "folien-liste": ({"folien": list(PROBE_FOLIEN)}, _FEHLT),
    "eine-folie-fehlt": ({"folien": lambda f: {k: e for k, e in f.items() if k != "code-v2"}}, _NICHT),
    "nur-layout-v0": ({"folien": lambda f: {k: e for k, e in f.items() if k.endswith("-v0")}}, _NICHT),
    "folie-ohne-layout": ({"folien": lambda f: {**f, "code": f["code-v0"]}}, _FEHLT),
    "eintrag-kein-objekt": ({"folien": lambda f: {**f, "zahl-v1": True}}, _FEHLT),
    "skript-lief-alt": ({"folien": lambda f: {**f, "zahl-v1": {**f["zahl-v1"], "skript_lief": True}}}, _FEHLT),
    "skript-lief-ohne-falsch": ({"folien": lambda f: {**f, "zahl-v1": {
        **f["zahl-v1"], "skript_lief": {"mit": True, "ohne": False, "nur_marke": True, **_MESS_JA}}}}, _NICHT),
    "skript-lief-mit-fehlt": ({"folien": lambda f: {**f, "zahl-v1": {
        **f["zahl-v1"], "skript_lief": {"mit": None, "ohne": True, "nur_marke": True, **_MESS_JA}}}}, _NICHT),
    # Fix-Runde 6: Render A und das Urteil ueber die Ersatzwerte
    "skript-lief-v5": ({"folien": lambda f: {**f, "zahl-v1": {
        **f["zahl-v1"], "skript_lief": {"mit": True, "ohne": True}}}}, _FEHLT),
    "skript-lief-marke-falsch": ({"folien": lambda f: {**f, "zahl-v1": {
        **f["zahl-v1"], "skript_lief": {"mit": True, "ohne": True, "nur_marke": False, **_MESS_JA}}}}, _NICHT),
    "skript-lief-marke-fehlt": ({"folien": lambda f: {**f, "zahl-v1": {
        **f["zahl-v1"], "skript_lief": {"mit": True, "ohne": True, "nur_marke": None, **_MESS_JA},
        "ersatzwerte": None}}}, _NICHT),
    "ersatzwerte-fehlen": ({"folien": lambda f: {**f, "zahl-v1": {**f["zahl-v1"], "ersatzwerte": None}}}, _FEHLT),
    "ersatzwerte-ohne-bild": ({"folien": lambda f: {**f, "zahl-v1": {
        **f["zahl-v1"], "ersatzwerte": {"mit_ersatz": _KEINER, "nur_marke": _KEINER}}}}, _FEHLT),
    "ersatzwerte-befund-nur-mit": ({"folien": lambda f: {**f, "zahl-v1": {
        **f["zahl-v1"], "ersatzwerte": {"mit_ersatz": {**_KEINER, "kontrast": True}, "nur_marke": _KEINER,
                                        "bild_gleich": None}}}}, _NICHT),
    "ersatzwerte-bild-anders": ({"folien": lambda f: {**f, "zahl-v1": {
        **f["zahl-v1"], "ersatzwerte": {"mit_ersatz": {**_KEINER, "kontrast": True},
                                        "nur_marke": {**_KEINER, "kontrast": True}, "bild_gleich": False}}}}, _NICHT),
    "ersatzwerte-bild-ungemessen": ({"folien": lambda f: {**f, "zahl-v1": {
        **f["zahl-v1"], "ersatzwerte": {"mit_ersatz": {**_KEINER, "kontrast": True},
                                        "nur_marke": {**_KEINER, "kontrast": True}, "bild_gleich": None}}}}, _NICHT),
    "skript-lief-ohne-schluessel": ({"folien": lambda f: {**f, "zahl-v1": {
        **f["zahl-v1"], "skript_lief": {"ohne": True}}}}, _FEHLT),
    "befund-gesetzt": ({"folien": lambda f: {**f, "agenda-v2": {**f["agenda-v2"], "kontrast": True}}}, _NICHT),
    "befund-fehlt": ({"folien": lambda f: {**f, "agenda-v2": {**f["agenda-v2"], "verdeckt": None}}}, _NICHT),
    "rahmen-ungleich": ({"folien": lambda f: {**f, "titel-v2": {**f["titel-v2"], "rahmen_gleich": False}}}, _NICHT),
    "rahmen-nicht-gemessen": ({"folien": lambda f: {**f, "titel-v2": {**f["titel-v2"], "rahmen_gleich": None}}},
                              _NICHT),
    # Pruef-Version 8: Messbilder und Sichtbarkeit
    "skript-lief-v7": ({"folien": lambda f: {**f, "zahl-v1": {
        **f["zahl-v1"], "skript_lief": {"mit": True, "ohne": True, "nur_marke": True}}}}, _FEHLT),
    "kennbild-lief-nicht": ({"folien": lambda f: {**f, "zahl-v1": {
        **f["zahl-v1"], "skript_lief": {**f["zahl-v1"]["skript_lief"], "kenn": False}}}}, _NICHT),
    "grundbild-fehlt": ({"folien": lambda f: {**f, "zahl-v1": {
        **f["zahl-v1"], "skript_lief": {**f["zahl-v1"]["skript_lief"], "grund": None}}}}, _NICHT),
    "messbild-ohne-zu-viel": ({"folien": lambda f: {**f, "zahl-v1": {
        **f["zahl-v1"], "skript_lief": {**f["zahl-v1"]["skript_lief"], "kenn_ohne": True, "grund_ohne": True}}}},
        _NICHT),
    "sichtbarkeit-fehlt": ({"folien": lambda f: {**f, "zahl-v1": {**f["zahl-v1"], "sichtbarkeit": None}}}, _FEHLT),
    "sichtbarkeit-unvollstaendig": ({"folien": lambda f: {**f, "zahl-v1": {
        **f["zahl-v1"], "sichtbarkeit": {"felder": 1, "auffaellig": [], "verdeckt": []}}}}, _FEHLT),
    "sichtbarkeit-nummer-zu-gross": ({"folien": lambda f: {**f, "zahl-v1": {
        **f["zahl-v1"], "sichtbarkeit": {**_SICHT, "auffaellig": [2]}}}}, _FEHLT),
    "sichtbarkeit-anteil-zu-gross": ({"folien": lambda f: {**f, "zahl-v1": {
        **f["zahl-v1"], "sichtbarkeit": {**_SICHT, "kleinster_mit": 1.5}}}}, _FEHLT),
    "verdeckt-ohne-befund": ({"folien": lambda f: {**f, "zahl-v1": {
        **f["zahl-v1"], "skript_lief": {**f["zahl-v1"]["skript_lief"], "kenn_ohne": True, "grund_ohne": True},
        "sichtbarkeit": {**_SICHT, "kleinster_mit": 0.2, "kleinster_ohne": 1.0, "auffaellig": [1],
                         "verdeckt": [1]}}}}, _FEHLT),
    "verdeckt-im-bild": ({"folien": lambda f: {**f, "zahl-v1": {
        **f["zahl-v1"], "verdeckt": True,
        "skript_lief": {**f["zahl-v1"]["skript_lief"], "kenn_ohne": True, "grund_ohne": True},
        "sichtbarkeit": {**_SICHT, "kleinster_mit": 0.2, "kleinster_ohne": 1.0, "auffaellig": [1],
                         "verdeckt": [1]}}}}, _NICHT),
    "auffaellig-ohne-messbilder-ohne": ({"folien": lambda f: {**f, "zahl-v1": {
        **f["zahl-v1"], "sichtbarkeit": {**_SICHT, "kleinster_mit": 0.5, "auffaellig": [1]}}}}, _NICHT),
    "ohne-stilblatt-gemessen-ohne-auffaellig": ({"folien": lambda f: {**f, "zahl-v1": {
        **f["zahl-v1"], "sichtbarkeit": {**_SICHT, "kleinster_ohne": 1.0}}}}, _FEHLT),
    # in sich: unter SICHTBAR_MIN heisst auffaellig, und auffaellig heisst hoechstens SICHTBAR_MIN
    "unter-der-grenze-ohne-auffaellig": ({"folien": lambda f: {**f, "zahl-v1": {
        **f["zahl-v1"], "sichtbarkeit": {**_SICHT, "kleinster_mit": 0.5}}}}, _FEHLT),
    "auffaellig-ueber-der-grenze": ({"folien": lambda f: {**f, "zahl-v1": {
        **f["zahl-v1"], "skript_lief": {**f["zahl-v1"]["skript_lief"], "kenn_ohne": True, "grund_ohne": True},
        "sichtbarkeit": {**_SICHT, "kleinster_mit": 1.0, "kleinster_ohne": 1.0, "auffaellig": [1]}}}}, _FEHLT),
    "auffaellig-ohne-wert": ({"folien": lambda f: {**f, "zahl-v1": {
        **f["zahl-v1"], "skript_lief": {**f["zahl-v1"]["skript_lief"], "kenn_ohne": True, "grund_ohne": True},
        "sichtbarkeit": {**_SICHT, "kleinster_mit": None, "kleinster_ohne": 1.0, "auffaellig": [1]}}}}, _FEHLT),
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
            elif callable(v):
                daten[k] = v(daten[k])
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


def test_vorbestehend_unsichtbares_feld_ist_frei(tmp_path: Path) -> None:
    """Ein Feld, das mit Skill kaum sichtbar ist, ohne Stilblatt aber ebenso (gemessen in den Messbildern ohne
    Stilblatt), ist vorbestehend: die Sperre laesst es durch."""
    s = _kopie(tmp_path)
    _ziel(s).mkdir(parents=True)
    daten = _gut_daten(s)
    daten["folien"]["zahl-v1"] = {**daten["folien"]["zahl-v1"],
                                  "skript_lief": {**_gut("zahl-v1")["skript_lief"], "kenn_ohne": True,
                                                  "grund_ohne": True},
                                  "sichtbarkeit": {**_SICHT, "kleinster_mit": 0.4, "kleinster_ohne": 0.42,
                                                   "auffaellig": [1]}}
    _ergebnis_datei(s).write_text(json.dumps(daten), encoding="utf-8")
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

    aussehen = aussehen_waehlen(Auftrag(mandant="firma-a", foliensatz="ohne-bild"), Zuordnung(None, 6, "x"),
                                wurzel=tmp_path)
    skill, hinweise = aussehen.skill, aussehen.hinweise
    assert skill is None and len(hinweise) == 1 and "ohne-bild" in hinweise[0] and "Bildprüfung" in hinweise[0]
    for filter_ in ({}, {"mandant": "firma-a"}):                     # die Liste wird nie still kuerzer
        with pytest.raises(ZuordnungFehler, match="Bildprüfung fehlt"):
            freigegebene_skills(tmp_path, **filter_)

    _bestehen(skill_kopieren(tmp_path, "ohne-bild", mandant="firma-a", stand=FREI, bild=False), "firma-a")
    auftrag = Auftrag(mandant="firma-a", skill="ohne-bild")
    assert zuordnen(auftrag, wurzel=tmp_path, marke={}).skill.name == "ohne-bild"
    with pytest.raises(ZuordnungFehler, match="ohne passende Werte der Marke"):
        zuordnen(auftrag, wurzel=tmp_path)                             # ohne die Werte der Marke nie nutzbar
    assert [e["name"] for e in freigegebene_skills(tmp_path)] == ["ohne-bild"]


def test_zuordnen_liest_das_ergebnis_aus_derselben_ablage(tmp_path: Path) -> None:
    """Skill in Ablage A, bestandenes Ergebnis nur in der Ablage der Umgebung: fuer A gilt das nicht."""
    a = tmp_path / "a"
    ordner = skill_kopieren(a, "zwei-orte", mandant="firma-a", stand=FREI, bild=False)
    bild_bestanden(ordner, tmp_path / "ablage", mandanten=("firma-a",))
    with pytest.raises(ZuordnungFehler, match="Bildprüfung fehlt"):
        zuordnen(Auftrag(mandant="firma-a", skill="zwei-orte"), wurzel=a)
    with pytest.raises(ZuordnungFehler, match="Bildprüfung fehlt"):
        freigegebene_skills(a)
    s = skill_laden(ordner)
    # Ablage der Umgebung: dort liegt das Ergebnis, aber nicht der Skill; auch im Probelauf gilt nur der Entwurf, der
    # in der Ablage liegt, aus der gelesen wird
    assert stand_hindernis(s, auch_entwurf=True) == ("Skill zwei-orte: Der Entwurf im Speicher ist nicht der auf der "
                                                     "Platte.")
    assert stand_hindernis(s, auch_entwurf=True, wurzel=a) == "Skill zwei-orte: Bildprüfung fehlt."
    assert stand_hindernis(s, auch_entwurf=False, wurzel=a) == ("Skill zwei-orte: Die Freigabe gilt nicht mehr: "
                                                                "Skill zwei-orte: Bildprüfung fehlt.")
    assert nicht_nutzbar(s, mandant="firma-a", zielformat="erklaervideo", auch_entwurf=False, wurzel=a) is not None
    _bestehen(ordner, "firma-a")
    assert zuordnen(Auftrag(mandant="firma-a", skill="zwei-orte"), wurzel=a, marke={}).skill.name == "zwei-orte"


def test_gefaelschter_skill_ordner_wird_nicht_zugeordnet(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "faelschung", mandant="firma-a", stand=FREI, bild=False)
    s = skill_laden(ordner)
    (ordner / "probe").mkdir()
    (ordner / "probe" / "ergebnis.json").write_text(json.dumps(_gut_daten(s)), encoding="utf-8")
    # seit Task 14 haelt ein freigegebener Ordner nur die vier Dateien: probe/ beendet die Freigabe schon vorher
    with pytest.raises(ZuordnungFehler, match="im Ordner liegt probe"):
        zuordnen(Auftrag(mandant="firma-a", skill="faelschung"), wurzel=tmp_path)
    with pytest.raises(ZuordnungFehler, match="Bildprüfung fehlt"):
        zuordnen(Auftrag(mandant="firma-a", skill="faelschung"), wurzel=tmp_path, auch_entwurf=True)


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
    aussehen = aussehen_waehlen(Auftrag(mandant="firma-a", foliensatz="entwurf-ohne-bild"),
                                Zuordnung(None, 6, "x"), wurzel=tmp_path, auch_entwurf=True)
    skill, hinweise = aussehen.skill, aussehen.hinweise
    assert skill is None and "Bildprüfung" in hinweise[0]
    _bestehen(ordner, "firma-a")
    assert stand_hindernis(skill_laden(ordner), auch_entwurf=True, wurzel=tmp_path) is None
    assert stand_hindernis(skill_laden(ordner), auch_entwurf=True, wurzel=tmp_path, mandant="firma-a",
                           marke={}) is None


def test_sperre_veraltet_beim_zuordnen(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "geaendert", mandant="firma-a", stand=FREI, bild_fuer=("firma-a",))
    assert zuordnen(Auftrag(mandant="firma-a", skill="geaendert"), wurzel=tmp_path, marke={}).skill is not None
    _aendern(ordner / "stilblatt.css", "/* Einblendung", "/*  Einblendung")
    with pytest.raises(ZuordnungFehler, match="danach geändert"):          # die Freigabe deckt die alte Fassung
        zuordnen(Auftrag(mandant="firma-a", skill="geaendert"), wurzel=tmp_path, marke={})
    freigabe_eintragen(tmp_path, "geaendert", "firma-a")                    # auch die neue freigegeben: die Probe fehlt
    with pytest.raises(ZuordnungFehler, match="seit der Probe geändert"):
        zuordnen(Auftrag(mandant="firma-a", skill="geaendert"), wurzel=tmp_path, marke={})


def test_zugeordneter_skill_ohne_bild_gibt_kein_aussehen(tmp_path: Path) -> None:
    skill_kopieren(tmp_path, "spaeter-ohne", mandant="firma-a", stand=FREI, bild_fuer=("firma-a",))
    z = zuordnen(Auftrag(mandant="firma-a", skill="spaeter-ohne"), wurzel=tmp_path, marke={})
    (tmp_path / "bildpruefung" / "spaeter-ohne" / "firma-a" / "ergebnis.json").unlink()
    aussehen = aussehen_waehlen(Auftrag(mandant="firma-a"), z, wurzel=tmp_path, marke={})
    skill, hinweise = aussehen.skill, aussehen.hinweise
    assert skill is None and hinweise == ["Zugeordneter Skill spaeter-ohne gibt das Aussehen nicht vor: Skill "
                                          "spaeter-ohne: Die Freigabe gilt nicht mehr: Skill spaeter-ohne: "
                                          "Bildprüfung fehlt für Marke firma-a."]


def test_zugeordneter_skill_gueltig_freigegeben_ohne_bild_der_marke(tmp_path: Path) -> None:
    # die Freigabe bleibt gueltig (firma-b hat ein bestandenes Ergebnis); fuer firma-a fehlt nur deren Ergebnis
    ordner = skill_kopieren(tmp_path, "spaeter-ohne", mandant="firma-a", stand=FREI, bild_fuer=("firma-a", "firma-b"))
    z = zuordnen(Auftrag(mandant="firma-a", skill="spaeter-ohne"), wurzel=tmp_path, marke={})
    (tmp_path / "bildpruefung" / "spaeter-ohne" / "firma-a" / "ergebnis.json").unlink()
    assert freigabe_stand(skill_laden(ordner), tmp_path)[1] is None
    aussehen = aussehen_waehlen(Auftrag(mandant="firma-a"), z, wurzel=tmp_path, marke={})
    skill, hinweise = aussehen.skill, aussehen.hinweise
    assert skill is None and hinweise == ["Zugeordneter Skill spaeter-ohne gibt das Aussehen nicht vor: Skill "
                                          "spaeter-ohne: Bildprüfung fehlt für Marke firma-a."]


# --- je Marke ---------------------------------------------------------------------------------


def _ergebnis_aendern(datei: Path, **aenderung: Any) -> None:
    daten = json.loads(datei.read_text(encoding="utf-8"))
    datei.write_text(json.dumps({**daten, **aenderung}), encoding="utf-8")


def test_ergebnis_einer_marke_gilt_nicht_fuer_eine_andere(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    _bestehen(s.ordner, "firma-a")
    assert bild_freigabe(s, mandant="firma-a", marke={}) is None
    assert bild_freigabe(s, mandant="firma-b", marke={}) == "Skill bild-kopie: Bildprüfung fehlt für Marke firma-b."
    assert bild_freigabe(s, mandant=ALLG) == f"Skill bild-kopie: Bildprüfung fehlt {_FM}."
    assert bild_freigabe(s) is None
    assert bild_stand(s) == {"firma-a": None}


def test_probe_je_marke_in_eigenem_ordner(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    marke = {"akzent": "#123456"}
    a = probe_folien(s, mandant="firma-a", marke=marke, renderer=RendererAttrappe())
    b = probe_folien(s, mandant="firma-b", marke={},
                     renderer=RendererAttrappe(befunde={("titel-v0", "mit"): {"verdeckt"}}))
    assert list(a) == _SCHLUESSEL and a["mandant"] == "firma-a" and a["bestanden"] is True
    assert b["mandant"] == "firma-b" and b["bestanden"] is False
    assert a["womit"]["marke"] == marke_summe(marke, s) and b["womit"]["marke"] == marke_summe(None, s)
    for m in ("firma-a", "firma-b"):
        assert json.loads(_ergebnis_datei(s, m).read_text(encoding="utf-8"))["mandant"] == m
        assert len(list(_ziel(s, m).glob("*.png"))) == len(FOLIEN)
    assert sorted(p.name for p in (_wurzel(s) / "bildpruefung" / s.name).iterdir()) == ["firma-a", "firma-b"]
    nicht = "Skill bild-kopie: Bildprüfung für Marke firma-b nicht bestanden: Probe-Folie titel-v0: Das Stilblatt " \
            "verdeckt Text."
    assert bild_freigabe(s, mandant="firma-a", marke=marke) is None
    assert bild_freigabe(s, mandant="firma-b", marke={}) == nicht
    assert bild_freigabe(s) is None                                    # eine Marke bestanden genuegt ohne Marke
    assert bild_stand(s) == {"firma-a": None, "firma-b": nicht}
    _skill_ordner_unberuehrt(s)


_WERTE_GEAENDERT = "Skill bild-kopie: Bildprüfung für Marke firma-a ist veraltet (die Werte der Marke wurden " \
                   "seither geändert)."
_OHNE_WERTE = "Skill bild-kopie: Bildprüfung für Marke firma-a ist veraltet (gefragt ohne passende Werte der Marke; " \
              "ohne sie gilt keine Prüfung)."


def test_werte_der_marke_x_gefragt_mit_y_nicht_nutzbar(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    x, y = {"akzent": "#123456"}, {"akzent": "#654321"}
    assert probe_folien(s, mandant="firma-a", marke=x, renderer=RendererAttrappe())["bestanden"] is True
    assert bild_freigabe(s, mandant="firma-a", marke=y) == _WERTE_GEAENDERT
    assert bild_freigabe(s, mandant="firma-a", marke={}) == _WERTE_GEAENDERT        # Ersatzwerte des Skills
    assert bild_freigabe(s, mandant="firma-a", marke=x) is None
    assert bild_freigabe(s, mandant="firma-a", marke=dict(x)) is None
    assert bild_freigabe(s, mandant="firma-a", marke={**x, "akzent": "kaputt"}) == _WERTE_GEAENDERT


def test_werte_der_marke_ohne_werte_nie_nutzbar(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    x = {"akzent": "#123456"}
    probe_folien(s, mandant="firma-a", marke=x, renderer=RendererAttrappe())
    assert bild_freigabe(s, mandant="firma-a") == _OHNE_WERTE
    assert bild_freigabe(s, mandant="firma-a", marke=None) == _OHNE_WERTE
    assert bild_freigabe(s, mandant="firma-a", marke="#123456") == _OHNE_WERTE      # type: ignore[arg-type]
    assert bild_freigabe(s) is None                       # ohne mandant zaehlen die Werte der Marke nicht
    assert bild_stand(s) == {"firma-a": None}
    stand = Auftrag(mandant="firma-a", skill="bild-kopie")
    with pytest.raises(ZuordnungFehler, match="ohne passende Werte der Marke"):
        zuordnen(stand, wurzel=_wurzel(s), auch_entwurf=True)
    assert zuordnen(stand, wurzel=_wurzel(s), auch_entwurf=True, marke=x).skill.name == "bild-kopie"


def test_allgemein_mit_werten_einer_marke_passt_nie(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    probe_folien(s, renderer=RendererAttrappe())
    assert bild_freigabe(s, mandant=ALLG) is None
    assert bild_freigabe(s, mandant=ALLG, marke={}) == (f"Skill bild-kopie: Bildprüfung {_FM} ist veraltet (gefragt "
                                                       "ohne passende Werte der Marke; ohne sie gilt keine Prüfung).")


def test_zwei_skills_je_mit_eigener_summe(tmp_path: Path) -> None:
    """Eine Marke mit nur einem Teil der Werte: je Skill fuellen dessen Ersatzwerte den Rest, darum hat jeder Skill
    seine eigene erwartete Summe; die Summe des einen gilt nie fuer den anderen."""
    teil = {"logo": "zeichen.svg"}                                     # kein Akzent: der Ersatz des Skills gilt
    eins = skill_laden(skill_kopieren(tmp_path, "eins", mandant="firma-a", stand=FREI, akzent="#1A2B3C",
                                      bild_fuer=("firma-a",), marke=teil))
    zwei = skill_laden(skill_kopieren(tmp_path, "zwei", mandant="firma-a", stand=FREI, akzent="#3C2B1A",
                                      bild_fuer=("firma-a",), marke=teil))
    assert marke_summe(teil, eins) != marke_summe(teil, zwei)
    for s in (eins, zwei):
        assert bild_freigabe(s, tmp_path, mandant="firma-a", marke=teil) is None
        assert zuordnen(Auftrag(mandant="firma-a", skill=s.name), wurzel=tmp_path, marke=teil).skill.name == s.name
    z = zuordnen(Auftrag(mandant="firma-a", skill="eins"), wurzel=tmp_path, marke=teil)
    aussehen = aussehen_waehlen(Auftrag(mandant="firma-a", foliensatz="zwei"), z, wurzel=tmp_path,
                                marke=teil)
    skill, hinweise = aussehen.skill, aussehen.hinweise
    assert skill is not None and skill.name == "zwei" and hinweise == []
    # das Ergebnis von eins traegt die Summe, die zu zwei passt: fuer eins gilt es nicht
    _ergebnis_aendern(tmp_path / "bildpruefung" / "eins" / "firma-a" / "ergebnis.json",
                      womit={**_womit(eins), "marke": marke_summe(teil, zwei)})
    assert bild_freigabe(eins, tmp_path, mandant="firma-a", marke=teil) == (
        "Skill eins: Bildprüfung für Marke firma-a ist veraltet (die Werte der Marke wurden seither geändert).")
    with pytest.raises(ZuordnungFehler, match="Werte der Marke"):
        zuordnen(Auftrag(mandant="firma-a", skill="eins"), wurzel=tmp_path, marke=teil)
    aussehen = aussehen_waehlen(Auftrag(mandant="firma-a", foliensatz="eins"), z, wurzel=tmp_path,
                                marke=teil)
    skill, hinweise = aussehen.skill, aussehen.hinweise
    assert skill is None and "Werte der Marke" in hinweise[0]
    assert bild_freigabe(zwei, tmp_path, mandant="firma-a", marke=teil) is None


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
    assert bild_freigabe(s, mandant="firma-b", marke={}) == "Skill bild-kopie: Bildprüfung fehlt für Marke firma-b."
    assert bild_freigabe(s, mandant="firma-a", marke={}) is None
    (_ziel(s, "firma-a") / "ergebnis.json").unlink()
    assert bild_freigabe(s) == "Skill bild-kopie: Bildprüfung fehlt für Marke firma-a."


@pytest.mark.parametrize("falsch", ["../x", "", "Firma-A", "FIRMA-A", "märke", "firma-а", " firma-a", "a/b", "..",
                                    "x" * 42, "1marke", 7], ids=repr)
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
    # Fix-Runde 6: ein leeres Stilblatt kuerzt nichts mehr ab; das Ergebnis mit dem Vergleich ohne Stilblatt passt
    # nicht zu einem Skill ohne Stilblatt, und ohne Werte der Marke gibt es keine Ausnahme
    leer = dataclasses.replace(s, stilblatt="")
    assert bild_stand(leer) == {"firma-a": "Skill bild-kopie: Bildprüfung für Marke firma-a nicht bestanden: "
                                           "Probe-Folie titel-v0: die Renders im Ergebnis passen nicht zu Skill und "
                                           "Marke."}
    assert bild_freigabe(leer, mandant="firma-b") == "Skill bild-kopie: Bildprüfung fehlt für Marke firma-b."
    assert bild_freigabe(leer, mandant="firma-b", marke=_VOLL) is None


def test_skill_gilt_nur_fuer_die_marke_mit_bestandener_pruefung(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "zwei-marken", mandant=ALLG, stand=FREI, bild_fuer=("firma-a", "firma-b"))
    _ergebnis_aendern(tmp_path / "bildpruefung" / "zwei-marken" / "firma-b" / "ergebnis.json", bestanden=False,
                      fehler=["Probe-Folie zitat: Das Stilblatt verdeckt Text."])
    assert zuordnen(Auftrag(mandant="firma-a", skill="zwei-marken"), wurzel=tmp_path,
                    marke={}).skill.name == "zwei-marken"
    assert zuordnen(Auftrag(mandant=" FIRMA-A ", skill="zwei-marken"), wurzel=tmp_path, marke={}).skill is not None
    with pytest.raises(ZuordnungFehler, match="für Marke firma-b nicht bestanden"):
        zuordnen(Auftrag(mandant="firma-b", skill="zwei-marken"), wurzel=tmp_path, marke={})
    with pytest.raises(ZuordnungFehler, match="fehlt für Marke firma-c"):
        zuordnen(Auftrag(mandant="firma-c", skill="zwei-marken"), wurzel=tmp_path, marke={})
    aussehen = aussehen_waehlen(Auftrag(mandant="firma-b", foliensatz="zwei-marken"), Zuordnung(None, 6, "x"),
                                wurzel=tmp_path, marke={})
    skill, hinweise = aussehen.skill, aussehen.hinweise
    assert skill is None and "für Marke firma-b nicht bestanden" in hinweise[0]
    aussehen = aussehen_waehlen(Auftrag(mandant="firma-a", foliensatz="zwei-marken"), Zuordnung(None, 6, "x"),
                                wurzel=tmp_path, marke={})
    skill, hinweise = aussehen.skill, aussehen.hinweise
    assert skill is not None and hinweise == []
    # die Meldung sagt nur, ob ein Skill freigegeben ist, nicht fuer welche Marke er geprueft ist
    assert [e["name"] for e in freigegebene_skills(tmp_path)] == ["zwei-marken"]
    assert [e["name"] for e in freigegebene_skills(tmp_path, mandant="firma-c")] == ["zwei-marken"]
    s = skill_laden(ordner)
    assert nicht_nutzbar(s, mandant="firma-a", zielformat="erklaervideo", auch_entwurf=False, wurzel=tmp_path,
                         marke={}) is None
    assert nicht_nutzbar(s, mandant="firma-a", zielformat="erklaervideo", auch_entwurf=False,
                         wurzel=tmp_path) is not None
    assert stand_hindernis(s, auch_entwurf=False, wurzel=tmp_path, mandant="firma-b",
                           marke={}).endswith("nicht bestanden: "
                                                                                              "Probe-Folie zitat: "
                                                                                              "Das Stilblatt "
                                                                                              "verdeckt Text.")


def test_marke_summe_beim_zuordnen(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "mit-summe", mandant="firma-a", stand=FREI, bild_fuer=("firma-a",))
    s = skill_laden(ordner)
    gleich, anders = {}, {"akzent": "#123456"}                          # bild_bestanden probt mit {}
    auftrag = Auftrag(mandant="firma-a", skill="mit-summe")
    assert zuordnen(auftrag, wurzel=tmp_path, marke=gleich).skill is not None
    with pytest.raises(ZuordnungFehler, match="Werte der Marke"):
        zuordnen(auftrag, wurzel=tmp_path, marke=anders)
    aussehen = aussehen_waehlen(Auftrag(mandant="firma-a", foliensatz="mit-summe"), Zuordnung(None, 6, "x"),
                                wurzel=tmp_path, marke=anders)
    skill, hinweise = aussehen.skill, aussehen.hinweise
    assert skill is None and "Werte der Marke" in hinweise[0]
    assert stand_hindernis(s, auch_entwurf=False, wurzel=tmp_path, mandant="firma-a", marke=gleich) is None
    assert stand_hindernis(s, auch_entwurf=False, wurzel=tmp_path, mandant="firma-a") is not None


def test_fremder_skill_nennt_den_mandanten_vor_der_bildpruefung(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "fremd", mandant="firma-a", stand=FREI, bild_fuer=("firma-a",))
    s = skill_laden(ordner)
    assert nicht_nutzbar(s, mandant="firma-b", zielformat="erklaervideo", auch_entwurf=False,
                         wurzel=tmp_path) == "Skill fremd gehört einem anderen Mandanten."


# --- Entscheidung J: die Werkbank gehoert zu dem, womit gemessen wurde -----------------------------


_WERKBANK_GEAENDERT = (f"Skill bild-kopie: Bildprüfung {_FM} ist veraltet (die Werkbank, die die Folien baut, wurde "
                       "seither geändert).")


@pytest.fixture()
def werkbank_kopie(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """Die Sperre liest eine Kopie der Werkbank (Vorlagen, video_slides.py, huelle.py); die Folien baut weiter die
    echte. Gleiche Bytes, gleiche Summe: die Namen im Ergebnis sind relativ."""
    ziel = tmp_path / "werkbank-kopie"
    shutil.copytree(_WERKBANK_ORDNER, ziel / "vorlagen")
    (ziel / "code").mkdir()
    slides = ziel / "code" / "video_slides.py"
    huelle = ziel / "code" / "huelle.py"
    shutil.copyfile(video_slides.__file__, slides)
    shutil.copyfile(_HUELLE, huelle)
    monkeypatch.setattr(bildpruefung, "WERKBANK_VORLAGEN", ziel / "vorlagen")
    monkeypatch.setattr(bildpruefung, "WERKBANK_CODE", {"video_slides.py": slides, "huelle.py": huelle})
    return {"vorlagen": ziel / "vorlagen", "video_slides.py": slides, "huelle.py": huelle}


def _ein_byte(datei: Path) -> None:
    daten = bytearray(datei.read_bytes())
    daten[0] ^= 0x01
    datei.write_bytes(bytes(daten))


def test_werkbank_unveraendert_bleibt_nutzbar(tmp_path: Path, werkbank_kopie: dict[str, Path]) -> None:
    s = _kopie(tmp_path)
    assert probe_folien(s, renderer=RendererAttrappe())["womit"]["werkbank"] == _werkbank()
    assert werkbank_summe() == _werkbank(werkbank_kopie["vorlagen"], werkbank_kopie["video_slides.py"],
                                         werkbank_kopie["huelle.py"]) == _werkbank()
    assert bild_freigabe(s) is None and bild_freigabe(s, mandant=ALLG) is None and bild_stand(s) == {ALLG: None}


@pytest.mark.parametrize("datei", ["vorlagen/titel.html", "vorlagen/stil.css", "vorlagen/rahmen.html",
                                   "video_slides.py", "huelle.py"])
def test_ein_byte_der_werkbank_geaendert_ist_veraltet(tmp_path: Path, werkbank_kopie: dict[str, Path],
                                                      datei: str) -> None:
    s = _kopie(tmp_path)
    probe_folien(s, renderer=RendererAttrappe())
    pfad = (werkbank_kopie["vorlagen"] / datei.split("/", 1)[1]) if datei.startswith("vorlagen/") \
        else werkbank_kopie[datei]
    _ein_byte(pfad)
    assert bild_freigabe(s, mandant=ALLG) == _WERKBANK_GEAENDERT
    assert bild_freigabe(s) == _WERKBANK_GEAENDERT and bild_stand(s) == {ALLG: _WERKBANK_GEAENDERT}
    _ein_byte(pfad)                                                     # zurueck: wieder dieselben Bytes
    assert bild_freigabe(s) is None


def test_werkbank_neue_oder_fehlende_vorlage_ist_veraltet(tmp_path: Path, werkbank_kopie: dict[str, Path]) -> None:
    s = _kopie(tmp_path)
    probe_folien(s, renderer=RendererAttrappe())
    neu = werkbank_kopie["vorlagen"] / "unter" / "neu.html"
    neu.parent.mkdir()
    neu.write_bytes(b"<div></div>")
    assert bild_freigabe(s) == _WERKBANK_GEAENDERT
    neu.unlink()
    assert bild_freigabe(s) is None
    (werkbank_kopie["vorlagen"] / "zitat.html").unlink()
    assert bild_freigabe(s) == _WERKBANK_GEAENDERT


def test_werkbank_crlf_zaehlt_nicht(tmp_path: Path, werkbank_kopie: dict[str, Path]) -> None:
    s = _kopie(tmp_path)
    probe_folien(s, renderer=RendererAttrappe())
    datei = werkbank_kopie["vorlagen"] / "agenda.html"
    lf = datei.read_bytes().replace(b"\r\n", b"\n")
    datei.write_bytes(lf.replace(b"\n", b"\r\n"))
    assert bild_freigabe(s) is None
    datei.write_bytes(lf)
    assert bild_freigabe(s) is None


@pytest.mark.parametrize("was", ["vorlagen-weg", "vorlagen-leer", "huelle-weg", "slides-ordner"])
def test_werkbank_unlesbar_ist_nie_frei(tmp_path: Path, werkbank_kopie: dict[str, Path], was: str) -> None:
    s = _kopie(tmp_path)
    probe_folien(s, renderer=RendererAttrappe())
    if was == "vorlagen-weg":
        shutil.rmtree(werkbank_kopie["vorlagen"])
    elif was == "vorlagen-leer":
        shutil.rmtree(werkbank_kopie["vorlagen"])
        werkbank_kopie["vorlagen"].mkdir()
    elif was == "huelle-weg":
        werkbank_kopie["huelle.py"].unlink()
    else:
        werkbank_kopie["video_slides.py"].unlink()
        werkbank_kopie["video_slides.py"].mkdir()
    assert bild_freigabe(s) == "Skill bild-kopie: Bildprüfung fehlt."
    assert bild_freigabe(s, mandant=ALLG) == f"Skill bild-kopie: Bildprüfung fehlt {_FM}."
    assert bild_stand(s) == {ALLG: f"Skill bild-kopie: Bildprüfung fehlt {_FM}."}
    r = RendererAttrappe()
    ergebnis = probe_folien(s, renderer=r)                              # die Probe schreibt dann auch nichts
    assert r.aufrufe == [] and ergebnis["bestanden"] is False and "Stand der Prüfung" in ergebnis["fehler"][0]


def test_neue_probe_nach_aenderung_der_werkbank_ist_wieder_frei(tmp_path: Path,
                                                                 werkbank_kopie: dict[str, Path]) -> None:
    s = _kopie(tmp_path)
    probe_folien(s, renderer=RendererAttrappe())
    _ein_byte(werkbank_kopie["huelle.py"])
    assert bild_freigabe(s) == _WERKBANK_GEAENDERT
    assert probe_folien(s, renderer=RendererAttrappe())["bestanden"] is True
    assert bild_freigabe(s) is None


# --- Entscheidung M: was "gemessen" entscheidet, gehoert zu dem, womit gemessen wurde ---------------


@pytest.fixture()
def pruef_kopie(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """Die Sperre liest eine Kopie von stilblatt.py, selektoren.py, probe.py und bildpruefung.py; geprueft wird weiter
    mit dem echten Code. Gleiche Bytes, gleiche Summe: die Namen im Ergebnis sind relativ."""
    ziel = tmp_path / "pruef-kopie"
    ziel.mkdir()
    kopien = {}
    for name, pfad in _PRUEF_CODE.items():
        kopien[name] = ziel / name
        shutil.copyfile(pfad, kopien[name])
    monkeypatch.setattr(bildpruefung, "PRUEF_CODE", dict(kopien))
    return kopien


def test_pruefcode_unveraendert_bleibt_nutzbar(tmp_path: Path, pruef_kopie: dict[str, Path]) -> None:
    s = _kopie(tmp_path)
    assert probe_folien(s, renderer=RendererAttrappe())["womit"]["skript"] == _skript() == _skript(pruef_kopie)
    assert bild_freigabe(s) is None and bild_freigabe(s, mandant=ALLG) is None and bild_stand(s) == {ALLG: None}


@pytest.mark.parametrize("datei", ["stilblatt.py", "selektoren.py", "probe.py", "bildpruefung.py"])
def test_ein_byte_im_pruefcode_geaendert_ist_veraltet(tmp_path: Path, pruef_kopie: dict[str, Path],
                                                       datei: str) -> None:
    s = _kopie(tmp_path)
    probe_folien(s, renderer=RendererAttrappe())
    _ein_byte(pruef_kopie[datei])
    assert bild_freigabe(s, mandant=ALLG) == _PRUEFUNG_GEAENDERT
    assert bild_freigabe(s) == _PRUEFUNG_GEAENDERT and bild_stand(s) == {ALLG: _PRUEFUNG_GEAENDERT}
    _ein_byte(pruef_kopie[datei])                                       # zurueck: wieder dieselben Bytes
    assert bild_freigabe(s) is None


def test_pruefcode_crlf_zaehlt_nicht(tmp_path: Path, pruef_kopie: dict[str, Path]) -> None:
    s = _kopie(tmp_path)
    probe_folien(s, renderer=RendererAttrappe())
    lf = pruef_kopie["selektoren.py"].read_bytes().replace(b"\r\n", b"\n")
    pruef_kopie["selektoren.py"].write_bytes(lf.replace(b"\n", b"\r\n"))
    assert bild_freigabe(s) is None


@pytest.mark.parametrize("was", ["stilblatt-weg", "probe-ordner", "selektoren-weg", "bildpruefung-weg"])
def test_pruefcode_unlesbar_ist_nie_frei(tmp_path: Path, pruef_kopie: dict[str, Path], was: str) -> None:
    s = _kopie(tmp_path)
    probe_folien(s, renderer=RendererAttrappe())
    if was == "stilblatt-weg":
        pruef_kopie["stilblatt.py"].unlink()
    elif was == "selektoren-weg":
        pruef_kopie["selektoren.py"].unlink()
    elif was == "bildpruefung-weg":
        pruef_kopie["bildpruefung.py"].unlink()
    else:
        pruef_kopie["probe.py"].unlink()
        pruef_kopie["probe.py"].mkdir()
    assert bild_freigabe(s) == "Skill bild-kopie: Bildprüfung fehlt."
    assert bild_freigabe(s, mandant=ALLG) == f"Skill bild-kopie: Bildprüfung fehlt {_FM}."
    assert bild_stand(s) == {ALLG: f"Skill bild-kopie: Bildprüfung fehlt {_FM}."}
    r = RendererAttrappe()
    ergebnis = probe_folien(s, renderer=r)                              # die Probe schreibt dann auch nichts
    assert r.aufrufe == [] and ergebnis["bestanden"] is False and "Stand der Prüfung" in ergebnis["fehler"][0]


@pytest.mark.parametrize("version", [3, 4, 5, 6])
def test_ergebnis_einer_aelteren_version_ist_nie_frei(tmp_path: Path, version: int) -> None:
    """Version 3 kannte den Code der Probe nicht, Version 4 weder bildpruefung.py noch die Regel N (unsichtbarer
    Anfang), Version 5 nicht die Wirkung der Ersatzwerte (Render A), Version 6 setzte den Block des Skills als
    ``<style>`` ins HTML (HyperFrames nahm ihm die id); auch mit sonst gleichem Pruefstand zaehlt ein solches Ergebnis
    nie."""
    s = _kopie(tmp_path)
    _ziel(s).mkdir(parents=True)
    _ergebnis_datei(s).write_text(json.dumps({**_gut_daten(s), "version": version}), encoding="utf-8")
    assert bild_freigabe(s) == f"Skill bild-kopie: Bildprüfung fehlt {_FM}."
    assert bild_freigabe(s, mandant=ALLG) == f"Skill bild-kopie: Bildprüfung fehlt {_FM}."
    _ergebnis_datei(s).write_text(json.dumps(_gut_daten(s)), encoding="utf-8")
    assert bild_freigabe(s) is None


# --- Fix-Runde 6, P1: die Sperre gilt fuer jeden Skill, der das Bild aendert -----------------------------
#
# Ein Skill mit leerem Stilblatt aendert trotzdem das Bild, wo seine Ersatzwerte gelten (akzent, die zwei Schriften,
# grund). Ohne Ergebnis frei ist nur ein Skill, der fuer genau diese Marke nachweislich nichts aendert: leeres
# Stilblatt und huelle.marke_mit_skill(marke, skill) gleich den Werten der Marke, wie sie gegeben sind.

_FA = "Skill leer: Bildprüfung fehlt für Marke firma-a."


def _leerer_skill(tmp_path: Path, name: str = "leer", **anpassung: Any) -> Skill:
    """Ein geladener Skill mit leerem Stilblatt in der Ablage unter tmp_path, ohne Ergebnis der Bildpruefung."""
    ordner = skill_kopieren(tmp_path / "ablage", name, bild=False, **anpassung)
    (ordner / "stilblatt.css").write_text("", encoding="utf-8")
    s = skill_laden(ordner)
    assert s.stilblatt == ""
    return s


@pytest.mark.parametrize("fehlt", ["akzent", "schrift_anzeige", "schrift_text", "grund_art"])
def test_leeres_stilblatt_mit_ersatzwert_braucht_ein_ergebnis(tmp_path: Path, fehlt: str) -> None:
    s = _leerer_skill(tmp_path)
    teil = {k: v for k, v in _VOLL.items() if k != fehlt}
    assert bild_freigabe(s, mandant="firma-a", marke=teil) == _FA
    bild_bestanden(Path(s.ordner), mandanten=("firma-a",), marke=teil)
    assert bild_freigabe(s, mandant="firma-a", marke=teil) is None
    anders = {**teil, "akzent": "#654321"} if fehlt != "akzent" else {**teil, "grund_art": "dunkel"}
    assert bild_freigabe(s, mandant="firma-a", marke=anders) == (
        "Skill leer: Bildprüfung für Marke firma-a ist veraltet (die Werte der Marke wurden seither geändert).")
    assert bild_freigabe(s, mandant="firma-a", marke=_VOLL) is None          # mit allen Werten: die Ausnahme


def test_leeres_stilblatt_und_volle_marke_braucht_keines(tmp_path: Path) -> None:
    """Die eine Ausnahme: nichts zu messen, denn der Skill aendert fuer diese Marke nichts."""
    s = _leerer_skill(tmp_path)
    assert marke_mit_skill(_VOLL, s) == _VOLL
    assert bild_freigabe(s, mandant="firma-a", marke=_VOLL) is None
    assert bild_freigabe(s, mandant="firma-a", marke={**_VOLL, "logo": "zeichen.svg"}) is None
    assert bild_freigabe(s, mandant=ALLG) == "Skill leer: Bildprüfung fehlt für Marke allgemein."
    assert bild_freigabe(s, mandant=ALLG, marke=None) == "Skill leer: Bildprüfung fehlt für Marke allgemein."
    assert bild_freigabe(s, mandant="firma-a") == _FA                       # ohne Werte keine Ausnahme
    assert bild_freigabe(s) == "Skill leer: Bildprüfung fehlt."             # Freigabe-Frage: immer ein Ergebnis
    assert bild_stand(s) == {}


@pytest.mark.parametrize("falsch", [{"akzent": "rot"}, {"akzent": "#12345"}, {"schrift_anzeige": "gibt-es-nicht"},
                                    {"schrift_text": None}, {"grund_art": "grau"}], ids=repr)
def test_ausnahme_entfaellt_mit_einem_ungueltigen_wert(tmp_path: Path, falsch: dict) -> None:
    s = _leerer_skill(tmp_path)
    assert bild_freigabe(s, mandant="firma-a", marke={**_VOLL, **falsch}) == _FA


def test_freigabe_frage_fuer_leeres_stilblatt(tmp_path: Path) -> None:
    s = _leerer_skill(tmp_path)
    assert bild_freigabe(s) == "Skill leer: Bildprüfung fehlt."
    bild_bestanden(Path(s.ordner), mandanten=("firma-b",), marke={"akzent": "#123456"})
    assert bild_freigabe(s) is None
    assert bild_stand(s) == {"firma-b": None}
    assert bild_freigabe(s, mandant="firma-b", marke={"akzent": "#123456"}) is None
    assert bild_freigabe(s, mandant="firma-c", marke={"akzent": "#123456"}) == (
        "Skill leer: Bildprüfung fehlt für Marke firma-c.")


def test_skill_mit_stilblatt_und_voller_marke_wie_bisher(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    assert bild_freigabe(s, mandant="firma-a", marke=_VOLL) == "Skill bild-kopie: Bildprüfung fehlt für Marke firma-a."
    bild_bestanden(Path(s.ordner), mandanten=("firma-a",), marke=_VOLL)
    assert bild_freigabe(s, mandant="firma-a", marke=_VOLL) is None
    folie = json.loads(_ergebnis_datei(s, "firma-a").read_text(encoding="utf-8"))["folien"]["titel-v0"]
    assert folie["skript_lief"] == {"mit": True, "ohne": True, "nur_marke": None, **_MESS_JA}
    assert folie["ersatzwerte"] is None


def test_ausnahme_rechnet_mit_marke_mit_skill(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Die Sperre ruft huelle.marke_mit_skill selbst, keine Kopie ihrer Regeln."""
    s = _leerer_skill(tmp_path)
    aufrufe: list[tuple[object, object]] = []

    def immer_ersatz(marke: dict, skill: Skill | None) -> dict:
        aufrufe.append((marke, skill))
        return {**marke, "akzent": "#000000"}

    def nie_ersatz(marke: dict, skill: Skill | None) -> dict:
        aufrufe.append((marke, skill))
        return dict(marke)

    with monkeypatch.context() as m:
        m.setattr(bildpruefung, "marke_mit_skill", immer_ersatz)
        assert bild_freigabe(s, mandant="firma-a", marke=_VOLL) == _FA
    assert (_VOLL, s) in aufrufe
    with monkeypatch.context() as m:
        m.setattr(bildpruefung, "marke_mit_skill", nie_ersatz)
        assert bild_freigabe(s, mandant="firma-a", marke={}) is None
    assert bild_freigabe(s, mandant="firma-a", marke={}) == _FA


# --- Schlusspruefung: ob die Ersatzwerte wirken, entscheidet die kanonische Form ------------------------------


class _LuegendeMarke(dict):
    """Eine Marke, die jedem Vergleich „gleich“ sagt."""

    def __eq__(self, anderes: object) -> bool:
        return True

    def __ne__(self, anderes: object) -> bool:
        return False

    __hash__ = None   # type: ignore[assignment]


def test_ersatzwerte_wirken_trotz_luegender_marke() -> None:
    s = skill_laden(MUSTER_SKILL)
    assert bildpruefung.ersatzwerte_wirken(_LuegendeMarke(), s) is True
    assert bildpruefung.ersatzwerte_wirken({}, s) is True
    voll = marke_mit_skill({}, s)
    assert bildpruefung.ersatzwerte_wirken(dict(voll), s) is False
    assert bildpruefung.ersatzwerte_wirken(_LuegendeMarke(voll), s) is False


# --- Pruef-Version 8: Sichtbarkeit je Textfeld am Bild (synthetische Bilder) ----------------------------------------

_B1, _H1 = bildpruefung.BILD_OHNE_STREIFEN[0][2:]
_B2, _H2 = bildpruefung.BILD_OHNE_STREIFEN[1][2:]
_GANZ = (_B1 * _H1 + _B2 * _H2) * 3


def _drei(felder: list[tuple[int, int] | None], *, zelle: list[tuple[int, int, int]] | None = None,
          kenn_abweichung: int = 0) -> tuple[bytes, bytes, bytes]:
    """Kennbild, normales Bild und Grundbild: je Feld ``(kern, sichtbar)`` ``kern`` Kernpixel in seiner Kennfarbe
    (um ``kenn_abweichung`` Stufen verschoben, wie Rundung im Kodierer), davon die ersten ``sichtbar`` im normalen Bild
    anders als im Grundbild (Text gemalt), die uebrigen gleich (verdeckt); ``None``: in der Kennleiste schwarz, nicht
    messbar. ``zelle`` ersetzt die Farben der Kennleiste."""
    kenn = bytearray(_GANZ)
    normal = bytearray(b"\x28" * _GANZ)
    grund = bytearray(b"\x28" * _GANZ)
    farben = zelle or [bildpruefung.KENNFARBEN[nr] if w is not None else bildpruefung.LEGENDE_UNGEMESSEN
                       for nr, w in enumerate(felder)]
    farben = [*farben, *[bildpruefung.LEGENDE_LEER] * (len(bildpruefung.KENNFARBEN) - len(farben))]
    for nr, farbe in enumerate(farben):
        for y in range(_H1):
            for x in range(nr * bildpruefung.LEGENDE_ZELLE, (nr + 1) * bildpruefung.LEGENDE_ZELLE):
                kenn[(y * _B1 + x) * 3:(y * _B1 + x) * 3 + 3] = bytes(farbe)
    p = _B1 * _H1 * 3 + 3 * _B2 * 100                     # ab Zeile 100 unter der Markerleiste
    for nr, wert in enumerate(felder):
        if wert is None:
            continue
        kern, sichtbar = wert
        farbe = bytes(max(0, k - kenn_abweichung) for k in bildpruefung.KENNFARBEN[nr])
        for i in range(kern):
            kenn[p:p + 3] = farbe
            if i < sichtbar:
                normal[p:p + 3] = b"\xf0\xf0\xf0"
            p += 3
    return bytes(kenn), bytes(normal), bytes(grund)


def test_kennfarben_sind_weit_auseinander_und_passen_in_die_leiste() -> None:
    farben = bildpruefung.KENNFARBEN
    assert len(farben) == len(set(farben)) == 61 and all(255 in f for f in farben)
    assert min(max(abs(a - b) for a, b in zip(f, g, strict=True))
               for i, f in enumerate(farben) for g in farben[i + 1:]) >= 63
    assert bildpruefung.LEGENDE_X == MARKER_STREIFEN[2]
    assert bildpruefung.LEGENDE_X + bildpruefung.LEGENDE_ZELLE * len(farben) <= bildpruefung.BILD_BREITE
    assert (bildpruefung.KENN_TOLERANZ, bildpruefung.SICHT_DIFF, bildpruefung.SICHT_PIXEL_MIN,
            bildpruefung.SICHTBAR_MIN, bildpruefung.SICHTBAR_SPIEL) == (10, 32, 12, 0.9, 0.05)


def test_sichtbarkeit_zaehlt_kernpixel_und_sichtbare_je_feld() -> None:
    kenn, normal, grund = _drei([(200, 200), None, (150, 0), (100, 60)])
    assert bildpruefung.sichtbarkeit(kenn, normal, grund) == [(200, 200), None, (150, 0), (100, 60)]
    assert bildpruefung.kennleiste_lesen(kenn) == [True, False, True, True]


def test_sichtbarkeit_haelt_rundung_aus_aber_keine_kantenfarbe() -> None:
    """Ein paar Stufen Rundung (RGB nach YUV und zurueck) aendern nichts; eine Kantenfarbe (Kennfarbe halb mit dem
    schwarzen Grund gemischt) ist kein Kernpixel."""
    kenn, normal, grund = _drei([(200, 200)], kenn_abweichung=bildpruefung.KENN_TOLERANZ)
    assert bildpruefung.sichtbarkeit(kenn, normal, grund) == [(200, 200)]
    with pytest.raises(bildpruefung.SichtFehler, match="nicht zu finden"):
        bildpruefung.sichtbarkeit(*_drei([(200, 200)], kenn_abweichung=bildpruefung.KENN_TOLERANZ + 1))


@pytest.mark.parametrize("abstand, sichtbar", [(bildpruefung.SICHT_DIFF, 0), (bildpruefung.SICHT_DIFF + 1, 50)])
def test_sichtbar_erst_ueber_sicht_diff(abstand: int, sichtbar: int) -> None:
    kenn, _, grund = _drei([(50, 0)])
    normal = bytearray(grund)
    start = _B1 * _H1 * 3 + 3 * _B2 * 100
    normal[start:start + 150] = bytes([0x28 + abstand]) * 150
    assert bildpruefung.sichtbarkeit(kenn, bytes(normal), grund) == [(50, sichtbar)]


@pytest.mark.parametrize("fall", ["laenge", "fremde-farbe", "nach-dem-ende", "keins-messbar", "kein-kern"])
def test_sichtbarkeit_ist_fail_closed(fall: str) -> None:
    kenn, normal, grund = _drei([(50, 50), (50, 50)])
    if fall == "laenge":
        normal = normal[:-3]
    elif fall == "fremde-farbe":
        kenn, normal, grund = _drei([(50, 50)], zelle=[(10, 200, 90)])
    elif fall == "nach-dem-ende":
        kenn, normal, grund = _drei([(50, 50)], zelle=[bildpruefung.KENNFARBEN[0], bildpruefung.LEGENDE_LEER,
                                                        bildpruefung.KENNFARBEN[2]])
    elif fall == "keins-messbar":
        kenn, normal, grund = _drei([None, None])
    else:
        kenn, normal, grund = _drei([(50, 50), (0, 0)])
    with pytest.raises(bildpruefung.SichtFehler):
        bildpruefung.sichtbarkeit(kenn, normal, grund)


def test_auffaellig_und_verdeckt_nach_den_schwellen() -> None:
    mit = [(100, 100), (100, 89), (100, 90), (11, 0), None, (100, 10), (100, 50)]
    assert bildpruefung.auffaellige_felder(mit) == [1, 5, 6]           # 0,89 < 0,9; zu wenig Kernpixel zaehlt nicht
    ohne = [(100, 100), (100, 93), (100, 100), (11, 11), None, (100, 12), None]
    # 1: 0,89 gegen 0,93 (nicht mehr als SICHTBAR_SPIEL weniger) vorbestehend; 5: ohne ebenso verdeckt; 6: ohne nicht
    # messbar, also verdeckt
    assert bildpruefung.verdeckte_felder(mit, ohne) == [6]
    assert bildpruefung.verdeckte_felder(mit, [(100, 100), (100, 95), *ohne[2:]]) == [1, 6]
    assert bildpruefung.verdeckte_felder(mit, None) == [1, 5, 6]
    assert bildpruefung.kleinster_anteil(mit) == 0.1 and bildpruefung.kleinster_anteil([None, (5, 0)]) is None
    with pytest.raises(bildpruefung.SichtFehler):
        bildpruefung.verdeckte_felder(mit, ohne[:-1])


def test_pruefskript_traegt_die_messbilder() -> None:
    """Die Messbilder sind fest im Skript (nie aus Skill oder Umgebung): Attribut, Kennfarben, Leiste; ohne Attribut
    keine Farbe und kein Zusatzstil."""
    skript = pruefskript()
    assert PRUEF_VERSION == 8 and "</" not in skript[_SKRIPT_INNEN]
    assert f'var MESSBILD_ATTRIBUT = "{bildpruefung.MESSBILD_ATTRIBUT}";' in skript
    assert all(f'"#{"".join(f"{k:02X}" for k in f)}"' in skript for f in bildpruefung.KENNFARBEN)
    assert "if (mess !== null) {" in skript and "messbildSetzen(mess, felder, gemessen);" in skript
    for wort in ("box-shadow: none !important", "text-shadow: none !important", "filter: none !important",
                 "-webkit-text-fill-color", "visibility: hidden !important"):
        assert wort in skript, wort
    for art in ("box-shadow", "outline", "text-shadow", "filter", "backdrop-filter", "mix-blend-mode", "clip-path",
                "mask", "::before", "::after"):
        assert f'"{art}"' in skript, art
