"""Probe-Folien eines Skills: je Vorlage der Werkbank eine Folie mit Mustertext, Standbild und Markern.

Kein Modell, kein Netz, kein Rendern und kein Kindprozess: jeder Test nutzt eine Renderer-Attrappe, die leere Dateien
schreibt und Markerleiste und Rahmen aus Tabellen liefert. Probe-Dateien entstehen nur in Kopien des Muster-Skills
unter tmp_path. Die Bildpruefung selbst (Befunde, Rahmen, Sperre) pruefen die Tests in test_regie_skill_bildpruefung.
"""
from __future__ import annotations

import dataclasses
import json
import os
import re
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any

import pytest

from spaces.marketing.claw import video_slides
from spaces.marketing.workers import video_rendern
from spaces.marketing.workers.video_rendern import RenderFehler
from spaces.video.regie.skills import ablage, bildpruefung, probe
from spaces.video.regie.skills.bildpruefung import (FOLIE_ATTRIBUT, MARKER_STREIFEN, MESSBILD_ATTRIBUT, MESSBILDER,
                                                    PROBE_FOLIEN, PROBE_FOLIEN_ART, PROBE_LAYOUTS, PRUEF_VERSION,
                                                    RAHMEN_BEREICHE)
from spaces.video.regie.skills.huelle import marke_mit_skill
from spaces.video.regie.skills.probe import (MARKE_FEHLT, MARKE_ZU_VIEL, PROBE_DAUER_S, PROBE_ERKLAER, STANDBILD_BEI_S,
                                             UNGEMESSEN, UNGEMESSEN_ANFANG, UNGEMESSEN_KOMMENTAR, UNGEMESSEN_KEYFRAMES,
                                             UNGEMESSEN_ZUSTAND, WerkbankRenderer, bereich_argumente, probe_folien,
                                             probe_html, probe_inhalt, probe_szene, pruefskript, standbild_argumente)
from spaces.video.regie.skills.selektoren import seite_lesen, trifft
from spaces.video.regie.skills.skill import MUSTER_SKILL, Skill, skill_laden
from spaces.video.regie.skills.stilblatt import ERLAUBTE_KLASSEN
from spaces.video.tests.regie_skill_hilfe import RendererAttrappe, skill_kopieren, skill_stil

_KLASSE_IM_HTML = re.compile(r'class="([^"]*)"')
_UNAUFFAELLIG = (13, 17, 23)
_MAGENTA = (255, 0, 255)
_LEER_SKILL = {"version": PRUEF_VERSION, "bestanden": False, "folien": {}, "hinweise": []}

_Attrappe = RendererAttrappe
# (vorlage, layout, Schluessel) je Probe-Folie, in der Reihenfolge der Probe: 27 normale, dann die zwei vollen
_PAARE = [(v, n, f) for f, (v, n, _) in PROBE_FOLIEN_ART.items()]
_VOLL_FOLIEN = {f for f, (_, _, voll) in PROBE_FOLIEN_ART.items() if voll}
_PNGS = sorted(f"{f}.png" for f in PROBE_FOLIEN)


@pytest.fixture(autouse=True)
def _kein_kindprozess(monkeypatch: pytest.MonkeyPatch) -> None:
    """Jeder Versuch, einen Kindprozess zu starten, laesst den Test scheitern."""
    def verboten(*args: object, **kwargs: object) -> None:
        raise AssertionError("Test startet einen Kindprozess")

    monkeypatch.setattr(subprocess, "Popen", verboten)
    monkeypatch.setattr(subprocess, "run", verboten)


