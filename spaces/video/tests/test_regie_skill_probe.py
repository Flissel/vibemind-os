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
import wave
from pathlib import Path
from typing import Any

import pytest

from spaces.marketing.claw import video_slides
from spaces.marketing.workers import video_rendern
from spaces.marketing.workers.video_rendern import RenderFehler
from spaces.video.regie.skills import ablage, bildpruefung, probe
from spaces.video.regie.skills.bildpruefung import MARKER_STREIFEN, PRUEF_VERSION, RAHMEN_BEREICHE
from spaces.video.regie.skills.huelle import marke_mit_skill
from spaces.video.regie.skills.probe import (MARKER_PUNKT, PROBE_DAUER_S, PROBE_ERKLAER, STANDBILD_BEI_S,
                                             WerkbankRenderer, bereich_argumente, marker_gesetzt, pixel_argumente,
                                             probe_folien,
                                             probe_html, probe_inhalt, pruefskript, standbild_argumente)
from spaces.video.regie.skills.skill import MUSTER_SKILL, Skill, skill_laden
from spaces.video.regie.skills.stilblatt import ERLAUBTE_KLASSEN
from spaces.video.tests.regie_skill_hilfe import RendererAttrappe, skill_kopieren

_KLASSE_IM_HTML = re.compile(r'class="([^"]*)"')
_UNAUFFAELLIG = (13, 17, 23)
_MAGENTA = (255, 0, 255)
_LEER_SKILL = {"version": PRUEF_VERSION, "bestanden": False, "folien": {}, "hinweise": []}

_Attrappe = RendererAttrappe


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


def _ziel(s: Skill, mandant: str = "allgemein") -> Path:
    """Ort der Probe in der Ablage: ``<Ablage>/bildpruefung/<name>/<mandant>``."""
    return Path(s.ordner).parent.parent / "bildpruefung" / s.name / mandant


def _gut(v: str, **abweichung: object) -> dict:
    return {"bild": f"{v}.png", "ueberlauf": False, "ausserhalb": False, "verdeckt": False, "kontrast": False,
            "rahmen": False, "rahmen_gleich": True, "skript_lief": True, **abweichung}


