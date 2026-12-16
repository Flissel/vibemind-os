"""Bildpruefung der Probe-Folien (zweite Stufe nach der Textpruefung des Stilblatts) und Sperre beim Zuordnen.

Kein Modell, kein Netz, kein Rendern und kein Kindprozess: jeder Probe-Test nutzt ``RendererAttrappe``, die leere
Dateien schreibt und Markerleiste und Rahmen-Bereiche aus Tabellen liefert. Das Pruefskript im Browser kann hier nur
nach seinem Aufbau geprueft werden. Probe-Dateien entstehen nur in Kopien des Muster-Skills unter ``tmp_path``.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from spaces.marketing.claw import video_slides
from spaces.marketing.workers import video_rendern
from spaces.marketing.workers.video_rendern import RenderFehler
from spaces.video.regie.skills import ablage, probe
from spaces.video.regie.skills.auftrag import Auftrag
from spaces.video.regie.skills.bildpruefung import (MARKER, MARKER_STREIFEN, PRUEF_VERSION, RAHMEN_ANTEIL_MAX,
                                                    RAHMEN_BEREICHE, RAHMEN_KANAL_TOLERANZ, bereich_gleich,
                                                    bild_freigabe, ist_gesetzt, pruefskript)
from spaces.video.regie.skills.huelle import marke_mit_skill
from spaces.video.regie.skills.probe import STANDBILD_BEI_S, probe_folien, probe_html
from spaces.video.regie.skills.skill import GEPRUEFTE_DATEIEN, MUSTER_SKILL, Skill, skill_laden
from spaces.video.regie.skills.stilblatt import ERLAUBTE_KLASSEN, KONTRAST_MIN
from spaces.video.regie.skills.zuordnung import (Zuordnung, ZuordnungFehler, aussehen_waehlen, freigegebene_skills,
                                                 nicht_nutzbar, stand_hindernis, zuordnen)
from spaces.video.tests.regie_skill_hilfe import MAGENTA, RendererAttrappe, bild_bestanden, skill_kopieren

FREI = "freigegeben"
VORLAGEN = list(video_slides.VORLAGEN)
_SKRIPT_INNEN = slice(len("<script>"), -len("</script>"))


@pytest.fixture(autouse=True)
def _kein_kindprozess(monkeypatch: pytest.MonkeyPatch) -> None:
    """Jeder Versuch, einen Kindprozess zu starten, laesst den Test scheitern."""
    def verboten(*args: object, **kwargs: object) -> None:
        raise AssertionError("Test startet einen Kindprozess")

    monkeypatch.setattr(subprocess, "Popen", verboten)
    monkeypatch.setattr(subprocess, "run", verboten)


def _kopie(tmp_path: Path, name: str = "bild-kopie", **anpassung: Any) -> Skill:
    """Ein Skill in der Ablage unter tmp_path, noch ohne Probe (die Probe schreibt ihr Ergebnis selbst)."""
    return skill_laden(skill_kopieren(tmp_path / "ablage", name, bild=False, **anpassung))


def _ergebnis_datei(s: Skill) -> Path:
    return Path(s.ordner) / "probe" / "ergebnis.json"


def _gut(v: str) -> dict:
    return {"bild": f"probe/{v}.png", "ueberlauf": False, "ausserhalb": False, "verdeckt": False, "kontrast": False,
            "rahmen_gleich": True, "skript_lief": True}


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


def test_pruefsumme_ohne_herkunft_und_probe(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "summe", stand="entwurf", bild=False)
    basis = skill_laden(ordner).pruefsumme
    _aendern(ordner / "herkunft.json", '"entwurf"', '"freigegeben"')
    (ordner / "probe").mkdir()
    (ordner / "probe" / "titel.png").write_bytes(b"png")
    bild_bestanden(ordner)
    assert skill_laden(ordner).stand == FREI and skill_laden(ordner).pruefsumme == basis


# --- Marker und Bereiche ----------------------------------------------------------------------


def test_konstanten() -> None:
    assert PRUEF_VERSION == 1
    assert MARKER == {"ueberlauf": (12, 12), "ausserhalb": (36, 12), "verdeckt": (60, 12), "kontrast": (84, 12),
                      "lief": (108, 12)}
    assert MARKER_STREIFEN == (0, 0, 120, 24)
    assert (RAHMEN_KANAL_TOLERANZ, RAHMEN_ANTEIL_MAX) == (8, 0.001)
    assert "probe-marker" not in ERLAUBTE_KLASSEN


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
    for name, (x, y) in MARKER.items():
        assert mx <= x - 12 and x + 12 <= mx + mb and my <= y - 12 and y + 12 <= my + mh, name


# --- das Pruefskript (nur nach Aufbau pruefbar) -----------------------------------------------


def test_pruefskript_setzt_grenze_aus_task_2() -> None:
    skript = pruefskript()
    assert str(KONTRAST_MIN) in skript and "__" not in skript
    assert "probe-marker" in skript and "2147483647" in skript
    assert "http" not in skript.lower() and "://" not in skript and "url(" not in skript and "@import" not in skript
    assert skript == pruefskript() and probe.pruefskript() == skript


def test_pruefskript_ist_ein_lesbares_skript() -> None:
    skript = pruefskript()
    assert skript.startswith("<script>") and skript.endswith("</script>")
    innen = skript[_SKRIPT_INNEN]
    assert "</" not in innen and "<!--" not in innen and "<script" not in innen
    assert innen.count("\n") > 80                               # mehrzeilig, mit Kommentaren, nicht verdichtet
    assert innen.count("(") == innen.count(")") and innen.count("{") == innen.count("}")
    assert innen.count("[") == innen.count("]")
    assert "document.fonts.ready" in innen and '"use strict"' in innen


def test_pruefskript_misst_den_endzustand() -> None:
    innen = pruefskript()[_SKRIPT_INNEN]
    for teil in ("animation-duration:0s!important", "animation-delay:0s!important",
                 "animation-iteration-count:1!important", "animation-play-state:running!important",
                 "transition:none!important", "pointer-events:auto!important"):
        assert teil in innen, teil
    assert "animation:none" not in innen.replace(" ", "") and "transform:none" not in innen.replace(" ", "")
    assert "getComputedStyle" in innen and ".remove()" in innen


def test_pruefskript_aufbau_der_messung() -> None:
    innen = pruefskript()[_SKRIPT_INNEN]
    assert "elementsFromPoint" in innen and "elementFromPoint(" not in innen
    assert "try {" in innen and "catch (" in innen and "finally {" in innen
    assert "#FF00FF" in innen and "#00FF00" in innen and 'pointer-events:none' in innen
    assert 'getElementById("szene")' in innen
    for name, (x, _) in MARKER.items():
        assert f'"{name}": {x}' in innen, name
    # dieselben Klassen wie in Task 7 fuer den Ueberlauf
    for klasse in (".schritt", ".bewegung", ".inhalt", ".kopf", ".unter", ".zahlzeile", ".zitat", ".von",
                   ".punkte li", ".spalte", ".agenda li", ".codekarte", ".ausgang", ".bildschirm"):
        assert klasse in innen, klasse
    assert "backgroundImage" in innen and "visibility" in innen and "opacity" in innen
    # "lief" wird zuletzt gesetzt: nach der Schleife ueber die Befunde
    assert innen.rindex('"lief"') > innen.index("BEFUNDE.forEach")


@pytest.mark.parametrize("vorlage", VORLAGEN)
def test_probe_html_traegt_das_pruefskript(vorlage: str) -> None:
    html = probe_html(vorlage, skill_laden(MUSTER_SKILL))
    assert html.count(pruefskript()) == 1 and html.index(pruefskript()) < html.index("</body>")
    assert html.count("</body>") == 1


# --- Probe mit und ohne Stilblatt -------------------------------------------------------------


def _erwartete_aufrufe(s: Skill, vorlagen: list[str], ohne: bool = True) -> list[tuple]:
    aufrufe: list[tuple] = []
    for v in vorlagen:
        aufrufe += [("rendern", v, "mit"),
                    ("standbild", v, "mit", STANDBILD_BEI_S, Path(s.ordner) / "probe" / f"{v}.png"),
                    ("bereich", v, "mit", STANDBILD_BEI_S, MARKER_STREIFEN),
                    *[("bereich", v, "mit", STANDBILD_BEI_S, b) for b in RAHMEN_BEREICHE]]
        if ohne:
            aufrufe += [("rendern", v, "ohne"), ("bereich", v, "ohne", STANDBILD_BEI_S, MARKER_STREIFEN),
                        *[("bereich", v, "ohne", STANDBILD_BEI_S, b) for b in RAHMEN_BEREICHE]]
    return aufrufe


def test_probe_rendert_mit_und_ohne(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    r = RendererAttrappe()
    ergebnis = probe_folien(s, renderer=r)
    assert len([a for a in r.aufrufe if a[0] == "rendern"]) == 18
    assert r.aufrufe == _erwartete_aufrufe(s, VORLAGEN)
    assert ergebnis == {"skill": "bild-kopie", "version": PRUEF_VERSION, "pruefsumme": s.pruefsumme,
                        "bestanden": True, "folien": {v: _gut(v) for v in VORLAGEN}, "fehler": [], "hinweise": []}
    assert json.loads(_ergebnis_datei(s).read_text(encoding="utf-8")) == ergebnis
    assert sorted(p.name for p in (Path(s.ordner) / "probe").iterdir()) == sorted(
        [f"{v}.png" for v in VORLAGEN] + ["ergebnis.json"])               # der Render ohne Skill laesst kein Bild
    assert bild_freigabe(s) is None
    _muster_nicht_beschrieben()


def test_render_ohne_ist_dieselbe_folie_ohne_stilblatt(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    r = RendererAttrappe()
    marke = {"akzent": "#123456"}
    probe_folien(s, renderer=r, marke=marke)
    for v in VORLAGEN:
        mit, ohne = r.bauordner[(v, "mit")], r.bauordner[(v, "ohne")]
        assert mit["html"] == probe_html(v, s, marke)
        assert ohne["html"] == probe_html(v, None, marke_mit_skill(marke, s))
        assert ohne["html"] == mit["html"].replace(f"\n/* skill: {s.name} */\n{s.stilblatt}\n", "", 1)
        assert ohne["schriften"] == mit["schriften"] and mit["ordner"] != ohne["ordner"]
        assert not mit["ordner"].exists() and not ohne["ordner"].exists()


def test_ergebnis_json_form(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    ergebnis = probe_folien(s, renderer=RendererAttrappe(befunde={("code", "mit"): {"kontrast"},
                                                                  ("code", "ohne"): {"kontrast"}}))
    roh = _ergebnis_datei(s).read_bytes()
    assert roh == (json.dumps(ergebnis, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    daten = json.loads(roh)
    assert list(daten) == ["skill", "version", "pruefsumme", "bestanden", "folien", "fehler", "hinweise"]
    assert list(daten["folien"]) == VORLAGEN
    assert all(list(f) == ["bild", "ueberlauf", "ausserhalb", "verdeckt", "kontrast", "rahmen_gleich", "skript_lief"]
               for f in daten["folien"].values())
    assert b"\r" not in roh and str(tmp_path).encode("utf-8") not in roh
    assert str(tmp_path.as_posix()).encode("utf-8") not in roh
    assert os.environ.get("COMPUTERNAME", "\0").encode() not in roh
    probe_folien(s, renderer=RendererAttrappe(befunde={("code", "mit"): {"kontrast"}, ("code", "ohne"): {"kontrast"}}))
    assert _ergebnis_datei(s).read_bytes() == roh


def test_ohne_stilblatt_nur_einmal(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path / "ablage", "ohne-blatt", bild=False)
    (ordner / "stilblatt.css").write_text("  \n", encoding="utf-8")
    s = skill_laden(ordner)
    r = RendererAttrappe(befunde={("titel", "mit"): {"ausserhalb", "verdeckt", "kontrast"}}, rahmen_anders={"zahl"})
    ergebnis = probe_folien(s, renderer=r)
    assert len([a for a in r.aufrufe if a[0] == "rendern"]) == 9
    assert r.aufrufe == _erwartete_aufrufe(s, VORLAGEN, ohne=False)
    assert ergebnis["fehler"] == [] and ergebnis["hinweise"] == [] and ergebnis["bestanden"] is True
    assert ergebnis["folien"]["titel"] == {**_gut("titel"), "ausserhalb": True, "verdeckt": True, "kontrast": True,
                                           "rahmen_gleich": None}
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
    befunde = {("zitat", "mit"): {"ueberlauf", "verdeckt"}}            # keine weitere Aussage zu dieser Folie
    r = RendererAttrappe(befunde=befunde, ohne_lauf={("zitat", art) for art in arten}, rahmen_anders={"zitat"})
    ergebnis = probe_folien(s, renderer=r)
    assert ergebnis["fehler"] == ["Probe-Folie zitat: Das Prüfskript lief nicht."]
    assert ergebnis["hinweise"] == [] and ergebnis["bestanden"] is False
    assert ergebnis["folien"]["zitat"] == {"bild": "probe/zitat.png", "ueberlauf": None, "ausserhalb": None,
                                           "verdeckt": None, "kontrast": None, "rahmen_gleich": None,
                                           "skript_lief": False}
    assert all(ergebnis["folien"][v] == _gut(v) for v in VORLAGEN if v != "zitat")
    assert bild_freigabe(s) == ("Skill bild-kopie: Bildprüfung nicht bestanden: "
                                "Probe-Folie zitat: Das Prüfskript lief nicht.")


def test_skript_lief_nicht_ohne_stilblatt(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path / "ablage", "ohne-blatt", bild=False)
    (ordner / "stilblatt.css").write_text("", encoding="utf-8")
    ergebnis = probe_folien(skill_laden(ordner), renderer=RendererAttrappe(ohne_lauf={("code", "mit")}))
    assert ergebnis["fehler"] == ["Probe-Folie code: Das Prüfskript lief nicht."] and ergebnis["bestanden"] is False


# --- Befunde nur mit Stilblatt ----------------------------------------------------------------


_SAETZE = {"ausserhalb": "Probe-Folie {v}: Das Stilblatt schiebt Text aus dem Bild.",
           "verdeckt": "Probe-Folie {v}: Das Stilblatt verdeckt Text.",
           "kontrast": "Probe-Folie {v}: Das Stilblatt senkt den Kontrast unter {k:g}."}


@pytest.mark.parametrize("befund", ["ausserhalb", "verdeckt", "kontrast"])
def test_befund_nur_mit_stilblatt_ist_fehler(tmp_path: Path, befund: str) -> None:
    s = _kopie(tmp_path)
    ergebnis = probe_folien(s, renderer=RendererAttrappe(befunde={("vergleich", "mit"): {befund}}))
    assert ergebnis["fehler"] == [_SAETZE[befund].format(v="vergleich", k=KONTRAST_MIN)]
    assert ergebnis["hinweise"] == [] and ergebnis["bestanden"] is False
    assert ergebnis["folien"]["vergleich"] == {**_gut("vergleich"), befund: True}

    s2 = _kopie(tmp_path, "zweite")
    beide = {("vergleich", "mit"): {befund}, ("vergleich", "ohne"): {befund}}
    ergebnis = probe_folien(s2, renderer=RendererAttrappe(befunde=beide))
    assert ergebnis["fehler"] == [] and ergebnis["bestanden"] is True
    assert ergebnis["hinweise"] == [f"Probe-Folie vergleich: {befund} auch ohne Stilblatt."]

    s3 = _kopie(tmp_path, "dritte")
    ergebnis = probe_folien(s3, renderer=RendererAttrappe(befunde={("vergleich", "ohne"): {befund}}))
    assert ergebnis["fehler"] == [] and ergebnis["hinweise"] == [] and ergebnis["bestanden"] is True


def test_kontrast_satz_nennt_die_grenze(tmp_path: Path) -> None:
    ergebnis = probe_folien(_kopie(tmp_path), renderer=RendererAttrappe(befunde={("zahl", "mit"): {"kontrast"}}))
    assert ergebnis["fehler"] == ["Probe-Folie zahl: Das Stilblatt senkt den Kontrast unter 4.5."]


def test_ueberlauf_auch_ohne_bleibt_fehler(tmp_path: Path) -> None:
    beide = {("agenda", "mit"): {"ueberlauf"}, ("agenda", "ohne"): {"ueberlauf"}}
    ergebnis = probe_folien(_kopie(tmp_path), renderer=RendererAttrappe(befunde=beide))
    assert ergebnis["fehler"] == ["Probe-Folie agenda: Text läuft über."] and ergebnis["bestanden"] is False
    ergebnis = probe_folien(_kopie(tmp_path, "zwei"),
                            renderer=RendererAttrappe(befunde={("agenda", "ohne"): {"ueberlauf"}}))
    assert ergebnis["fehler"] == [] and ergebnis["bestanden"] is True


def test_mehrere_befunde_einer_folie_in_fester_reihenfolge(tmp_path: Path) -> None:
    alle = {"ueberlauf", "ausserhalb", "verdeckt", "kontrast"}
    ergebnis = probe_folien(_kopie(tmp_path), renderer=RendererAttrappe(befunde={("titel", "mit"): alle},
                                                                       rahmen_anders={"titel"}))
    assert ergebnis["fehler"] == ["Probe-Folie titel: Text läuft über.",
                                  _SAETZE["ausserhalb"].format(v="titel"), _SAETZE["verdeckt"].format(v="titel"),
                                  _SAETZE["kontrast"].format(v="titel", k=KONTRAST_MIN),
                                  "Probe-Folie titel: Das Stilblatt verändert den Marken-Rahmen."]


# --- Rahmen -----------------------------------------------------------------------------------


def test_rahmen_veraendert(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    ergebnis = probe_folien(s, renderer=RendererAttrappe(rahmen_anders={"stichpunkte"}))
    assert ergebnis["fehler"] == ["Probe-Folie stichpunkte: Das Stilblatt verändert den Marken-Rahmen."]
    assert ergebnis["bestanden"] is False and ergebnis["folien"]["stichpunkte"]["rahmen_gleich"] is False
    assert bild_freigabe(s).startswith("Skill bild-kopie: Bildprüfung nicht bestanden: Probe-Folie stichpunkte:")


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
    probe_ordner = Path(s.ordner) / "probe"
    assert sorted(p.name for p in probe_ordner.glob("*.png")) == sorted(f"{v}.png" for v in VORLAGEN if v != vorlage)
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
    assert bild_freigabe(s).startswith("Skill bild-kopie: Bildprüfung nicht bestanden: Probe-Folie agenda:")


@pytest.mark.parametrize("ausnahme", [RenderFehler("Bereich kaputt"), OSError(5, "E/A")], ids=["renderfehler", "os"])
@pytest.mark.parametrize("art", ["mit", "ohne"])
def test_marker_lesen_scheitert(tmp_path: Path, ausnahme: Exception, art: str) -> None:
    s = _kopie(tmp_path)
    _nur_diese_folie(s, probe_folien(s, renderer=RendererAttrappe(ausnahme=("bereich", "zahl", ausnahme, art))),
                     "zahl")


_ODD = {
    "zu-kurz": b"\x00" * 10,
    "zu-lang": b"\x00" * (120 * 24 * 3 + 3),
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
    assert not _ergebnis_datei(s).exists() and bild_freigabe(s) == "Skill bild-kopie: Bildprüfung fehlt."


def test_ohne_hyperframes_kein_ergebnis_und_das_alte_bleibt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    s = _kopie(tmp_path)
    werkbank = tmp_path / "werkbank"
    werkbank.mkdir()
    monkeypatch.setattr(video_rendern, "WERKBANK", werkbank)
    monkeypatch.setattr(video_rendern, "eingerichtet", lambda: False)
    ergebnis = probe_folien(s)
    assert ergebnis == {"skill": "bild-kopie", "version": PRUEF_VERSION, "pruefsumme": s.pruefsumme,
                        "bestanden": False, "folien": {}, "fehler": ["HyperFrames ist nicht eingerichtet."],
                        "hinweise": []}
    assert not (Path(s.ordner) / "probe").exists() and not (werkbank / "renders").exists()

    alt = bild_bestanden(s.ordner).read_bytes()
    probe_folien(s)
    assert _ergebnis_datei(s).read_bytes() == alt
    assert bild_freigabe(s) is None                    # gebunden an die Pruefsumme: gilt nur fuer genau diese Fassung
    (Path(s.ordner) / "stilblatt.css").write_text(s.stilblatt + "\n.kopf { font-style: italic; }\n",
                                                  encoding="utf-8")
    assert bild_freigabe(skill_laden(s.ordner)).endswith("ist veraltet (der Skill wurde seit der Probe geändert).")


# --- Sperre: bild_freigabe --------------------------------------------------------------------


def test_freigabe_fehlt_veraltet_nicht_bestanden(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    assert bild_freigabe(s) == "Skill bild-kopie: Bildprüfung fehlt."
    datei = bild_bestanden(s.ordner)
    assert bild_freigabe(s) is None

    daten = json.loads(datei.read_text(encoding="utf-8"))
    datei.write_text(json.dumps({**daten, "bestanden": False, "fehler": ["Probe-Folie zitat: Das Stilblatt "
                                                                         "verdeckt Text.", "zweiter"]}),
                     encoding="utf-8")
    assert bild_freigabe(s) == ("Skill bild-kopie: Bildprüfung nicht bestanden: Probe-Folie zitat: Das Stilblatt "
                                "verdeckt Text.")
    datei.write_text(json.dumps({**daten, "bestanden": False, "fehler": ["x" * 300]}), encoding="utf-8")
    satz = bild_freigabe(s)
    assert satz.startswith("Skill bild-kopie: Bildprüfung nicht bestanden: x")
    assert len(satz) == len("Skill bild-kopie: Bildprüfung nicht bestanden: ") + 200 and satz.endswith("…")

    datei.write_text("kein json", encoding="utf-8")
    assert bild_freigabe(s) == "Skill bild-kopie: Bildprüfung fehlt."

    bild_bestanden(s.ordner)
    (Path(s.ordner) / "stilblatt.css").write_text(s.stilblatt + " ", encoding="utf-8")
    geaendert = skill_laden(s.ordner)
    assert bild_freigabe(geaendert) == ("Skill bild-kopie: Bildprüfung ist veraltet (der Skill wurde seit der Probe "
                                        "geändert).")
    assert bild_freigabe(s) is None                     # der alte Stand hat seine Probe


@pytest.mark.parametrize("stilblatt", ["", " ", "\n\t \n"])
def test_leeres_stilblatt_braucht_keine_bildpruefung(tmp_path: Path, stilblatt: str) -> None:
    s = dataclasses.replace(_kopie(tmp_path), stilblatt=stilblatt)
    assert bild_freigabe(s) is None


def test_ergebnis_laesst_sich_nicht_mitliefern(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    (Path(s.ordner) / "probe").mkdir()
    _ergebnis_datei(s).write_text(json.dumps({"skill": s.name, "version": PRUEF_VERSION, "pruefsumme": "0" * 64,
                                              "bestanden": True, "folien": {}, "fehler": [], "hinweise": []}),
                                  encoding="utf-8")
    assert bild_freigabe(s) == ("Skill bild-kopie: Bildprüfung ist veraltet (der Skill wurde seit der Probe "
                                "geändert).")


def test_leere_pruefsumme_passt_nie(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    datei = bild_bestanden(s.ordner)
    daten = json.loads(datei.read_text(encoding="utf-8"))
    datei.write_text(json.dumps({**daten, "pruefsumme": ""}), encoding="utf-8")
    leer = dataclasses.replace(s, pruefsumme="")
    assert bild_freigabe(leer) is not None


def _gut_daten(s: Skill) -> dict:
    return {"skill": s.name, "version": PRUEF_VERSION, "pruefsumme": s.pruefsumme, "bestanden": True,
            "folien": {}, "fehler": [], "hinweise": []}


_FEHLT = "fehlt."
_NICHT = "nicht bestanden: "
# je Fall: was in probe/ergebnis.json steht (bytes, dict-Aenderung oder Sonderfall) und welcher Satz erwartet ist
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
    "ohne-version": ({"version": None}, _FEHLT),
    "version-text": ({"version": "1"}, _FEHLT),
    "version-wahr": ({"version": True}, _FEHLT),
    "version-2": ({"version": 2}, _FEHLT),
    "version-float": ({"version": 1.0}, _FEHLT),
    "pruefsumme-zahl": ({"pruefsumme": 123}, _FEHLT),
    "pruefsumme-leer": ({"pruefsumme": ""}, _FEHLT),
    "pruefsumme-fehlt": ({"pruefsumme": None}, _FEHLT),
    "bestanden-text": ({"bestanden": "true"}, _NICHT),
    "bestanden-eins": ({"bestanden": 1}, _NICHT),
    "bestanden-fehlt": ({"bestanden": None}, _NICHT),
    "bestanden-liste": ({"bestanden": [True]}, _NICHT),
    "fehler-kein-text": ({"bestanden": False, "fehler": [{"satz": 1}]}, _NICHT),
    "fehler-keine-liste": ({"bestanden": False, "fehler": "kaputt"}, _NICHT),
}


@pytest.mark.parametrize("fall", list(_SELTSAM))
def test_seltsames_ergebnis_ist_nie_frei(tmp_path: Path, fall: str) -> None:
    s = _kopie(tmp_path)
    (Path(s.ordner) / "probe").mkdir()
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
            else:
                daten[k] = v
        roh = json.dumps(daten).encode("utf-8")
    else:
        roh = inhalt
    _ergebnis_datei(s).write_bytes(roh)
    satz = bild_freigabe(s)
    assert satz is not None and satz.startswith(f"Skill bild-kopie: Bildprüfung {erwartet}"), satz


def test_ergebnis_als_ordner_oder_probe_als_datei(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    _ergebnis_datei(s).mkdir(parents=True)
    assert bild_freigabe(s) == "Skill bild-kopie: Bildprüfung fehlt."
    s2 = _kopie(tmp_path, "zweite")
    (Path(s2.ordner) / "probe").write_bytes(json.dumps(_gut_daten(s2)).encode("utf-8"))
    assert bild_freigabe(s2) == "Skill zweite: Bildprüfung fehlt."


def _verknuepfen(link: Path, ziel: Path, ordner: bool) -> bool:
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


def test_ergebnis_als_verknuepfung_zaehlt_nicht(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    anderswo = tmp_path / "anderswo"
    anderswo.mkdir()
    (anderswo / "ergebnis.json").write_text(json.dumps(_gut_daten(s)), encoding="utf-8")
    link = Path(s.ordner) / "probe"
    if not _verknuepfen(link, anderswo, ordner=True):
        pytest.skip("Die Plattform erlaubt hier weder Link noch Junction.")
    try:
        assert bild_freigabe(s) == "Skill bild-kopie: Bildprüfung fehlt."
    finally:                                     # nur die Verknuepfung entfernen, nie ihr Ziel
        os.rmdir(link) if os.name == "nt" else link.unlink()
    assert (anderswo / "ergebnis.json").is_file()


def test_freigabe_wirft_nie(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    s = _kopie(tmp_path)
    bild_bestanden(s.ordner)

    def kaputt(*args: object, **kwargs: object) -> None:
        raise PermissionError(13, "Zugriff verweigert")

    monkeypatch.setattr(Path, "open", kaputt)
    assert bild_freigabe(s) == "Skill bild-kopie: Bildprüfung fehlt."
    monkeypatch.undo()
    seltsam = dataclasses.replace(s, ordner=None)                          # type: ignore[arg-type]
    assert bild_freigabe(seltsam) == "Skill bild-kopie: Bildprüfung fehlt."
    ohne_text = dataclasses.replace(s, stilblatt=None)  # type: ignore[arg-type]
    assert bild_freigabe(ohne_text) == "Skill bild-kopie: Bildprüfung fehlt."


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

    bild_bestanden(skill_kopieren(tmp_path, "ohne-bild", mandant="firma-a", stand=FREI, bild=False))
    assert zuordnen(Auftrag(mandant="firma-a", skill="ohne-bild"), wurzel=tmp_path).skill.name == "ohne-bild"
    assert [e["name"] for e in freigegebene_skills(tmp_path)] == ["ohne-bild"]


def test_sperre_gilt_auch_fuer_entwuerfe(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "entwurf-ohne-bild", mandant="firma-a", stand="entwurf", bild=False)
    s = skill_laden(ordner)
    assert stand_hindernis(s, auch_entwurf=True) == "Skill entwurf-ohne-bild: Bildprüfung fehlt."
    assert stand_hindernis(s, auch_entwurf=False) == "Skill entwurf-ohne-bild ist ein Entwurf, nicht freigegeben."
    assert nicht_nutzbar(s, mandant="firma-a", zielformat="erklaervideo", auch_entwurf=True) is not None
    with pytest.raises(ZuordnungFehler, match="Bildprüfung fehlt"):
        zuordnen(Auftrag(mandant="firma-a", skill="entwurf-ohne-bild"), wurzel=tmp_path, auch_entwurf=True)
    skill, hinweise = aussehen_waehlen(Auftrag(mandant="firma-a", foliensatz="entwurf-ohne-bild"),
                                       Zuordnung(None, 6, "x"), wurzel=tmp_path, auch_entwurf=True)
    assert skill is None and "Bildprüfung" in hinweise[0]
    bild_bestanden(ordner)
    assert stand_hindernis(skill_laden(ordner), auch_entwurf=True) is None


def test_sperre_veraltet_beim_zuordnen(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "geaendert", mandant="firma-a", stand=FREI)
    assert zuordnen(Auftrag(mandant="firma-a", skill="geaendert"), wurzel=tmp_path).skill is not None
    _aendern(ordner / "stilblatt.css", "/* Einblendung", "/*  Einblendung")
    with pytest.raises(ZuordnungFehler, match="veraltet"):
        zuordnen(Auftrag(mandant="firma-a", skill="geaendert"), wurzel=tmp_path)


def test_zugeordneter_skill_ohne_bild_gibt_kein_aussehen(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "spaeter-ohne", mandant="firma-a", stand=FREI)
    z = zuordnen(Auftrag(mandant="firma-a", skill="spaeter-ohne"), wurzel=tmp_path)
    (ordner / "probe" / "ergebnis.json").unlink()
    skill, hinweise = aussehen_waehlen(Auftrag(mandant="firma-a"), z, wurzel=tmp_path)
    assert skill is None and hinweise == ["Zugeordneter Skill spaeter-ohne gibt das Aussehen nicht vor: Skill "
                                          "spaeter-ohne: Bildprüfung fehlt."]