@pytest.fixture(autouse=True)
def _ablage(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Die Ablage aus der Umgebung ist ``tmp_path/ablage``; dort entstehen die Ergebnisse, nie im Skill-Ordner."""
    wurzel = tmp_path / "ablage"
    wurzel.mkdir(exist_ok=True)
    monkeypatch.setenv(ablage.ABLAGE_VAR, str(wurzel))
    return wurzel


@pytest.fixture()
def werkbank(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Eine leere Werkbank unter tmp_path; die echte wird nie beruehrt."""
    ordner = tmp_path / "werkbank"
    ordner.mkdir()
    monkeypatch.setattr(video_rendern, "WERKBANK", ordner)
    return ordner


def _kopie(tmp_path: Path) -> Skill:
    return skill_laden(skill_kopieren(tmp_path / "ablage", "probe-kopie", bild=False))


_VORBEI: dict[int, Skill] = {}


def _vorbei(skill: Skill, **felder: Any) -> Skill:
    """``dataclasses.replace`` und an der Pruefung gegen die Platte vorbei (``probe._wie_auf_der_platte``): nur fuer
    Tests, die die Auswertung der Probe mit einem Stilblatt pruefen, das ``skill_laden`` nie liefern wuerde. Dass ein
    solches Objekt sonst abgewiesen wird, prueft ``test_skill_im_speicher_anders_als_auf_der_platte``."""
    neu = dataclasses.replace(skill, **felder)
    _VORBEI[id(neu)] = neu
    return neu


@pytest.fixture(autouse=True)
def _platte(monkeypatch: pytest.MonkeyPatch) -> None:
    echt = probe._wie_auf_der_platte
    _VORBEI.clear()
    monkeypatch.setattr(probe, "_wie_auf_der_platte",
                        lambda skill: None if _VORBEI.get(id(skill)) is skill else echt(skill))


def _ziel(s: Skill, mandant: str = "allgemein") -> Path:
    """Ort der Probe in der Ablage: ``<Ablage>/bildpruefung/<name>/<mandant>``."""
    return Path(s.ordner).parent.parent / "bildpruefung" / s.name / mandant


_KEINER = {"ueberlauf": False, "ausserhalb": False, "verdeckt": False, "kontrast": False}


_MESS_JA = {"kenn": True, "grund": True, "kenn_ohne": None, "grund_ohne": None}
_MESS_NEIN = {"kenn": None, "grund": None, "kenn_ohne": None, "grund_ohne": None}
_SICHT = {"felder": 1, "kleinster_mit": 1.0, "kleinster_ohne": None, "auffaellig": [], "verdeckt": []}


def _gut(f: str, **abweichung: object) -> dict:
    """Eine bestandene Folie des Musters fuer ``allgemein`` (Form der Version 8): fuenf Renders (C, B, A, Kennbild,
    Grundbild), die Ersatzwerte wirken, B und A ohne Befund, das eine Textfeld der Attrappe ganz sichtbar."""
    return {"bild": f"{f}.png", "ueberlauf": False, "ausserhalb": False, "verdeckt": False, "kontrast": False,
            "rahmen": False, "rahmen_gleich": True,
            "skript_lief": {"mit": True, "ohne": True, "nur_marke": True, **_MESS_JA}, "sichtbarkeit": dict(_SICHT),
            "ersatzwerte": {"mit_ersatz": dict(_KEINER), "nur_marke": dict(_KEINER), "bild_gleich": None},
            **abweichung}


def _abgewiesen(s: Skill, satz: str, mandant: str = "allgemein") -> dict:
    return {"skill": s.name, "mandant": mandant, "version": PRUEF_VERSION, "pruefsumme": s.pruefsumme,
            "womit": None, "bestanden": False, "folien": {}, "fehler": [satz], "hinweise": [], "vorbestehend": []}


def _klassen(html: str) -> set[str]:
    return {k for wert in _KLASSE_IM_HTML.findall(html) for k in wert.split()}


# --- Mustertexte ------------------------------------------------------------------------------


def test_probe_inhalt_deckt_neun_vorlagen_und_ist_gueltig() -> None:
    inhalt = probe_inhalt()
    assert set(inhalt) == set(video_slides.VORLAGEN)
    for vorlage, felder in inhalt.items():
        bild = {"schritte": [{"vorlage": vorlage, "ab_satz": 0, **felder},
                             {"vorlage": "titel", "ab_satz": 1, "zeile": "Ende", "unterzeile": "Ende"}]}
        assert video_slides.bild_pruefen(bild, 2) == [], vorlage
        text = json.dumps(felder, ensure_ascii=False)
        assert "http" not in text and "@" not in text and "://" not in text and "www." not in text, vorlage
        assert "bild_name" not in felder and "bilder" not in felder and "mehr" not in felder, vorlage
    assert len(inhalt["stichpunkte"]["punkte"]) == 4
    assert (len(inhalt["vergleich"]["links"]["punkte"]), len(inhalt["vergleich"]["rechts"]["punkte"])) == (3, 3)
    assert len(inhalt["agenda"]["punkte"]) == 3
    assert len(inhalt["code"]["zeilen"]) == 8
    assert "Musterfirma" in json.dumps(inhalt, ensure_ascii=False)


def test_probe_inhalt_ist_lang_an_der_grenze() -> None:
    inhalt = probe_inhalt()
    assert len(inhalt["titel"]["zeile"]) >= video_slides.ZEILE_MAX - 8
    assert min(len(p) for p in inhalt["stichpunkte"]["punkte"]) >= video_slides.PUNKT_MAX - 12
    assert len(inhalt["zitat"]["zitat"]) >= video_slides.PUNKT_MAX - 8
    assert max(len(z) for z in inhalt["code"]["zeilen"]) >= video_slides.CODE_ZEILE_MAX - 12


def test_probe_inhalt_ist_eine_frische_kopie() -> None:
    erste = probe_inhalt()
    erste["titel"]["zeile"] = "verändert"
    assert probe_inhalt()["titel"]["zeile"] != "verändert"


# --- HTML einer Probe-Folie -------------------------------------------------------------------


def test_pruefskript_aus_der_bildpruefung() -> None:
    assert pruefskript() == bildpruefung.pruefskript()


@pytest.mark.parametrize("layout", PROBE_LAYOUTS)
@pytest.mark.parametrize("vorlage", video_slides.VORLAGEN)
def test_probe_html_nutzt_nur_erlaubte_klassen(vorlage: str, layout: int) -> None:
    html = probe_html(vorlage, skill_laden(MUSTER_SKILL), None, layout)
    assert _klassen(html) <= set(ERLAUBTE_KLASSEN) | {"logo"}, _klassen(html) - set(ERLAUBTE_KLASSEN)
    assert "probe-marker" not in ERLAUBTE_KLASSEN
    assert (skill_stil(html) or "").startswith("\n/* skill: muster-erklaer */\n")
    assert f'class="clip schritt v{layout} t-{vorlage}"' in html
    assert f"layout-v{layout}" in _klassen(html)
    assert {f"v{n}" for n in PROBE_LAYOUTS} & _klassen(html) == {f"v{layout}"}


def test_probe_szene_setzt_das_layout_ueber_die_nummer() -> None:
    """Das Layout kommt allein aus video_slides.layout_variante (Szene 1, 2, 3), nie aus Klassen von Hand."""
    assert video_slides.VARIANTEN == 3 and PROBE_LAYOUTS == (0, 1, 2)
    for layout in PROBE_LAYOUTS:
        szene = probe_szene(layout)
        assert szene == {"nr": layout + 1, "uebergang": "schnitt"}
        assert video_slides.layout_variante(szene) == layout
    for falsch in (3, -1, "1"):
        with pytest.raises(ValueError):
            probe_szene(falsch)


def test_probe_html_je_layout_ist_die_werkbank() -> None:
    felder = probe_inhalt()["agenda"]
    plan = [video_slides.Schritt("agenda", felder, 0.0, PROBE_DAUER_S, [])]
    for layout in PROBE_LAYOUTS:
        erwartet = video_slides.komposition({"nr": layout + 1, "uebergang": "schnitt"}, plan, {}, "ton.wav",
                                            PROBE_DAUER_S, erklaer=PROBE_ERKLAER)
        erwartet = erwartet.replace('<div id="szene" ', f'<div id="szene" {FOLIE_ATTRIBUT}="agenda-v{layout}" '
                                    'data-probe-stilblatt="nein" ', 1)
        assert probe_html("agenda", None, None, layout) == erwartet.replace("</body>", pruefskript() + "\n</body>")
    assert 'class="deko"' in probe_html("titel", None, None, 1)
    assert 'class="nummer"' in probe_html("titel", None, None, 2)


@pytest.mark.parametrize("vorlage", video_slides.VORLAGEN)
def test_probe_html_aufbau(vorlage: str) -> None:
    html = probe_html(vorlage, None)
    assert html.count(pruefskript()) == 1 and html.count("</body>") == 1
    assert html.index(pruefskript()) < html.index("</body>")
    assert html.count('class="clip schritt') == 1
    assert f'data-start="0.000" data-duration="{PROBE_DAUER_S:.3f}"' in html
    assert 'src="ton.wav"' in html
    assert "erklaer" in _klassen(html) and PROBE_ERKLAER["firma"] in html
    assert not _klassen(html) & {"blende", "figur", "figurname", "bildschirm-bild", "popbild", "mehr"}
    assert "/* skill:" not in html and skill_stil(html) is None


def test_probe_html_ohne_skill_ist_die_werkbank() -> None:
    felder = probe_inhalt()["zahl"]
    plan = [video_slides.Schritt("zahl", felder, 0.0, PROBE_DAUER_S, [])]
    erwartet = video_slides.komposition({"nr": 1, "uebergang": "schnitt"}, plan, {"akzent": "#123456"}, "ton.wav",
                                        PROBE_DAUER_S, erklaer=PROBE_ERKLAER)
    erwartet = erwartet.replace('<div id="szene" ', f'<div id="szene" {FOLIE_ATTRIBUT}="zahl-v0" '
                                'data-probe-stilblatt="nein" ', 1)
    assert probe_html("zahl", None, {"akzent": "#123456"}) == erwartet.replace("</body>", pruefskript() + "\n</body>")


def test_probe_html_mit_skill_und_marke() -> None:
    s = skill_laden(MUSTER_SKILL)
    html = probe_html("titel", s, {"akzent": "#123456"})
    assert "--akzent: #123456;" in html and skill_stil(html) == f"\n/* skill: muster-erklaer */\n{s.stilblatt}\n"


def test_konstanten() -> None:
    assert (PROBE_DAUER_S, STANDBILD_BEI_S) == (4.0, 3.5)
    assert PROBE_ERKLAER == {"firma": "Musterfirma", "titel": "Probe", "stufe": "Probe", "stufe_nr": 1, "stufen": 3}


# --- Probe-Folien -----------------------------------------------------------------------------


def test_probe_baut_29_folien(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    r = _Attrappe()
    ergebnis = probe_folien(s, renderer=r)

    # je Vorlage und Layout (dazu die volle Code- und die volle Agenda-Folie) fuenf Renders: mit dem Stilblatt des
    # Skills, ohne, fuer allgemein die Marke allein (die Ersatzwerte wirken dort immer), dann Kennbild und Grundbild
    # mit dem Skill; ein Standbild nur vom Render mit Skill, die Bereiche des Rahmens je Layout und das ganze Bild ohne
    # die Markerleiste in den drei normalen Renders, in den Messbildern nur Markerleiste und ganzes Bild
    assert len(PROBE_FOLIEN) == 29 and PROBE_FOLIEN == tuple(f for _, _, f in _PAARE)
    assert _VOLL_FOLIEN == {"code-voll-v1", "agenda-voll-v1"} and PROBE_FOLIEN[27:] == ("code-voll-v1",
                                                                                        "agenda-voll-v1")
    assert [a for a in r.aufrufe if a[0] == "rendern"] == [("rendern", f, art) for _, _, f in _PAARE
                                                           for art in ("mit", "ohne", "marke", *MESSBILDER)]
    assert [a for a in r.aufrufe if a[0] == "standbild"] == [
        ("standbild", f, "mit", STANDBILD_BEI_S, _ziel(s) / f"{f}.png") for _, _, f in _PAARE]
    assert [a for a in r.aufrufe if a[0] == "bereich"] == [
        ("bereich", f, art, STANDBILD_BEI_S, b) for _, n, f in _PAARE for art in ("mit", "ohne", "marke", *MESSBILDER)
        for b in (MARKER_STREIFEN, *(() if art in MESSBILDER else RAHMEN_BEREICHE[n]),
                  *bildpruefung.BILD_OHNE_STREIFEN)]
    assert [a for a in r.aufrufe if a[0] == "pixel"] == []
    assert sorted(p.name for p in _ziel(s).glob("*.png")) == _PNGS
    womit = {**bildpruefung.womit_berechnen(None, s), "kodierung": "crf0-444"}
    assert ergebnis == {"skill": "probe-kopie", "mandant": "allgemein", "version": PRUEF_VERSION,
                        "pruefsumme": s.pruefsumme, "womit": womit,
                        "bestanden": True, "folien": {f: _gut(f) for f in PROBE_FOLIEN}, "fehler": [],
                        "hinweise": [], "vorbestehend": []}
    assert list(ergebnis["folien"]) == list(PROBE_FOLIEN)


def test_bauordner_je_folie(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    r = _Attrappe()
    probe_folien(s, renderer=r)
    schriften = sorted(video_slides.schrift_dateien(marke_mit_skill({}, s)))
    ordner = [b["ordner"] for b in r.bauordner.values()]
    assert len(r.bauordner) == 5 * 29 == 145 and len(set(ordner)) == 145
    for (f, art), bau in r.bauordner.items():
        v, n, voll = PROBE_FOLIEN_ART[f]
        assert bau["html_name"] == "index.html" and bau["ziel_im_ordner"]
        assert bau["html"] == {"mit": probe_html(v, s, None, n, voll=voll),
                               "ohne": probe_html(v, None, marke_mit_skill({}, s), n, voll=voll),
                               "marke": probe_html(v, None, None, n, voll=voll),
                               "kenn": probe_html(v, s, None, n, voll=voll, messbild="kenn"),
                               "grund": probe_html(v, s, None, n, voll=voll, messbild="grund")}[art]
        assert bau["ton"] == (1, 2, 48_000, 4 * 48_000)
        assert bau["schriften"] == (schriften if art != "marke" else sorted(video_slides.schrift_dateien({})))
        assert not bau["ordner"].exists()                           # der Temp-Ordner ist wieder weg
        assert s.ordner not in bau["ordner"].parents
    assert sorted(p.name for p in (_ziel(s)).iterdir()) == sorted([*_PNGS, "ergebnis.json"])


def test_bauordner_mit_marke(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    r = _Attrappe()
    marke = {"akzent": "#123456", "schrift_anzeige": "playfair", "schrift_text": "dm-sans"}
    probe_folien(s, renderer=r, mandant="firma-a", marke=marke)
    for art in ("mit", "ohne"):
        bau = r.bauordner[("titel-v2", art)]
        assert bau["schriften"] == sorted(video_slides.schrift_dateien(marke_mit_skill(marke, s)))
        assert any(n.startswith("playfair-") for n in bau["schriften"])
        assert "--akzent: #123456;" in bau["html"]


def test_ergebnis_json_reproduzierbar(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    ergebnis = probe_folien(s, renderer=_Attrappe({"zitat": _MAGENTA}))
    datei = _ziel(s) / "ergebnis.json"
    roh = datei.read_bytes()
    assert roh == (json.dumps(ergebnis, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    assert b"\r" not in roh and "läuft".encode("utf-8") in roh
    assert str(tmp_path).encode("utf-8") not in roh and str(tmp_path.as_posix()).encode("utf-8") not in roh
    assert list(json.loads(roh)) == ["skill", "mandant", "version", "pruefsumme", "womit", "bestanden", "folien",
                                     "fehler", "hinweise", "vorbestehend"]
    probe_folien(s, renderer=_Attrappe({"zitat": _MAGENTA}))
    assert datei.read_bytes() == roh


def test_ueberlauf_wird_gemeldet(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    ergebnis = probe_folien(s, renderer=_Attrappe({"vergleich-v1": _MAGENTA}))
    assert ergebnis["fehler"] == ["Probe-Folie vergleich-v1: Text läuft über."]
    assert ergebnis["folien"]["vergleich-v1"] == _gut("vergleich-v1", ueberlauf=True)
    assert ergebnis["bestanden"] is False
    assert not any(f["ueberlauf"] for k, f in ergebnis["folien"].items() if k != "vergleich-v1")
    assert (_ziel(s) / "vergleich-v1.png").is_file()


def test_jedes_layout_zaehlt(tmp_path: Path) -> None:
    """Ein Befund in nur einem Layout reicht, damit die Probe nicht besteht."""
    s = _kopie(tmp_path)
    for _, _, f in _PAARE[::4]:
        ergebnis = probe_folien(s, renderer=_Attrappe(befunde={(f, "mit"): {"kontrast"}}))
        assert ergebnis["bestanden"] is False and ergebnis["fehler"] == [
            f"Probe-Folie {f}: Das Stilblatt senkt den Kontrast unter 4.5."]


def test_renderfehler_bricht_nicht_ab(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    r = _Attrappe(fehler_bei="code-v1")
    ergebnis = probe_folien(s, renderer=r)
    assert ergebnis["fehler"] == ["Probe-Folie code-v1: x"] and ergebnis["bestanden"] is False
    bilder = sorted(p.name for p in (_ziel(s)).glob("*.png"))
    assert len(bilder) == 28 and "code-v1.png" not in bilder
    assert "code-v1" not in ergebnis["folien"] and len(ergebnis["folien"]) == 28
    assert ("rendern", "code-v2", "mit") in r.aufrufe and ("rendern", "bildschirm-v2", "ohne") in r.aufrufe
    assert ("rendern", "code-v1", "ohne") not in r.aufrufe          # nach dem Fehler mit Skill kein zweiter Render


def test_altes_bild_einer_gescheiterten_folie_verschwindet(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    probe_folien(s, renderer=_Attrappe())
    assert (_ziel(s) / "code-v0.png").is_file()
    probe_folien(s, renderer=_Attrappe(fehler_bei="code-v0"))
    assert not (_ziel(s) / "code-v0.png").exists() and (_ziel(s) / "code-v1.png").is_file()


def test_bilder_der_pruefversion_1_verschwinden(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    _ziel(s).mkdir(parents=True)
    for v in video_slides.VORLAGEN:
        (_ziel(s) / f"{v}.png").write_bytes(b"alt")
    probe_folien(s, renderer=_Attrappe())
    assert sorted(p.name for p in _ziel(s).iterdir()) == sorted([*_PNGS, "ergebnis.json"])


def test_skillfehler_wird_ein_satz_je_folie(tmp_path: Path) -> None:
    kaputt = _vorbei(_kopie(tmp_path), stilblatt="@import 'a';")
    r = _Attrappe()
    ergebnis = probe_folien(kaputt, renderer=r)
    assert r.aufrufe == []
    assert len(ergebnis["fehler"]) == 29 and ergebnis["folien"] == {}
    for f, satz in zip(PROBE_FOLIEN, ergebnis["fehler"], strict=True):
        assert satz.startswith(f"Probe-Folie {f}: ") and len(satz) > len(f"Probe-Folie {f}: ")
    assert json.loads((_ziel(kaputt) / "ergebnis.json").read_text(encoding="utf-8")) == ergebnis


def test_skillfehler_nur_bei_einer_folie(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    s = _kopie(tmp_path)
    echt = probe.szene_html

    def szene_html(szene: dict, plan: list, *args: Any, **kwargs: Any) -> str:
        if plan[0].vorlage == "agenda":
            raise probe.SkillFehler(["Regel .agenda: Kontrast 2.0.", "zweiter Grund"])
        return echt(szene, plan, *args, **kwargs)

    monkeypatch.setattr(probe, "szene_html", szene_html)
    ergebnis = probe_folien(s, renderer=_Attrappe())
    assert ergebnis["fehler"] == [f"Probe-Folie {f}: Regel .agenda: Kontrast 2.0.; zweiter Grund"
                                  for f in ("agenda-v0", "agenda-v1", "agenda-v2", "agenda-voll-v1")]
    assert len(ergebnis["folien"]) == 25


def test_ohne_hyperframes_wird_nichts_gerendert(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                werkbank: Path) -> None:
    s = _kopie(tmp_path)
    monkeypatch.setattr(video_rendern, "eingerichtet", lambda: False)
    ergebnis = probe_folien(s)
    assert ergebnis == _abgewiesen(s, "HyperFrames ist nicht eingerichtet.")
    assert not (_ziel(s)).exists()
    assert not (werkbank / "renders").exists()


def test_ohne_hyperframes_auch_mit_werkbank_renderer_nichts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                            werkbank: Path) -> None:
    """Auch ein ausdruecklich uebergebener WerkbankRenderer schreibt ohne HyperFrames nichts, nicht einmal ein
    gescheitertes ergebnis.json."""
    s = _kopie(tmp_path)
    monkeypatch.setattr(video_rendern, "eingerichtet", lambda: False)
    ergebnis = probe_folien(s, renderer=WerkbankRenderer())
    assert ergebnis == _abgewiesen(s, "HyperFrames ist nicht eingerichtet.")
    assert not _ziel(s).exists() and not (werkbank / "renders").exists()


def test_mit_renderer_zaehlt_hyperframes_nicht(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(video_rendern, "eingerichtet", lambda: False)
    ergebnis = probe_folien(_kopie(tmp_path), renderer=_Attrappe())
    assert ergebnis["fehler"] == [] and ergebnis["bestanden"] is True


# --- jede Folie fuer sich: Datei- und Baufehler -----------------------------------------------


def _nur_diese_ohne_bild(s: Skill, ergebnis: dict, folie: str) -> str:
    """Genau ``folie`` hat einen Satz und kein Bild, die anderen 28 haben Bilder; ergebnis.json nennt das."""
    probe_ordner = _ziel(s)
    bilder = sorted(p.name for p in probe_ordner.glob("*.png"))
    assert bilder == sorted(f"{f}.png" for f in PROBE_FOLIEN if f != folie)
    assert list(ergebnis["folien"]) == [f for f in PROBE_FOLIEN if f != folie]
    satz, = ergebnis["fehler"]
    assert satz.startswith(f"Probe-Folie {folie}: ") and len(satz) <= len(f"Probe-Folie {folie}: ") + 200
    gespeichert = json.loads((probe_ordner / "ergebnis.json").read_text(encoding="utf-8"))
    assert gespeichert == ergebnis and folie not in gespeichert["folien"]
    return satz


def test_oserror_beim_rendern_nur_eine_folie(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    fehler = PermissionError(13, "Zugriff verweigert", str(tmp_path / "geheim" / "datei.mp4"))
    ergebnis = probe_folien(s, renderer=_Attrappe(ausnahme=("rendern", "zitat-v1", fehler)))
    satz = _nur_diese_ohne_bild(s, ergebnis, "zitat-v1")
    assert "PermissionError" in satz and "geheim" not in satz and str(tmp_path) not in satz


def test_oserror_beim_standbild_nur_eine_folie(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    ergebnis = probe_folien(s, renderer=_Attrappe(ausnahme=("standbild", "agenda-v2", OSError(28, "voll"))))
    _nur_diese_ohne_bild(s, ergebnis, "agenda-v2")    # das halb geschriebene Bild ist wieder weg


def test_valueerror_aus_probe_html_nur_eine_folie(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    s = _kopie(tmp_path)
    echt = probe.probe_html

    def probe_html_mit_fehler(vorlage: str, skill: Skill | None, marke: dict | None = None, layout: int = 0,
                              **art: Any) -> str:
        if (vorlage, layout) == ("zahl", 1):
            raise ValueError("HTML der Szene hat keine Zeile :root. " + "x" * 300)
        return echt(vorlage, skill, marke, layout, **art)

    monkeypatch.setattr(probe, "probe_html", probe_html_mit_fehler)
    ergebnis = probe_folien(s, renderer=_Attrappe())
    satz = _nur_diese_ohne_bild(s, ergebnis, "zahl-v1")
    assert satz.startswith("Probe-Folie zahl-v1: HTML der Szene hat keine Zeile :root.") and satz.endswith("…")
    assert len(satz) == len("Probe-Folie zahl-v1: ") + 200


def test_ergebnis_json_nicht_schreibbar(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    (_ziel(s) / "ergebnis.json").mkdir(parents=True)      # ein Ordner an der Stelle der Datei
    ergebnis = probe_folien(s, renderer=_Attrappe())
    assert len(ergebnis["folien"]) == 29 and len(list((_ziel(s)).glob("*.png"))) == 29
    satz, = ergebnis["fehler"]
    assert satz.startswith("ergebnis.json ließ sich nicht schreiben (") and str(tmp_path) not in satz


def test_programmfehler_bleiben_sichtbar(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    with pytest.raises(TypeError):
        probe_folien(s, renderer=_Attrappe(ausnahme=("rendern", "titel", TypeError("Fehler im Programm"))))


def test_muster_skill_wird_in_der_ablage_geprueft(tmp_path: Path) -> None:
    """Der Muster-Skill im Programm-Ordner wird geprueft; sein Ergebnis liegt in der Ablage, der Programm-Ordner
    bleibt unveraendert."""
    muster = skill_laden(MUSTER_SKILL)
    paket = Path(probe.__file__).resolve().parent
    vorher = sorted(p.relative_to(paket) for p in paket.rglob("*") if "__pycache__" not in p.parts)
    ergebnis = probe_folien(muster, renderer=_Attrappe())
    assert ergebnis["bestanden"] is True and ergebnis["fehler"] == []
    ziel = tmp_path / "ablage" / "bildpruefung" / "muster-erklaer" / "allgemein"
    assert sorted(p.name for p in ziel.iterdir()) == sorted([*_PNGS, "ergebnis.json"])
    nachher = sorted(p.relative_to(paket) for p in paket.rglob("*") if "__pycache__" not in p.parts)
    assert nachher == vorher
    assert sorted(p.name for p in MUSTER_SKILL.iterdir()) == ["SKILL.md", "herkunft.json", "stil.json",
                                                             "stilblatt.css"]


# --- jeder Selektor trifft auf einer Probe-Folie (E2) ----------------------------------------

# Die beiden Stilblaetter aus der Pruefung: Regeln nur fuer ein Layout
_NUR_V1_V2 = ("@keyframes skill-auf { from { opacity: 0 } }\n"
              ".v1 .agenda li, .v2 .agenda li { animation: skill-auf .4s ease-out both }\n")
_NUR_LAYOUT_V1 = ".layout-v1 .agenda li { animation-name: none }\n"


@pytest.mark.parametrize("stilblatt, je_selektor", [
    (_NUR_V1_V2, {".v1 .agenda li": 1, ".v2 .agenda li": 2}),
    (_NUR_LAYOUT_V1, {".layout-v1 .agenda li": 1}),
], ids=["v1-v2-agenda", "layout-v1-agenda"])
def test_regel_nur_fuer_ein_layout_wird_gemessen(tmp_path: Path, stilblatt: str, je_selektor: dict[str, int]) -> None:
    """Eine Regel nur fuer v1 oder v2 erreicht jetzt eine Probe-Folie: der Selektor trifft dort, die gebaute Seite
    traegt den Block, und die Probe rendert diese Folie mit dem Skill."""
    s = _vorbei(_kopie(tmp_path), stilblatt=stilblatt)
    for selektor, layout in je_selektor.items():
        html = probe_html("agenda", s, None, layout)
        assert skill_stil(html) == f"\n/* skill: probe-kopie */\n{stilblatt}\n"
        assert trifft(selektor, seite_lesen(html))
        assert not trifft(selektor, seite_lesen(probe_html("agenda", s, None, 0)))
    r = _Attrappe()
    ergebnis = probe_folien(s, renderer=r)
    assert ergebnis["fehler"] == [] and ergebnis["bestanden"] is True
    for layout in set(je_selektor.values()):
        assert ("rendern", f"agenda-v{layout}", "mit") in r.aufrufe
        assert stilblatt in (skill_stil(r.bauordner[(f"agenda-v{layout}", "mit")]["html"]) or "")


def test_selektor_ohne_treffer_scheitert_vor_dem_render(tmp_path: Path) -> None:
    """.mit-bild zeigt keine Probe-Folie: die Regel wuerde nie gemessen, also rendert die Probe nicht."""
    s = _vorbei(_kopie(tmp_path), stilblatt=".kopf, .mit-bild .kopf { font-style: italic; }\n"
                                                         ".punkte li:first-child { font-style: italic; }\n")
    r = _Attrappe()
    ergebnis = probe_folien(s, renderer=r)
    assert r.aufrufe == [] and r.bauordner == {}
    satz = UNGEMESSEN.format(selektor=".mit-bild .kopf")
    assert ergebnis["fehler"] == [satz] and "mit-bild" in satz and "nicht gemessen" in satz
    assert ergebnis["folien"] == {} and ergebnis["bestanden"] is False
    assert ergebnis["womit"] == {**bildpruefung.womit_berechnen(None, s), "kodierung": "crf0-444"}
    gespeichert = json.loads((_ziel(s) / "ergebnis.json").read_text(encoding="utf-8"))
    assert gespeichert == ergebnis and sorted(p.name for p in _ziel(s).iterdir()) == ["ergebnis.json"]


@pytest.mark.parametrize("blatt", [".zoom .rein { font-style: italic; }\n",
                                   ".zoom .inhalt { border-radius: 4px; }\n"])
def test_zustands_klasse_scheitert_vor_dem_render(tmp_path: Path, blatt: str) -> None:
    """.zoom tragen echte lange Szenen auf jeder Vorlage, die Probe nur auf bildschirm (Entscheidung H1)."""
    s = _vorbei(_kopie(tmp_path), stilblatt=blatt)
    r = _Attrappe()
    ergebnis = probe_folien(s, renderer=r)
    assert r.aufrufe == [] and r.bauordner == {}
    selektor = blatt.split("{")[0].strip()
    satz = UNGEMESSEN_ZUSTAND.format(selektor=selektor, klasse="zoom")
    assert ergebnis["fehler"] == [satz] and ".zoom" in satz and "nicht gemessen" in satz
    assert ergebnis["folien"] == {} and ergebnis["bestanden"] is False
    assert json.loads((_ziel(s) / "ergebnis.json").read_text(encoding="utf-8")) == ergebnis


@pytest.mark.parametrize("blatt, selektor", [
    (".agenda/**/li { font-style: italic; }\n", ".agenda li"),
    (".kopf/* x */.mittel { font-style: italic; }\n", ".kopf .mittel"),
    (".kopf /* vor der Klammer */ { font-style: italic; }\n", ".kopf"),
])
def test_kommentar_im_selektor_scheitert_vor_dem_render(tmp_path: Path, blatt: str, selektor: str) -> None:
    """In CSS ist ein Kommentar kein Leerraum (.a/**/.b heisst .a.b); die Regel wuerde anders gemessen (I)."""
    s = _vorbei(_kopie(tmp_path), stilblatt=blatt)
    r = _Attrappe()
    ergebnis = probe_folien(s, renderer=r)
    assert r.aufrufe == [] and ergebnis["folien"] == {} and ergebnis["bestanden"] is False
    satz = UNGEMESSEN_KOMMENTAR.format(selektor=selektor)
    assert ergebnis["fehler"] == [satz] and "Kommentar innerhalb eines Selektors ist nicht erlaubt" in satz


def test_kommentar_vor_der_regel_ist_erlaubt(tmp_path: Path) -> None:
    blatt = "/* vorn */\n.kopf { font-style: italic; }\n/* zwischen */ .zitat { font-style: italic; }\n"
    s = _vorbei(_kopie(tmp_path), stilblatt=blatt)
    r = _Attrappe()
    ergebnis = probe_folien(s, renderer=r)
    assert ergebnis["fehler"] == [] and ergebnis["bestanden"] is True and len(r.aufrufe) > 0


def test_selektor_ohne_treffer_entfernt_alte_bilder(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    probe_folien(s, renderer=_Attrappe())
    neu = _vorbei(s, stilblatt=".mit-bild .kopf { font-style: italic; }\n")
    probe_folien(neu, renderer=_Attrappe())
    assert sorted(p.name for p in _ziel(s).iterdir()) == ["ergebnis.json"]


def test_muster_skill_trifft_mit_jedem_selektor() -> None:
    muster = skill_laden(MUSTER_SKILL)
    assert probe._ungemessen(muster, None) == []
    assert probe._ungemessen(muster, {"akzent": "#123456"}) == []


# --- Entscheidung N: der Anfangszustand jeder Einblendung ist unsichtbar ------------------------------------------

_WEIT = ("@keyframes skill-weit { from { transform: translate(120px, -120px) scale(1.5); } }\n"
         ".punkte li { animation-name: skill-weit; }\n")


def test_sichtbarer_anfang_scheitert_vor_dem_render(tmp_path: Path) -> None:
    """Der Befund: ohne opacity 0 steht der letzte Punkt bis zu dauer - 0,6 s im Anfangszustand, 1,5-fach und
    verschoben, voll sichtbar; gemessen wird nur der Endzustand."""
    s = _vorbei(_kopie(tmp_path), stilblatt=_WEIT)        # an der Ladepruefung vorbei, wie ein Angreifer
    r = _Attrappe()
    ergebnis = probe_folien(s, renderer=r)
    assert r.aufrufe == [] and r.bauordner == {}
    satz = UNGEMESSEN_ANFANG.format(name="skill-weit")
    assert ergebnis["fehler"] == [satz] and "skill-weit" in satz and "unsichtbar" in satz
    assert ergebnis["folien"] == {} and ergebnis["bestanden"] is False
    assert ergebnis["womit"] == {**bildpruefung.womit_berechnen(None, s), "kodierung": "crf0-444"}
    assert json.loads((_ziel(s) / "ergebnis.json").read_text(encoding="utf-8")) == ergebnis
    assert bildpruefung.bild_freigabe(s).startswith("Skill probe-kopie: Bildprüfung für Marke allgemein "
                                                    "nicht bestanden: @keyframes skill-weit")


def test_ungenutzter_block_mit_sichtbarem_anfang_scheitert_auch(tmp_path: Path) -> None:
    blatt = ("@keyframes skill-auf { from { opacity: 0 } }\n@keyframes skill-nie { 0% { opacity: .5 } }\n"
             ".v1 .agenda li { animation: skill-auf .4s ease-out both }\n")
    s = _vorbei(_kopie(tmp_path), stilblatt=blatt)
    r = _Attrappe()
    ergebnis = probe_folien(s, renderer=r)
    assert r.aufrufe == [] and ergebnis["fehler"] == [UNGEMESSEN_ANFANG.format(name="skill-nie")]


def test_unsichtbarer_anfang_rendert(tmp_path: Path) -> None:
    blatt = ("@keyframes skill-weit { from { opacity: 0; transform: translate(120px, -120px) scale(1.5); } }\n"
             # Fuelle: Regel O3; eigene Dauer: Regel Q
             ".punkte li { animation-name: skill-weit; animation-fill-mode: both; animation-duration: .4s; }\n")
    s = _vorbei(_kopie(tmp_path), stilblatt=blatt)
    r = _Attrappe()
    ergebnis = probe_folien(s, renderer=r)
    assert ergebnis["fehler"] == [] and ergebnis["bestanden"] is True and len(r.aufrufe) > 0


def test_sichtbarer_anfang_und_selektor_ohne_treffer_nennen_beide(tmp_path: Path,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """Erst die Saetze der Selektoren, dann die der Bloecke. Seit Regel N auch in der Textpruefung steht, baut die
    Huelle ein Blatt mit sichtbarem Anfang nicht mehr (dann gibt es keine Seiten und keine Saetze der Selektoren);
    darum hier ein Blatt, das die Textpruefung besteht, und die Antwort der zweiten Sperre vorgegeben."""
    monkeypatch.setattr(probe, "sichtbarer_anfang", lambda stilblatt: ["skill-weit"])
    s = _vorbei(_kopie(tmp_path), stilblatt=".mit-bild .kopf { font-style: italic; }\n")
    r = _Attrappe()
    ergebnis = probe_folien(s, renderer=r)
    assert r.aufrufe == [] and ergebnis["fehler"] == [UNGEMESSEN.format(selektor=".mit-bild .kopf"),
                                                      UNGEMESSEN_ANFANG.format(name="skill-weit")]


def test_sichtbarer_anfang_ohne_baubare_seiten(tmp_path: Path) -> None:
    """Die Textpruefung weist das Blatt ab, die Huelle baut keine Seite: die zweite Sperre nennt den Block trotzdem,
    weil sie nicht an den gebauten Seiten haengt."""
    s = _vorbei(_kopie(tmp_path), stilblatt=_WEIT + ".mit-bild .kopf { font-style: italic; }\n")
    r = _Attrappe()
    ergebnis = probe_folien(s, renderer=r)
    assert r.aufrufe == [] and ergebnis["fehler"] == [UNGEMESSEN_ANFANG.format(name="skill-weit")]


def test_unlesbare_keyframes_scheitern_vor_dem_render(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(probe, "sichtbarer_anfang", lambda stilblatt: None)
    s = _kopie(tmp_path)
    r = _Attrappe()
    ergebnis = probe_folien(s, renderer=r)
    assert r.aufrufe == [] and ergebnis["fehler"] == [UNGEMESSEN_KEYFRAMES] and ergebnis["bestanden"] is False


def test_muster_hat_unsichtbaren_anfang() -> None:
    assert probe._anfang_saetze(skill_laden(MUSTER_SKILL)) == []


# --- Werte der Marke passen zur Kennung (F) ---------------------------------------------------


@pytest.mark.parametrize("mandant, marke, satz", [
    ("firma-a", None, MARKE_FEHLT.format(mandant="firma-a")),
    ("firma-a", "akzent", MARKE_FEHLT.format(mandant="firma-a")),
    ("firma-a", ["#123456"], MARKE_FEHLT.format(mandant="firma-a")),
    ("allgemein", {}, MARKE_ZU_VIEL),
    ("allgemein", {"akzent": "#123456"}, MARKE_ZU_VIEL),
], ids=["marke-ohne-werte", "werte-text", "werte-liste", "allgemein-leeres-dict", "allgemein-mit-werten"])
def test_werte_der_marke_passen_nicht_nichts_geschrieben(tmp_path: Path, mandant: str, marke: object,
                                                         satz: str) -> None:
    s = _kopie(tmp_path)
    r = _Attrappe()
    ergebnis = probe_folien(s, mandant=mandant, marke=marke, renderer=r)       # type: ignore[arg-type]
    assert ergebnis == _abgewiesen(s, satz, mandant)
    assert r.aufrufe == [] and not (tmp_path / "ablage" / "bildpruefung").exists()


def test_marke_mit_werten_wird_geprobt(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    marke = {"akzent": "#123456"}
    ergebnis = probe_folien(s, mandant="firma-a", marke=marke, renderer=_Attrappe())
    assert ergebnis["bestanden"] is True and ergebnis["mandant"] == "firma-a"
    assert ergebnis["womit"]["marke"] == bildpruefung.marke_summe(marke, s)
    assert (_ziel(s, "firma-a") / "ergebnis.json").is_file()
    leer = probe_folien(s, mandant="firma-b", marke={}, renderer=_Attrappe())
    assert leer["bestanden"] is True and leer["womit"]["marke"] == bildpruefung.marke_summe(None, s)


# --- Erfolg und Fehler je Folie nach Kontrollfluss, nie nach einem Text -----------------------


@pytest.mark.parametrize("ausnahme", [RenderFehler(""), RenderFehler("   "), OSError(), ValueError()],
                         ids=["renderfehler-leer", "renderfehler-leerraum", "oserror-leer", "valueerror-leer"])
def test_fehler_ohne_text_auf_der_ersten_folie(tmp_path: Path, ausnahme: Exception) -> None:
    s = _kopie(tmp_path)
    ergebnis = probe_folien(s, renderer=_Attrappe(ausnahme=("rendern", "titel-v0", ausnahme)))
    satz = _nur_diese_ohne_bild(s, ergebnis, "titel-v0")
    assert satz.strip() != "Probe-Folie titel-v0:" and len(satz) > len("Probe-Folie titel-v0: ") + 5
    if not isinstance(ausnahme, OSError):
        assert satz == "Probe-Folie titel-v0: Die Folie ließ sich nicht rendern."


@pytest.mark.parametrize("ausnahme", [RenderFehler(""), OSError()], ids=["renderfehler-leer", "oserror-leer"])
def test_fehler_ohne_text_nach_einem_ueberlauf(tmp_path: Path, ausnahme: Exception) -> None:
    """Die Folie davor hat den Marker gesetzt: ihr Pixel darf nicht als Pixel der gescheiterten Folie gelten."""
    s = _kopie(tmp_path)
    r = _Attrappe({"zitat-v2": _MAGENTA}, ausnahme=("rendern", "vergleich-v0", ausnahme))
    ergebnis = probe_folien(s, renderer=r)
    erster, zweiter = ergebnis["fehler"]
    assert erster == "Probe-Folie zitat-v2: Text läuft über."
    assert zweiter.startswith("Probe-Folie vergleich-v0: ") and len(zweiter) > len("Probe-Folie vergleich-v0: ") + 5
    assert "vergleich-v0" not in ergebnis["folien"] and not (_ziel(s) / "vergleich-v0.png").exists()
    assert ergebnis["folien"]["zitat-v2"]["ueberlauf"] is True
    andere = [f for f in PROBE_FOLIEN if f not in ("zitat-v2", "vergleich-v0")]
    assert all(ergebnis["folien"][f] == _gut(f) for f in andere)


def test_wave_fehler_wird_ein_satz(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    s = _kopie(tmp_path)
    echt = probe._stille_schreiben
    aufrufe: list[int] = []

    def stille(pfad: Path, dauer_s: float) -> None:
        aufrufe.append(1)
        if len(aufrufe) == 31:                      # zahl-v0, Render mit Skill (je Folie fuenf, 15 je Vorlage)
            raise wave.Error("unbekannte Art")
        echt(pfad, dauer_s)

    monkeypatch.setattr(probe, "_stille_schreiben", stille)
    satz = _nur_diese_ohne_bild(s, probe_folien(s, renderer=_Attrappe()), "zahl-v0")
    assert "(Error)" in satz


def test_wave_fehler_im_render_ohne_skill(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    s = _kopie(tmp_path)
    echt = probe._stille_schreiben
    aufrufe: list[int] = []

    def stille(pfad: Path, dauer_s: float) -> None:
        aufrufe.append(1)
        if len(aufrufe) == 32:                      # zahl-v0, Render ohne Skill
            raise wave.Error("unbekannte Art")
        echt(pfad, dauer_s)

    monkeypatch.setattr(probe, "_stille_schreiben", stille)
    satz = _nur_diese_ohne_bild(s, probe_folien(s, renderer=_Attrappe()), "zahl-v0")
    assert "(Error)" in satz and "ohne Stilblatt" in satz


# --- ergebnis.json atomar ---------------------------------------------------------------------


def test_ergebnis_json_ersetzen_scheitert(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    s = _kopie(tmp_path)
    probe_folien(s, renderer=_Attrappe())
    datei = _ziel(s) / "ergebnis.json"
    assert datei.is_file()

    def ersetzen(*args: object, **kwargs: object) -> None:
        raise PermissionError(13, "Zugriff verweigert")

    monkeypatch.setattr(probe.os, "replace", ersetzen)
    ergebnis = probe_folien(s, renderer=_Attrappe({"code-v0": _MAGENTA}))
    *folien_saetze, satz = ergebnis["fehler"]
    assert folien_saetze == ["Probe-Folie code-v0: Text läuft über."]
    assert satz == "ergebnis.json ließ sich nicht schreiben (PermissionError). Das alte ergebnis.json wurde entfernt."
    assert not datei.exists()
    assert sorted(p.name for p in (_ziel(s)).iterdir()) == _PNGS


def test_ergebnis_json_kodieren_scheitert(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    s = _kopie(tmp_path)
    echt = json.dumps

    def dumps(*args: Any, **kwargs: Any) -> str:
        text = echt(*args, **kwargs)                             # nur das eingerueckte ergebnis.json wird kaputt
        return text + "\ud800" if kwargs.get("indent") else text   # einsamer Surrogat: UnicodeEncodeError

    monkeypatch.setattr(probe.json, "dumps", dumps)
    ergebnis = probe_folien(s, renderer=_Attrappe())
    assert ergebnis["fehler"] == ["ergebnis.json ließ sich nicht schreiben (UnicodeEncodeError)."]
    assert sorted(p.name for p in (_ziel(s)).iterdir()) == _PNGS


# --- der Eintrag bildpruefung/<name> in der Ablage --------------------------------------------


def test_probe_als_datei_wird_abgewiesen(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    _ziel(s).parent.mkdir(parents=True)
    _ziel(s).write_bytes(b"keine Probe")
    r = _Attrappe()
    ergebnis = probe_folien(s, renderer=r)
    assert ergebnis == _abgewiesen(s, "Der Eintrag bildpruefung/probe-kopie/allgemein der Ablage ist eine Verknüpfung "
                                      "oder kein Ordner; Probe-Folien werden nicht geschrieben.")
    assert r.aufrufe == [] and (_ziel(s)).read_bytes() == b"keine Probe"


def _verknuepfen(link: Path, ziel: Path) -> bool:
    """Symbolischer Link, unter Windows sonst eine Junction; False, wenn die Plattform keins von beiden erlaubt."""
    try:
        os.symlink(ziel, link, target_is_directory=True)
        return True
    except (OSError, NotImplementedError):
        pass
    if os.name == "nt":
        try:
            import _winapi
            _winapi.CreateJunction(str(ziel), str(link))
            return True
        except (ImportError, AttributeError, OSError):
            return False
    return False


def test_probe_als_verknuepfung_wird_abgewiesen(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    anderswo = tmp_path / "anderswo"
    anderswo.mkdir()
    link = _ziel(s)
    link.parent.mkdir(parents=True)
    if not _verknuepfen(link, anderswo):
        pytest.skip("Die Plattform erlaubt hier weder Link noch Junction.")
    try:
        r = _Attrappe()
        ergebnis = probe_folien(s, renderer=r)
        assert ergebnis["folien"] == {} and len(ergebnis["fehler"]) == 1
        assert ergebnis["fehler"][0].startswith("Der Eintrag bildpruefung/probe-kopie/allgemein der Ablage ist eine "
                                                "Verknüpfung")
        assert r.aufrufe == [] and list(anderswo.iterdir()) == []
    finally:                                    # nur die Verknuepfung entfernen, nie ihr Ziel
        if os.name == "nt":
            os.rmdir(link)
        else:
            link.unlink()


# --- WerkbankRenderer ohne Kindprozess --------------------------------------------------------


def test_ffmpeg_argumente() -> None:
    mp4 = Path("a") / "probe.mp4"
    b = standbild_argumente(mp4, 3.5, Path("c") / "titel.png")
    assert b[0] == "ffmpeg" and b[-1] == str(Path("c") / "titel.png") and b[b.index("-i") + 1] == str(mp4)
    assert b[b.index("-ss") + 1] == "3.500" and b[b.index("-frames:v") + 1] == "1"
    assert "-y" in b and "npm" not in b and "-n" not in b


class _LaufAttrappe:
    """Steht fuer ``video_rendern._lauf``: startet nichts, merkt sich den Aufruf und schreibt (wenn ``schreiben``)
    die Datei hinter ``--output``; mit ``ausnahme`` wirft sie, sonst liefert sie ``code``."""

    def __init__(self, code: int = 0, schreiben: bool = True, ausnahme: BaseException | None = None) -> None:
        self.code, self.schreiben, self.ausnahme = code, schreiben, ausnahme
        self.aufrufe: list[dict[str, Any]] = []

    def __call__(self, args: list[str], zeitlimit_s: float, cwd: Path | None, env: dict[str, str],
                 protokoll: Path | None = None) -> int:
        komposition = Path(args[args.index("--composition") + 1])
        self.aufrufe.append({"args": list(args), "zeitlimit_s": zeitlimit_s, "cwd": cwd, "env": dict(env),
                             "protokoll": protokoll, "html": komposition.read_text(encoding="utf-8"),
                             "schrift": (komposition.parent / "schriften" / "a.woff2").is_file()})
        if self.ausnahme is not None:
            raise self.ausnahme
        if self.schreiben:
            Path(args[args.index("--output") + 1]).write_bytes(b"mp4")
        return self.code


def _lauf_attrappe(monkeypatch: pytest.MonkeyPatch, **art: Any) -> _LaufAttrappe:
    """HyperFrames gilt als eingerichtet; ``video_rendern._lauf`` ist die Attrappe. ``video_rendern.rendern`` (der Weg
    des echten Videos) darf die Probe nicht mehr nehmen."""
    lauf = _LaufAttrappe(**art)

    def kein_rendern(*args: object, **kwargs: object) -> None:
        raise AssertionError("Die Probe rendert nicht ueber video_rendern.rendern")

    monkeypatch.setattr(video_rendern, "eingerichtet", lambda: True)
    monkeypatch.setattr(video_rendern, "_lauf", lauf)
    monkeypatch.setattr(video_rendern, "rendern", kein_rendern)
    return lauf


def _bau(tmp_path: Path, html: str = "<html></html>", name: str = "bau") -> Path:
    bau = tmp_path / name
    (bau / "schriften").mkdir(parents=True)
    (bau / "index.html").write_text(html, encoding="utf-8")
    (bau / "schriften" / "a.woff2").write_bytes(b"a")
    return bau


def _pfade(args: list[str]) -> tuple[Path, Path]:
    return Path(args[args.index("--composition") + 1]), Path(args[args.index("--output") + 1])


def test_werkbank_renderer_spiegelt_und_raeumt_auf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                   werkbank: Path) -> None:
    lauf = _lauf_attrappe(monkeypatch)
    bau = _bau(tmp_path)
    WerkbankRenderer().rendern(bau / "index.html", bau / "probe.mp4")

    aufruf, = lauf.aufrufe
    komposition, ziel = _pfade(aufruf["args"])
    assert re.fullmatch(r"probe-[0-9a-f]{8}", komposition.parent.name)
    assert komposition.parent.parent == (werkbank / "renders").resolve() and komposition.name == "index.html"
    assert komposition.is_absolute() and ziel.is_absolute() and ziel.parent == komposition.parent
    assert aufruf["schrift"] and aufruf["html"] == "<html></html>"
    # wie video_rendern.rendern: Arbeitsordner der Werkbank, DO_NOT_TRACK, Zeitlimit des Renderers, kein Protokoll
    assert aufruf["cwd"] == video_rendern.WERKBANK and aufruf["env"]["DO_NOT_TRACK"] == "1"
    assert aufruf["zeitlimit_s"] == probe.RENDER_ZEITLIMIT_S and aufruf["protokoll"] is None
    assert WerkbankRenderer(12.5).rendern(bau / "index.html", bau / "zwei.mp4") is None
    assert lauf.aufrufe[1]["zeitlimit_s"] == 12.5
    assert (bau / "probe.mp4").read_bytes() == b"mp4"
    assert list((werkbank / "renders").iterdir()) == []


def test_probe_rendert_mit_den_argumenten_der_werkbank_und_verlustfrei(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                     werkbank: Path) -> None:
    """Bedingung 2 und 3: genau ``video_rendern.render_argumente(...)`` (die echte Funktion, keine Kopie) und dahinter
    nur die vier Eintraege der verlustfreien Kodierung."""
    assert probe.PROBE_KODIERUNG == ("--crf", "0", "--chroma-subsampling", "444")
    assert probe.KODIERUNG == "crf0-444"
    lauf = _lauf_attrappe(monkeypatch)
    bau = _bau(tmp_path)
    WerkbankRenderer().rendern(bau / "index.html", bau / "probe.mp4")
    args = lauf.aufrufe[0]["args"]
    komposition, ziel = _pfade(args)
    assert args == [*video_rendern.render_argumente(komposition, ziel), "--crf", "0", "--chroma-subsampling", "444"]
    assert args == probe.probe_render_argumente(komposition, ziel)


def test_probe_argumente_folgen_der_quelle_der_werkbank(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                        werkbank: Path) -> None:
    """Aendert die Werkbank ihre Argumente, aendern sich die der Probe mit: sie werden zur Laufzeit dort geholt."""
    echt = video_rendern.render_argumente

    def anders(komposition: Path, ziel: Path) -> list[str]:
        return [*echt(komposition, ziel)[:-1], "60", "--quality", "high"]

    monkeypatch.setattr(video_rendern, "render_argumente", anders)
    lauf = _lauf_attrappe(monkeypatch)
    bau = _bau(tmp_path)
    WerkbankRenderer().rendern(bau / "index.html", bau / "probe.mp4")
    args = lauf.aufrufe[0]["args"]
    assert args == [*anders(*_pfade(args)), *probe.PROBE_KODIERUNG]


_FREMDE_WERTE = {"PROBE_KODIERUNG": "--crf 23", "KODIERUNG": "crf23-420", "CRF": "23", "PROBE_CRF": "23",
                 "HYPERFRAMES_CRF": "23", "HYPERFRAMES_CHROMA_SUBSAMPLING": "420", "CHROMA_SUBSAMPLING": "420"}


def test_kodierung_fest_umgebung_skill_und_aufrufer_aendern_nichts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                   werkbank: Path) -> None:
    """Bedingung 3: die Werte kommen weder aus der Umgebung noch aus dem Skill noch aus einem Aufrufparameter."""
    import inspect

    for name, wert in _FREMDE_WERTE.items():
        monkeypatch.setenv(name, wert)
    s = skill_laden(MUSTER_SKILL)
    seiten = [probe_html("titel", s, None, 0), probe_html("titel", None, marke_mit_skill({}, s), 0),
              probe_html("code", None, None, 2)]
    lauf = _lauf_attrappe(monkeypatch)
    for i, html in enumerate(seiten):
        bau = _bau(tmp_path, html, f"bau-{i}")
        WerkbankRenderer().rendern(bau / "index.html", bau / "probe.mp4")
    assert len(lauf.aufrufe) == len(seiten)
    for aufruf in lauf.aufrufe:
        args = aufruf["args"]
        assert args == [*video_rendern.render_argumente(*_pfade(args)), *probe.PROBE_KODIERUNG]
        assert args.count("--crf") == 1 and args.count("--chroma-subsampling") == 1
    assert list(inspect.signature(WerkbankRenderer).parameters) == ["zeitlimit_s"]
    assert list(inspect.signature(WerkbankRenderer.rendern).parameters) == ["self", "html_datei", "ziel_mp4"]
    assert list(inspect.signature(probe.probe_render_argumente).parameters) == ["komposition", "ziel"]


@pytest.mark.parametrize("art", [{"code": 1}, {"schreiben": False},
                                 {"ausnahme": RenderFehler("Zeitlimit beim Rendern ueberschritten.")}],
                         ids=["exit-1", "keine-datei", "zeitlimit"])
def test_werkbank_renderer_raeumt_bei_fehler_auf(art: dict, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                 werkbank: Path) -> None:
    _lauf_attrappe(monkeypatch, **art)
    bau = _bau(tmp_path)
    with pytest.raises(RenderFehler, match="fehlgeschlagen|Zeitlimit"):
        WerkbankRenderer().rendern(bau / "index.html", bau / "probe.mp4")
    assert list((werkbank / "renders").iterdir()) == []
    assert not (bau / "probe.mp4").exists()


def test_werkbank_renderer_ohne_hyperframes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, werkbank: Path) -> None:
    bau = tmp_path / "bau"
    bau.mkdir()
    (bau / "index.html").write_text("<html></html>", encoding="utf-8")
    monkeypatch.setattr(video_rendern, "eingerichtet", lambda: False)
    with pytest.raises(RenderFehler, match="nicht eingerichtet"):
        WerkbankRenderer().rendern(bau / "index.html", bau / "probe.mp4")
    assert not (werkbank / "renders").exists()


class _FalschesRun:
    """Steht fuer subprocess.run: startet nichts, prueft die Art des Aufrufs und schreibt die Zieldatei."""

    def __init__(self, inhalt: bytes, code: int = 0) -> None:
        self.inhalt, self.code = inhalt, code
        self.aufrufe: list[tuple[list[str], dict]] = []

    def __call__(self, args: list[str], **kwargs: Any) -> subprocess.CompletedProcess:
        self.aufrufe.append((list(args), kwargs))
        if self.code == 0:
            Path(args[-1]).write_bytes(self.inhalt)
        return subprocess.CompletedProcess(args, self.code)


def _ffmpeg_attrappe(monkeypatch: pytest.MonkeyPatch, inhalt: bytes, code: int = 0) -> _FalschesRun:
    lauf = _FalschesRun(inhalt, code)
    monkeypatch.setattr(probe.shutil, "which", lambda name: f"/bin/{name}" if name == "ffmpeg" else None)
    monkeypatch.setattr(probe.subprocess, "run", lauf)
    return lauf


def _art_des_aufrufs(kwargs: dict) -> None:
    assert kwargs["stdin"] is subprocess.DEVNULL
    assert kwargs["stdout"] not in (None, subprocess.PIPE) and kwargs["stderr"] == subprocess.STDOUT
    assert not kwargs.get("shell") and not kwargs.get("capture_output")
    assert 0 < kwargs["timeout"] <= 300


def test_bereich_argumente() -> None:
    mp4, ziel = Path("a") / "probe.mp4", Path("b") / "bereich.rgb"
    a = bereich_argumente(mp4, 3.5, 4, 28, 1912, 68, ziel)
    assert a[a.index("-vf") + 1] == "format=rgb24,crop=1912:68:4:28"
    assert a[a.index("-f") + 1] == "rawvideo" and a[a.index("-pix_fmt") + 1] == "rgb24"
    assert a[0] == "ffmpeg" and a[-1] == str(ziel) and a[a.index("-i") + 1] == str(mp4)
    assert a[a.index("-ss") + 1] == "3.500" and a[a.index("-frames:v") + 1] == "1"
    assert "-y" in a and "npm" not in a


def test_werkbank_renderer_bereich(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    daten = bytes(range(256)) * 40 + bytes(range(128))                 # 144 x 24 x 3 = 10368 Bytes
    lauf = _ffmpeg_attrappe(monkeypatch, daten)
    mp4 = tmp_path / "probe.mp4"
    assert WerkbankRenderer().bereich(mp4, 3.5, *MARKER_STREIFEN) == daten
    (args, kwargs), = lauf.aufrufe
    assert args[0] == "/bin/ffmpeg" and args[1:-1] == bereich_argumente(mp4, 3.5, *MARKER_STREIFEN,
                                                                         Path(args[-1]))[1:-1]
    assert not Path(args[-1]).exists()
    _art_des_aufrufs(kwargs)


def test_werkbank_renderer_bereich_falsche_laenge(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _ffmpeg_attrappe(monkeypatch, b"\x00" * 30)
    with pytest.raises(RenderFehler, match="30"):
        WerkbankRenderer().bereich(tmp_path / "probe.mp4", 3.5, 0, 0, 120, 24)
    for falsch in ((0, 0, 0, 24), (0, 0, 120, -1), (-1, 0, 120, 24), (1900, 0, 120, 24), (0, 1070, 120, 24)):
        with pytest.raises(RenderFehler):
            WerkbankRenderer().bereich(tmp_path / "probe.mp4", 3.5, *falsch)


def test_werkbank_renderer_standbild(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = _ffmpeg_attrappe(monkeypatch, b"png")
    ziel = tmp_path / "probe" / "titel.png"
    WerkbankRenderer().standbild(tmp_path / "probe.mp4", 3.5, ziel)
    (args, kwargs), = lauf.aufrufe
    assert args == ["/bin/ffmpeg", *standbild_argumente(tmp_path / "probe.mp4", 3.5, ziel)[1:]]
    assert ziel.read_bytes() == b"png"
    _art_des_aufrufs(kwargs)


def test_werkbank_renderer_ffmpeg_fehler(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _ffmpeg_attrappe(monkeypatch, b"", code=1)
    with pytest.raises(RenderFehler):
        WerkbankRenderer().standbild(tmp_path / "probe.mp4", 3.5, tmp_path / "titel.png")
    monkeypatch.setattr(probe.shutil, "which", lambda name: None)
    with pytest.raises(RenderFehler, match="ffmpeg"):
        WerkbankRenderer().bereich(tmp_path / "probe.mp4", 3.5, *MARKER_STREIFEN)


def test_werkbank_renderer_zeitlimit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def zu_lang(args: list[str], **kwargs: Any) -> None:
        raise subprocess.TimeoutExpired(args, kwargs["timeout"])

    monkeypatch.setattr(probe.shutil, "which", lambda name: "/bin/ffmpeg")
    monkeypatch.setattr(probe.subprocess, "run", zu_lang)
    with pytest.raises(RenderFehler, match="Zeitlimit"):
        WerkbankRenderer().standbild(tmp_path / "probe.mp4", 3.5, tmp_path / "titel.png")


def test_werkbank_renderer_oserror_wird_renderfehler(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                     werkbank: Path) -> None:
    bau = _bau(tmp_path)
    _lauf_attrappe(monkeypatch, ausnahme=PermissionError(13, "Zugriff verweigert", str(werkbank / "renders")))
    with pytest.raises(RenderFehler) as info:
        WerkbankRenderer().rendern(bau / "index.html", bau / "probe.mp4")
    assert "PermissionError" in info.value.grund and str(werkbank) not in info.value.grund
    assert "probe-" not in info.value.grund
    assert list((werkbank / "renders").iterdir()) == []


def test_werkbank_renderer_ziel_nicht_anlegbar(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                               werkbank: Path) -> None:
    bau = _bau(tmp_path)
    (tmp_path / "datei").write_bytes(b"")
    _lauf_attrappe(monkeypatch)
    with pytest.raises(RenderFehler) as info:
        WerkbankRenderer().rendern(bau / "index.html", tmp_path / "datei" / "unter" / "probe.mp4")
    assert str(tmp_path) not in info.value.grund
    assert list((werkbank / "renders").iterdir()) == []


def test_werkbank_renderer_standbild_ordner_nicht_anlegbar(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = _ffmpeg_attrappe(monkeypatch, b"png")
    (tmp_path / "datei").write_bytes(b"")
    with pytest.raises(RenderFehler) as info:
        WerkbankRenderer().standbild(tmp_path / "probe.mp4", 3.5, tmp_path / "datei" / "titel.png")
    assert lauf.aufrufe == [] and str(tmp_path) not in info.value.grund


def test_werkbank_renderer_protokoll_nicht_anlegbar(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _ffmpeg_attrappe(monkeypatch, bytes(_MAGENTA))

    def kein_protokoll(*args: object, **kwargs: object) -> None:
        raise OSError(28, "voll")

    monkeypatch.setattr(probe.tempfile, "TemporaryFile", kein_protokoll)
    with pytest.raises(RenderFehler):
        WerkbankRenderer().bereich(tmp_path / "probe.mp4", 3.5, *MARKER_STREIFEN)
    with pytest.raises(RenderFehler):
        WerkbankRenderer().standbild(tmp_path / "probe.mp4", 3.5, tmp_path / "titel.png")


def test_werkbank_renderer_subprocess_fehler(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                             werkbank: Path) -> None:
    def kaputt(args: list[str], **kwargs: Any) -> None:
        raise subprocess.SubprocessError("kaputt")

    monkeypatch.setattr(probe.shutil, "which", lambda name: "/bin/ffmpeg")
    monkeypatch.setattr(probe.subprocess, "run", kaputt)
    with pytest.raises(RenderFehler, match="SubprocessError"):
        WerkbankRenderer().standbild(tmp_path / "probe.mp4", 3.5, tmp_path / "titel.png")
    with pytest.raises(RenderFehler, match="SubprocessError"):
        WerkbankRenderer().bereich(tmp_path / "probe.mp4", 3.5, *MARKER_STREIFEN)

    bau = _bau(tmp_path)
    _lauf_attrappe(monkeypatch, ausnahme=subprocess.TimeoutExpired(["npx"], 1.0))
    with pytest.raises(RenderFehler, match="TimeoutExpired"):
        WerkbankRenderer().rendern(bau / "index.html", bau / "probe.mp4")
    assert list((werkbank / "renders").iterdir()) == []


# --- verlustfreie Probe (Abnahme Lauf 2): Platte bleibt sauber, womit nennt die Kodierung --------------------


class _FfmpegSchwarz:
    """Steht fuer subprocess.run bei ffmpeg: ein Bereich (``crop=b:h:x:y``) wird ``b*h*3`` schwarze Bytes, ein
    Standbild ``png``. Prueft, dass das gelesene Video noch da ist."""

    def __init__(self) -> None:
        self.aufrufe = 0

    def __call__(self, args: list[str], **kwargs: Any) -> subprocess.CompletedProcess:
        self.aufrufe += 1
        assert Path(args[args.index("-i") + 1]).is_file()
        if "-vf" in args:
            zuschnitt = re.search(r"crop=(\d+):(\d+):", args[args.index("-vf") + 1])
            assert zuschnitt is not None
            Path(args[-1]).write_bytes(bytes(int(zuschnitt[1]) * int(zuschnitt[2]) * 3))
        else:
            Path(args[-1]).write_bytes(b"png")
        return subprocess.CompletedProcess(args, 0)


def _temp_im_testordner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    temp = tmp_path / "temp"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    return temp


def test_ganze_probe_ueber_den_werkbank_renderer_laesst_nichts_liegen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                       werkbank: Path) -> None:
    """Erfolgsfall durch den echten Renderer (nur ``_lauf`` und ffmpeg sind Attrappen): jeder der 145 Renders ist
    verlustfrei, danach liegt weder ein Bauordner noch ein MP4 noch ein Spiegel unter ``renders`` herum."""
    temp = _temp_im_testordner(tmp_path, monkeypatch)
    lauf = _lauf_attrappe(monkeypatch)
    ffmpeg = _FfmpegSchwarz()
    monkeypatch.setattr(probe.shutil, "which", lambda name: f"/bin/{name}" if name == "ffmpeg" else None)
    monkeypatch.setattr(probe.subprocess, "run", ffmpeg)
    s = _kopie(tmp_path)
    ergebnis = probe_folien(s)
    # schwarze Bilder: kein Marker "lief", also auch ohne Messbilder ohne Stilblatt
    assert len(lauf.aufrufe) == 5 * len(PROBE_FOLIEN) and ffmpeg.aufrufe > len(lauf.aufrufe)
    assert all(a["args"][-4:] == list(probe.PROBE_KODIERUNG) for a in lauf.aufrufe)
    assert list(ergebnis["folien"]) == list(PROBE_FOLIEN) and ergebnis["womit"]["kodierung"] == "crf0-444"
    assert list(temp.iterdir()) == [] and list((werkbank / "renders").iterdir()) == []
    assert sorted(p.name for p in _ziel(s).iterdir()) == sorted([*_PNGS, "ergebnis.json"])


@pytest.mark.parametrize("art", [{"ausnahme": RenderFehler("Zeitlimit beim Rendern ueberschritten.")}, {"code": 1},
                                 {"ausnahme": PermissionError(13, "Zugriff verweigert")}],
                         ids=["zeitlimit", "exit-1", "oserror"])
def test_ganze_probe_raeumt_auf_wenn_der_render_wirft(art: dict, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                     werkbank: Path) -> None:
    temp = _temp_im_testordner(tmp_path, monkeypatch)
    lauf = _lauf_attrappe(monkeypatch, **art)
    s = _kopie(tmp_path)
    ergebnis = probe_folien(s, renderer=WerkbankRenderer())
    assert len(lauf.aufrufe) == len(PROBE_FOLIEN) and ergebnis["folien"] == {} and ergebnis["bestanden"] is False
    assert len(ergebnis["fehler"]) == len(PROBE_FOLIEN)
    assert list(temp.iterdir()) == [] and list((werkbank / "renders").iterdir()) == []
    assert sorted(p.name for p in _ziel(s).iterdir()) == ["ergebnis.json"]


@pytest.mark.parametrize("fehler_bei", [None, "titel"], ids=["erfolg", "render-wirft"])
def test_bauordner_verschwinden_auch_mit_dem_platzhalter(fehler_bei: str | None, tmp_path: Path,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    temp = _temp_im_testordner(tmp_path, monkeypatch)
    r = _Attrappe(fehler_bei=fehler_bei)
    probe_folien(_kopie(tmp_path), renderer=r)
    assert r.bauordner and all(not b["ordner"].exists() for b in r.bauordner.values())
    assert list(temp.iterdir()) == []


def test_womit_nennt_die_kodierung_und_die_pruefsumme_deckt_sie(tmp_path: Path,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    """``womit.kodierung`` steht im Ergebnis; geaendert wird sie nur in ``probe.py``, und das deckt ``womit.skript``."""
    assert bildpruefung.PRUEF_CODE["probe.py"] == Path(probe.__file__).resolve()
    text = Path(probe.__file__).read_text(encoding="utf-8")
    assert 'PROBE_KODIERUNG = ("--crf", "0", "--chroma-subsampling", "444")' in text
    vorher = bildpruefung.skript_summe()
    kopie = tmp_path / "probe.py"
    kopie.write_text(text.replace('"--crf", "0"', '"--crf", "18"', 1), encoding="utf-8")
    monkeypatch.setitem(bildpruefung.PRUEF_CODE, "probe.py", kopie)
    assert bildpruefung.skript_summe() != vorher
    assert PRUEF_VERSION == 8


# --- Fix-Runde 6, P2: die Wirkung der Ersatzwerte gehoert zur Wirkung des Skills ---------------------------
#
# Gelten Ersatzwerte (huelle.marke_mit_skill aendert die Werte der Marke), bekommt jede Folie einen Render A: die
# Marke, wie sie gegeben ist, skill=None, ohne Block. Vorbestehend ist nur, was A zeigt. Die Attrappe nennt diesen
# Render "marke"; B ist "ohne" (mit Stilblatt) oder "mit" (ohne Stilblatt).

_VOLL = {"akzent": "#123456", "schrift_anzeige": "playfair", "schrift_text": "dm-sans", "grund_art": "hell"}
_GANZ = bildpruefung.BILD_OHNE_STREIFEN


def _leer(tmp_path: Path, name: str = "leer", **anpassung: Any) -> Skill:
    ordner = skill_kopieren(tmp_path / "ablage", name, bild=False, **anpassung)
    (ordner / "stilblatt.css").write_text("", encoding="utf-8")
    return skill_laden(ordner)


def _anders(art: str, folien: tuple[str, ...] = tuple(PROBE_FOLIEN)) -> dict:
    """Das ganze Bild (ohne Markerleiste) im Render ``art`` anders als in den anderen Renders (je Bereich ein Objekt
    fuer alle Folien, damit der Speicher klein bleibt)."""
    bytes_je_bereich = {b: bytes([77]) * (b[2] * b[3] * 3) for b in _GANZ}
    return {(f, art, b): bytes_je_bereich[b] for f in folien for b in _GANZ}


def test_ganzes_bild_ohne_markerleiste() -> None:
    x, y, breite, hoehe = MARKER_STREIFEN
    assert (x, y) == (0, 0)
    assert _GANZ == ((breite, 0, bildpruefung.BILD_BREITE - breite, hoehe),
                     (0, hoehe, bildpruefung.BILD_BREITE, bildpruefung.BILD_HOEHE - hoehe))


def test_ersatzwerte_geben_einen_dritten_render(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    r = _Attrappe()
    ergebnis = probe_folien(s, renderer=r)                     # allgemein: die Ersatzwerte gelten immer
    assert [a for a in r.aufrufe if a[0] == "rendern"] == [("rendern", f, art) for _, _, f in _PAARE
                                                           for art in ("mit", "ohne", "marke", *MESSBILDER)]
    for v, n, f in _PAARE:
        assert r.bauordner[(f, "marke")]["html"] == probe_html(v, None, None, n, voll=f in _VOLL_FOLIEN)
        assert r.bauordner[(f, "marke")]["schriften"] == sorted(video_slides.schrift_dateien({}))
        for art, erwartet in (("mit", (MARKER_STREIFEN, *RAHMEN_BEREICHE[n], *_GANZ)),
                              ("ohne", (MARKER_STREIFEN, *RAHMEN_BEREICHE[n], *_GANZ)),
                              ("marke", (MARKER_STREIFEN, *RAHMEN_BEREICHE[n], *_GANZ))):
            assert [a[4] for a in r.aufrufe if a[0] == "bereich" and a[1] == f and a[2] == art] == list(erwartet)
    assert ergebnis["bestanden"] is True and ergebnis["fehler"] == []
    assert ergebnis["folien"]["titel-v0"]["skript_lief"] == {"mit": True, "ohne": True, "nur_marke": True,
                                                             **_MESS_JA}
    assert ergebnis["folien"]["titel-v0"]["ersatzwerte"] == {
        "mit_ersatz": {"ueberlauf": False, "ausserhalb": False, "verdeckt": False, "kontrast": False},
        "nur_marke": {"ueberlauf": False, "ausserhalb": False, "verdeckt": False, "kontrast": False},
        "bild_gleich": None}


def test_ersatzwerte_ohne_stilblatt_zwei_renders(tmp_path: Path) -> None:
    s = _leer(tmp_path)
    marke = {"akzent": "#123456"}
    r = _Attrappe()
    ergebnis = probe_folien(s, mandant="firma-a", marke=marke, renderer=r)
    assert [a for a in r.aufrufe if a[0] == "rendern"] == [("rendern", f, art) for _, _, f in _PAARE
                                                           for art in ("mit", "marke")]
    for v, n, f in _PAARE:
        assert r.bauordner[(f, "marke")]["html"] == probe_html(v, None, marke, n, voll=f in _VOLL_FOLIEN)
    assert ergebnis["bestanden"] is True                        # ohne Stilblatt keine Messbilder
    assert ergebnis["folien"]["zahl-v1"]["skript_lief"] == {"mit": True, "ohne": None, "nur_marke": True,
                                                            **_MESS_NEIN}
    assert ergebnis["folien"]["zahl-v1"]["sichtbarkeit"] is None


def test_ohne_ersatzwerte_renders_wie_bisher(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    r = _Attrappe()
    ergebnis = probe_folien(s, mandant="firma-a", marke=_VOLL, renderer=r)
    # Marke mit allen vier Werten: C, B, Kennbild, Grundbild (vor Pruef-Version 8: 2 * 27 = 54)
    assert [a for a in r.aufrufe if a[0] == "rendern"] == [("rendern", f, art) for _, _, f in _PAARE
                                                           for art in ("mit", "ohne", *MESSBILDER)]
    assert len([a for a in r.aufrufe if a[0] == "rendern"]) == 4 * 29 == 116
    assert [a for a in r.aufrufe if a[0] == "bereich"] == [
        ("bereich", f, art, STANDBILD_BEI_S, b) for _, n, f in _PAARE for art in ("mit", "ohne", *MESSBILDER)
        for b in (MARKER_STREIFEN, *(() if art in MESSBILDER else RAHMEN_BEREICHE[n]), *_GANZ)]
    assert ergebnis["bestanden"] is True
    assert all(e["skript_lief"]["nur_marke"] is None and e["ersatzwerte"] is None
               for e in ergebnis["folien"].values())
    leer = probe_folien(_leer(tmp_path), mandant="firma-a", marke=_VOLL, renderer=(r2 := _Attrappe()))
    assert [a for a in r2.aufrufe if a[0] == "rendern"] == [("rendern", f, "mit") for _, _, f in _PAARE]
    assert leer["bestanden"] is True


def test_befund_nur_mit_ersatzwerten_ist_fehler(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    ergebnis = probe_folien(s, renderer=_Attrappe(befunde={("code-v1", "ohne"): {"ueberlauf"}}))
    assert ergebnis["fehler"] == ["Probe-Folie code-v1: Die Ersatzwerte des Skills führen zu: Überlauf."]
    assert ergebnis["hinweise"] == [] and ergebnis["vorbestehend"] == [] and ergebnis["bestanden"] is False
    assert ergebnis["folien"]["code-v1"]["ersatzwerte"]["mit_ersatz"]["ueberlauf"] is True


def test_befund_auch_ohne_skill_und_gleiches_bild_ist_vorbestehend(tmp_path: Path) -> None:
    befunde = {("agenda-v2", "ohne"): {"kontrast"}, ("agenda-v2", "marke"): {"kontrast"}}
    ergebnis = probe_folien(_kopie(tmp_path), renderer=_Attrappe(befunde=befunde))
    assert ergebnis["fehler"] == [] and ergebnis["bestanden"] is True
    assert ergebnis["hinweise"] == ["Probe-Folie agenda-v2: kontrast vorbestehend (auch ohne Stilblatt)."]
    assert ergebnis["vorbestehend"] == [{"folie": "agenda-v2", "befund": "kontrast"}]
    assert ergebnis["folien"]["agenda-v2"]["ersatzwerte"]["bild_gleich"] is True


def test_gelber_akzent_hinter_vorbestehendem_kontrast_ist_fehler(tmp_path: Path) -> None:
    """Der nachgestellte Fall aus dem Review: Gelb auf hellem Grund als Ersatz-Akzent fuer firma-a (ohne Akzent),
    hinter einem Kontrast-Befund, den jede Folie auch ohne den Skill zeigt. Die Marker sind je Art und Folie ein Bit;
    dass das Bild ein anderes ist, verraet die Wirkung."""
    s = _leer(tmp_path, akzent="#FFFF00", grund="hell")
    marke = {"schrift_anzeige": "playfair", "schrift_text": "dm-sans", "grund_art": "hell"}
    assert marke_mit_skill(marke, s)["akzent"] == "#FFFF00"
    befunde = {(f, art): {"kontrast"} for f in PROBE_FOLIEN for art in ("mit", "marke")}
    ergebnis = probe_folien(s, mandant="firma-a", marke=marke,
                            renderer=_Attrappe(befunde=befunde, bereich_ersatz=_anders("mit")))
    assert ergebnis["bestanden"] is False and ergebnis["vorbestehend"] == [] and ergebnis["hinweise"] == []
    assert ergebnis["fehler"] == [f"Probe-Folie {f}: Die Ersatzwerte des Skills verändern eine Folie, die schon ohne "
                                  "den Skill Kontrast unter 4.5 zeigt; ob es schlimmer wurde, ist nicht messbar."
                                  for f in PROBE_FOLIEN]
    assert ergebnis["folien"]["titel-v0"]["ersatzwerte"]["bild_gleich"] is False
    assert bildpruefung.bild_freigabe(s, mandant="firma-a", marke=marke).startswith(
        "Skill leer: Bildprüfung für Marke firma-a nicht bestanden: Probe-Folie titel-v0: Die Ersatzwerte")
    gleich = probe_folien(s, mandant="firma-a", marke=marke, renderer=_Attrappe(befunde=befunde))
    assert gleich["bestanden"] is True and len(gleich["vorbestehend"]) == len(PROBE_FOLIEN)


def test_render_der_marke_ohne_lauf_ist_nicht_gemessen(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    ergebnis = probe_folien(s, renderer=_Attrappe(ohne_lauf={("zitat-v2", "marke")}))
    assert ergebnis["fehler"] == ["Probe-Folie zitat-v2: Das Prüfskript lief nicht."]
    assert ergebnis["folien"]["zitat-v2"]["skript_lief"] == {"mit": True, "ohne": True, "nur_marke": False,
                                                             **_MESS_JA}
    assert ergebnis["bestanden"] is False


def test_rahmen_der_marke_anders_ist_allein_kein_fehler(tmp_path: Path) -> None:
    """Ein Ersatz-Akzent faerbt den Rahmen einer Marke ohne Akzent zu Recht um; ohne Befund kein Fehler."""
    bereiche = {(f, "marke", b): bytes([90]) * (b[2] * b[3] * 3) for _, n, f in _PAARE for b in RAHMEN_BEREICHE[n]}
    ergebnis = probe_folien(_kopie(tmp_path), renderer=_Attrappe(bereich_ersatz={**bereiche, **_anders("marke")}))
    assert ergebnis["fehler"] == [] and ergebnis["bestanden"] is True


def test_stilblatt_mit_ersatzwerten_weiter_gegen_b(tmp_path: Path) -> None:
    befunde = {("zahl-v0", "mit"): {"verdeckt"}, ("zahl-v0", "marke"): {"verdeckt"}}
    ergebnis = probe_folien(_kopie(tmp_path), renderer=_Attrappe(befunde=befunde, rahmen_anders={"titel-v1"}))
    assert ergebnis["fehler"] == ["Probe-Folie titel-v1: Das Stilblatt verändert den Marken-Rahmen.",
                                  "Probe-Folie zahl-v0: Das Stilblatt verdeckt Text."]
    assert ergebnis["vorbestehend"] == [] and ergebnis["bestanden"] is False


def test_fehler_im_render_der_marke(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    r = _Attrappe(ausnahme=("rendern", "agenda-v1", RenderFehler("Render kaputt"), "marke"))
    ergebnis = probe_folien(s, renderer=r)
    assert ergebnis["fehler"] == ["Probe-Folie agenda-v1: Vergleich mit der Marke allein: Render kaputt"]
    assert "agenda-v1" not in ergebnis["folien"] and not (_ziel(s) / "agenda-v1.png").exists()
    assert ergebnis["bestanden"] is False


# --- Schlusspruefung: die Probe gilt nur fuer die Fassung auf der Platte ------------------------------------


def test_skill_im_speicher_anders_als_auf_der_platte(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    satz = "Der Skill im Speicher ist nicht der auf der Platte; Probe-Folien werden nicht geschrieben."
    for anders in (dataclasses.replace(s, stilblatt=""),
                   dataclasses.replace(s, stilblatt=s.stilblatt + "\n.kopf { font-style: italic; }\n"),
                   dataclasses.replace(s, anleitung=s.anleitung + "x"),
                   dataclasses.replace(s, stil={**s.stil, "format": "erklaervideo", "ton": {}})):
        assert anders.pruefsumme == s.pruefsumme
        r = RendererAttrappe()
        assert probe_folien(anders, renderer=r) == _abgewiesen(s, satz)
        assert r.aufrufe == [] and not (_ziel(s) / "ergebnis.json").exists()
    # ein Ordner, der sich nicht mehr laden laesst
    (Path(s.ordner) / "stil.json").write_text("{", encoding="utf-8")
    r = RendererAttrappe()
    assert probe_folien(s, renderer=r) == _abgewiesen(
        s, "Der Skill-Ordner lässt sich nicht laden; Probe-Folien werden nicht geschrieben.")
    assert r.aufrufe == [] and not (_ziel(s) / "ergebnis.json").exists()


def test_unveraenderter_skill_probt_wie_bisher(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    ergebnis = probe_folien(s, renderer=RendererAttrappe())
    assert ergebnis["bestanden"] is True, ergebnis["fehler"]
    assert (_ziel(s) / "ergebnis.json").exists()


# --- Pruef-Version 8: volle Folien -------------------------------------------------------------------------------


def test_volle_folien_haben_die_grenzen_der_werkbank() -> None:
    code, agenda = probe.voller_inhalt("code"), probe.voller_inhalt("agenda")
    assert len(code["zeilen"]) == video_slides.CODE_ZEILEN_MAX == 14
    assert all(len(z) == video_slides.CODE_ZEILE_MAX == 92 for z in code["zeilen"])
    assert len(code["datei"]) == video_slides.CODE_DATEI_MAX == 80
    assert len(code["ueberschrift"]) == video_slides.ZEILE_MAX == 60
    assert (code["ab_zeile"], code["markiert"]) == (probe_inhalt()["code"]["ab_zeile"],
                                                    probe_inhalt()["code"]["markiert"])
    assert len(agenda["punkte"]) == probe.groesste_anzahl("agenda", "punkte") == 3
    assert all(len(p) == video_slides.PUNKT_MAX == 80 for p in agenda["punkte"])
    assert agenda["aktiv"] == probe_inhalt()["agenda"]["aktiv"]
    for vorlage, felder in (("code", code), ("agenda", agenda)):
        assert video_slides._felder_fehler(vorlage, felder) == []
        assert "mehr" not in felder and "bilder" not in felder and "bild_name" not in felder
        texte = [*(t for t in felder.values() if isinstance(t, str)), *felder.get("zeilen", []),
                 *felder.get("punkte", [])]
        assert texte and not any(t.endswith(" ") for t in texte)       # die Werkbank zaehlt es, die Seite zeigt es nicht
    # ein Zeichen oder eine Zeile mehr nimmt die Werkbank nicht an: die volle Folie liegt genau an der Grenze
    assert video_slides._felder_fehler("code", {**code, "zeilen": [*code["zeilen"], "x"]}) != []
    assert video_slides._felder_fehler("code", {**code, "zeilen": [code["zeilen"][0] + "x", *code["zeilen"][1:]]})
    assert video_slides._felder_fehler("agenda", {**agenda, "punkte": [*agenda["punkte"], "x"]}) != []
    assert video_slides._felder_fehler("agenda", {**agenda, "punkte": [agenda["punkte"][0] + "x",
                                                                         *agenda["punkte"][1:]]}) != []
    with pytest.raises(ValueError, match="volle Probe-Folie"):
        probe.voller_inhalt("zitat")


def test_volle_folien_folgen_den_grenzen_der_werkbank(monkeypatch: pytest.MonkeyPatch) -> None:
    """Die Grenzen kommen aus ``video_slides`` selbst (importiert, nicht abgeschrieben): aendert die Werkbank sie,
    aendert sich die volle Folie mit."""
    monkeypatch.setattr(video_slides, "CODE_ZEILEN_MAX", 5)
    monkeypatch.setattr(video_slides, "CODE_ZEILE_MAX", 40)
    monkeypatch.setattr(video_slides, "PUNKT_MAX", 50)
    code, agenda = probe.voller_inhalt("code"), probe.voller_inhalt("agenda")
    assert len(code["zeilen"]) == 5 and all(len(z) == 40 for z in code["zeilen"])
    assert all(len(p) == 50 for p in agenda["punkte"])
    html = probe_html("code", None, None, 1, voll=True)
    assert code["zeilen"][0].replace("<", "&lt;").replace(">", "&gt;").split("  #")[0][:20] in html
    monkeypatch.setattr(video_slides, "_felder_fehler", lambda vorlage, f: ["kaputt"])
    with pytest.raises(ValueError, match="nimmt die Werkbank nicht an: kaputt"):
        probe.voller_inhalt("code")
    monkeypatch.setattr(video_slides, "_felder_fehler", lambda vorlage, f: [f"{vorlage}: punkte braucht mehr"])
    with pytest.raises(ValueError, match="keine Punkte"):
        probe.groesste_anzahl("agenda", "punkte")


def test_volle_folie_im_html() -> None:
    s = skill_laden(MUSTER_SKILL)
    html = probe_html("code", s, None, 1, voll=True)
    assert f'<div id="szene" {FOLIE_ATTRIBUT}="code-voll-v1" data-probe-stilblatt="ja" ' in html
    assert MESSBILD_ATTRIBUT not in html.split("<script>")[0]
    assert html.count('<li') >= 14 and probe.voller_inhalt("code")["datei"] in html
    agenda = probe_html("agenda", None, None, 1, voll=True)
    assert f'{FOLIE_ATTRIBUT}="agenda-voll-v1" data-probe-stilblatt="nein" ' in agenda
    assert probe.voller_inhalt("agenda")["punkte"][2] in agenda


@pytest.mark.parametrize("messbild", MESSBILDER)
def test_messbild_traegt_nur_ein_attribut_mehr(messbild: str) -> None:
    """Ein Messbild ist dieselbe Seite wie das normale Bild, nur mit ``MESSBILD_ATTRIBUT``: den Rest macht das
    Pruefskript im Browser."""
    s = skill_laden(MUSTER_SKILL)
    normal = probe_html("vergleich", s, None, 2)
    mess = probe_html("vergleich", s, None, 2, messbild=messbild)
    assert mess == normal.replace(f'{FOLIE_ATTRIBUT}="vergleich-v2" ',
                                  f'{FOLIE_ATTRIBUT}="vergleich-v2" {MESSBILD_ATTRIBUT}="{messbild}" ', 1)
    with pytest.raises(ValueError, match="Messbild"):
        probe_html("vergleich", s, None, 2, messbild="anders")


# --- Pruef-Version 8: Sichtbarkeit je Textfeld (Attrappe) -------------------------------------------------------

_NORMAL = bytes([50])        # RAHMEN_WERT der Attrappe: so sieht jedes normale Bild aus


def _unsichtbar(folie: str, art: str) -> dict:
    """``bereich_ersatz``: das Grundbild ``art`` gleicht dem normalen Bild, das Textfeld ist dort nicht sichtbar."""
    return {(folie, art, b): _NORMAL * (b[2] * b[3] * 3) for b in _GANZ}


def test_verdecktes_textfeld_ist_ein_fehler(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    r = _Attrappe(bereich_ersatz=_unsichtbar("code-voll-v1", "grund"))
    ergebnis = probe_folien(s, renderer=r)
    assert ergebnis["fehler"] == ["Probe-Folie code-voll-v1: " + probe.VERDECKT_IM_BILD.format(felder=1, prozent=0)]
    assert ergebnis["bestanden"] is False and ergebnis["vorbestehend"] == []
    eintrag = ergebnis["folien"]["code-voll-v1"]
    assert eintrag["verdeckt"] is True
    assert eintrag["skript_lief"] == {"mit": True, "ohne": True, "nur_marke": True, "kenn": True, "grund": True,
                                      "kenn_ohne": True, "grund_ohne": True}
    assert eintrag["sichtbarkeit"] == {"felder": 1, "kleinster_mit": 0.0, "kleinster_ohne": 1.0, "auffaellig": [1],
                                       "verdeckt": [1]}
    # nur die auffaellige Folie bekommt die Messbilder ohne Stilblatt: 145 + 2 Renders
    renders = [a for a in r.aufrufe if a[0] == "rendern"]
    assert len(renders) == 147 and [a for a in renders if a[2].endswith("_ohne")] == [
        ("rendern", "code-voll-v1", "kenn_ohne"), ("rendern", "code-voll-v1", "grund_ohne")]
    assert r.bauordner[("code-voll-v1", "kenn_ohne")]["html"] == probe_html(
        "code", None, marke_mit_skill({}, s), 1, voll=True, messbild="kenn")
    assert bildpruefung.bild_freigabe(s) == ("Skill probe-kopie: Bildprüfung für Marke allgemein nicht bestanden: "
                                             "Probe-Folie code-voll-v1: "
                                             + probe.VERDECKT_IM_BILD.format(felder=1, prozent=0))


def test_verdeckt_aus_dem_skript_gibt_nur_einen_satz(tmp_path: Path) -> None:
    """Hat das Skript den Eingriff schon gesehen (Marker ``verdeckt``), bleibt es bei dessen Satz."""
    s = _kopie(tmp_path)
    r = _Attrappe(befunde={("code-v0", "mit"): {"verdeckt"}}, bereich_ersatz=_unsichtbar("code-v0", "grund"))
    ergebnis = probe_folien(s, renderer=r)
    assert ergebnis["fehler"] == ["Probe-Folie code-v0: Das Stilblatt verdeckt Text."]
    assert ergebnis["folien"]["code-v0"]["sichtbarkeit"]["verdeckt"] == [1]


def test_textfeld_auch_ohne_skill_unsichtbar_ist_vorbestehend(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    ersatz = {**_unsichtbar("zitat-v1", "grund"), **_unsichtbar("zitat-v1", "grund_ohne")}
    ergebnis = probe_folien(s, renderer=_Attrappe(bereich_ersatz=ersatz))
    assert ergebnis["fehler"] == [] and ergebnis["bestanden"] is True
    assert ergebnis["vorbestehend"] == [{"folie": "zitat-v1", "befund": probe.SICHTBARKEIT}]
    assert ergebnis["hinweise"] == ["Probe-Folie zitat-v1: sichtbarkeit vorbestehend (auch ohne Stilblatt)."]
    assert ergebnis["folien"]["zitat-v1"]["sichtbarkeit"] == {"felder": 1, "kleinster_mit": 0.0, "kleinster_ohne": 0.0,
                                                              "auffaellig": [1], "verdeckt": []}
    assert bildpruefung.bild_freigabe(s) is None


@pytest.mark.parametrize("art", ["kenn", "grund", "kenn_ohne", "grund_ohne"])
def test_messbild_ohne_lauf_ist_nicht_gemessen(tmp_path: Path, art: str) -> None:
    s = _kopie(tmp_path)
    r = _Attrappe(ohne_lauf={("titel-v2", art)}, bereich_ersatz=_unsichtbar("titel-v2", "grund"))
    ergebnis = probe_folien(s, renderer=r)
    assert ergebnis["fehler"] == ["Probe-Folie titel-v2: Das Prüfskript lief nicht."]
    eintrag = ergebnis["folien"]["titel-v2"]
    assert eintrag["skript_lief"][art] is False and eintrag["sichtbarkeit"] is None
    assert ergebnis["bestanden"] is False


@pytest.mark.parametrize("kaputt", ["kennleiste", "kein-kern", "falsche-laenge"])
def test_nicht_messbare_sichtbarkeit_ist_fail_closed(tmp_path: Path, kaputt: str) -> None:
    """Laesst sich das Kennbild nicht lesen (Kennleiste fehlt, ein messbares Feld ohne Kernpixel, falsche Groesse),
    hat die Folie kein Ergebnis und die Probe besteht nicht; die anderen Folien laufen weiter."""
    s = _kopie(tmp_path)
    (b1, b2) = _GANZ
    if kaputt == "kennleiste":
        ersatz = {("agenda-v0", "kenn", b1): bytes(b1[2] * b1[3] * 3)}
    elif kaputt == "kein-kern":
        ersatz = {("agenda-v0", "kenn", b2): bytes(b2[2] * b2[3] * 3)}
    else:
        ersatz = {("agenda-v0", "kenn", b2): bytes(9)}
    ergebnis = probe_folien(s, renderer=_Attrappe(bereich_ersatz=ersatz))
    satz, = ergebnis["fehler"]
    if kaputt == "falsche-laenge":
        assert satz.startswith("Probe-Folie agenda-v0: ")          # der Renderer lieferte zu wenige Bytes
    else:
        assert satz.startswith(f"Probe-Folie agenda-v0: {probe.SICHT_NICHT_MESSBAR}")
    assert "agenda-v0" not in ergebnis["folien"] and not (_ziel(s) / "agenda-v0.png").exists()
    assert len(ergebnis["folien"]) == 28 and ergebnis["bestanden"] is False


def test_bewerten_verlangt_die_sichtbarkeit_genau_mit_stilblatt() -> None:
    from spaces.video.regie.skills.probe import FolienMessung, Sicht, _bewerten
    lief = {"ueberlauf": False, "ausserhalb": False, "verdeckt": False, "kontrast": False, "rahmen": False,
            "lief": True}
    messung = FolienMessung(None, lief, ())
    with pytest.raises(ValueError, match="Sichtbarkeit"):
        _bewerten("titel-v0", messung, messung)
    with pytest.raises(ValueError, match="Sichtbarkeit"):
        _bewerten("titel-v0", messung, None, sicht=Sicht({"kenn": True, "grund": True, "kenn_ohne": None,
                                                           "grund_ohne": None}))