def _abgewiesen(s: Skill, satz: str) -> dict:
    return {"skill": s.name, "mandant": "allgemein", "version": PRUEF_VERSION, "pruefsumme": s.pruefsumme,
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


@pytest.mark.parametrize("vorlage", video_slides.VORLAGEN)
def test_probe_html_nutzt_nur_erlaubte_klassen(vorlage: str) -> None:
    html = probe_html(vorlage, skill_laden(MUSTER_SKILL))
    assert _klassen(html) <= set(ERLAUBTE_KLASSEN) | {"logo"}, _klassen(html) - set(ERLAUBTE_KLASSEN)
    assert "probe-marker" not in ERLAUBTE_KLASSEN
    assert "/* skill: muster-erklaer */" in html
    assert f"t-{vorlage}" in _klassen(html) and "v0" in _klassen(html)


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
    assert "/* skill:" not in html


def test_probe_html_ohne_skill_ist_die_werkbank() -> None:
    felder = probe_inhalt()["zahl"]
    plan = [video_slides.Schritt("zahl", felder, 0.0, PROBE_DAUER_S, [])]
    erwartet = video_slides.komposition({"nr": 1, "uebergang": "schnitt"}, plan, {"akzent": "#123456"}, "ton.wav",
                                        PROBE_DAUER_S, erklaer=PROBE_ERKLAER)
    erwartet = erwartet.replace('<div id="szene" ', '<div id="szene" data-probe-stilblatt="nein" ', 1)
    assert probe_html("zahl", None, {"akzent": "#123456"}) == erwartet.replace("</body>", pruefskript() + "\n</body>")


def test_probe_html_mit_skill_und_marke() -> None:
    s = skill_laden(MUSTER_SKILL)
    html = probe_html("titel", s, {"akzent": "#123456"})
    assert "--akzent: #123456;" in html and "/* skill: muster-erklaer */" in html


def test_konstanten() -> None:
    assert (PROBE_DAUER_S, STANDBILD_BEI_S, MARKER_PUNKT) == (4.0, 3.5, (12, 12))
    assert PROBE_ERKLAER == {"firma": "Musterfirma", "titel": "Probe", "stufe": "Probe", "stufe_nr": 1, "stufen": 3}


def test_marker_gesetzt() -> None:
    assert marker_gesetzt((255, 0, 255)) and marker_gesetzt((200, 90, 200))
    assert not marker_gesetzt((199, 0, 255)) and not marker_gesetzt((255, 91, 255))
    assert not marker_gesetzt((255, 0, 199)) and not marker_gesetzt(_UNAUFFAELLIG)


# --- Probe-Folien -----------------------------------------------------------------------------


def test_probe_baut_neun_folien(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    r = _Attrappe()
    ergebnis = probe_folien(s, renderer=r)

    vorlagen = list(video_slides.VORLAGEN)
    # je Vorlage zwei Renders (mit dem Stilblatt des Skills und ohne), ein Standbild nur vom Render mit Skill
    assert [a for a in r.aufrufe if a[0] == "rendern"] == [("rendern", v, art) for v in vorlagen
                                                           for art in ("mit", "ohne")]
    assert [a for a in r.aufrufe if a[0] == "standbild"] == [
        ("standbild", v, "mit", STANDBILD_BEI_S, _ziel(s) / f"{v}.png") for v in vorlagen]
    assert [a for a in r.aufrufe if a[0] == "bereich"] == [
        ("bereich", v, art, STANDBILD_BEI_S, b) for v in vorlagen for art in ("mit", "ohne")
        for b in (MARKER_STREIFEN, *RAHMEN_BEREICHE)]
    assert [a for a in r.aufrufe if a[0] == "pixel"] == []
    for v in vorlagen:
        assert (_ziel(s) / f"{v}.png").is_file()
    womit = bildpruefung.womit_berechnen(None, s)
    assert ergebnis == {"skill": "probe-kopie", "mandant": "allgemein", "version": PRUEF_VERSION,
                        "pruefsumme": s.pruefsumme, "womit": womit,
                        "bestanden": True, "folien": {v: _gut(v) for v in vorlagen}, "fehler": [], "hinweise": [],
                        "vorbestehend": []}
    assert list(ergebnis["folien"]) == vorlagen


def test_bauordner_je_folie(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    r = _Attrappe()
    probe_folien(s, renderer=r)
    schriften = sorted(video_slides.schrift_dateien(marke_mit_skill({}, s)))
    ordner = [b["ordner"] for b in r.bauordner.values()]
    assert len(r.bauordner) == 18 and len(set(ordner)) == 18
    for (v, art), bau in r.bauordner.items():
        assert bau["html_name"] == "index.html" and bau["ziel_im_ordner"]
        assert bau["html"] == (probe_html(v, s) if art == "mit" else probe_html(v, None, marke_mit_skill({}, s)))
        assert bau["ton"] == (1, 2, 48_000, 4 * 48_000)
        assert bau["schriften"] == schriften
        assert not bau["ordner"].exists()                           # der Temp-Ordner ist wieder weg
        assert s.ordner not in bau["ordner"].parents
    assert sorted(p.name for p in (_ziel(s)).iterdir()) == sorted(
        [f"{v}.png" for v in video_slides.VORLAGEN] + ["ergebnis.json"])


def test_bauordner_mit_marke(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    r = _Attrappe()
    marke = {"akzent": "#123456", "schrift_anzeige": "playfair", "schrift_text": "dm-sans"}
    probe_folien(s, renderer=r, marke=marke)
    for art in ("mit", "ohne"):
        bau = r.bauordner[("titel", art)]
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
    ergebnis = probe_folien(s, renderer=_Attrappe({"vergleich": _MAGENTA}))
    assert ergebnis["fehler"] == ["Probe-Folie vergleich: Text läuft über."]
    assert ergebnis["folien"]["vergleich"] == _gut("vergleich", ueberlauf=True) and ergebnis["bestanden"] is False
    assert not any(f["ueberlauf"] for v, f in ergebnis["folien"].items() if v != "vergleich")
    assert (_ziel(s) / "vergleich.png").is_file()


def test_renderfehler_bricht_nicht_ab(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    r = _Attrappe(fehler_bei="code")
    ergebnis = probe_folien(s, renderer=r)
    assert ergebnis["fehler"] == ["Probe-Folie code: x"]
    bilder = sorted(p.name for p in (_ziel(s)).glob("*.png"))
    assert len(bilder) == 8 and "code.png" not in bilder
    assert "code" not in ergebnis["folien"] and len(ergebnis["folien"]) == 8
    assert ("rendern", "ausgaenge", "mit") in r.aufrufe and ("rendern", "bildschirm", "ohne") in r.aufrufe
    assert ("rendern", "code", "ohne") not in r.aufrufe              # nach dem Fehler mit Skill kein zweiter Render


def test_altes_bild_einer_gescheiterten_folie_verschwindet(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    probe_folien(s, renderer=_Attrappe())
    assert (_ziel(s) / "code.png").is_file()
    probe_folien(s, renderer=_Attrappe(fehler_bei="code"))
    assert not (_ziel(s) / "code.png").exists()


def test_skillfehler_wird_ein_satz_je_folie(tmp_path: Path) -> None:
    kaputt = dataclasses.replace(_kopie(tmp_path), stilblatt="@import 'a';")
    r = _Attrappe()
    ergebnis = probe_folien(kaputt, renderer=r)
    assert r.aufrufe == []
    assert len(ergebnis["fehler"]) == 9 and ergebnis["folien"] == {}
    for v, satz in zip(video_slides.VORLAGEN, ergebnis["fehler"]):
        assert satz.startswith(f"Probe-Folie {v}: ") and len(satz) > len(f"Probe-Folie {v}: ")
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
    assert ergebnis["fehler"] == ["Probe-Folie agenda: Regel .agenda: Kontrast 2.0.; zweiter Grund"]
    assert len(ergebnis["folien"]) == 8


def test_ohne_hyperframes_wird_nichts_gerendert(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                werkbank: Path) -> None:
    s = _kopie(tmp_path)
    monkeypatch.setattr(video_rendern, "eingerichtet", lambda: False)
    ergebnis = probe_folien(s)
    assert ergebnis == _abgewiesen(s, "HyperFrames ist nicht eingerichtet.")
    assert not (_ziel(s)).exists()
    assert not (werkbank / "renders").exists()


def test_mit_renderer_zaehlt_hyperframes_nicht(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(video_rendern, "eingerichtet", lambda: False)
    ergebnis = probe_folien(_kopie(tmp_path), renderer=_Attrappe())
    assert ergebnis["fehler"] == [] and ergebnis["bestanden"] is True


# --- jede Folie fuer sich: Datei- und Baufehler -----------------------------------------------


def _nur_diese_ohne_bild(s: Skill, ergebnis: dict, vorlage: str) -> str:
    """Genau ``vorlage`` hat einen Satz und kein Bild, die anderen acht haben Bilder; ergebnis.json nennt das."""
    probe_ordner = _ziel(s)
    bilder = sorted(p.name for p in probe_ordner.glob("*.png"))
    assert bilder == sorted(f"{v}.png" for v in video_slides.VORLAGEN if v != vorlage)
    assert list(ergebnis["folien"]) == [v for v in video_slides.VORLAGEN if v != vorlage]
    satz, = ergebnis["fehler"]
    assert satz.startswith(f"Probe-Folie {vorlage}: ") and len(satz) <= len(f"Probe-Folie {vorlage}: ") + 200
    gespeichert = json.loads((probe_ordner / "ergebnis.json").read_text(encoding="utf-8"))
    assert gespeichert == ergebnis and vorlage not in gespeichert["folien"]
    return satz


def test_oserror_beim_rendern_nur_eine_folie(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    fehler = PermissionError(13, "Zugriff verweigert", str(tmp_path / "geheim" / "datei.mp4"))
    ergebnis = probe_folien(s, renderer=_Attrappe(ausnahme=("rendern", "zitat", fehler)))
    satz = _nur_diese_ohne_bild(s, ergebnis, "zitat")
    assert "PermissionError" in satz and "geheim" not in satz and str(tmp_path) not in satz


def test_oserror_beim_standbild_nur_eine_folie(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    ergebnis = probe_folien(s, renderer=_Attrappe(ausnahme=("standbild", "agenda", OSError(28, "voll"))))
    _nur_diese_ohne_bild(s, ergebnis, "agenda")       # das halb geschriebene Bild ist wieder weg


def test_valueerror_aus_probe_html_nur_eine_folie(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    s = _kopie(tmp_path)
    echt = probe.probe_html

    def probe_html_mit_fehler(vorlage: str, skill: Skill | None, marke: dict | None = None) -> str:
        if vorlage == "zahl":
            raise ValueError("HTML der Szene hat keine Zeile :root. " + "x" * 300)
        return echt(vorlage, skill, marke)

    monkeypatch.setattr(probe, "probe_html", probe_html_mit_fehler)
    ergebnis = probe_folien(s, renderer=_Attrappe())
    satz = _nur_diese_ohne_bild(s, ergebnis, "zahl")
    assert satz.startswith("Probe-Folie zahl: HTML der Szene hat keine Zeile :root.") and satz.endswith("…")
    assert len(satz) == len("Probe-Folie zahl: ") + 200


def test_ergebnis_json_nicht_schreibbar(tmp_path: Path) -> None:
    s = _kopie(tmp_path)
    (_ziel(s) / "ergebnis.json").mkdir(parents=True)      # ein Ordner an der Stelle der Datei
    ergebnis = probe_folien(s, renderer=_Attrappe())
    assert len(ergebnis["folien"]) == 9 and len(list((_ziel(s)).glob("*.png"))) == 9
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
    assert sorted(p.name for p in ziel.iterdir()) == sorted([f"{v}.png" for v in video_slides.VORLAGEN]
                                                            + ["ergebnis.json"])
    nachher = sorted(p.relative_to(paket) for p in paket.rglob("*") if "__pycache__" not in p.parts)
    assert nachher == vorher
    assert sorted(p.name for p in MUSTER_SKILL.iterdir()) == ["SKILL.md", "herkunft.json", "stil.json",
                                                             "stilblatt.css"]


# --- Erfolg und Fehler je Folie nach Kontrollfluss, nie nach einem Text -----------------------


@pytest.mark.parametrize("ausnahme", [RenderFehler(""), RenderFehler("   "), OSError(), ValueError()],
                         ids=["renderfehler-leer", "renderfehler-leerraum", "oserror-leer", "valueerror-leer"])
def test_fehler_ohne_text_auf_der_ersten_folie(tmp_path: Path, ausnahme: Exception) -> None:
    s = _kopie(tmp_path)
    ergebnis = probe_folien(s, renderer=_Attrappe(ausnahme=("rendern", "titel", ausnahme)))
    satz = _nur_diese_ohne_bild(s, ergebnis, "titel")
    assert satz.strip() != "Probe-Folie titel:" and len(satz) > len("Probe-Folie titel: ") + 5
    if not isinstance(ausnahme, OSError):
        assert satz == "Probe-Folie titel: Die Folie ließ sich nicht rendern."


@pytest.mark.parametrize("ausnahme", [RenderFehler(""), OSError()], ids=["renderfehler-leer", "oserror-leer"])
def test_fehler_ohne_text_nach_einem_ueberlauf(tmp_path: Path, ausnahme: Exception) -> None:
    """Die Folie davor hat den Marker gesetzt: ihr Pixel darf nicht als Pixel der gescheiterten Folie gelten."""
    s = _kopie(tmp_path)
    r = _Attrappe({"zitat": _MAGENTA}, ausnahme=("rendern", "vergleich", ausnahme))
    ergebnis = probe_folien(s, renderer=r)
    erster, zweiter = ergebnis["fehler"]
    assert erster == "Probe-Folie zitat: Text läuft über."
    assert zweiter.startswith("Probe-Folie vergleich: ") and len(zweiter) > len("Probe-Folie vergleich: ") + 5
    assert "vergleich" not in ergebnis["folien"] and not (_ziel(s) / "vergleich.png").exists()
    assert ergebnis["folien"]["zitat"]["ueberlauf"] is True
    andere = [v for v in video_slides.VORLAGEN if v not in ("zitat", "vergleich")]
    assert all(ergebnis["folien"][v] == _gut(v) for v in andere)


def test_wave_fehler_wird_ein_satz(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    s = _kopie(tmp_path)
    echt = probe._stille_schreiben
    aufrufe: list[int] = []

    def stille(pfad: Path, dauer_s: float) -> None:
        aufrufe.append(1)
        if len(aufrufe) == 5:                       # dritte Vorlage zahl, Render mit Skill (zwei je Vorlage)
            raise wave.Error("unbekannte Art")
        echt(pfad, dauer_s)

    monkeypatch.setattr(probe, "_stille_schreiben", stille)
    satz = _nur_diese_ohne_bild(s, probe_folien(s, renderer=_Attrappe()), "zahl")
    assert "(Error)" in satz


def test_wave_fehler_im_render_ohne_skill(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    s = _kopie(tmp_path)
    echt = probe._stille_schreiben
    aufrufe: list[int] = []

    def stille(pfad: Path, dauer_s: float) -> None:
        aufrufe.append(1)
        if len(aufrufe) == 6:                       # dritte Vorlage zahl, Render ohne Skill
            raise wave.Error("unbekannte Art")
        echt(pfad, dauer_s)

    monkeypatch.setattr(probe, "_stille_schreiben", stille)
    satz = _nur_diese_ohne_bild(s, probe_folien(s, renderer=_Attrappe()), "zahl")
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
    ergebnis = probe_folien(s, renderer=_Attrappe({"code": _MAGENTA}))
    *folien_saetze, satz = ergebnis["fehler"]
    assert folien_saetze == ["Probe-Folie code: Text läuft über."]
    assert satz == "ergebnis.json ließ sich nicht schreiben (PermissionError). Das alte ergebnis.json wurde entfernt."
    assert not datei.exists()
    assert sorted(p.name for p in (_ziel(s)).iterdir()) == sorted(f"{v}.png" for v in video_slides.VORLAGEN)


def test_ergebnis_json_kodieren_scheitert(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    s = _kopie(tmp_path)
    echt = json.dumps

    def dumps(*args: Any, **kwargs: Any) -> str:
        text = echt(*args, **kwargs)                             # nur das eingerueckte ergebnis.json wird kaputt
        return text + "\ud800" if kwargs.get("indent") else text   # einsamer Surrogat: UnicodeEncodeError

    monkeypatch.setattr(probe.json, "dumps", dumps)
    ergebnis = probe_folien(s, renderer=_Attrappe())
    assert ergebnis["fehler"] == ["ergebnis.json ließ sich nicht schreiben (UnicodeEncodeError)."]
    assert sorted(p.name for p in (_ziel(s)).iterdir()) == sorted(f"{v}.png" for v in video_slides.VORLAGEN)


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
    mp4, ziel = Path("a") / "probe.mp4", Path("b") / "pixel.rgb"
    a = pixel_argumente(mp4, 3.5, 12, 12, ziel)
    assert any("crop=1:1:12:12" in x for x in a)
    assert a[a.index("-f") + 1] == "rawvideo" and a[a.index("-pix_fmt") + 1] == "rgb24"
    assert a[0] == "ffmpeg" and a[-1] == str(ziel) and a[a.index("-i") + 1] == str(mp4)
    assert a[a.index("-ss") + 1] == "3.500" and a[a.index("-frames:v") + 1] == "1"
    b = standbild_argumente(mp4, 3.5, Path("c") / "titel.png")
    assert b[0] == "ffmpeg" and b[-1] == str(Path("c") / "titel.png") and b[b.index("-i") + 1] == str(mp4)
    assert b[b.index("-ss") + 1] == "3.500" and b[b.index("-frames:v") + 1] == "1"
    for argumente in (a, b):
        assert "-y" in argumente and "npm" not in argumente and "-n" not in argumente


def test_werkbank_renderer_spiegelt_und_raeumt_auf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                   werkbank: Path) -> None:
    bau = tmp_path / "bau"
    (bau / "schriften").mkdir(parents=True)
    (bau / "index.html").write_text("<html></html>", encoding="utf-8")
    (bau / "schriften" / "a.woff2").write_bytes(b"a")
    gesehen: list[tuple[Path, Path, dict]] = []

    def rendern(komposition: Path, ziel: Path, ton: Path | None = None, zeitlimit_s: float = 900) -> None:
        gesehen.append((komposition, ziel, {"ton": ton, "zeitlimit_s": zeitlimit_s,
                                            "schrift": (komposition.parent / "schriften" / "a.woff2").is_file()}))
        ziel.write_bytes(b"mp4")

    monkeypatch.setattr(video_rendern, "eingerichtet", lambda: True)
    monkeypatch.setattr(video_rendern, "rendern", rendern)
    WerkbankRenderer().rendern(bau / "index.html", bau / "probe.mp4")

    (komposition, ziel, rest), = gesehen
    assert re.fullmatch(r"probe-[0-9a-f]{8}", komposition.parent.name)
    assert komposition.parent.parent == werkbank / "renders" and komposition.name == "index.html"
    assert ziel.parent == komposition.parent
    assert rest["ton"] is None and rest["schrift"] and 0 < rest["zeitlimit_s"] <= 900
    assert (bau / "probe.mp4").read_bytes() == b"mp4"
    assert list((werkbank / "renders").iterdir()) == []


def test_werkbank_renderer_raeumt_bei_fehler_auf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                 werkbank: Path) -> None:
    bau = tmp_path / "bau"
    bau.mkdir()
    (bau / "index.html").write_text("<html></html>", encoding="utf-8")

    def rendern(komposition: Path, ziel: Path, ton: Path | None = None, zeitlimit_s: float = 900) -> None:
        raise RenderFehler("HyperFrames-Render ist fehlgeschlagen.")

    monkeypatch.setattr(video_rendern, "eingerichtet", lambda: True)
    monkeypatch.setattr(video_rendern, "rendern", rendern)
    with pytest.raises(RenderFehler, match="fehlgeschlagen"):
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


def test_werkbank_renderer_pixel(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = _ffmpeg_attrappe(monkeypatch, bytes(_MAGENTA))
    mp4 = tmp_path / "probe.mp4"
    assert WerkbankRenderer().pixel(mp4, 3.5, 12, 12) == _MAGENTA
    (args, kwargs), = lauf.aufrufe
    assert args[0] == "/bin/ffmpeg" and any("crop=1:1:12:12" in a for a in args)
    assert args[1:-1] == pixel_argumente(mp4, 3.5, 12, 12, Path(args[-1]))[1:-1]
    assert not Path(args[-1]).exists()                              # die Pixeldatei war nur voruebergehend
    _art_des_aufrufs(kwargs)


def test_werkbank_renderer_pixel_falsche_laenge(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _ffmpeg_attrappe(monkeypatch, b"\x00\x01")
    with pytest.raises(RenderFehler):
        WerkbankRenderer().pixel(tmp_path / "probe.mp4", 3.5, 12, 12)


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
        WerkbankRenderer().pixel(tmp_path / "probe.mp4", 3.5, 12, 12)


def test_werkbank_renderer_zeitlimit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def zu_lang(args: list[str], **kwargs: Any) -> None:
        raise subprocess.TimeoutExpired(args, kwargs["timeout"])

    monkeypatch.setattr(probe.shutil, "which", lambda name: "/bin/ffmpeg")
    monkeypatch.setattr(probe.subprocess, "run", zu_lang)
    with pytest.raises(RenderFehler, match="Zeitlimit"):
        WerkbankRenderer().standbild(tmp_path / "probe.mp4", 3.5, tmp_path / "titel.png")


def test_werkbank_renderer_oserror_wird_renderfehler(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                     werkbank: Path) -> None:
    bau = tmp_path / "bau"
    bau.mkdir()
    (bau / "index.html").write_text("<html></html>", encoding="utf-8")

    def rendern(komposition: Path, ziel: Path, ton: Path | None = None, zeitlimit_s: float = 900) -> None:
        raise PermissionError(13, "Zugriff verweigert", str(komposition))

    monkeypatch.setattr(video_rendern, "eingerichtet", lambda: True)
    monkeypatch.setattr(video_rendern, "rendern", rendern)
    with pytest.raises(RenderFehler) as info:
        WerkbankRenderer().rendern(bau / "index.html", bau / "probe.mp4")
    assert "PermissionError" in info.value.grund and str(werkbank) not in info.value.grund
    assert "probe-" not in info.value.grund
    assert list((werkbank / "renders").iterdir()) == []


def test_werkbank_renderer_ziel_nicht_anlegbar(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                               werkbank: Path) -> None:
    bau = tmp_path / "bau"
    bau.mkdir()
    (bau / "index.html").write_text("<html></html>", encoding="utf-8")
    (tmp_path / "datei").write_bytes(b"")

    def rendern(komposition: Path, ziel: Path, ton: Path | None = None, zeitlimit_s: float = 900) -> None:
        ziel.write_bytes(b"mp4")

    monkeypatch.setattr(video_rendern, "eingerichtet", lambda: True)
    monkeypatch.setattr(video_rendern, "rendern", rendern)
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
        WerkbankRenderer().pixel(tmp_path / "probe.mp4", 3.5, 12, 12)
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
        WerkbankRenderer().pixel(tmp_path / "probe.mp4", 3.5, 12, 12)

    bau = tmp_path / "bau"
    bau.mkdir()
    (bau / "index.html").write_text("<html></html>", encoding="utf-8")

    def rendern(komposition: Path, ziel: Path, ton: Path | None = None, zeitlimit_s: float = 900) -> None:
        raise subprocess.TimeoutExpired(["npx"], zeitlimit_s)

    monkeypatch.setattr(video_rendern, "eingerichtet", lambda: True)
    monkeypatch.setattr(video_rendern, "rendern", rendern)
    with pytest.raises(RenderFehler, match="TimeoutExpired"):
        WerkbankRenderer().rendern(bau / "index.html", bau / "probe.mp4")
    assert list((werkbank / "renders").iterdir()) == []
